import mido

from herdr_midi.config import MidiConfig
from herdr_midi.midi import F1Controller
from herdr_midi.models import AgentState, Tab


class StubOutput:
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)


def make_config(**overrides):
    defaults = {
        "input_port_contains": "in",
        "output_port_contains": "out",
        "channel": 0,
        "display_cc": 41,
        "pad_notes": tuple(range(16)),
        "led_velocities": {},
        "led_velocities_blink": {},
        "button_notes": {"local": 16, "remote": 17},
        "button_led_velocities": {},
        "button_led_velocities_dim": {},
    }
    defaults.update(overrides)
    return MidiConfig(**defaults)


def test_display_uses_configured_control_change():
    controller = object.__new__(F1Controller)
    controller.config = make_config()
    controller._output = StubOutput()

    controller.set_display(3)

    message = controller._output.messages[0]
    assert message.type == "control_change"
    assert message.channel == 0
    assert message.control == 41
    assert message.value == 3


def test_blink_states_alternate_velocity():
    controller = object.__new__(F1Controller)
    controller.config = make_config(led_velocities={"blocked": 10, "working": 46}, led_velocities_blink={"blocked": 8})
    controller._output = StubOutput()

    controller.set_led(0, AgentState.BLOCKED, alt=False)
    controller.set_led(1, AgentState.BLOCKED, alt=True)
    controller.set_led(2, AgentState.WORKING, alt=True)

    velocities = [message.velocity for message in controller._output.messages]
    assert velocities == [10, 8, 46]  # states outside the blink table stay fixed


def test_set_raw_sends_note_on_with_exact_velocity():
    controller = object.__new__(F1Controller)
    controller.config = make_config(pad_notes=tuple(range(16)))
    controller._output = StubOutput()

    controller.set_raw(5, 42)

    message = controller._output.messages[0]
    assert message.type == "note_on"
    assert message.note == 5
    assert message.velocity == 42


def test_all_off_paints_every_slot_off():
    controller = object.__new__(F1Controller)
    controller.config = make_config(led_velocities={"off": 0})
    controller._output = StubOutput()

    controller.all_off()

    assert len(controller._output.messages) == 18  # 16 pads + 2 buttons
    assert all(message.velocity == 0 for message in controller._output.messages)


class _Message:
    def __init__(self, type, channel, note, velocity):
        self.type = type
        self.channel = channel
        self.note = note
        self.velocity = velocity


def test_open_dispatches_note_on_velocity_positive_as_press_and_filters_channel(monkeypatch):
    controller = object.__new__(F1Controller)
    controller.config = make_config(channel=0, pad_notes=tuple(range(10, 26)), button_notes={"local": 30, "remote": 31})
    controller.output_name = "F1 out"
    controller.input_name = "F1 in"
    controller._note_to_slot = {note: slot for slot, note in enumerate(controller.config.pad_notes)}
    controller._note_to_tab = {note: Tab(name) for name, note in controller.config.button_notes.items()}

    captured = {}
    monkeypatch.setattr(mido, "open_output", lambda name: StubOutput())

    def fake_open_input(name, callback):
        captured["on_message"] = callback
        return object()

    monkeypatch.setattr(mido, "open_input", fake_open_input)

    received_pads, received_buttons = [], []
    controller.open(
        lambda slot, pressed: received_pads.append((slot, pressed)),
        lambda tab, pressed: received_buttons.append((tab, pressed)),
    )

    on_message = captured["on_message"]
    on_message(_Message("note_on", 0, 10, 100))  # slot 0 press
    on_message(_Message("note_on", 0, 10, 0))  # velocity 0 note_on means release
    on_message(_Message("note_off", 0, 11, 64))  # slot 1 release
    on_message(_Message("note_on", 1, 12, 100))  # wrong channel, filtered out
    on_message(_Message("control_change", 0, 10, 100))  # wrong type, filtered out
    on_message(_Message("note_on", 0, 999, 100))  # unmapped note, filtered out
    on_message(_Message("note_on", 0, 30, 100))  # local button press
    on_message(_Message("note_off", 0, 31, 64))  # remote button release

    assert received_pads == [(0, True), (0, False), (1, False)]
    assert received_buttons == [(Tab.LOCAL, True), (Tab.REMOTE, False)]


def test_close_blanks_leds_then_zeroes_display_then_closes_ports():
    order = []

    class RecordingOutput:
        def send(self, message):
            order.append(("send", message.type))

        def close(self):
            order.append(("output_close",))

    class RecordingInput:
        def close(self):
            order.append(("input_close",))

    controller = object.__new__(F1Controller)
    controller.config = make_config(led_velocities={"off": 0})
    controller._output = RecordingOutput()
    controller._input = RecordingInput()

    controller.close()

    # all_off() sends 16 pad + 2 button note_on messages, then set_display(0)
    # sends one control_change, then the input port closes, then the output.
    assert order[:18] == [("send", "note_on")] * 18
    assert order[18] == ("send", "control_change")
    assert order[19:] == [("input_close",), ("output_close",)]


def test_set_button_led_uses_bright_table_when_active():
    controller = object.__new__(F1Controller)
    controller.config = make_config(button_notes={"local": 16, "remote": 17}, button_led_velocities={"working": 46}, button_led_velocities_dim={"working": 22})
    controller._output = StubOutput()

    controller.set_button_led(Tab.REMOTE, "working", active=True)

    message = controller._output.messages[0]
    assert message.note == 17
    assert message.velocity == 46


def test_set_button_led_uses_dim_table_when_inactive():
    controller = object.__new__(F1Controller)
    controller.config = make_config(button_notes={"local": 16, "remote": 17}, button_led_velocities={"working": 46}, button_led_velocities_dim={"working": 22})
    controller._output = StubOutput()

    controller.set_button_led(Tab.LOCAL, "working", active=False)

    message = controller._output.messages[0]
    assert message.note == 16
    assert message.velocity == 22
