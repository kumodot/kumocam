"""'Free up camera' dialog: check older copies, then delete verified files."""

from __future__ import annotations

import time
from typing import List

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton,
    QVBoxLayout,
)

from ..core.cleanup import CheckWorker, DeleteWorker, Plan
from ..core.verify import Manifest
from .deck import FitLabel
from .theme import color

HOLD_SECONDS = 2.0


class HoldButton(QPushButton):
    """Fires `held` only after being held down (mouse or space bar)."""

    held = Signal()

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoDefault(False)
        self._since = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self.pressed.connect(self._start)
        self.released.connect(self._stop)

    def _start(self):
        self._since = time.monotonic()
        self._timer.start()

    def _stop(self):
        self._timer.stop()
        self.update()

    def _share(self) -> float:
        if not self._timer.isActive():
            return 0.0
        return min(1.0, (time.monotonic() - self._since) / HOLD_SECONDS)

    def _tick(self):
        done = self._share() >= 1.0
        self.update()
        if done:
            self._timer.stop()
            self.held.emit()

    def paintEvent(self, _event):  # noqa: N802 (Qt API)
        p = QPainter(self)
        hot = color("hot")
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        fill = QRectF(box)
        fill.setWidth(box.width() * self._share())
        p.fillRect(fill, hot)
        p.setPen(color("text") if self.hasFocus() else hot)
        p.drawRect(box)
        font = self.font()
        font.setBold(True)
        p.setFont(font)
        p.setPen(hot)
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.setClipRect(fill)   # dark text where the button is already filled
        p.setPen(color("bg"))
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.end()


class FreeUpDialog(QDialog):
    """After exec(): .deleted (items), .freed (bytes), .errors (texts)."""

    def __init__(self, parent, plans: List[Plan], manifest: Manifest, human_size):
        super().__init__(parent)
        self.plans, self.manifest, self.human_size = plans, manifest, human_size
        self.deleted, self.freed, self.errors = [], 0, []
        self.worker = None
        self.setObjectName("deckDialog")
        self.setWindowTitle("Free up camera")
        self.setMinimumWidth(620)

        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(12)
        title = FitLabel("Free up camera")
        title.setProperty("kind", "title")
        box.addWidget(title)
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        box.addWidget(self.lbl)
        self.list = QPlainTextEdit()
        self.list.setReadOnly(True)
        self.list.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.list.setFixedHeight(150)
        box.addWidget(self.list)

        check_row = QHBoxLayout()
        self.lbl_unchecked = QLabel()
        self.lbl_unchecked.setProperty("kind", "dim")
        self.lbl_unchecked.setWordWrap(True)
        self.btn_check = QPushButton("Check them now")
        self.btn_check.setAutoDefault(False)
        self.btn_check.clicked.connect(self._check)
        check_row.addWidget(self.lbl_unchecked, stretch=1)
        check_row.addWidget(self.btn_check)
        box.addLayout(check_row)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        box.addWidget(self.progress)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_delete = HoldButton()
        self.btn_delete.setFixedHeight(40)
        self.btn_delete.setMinimumWidth(230)
        self.btn_delete.held.connect(self._delete)
        self.btn_keep = QPushButton()
        self.btn_keep.setFixedHeight(40)
        self.btn_keep.setMinimumWidth(170)
        self.btn_keep.setProperty("accent", True)
        self.btn_keep.setDefault(True)
        self.btn_keep.clicked.connect(self._keep_or_stop)
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_keep)
        box.addLayout(row)
        self._show_question()
        self.btn_keep.setFocus()

    # ---------------------------------------------------------- question
    def _show_question(self, note: str = ""):
        ready = [p for p in self.plans if p.ready]
        pending = [p for p in self.plans if not p.ready]
        size = self.human_size(sum(p.size for p in ready))
        if ready:
            text = (f"Delete {_items(len(ready))} ({size}) from the camera?\n\n"
                    f"Each one was compared with its copy in {self.manifest.target} "
                    "and is identical. The LRF preview of each video goes with it.\n\n"
                    "This cannot be undone: nothing goes to the Recycle Bin, and "
                    "the copy on this computer becomes the only one.")
        else:
            text = "No file on the camera has a checked copy yet, so nothing can be deleted."
        self.lbl.setText(f"{note}\n\n{text}" if note else text)
        self.list.setPlainText("\n".join(
            f"{p.item.display_name}   {self.human_size(p.size)}   >   "
            f"{self.manifest.proof(p.originals[0]) or ''}" for p in ready))
        self.list.setVisible(bool(ready))
        if note:
            why = "no identical copy was found for them."
        else:
            why = ("they look imported, but were never compared (older version, "
                   "or the copy was moved or changed).")
        self.lbl_unchecked.setText(
            f"{_items(len(pending))} will stay on the camera: {why}" if pending else "")
        self.lbl_unchecked.setVisible(bool(pending))
        self.btn_check.setVisible(bool(pending) and not note)
        self.progress.setVisible(False)
        self.btn_delete.setVisible(bool(ready))
        self.btn_delete.setText(f"Hold to delete {len(ready)}")
        self.btn_keep.setText("Keep everything" if ready else "Close")
        self.btn_keep.setEnabled(True)
        self._fit()

    def _fit(self):
        """Grow to the wrapped text; Qt does not do it after a text change."""
        box = self.layout()
        box.activate()
        width = max(self.width(), self.minimumWidth())
        self.resize(width, box.totalHeightForWidth(width))

    def _show_working(self, text: str):
        self.lbl.setText(text)
        for w in (self.list, self.lbl_unchecked, self.btn_check, self.btn_delete):
            w.setVisible(False)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.btn_keep.setText("Stop")
        self._fit()

    # -------------------------------------------------------------- work
    def _check(self):
        pending = [p for p in self.plans if not p.ready]
        self._show_working("Comparing the camera files with their copies...")
        self.worker = CheckWorker(pending, self.manifest)
        self.worker.progress.connect(lambda done, total, name: (
            self.progress.setValue(int(1000 * done / max(1, total))),
            self.lbl.setText(f"Comparing {name}\n{self.human_size(done)} of "
                             f"{self.human_size(total)}")))
        self.worker.finished_ok.connect(self._checked)
        self.worker.start()

    def _checked(self, proven: int, problems: List[str]):
        self._end_worker()
        for plan in self.plans:
            plan.unproven = [p for p in plan.originals if not self.manifest.proof(p)]
        note = f"{proven} files compared and identical."
        if problems:
            note += "\nNot confirmed: " + "; ".join(problems[:6])
            if len(problems) > 6:
                note += f"; and {len(problems) - 6} more"
        self._show_question(note)

    def _delete(self):
        self._show_working("Deleting...")
        self.worker = DeleteWorker(self.plans, self.manifest)
        self.worker.progress.connect(lambda done, total, name: (
            self.progress.setValue(int(1000 * done / max(1, total))),
            self.lbl.setText(f"Deleting {done} of {total}: {name}")))
        self.worker.finished_ok.connect(self._finished)
        self.worker.start()

    def _finished(self, deleted: list, freed, errors: List[str]):
        self._end_worker()
        self.deleted, self.freed, self.errors = deleted, freed, errors
        self.accept()

    def _end_worker(self):
        self.worker.wait()
        self.worker = None

    def _keep_or_stop(self):
        if self.worker is None:
            super().reject()
        else:
            self.worker.cancel()   # its finished signal moves the dialog on
            self.btn_keep.setEnabled(False)

    def reject(self):   # Esc or the window's X
        self._keep_or_stop()


def _items(n: int) -> str:
    return f"{n} item" if n == 1 else f"{n} items"
