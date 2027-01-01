"""Small previews, loaded in the background."""

from __future__ import annotations

import os
from typing import List

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QImageReader

from ..core.converter import extract_thumbnail_png

THUMB_W, THUMB_H = 72, 40


class ThumbWorker(QThread):
    """Small previews. Videos use their LRF proxy when there is one."""

    ready = Signal(int, str, QImage)   # row, source path, image
    failed = Signal(str)               # source path

    def __init__(self, jobs: List[tuple], parent=None):
        super().__init__(parent)
        self.jobs = jobs   # (row, source path, file to read)
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        for row, src_path, path in self.jobs:
            if self._cancel:
                return
            image = self._load(path)
            if not image.isNull():
                self.ready.emit(row, src_path, image)
            elif not self._cancel:
                self.failed.emit(src_path)

    @staticmethod
    def _load(path: str) -> QImage:
        stem, ext = os.path.splitext(path)
        ext = ext.lower()
        if ext == ".dng":   # read the JPG twin, Qt cannot decode raw files
            path, ext = stem + ".JPG", ".jpg"
        if ext in (".jpg", ".jpeg"):
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(THUMB_W * 2, THUMB_H * 2, Qt.KeepAspectRatio))
            image = reader.read()
        else:
            proxy = stem + ".LRF"
            image = QImage.fromData(extract_thumbnail_png(
                proxy if os.path.exists(proxy) else path, THUMB_H * 2))
        if not image.isNull():
            image = image.scaled(THUMB_W * 2, THUMB_H * 2, Qt.KeepAspectRatio,
                                 Qt.SmoothTransformation)
            image.setDevicePixelRatio(2.0)
        return image
