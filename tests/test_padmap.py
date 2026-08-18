import logging

from herdr_midi.padmap import PadMap


def test_new_agents_claim_lowest_free_slot():
    pad_map = PadMap()

    slots = pad_map.update(["w1:p1", "w2:p1"])

    assert slots == {"w1:p1": 0, "w2:p1": 1}


def test_survivors_keep_their_slot_across_polls():
    pad_map = PadMap()
    pad_map.update(["w1:p1", "w2:p1"])

    slots = pad_map.update(["w2:p1", "w3:p1"])

    assert slots["w2:p1"] == 1
    assert slots["w3:p1"] == 0  # w1's freed slot, the lowest free one


def test_departed_agent_frees_its_slot():
    pad_map = PadMap()
    pad_map.update(["w1:p1", "w2:p1"])

    slots = pad_map.update(["w2:p1"])

    assert slots == {"w2:p1": 1}


def test_over_capacity_agents_are_left_unmapped():
    pad_map = PadMap()
    pane_ids = [f"w{i}:p1" for i in range(17)]

    slots = pad_map.update(pane_ids)

    assert len(slots) == 16
    assert "w16:p1" not in slots


def test_restart_reshuffles_from_empty():
    pad_map = PadMap()
    pad_map.update(["w1:p1"])

    fresh = PadMap()
    slots = fresh.update(["w2:p1"])

    assert slots == {"w2:p1": 0}


def test_overflow_logs_warning_once_per_update_call(caplog):
    pad_map = PadMap()
    pane_ids = [f"w{i}:p1" for i in range(17)]

    with caplog.at_level(logging.WARNING):
        slots = pad_map.update(pane_ids)

    assert len(slots) == 16
    assert len(caplog.records) == 1
    assert "Troppi agenti attivi" in caplog.text
