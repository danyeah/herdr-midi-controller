import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock

from .models import AgentInfo, AgentState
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
    def __init__(self, config, controller, adapter, focus) -> None:
        self.config, self.controller, self.adapter, self.focus = config, controller, adapter, focus
        self._pad_map = PadMap()
        self._agents: dict[int, AgentInfo] = {}
        self._pressed: set[int] = set()
        self._lock = Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tick = 0
        # Dedicated single-worker executor for poll(), kept separate from the
        # default to_thread pool used by pad-tap legs so a tap storm can never
        # starve LED refresh.
        self._poll_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="herdr-poll")

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            self.controller.open(self._on_pad)
            self.controller.all_off()
            while True:
                await self.poll()
                await asyncio.sleep(self.config.herdr.poll_interval_seconds)
        finally:
            self._poll_pool.shutdown(wait=False)
            self.controller.close()

    async def poll(self) -> None:
        try:
            loop = asyncio.get_running_loop()
            agents = await loop.run_in_executor(self._poll_pool, self.adapter.list_agents)
        except Exception as exc:  # noqa: BLE001 - keep the hardware bridge alive on adapter failures
            log.error("Impossibile leggere herdr: %s", exc)
            self._paint_error()
            return
        slot_of = self._pad_map.update([agent.pane_id for agent in agents])
        by_pane = {agent.pane_id: agent for agent in agents}
        with self._lock:
            self._agents = {slot: by_pane[pane_id] for pane_id, slot in slot_of.items()}
            occupied = dict(self._agents)
        self._tick += 1
        alt = bool(self._tick % 2)
        working = 0
        for slot in range(16):
            info = occupied.get(slot)
            self.controller.set_led(slot, info.state if info else AgentState.EMPTY, alt)
            working += info is not None and info.state == AgentState.WORKING
        self.controller.set_display(working)

    def _paint_error(self) -> None:
        error_velocity = self.config.midi.led_velocities.get("error", 6)
        with self._lock:
            occupied_slots = list(self._agents)
        for slot in occupied_slots:
            self.controller.set_raw(slot, error_velocity)

    def _on_pad(self, slot, pressed) -> None:
        if self._loop is None:
            return
        with self._lock:
            if pressed:
                if slot in self._pressed:
                    return
                self._pressed.add(slot)
            else:
                self._pressed.discard(slot)
                return
        asyncio.run_coroutine_threadsafe(self._on_pad_event(slot), self._loop)

    async def _on_pad_event(self, slot) -> None:
        with self._lock:
            info = self._agents.get(slot)
        if info is None:
            return
        await asyncio.gather(self._focus_remote(info.pane_id), self._raise_desktop())

    async def _focus_remote(self, pane_id) -> None:
        try:
            await asyncio.to_thread(self.adapter.focus_agent, pane_id)
        except Exception as exc:  # noqa: BLE001 - a failed leg must not affect the other leg
            log.error("Impossibile impostare il focus herdr su %s: %s", pane_id, exc)

    async def _raise_desktop(self) -> None:
        try:
            await asyncio.to_thread(self.focus.raise_window)
        except Exception as exc:  # noqa: BLE001 - a failed leg must not affect the other leg
            log.error("Impossibile attivare la finestra desktop: %s", exc)
