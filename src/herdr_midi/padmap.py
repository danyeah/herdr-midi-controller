import logging

log = logging.getLogger(__name__)

MAX_SLOTS = 16


class PadMap:
    def __init__(self):
        self._slots: dict[str, int] = {}

    def update(self, pane_ids: list[str]) -> dict[str, int]:
        current = set(pane_ids)
        for pane_id in list(self._slots):
            if pane_id not in current:
                del self._slots[pane_id]
        used = set(self._slots.values())
        free = sorted(set(range(MAX_SLOTS)) - used)
        for pane_id in pane_ids:
            if pane_id in self._slots:
                continue
            if not free:
                log.warning("Troppi agenti attivi: %s non ha uno slot libero", pane_id)
                continue
            self._slots[pane_id] = free.pop(0)
        return dict(self._slots)
