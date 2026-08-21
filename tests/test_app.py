import asyncio
import contextlib
from types import SimpleNamespace

from herdr_midi.app import BridgeApp, SourceState, aggregate_status_key
from herdr_midi.models import AgentInfo, AgentState, Tab


class StubController:
    def __init__(self):
        self.leds = {}
        self.alt = {}
        self.raw = {}
        self.buttons = {}
        self.display = None
        self.opened_with = None
        self.closed = False
        self.all_off_called = False

    def set_led(self, slot, state, alt=False):
        self.leds[slot] = state
        self.alt[slot] = alt

    def set_raw(self, slot, velocity):
        self.raw[slot] = velocity

    def set_button_raw(self, tab, velocity):
        self.buttons[tab] = velocity

    def set_display(self, value):
        self.display = value

    def open(self, pad_callback, button_callback):
        self.opened_with = (pad_callback, button_callback)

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
            raise RuntimeError("adapter down")
        return list(self._agents)

    def focus_agent(self, pane_id):
        self.focused.append(pane_id)


class StubFocus:
    def __init__(self):
        self.raised = 0

    def raise_window(self):
        self.raised += 1


def make_config(default_tab="remote"):
    return SimpleNamespace(
        midi=SimpleNamespace(led_velocities={"error": 6}, button_led_velocities={"on": 100, "off": 0, "dim": 20}),
        herdr=SimpleNamespace(default_tab=default_tab, poll_interval_seconds=0.01),
    )


def make_app(local_agents=None, remote_agents=None, local_fail=False, remote_fail=False, default_tab="remote"):
    controller = StubController()
    local_adapter = StubAdapter(local_agents, fail=local_fail)
    remote_adapter = StubAdapter(remote_agents, fail=remote_fail)
    focus = StubFocus()
    app = BridgeApp(make_config(default_tab), controller, local_adapter, remote_adapter, focus)
    return app, controller, local_adapter, remote_adapter, focus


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


def test_poll_gathers_both_sources_and_renders_only_active_tab():
    app, controller, *_ = make_app(
        local_agents=[AgentInfo("l1:p1", "claude", AgentState.WORKING)],
        remote_agents=[AgentInfo("r1:p1", "claude", AgentState.BLOCKED)],
        default_tab="remote",
    )

    asyncio.run(app.poll())  # tick=1, alt=True

    assert controller.leds[0] == AgentState.BLOCKED  # remote is the active tab
    assert controller.display == 0  # remote has no working agents
    assert controller.buttons[Tab.LOCAL] == 0  # healthy + inactive -> off
    assert controller.buttons[Tab.REMOTE] == 100  # blocked + active, alt=True -> on


def test_poll_failure_in_one_source_does_not_affect_the_other():
    app, controller, *_ = make_app(
        local_agents=[AgentInfo("l1:p1", "claude", AgentState.WORKING)],
        remote_fail=True,
        default_tab="local",
    )

    asyncio.run(app.poll())  # tick=1, alt=True

    assert controller.leds[0] == AgentState.WORKING  # local unaffected by remote failure
    assert controller.buttons[Tab.REMOTE] == 20  # error + inactive, alt=True -> dim
    assert controller.buttons[Tab.LOCAL] == 100  # healthy + active -> on


def test_poll_failure_paints_error_on_occupied_slots_of_active_tab():
    app, controller, _local_adapter, remote_adapter, _ = make_app(
        remote_agents=[AgentInfo("r1:p1", "claude", AgentState.WORKING)],
        default_tab="remote",
    )
    asyncio.run(app.poll())  # tick=1
    assert controller.display == 1

    remote_adapter.fail = True
    asyncio.run(app.poll())  # tick=2, alt=False

    assert controller.raw[0] == 6
    assert controller.display == 1  # last known count re-sent, unchanged visually
    assert controller.buttons[Tab.REMOTE] == 0  # error + active, alt=False -> off (blinking)


def test_render_blinks_active_blocked_button_between_on_and_off():
    app, controller, *_ = make_app(
        remote_agents=[AgentInfo("r1:p1", "claude", AgentState.BLOCKED)],
        default_tab="remote",
    )

    asyncio.run(app.poll())  # tick=1, alt=True -> on
    first = controller.buttons[Tab.REMOTE]
    asyncio.run(app.poll())  # tick=2, alt=False -> off
    second = controller.buttons[Tab.REMOTE]

    assert first == 100
    assert second == 0


def test_render_blinks_inactive_blocked_button_between_dim_and_off():
    app, controller, *_ = make_app(
        local_agents=[AgentInfo("l1:p1", "claude", AgentState.BLOCKED)],
        default_tab="remote",
    )

    asyncio.run(app.poll())  # tick=1, alt=True -> dim
    first = controller.buttons[Tab.LOCAL]
    asyncio.run(app.poll())  # tick=2, alt=False -> off
    second = controller.buttons[Tab.LOCAL]

    assert first == 20
    assert second == 0


def test_render_healthy_button_is_steady_not_blinking():
    app, controller, *_ = make_app(
        remote_agents=[AgentInfo("r1:p1", "claude", AgentState.WORKING)],
        default_tab="remote",
    )

    asyncio.run(app.poll())
    first = controller.buttons[Tab.REMOTE]
    asyncio.run(app.poll())
    second = controller.buttons[Tab.REMOTE]

    assert first == second == 100  # active + healthy stays fixed "on", no blink


def test_on_button_event_switches_active_tab_and_rerenders_without_polling():
    app, controller, *_ = make_app(
        local_agents=[AgentInfo("l1:p1", "claude", AgentState.IDLE)],
        remote_agents=[AgentInfo("r1:p1", "claude", AgentState.DONE)],
        default_tab="remote",
    )
    asyncio.run(app.poll())

    asyncio.run(app._on_button_event(Tab.LOCAL))

    assert controller.leds[0] == AgentState.IDLE  # now showing local
    assert controller.buttons[Tab.LOCAL] == 100  # healthy + active -> on, regardless of alt
    assert controller.buttons[Tab.REMOTE] == 0  # healthy + inactive -> off, regardless of alt


def test_on_pad_event_uses_active_tab_adapter():
    app, _controller, local_adapter, remote_adapter, focus = make_app(
        local_agents=[AgentInfo("l1:p1", "claude", AgentState.WORKING)],
        remote_agents=[AgentInfo("r1:p1", "claude", AgentState.WORKING)],
        default_tab="local",
    )
    asyncio.run(app.poll())

    asyncio.run(app._on_pad_event(0))

    assert local_adapter.focused == ["l1:p1"]
    assert remote_adapter.focused == []
    assert focus.raised == 1


def test_on_pad_event_ignores_empty_slot():
    app, *_ = make_app()

    asyncio.run(app._on_pad_event(0))  # must not raise


def test_on_pad_event_leg_failure_does_not_affect_other_leg():
    class FailingAdapter(StubAdapter):
        def focus_agent(self, pane_id):
            raise RuntimeError("down")

    controller = StubController()
    focus = StubFocus()
    app = BridgeApp(
        make_config("local"), controller,
        FailingAdapter([AgentInfo("l1:p1", "claude", AgentState.WORKING)]),
        StubAdapter([]),
        focus,
    )
    asyncio.run(app.poll())

    asyncio.run(app._on_pad_event(0))  # must not raise despite the focus leg failing

    assert focus.raised == 1


def test_on_pad_dedups_repeated_note_on_until_note_off(monkeypatch):
    scheduled = []

    def fake_schedule(coro, loop):
        scheduled.append(coro)
        coro.close()

    monkeypatch.setattr("herdr_midi.app.asyncio.run_coroutine_threadsafe", fake_schedule)
    app, *_ = make_app()
    app._loop = object()  # any non-None sentinel; run_coroutine_threadsafe is stubbed

    app._on_pad(0, True)
    app._on_pad(0, True)  # repeated press ignored
    app._on_pad(0, False)  # release clears the guard
    app._on_pad(0, True)  # press again now schedules

    assert len(scheduled) == 2


def test_on_button_dedups_repeated_note_on_until_note_off(monkeypatch):
    scheduled = []

    def fake_schedule(coro, loop):
        scheduled.append(coro)
        coro.close()

    monkeypatch.setattr("herdr_midi.app.asyncio.run_coroutine_threadsafe", fake_schedule)
    app, *_ = make_app()
    app._loop = object()

    app._on_button(Tab.LOCAL, True)
    app._on_button(Tab.LOCAL, True)  # repeated press ignored
    app._on_button(Tab.LOCAL, False)  # release clears the guard
    app._on_button(Tab.LOCAL, True)  # press again now schedules

    assert len(scheduled) == 2


def test_run_opens_controller_with_both_callbacks_and_closes_on_cancel():
    app, controller, *_ = make_app()

    async def scenario():
        task = asyncio.create_task(app.run())
        await asyncio.sleep(0.05)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())

    assert controller.opened_with == (app._on_pad, app._on_button)
    assert controller.closed is True
    assert controller.all_off_called is True
    # the poll pool was shut down: submitting further work must be refused
    try:
        app._poll_pool.submit(lambda: None)
        shutdown = False
    except RuntimeError:
        shutdown = True
    assert shutdown is True
