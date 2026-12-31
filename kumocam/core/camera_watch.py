"""Notices when an Osmo Pocket (or its SD card) is plugged in.

Polls only the list of mounted drives, which costs nothing and never wakes
sleeping hard disks. A drive is read only once, right after it appears.
"""

from __future__ import annotations

from typing import Dict, List, Set

from PySide6.QtCore import QObject, QTimer, Signal

from .drives import Volume, describe_root, mounted_roots

POLL_MS = 1500
READY_TRIES = 8     # ticks to wait for a new drive to become readable
SETTLE_TICKS = 2    # ticks to wait for the second drive (internal + SD card)


class CameraWatcher(QObject):
    connected = Signal(list)   # list[Volume], one signal per camera plugged in
    drives_changed = Signal()  # any drive appeared (and is readable) or left

    def __init__(self, parent=None, roots=mounted_roots, describe=describe_root):
        super().__init__(parent)
        self._roots = roots
        self._describe = describe
        self._known: Set[str] = set()
        self._pending: Dict[str, int] = {}
        self._found: Dict[str, Volume] = {}
        self._cards: Dict[str, Volume] = {}   # unrecognized DCIM cards
        self._settle = 0
        self._listed: Set[str] = set()   # arrivals already reported
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.tick)

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def start(self):
        """Begin watching. Drives already mounted now are not announced."""
        if self.running:
            return
        self._known = set(self._roots())
        self._pending.clear()
        self._found.clear()
        self._cards.clear()
        self._timer.start()

    def stop(self):
        self._timer.stop()

    def tick(self):
        now = set(self._roots())
        changed = bool(self._known - now)
        for root in self._known - now:
            self._listed.discard(root)
            self._pending.pop(root, None)
            self._found.pop(root, None)
            self._cards.pop(root, None)
        for root in now - self._known:
            self._pending[root] = READY_TRIES
        self._known = now

        if self._found:
            self._settle -= 1
        for root in list(self._pending):
            vol = self._describe(root)
            if vol is not None and root not in self._listed:
                self._listed.add(root)
                changed = True
            if vol is not None and vol.looks_like_osmo:
                self._found[root] = vol
                self._settle = SETTLE_TICKS
                del self._pending[root]
            else:
                if vol is not None and vol.has_dcim:
                    self._cards[root] = vol
                self._pending[root] -= 1
                if self._pending[root] <= 0:
                    del self._pending[root]
                    self._cards.pop(root, None)
        if changed:
            self.drives_changed.emit()
        if self._found and self._settle <= 0:
            # A card that showed up together with the camera belongs to it,
            # even when it is too empty to be recognized on its own.
            both = {**self._cards, **self._found}
            volumes: List[Volume] = [both[r] for r in sorted(both)]
            for root in both:
                self._pending.pop(root, None)
            self._found.clear()
            self._cards.clear()
            self.connected.emit(volumes)
