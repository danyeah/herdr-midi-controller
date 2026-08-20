import asyncio
import contextlib
from types import SimpleNamespace

from herdr_midi.app import BridgeApp, SourceState, aggregate_status_key
from herdr_midi.models import AgentInfo, AgentState


class StubController:
    def __init__(self):
        self.leds = {}
        self.alt = {}
        self.raw = {}
        self.display = None
        self.opened_with = None
        self.closed = False
        self.all_off_called = False

    def set_led(self, slot, state, alt=False):
        self.leds[slot] = state
        self.alt[slot] = alt

    def set_raw(self, slot, velocity):
        self.raw[slot] = velocity

    def set_display(self, value):
        self.display = value

    def open(self, callback):
        self.opened_with = callback

    def close(self):
        self.closed = True

    def all_off(self):
        self.all_off_called = True


class StubAdapter:
    def __init__(self, agents=None, fail=False):
        self._agents = agents or []
        self.fail = fail
        self.focused = []

    def list_agents(self):
        if self.fail:
            raise RuntimeError("ssh down")
        return list(self._agents)

    def focus_agent(self, pane_id):
        self.focused.append(pane_id)


class StubFocus:
    def __init__(self):
        self.raised = 0

    def raise_window(self):
        self.raised += 1


def make_config():
    return SimpleNamespace(midi=SimpleNamespace(led_velocities={"error": 6}))


def test_poll_paints_states_and_counts_working_agents():
    controller = StubController()
    adapter = StubAdapter([
        AgentInfo("w1:p1", "claude", AgentState.WORKING),
        AgentInfo("w2:p1", "claude", AgentState.BLOCKED),
        AgentInfo("w3:p1", "claude", AgentState.WORKING),
    ])
    app = BridgeApp(make_config(), controller, adapter, StubFocus())

    asyncio.run(app.poll())

    assert controller.display == 2
    assert controller.leds[0] == AgentState.WORKING
    assert controller.leds[1] == AgentState.BLOCKED
    assert controller.leds[2] == AgentState.WORKING
    assert controller.leds[3] == AgentState.EMPTY


def test_poll_alternates_blink_frame_each_tick():
    controller = StubController()
    adapter = StubAdapter([AgentInfo("w1:p1", "claude", AgentState.BLOCKED)])
    app = BridgeApp(make_config(), controller, adapter, StubFocus())

    asyncio.run(app.poll())
    first_alt = controller.alt[0]
    asyncio.run(app.poll())
    second_alt = controller.alt[0]

    assert first_alt != second_alt


def test_poll_failure_paints_error_on_occupied_slots_and_keeps_display():
    controller = StubController()
    adapter = StubAdapter([AgentInfo("w1:p1", "claude", AgentState.WORKING)])
    app = BridgeApp(make_config(), controller, adapter, StubFocus())
    asyncio.run(app.poll())
    controller.display = "untouched"

    adapter.fail = True
    asyncio.run(app.poll())

    assert controller.raw[0] == 6
    assert controller.display == "untouched"


def test_on_pad_event_focuses_remote_and_raises_desktop():
    controller = StubController()
    adapter = StubAdapter([AgentInfo("w1:p1", "claude", AgentState.WORKING)])
    focus = StubFocus()
    app = BridgeApp(make_config(), controller, adapter, focus)

    async def scenario():
        await app.poll()
        await app._on_pad_event(0)

    asyncio.run(scenario())

    assert adapter.focused == ["w1:p1"]
    assert focus.raised == 1


def test_on_pad_event_ignores_empty_slot():
    app = BridgeApp(make_config(), StubController(), StubAdapter([]), StubFocus())

    asyncio.run(app._on_pad_event(0))  # must not raise


def test_on_pad_event_leg_failure_does_not_affect_other_leg():
    class FailingAdapter(StubAdapter):
        def focus_agent(self, pane_id):
            raise RuntimeError("ssh down")

    controller = StubController()
    adapter = FailingAdapter([AgentInfo("w1:p1", "claude", AgentState.WORKING)])
    focus = StubFocus()
    app = BridgeApp(make_config(), controller, adapter, focus)

    async def scenario():
        await app.poll()
        await app._on_pad_event(0)  # must not raise despite the ssh leg failing

    asyncio.run(scenario())

    assert focus.raised == 1


def test_on_pad_dedups_repeated_note_on_until_note_off(monkeypatch):
    scheduled = []

    def fake_schedule(coro, loop):
        scheduled.append(coro)
        coro.close()

    monkeypatch.setattr("herdr_midi.app.asyncio.run_coroutine_threadsafe", fake_schedule)
    app = BridgeApp(make_config(), StubController(), StubAdapter([]), StubFocus())
    app._loop = object()  # any non-None sentinel; run_coroutine_threadsafe is stubbed

    app._on_pad(0, True)
    app._on_pad(0, True)  # repeated press ignored
    app._on_pad(0, False)  # release clears the guard
    app._on_pad(0, True)  # press again now schedules

    assert len(scheduled) == 2


def test_run_opens_controller_with_pad_callback_and_closes_on_cancel():
    controller = StubController()
    config = SimpleNamespace(
        midi=SimpleNamespace(led_velocities={"error": 6}),
        herdr=SimpleNamespace(poll_interval_seconds=0.01),
    )
    app = BridgeApp(config, controller, StubAdapter([]), StubFocus())

    async def scenario():
        task = asyncio.create_task(app.run())
        await asyncio.sleep(0.05)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())

    assert controller.opened_with == app._on_pad
    assert controller.closed is True
    assert controller.all_off_called is True
    # the poll pool was shut down: submitting further work must be refused
    try:
        app._poll_pool.submit(lambda: None)
        shutdown = False
    except RuntimeError:
        shutdown = True
    assert shutdown is True


def test_aggregate_status_key_empty_list_is_off():
    assert aggregate_status_key([]) == "off"


def test_aggregate_status_key_priority_order():
    agents = [
        AgentInfo("w1:p1", "claude", AgentState.IDLE),
        AgentInfo("w2:p1", "claude", AgentState.DONE),
        AgentInfo("w3:p1", "claude", AgentState.WORKING),
    ]
    assert aggregate_status_key(agents) == "done"

    agents.append(AgentInfo("w4:p1", "claude", AgentState.BLOCKED))
    assert aggregate_status_key(agents) == "blocked"


def test_aggregate_status_key_falls_back_to_unknown():
    assert aggregate_status_key([AgentInfo("w1:p1", "claude", AgentState.UNKNOWN)]) == "unknown"


def test_source_state_empty_factory():
    state = SourceState.empty()
    assert state.agents == {}
    assert state.working_count == 0
    assert state.status_key == "off"
    assert state.failed is False
