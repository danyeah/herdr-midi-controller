import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock

from .models import AgentInfo, AgentState, Tab
from .padmap import PadMap

log = logging.getLogger(__name__)

_STATUS_PRIORITY = ("blocked", "done", "working", "idle", "unknown")


def aggregate_status_key(agents: list[AgentInfo]) -> str:
    if not agents:
        return "off"
    present = {agent.state.value for agent in agents}
    for key in _STATUS_PRIORITY:
        if key in present:
            return key
    return "off"


@dataclass(frozen=True, slots=True)
class SourceState:
    agents: dict[int, AgentInfo]
    working_count: int
    status_key: str
    failed: bool

    @staticmethod
    def empty() -> "SourceState":
        return SourceState({}, 0, "off", False)


class BridgeApp:
    def __init__(self, config, controller, local_adapter, remote_adapter, focus) -> None:
        self.config, self.controller, self.focus = config, controller, focus
        self._adapters = {Tab.LOCAL: local_adapter, Tab.REMOTE: remote_adapter}
        self._pad_maps = {Tab.LOCAL: PadMap(), Tab.REMOTE: PadMap()}
        self._sources: dict[Tab, SourceState] = {Tab.LOCAL: SourceState.empty(), Tab.REMOTE: SourceState.empty()}
        self._active_tab = Tab(config.herdr.default_tab)
        self._pressed_pads: set[int] = set()
        self._pressed_buttons: set[Tab] = set()
        self._lock = Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tick = 0
        # Two workers: local and remote polls run truly concurrently each
        # tick, kept separate from the default to_thread pool used by tap
        # legs so a tap storm can never starve LED refresh.
        self._poll_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="herdr-poll")

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            self.controller.open(self._on_pad, self._on_button)
            self.controller.all_off()
            while True:
                await self.poll()
                await asyncio.sleep(self.config.herdr.poll_interval_seconds)
        finally:
            self._poll_pool.shutdown(wait=False)
            self.controller.close()

    async def poll(self) -> None:
        local_state, remote_state = await asyncio.gather(self._poll_source(Tab.LOCAL), self._poll_source(Tab.REMOTE))
        with self._lock:
            self._sources[Tab.LOCAL] = local_state
            self._sources[Tab.REMOTE] = remote_state
        self._render()

    async def _poll_source(self, tab: Tab) -> SourceState:
        adapter = self._adapters[tab]
        with self._lock:
            previous = self._sources[tab]
        try:
            loop = asyncio.get_running_loop()
            agents = await loop.run_in_executor(self._poll_pool, adapter.list_agents)
        except Exception as exc:  # noqa: BLE001 - keep the hardware bridge alive on adapter failures
            log.error("Impossibile leggere herdr (%s): %s", tab.value, exc)
            return SourceState(previous.agents, previous.working_count, "error", True)
        pad_map = self._pad_maps[tab]
        slot_of = pad_map.update([agent.pane_id for agent in agents])
        by_pane = {agent.pane_id: agent for agent in agents}
        occupied = {slot: by_pane[pane_id] for pane_id, slot in slot_of.items()}
        working = sum(info.state == AgentState.WORKING for info in occupied.values())
        return SourceState(occupied, working, aggregate_status_key(agents), False)

    def _render(self) -> None:
        with self._lock:
            active = self._active_tab
            sources = dict(self._sources)
        state = sources[active]
        # safe unlocked: _render only ever runs on the event-loop thread (directly from
        # poll(), or via _on_button_event() scheduled with run_coroutine_threadsafe),
        # never concurrently from two threads.
        self._tick += 1
        alt = bool(self._tick % 2)
        error_velocity = self.config.midi.led_velocities.get("error", 6)
        for slot in range(16):
            info = state.agents.get(slot)
            if state.failed and info is not None:
                self.controller.set_raw(slot, error_velocity)
            else:
                self.controller.set_led(slot, info.state if info else AgentState.EMPTY, alt)
        self.controller.set_display(state.working_count)
        # buttons are single-color LEDs (no palette): status is conveyed only by
        # blink (blocked/error) vs steady, active tab by full brightness vs dim/off.
        on = self.config.midi.button_led_velocities.get("on", 0)
        off = self.config.midi.button_led_velocities.get("off", 0)
        dim = self.config.midi.button_led_velocities.get("dim", 0)
        for tab, source in sources.items():
            is_active = tab == active
            if source.status_key in ("blocked", "error"):
                velocity = (on if is_active else dim) if alt else off
            else:
                velocity = on if is_active else off
            self.controller.set_button_raw(tab, velocity)

    def _on_pad(self, slot, pressed) -> None:
        if self._loop is None:
            return
        with self._lock:
            if pressed:
                if slot in self._pressed_pads:
                    return
                self._pressed_pads.add(slot)
            else:
                self._pressed_pads.discard(slot)
                return
        asyncio.run_coroutine_threadsafe(self._on_pad_event(slot), self._loop)

    async def _on_pad_event(self, slot) -> None:
        with self._lock:
            active = self._active_tab
            info = self._sources[active].agents.get(slot)
            adapter = self._adapters[active]
        if info is None:
            return
        await asyncio.gather(self._focus_agent(adapter, info.pane_id), self._raise_desktop())

    async def _focus_agent(self, adapter, pane_id) -> None:
        try:
            await asyncio.to_thread(adapter.focus_agent, pane_id)
        except Exception as exc:  # noqa: BLE001 - a failed leg must not affect the other leg
            log.error("Impossibile impostare il focus herdr su %s: %s", pane_id, exc)

    async def _raise_desktop(self) -> None:
        try:
            await asyncio.to_thread(self.focus.raise_window)
        except Exception as exc:  # noqa: BLE001 - a failed leg must not affect the other leg
            log.error("Impossibile attivare la finestra desktop: %s", exc)

    def _on_button(self, tab: Tab, pressed) -> None:
        if self._loop is None:
            return
        with self._lock:
            if pressed:
                if tab in self._pressed_buttons:
                    return
                self._pressed_buttons.add(tab)
            else:
                self._pressed_buttons.discard(tab)
                return
        asyncio.run_coroutine_threadsafe(self._on_button_event(tab), self._loop)

    async def _on_button_event(self, tab: Tab) -> None:
        with self._lock:
            self._active_tab = tab
        self._render()
