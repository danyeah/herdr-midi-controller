import subprocess

from herdr_midi.config import DesktopConfig
from herdr_midi.focus import GhosttyFocus


def test_raise_window_activates_configured_app(monkeypatch):
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    GhosttyFocus(DesktopConfig("Ghostty", raise_timeout_seconds=5.0), timeout_seconds=5.0).raise_window()

    assert captured["argv"] == ["osascript", "-e", 'tell application "Ghostty" to activate']
    assert captured["kwargs"]["timeout"] == 5.0
    assert captured["kwargs"]["check"] is False


def test_raise_window_is_noop_when_app_name_empty(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a))

    GhosttyFocus(DesktopConfig("", raise_timeout_seconds=5.0), timeout_seconds=5.0).raise_window()

    assert calls == []


def test_raise_window_propagates_timeout(monkeypatch):
    def raise_timeout(argv, **kwargs):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", raise_timeout)

    try:
        GhosttyFocus(DesktopConfig("Ghostty", raise_timeout_seconds=5.0), timeout_seconds=5.0).raise_window()
        raised = False
    except subprocess.TimeoutExpired:
        raised = True
    assert raised
