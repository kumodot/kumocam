"""KumoCam - entry point.

The camera import companion, built for the DJI Osmo Pocket 4 / 4P:
Lightroom-style import that organizes photos, videos and panoramas into
date folders with metadata-driven renaming, D-Log conversion, panorama
stitching and geotagging.

Run with:  python -m kumocam.main
Tray only: python -m kumocam.main --background
"""

import os
import sys

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication


def _load_bundled_fonts() -> str:
    """Load the bundled fonts: Archivo (UI text, SIL OFL), Kumo Signal
    (titles) and Inter (fallback). Returns the UI family name."""
    fonts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "assets", "fonts")
    families_loaded = []
    if os.path.isdir(fonts_dir):
        for fname in sorted(os.listdir(fonts_dir)):
            if fname.lower().endswith((".otf", ".ttf")):
                font_id = QFontDatabase.addApplicationFont(
                    os.path.join(fonts_dir, fname))
                families = QFontDatabase.applicationFontFamilies(font_id)
                families_loaded += families
    for wanted in ("Archivo", "Inter"):
        if wanted in families_loaded:
            return wanted
    return ""


def make_app_font() -> QFont:
    family = _load_bundled_fonts()
    font = QFont()
    if family:
        font.setFamily(family)
    else:
        for fallback in ("Segoe UI", "SF Pro Text", "Helvetica Neue",
                         "Noto Sans", "Arial"):
            font.setFamily(fallback)
            if font.exactMatch():
                break
    font.setPointSize(10)
    return font


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("KumoCam")
    # Same base style everywhere: native ones repaint parts of the theme.
    app.setStyle("Fusion")

    # One running copy per user: a second launch just shows the first one.
    background = "--background" in sys.argv[1:]
    from .ui.controller import AppController, handed_to_running_copy
    if handed_to_running_copy(background):
        return 0
    from .ui.settings_tab import get_bool_setting
    if background and not (get_bool_setting("watch_camera", True)
                           and get_bool_setting("run_in_background", False)):
        return 0

    app.setFont(make_app_font())

    # Window/taskbar icon (Kumodot brand mark).
    from PySide6.QtGui import QIcon
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "assets", "kumocam.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    from .ui.settings_tab import apply_theme, get_str_setting, get_theme
    apply_theme(get_theme())

    # Load camera profiles (bundled + the user's profiles folder).
    from .core.profiles import load_profiles
    load_profiles(get_str_setting("profiles_folder"))

    controller = AppController(app, background)  # noqa: F841 (keep alive)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
