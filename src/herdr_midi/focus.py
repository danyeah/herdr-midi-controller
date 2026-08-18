import subprocess

from .config import DesktopConfig


class GhosttyFocus:
    def __init__(self, config: DesktopConfig, timeout_seconds: float = 5.0):
        self.config = config
        self.timeout_seconds = timeout_seconds

    def raise_window(self) -> None:
        if not self.config.app_name:
            return
        subprocess.run(
            ["osascript", "-e", f'tell application "{self.config.app_name}" to activate'],
            check=False,
            timeout=self.timeout_seconds,
        )
