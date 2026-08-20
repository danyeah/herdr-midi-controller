import os
import subprocess
from pathlib import Path


def _control_path() -> str:
    tmpdir = os.environ.get("TMPDIR", "/tmp/")
    if not tmpdir.endswith("/"):
        tmpdir += "/"
    return f"{tmpdir}herdr-midi-mux"


def run_remote(target: str, command: list[str], timeout: float) -> subprocess.CompletedProcess:
    argv = [
        "ssh",
        "-o", "ControlMaster=auto",
        "-o", f"ControlPath={_control_path()}",
        "-o", "ControlPersist=2m",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=5",
        target,
        *command,
    ]
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)


def reset_mux() -> None:
    Path(_control_path()).unlink(missing_ok=True)


def run_local(command: list[str], timeout: float) -> subprocess.CompletedProcess:
    argv = [os.path.expanduser(command[0]), *command[1:]]
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
