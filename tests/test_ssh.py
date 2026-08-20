import subprocess

from herdr_midi.ssh import reset_mux, run_local, run_remote


def test_run_remote_builds_multiplexed_argv(monkeypatch, tmp_path):
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(argv, 0, stdout="{}", stderr="")

    monkeypatch.setenv("TMPDIR", str(tmp_path) + "/")
    monkeypatch.setattr(subprocess, "run", fake_run)

    result = run_remote("dab0x1", ["herdr", "agent", "list"], timeout=2.0)

    argv = captured["argv"]
    assert argv[0] == "ssh"
    assert "ControlMaster=auto" in argv
    assert "BatchMode=yes" in argv
    assert "ConnectTimeout=5" in argv
    assert any(opt.startswith("ControlPath=") and str(tmp_path) in opt for opt in argv)
    assert argv[-4:] == ["dab0x1", "herdr", "agent", "list"]
    assert captured["kwargs"]["timeout"] == 2.0
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["text"] is True
    assert result.returncode == 0


def test_reset_mux_deletes_control_socket(monkeypatch, tmp_path):
    monkeypatch.setenv("TMPDIR", str(tmp_path) + "/")
    control_path = tmp_path / "herdr-midi-mux"
    control_path.write_text("")

    reset_mux()

    assert not control_path.exists()


def test_reset_mux_is_noop_when_socket_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("TMPDIR", str(tmp_path) + "/")

    reset_mux()  # must not raise


def test_run_local_expands_home_and_skips_ssh(monkeypatch, tmp_path):
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(argv, 0, stdout="{}", stderr="")

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", fake_run)

    result = run_local(["~/.local/bin/herdr", "agent", "list"], timeout=2.0)

    assert captured["argv"] == [str(tmp_path / ".local/bin/herdr"), "agent", "list"]
    assert captured["kwargs"]["timeout"] == 2.0
    assert captured["kwargs"]["capture_output"] is True
    assert captured["kwargs"]["text"] is True
    assert result.returncode == 0
