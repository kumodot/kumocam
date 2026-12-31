"""Freeing space on the camera: what may be deleted, and deleting it.

Rules:
- Only files under <camera drive>/DCIM, never folders the user added.
- Every original needs a proof (see verify.py), checked again right before
  the delete. Separate audio (AAC/WAV) counts as an original.
- The LRF proxy goes together with its video: it is only a preview of it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, Iterable, List

from PySide6.QtCore import QThread, Signal

from .library import file_key, library_paths, pano_key
from .scanner import MediaItem
from .verify import CopyCancelled, Manifest, hash_file

AUDIO_EXTS = {".aac", ".wav"}


@dataclass
class Plan:
    """One item on the camera that is already in the target folder."""
    item: MediaItem
    originals: List[str] = field(default_factory=list)   # need a proof
    proxies: List[str] = field(default_factory=list)     # follow the video
    unproven: List[str] = field(default_factory=list)
    size: int = 0

    @property
    def ready(self) -> bool:
        return not self.unproven


def build_plans(items: Iterable[MediaItem], manifest: Manifest,
                roots: Iterable[str]) -> List[Plan]:
    """Plans for the items that are in the target folder. New files get no
    plan at all, so they can never be deleted."""
    items = list(items)
    dcims = [os.path.normcase(os.path.join(os.path.abspath(r), "DCIM", ""))
             for r in roots]
    listed = {os.path.normcase(i.src_path) for i in items}
    folders: Dict[str, List[str]] = {}
    plans = []
    for item in items:
        where = os.path.normcase(os.path.abspath(item.src_path))
        if not any(where.startswith(d) for d in dcims):
            continue
        plan = Plan(item)
        if item.kind == "panorama":
            plan.originals = list(item.pano_files)
        else:
            plan.originals = [item.src_path]
            if item.ext not in (".lrf", ".jpg", ".jpeg", ".dng"):
                folder, name = os.path.split(item.src_path)
                if folder not in folders:
                    try:
                        folders[folder] = os.listdir(folder)
                    except OSError:
                        folders[folder] = []
                stem = os.path.splitext(name)[0].lower()
                for other in folders[folder]:
                    other_stem, ext = os.path.splitext(other)
                    path = os.path.join(folder, other)
                    if other_stem.lower() != stem:
                        continue
                    if ext.lower() in AUDIO_EXTS:
                        plan.originals.append(path)
                    elif ext.lower() == ".lrf":
                        # A proxy the user chose to import is an original too.
                        chosen = os.path.normcase(path) in listed
                        (plan.originals if chosen else plan.proxies).append(path)
        plan.unproven = [p for p in plan.originals if not manifest.proof(p)]
        if plan.unproven and not item.in_library:
            continue
        for path in plan.originals + plan.proxies:
            try:
                plan.size += os.path.getsize(path)
            except OSError:
                pass
        plans.append(plan)
    return plans


class CheckWorker(QThread):
    """Compares camera files with copies that have no proof yet (older
    imports, moved copies) and records the ones that match."""

    progress = Signal(object, object, str)   # bytes, total bytes, file name
    finished_ok = Signal(int, list)          # files proven, problems

    def __init__(self, plans: List[Plan], manifest: Manifest, parent=None):
        super().__init__(parent)
        self.plans, self.manifest = plans, manifest
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        paths = library_paths(self.manifest.target)
        work = [(plan, src) for plan in self.plans for src in plan.unproven]
        total = 2 * sum(_size(src) for _, src in work)
        done, proven, problems = 0, 0, []
        for plan, src in work:
            name = os.path.basename(src)
            start = done

            def step(n: int):
                nonlocal done
                done += n
                self.progress.emit(min(done, total), total, name)

            try:
                before = os.stat(src)
                if plan.item.kind == "panorama":
                    copies = [os.path.join(d, name) for d in
                              paths.get(pano_key(plan.item.display_name), [])]
                else:
                    copies = paths.get(file_key(name), [])
                copies = [c for c in copies if _size(c) == before.st_size]
                match = ""
                if copies:
                    digest = hash_file(src, step, lambda: self._cancel)
                    match = next((c for c in copies if hash_file(
                        c, step, lambda: self._cancel, uncached=True) == digest), "")
                if match:
                    self.manifest.add(src, before, digest, match)
                    proven += 1
                else:
                    problems.append(f"{name}: no identical copy in the target folder")
            except CopyCancelled:
                break
            except OSError as exc:
                problems.append(f"{name}: {exc}")
            done = start + 2 * _size(src)
        self.finished_ok.emit(proven, problems)


class DeleteWorker(QThread):
    progress = Signal(int, int, str)          # done, total, name
    finished_ok = Signal(list, object, list)  # deleted items, bytes freed, errors

    def __init__(self, plans: List[Plan], manifest: Manifest, parent=None):
        super().__init__(parent)
        self.plans, self.manifest = [p for p in plans if p.ready], manifest
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        deleted, freed, errors = [], 0, []
        for n, plan in enumerate(self.plans, start=1):
            if self._cancel:
                break
            name = plan.item.display_name
            self.progress.emit(n, len(self.plans), name)
            # Ask again now: the disk or the copy may be gone since the scan.
            if not all(self.manifest.proof(p) for p in plan.originals):
                errors.append(f"{name}: kept, its copy could not be confirmed")
                continue
            try:
                for path in plan.originals + plan.proxies:
                    if not os.path.exists(path):
                        continue
                    size = _size(path)
                    os.remove(path)
                    freed += size
                if plan.item.kind == "panorama":
                    try:
                        os.rmdir(plan.item.src_path)
                    except OSError:
                        pass   # something else lives there: leave it
                deleted.append(plan.item)
            except OSError as exc:
                errors.append(f"{name}: {exc}")
        self.finished_ok.emit(deleted, freed, errors)


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0
