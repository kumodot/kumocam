"""Short UI sounds, played with what the system already has (no extra
libraries). The files come from packaging/make_sounds.py."""

from __future__ import annotations

import os
import sys

from .settings_tab import get_bool_setting

_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "assets", "sounds")


def play(name: str) -> None:
    """name: 'fanfare' | 'connect' | 'scan' | 'error' | 'click'.
    Never blocks and never raises: a missing sound must not break the app."""
    if not get_bool_setting("sounds", True):
        return
    path = os.path.join(_DIR, f"{name}.wav")
    try:
        if os.name == "nt":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC
                               | winsound.SND_NODEFAULT)
        else:
            import subprocess
            player = "afplay" if sys.platform == "darwin" else "aplay"
            subprocess.Popen([player, path], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    except (OSError, RuntimeError):
        pass
