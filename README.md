# herdr-midi-controller

A macOS bridge between a **Native Instruments Traktor Kontrol F1** and a **herdr** server: it turns the F1's 16 pads into a live status board for AI coding agents and lets you tap a pad to switch focus to that agent.

herdr's agent list is the single source of truth — there is no local registry, no persistence, nothing to keep in sync. Every poll cycle reads the remote server's current agent list over SSH, paints the pads, and updates the two-digit display with the count of agents currently `working`. Tapping a pad focuses that agent in herdr and raises your terminal app.

```
┌─ Mac ──────────────────────────────────────────────┐
│  herdr-midi run                                    │
│  ├── F1Controller (mido)  ←→  Traktor F1 (USB)     │
│  ├── HerdrAdapter ── ssh <host> herdr agent ... ───┼──→ remote host: herdr server
│  └── DesktopFocus (osascript "activate")           │
└────────────────────────────────────────────────────┘
```

## Status

Implemented:

- Kontrol F1 MIDI input and output;
- 16 pad slots with sticky assignment (an agent keeps its pad across polls; a departed agent frees its slot for the next new one);
- count of `working` agents on the configurable two-digit display;
- periodic state refresh over multiplexed SSH, LED shutdown on exit (including on SIGTERM, not just Ctrl-C), and adapter-failure indication (occupied pads paint red, last-known layout is preserved, auto-recovers on the next successful poll);
- a mock adapter for local testing without SSH or hardware;
- tap-to-focus: pressing a pad both switches herdr's focus to that agent and raises the configured desktop app, as two independent legs — one failing never blocks the other;
- CLI commands for listing MIDI ports, monitoring raw MIDI messages, and a hardware self-test.

46 automated tests cover configuration, state parsing, MIDI I/O logic, the sticky pad-slot algorithm, the poll/dispatch loop's concurrency behavior, and CLI wiring — run with mocked adapters and stubbed transports, not live hardware or a live herdr daemon.

## Requirements

- macOS;
- Python 3.11+;
- a Traktor Kontrol F1 exposed as a MIDI device;
- SSH access to a host running `herdr`, with key auth configured non-interactively (`BatchMode=yes` must succeed);
- [`uv`](https://github.com/astral-sh/uv) (or any Python env manager — `uv` is just what these instructions use).

## Installation

```bash
uv venv --python 3.12 .venv
uv pip install -e ".[dev]"
cp config.example.toml config.toml
```

`config.toml` is gitignored — it's machine-specific (SSH target, pad note numbers calibrated to your specific hardware/template, desktop app name).

## Kontrol F1 calibration

**The pad note numbers are not portable across setups.** They depend on whatever MIDI template is currently loaded on your F1 (via Native Instruments Controller Editor) — `config.example.toml`'s `pad_notes = [0..15]` is a starting point, not a guarantee.

Find your F1's real note numbers before anything else:

```bash
.venv/bin/herdr-midi list-midi        # confirm the port names
.venv/bin/herdr-midi monitor-midi     # press pads one by one, note what prints
```

Each pad press prints a `note_on`/`note_off` pair like:

```
note_on channel=0 note=10 velocity=127 time=0
note_on channel=0 note=10 velocity=0 time=0
```

Copy the 16 note numbers into `config.toml`'s `pad_notes`, in the physical order you want them to map to slots 0–15 (top-left to bottom-right is the natural choice). Also confirm `channel` matches (`channel=0` in the printed message means MIDI channel 1 in most editors' 1-indexed display — Controller Editor's "Channel" field there should read `1`).

If pads light up in the wrong colors, or don't light at all even though `herdr-midi doctor` and `list-midi` both run without error: this note-number mismatch is almost always the cause, not a bug in the code. A stale/incorrect `pad_notes` list means the app is sending LED updates to note numbers that don't correspond to any real pad in the currently active hardware template.

The display uses Control Change 41 by default (`display_cc = 41`) — omit it to disable the display output entirely.

## Configuration

See `config.example.toml` for every field. Key sections:

- `[midi]` — port name matching, channel, pad notes (see calibration above), LED velocities per agent state, and which states blink (alternate-frame velocity table).
- `[herdr]` — `adapter = "ssh"` (real) or `"mock"` (canned test data), SSH target, remote `herdr` binary path, poll interval, per-call timeouts, and the consecutive-failure threshold before the multiplexed SSH connection is torn down and re-established fresh.
- `[desktop]` — which app to raise on pad tap (`osascript activate`); set to `""` to disable that leg entirely.

One fixed point, not configurable: the `working` state is always blue. Every other LED color is a config default you can retune.

## Usage

```bash
.venv/bin/herdr-midi run            # real herdr adapter over SSH
.venv/bin/herdr-midi run --mock     # canned agent data, no SSH needed
.venv/bin/herdr-midi list-midi      # list available MIDI port names
.venv/bin/herdr-midi monitor-midi   # print raw MIDI messages (see calibration above)
.venv/bin/herdr-midi doctor         # cycle all 16 pads through every state color + count 1-16 on the display
```

Add `--config path/to/file.toml` to point at a config file other than `config.toml`, and `--verbose` for debug-level logging.

### Finder / Spotlight launcher

`herdr-midi.command` runs `herdr-midi run` from a double-click or Spotlight search — no terminal typing needed. It copies `config.example.toml` to `config.toml` automatically on first run if one doesn't exist yet (you'll still need to calibrate `pad_notes` per the section above).

## Reliability notes

- Every SSH/osascript call has a hard timeout; a hung SSH connection cannot freeze LED updates (polling runs on a dedicated single-worker thread, isolated from pad-tap dispatch) or block MIDI input handling.
- After N consecutive poll failures (default 3), the multiplexed SSH control socket is deleted so the next attempt gets a fresh handshake — self-healing with no extra backoff beyond the normal poll interval.
- Ctrl-C and SIGTERM both trigger the same clean shutdown: all LEDs blank and the display zeroes before exit.
- User-facing log and error messages are in Italian; everything else (code, comments, this README) is in English.

## Development

```bash
uv pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/ruff check .
.venv/bin/mypy src
```
