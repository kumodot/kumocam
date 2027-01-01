"""Import tab: source selection, scan preview, naming options, import."""

from __future__ import annotations

import os
import shutil
import sys
import time
from typing import List, Optional

from PySide6.QtCore import QSettings, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QSplitter,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..core.cleanup import Plan, build_plans
from ..core.drives import list_volumes
from ..core.importer import ImportOptions, ImportWorker
from ..core.library import build_library_index, file_key, pano_key
from ..core.naming import NamingOptions, apply_naming
from ..core.probe import find_ffprobe
from ..core.scanner import MediaItem, ScanOptions, ScanResult, scan_sources
from ..core.verify import Manifest

from .deck import (DayChart, DeckButton, DeckDialog, DeckSwitch, FitLabel, SourceDelegate,
                   label, line, tell)
from .free_up import FreeUpDialog
from .history import HistoryTable
from .settings_tab import get_setting
from .sound import play
from .table_utils import apply_check_to_selection, human_size
from .theme import color
from .thumbs import THUMB_H, THUMB_W, ThumbWorker

DECK_HEIGHT = 252
ROW_HEIGHT = 34

TINY_BG = QColor(230, 60, 45, 90)   # translucent red (works in both themes)
HUGE_BG = QColor(239, 150, 26, 26)  # translucent orange


def size_flag(item: MediaItem) -> str:
    """'' | 'tiny' (possibly corrupted) | 'huge' (unusually large video).
    Thresholds are user-adjustable in the Settings tab."""
    tiny_video = get_setting("tiny_video_mb") * 1_000_000
    tiny_photo = get_setting("tiny_photo_kb") * 1_000
    huge_video = get_setting("huge_video_gb") * 1_000_000_000
    if item.kind == "video":
        if item.size < tiny_video:
            return "tiny"
        if item.size > huge_video:
            return "huge"
    elif item.kind == "photo" and item.size < tiny_photo:
        return "tiny"
    elif item.kind == "panorama" and item.size < tiny_photo * 2:
        return "tiny"
    return ""


def is_volume_root(path: str) -> bool:
    """True for a drive / mounted volume, False for a folder the user added."""
    if os.name == "nt":
        return len(path.rstrip("\\/")) == 2 and path[1] == ":"
    if sys.platform == "darwin":
        return path.startswith("/Volumes/")
    return path.startswith(("/media/", "/run/media/", "/mnt/"))


class ScanWorker(QThread):
    progress = Signal(str)
    done = Signal(object)

    def __init__(self, sources: List[str], options: ScanOptions, parent=None):
        super().__init__(parent)
        self.sources = sources
        self.options = options
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        result = scan_sources(
            self.sources, self.options,
            progress=lambda msg: self.progress.emit(msg),
            cancelled=lambda: self._cancel,
        )
        self.done.emit(result)


class ImportTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: List[MediaItem] = []
        self.scan_worker: Optional[ScanWorker] = None
        self.import_worker: Optional[ImportWorker] = None
        self.settings = QSettings("OsmoCompanion", "OsmoCompanion")
        self._import_after_scan = False   # set by sync_new_files()
        self._scanned = False             # the list shows a finished scan
        self._scanned_paths = set()       # sources of that scan
        self._plans: List[Plan] = []      # imported files still on the camera
        self._freeing = False             # the Free up dialog is open
        self._thumbs = {}                 # source path -> QPixmap
        self._camera_summary = ""
        self.thumb_worker: Optional[ThumbWorker] = None
        self._build_ui()
        # Target priority: default from Settings, else last used.
        from .settings_tab import get_str_setting
        target = get_str_setting("default_target") or self.settings.value("last_target", "")
        if target:
            self.edit_target.setText(target)
        # Remember the skip-red preference (default: on).
        self.chk_skip_red.blockSignals(True)
        self.chk_skip_red.setChecked(self.settings.value("skip_red", "true") in (True, "true"))
        self.chk_skip_red.blockSignals(False)
        # Remember the show-only-new view filter (default: off).
        self.chk_only_new.blockSignals(True)
        self.chk_only_new.setChecked(
            self.settings.value("show_only_new", "false") in (True, "true"))
        self.chk_only_new.blockSignals(False)
        # Remember the eject-after-import preference (default: off).
        self.chk_eject_after.blockSignals(True)
        self.chk_eject_after.setChecked(
            self.settings.value("eject_after_import", "false") in (True, "true"))
        self.chk_eject_after.blockSignals(False)
        self.edit_target.editingFinished.connect(self._target_changed)
        self._show_view("history")   # something useful before the first scan
        self.history.reload(self.edit_target.text().strip())
        self.refresh_volumes()
        self._check_ffprobe()
        self.apply_column_visibility()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        deck = QHBoxLayout()
        deck.setSpacing(12)
        deck.addWidget(self._build_camera_panel(), stretch=30)
        deck.addWidget(self._build_new_files_panel(), stretch=44)
        deck.addWidget(self._build_options_panel(), stretch=26)
        layout.addLayout(deck)
        # The progress bar takes the place of the destination row while
        # copying, so nothing on screen moves.
        self.target_row = self._build_target_row()
        layout.addWidget(self.target_row)
        self.progress = QProgressBar()
        self.progress.setObjectName("importProgress")
        self.progress.setVisible(False)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(ROW_HEIGHT)
        self.progress.setRange(0, 1000)
        layout.addWidget(self.progress)
        layout.addWidget(self._build_files_panel(), stretch=1)
        self.status = label("Ready.", "dim")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    @staticmethod
    def _panel(kind: str = "true") -> tuple:
        frame = QFrame()
        frame.setProperty("panel", kind)
        frame.setFixedHeight(DECK_HEIGHT)
        box = QVBoxLayout(frame)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(6)
        return frame, box

    def _build_camera_panel(self) -> QFrame:
        frame, box = self._panel("camera")
        frame.setMinimumWidth(300)
        head = QHBoxLayout()
        head.setSpacing(2)
        self.lbl_camera_state = label("No camera", "hot")
        self.btn_add_folder = DeckButton("", "folder_add", "tool")
        self.btn_add_folder.setToolTip("Add a folder as a source")
        self.btn_add_folder.clicked.connect(self.add_folder)
        head.addWidget(self.lbl_camera_state, stretch=1)
        self.btn_eject = DeckButton("Eject", "eject", "hot", 13)
        self.btn_eject.setFixedHeight(26)
        self.btn_eject.setStyleSheet("padding: 0 10px;")
        self.btn_eject.setToolTip(
            "Safely eject the CHECKED removable drives (e.g. the Osmo "
            "internal memory and SD card) so you can unplug the camera.")
        self.btn_eject.clicked.connect(self._eject_checked)
        head.addWidget(self.btn_add_folder)
        head.addSpacing(6)
        head.addWidget(self.btn_eject)
        box.addLayout(head)
        self.lbl_camera = FitLabel()
        self.lbl_camera.setProperty("kind", "title")
        box.addWidget(self.lbl_camera)
        self.volume_list = QListWidget()
        self.volume_list.setItemDelegate(SourceDelegate(self.volume_list))
        self.volume_list.setMouseTracking(True)
        self.volume_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.volume_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.addWidget(self.volume_list, stretch=1)
        # The whole job happens here, left to right: Scan, then Import.
        # _update_actions() decides which of these buttons are visible.
        self._scanning = False
        self._importing = False
        self.btn_scan = DeckButton("Scan", "scan", "new", 20)
        self.btn_scan.clicked.connect(self._scan_or_stop)
        self.btn_cancel_import = DeckButton("Cancel", "close", "new_line", 16)
        self.btn_cancel_import.clicked.connect(self._cancel_import)
        self.btn_import = DeckButton("Import", "import", "new", 22)
        self.btn_import.clicked.connect(self.start_import)
        # Takes the place of Import once there is nothing left to import.
        self.btn_free = DeckButton("", "trash", "hot", 18)
        self.btn_free.setToolTip(
            "Delete files from the camera, only those with an identical, "
            "checked copy in the target folder. Asks first.")
        self.btn_free.setStyleSheet("font-weight: 700; font-size: 15px; padding: 8px 10px;")
        self.btn_free.clicked.connect(self.free_up_camera)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        for btn, share in ((self.btn_scan, 2), (self.btn_cancel_import, 2),
                           (self.btn_import, 3), (self.btn_free, 3)):
            btn.setFixedHeight(42)
            btn.setMinimumWidth(10)
            btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            actions.addWidget(btn, stretch=share)
        box.addLayout(actions)
        return frame

    def _build_new_files_panel(self) -> QFrame:
        frame, box = self._panel()
        head = QHBoxLayout()
        self.lbl_new_head = label("New files", "head")
        self.lbl_newest = label("", "dim")
        head.addWidget(self.lbl_new_head)
        head.addStretch(1)
        head.addWidget(self.lbl_newest)
        box.addLayout(head)

        mid = QHBoxLayout()
        mid.setSpacing(22)
        self.lbl_count = label("--", "count")
        self.chart = DayChart()
        mid.addWidget(self.lbl_count, alignment=Qt.AlignVCenter)
        mid.addWidget(self.chart, stretch=1)
        box.addLayout(mid, stretch=1)
        box.addWidget(line("h"))

        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.stat_labels = {}
        for i, (key, text) in enumerate([("video", "Videos"), ("photo", "Photos"),
                                         ("panorama", "Panoramas"), ("size", "Size")]):
            if i:
                stats.addWidget(line("v"))
            cell = QVBoxLayout()
            cell.setSpacing(0)
            cell.addWidget(label(text, "dim"))
            self.stat_labels[key] = label("-", "stat")
            cell.addWidget(self.stat_labels[key])
            stats.addLayout(cell, stretch=1)
        box.addLayout(stats)
        return frame

    def _build_options_panel(self) -> QFrame:
        def switch(text: str, tip: str = "", on: bool = False) -> DeckSwitch:
            w = DeckSwitch(text)
            w.setChecked(on)
            if tip:
                w.setToolTip(tip)
            return w

        frame, box = self._panel()
        frame.setMinimumWidth(250)

        # Page 1: what goes into the file name.
        self.chk_resolution = switch("Resolution", "Adds 4K / FHD / 48MP to the filename", True)
        self.chk_fps = switch("Framerate", "Adds 24fps / 60fps to the filename", True)
        self.chk_gamma = switch("Gamma", "Adds DLOG / REC709 to the filename", True)
        self.chk_slow = switch("Slow motion", "Adds SLOW100 / SLOW200 to slow-motion clips", True)
        self.chk_orient = switch("Orientation", "Adds LAND / PORT to the filename")
        self.chk_suffix = switch(
            "Tags after the name",
            "Off: 4K_25fps_DJI_0001.MP4. On: DJI_0001_4K_25fps.MP4, which "
            "keeps the serial number ordering intact.")
        naming = [self.chk_resolution, self.chk_fps, self.chk_gamma,
                  self.chk_slow, self.chk_orient, self.chk_suffix]
        for w in naming:
            w.toggled.connect(self.refresh_names)

        # Page 2: how files are copied.
        self.chk_aac = switch("Copy AAC sidecars",
                              "Real-time audio of slow-motion clips / external mic recordings", True)
        self.chk_lrf_mp4 = switch(
            "Rename LRF to MP4",
            "An LRF is just a low-resolution MP4. When enabled, imported "
            "proxies are renamed to <name>_LRF.MP4 so they play anywhere "
            "and never collide with the full-quality video.")
        self.chk_lrf_mp4.setEnabled(False)
        # Renaming proxies changes the previewed New name of .LRF rows.
        self.chk_lrf_mp4.toggled.connect(lambda _: self.refresh_names())
        self.chk_split_orient = switch("Portrait / landscape folders")
        self.chk_eject_after = switch(
            "Eject when done",
            "When the import finishes without errors, safely eject the "
            "checked source drives so the camera can be unplugged right away.")
        self.chk_eject_after.toggled.connect(
            lambda checked: self.settings.setValue("eject_after_import", checked))
        self.combo_conflict = QComboBox()
        self.combo_conflict.addItems(["Skip existing files", "Rename duplicates (_1, _2)"])

        # Page 3: what a scan looks for.
        self.chk_scan_photos = switch("Photos", "Applied on the next scan.", True)
        self.chk_scan_videos = switch("Videos", "Applied on the next scan.", True)
        self.chk_scan_panos = switch("Panoramas", "Applied on the next scan.", True)
        self.chk_lrf = switch(
            "LRF proxies",
            "LRF files are the Osmo's low-resolution preview copies of each "
            "video. Skipped by default.")
        self.chk_lrf.toggled.connect(self._lrf_toggled)
        self.chk_wav = switch("WAV audio")
        self.chk_skip_red = switch(
            "Skip suspicious files (red)",
            "Automatically uncheck files flagged red (suspiciously small, "
            "possibly corrupted) after every scan.")
        self.chk_skip_red.toggled.connect(self._skip_red_toggled)

        pages = [("Name tags", naming),
                 ("Copy", [self.chk_aac, self.chk_lrf_mp4, self.chk_split_orient,
                           self.chk_eject_after, self.combo_conflict]),
                 ("Filter", [self.chk_scan_photos, self.chk_scan_videos, self.chk_scan_panos,
                           self.chk_lrf, self.chk_wav, self.chk_skip_red])]
        head = QHBoxLayout()
        head.setSpacing(0)
        stack = QStackedWidget()
        group = QButtonGroup(self)
        for i, (text, widgets) in enumerate(pages):
            btn = QPushButton(text)
            btn.setProperty("role", "page")
            btn.setCheckable(True)
            btn.setChecked(i == 0)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, n=i: stack.setCurrentIndex(n))
            group.addButton(btn)
            head.addWidget(btn)
            page = QWidget()
            col = QVBoxLayout(page)
            col.setContentsMargins(0, 2, 0, 0)
            col.setSpacing(2)
            for w in widgets:
                col.addWidget(w)
            col.addStretch(1)
            stack.addWidget(page)
        head.addStretch(1)
        stack.setStyleSheet("QStackedWidget, QStackedWidget > QWidget { background: transparent; }")
        box.addLayout(head)
        box.addWidget(stack, stretch=1)
        return frame

    def _build_files_panel(self) -> QWidget:
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)

        sel_row = QHBoxLayout()
        # The same area shows the camera files or what was already imported.
        self.btn_view_camera = QPushButton("On the camera")
        self.btn_view_history = QPushButton("Imported")
        views = QButtonGroup(self)
        for btn in (self.btn_view_camera, self.btn_view_history):
            btn.setProperty("role", "page")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            views.addButton(btn)
            sel_row.addWidget(btn)
        self.btn_view_camera.clicked.connect(lambda: self._show_view("camera"))
        self.btn_view_history.clicked.connect(lambda: self._show_view("history"))
        sel_row.addSpacing(10)
        self.btn_select_all = QPushButton("Select all")
        self.btn_select_none = QPushButton("Select none")
        self.btn_select_all.clicked.connect(lambda: self._set_all_selected(True))
        self.btn_select_none.clicked.connect(lambda: self._set_all_selected(False))
        self.lbl_summary = label("", "dim")
        self.chk_only_new = DeckSwitch("Only new files")
        self.chk_only_new.setToolTip(
            "Hide files already in the target library ('already imported'). "
            "A view filter only - it can be toggled any time after a scan.")
        self.chk_only_new.toggled.connect(self._only_new_toggled)
        self.btn_log = QPushButton("Log")
        self.btn_log.setCheckable(True)
        self.btn_log.setFlat(True)
        self.btn_log.toggled.connect(lambda on: self.log.setVisible(on))
        sel_row.addWidget(self.btn_select_all)
        sel_row.addWidget(self.btn_select_none)
        sel_row.addSpacing(8)
        sel_row.addWidget(self.chk_only_new)
        sel_row.addSpacing(8)
        sel_row.addWidget(self.lbl_summary)
        sel_row.addStretch(1)
        sel_row.addWidget(self.btn_log)
        box.addLayout(sel_row)

        # Column order; keys after index 0 are hideable via Settings.
        self.COLUMNS = [
            ("", 34, ""), ("Preview", 88, "thumb"), ("Type", 118, "type"),
            ("Original name", 230, "original"), ("New name", 345, "new_name"),
            ("Date", 130, "date"), ("Resolution", 95, "resolution"),
            ("FPS", 65, "fps"), ("Gamma", 85, "gamma"),
            ("Camera", 140, "camera"), ("Size", 85, "size"),
            ("Library", 120, "library"),
        ]
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([c[0] for c in self.COLUMNS])
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        # Interactive: the user can drag every column divider.
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(True)
        for col, (_, width, _key) in enumerate(self.COLUMNS):
            self.table.setColumnWidth(col, width)
        self.table.setIconSize(QSize(THUMB_W, THUMB_H))
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)
        self._filling_table = False
        self.table.itemChanged.connect(self._table_item_changed)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Scan log: skipped files (LRF, WAV, MISC) and warnings appear here.")
        self.log.setVisible(False)
        self.log.blockCountChanged.connect(self._log_changed)
        splitter = QSplitter(Qt.Vertical)
        self.history = HistoryTable()
        self.history.loaded.connect(lambda _: self._update_summary())
        self.views = QStackedWidget()
        self.views.addWidget(self.table)
        self.views.addWidget(self.history)
        splitter.addWidget(self.views)
        splitter.addWidget(self.log)
        splitter.setSizes([500, 130])
        splitter.setCollapsible(0, False)
        box.addWidget(splitter, stretch=1)
        return holder

    def _build_target_row(self) -> QWidget:
        holder = QWidget()
        holder.setFixedHeight(ROW_HEIGHT)
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(label("Import to", "head"))
        self.edit_target = QLineEdit()
        self.edit_target.setPlaceholderText("Choose where the organized files will be created...")
        btn_browse = DeckButton("Browse...", "folder")
        btn_browse.clicked.connect(self.pick_target)
        btn_open_target = QPushButton("Open")
        btn_open_target.setToolTip("Open the target folder in your file manager.")
        btn_open_target.clicked.connect(self._open_target)
        row.addWidget(self.edit_target, stretch=1)
        row.addWidget(btn_browse)
        row.addWidget(btn_open_target)
        for w in (self.edit_target, btn_browse, btn_open_target):
            w.setFixedHeight(ROW_HEIGHT)
        return holder

    def _show_view(self, name: str):
        camera = name == "camera"
        self.views.setCurrentWidget(self.table if camera else self.history)
        self.btn_view_camera.setChecked(camera)
        self.btn_view_history.setChecked(not camera)
        for w in (self.btn_select_all, self.btn_select_none, self.chk_only_new):
            w.setVisible(camera)
        self._update_summary()

    def _update_summary(self):
        camera = self.views.currentWidget() is self.table
        self.lbl_summary.setText(self._camera_summary if camera else self.history.summary)

    def _log_changed(self, _blocks: int):
        n = len(self.log.toPlainText().splitlines())
        self.btn_log.setText(f"Log ({n})" if n else "Log")

    # -------------------------------------------------------------- panels
    def _update_deck(self):
        """Refresh the counters, the chart, the storage cells and the
        Import button from the scanned items."""
        def fresh(i: MediaItem) -> bool:
            return not i.in_library

        new = [i for i in self.items if fresh(i)]
        chosen = [i for i in self.items if i.selected]
        self.lbl_count.setText(str(len(new)) if self._scanned else "--")
        if self._scanned:
            head = "New files"
        elif self.volume_list.count():
            head = "Scan the camera to see what is new"
        else:
            head = "Plug in the camera to see what is new"
        self.lbl_new_head.setText(head)
        for kind in ("video", "photo", "panorama"):
            self.stat_labels[kind].setText(
                str(sum(1 for i in new if i.kind == kind)) if self._scanned else "-")
        self.stat_labels["size"].setText(
            human_size(sum(i.size for i in new)) if self._scanned else "-")

        dated = [i.meta.creation for i in new if i.meta.creation]
        newest = max(dated, key=lambda d: d.replace(tzinfo=None)) if dated else None
        self.lbl_newest.setText(
            f"Last shot {newest.day} {newest.strftime('%b, %H:%M')}" if newest else "")
        days = {}
        for i in self.items:
            if i.meta.creation:
                d = i.meta.creation.date()
                total, n = days.get(d, (0, 0))
                days[d] = (total + 1, n + fresh(i))
        self.chart.set_days([(d, t, n) for d, (t, n) in days.items()])

        for row in range(self.volume_list.count()):
            it = self.volume_list.item(row)
            info = dict(it.data(SourceDelegate.INFO) or {})
            root = os.path.normcase(os.path.join(it.data(Qt.UserRole), ""))
            info["new"] = sum(i.size for i in new
                              if os.path.normcase(i.src_path).startswith(root))
            it.setData(SourceDelegate.INFO, info)
        self.volume_list.viewport().update()

        self._update_actions(len(chosen))

    def _update_actions(self, chosen: int):
        """Buttons for each step:
        start      [ Scan ]
        scanning   [ Stop ]
        scanned    [ Rescan ] [ Import 17 ]
        all done   [ Rescan ] [ Free up 39.3 GB ]
        importing  [ Cancel ] [ 3 of 17   ]"""
        ready = self._scanned and not self._scanning
        self.btn_scan.setVisible(not self._importing)
        self.btn_cancel_import.setVisible(self._importing)
        free = ready and not chosen and bool(self._plans) and not self._importing
        self.btn_import.setVisible((ready or self._importing) and not free)
        self.btn_free.setVisible(free)
        size = sum(p.size for p in self._plans if p.ready)
        self.btn_free.setText(f"Free up {human_size(size)}" if size else "Free up...")
        sources = self.volume_list.count() > 0
        self.btn_eject.setEnabled(sources and not self._scanning and not self._importing)
        self.btn_view_camera.setEnabled(self._scanned or self._scanning)
        if self._importing:
            return   # _import_progress() writes the text
        self.btn_import.setEnabled(chosen > 0)
        self.btn_import.setText(f"Import {chosen}" if chosen else "Import")
        if self._scanning:
            text, icon, role = "Stop", "stop", "new_line"
        elif ready:
            text, icon, role = "Rescan", "refresh", "new_line"
        else:
            text, icon, role = "Scan", "scan", "new"
        self.btn_scan.setEnabled(sources)
        self.btn_scan.setText(text)
        self.btn_scan.set_icon_name(icon)
        self.btn_scan.set_role(role)

    # ----------------------------------------------------------- previews
    def _start_thumbs(self):
        """Load the missing previews in the background, new files first."""
        self._stop_thumbs()
        todo = [(row, i) for row, i in enumerate(self.items)
                if i.src_path not in self._thumbs]
        if not todo or self.table.isColumnHidden(1):
            return
        todo.sort(key=lambda t: t[1].in_library)
        self.thumb_worker = ThumbWorker(
            [(row, i.src_path, i.pano_files[0] if i.pano_files else i.src_path)
             for row, i in todo])
        self.thumb_worker.ready.connect(self._thumb_ready)
        self.thumb_worker.start()

    def _stop_thumbs(self):
        """Stop and wait, so no preview keeps a camera file open."""
        if self.thumb_worker is not None:
            self.thumb_worker.cancel()
            self.thumb_worker.wait()
            self.thumb_worker = None

    def _thumb_ready(self, row: int, src_path: str, image: QImage):
        self._thumbs[src_path] = QPixmap.fromImage(image)
        if row < len(self.items) and self.items[row].src_path == src_path:
            self._filling_table = True
            self.table.item(row, 1).setData(Qt.DecorationRole, self._thumbs[src_path])
            self._filling_table = False

    # ------------------------------------------------------------ sources
    def refresh_volumes(self):
        """Rebuild the source list. Called on start and whenever a drive
        comes or goes; keeps added folders and the check marks."""
        if self.is_busy():
            return
        checked, folders = {}, []
        for row in range(self.volume_list.count()):
            it = self.volume_list.item(row)
            path = it.data(Qt.UserRole)
            checked[path] = it.checkState() == Qt.Checked
            if not it.data(SourceDelegate.INFO)["total"] and os.path.isdir(path):
                folders.append(path)
        self.volume_list.clear()
        volumes = list_volumes()
        osmo = [v for v in volumes if v.looks_like_osmo]
        for vol in volumes:
            try:
                usage = shutil.disk_usage(vol.path)
            except OSError:
                continue   # card reader slot without a card
            self._add_source(vol.path, vol.label or "Untitled",
                             checked.get(vol.path, vol.looks_like_osmo),
                             usage.used, usage.total)
        for path in folders:
            self._add_source(path, os.path.basename(path) or path, checked[path])
        present = {self.volume_list.item(r).data(Qt.UserRole)
                   for r in range(self.volume_list.count())}
        if self._scanned and not self._scanned_paths <= present:
            # The scanned camera is gone: its files cannot be imported.
            self._stop_thumbs()
            self._scanned = False
            self.items, self._plans = [], []
            self._fill_table()
            self._show_view("history")   # still there without the camera
        self.lbl_camera_state.setText("Connected" if osmo else "No camera")
        name = osmo[0].label if osmo else ""
        if name.lower().startswith("pocket"):
            self.lbl_camera.setText(f"OSMO POCKET {name[6:].strip()}".strip())
        else:
            self.lbl_camera.setText("OSMO POCKET" if osmo else "PLUG IT IN")
        self._update_deck()

    def _add_source(self, path: str, name: str, checked: bool, used: int = 0, total: int = 0):
        item = QListWidgetItem(name)
        item.setData(Qt.UserRole, path)
        item.setData(SourceDelegate.INFO,
                     {"name": f"{name} ({path[:2]})" if total else path,
                      "used": used, "total": total, "new": 0})
        item.setToolTip(path)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.volume_list.addItem(item)

    def _eject_checked(self):
        self._do_eject(interactive=True)

    def _do_eject(self, interactive: bool) -> str:
        """Safely eject every CHECKED source that is a real volume root
        (drive letter / mounted volume). Added folders are ignored.
        Returns a one-line summary ('' when there was nothing to eject).
        interactive=False (auto-eject after import) never shows popups."""
        from ..core.drives import eject_volume

        targets = [s for s in self._checked_sources() if is_volume_root(s)]
        if not targets:
            if interactive:
                QMessageBox.information(
                    self, "Nothing to eject",
                    "Tick the drive(s) you want to eject in the Sources list "
                    "(added folders cannot be ejected).")
            return ""
        self._stop_thumbs()   # an open file would block the eject
        messages, all_ok = [], True
        for path in targets:
            ok, msg = eject_volume(path)
            all_ok = all_ok and ok
            messages.append(("OK  " if ok else "FAIL  ") + msg)
            self.log.appendPlainText(msg)
        self.refresh_volumes()
        if all_ok:
            summary = ("Ejected " + ", ".join(targets) +
                       " - safe to unplug the camera.")
            self.status.setText(summary)
        else:
            summary = "Eject FAILED for some drives (see log)."
            if interactive:
                QMessageBox.warning(self, "Eject", "\n".join(messages))
        return summary

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add source folder")
        if folder:
            self._add_source(folder, os.path.basename(folder) or folder, True)

    def _checked_sources(self) -> List[str]:
        out = []
        for i in range(self.volume_list.count()):
            it = self.volume_list.item(i)
            if it.checkState() == Qt.Checked:
                out.append(it.data(Qt.UserRole))
        return out

    # --------------------------------------------------------------- sync
    def is_busy(self) -> bool:
        return self._scanning or self._importing or self._freeing

    def sync_new_files(self, paths: List[str]):
        """Scan the given drives, then import whatever the library lacks."""
        if self.is_busy():
            return
        # A missing target (e.g. an unplugged disk) would make every file
        # look new, so ask for a folder instead of importing it all again.
        if not os.path.isdir(self.edit_target.text().strip()):
            self.pick_target()
            if not os.path.isdir(self.edit_target.text().strip()):
                self.status.setText("Import cancelled: no target folder.")
                return
        for i in range(self.volume_list.count()):
            it = self.volume_list.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in paths
                             else Qt.Unchecked)
        self._import_after_scan = True
        self.start_scan()
        if not self._scanning:   # the scan did not start (nothing to scan)
            self._import_after_scan = False

    # --------------------------------------------------------------- scan
    def _scan_or_stop(self):
        if self._scanning:
            if self.scan_worker:
                self.scan_worker.cancel()
            self.btn_scan.setEnabled(False)
            self.status.setText("Stopping scan...")
        else:
            self.start_scan()

    def start_scan(self):
        sources = self._checked_sources()
        if not sources:
            QMessageBox.information(self, "No sources", "Tick at least one drive or folder to scan.")
            return
        self._stop_thumbs()
        self._scanning = True
        self._scanned_paths = set(sources)
        self._show_view("camera")
        self._update_actions(0)
        self.log.clear()
        self.status.setText("Scanning...")

        if not (self.chk_scan_photos.isChecked() or self.chk_scan_videos.isChecked()
                or self.chk_scan_panos.isChecked()):
            QMessageBox.information(
                self, "Empty scan filter",
                "Tick at least one media kind in the Scan filter "
                "(Photos, Videos or Panoramas).")
            self._scanning = False
            self._update_deck()
            return
        options = ScanOptions(
            include_lrf=self.chk_lrf.isChecked(),
            include_wav=self.chk_wav.isChecked(),
            copy_aac_sidecars=self.chk_aac.isChecked(),
            scan_photos=self.chk_scan_photos.isChecked(),
            scan_videos=self.chk_scan_videos.isChecked(),
            scan_panoramas=self.chk_scan_panos.isChecked(),
        )
        self.scan_worker = ScanWorker(sources, options)
        self.scan_worker.progress.connect(self.status.setText)
        self.scan_worker.done.connect(self.scan_finished)
        self.scan_worker.start()

    def scan_finished(self, result: ScanResult):
        was_stopped = bool(self.scan_worker and self.scan_worker._cancel)
        self._scanning = False
        self.btn_scan.setEnabled(True)
        self._scanned = True
        self.items = result.items
        for line in result.skipped:
            self.log.appendPlainText(line)
        for line in result.errors:
            self.log.appendPlainText("ERROR: " + line)
        for item in result.items:
            for err in item.meta.errors:
                self.log.appendPlainText(f"WARN {item.display_name}: {err}")

        self._recheck_library(refresh_table=False)
        self._apply_skip_red()
        self.refresh_names()
        n_photo = sum(1 for i in self.items if i.kind == "photo")
        n_video = sum(1 for i in self.items if i.kind == "video")
        n_pano = sum(1 for i in self.items if i.kind == "panorama")
        n_dup = sum(1 for i in self.items if i.in_library)
        n_tiny = sum(1 for i in self.items if size_flag(i) == "tiny")
        n_huge = sum(1 for i in self.items if size_flag(i) == "huge")
        for i in self.items:
            if size_flag(i) == "tiny":
                self.log.appendPlainText(
                    f"WARN possibly corrupted (only {human_size(i.size)}): {i.display_name}")
        msg = ("Scan STOPPED (partial results): " if was_stopped else "Scan complete: ")
        msg += f"{n_photo} photos, {n_video} videos, {n_pano} panoramas."
        if n_dup:
            msg += f" {n_dup} already in the library (unchecked)."
        if n_tiny:
            msg += f" {n_tiny} possibly corrupted (red"
            msg += ", unchecked)." if self.chk_skip_red.isChecked() else ")."
        if n_huge:
            msg += f" {n_huge} very large (orange)."
        self.status.setText(msg)
        self._update_deck()
        if not self._import_after_scan and not was_stopped:
            play("scan")

        # Previews load next to the import too: they read very little.
        self._start_thumbs()
        if self._import_after_scan and not was_stopped:
            self._import_after_scan = False
            if any(i.selected for i in self.items):
                self.start_import()
            else:
                tell(
                    self, "Nothing new",
                    "Every file on the camera is already in the target folder.",
                    "scan")
        self._import_after_scan = False

    # ------------------------------------------------------- library check
    def _recheck_library(self, refresh_table: bool = True):
        """Match scanned items against what the target library already has,
        by core DJI name (rename tags are ignored)."""
        target = self.edit_target.text().strip()
        index = build_library_index(target)
        for item in self.items:
            if item.kind == "panorama":
                item.in_library = pano_key(item.display_name) in index
            else:
                item.in_library = file_key(item.src_path) in index
            if item.in_library:
                item.selected = False
        roots = [p for p in self._scanned_paths if is_volume_root(p)]
        self._plans = (build_plans(self.items, Manifest(target), roots)
                       if roots and os.path.isdir(target) else [])
        if refresh_table and self.items:
            self._fill_table()

    # ------------------------------------------------------------- naming
    def _naming_options(self) -> NamingOptions:
        return NamingOptions(
            use_resolution=self.chk_resolution.isChecked(),
            use_fps=self.chk_fps.isChecked(),
            use_gamma=self.chk_gamma.isChecked(),
            use_slow_motion=self.chk_slow.isChecked(),
            use_orientation=self.chk_orient.isChecked(),
            as_suffix=self.chk_suffix.isChecked(),
            rename_lrf_to_mp4=self.chk_lrf_mp4.isChecked(),
        )

    def refresh_names(self):
        apply_naming(self.items, self._naming_options())
        self._fill_table()

    def _fill_table(self):
        self._filling_table = True
        self.table.setRowCount(0)
        total_size = 0
        for item in self.items:
            row = self.table.rowCount()
            self.table.insertRow(row)

            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if item.selected else Qt.Unchecked)
            self.table.setItem(row, 0, chk)

            kind = {"photo": "Photo", "video": "Video", "panorama": "Panorama"}[item.kind]
            if item.kind == "video" and item.meta.is_slow_motion:
                kind = "Video (slow-mo)"
            if item.kind == "panorama":
                kind = f"Panorama ({len(item.pano_files)} frames)"
            meta = item.meta
            date_txt = meta.creation.strftime("%Y-%m-%d %H:%M") if meta.creation else "?"
            res_txt = f"{meta.width}x{meta.height}" if meta.width else "?"
            values = [kind, item.display_name, item.new_name, date_txt, res_txt,
                      meta.fps_label if item.kind == "video" else "",
                      meta.gamma_label if item.kind == "video" else "",
                      item.camera,
                      human_size(item.size),
                      "already imported" if item.in_library else "new"]
            flag = size_flag(item)
            thumb = QTableWidgetItem()
            if item.src_path in self._thumbs:
                thumb.setData(Qt.DecorationRole, self._thumbs[item.src_path])
            self.table.setItem(row, 1, thumb)
            tints = {6: "accent", 7: "accent",
                     8: "hot" if meta.gamma_label.startswith("DLOG") else "accent",
                     11: "new_text"}
            for col, val in enumerate(values, start=2):
                cell = QTableWidgetItem(val)
                if item.in_library:
                    cell.setForeground(color("text_dim"))
                elif col in tints:
                    cell.setForeground(color(tints[col]))
                if flag == "tiny":
                    cell.setBackground(TINY_BG)
                    cell.setToolTip(
                        f"Suspiciously small file ({human_size(item.size)}) - "
                        "possibly corrupted or an interrupted recording.")
                elif flag == "huge":
                    cell.setBackground(HUGE_BG)
                    cell.setToolTip(
                        f"Very large video ({human_size(item.size)}).")
                self.table.setItem(row, col, cell)
            total_size += item.size

        self._total_size = total_size
        self._filling_table = False
        self._apply_only_new_filter()
        self.apply_column_visibility()
        self._update_deck()

    def _only_new_toggled(self, checked: bool):
        self.settings.setValue("show_only_new", checked)
        self._apply_only_new_filter()

    def _apply_only_new_filter(self):
        """Hide rows already in the library when 'Show only new files' is on.
        View filter only - items stay in self.items and keep their row index."""
        only_new = self.chk_only_new.isChecked()
        hidden = 0
        for row, item in enumerate(self.items):
            hide = only_new and item.in_library
            self.table.setRowHidden(row, hide)
            if hide:
                hidden += 1
        summary = (f"{len(self.items)} items, "
                   f"{human_size(getattr(self, '_total_size', 0))} total")
        if hidden:
            summary += f" ({hidden} already imported, hidden)"
        self._camera_summary = summary
        self._update_summary()

    def settings_changed(self):
        """Columns or theme may have changed: repaint with the live palette."""
        self.history.refresh()
        if self.items and not self.is_busy():
            self._fill_table()
            if self.thumb_worker is None:
                self._start_thumbs()
        else:
            self.apply_column_visibility()

    def shutdown(self):
        self.history.shutdown()
        self._stop_thumbs()
        if self.scan_worker is not None and self.scan_worker.isRunning():
            self.scan_worker.cancel()
            self.scan_worker.wait(5000)

    def apply_column_visibility(self):
        """Hide/show columns per the Settings checkboxes."""
        for col, (_, _w, key) in enumerate(self.COLUMNS):
            if not key:
                continue
            visible = self.settings.value(f"columns/{key}", "true") in (True, "true")
            self.table.setColumnHidden(col, not visible)
        height = THUMB_H + 8 if not self.table.isColumnHidden(1) else 32
        self.table.verticalHeader().setDefaultSectionSize(height)

    def _table_item_changed(self, titem: QTableWidgetItem):
        if self._filling_table:
            return
        if titem.column() != 0 or not (0 <= titem.row() < len(self.items)):
            return
        new_state = titem.checkState() == Qt.Checked
        self.items[titem.row()].selected = new_state
        # Ctrl/Shift multi-selection: apply the toggle to every selected row.
        apply_check_to_selection(self.table, self.items, titem.row(), new_state,
                                 guard=self)
        self._update_deck()

    def _set_all_selected(self, value: bool):
        for item in self.items:
            item.selected = value
        self._fill_table()

    def _lrf_toggled(self, checked: bool):
        self.chk_lrf_mp4.setEnabled(checked)
        if not checked:
            self.chk_lrf_mp4.setChecked(False)

    def _skip_red_toggled(self, checked: bool):
        self.settings.setValue("skip_red", checked)
        changed = 0
        for item in self.items:
            if size_flag(item) == "tiny":
                new_state = (not checked) and not item.in_library
                if item.selected != new_state:
                    item.selected = new_state
                    changed += 1
        if changed:
            self._fill_table()

    def _apply_skip_red(self):
        if self.chk_skip_red.isChecked():
            for item in self.items:
                if size_flag(item) == "tiny":
                    item.selected = False

    # ------------------------------------------------------------- import
    def _open_target(self):
        """Open the target (dump) folder in Explorer / Finder."""
        import os as _os
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        folder = self.edit_target.text().strip()
        if not folder or not _os.path.isdir(folder):
            QMessageBox.information(
                self, "No folder",
                "Set a valid target folder first (Browse...).")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _target_changed(self):
        self._recheck_library()
        self.history.reload(self.edit_target.text().strip())

    def pick_target(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose target folder",
                                                  self.edit_target.text().strip())
        if folder:
            self.edit_target.setText(folder)
            self.settings.setValue("last_target", folder)
            self._target_changed()

    def start_import(self):
        target = self.edit_target.text().strip()
        if not target:
            QMessageBox.information(self, "No target", "Choose a target folder first.")
            return
        os.makedirs(target, exist_ok=True)

        selected = [i for i in self.items if i.selected]
        if not selected:
            QMessageBox.information(self, "Nothing selected", "Tick at least one item to import.")
            return

        # Warn before re-importing files the library already has.
        dup_selected = [i for i in selected if i.in_library]
        if dup_selected:
            answer = QMessageBox.question(
                self, "Already in library",
                f"{len(dup_selected)} of the selected items appear to already "
                "exist in the target library (matched by their original DJI "
                "name, ignoring rename tags).\n\nImport them anyway?")
            if answer != QMessageBox.Yes:
                return

        self.settings.setValue("last_target", target)
        options = ImportOptions(
            target=target,
            split_orientation=self.chk_split_orient.isChecked(),
            on_conflict="skip" if self.combo_conflict.currentIndex() == 0 else "rename",
            rename_lrf_to_mp4=self.chk_lrf_mp4.isChecked(),
        )
        self._importing = True
        self.btn_cancel_import.setEnabled(True)
        self.btn_import.setEnabled(False)
        self.btn_import.setText("Importing...")
        self._update_actions(0)
        self.target_row.setVisible(False)
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self._copy_label = ""
        self._last_checked = 0
        self._copy_start = time.monotonic()

        self.import_worker = ImportWorker(self.items, options)
        self.import_worker.progress.connect(self._import_progress)
        self.import_worker.bytes_progress.connect(self._import_bytes)
        self.import_worker.finished_ok.connect(self._import_finished)
        self.import_worker.start()

    def _import_progress(self, done: int, total: int, name: str):
        self.btn_import.setText(f"{done} of {total}")
        self._copy_label = f"Copying {done} of {total}: {name}"
        self.status.setText(self._copy_label)

    def _import_bytes(self, copied: int, checked: int, size: int):
        """Every file is copied, then read back and compared: two passes."""
        if not self._importing or not size or self.import_worker._cancel:
            return
        done, total = copied + checked, 2 * size
        self.progress.setValue(min(1000, int(1000 * done / total)))
        text = self._copy_label
        if checked > self._last_checked:
            text = text.replace("Copying", "Checking", 1)
        self._last_checked = checked
        text += f"  |  {human_size(copied)} of {human_size(size)}"
        elapsed = time.monotonic() - self._copy_start
        if elapsed > 3 and done:   # too jumpy to be useful before that
            left = elapsed * max(0, total - done) / done
            text += f"  |  {int(left // 60)} min {int(left % 60):02d} s left"
        self.status.setText(text)

    def _cancel_import(self):
        if self.import_worker:
            self.import_worker.cancel()
            self.btn_cancel_import.setEnabled(False)
            self.status.setText("Cancelling...")

    def _import_finished(self, copied: int, skipped: int, errors: list):
        self.import_worker.wait()
        self._importing = False
        self.progress.setVisible(False)
        self.target_row.setVisible(True)
        self._recheck_library()   # what was copied is not new anymore
        self.history.reload(self.edit_target.text().strip())
        for err in errors:
            self.log.appendPlainText("IMPORT ERROR: " + err)
        if self.import_worker.manifest_error:
            self.log.appendPlainText(
                "WARN the list of checked copies could not be saved: "
                + self.import_worker.manifest_error)
        msg = f"{copied} files copied and checked"
        msg += f", {skipped} skipped." if skipped else "."
        if errors:
            msg += f" {len(errors)} errors (see log)."
            self.btn_log.setChecked(True)
        was_cancelled = self.import_worker._cancel
        title = "Import cancelled" if was_cancelled else "Import finished"
        self.status.setText(f"{title}: {msg}")
        if not was_cancelled:
            play("error" if errors else "fanfare")
        clean = not errors and not was_cancelled
        # Offered, never automatic. The camera is ejected after the answer.
        size = sum(p.size for p in self._plans if p.ready)
        offer = f"Free up {human_size(size)}..." if clean and size else ""
        eject = clean and self.chk_eject_after.isChecked()
        if eject and not offer:
            msg += "\n\n" + self._do_eject(interactive=False)
        elif eject:
            msg += "\n\nThe camera is ejected when you close this message."
        self._freeing = True   # keeps drive changes from resetting the list
        answer = DeckDialog(self, title, msg.strip(), "Done", extra=offer).exec()
        self._freeing = False
        if answer == DeckDialog.EXTRA:
            self.free_up_camera()
        if eject and offer:
            self._do_eject(interactive=False)

    # ------------------------------------------------------------- free up
    def free_up_camera(self):
        """Ask, then delete the files whose copies are proven identical."""
        if self.is_busy() or not self._plans:
            return
        self._stop_thumbs()   # an open preview would block the delete
        self._freeing = True
        try:
            dialog = FreeUpDialog(self, self._plans,
                                  Manifest(self.edit_target.text().strip()), human_size)
            dialog.exec()
        finally:
            self._freeing = False
        self.history.reload(self.edit_target.text().strip())   # new comparisons
        gone = {id(i) for i in dialog.deleted}
        self.items = [i for i in self.items if id(i) not in gone]
        self.refresh_volumes()
        self._recheck_library()
        self._update_deck()
        for err in dialog.errors:
            self.log.appendPlainText("FREE UP: " + err)
        if dialog.deleted or dialog.errors:
            msg = f"{len(dialog.deleted)} items deleted, {human_size(dialog.freed)} free again."
            if dialog.errors:
                msg += f" {len(dialog.errors)} kept because of a problem (see log)."
                self.btn_log.setChecked(True)
            self.status.setText(msg)
            tell(self, "Camera freed up" if dialog.deleted else "Nothing deleted",
                 msg, "error" if dialog.errors else "scan")

    # -------------------------------------------------------------- misc
    def _check_ffprobe(self):
        if not find_ffprobe():
            self.log.appendPlainText(
                "WARNING: ffprobe (FFmpeg) was not found. Video metadata "
                "(fps, gamma, slow-motion) will be unavailable.\n"
                "Install FFmpeg and make sure ffprobe is in PATH, or place "
                "ffprobe.exe in a 'bin' folder next to the app.")
