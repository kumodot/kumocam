"""Start KumoCam in the background at login (per user, no admin needed).

Windows: HKCU Run key. macOS: LaunchAgent. Linux: XDG autostart file.
"""

from __future__ import annotations

import os
import plistlib
import sys
from typing import List

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NAME = "KumoCam"


def launch_command() -> List[str]:
    """Command that starts this very copy of the app in the background."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--background"]
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    python = sys.executable
    if os.name == "nt":
        windowless = os.path.join(os.path.dirname(python), "pythonw.exe")
        if os.path.exists(windowless):
            python = windowless
    return [python, os.path.join(root, "packaging", "run_kumocam.py"), "--background"]


def _quoted() -> str:
    return " ".join(f'"{a}"' if not a.startswith("--") else a
                    for a in launch_command())


def _file_path() -> str:
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/LaunchAgents/art.kumodot.kumocam.plist")
    return os.path.expanduser("~/.config/autostart/kumocam.desktop")


def set_enabled(enabled: bool) -> None:
    """Register or remove the login entry. Raises OSError on failure.
    Calling it again with True refreshes the path if the app was moved."""
    if os.name == "nt":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, _NAME, 0, winreg.REG_SZ, _quoted())
            else:
                try:
                    winreg.DeleteValue(key, _NAME)
                except FileNotFoundError:
                    pass
        return

    path = _file_path()
    if not enabled:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if sys.platform == "darwin":
        with open(path, "wb") as fh:
            plistlib.dump({"Label": "art.kumodot.kumocam",
                           "ProgramArguments": launch_command(),
                           "RunAtLoad": True}, fh)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("[Desktop Entry]\nType=Application\n"
                     f"Name={_NAME}\nExec={_quoted()}\n")
