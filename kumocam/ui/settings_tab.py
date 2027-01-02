"""Settings tab: user-adjustable thresholds and options, persisted via
QSettings so they survive between runs."""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

DEFAULTS = {
    "tiny_video_mb": 1.0,     # video under this = red (possibly corrupted)
    "tiny_photo_kb": 100,     # photo under this = red
    "huge_video_gb": 2.0,     # video over this = orange
}

THEMES = ["dark", "light"]


def get_setting(key: str) -> float:
    settings = QSettings("OsmoCompanion", "OsmoCompanion")
    try:
        return float(settings.value(f"thresholds/{key}", DEFAULTS[key]))
    except (TypeError, ValueError):
        return DEFAULTS[key]


def get_str_setting(key: str) -> str:
    settings = QSettings("OsmoCompanion", "OsmoCompanion")
    return str(settings.value(key, "") or "")


def get_bool_setting(key: str, default: bool) -> bool:
    settings = QSettings("OsmoCompanion", "OsmoCompanion")
    return settings.value(key, "true" if default else "false") in (True, "true")


def get_theme() -> str:
    settings = QSettings("OsmoCompanion", "OsmoCompanion")
    value = str(settings.value("theme", "dark"))
    return value if value in THEMES else "dark"


def apply_theme(variant: str) -> None:
    from .theme import get_qss
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(get_qss(variant))


def _form(parent: QWidget) -> QFormLayout:
    form = QFormLayout(parent)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    form.setHorizontalSpacing(16)
    return form


class SettingsTab(QWidget):
    watch_changed = Signal()   # camera watch / background options changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("OsmoCompanion", "OsmoCompanion")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(10)

        # --- Appearance ---------------------------------------------------
        appearance = QGroupBox("Appearance")
        af = _form(appearance)
        self.combo_theme = QComboBox()
        self.combo_theme.addItems(["Dark", "Light"])
        self.combo_theme.setCurrentIndex(THEMES.index(get_theme()))
        self.combo_theme.currentIndexChanged.connect(self._theme_changed)
        af.addRow("Theme:", self.combo_theme)
        self.chk_sounds = QCheckBox("Play sounds (camera connected, import finished, clicks)")
        self.chk_sounds.setChecked(get_bool_setting("sounds", True))
        self.chk_sounds.toggled.connect(self._sounds_toggled)
        af.addRow("Sound:", self.chk_sounds)
        layout.addWidget(appearance)

        # --- Camera connection --------------------------------------------
        camera = QGroupBox("Camera connection")
        cl = QVBoxLayout(camera)
        self.chk_watch = QCheckBox("Ask to import new files when an Osmo Pocket is plugged in")
        self.chk_watch.setChecked(get_bool_setting("watch_camera", True))
        self.chk_background = QCheckBox(
            "Start with the computer and wait in the system tray, so it also works "
            "when KumoCam is closed")
        self.chk_background.setChecked(get_bool_setting("run_in_background", False))
        self.chk_background.setEnabled(self.chk_watch.isChecked())
        self.chk_watch.toggled.connect(self._watch_toggled)
        self.chk_background.toggled.connect(self._watch_toggled)
        cl.addWidget(self.chk_watch)
        cl.addWidget(self.chk_background)
        layout.addWidget(camera)

        # --- Default folders ----------------------------------------------
        folders = QGroupBox("Default folders")
        ff = _form(folders)
        self.edit_default_target = self._folder_row(
            ff, "Default import target:", "default_target",
            "Every import goes here unless you pick another folder. "
            "Empty = remember the last used target.")
        self.edit_default_lut = self._folder_row(
            ff, "Default LUT folder:", "default_lut_folder",
            "Where your .cube LUT files live. The Convert tab looks here "
            "first. Download official LUTs from your camera maker's site "
            "(e.g. dji.com/lut) - they cannot be bundled with this app.")
        from ..core.profiles import bundled_dir
        self.edit_profiles = self._folder_row(
            ff, "Extra profiles folder:", "profiles_folder",
            "OPTIONAL. The app already ships camera profiles (DJI Osmo / "
            "Lumix / iPhone) in its own /profiles folder - those are always "
            "loaded, nothing to configure. Point this to a folder of extra "
            ".json profiles only if you want to add cameras or override the "
            "built-in ones (same \"id\" = override). Loaded at startup.",
            placeholder="(optional) built-in profiles are always loaded",
            extra_button=("Built-in...", self._open_bundled_profiles))
        hint = QLabel(f"Built-in profiles: {bundled_dir()}")
        hint.setProperty("kind", "dim")
        ff.addRow("", hint)
        layout.addWidget(folders)

        # --- FFmpeg ---------------------------------------------------------
        ffg = QGroupBox("FFmpeg")
        fl = QVBoxLayout(ffg)
        frow = QHBoxLayout()
        from ..core.converter import FFMPEG_EXE, FFMPEG_RECOMMENDED
        self.edit_ffmpeg = QLineEdit()
        self.edit_ffmpeg.setText(get_str_setting("ffmpeg_path"))
        self.edit_ffmpeg.setPlaceholderText(
            "(optional) empty = use the FFmpeg bundled with the app, then PATH")
        self.edit_ffmpeg.setToolTip(
            f"Point this to your own {FFMPEG_EXE} (or the folder that holds it) "
            "to use a full, up-to-date build. ffprobe must sit next to it. "
            f"Recommended: {FFMPEG_RECOMMENDED}, which includes the "
            "x264/x265 encoders.")
        self.edit_ffmpeg.editingFinished.connect(self._ffmpeg_edited)
        btn_ff = QPushButton("Browse...")
        btn_ff.clicked.connect(self._browse_ffmpeg)
        btn_ff_test = QPushButton("Test")
        btn_ff_test.clicked.connect(self._test_ffmpeg)
        frow.addWidget(self.edit_ffmpeg, stretch=1)
        frow.addWidget(btn_ff)
        frow.addWidget(btn_ff_test)
        fl.addLayout(frow)
        self.lbl_ffmpeg = QLabel("")
        self.lbl_ffmpeg.setWordWrap(True)
        fl.addWidget(self.lbl_ffmpeg)
        # Shown only when the active FFmpeg lacks x264: either a full FFmpeg
        # was found on this PC (one click to use it) or we point to a download.
        arow = QHBoxLayout()
        self.btn_use_detected = QPushButton("Use the FFmpeg found on this PC")
        self.btn_use_detected.clicked.connect(self._use_detected_ffmpeg)
        self.btn_get_ffmpeg = QPushButton("Get FFmpeg (download page)")
        self.btn_get_ffmpeg.clicked.connect(self._open_ffmpeg_site)
        arow.addWidget(self.btn_use_detected)
        arow.addWidget(self.btn_get_ffmpeg)
        arow.addStretch(1)
        fl.addLayout(arow)
        self._detected_ffmpeg = ""
        layout.addWidget(ffg)
        self._test_ffmpeg()

        # --- Import table columns -----------------------------------------
        cols_group = QGroupBox("Import table columns")
        cg = QHBoxLayout(cols_group)
        self._col_boxes = {}
        for label, key in [("Preview", "thumb"), ("Type", "type"), ("Original name", "original"),
                           ("New name", "new_name"), ("Date", "date"),
                           ("Resolution", "resolution"), ("FPS", "fps"),
                           ("Gamma", "gamma"), ("Camera", "camera"),
                           ("Size", "size"), ("Library", "library")]:
            box = QCheckBox(label)
            box.setChecked(self.settings.value(f"columns/{key}", "true") in (True, "true"))
            box.toggled.connect(
                lambda checked, k=key: self.settings.setValue(f"columns/{k}", checked))
            self._col_boxes[key] = box
            cg.addWidget(box)
        layout.addWidget(cols_group)

        group = QGroupBox("File size warnings (Import scan)")
        form = _form(group)

        self.spin_tiny_video = QDoubleSpinBox()
        self.spin_tiny_video.setRange(0.01, 100.0)
        self.spin_tiny_video.setDecimals(2)
        self.spin_tiny_video.setSuffix(" MB")
        self.spin_tiny_video.setValue(get_setting("tiny_video_mb"))
        form.addRow("Flag videos SMALLER than (red, possibly corrupted):",
                    self.spin_tiny_video)

        self.spin_tiny_photo = QSpinBox()
        self.spin_tiny_photo.setRange(1, 10_000)
        self.spin_tiny_photo.setSuffix(" KB")
        self.spin_tiny_photo.setValue(int(get_setting("tiny_photo_kb")))
        form.addRow("Flag photos SMALLER than (red, possibly corrupted):",
                    self.spin_tiny_photo)

        self.spin_huge_video = QDoubleSpinBox()
        self.spin_huge_video.setRange(0.1, 500.0)
        self.spin_huge_video.setDecimals(1)
        self.spin_huge_video.setSuffix(" GB")
        self.spin_huge_video.setValue(get_setting("huge_video_gb"))
        form.addRow("Flag videos LARGER than (orange):", self.spin_huge_video)

        for w in (self.spin_tiny_video, self.spin_tiny_photo, self.spin_huge_video):
            w.valueChanged.connect(self._save)

        layout.addWidget(group)

        row = QHBoxLayout()
        btn_defaults = QPushButton("Restore defaults")
        btn_defaults.clicked.connect(self._restore_defaults)
        row.addWidget(btn_defaults)
        row.addStretch(1)
        layout.addLayout(row)

        note = QLabel("Changes are saved immediately and applied on the next scan.")
        note.setProperty("kind", "dim")
        layout.addWidget(note)
        layout.addStretch(1)

    def _save(self):
        self.settings.setValue("thresholds/tiny_video_mb", self.spin_tiny_video.value())
        self.settings.setValue("thresholds/tiny_photo_kb", self.spin_tiny_photo.value())
        self.settings.setValue("thresholds/huge_video_gb", self.spin_huge_video.value())

    def _folder_row(self, form: QFormLayout, label: str, key: str,
                    tooltip: str, placeholder: str = "",
                    extra_button=None) -> QLineEdit:
        row = QHBoxLayout()
        edit = QLineEdit()
        edit.setText(get_str_setting(key))
        edit.setToolTip(tooltip)
        if placeholder:
            edit.setPlaceholderText(placeholder)
        edit.editingFinished.connect(
            lambda e=edit, k=key: self.settings.setValue(k, e.text().strip()))
        btn = QPushButton("Browse...")

        def browse():
            folder = QFileDialog.getExistingDirectory(self, label, edit.text())
            if folder:
                edit.setText(folder)
                self.settings.setValue(key, folder)

        btn.clicked.connect(browse)
        row.addWidget(edit, stretch=1)
        row.addWidget(btn)
        if extra_button is not None:
            text, callback = extra_button
            extra = QPushButton(text)
            extra.setToolTip("Open the folder with the profiles shipped "
                             "inside the app (use one as a template).")
            extra.clicked.connect(callback)
            row.addWidget(extra)
        form.addRow(label, row)
        return edit

    def _ffmpeg_edited(self):
        self.settings.setValue("ffmpeg_path", self.edit_ffmpeg.text().strip())
        self._test_ffmpeg()

    def _use_detected_ffmpeg(self):
        if self._detected_ffmpeg:
            self.edit_ffmpeg.setText(self._detected_ffmpeg)
            self._ffmpeg_edited()

    def _open_ffmpeg_site(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from ..core.converter import FFMPEG_DOWNLOAD_URL
        QDesktopServices.openUrl(QUrl(FFMPEG_DOWNLOAD_URL))

    def _browse_ffmpeg(self):
        start = self.edit_ffmpeg.text().strip()
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose ffmpeg executable", start,
            "ffmpeg (ffmpeg.exe ffmpeg);;All files (*)")
        if path:
            self.edit_ffmpeg.setText(path)
            self._ffmpeg_edited()

    def _test_ffmpeg(self):
        """Show which FFmpeg the app will use and which encoders it has."""
        import subprocess
        from ..core.converter import (FFMPEG_DOWNLOAD_HINT, FFMPEG_EXE,
                                      find_ffmpeg, find_full_ffmpeg,
                                      has_encoder)
        from ..core.probe import find_ffprobe
        ffmpeg = find_ffmpeg()
        self._detected_ffmpeg = ""
        self.btn_use_detected.setVisible(False)
        self.btn_get_ffmpeg.setVisible(False)
        if not ffmpeg:
            found = find_full_ffmpeg()
            if found:
                self._detected_ffmpeg = found
                self.btn_use_detected.setVisible(True)
                self.lbl_ffmpeg.setText(
                    f"No FFmpeg in use yet, but one is installed here:\n{found}")
            else:
                self.btn_get_ffmpeg.setVisible(True)
                self.lbl_ffmpeg.setText(
                    "No FFmpeg found. Download one (or run "
                    f"'{FFMPEG_DOWNLOAD_HINT}' in a terminal), then pick its "
                    f"{FFMPEG_EXE} above.")
            return
        try:
            kwargs = {"creationflags": 0x08000000} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
            out = subprocess.run([ffmpeg, "-version"], capture_output=True,
                                 text=True, timeout=15, errors="replace", **kwargs)
            version = (out.stdout.splitlines() or ["?"])[0]
        except Exception as exc:
            self.lbl_ffmpeg.setText(f"Could not run {ffmpeg}: {exc}")
            return
        sw = [n for n in ("libx264", "libx265") if has_encoder(ffmpeg, n)]
        hw = [n for n in ("h264_videotoolbox", "hevc_videotoolbox",
                          "h264_nvenc", "hevc_nvenc", "h264_amf", "h264_qsv")
              if has_encoder(ffmpeg, n)]
        probe_ok = "ffprobe found" if find_ffprobe() else "ffprobe MISSING"
        note = ""
        if not sw:
            note = ("  No x264/x265 here: Convert falls back to a hardware "
                    "encoder if available. A full FFmpeg build gives smaller, "
                    "better files.")
            found = find_full_ffmpeg()
            if found and found != ffmpeg:
                self._detected_ffmpeg = found
                self.btn_use_detected.setVisible(True)
                note += f"\nA full FFmpeg is already installed: {found}"
            else:
                self.btn_get_ffmpeg.setVisible(True)
                note += (f"\nTo install one: download page below, or run "
                         f"'{FFMPEG_DOWNLOAD_HINT}' in a terminal. Then pick "
                         f"its {FFMPEG_EXE} above.")
        self.lbl_ffmpeg.setText(
            f"Using: {ffmpeg}\n{version}\nSoftware encoders: "
            f"{', '.join(sw) or 'none'} | Hardware: {', '.join(hw) or 'none'} "
            f"| {probe_ok}.{note}")

    def _open_bundled_profiles(self):
        """Open the app's built-in profiles folder in the file manager."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from ..core.profiles import bundled_dir
        QDesktopServices.openUrl(QUrl.fromLocalFile(bundled_dir()))

    def _sounds_toggled(self, checked: bool):
        from .sound import play
        self.settings.setValue("sounds", checked)
        self.settings.sync()
        play("connect")   # silent when just switched off

    def _watch_toggled(self, _checked: bool):
        from ..core import autostart
        ask = self.chk_watch.isChecked()
        self.chk_background.setEnabled(ask)
        self.settings.setValue("watch_camera", ask)
        self.settings.setValue("run_in_background", self.chk_background.isChecked())
        self.settings.sync()
        try:
            autostart.set_enabled(ask and self.chk_background.isChecked())
        except OSError as exc:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "Start with the computer",
                                f"Could not change the startup entry: {exc}")
        self.watch_changed.emit()

    def _theme_changed(self, index: int):
        variant = THEMES[index]
        self.settings.setValue("theme", variant)
        apply_theme(variant)

    def _restore_defaults(self):
        self.spin_tiny_video.setValue(DEFAULTS["tiny_video_mb"])
        self.spin_tiny_photo.setValue(DEFAULTS["tiny_photo_kb"])
        self.spin_huge_video.setValue(DEFAULTS["huge_video_gb"])
