from herdr_midi.config import MidiConfig
from herdr_midi.midi import F1Controller
from herdr_midi.models import AgentState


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

    assert len(controller._output.messages) == 16
    assert all(message.velocity == 0 for message in controller._output.messages)
