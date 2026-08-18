from pathlib import Path

from herdr_midi.config import load_config


def test_example_config_loads():
    config = load_config(Path("config.example.toml"))

    assert len(config.midi.pad_notes) == 16
    assert config.midi.channel == 0
    assert config.midi.display_cc == 41
    assert config.midi.led_velocities["working"] == 46
    assert config.midi.led_velocities_blink["blocked"] == 0
    assert config.herdr.adapter == "ssh"
    assert config.herdr.ssh_target == "dab0x1"
    assert config.herdr.remote_command == "~/.local/bin/herdr"
    assert config.herdr.poll_interval_seconds == 0.5
    assert config.herdr.failures_before_reconnect == 3
    assert config.desktop.app_name == "Ghostty"


def test_missing_config_raises_file_not_found():
    try:
        load_config(Path("does-not-exist.toml"))
        raised = False
    except FileNotFoundError:
        raised = True
    assert raised
