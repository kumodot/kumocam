"""Import engine: copies the confirmed items into the target folder.

Layout produced:

    <target>/
        2026-08-24/
            PHOTOS/    48MP_DJI_20260826192734_0020_D.JPG (+ .DNG twin)
            VIDEOS/    4K_60fps_DLOG_DJI_20260824165237_0693_D.MP4
                       (slow-motion .AAC sidecar copied with matching name)
            PANORAMA/  001_0104/PANO_0001.JPG ...
        2026-08-26/
            ...

Copies preserve the original modification
timestamps - the file history stays intact. Optional portrait/landscape
subfolders can be enabled.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from typing import List

from PySide6.QtCore import QThread, Signal

from .scanner import MediaItem
from .verify import CHUNK, CopyCancelled, Manifest, hash_file, new_hash


@dataclass
class ImportOptions:
    target: str = ""
    split_orientation: bool = False   # PHOTOS/PORTRAIT, PHOTOS/LANDSCAPE ...
    on_conflict: str = "skip"         # 'skip' | 'rename'
    # LRF proxies are plain low-resolution MP4s; when enabled, an imported
    # X.LRF becomes X_LRF.MP4 (playable anywhere, and the _LRF suffix keeps
    # it distinct from the full-quality MP4 in duplicate detection).
    rename_lrf_to_mp4: bool = False


def _safe_copy(src: str, dest: str, copied=lambda n: None,
               checked=lambda n: None, cancelled=lambda: False) -> str:
    """Copy under a temporary name, read the copy back from the disk, compare
    hashes, then rename. A cancelled, interrupted or damaged copy is removed,
    so whatever carries the final name is identical to the camera file.
    copied(n) / checked(n) report progress in bytes. Returns the hash."""
    part = dest + ".part"
    try:
        before = os.stat(src)
        digest = new_hash()
        with open(src, "rb") as fin, open(part, "wb") as fout:
            while True:
                if cancelled():
                    raise CopyCancelled()
                block = fin.read(CHUNK)
                if not block:
                    break
                digest.update(block)
                fout.write(block)
                copied(len(block))
            fout.flush()
            os.fsync(fout.fileno())
        after = os.stat(src)
        if (after.st_size, after.st_mtime) != (before.st_size, before.st_mtime):
            raise OSError("the camera file changed during the copy")
        if hash_file(part, checked, cancelled, uncached=True) != digest.hexdigest():
            raise OSError("the copy differs from the camera file, import it again")
        shutil.copystat(src, part)
        os.replace(part, dest)
        return digest.hexdigest()
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise


class ImportWorker(QThread):
    """Runs the copy in a background thread so the UI stays responsive."""

    progress = Signal(int, int, str)      # done, total, current file
    # copied, checked, total bytes (object: they can exceed 32 bits)
    bytes_progress = Signal(object, object, object)
    finished_ok = Signal(int, int, list)  # copied, skipped, error list

    def __init__(self, items: List[MediaItem], options: ImportOptions, parent=None):
        super().__init__(parent)
        self.items = [i for i in items if i.selected]
        self.options = options
        self._cancel = False
        self._bytes_total = sum(i.size for i in self.items)
        self._bytes_done = 0
        self._bytes_checked = 0
        self.manifest = Manifest(options.target)
        self.manifest_error = ""

    def cancel(self):
        self._cancel = True

    # ------------------------------------------------------------------
    def run(self):
        copied = skipped = 0
        errors: list[str] = []
        total = sum(len(i.pano_files) if i.kind == "panorama" else 1 for i in self.items)
        done = 0

        for item in self.items:
            if self._cancel:
                break
            try:
                if item.kind == "panorama":
                    done, c, s = self._copy_panorama(item, done, total)
                    copied += c
                    skipped += s
                else:
                    done += 1
                    self.progress.emit(done, total, item.display_name)
                    before = self._bytes_done
                    outcome = self._copy_media(item)
                    # Skipped files and small size differences still count.
                    self._bytes_done = self._bytes_checked = before + item.size
                    self._emit_bytes()
                    if outcome == "copied":
                        copied += 1
                    else:
                        skipped += 1
            except CopyCancelled:
                break
            except Exception as exc:
                errors.append(f"{item.display_name}: {exc}")

        self.finished_ok.emit(copied, skipped, errors)

    # ------------------------------------------------------------------
    def _date_folder(self, item: MediaItem) -> str:
        dt = item.meta.creation
        return dt.strftime("%Y-%m-%d") if dt else "unknown-date"

    def _media_folder(self, item: MediaItem) -> str:
        parts = [self.options.target, self._date_folder(item)]
        if item.kind == "panorama":
            parts.append("PANORAMA")
        else:
            parts.append("PHOTOS" if item.kind == "photo" else "VIDEOS")
            if self.options.split_orientation and item.meta.orientation:
                parts.append(item.meta.orientation.upper())
        return os.path.join(*parts)

    def _copy_media(self, item: MediaItem) -> str:
        folder = self._media_folder(item)
        os.makedirs(folder, exist_ok=True)
        name = item.new_name or item.display_name
        if self.options.rename_lrf_to_mp4 and name.lower().endswith(".lrf"):
            name = name[:-4] + "_LRF.MP4"
        dest = os.path.join(folder, name)

        dest = self._resolve_conflict(dest)
        if dest is None:
            return "skipped"

        self._copy(item.src_path, dest)
        item.dest_path = dest

        # Slow-motion / external-mic AAC sidecar follows its video, renamed
        # consistently with the new video name.
        if item.sidecar_aac and os.path.exists(item.sidecar_aac):
            new_stem = os.path.splitext(os.path.basename(dest))[0]
            aac_dest = os.path.join(folder, new_stem + ".AAC")
            aac_dest_checked = self._resolve_conflict(aac_dest)
            if aac_dest_checked:
                self._copy(item.sidecar_aac, aac_dest_checked)
        return "copied"

    def _copy_panorama(self, item: MediaItem, done: int, total: int):
        folder = os.path.join(self._media_folder(item), item.display_name)
        os.makedirs(folder, exist_ok=True)
        copied = skipped = 0
        for src in item.pano_files:
            if self._cancel:
                break
            done += 1
            self.progress.emit(done, total, f"{item.display_name}/{os.path.basename(src)}")
            dest = self._resolve_conflict(os.path.join(folder, os.path.basename(src)))
            if dest is None:
                skipped += 1
                continue
            self._copy(src, dest)
            copied += 1
        item.dest_path = folder
        return done, copied, skipped

    def _copy(self, src: str, dest: str):
        def copied(n: int):
            self._bytes_done += n
            self._emit_bytes()

        def checked(n: int):
            self._bytes_checked += n
            self._emit_bytes()

        src_stat = os.stat(src)
        digest = _safe_copy(src, dest, copied, checked, lambda: self._cancel)
        try:
            self.manifest.add(src, src_stat, digest, dest)
        except OSError as exc:   # the copy itself is fine
            self.manifest_error = str(exc)

    def _emit_bytes(self):
        self.bytes_progress.emit(self._bytes_done, self._bytes_checked,
                                 self._bytes_total)

    def _resolve_conflict(self, dest: str):
        if not os.path.exists(dest):
            return dest
        if self.options.on_conflict == "skip":
            return None
        stem, ext = os.path.splitext(dest)
        n = 1
        while os.path.exists(f"{stem}_{n}{ext}"):
            n += 1
        return f"{stem}_{n}{ext}"
