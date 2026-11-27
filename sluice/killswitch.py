"""Kill switch.

One action stops the run immediately, mid-step. The loop asks `should_stop()`
before every tool call, so a pending call is cancelled rather than finished.
Triggered three ways, all of them instant:

  - a sentinel file appearing on disk (works with nobody at the keyboard)
  - SIGINT (Ctrl-C)
  - stop() called in-process, which is what the demo uses
"""
from __future__ import annotations

import signal
from pathlib import Path


class KillSwitch:
    def __init__(self, stop_file: Path):
        self.stop_file = Path(stop_file)
        self._tripped = False
        self._reason = ""

    def arm(self) -> "KillSwitch":
        """Catch Ctrl-C as a stop rather than a crash."""
        try:
            signal.signal(signal.SIGINT, self._on_sigint)
        except ValueError:
            pass  # not on the main thread
        return self

    def _on_sigint(self, *_):
        self.stop("SIGINT")

    def stop(self, reason: str = "stop() called") -> None:
        self._tripped = True
        self._reason = reason

    def should_stop(self) -> bool:
        if self._tripped:
            return True
        if self.stop_file.exists():
            self._reason = f"sentinel file {self.stop_file}"
            return True
        return False

    @property
    def reason(self) -> str:
        return self._reason

    def clear(self) -> None:
        self._tripped = False
        self._reason = ""
        self.stop_file.unlink(missing_ok=True)
