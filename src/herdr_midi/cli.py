import argparse
import asyncio
import logging
import signal
import time
from pathlib import Path

import mido

from .adapter import HerdrAdapter, MockAdapter
from .app import BridgeApp
from .config import load_config
from .focus import GhosttyFocus
from .midi import F1Controller, list_ports
from .models import AgentState


def _on_sigterm(signum, frame):
    raise KeyboardInterrupt


def parser():
    p = argparse.ArgumentParser(prog="herdr-midi")
    p.add_argument("--config", type=Path, default=Path("config.toml"))
    p.add_argument("--verbose", action="store_true")
    s = p.add_subparsers(dest="command", required=True)
    r = s.add_parser("run")
    r.add_argument("--mock", action="store_true")
    s.add_parser("list-midi")
    s.add_parser("monitor-midi")
    s.add_parser("doctor")
    return p


def _build_adapter(source_config, mock: bool):
    if mock or source_config.adapter == "mock":
        return MockAdapter()
    return HerdrAdapter(source_config)


def main():
    args = parser().parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    if args.command == "list-midi":
        ins, outs = list_ports()
        print("Input MIDI:", *ins, sep="\n  - ")
        print("Output MIDI:", *outs, sep="\n  - ")
        return

    config = load_config(args.config)

    if args.command == "monitor-midi":
        names = [n for n in mido.get_input_names() if config.midi.input_port_contains.lower() in n.lower()]
        if not names:
            raise RuntimeError("Porta F1 non trovata")
        print(f"Ascolto {names[0]}. Ctrl-C per uscire.")
        with mido.open_input(names[0]) as port:
            for message in port:
                print(message)
        return

    if args.command == "doctor":
        ctl = F1Controller(config.midi)
        ctl.open(lambda *_: None, lambda *_: None)
        try:
            states = [AgentState.IDLE, AgentState.WORKING, AgentState.BLOCKED, AgentState.DONE, AgentState.UNKNOWN]
            for slot in range(16):
                ctl.set_led(slot, states[slot % len(states)])
                ctl.set_display(slot + 1)
                time.sleep(.08)
            time.sleep(1)
        finally:
            ctl.close()
        print("Test MIDI completato")
        return

    local_adapter = _build_adapter(config.herdr.local, args.mock)
    remote_adapter = _build_adapter(config.herdr.remote, args.mock)
    app = BridgeApp(
        config,
        F1Controller(config.midi),
        local_adapter,
        remote_adapter,
        GhosttyFocus(config.desktop, config.desktop.raise_timeout_seconds),
    )
    signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        asyncio.run(app.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
