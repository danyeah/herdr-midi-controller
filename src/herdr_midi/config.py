import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MidiConfig:
    input_port_contains: str
    output_port_contains: str
    channel: int
    display_cc: int | None
    pad_notes: tuple[int, ...]
    led_velocities: dict[str, int]
    led_velocities_blink: dict[str, int]
    button_notes: dict[str, int]
    button_led_velocities: dict[str, int]
    button_led_velocities_dim: dict[str, int]


@dataclass(frozen=True)
class HerdrSourceConfig:
    adapter: str
    ssh_target: str
    command: str
    poll_timeout_seconds: float
    focus_timeout_seconds: float
    failures_before_reconnect: int


@dataclass(frozen=True)
class HerdrConfig:
    local: HerdrSourceConfig
    remote: HerdrSourceConfig
    poll_interval_seconds: float
    default_tab: str


@dataclass(frozen=True)
class DesktopConfig:
    app_name: str
    raise_timeout_seconds: float


@dataclass(frozen=True)
class AppConfig:
    midi: MidiConfig
    herdr: HerdrConfig
    desktop: DesktopConfig


def _load_herdr_source(raw: dict, name: str) -> HerdrSourceConfig:
    poll_timeout = float(raw.get("poll_timeout_seconds", 2.0))
    if poll_timeout <= 0:
        raise ValueError(f"herdr.{name}.poll_timeout_seconds deve essere positivo")
    focus_timeout = float(raw.get("focus_timeout_seconds", 5.0))
    if focus_timeout <= 0:
        raise ValueError(f"herdr.{name}.focus_timeout_seconds deve essere positivo")
    failures_before_reconnect = int(raw.get("failures_before_reconnect", 3))
    if failures_before_reconnect < 1:
        raise ValueError(f"herdr.{name}.failures_before_reconnect deve essere almeno 1")
    adapter = str(raw.get("adapter", "local" if name == "local" else "ssh"))
    if adapter not in ("local", "ssh", "mock"):
        raise ValueError(f'herdr.{name}.adapter deve essere "local", "ssh" o "mock"')
    return HerdrSourceConfig(
        adapter,
        str(raw.get("ssh_target", "")),
        str(raw.get("command", "")),
        poll_timeout,
        focus_timeout,
        failures_before_reconnect,
    )


def load_config(path: Path) -> AppConfig:
    if not path.exists():
        raise FileNotFoundError(f"Configurazione non trovata: {path}")
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    midi, herdr, desktop = raw["midi"], raw["herdr"], raw.get("desktop", {})

    channel = int(midi.get("channel", 0))
    if not 0 <= channel <= 15:
        raise ValueError("midi.channel deve essere compreso tra 0 e 15")
    display_cc_raw = midi.get("display_cc")
    display_cc = int(display_cc_raw) if display_cc_raw is not None else None
    if display_cc is not None and not 0 <= display_cc <= 127:
        raise ValueError("midi.display_cc deve essere compreso tra 0 e 127")
    notes = tuple(int(n) for n in midi["pad_notes"])
    if len(notes) != 16 or len(set(notes)) != 16:
        raise ValueError("midi.pad_notes deve contenere 16 note uniche")
    if not all(0 <= n <= 127 for n in notes):
        raise ValueError("midi.pad_notes deve contenere valori MIDI validi (0-127)")
    velocities = {str(k): int(v) for k, v in midi["led_velocities"].items()}
    blink = {str(k): int(v) for k, v in midi.get("led_velocities_blink", {}).items()}

    button_notes = {str(k): int(v) for k, v in midi["button_notes"].items()}
    if set(button_notes) != {"local", "remote"}:
        raise ValueError('midi.button_notes deve avere esattamente le chiavi "local" e "remote"')
    if len(set(button_notes.values())) != 2:
        raise ValueError("midi.button_notes deve avere due note diverse")
    if set(button_notes.values()) & set(notes):
        raise ValueError("midi.button_notes non può sovrapporsi a midi.pad_notes")
    if not all(0 <= n <= 127 for n in button_notes.values()):
        raise ValueError("midi.button_notes deve contenere valori MIDI validi (0-127)")
    button_velocities = {str(k): int(v) for k, v in midi.get("button_led_velocities", {}).items()}
    button_velocities_dim = {str(k): int(v) for k, v in midi.get("button_led_velocities_dim", {}).items()}

    poll_interval = float(herdr.get("poll_interval_seconds", 0.5))
    if poll_interval <= 0:
        raise ValueError("herdr.poll_interval_seconds deve essere positivo")
    default_tab = str(herdr.get("default_tab", "remote"))
    if default_tab not in ("local", "remote"):
        raise ValueError('herdr.default_tab deve essere "local" o "remote"')

    return AppConfig(
        MidiConfig(
            str(midi["input_port_contains"]),
            str(midi["output_port_contains"]),
            channel,
            display_cc,
            notes,
            velocities,
            blink,
            button_notes,
            button_velocities,
            button_velocities_dim,
        ),
        HerdrConfig(
            _load_herdr_source(herdr.get("local", {}), "local"),
            _load_herdr_source(herdr.get("remote", {}), "remote"),
            poll_interval,
            default_tab,
        ),
        DesktopConfig(
            str(desktop.get("app_name", "")),
            float(desktop.get("raise_timeout_seconds", 5.0)),
        ),
    )
