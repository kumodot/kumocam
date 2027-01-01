"""'Imported' list: everything in the target folder, no camera needed."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QHeaderView, QMenu, QTableWidget, QTableWidgetItem,
)

from ..core.library import LibraryEntry, list_library
from .table_utils import human_size
from .theme import color
from .thumbs import THUMB_H, THUMB_W, ThumbWorker

COLUMNS = [("Preview", 88), ("Type", 118), ("File", 400), ("Taken", 135),
           ("Resolution", 95), ("FPS", 75), ("Gamma", 80), ("Size", 85),
           ("Verified", 135), ("Folder", 260)]


class _ListWorker(QThread):
    done = Signal(list)

    def __init__(self, target: str, parent=None):
        super().__init__(parent)
        self.target = target
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        entries = list_library(self.target, lambda: self._cancel)
        if not self._cancel:
            self.done.emit(entries)


class HistoryTable(QTableWidget):
    loaded = Signal(str)   # summary text

    def __init__(self, parent=None):
        super().__init__(0, len(COLUMNS), parent)
        self.entries: List[LibraryEntry] = []
        self.summary = ""
        self._target = ""
        self._worker: Optional[_ListWorker] = None
        self._thumb_worker: Optional[ThumbWorker] = None
        self._thumbs: Dict[str, Optional[QPixmap]] = {}   # None = no preview

        self.setHorizontalHeaderLabels([c[0] for c in COLUMNS])
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(True)
        for col, (_, width) in enumerate(COLUMNS):
            self.setColumnWidth(col, width)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(THUMB_H + 8)
        self.setIconSize(QSize(THUMB_W, THUMB_H))
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setWordWrap(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.cellDoubleClicked.connect(lambda row, _col: self._open(row))

        # Previews only for the rows on screen, shortly after scrolling stops.
        self._visible_timer = QTimer(self)
        self._visible_timer.setSingleShot(True)
        self._visible_timer.setInterval(150)
        self._visible_timer.timeout.connect(self._load_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._visible_timer.start())

    # -------------------------------------------------------------- content
    def reload(self, target: str):
        """Read the target folder again, in the background."""
        self._stop_list()
        self._target = target
        if not target or not os.path.isdir(target):
            self._show([])
            return
        self._worker = _ListWorker(target)
        self._worker.done.connect(self._show)
        self._worker.start()

    def _show(self, entries: List[LibraryEntry]):
        self._stop_thumbs()
        self.entries = entries
        self.refresh()
        total = human_size(sum(e.size for e in entries))
        gone = sum(1 for e in entries if e.missing)
        self.summary = f"{len(entries)} imported, {total}" if entries else (
            "Nothing imported to this folder yet")
        if gone:
            self.summary += f" ({gone} moved or deleted since)"
        self.loaded.emit(self.summary)

    def refresh(self):
        """Fill the rows from self.entries (also after a theme change)."""
        self.setUpdatesEnabled(False)
        self.setRowCount(len(self.entries))
        for row, e in enumerate(self.entries):
            if e.missing:
                compared, tint = "copy not found", "hot"
            elif e.compared:
                compared, tint = e.compared.strftime("%Y-%m-%d %H:%M"), "accent"
            else:
                compared, tint = "not verified", "text_dim"
            folder = os.path.relpath(os.path.dirname(e.path), self._target)
            values = [e.type_label, os.path.basename(e.path),
                      e.taken.strftime("%Y-%m-%d %H:%M"), e.resolution, e.fps,
                      e.gamma, human_size(e.size), compared, folder]
            tints = {4: "accent", 5: "accent", 8: tint,
                     6: "hot" if e.gamma.startswith("DLOG") else "accent"}
            thumb = QTableWidgetItem()
            if self._thumbs.get(e.path):
                thumb.setData(Qt.DecorationRole, self._thumbs[e.path])
            self.setItem(row, 0, thumb)
            for col, value in enumerate(values, start=1):
                cell = QTableWidgetItem(value)
                if e.missing and col != 8:
                    cell.setForeground(color("text_dim"))
                elif col in tints:
                    cell.setForeground(color(tints[col]))
                self.setItem(row, col, cell)
        self.setUpdatesEnabled(True)
        self._visible_timer.start()

    # ------------------------------------------------------------- previews
    def showEvent(self, event):  # noqa: N802 (Qt API)
        super().showEvent(event)
        self._visible_timer.start()

    def resizeEvent(self, event):  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._visible_timer.start()

    def _load_visible(self):
        if not self.isVisible() or not self.entries:
            return
        first = max(0, self.rowAt(0))
        last = self.rowAt(self.viewport().height() - 1)
        last = len(self.entries) - 1 if last < 0 else last
        jobs = []
        for row in range(first, last + 1):
            e = self.entries[row]
            if e.path not in self._thumbs and not e.missing:
                jobs.append((row, e.path, e.preview))
        if not jobs:
            return
        self._stop_thumbs()
        self._thumb_worker = ThumbWorker(jobs)
        self._thumb_worker.ready.connect(self._thumb_ready)
        self._thumb_worker.failed.connect(lambda path: self._thumbs.setdefault(path, None))
        self._thumb_worker.start()

    def _thumb_ready(self, row: int, path: str, image: QImage):
        self._thumbs[path] = QPixmap.fromImage(image)
        if row < len(self.entries) and self.entries[row].path == path:
            self.item(row, 0).setData(Qt.DecorationRole, self._thumbs[path])

    # -------------------------------------------------------------- actions
    def _open(self, row: int):
        e = self.entries[row]
        if not e.missing:
            QDesktopServices.openUrl(QUrl.fromLocalFile(e.path))

    def _reveal(self, row: int):
        path = os.path.normpath(self.entries[row].path)
        if os.name == "nt":
            subprocess.Popen(f'explorer /select,"{path}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _menu(self, pos):
        row = self.rowAt(pos.y())
        if row < 0 or self.entries[row].missing:
            return
        menu = QMenu(self)
        menu.addAction("Open", lambda: self._open(row))
        menu.addAction("Show in folder", lambda: self._reveal(row))
        menu.exec(self.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------- lifetime
    def _stop_list(self):
        if self._worker is not None:
            self._worker.done.disconnect(self._show)
            self._worker.cancel()
            self._worker.wait()
            self._worker = None

    def _stop_thumbs(self):
        if self._thumb_worker is not None:
            self._thumb_worker.cancel()
            self._thumb_worker.wait()
            self._thumb_worker = None

    def shutdown(self):
        self._visible_timer.stop()
        self._stop_list()
        self._stop_thumbs()
