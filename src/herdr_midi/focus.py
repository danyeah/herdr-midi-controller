import subprocess

from .config import DesktopConfig


class GhosttyFocus:
    def __init__(self, config: DesktopConfig):
        self.config = config

    def raise_window(self) -> None:
        if not self.config.app_name:
            return
        subprocess.run(
            ["osascript", "-e", f'tell application "{self.config.app_name}" to activate'],
            check=False,
            timeout=self.config.raise_timeout_seconds,
        )
