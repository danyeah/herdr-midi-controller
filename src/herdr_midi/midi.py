from collections.abc import Callable

import mido

from .config import MidiConfig
from .models import AgentState


def list_ports() -> tuple[list[str], list[str]]:
    return list(mido.get_input_names()), list(mido.get_output_names())


def _find(names, contains, kind):
    matches = [n for n in names if contains.lower() in n.lower()]
    if not matches:
        raise RuntimeError(f"Nessuna porta MIDI {kind} contiene {contains!r}. Disponibili: {names}")
    return matches[0]


class F1Controller:
    def __init__(self, config: MidiConfig):
        self.config = config
        inputs, outputs = list_ports()
        self.input_name = _find(inputs, config.input_port_contains, "input")
        self.output_name = _find(outputs, config.output_port_contains, "output")
        self._input = self._output = None
        self._note_to_slot = {note: slot for slot, note in enumerate(config.pad_notes)}

    def open(self, callback: Callable[[int, bool], None]):
        self._output = mido.open_output(self.output_name)

        def on_message(message):
            if getattr(message, "channel", None) != self.config.channel or message.type not in {"note_on", "note_off"}:
                return
            slot = self._note_to_slot.get(message.note)
            if slot is not None:
                callback(slot, message.type == "note_on" and message.velocity > 0)

        self._input = mido.open_input(self.input_name, callback=on_message)

    def set_raw(self, slot: int, velocity: int):
        """Send a velocity straight through, for calibrating the palette off the state mapping."""
        if self._output is None:
            return
        self._output.send(mido.Message("note_on", channel=self.config.channel, note=self.config.pad_notes[slot], velocity=velocity))

    def set_led(self, slot: int, state: AgentState, alt: bool = False):
        key = "off" if state == AgentState.EMPTY else state.value
        velocity = self.config.led_velocities_blink.get(key) if alt else None
        if velocity is None:
            velocity = self.config.led_velocities.get(key, 0)
        self.set_raw(slot, velocity)

    def set_display(self, value: int):
        if self._output is None or self.config.display_cc is None:
            return
        if not 0 <= value <= 127:
            raise ValueError("Il valore display deve essere compreso tra 0 e 127")
        self._output.send(
            mido.Message(
                "control_change",
                channel=self.config.channel,
                control=self.config.display_cc,
                value=value,
            )
        )

    def all_off(self):
        for slot in range(16):
            self.set_led(slot, AgentState.EMPTY)

    def close(self):
        if self._output:
            self.all_off()
            self.set_display(0)
        if self._input:
            self._input.close()
        if self._output:
            self._output.close()
