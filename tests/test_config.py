from pathlib import Path

from herdr_midi.config import load_config


def test_example_config_loads():
    config = load_config(Path("config.example.toml"))

    assert len(config.midi.pad_notes) == 16
    assert config.midi.channel == 0
    assert config.midi.display_cc == 41
    assert config.midi.led_velocities["working"] == 46
    assert config.midi.led_velocities_blink["blocked"] == 0
    assert config.midi.button_notes == {"local": 16, "remote": 17}
    assert config.midi.button_led_velocities["working"] == 46
    assert config.midi.button_led_velocities_dim["working"] == 22

    assert config.herdr.poll_interval_seconds == 0.5
    assert config.herdr.default_tab == "remote"
    assert config.herdr.local.adapter == "local"
    assert config.herdr.local.command == "~/.local/bin/herdr"
    assert config.herdr.remote.adapter == "ssh"
    assert config.herdr.remote.ssh_target == "dab0x1"
    assert config.herdr.remote.command == "~/.local/bin/herdr"
    assert config.herdr.remote.failures_before_reconnect == 3

    assert config.desktop.app_name == "Ghostty"
    assert config.desktop.raise_timeout_seconds == 5.0


def test_missing_config_raises_file_not_found():
    try:
        load_config(Path("does-not-exist.toml"))
        raised = False
    except FileNotFoundError:
        raised = True
    assert raised


def test_default_tab_must_be_local_or_remote(tmp_path):
    bad = tmp_path / "config.toml"
    bad.write_text("""
[midi]
input_port_contains = "x"
output_port_contains = "x"
pad_notes = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15]
button_notes = { local = 16, remote = 17 }
[midi.led_velocities]
[herdr]
default_tab = "bogus"
[herdr.local]
[herdr.remote]
""")
    try:
        load_config(bad)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_button_notes_must_not_overlap_pad_notes(tmp_path):
    bad = tmp_path / "config.toml"
    bad.write_text("""
[midi]
input_port_contains = "x"
output_port_contains = "x"
pad_notes = [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15]
button_notes = { local = 0, remote = 17 }
[midi.led_velocities]
[herdr]
[herdr.local]
[herdr.remote]
""")
    try:
        load_config(bad)
        raised = False
    except ValueError:
        raised = True
    assert raised
