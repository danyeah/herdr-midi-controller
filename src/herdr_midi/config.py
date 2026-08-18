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


@dataclass(frozen=True)
class HerdrConfig:
    adapter: str
    ssh_target: str
    remote_command: str
    poll_interval_seconds: float
    poll_timeout_seconds: float
    focus_timeout_seconds: float
    failures_before_reconnect: int


@dataclass(frozen=True)
class DesktopConfig:
    app_name: str


@dataclass(frozen=True)
class AppConfig:
    midi: MidiConfig
    herdr: HerdrConfig
    desktop: DesktopConfig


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
    velocities = {str(k): int(v) for k, v in midi["led_velocities"].items()}
    blink = {str(k): int(v) for k, v in midi.get("led_velocities_blink", {}).items()}

    poll_interval = float(herdr.get("poll_interval_seconds", 0.5))
    if poll_interval <= 0:
        raise ValueError("herdr.poll_interval_seconds deve essere positivo")
    poll_timeout = float(herdr.get("poll_timeout_seconds", 2.0))
    if poll_timeout <= 0:
        raise ValueError("herdr.poll_timeout_seconds deve essere positivo")
    focus_timeout = float(herdr.get("focus_timeout_seconds", 5.0))
    if focus_timeout <= 0:
        raise ValueError("herdr.focus_timeout_seconds deve essere positivo")
    failures_before_reconnect = int(herdr.get("failures_before_reconnect", 3))
    if failures_before_reconnect < 1:
        raise ValueError("herdr.failures_before_reconnect deve essere almeno 1")

    return AppConfig(
        MidiConfig(
            str(midi["input_port_contains"]),
            str(midi["output_port_contains"]),
            channel,
            display_cc,
            notes,
            velocities,
            blink,
        ),
        HerdrConfig(
            str(herdr.get("adapter", "ssh")),
            str(herdr.get("ssh_target", "")),
            str(herdr.get("remote_command", "")),
            poll_interval,
            poll_timeout,
            focus_timeout,
            failures_before_reconnect,
        ),
        DesktopConfig(str(desktop.get("app_name", ""))),
    )
