"""Library index: duplicate detection against a previously used target.

The importer never touches the original DJI name - it only adds a prefix or
suffix - and `DJI_<YYYYMMDDHHMMSS>_<serial>_D` is unique per capture. So the
"core identity" of any file in the library can be recovered from its
filename regardless of which rename tags were used at import time. This
makes duplicate detection manifest-free: the target is walked live, so it
never goes stale when files are moved or deleted outside the app.

Identities:
- media file: DJI core name + extension (JPG and DNG twins are distinct)
- panorama: the segment folder name (e.g. 001_0104), which the importer
  preserves under .../PANORAMA/<folder>/
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Dict, List, Optional, Set

# DJI_20260824165237_0693_D  (camera core name inside any renamed file)
_DJI_CORE_RE = re.compile(r"(DJI_\d{14}_\d{4}[A-Za-z0-9]*)", re.IGNORECASE)
_LRF_RE = re.compile(r"_LRF(?=_|$)", re.IGNORECASE)
_PANO_DIR_RE = re.compile(r"^\d{3}_\d{4}$")

# Rename tags this app can add (resolution, fps, gamma, slow, orientation).
# Needed for files whose ORIGINAL name is not DJI_* (e.g. $R6E6711.JPG):
# their identity is the original stem with any tags stripped from the ends.
_TAG_RE = re.compile(
    r"^(?:\d+(?:\.\d+)?K|FHD|HD|\d+MP|\d+px|\d+fps|SLOW\d+|DLOG2?|REC709|HLG|"
    r"LAND|PORT|SQR)$", re.IGNORECASE)

SKIP_DIRS = {"CONVERTED", "STITCH"}


def _strip_tags(stem: str) -> str:
    """Remove leading/trailing rename tags: '21MP_$R6E6711' -> '$R6E6711',
    '$R6E6711_21MP_PORT' -> '$R6E6711'."""
    parts = stem.split("_")
    while len(parts) > 1 and _TAG_RE.match(parts[0]):
        parts.pop(0)
    while len(parts) > 1 and _TAG_RE.match(parts[-1]):
        parts.pop()
    return "_".join(parts)


def file_key(filename: str) -> str:
    """Core identity of a media file name, ignoring rename tags."""
    stem, ext = os.path.splitext(os.path.basename(filename))
    # An imported proxy is <name>_LRF.MP4: it must never pass for the video.
    if ext.lower() == ".mp4" and _LRF_RE.search(stem):
        ext = ".lrf"
        stem = _LRF_RE.sub("", stem)
    m = _DJI_CORE_RE.search(stem)
    core = m.group(1).upper() if m else _strip_tags(stem).upper()
    return f"{core}{ext.lower()}"


def pano_key(folder_name: str) -> str:
    return f"PANO::{folder_name.upper()}"


def library_paths(target: str) -> Dict[str, List[str]]:
    """Identity key -> paths in the library with that identity."""
    found: Dict[str, List[str]] = {}
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if d.upper() not in SKIP_DIRS]
        base = os.path.basename(dirpath)
        if _PANO_DIR_RE.match(base):
            found.setdefault(pano_key(base), []).append(dirpath)
        for fname in filenames:
            found.setdefault(file_key(fname), []).append(os.path.join(dirpath, fname))
    return found


def build_library_index(target: str) -> Set[str]:
    """Walk the target library and collect the identity keys of everything
    already imported. Fast: only reads directory names, never file content."""
    index: Set[str] = set()
    if not target or not os.path.isdir(target):
        return index
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = [d for d in dirnames if d.upper() not in SKIP_DIRS]
        base = os.path.basename(dirpath)
        if _PANO_DIR_RE.match(base):
            index.add(pano_key(base))
        for fname in filenames:
            index.add(file_key(fname))
    return index


# ---------------------------------------------------------------- listing
_SHOT_RE = re.compile(r"DJI_(\d{14})_", re.IGNORECASE)
_DATE_DIR_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}|unknown-date)$")
_PHOTO = {".jpg", ".jpeg", ".dng"}
_VIDEO = {".mp4", ".mov", ".lrf"}


@dataclass
class LibraryEntry:
    """One imported file (or panorama folder) in the target folder."""
    path: str
    size: int
    taken: datetime
    type_label: str
    resolution: str = ""
    fps: str = ""
    gamma: str = ""
    preview: str = ""                      # file to take the preview from
    compared: Optional[datetime] = None    # proven identical to the original
    missing: bool = False                  # recorded, but not there anymore


def list_library(target: str, cancelled: Callable[[], bool] = lambda: False
                 ) -> List[LibraryEntry]:
    """Everything imported into `target`, newest first. Resolution, fps and
    gamma come from the tags in the names, so no video has to be opened."""
    from .verify import Manifest
    proofs = Manifest(target).by_copy()
    found: List[LibraryEntry] = []
    seen: Set[str] = set()

    def proof_date(path: str, size: int, mtime: float) -> Optional[datetime]:
        entry = proofs.get(os.path.normcase(path))
        if entry and entry["size"] == size and abs(entry["copy_mtime"] - mtime) <= 2:
            try:
                return datetime.fromisoformat(entry["checked"])
            except (KeyError, ValueError):
                pass
        return None

    for dirpath, dirnames, filenames in os.walk(target):
        if cancelled():
            return []
        # Other projects may live next to the imports: "_name" and ".name"
        # folders are never ours.
        dirnames[:] = [d for d in dirnames
                       if d.upper() not in SKIP_DIRS and not d.startswith(("_", "."))]
        parts = os.path.relpath(dirpath, target).replace("\\", "/").split("/")
        ours = (bool(_DATE_DIR_RE.match(parts[0]))
                and bool({"PHOTOS", "VIDEOS", "PANORAMA"} & {p.upper() for p in parts[1:]}))
        pano = bool(_PANO_DIR_RE.match(os.path.basename(dirpath)))
        frames = []
        for fname in sorted(filenames):
            ext = os.path.splitext(fname)[1].lower()
            path = os.path.normpath(os.path.join(dirpath, fname))
            seen.add(os.path.normcase(path))
            if ext not in _PHOTO | _VIDEO:
                continue   # audio sidecars travel with their video
            if not (ours or _DJI_CORE_RE.search(fname) or os.path.normcase(path) in proofs):
                continue   # not something KumoCam imported
            try:
                st = os.stat(path)
            except OSError:
                continue
            compared = proof_date(path, st.st_size, st.st_mtime)
            if pano:
                frames.append((path, st, compared))
            else:
                found.append(_entry(path, st.st_size, st.st_mtime, compared))
        if frames:
            dates = [c for _, _, c in frames]
            found.append(LibraryEntry(
                path=os.path.normpath(dirpath), size=sum(st.st_size for _, st, _ in frames),
                taken=datetime.fromtimestamp(frames[0][1].st_mtime),
                type_label=f"Panorama ({len(frames)})", preview=frames[0][0],
                compared=max(dates) if all(dates) else None))

    for key, entry in proofs.items():
        path = os.path.normpath(os.path.join(target, entry["copy"]))
        if (key in seen or os.path.splitext(path)[1].lower() not in _PHOTO | _VIDEO
                or _PANO_DIR_RE.match(os.path.basename(os.path.dirname(path)))):
            continue
        gone = _entry(path, entry["size"], entry["copy_mtime"], None)
        gone.missing = True
        found.append(gone)
    found.sort(key=lambda e: e.taken, reverse=True)
    return found


def _entry(path: str, size: int, mtime: float, compared: Optional[datetime]) -> LibraryEntry:
    stem, ext = os.path.splitext(os.path.basename(path))
    ext = ext.lower()
    entry = LibraryEntry(path=path, size=size, taken=datetime.fromtimestamp(mtime),
                         type_label="Photo" if ext in _PHOTO else "Video",
                         preview=path, compared=compared)
    shot = _SHOT_RE.search(stem)
    if shot:
        try:
            entry.taken = datetime.strptime(shot.group(1), "%Y%m%d%H%M%S")
        except ValueError:
            pass
    if ext == ".lrf" or _LRF_RE.search(stem):
        entry.type_label = "Proxy (LRF)"
    for tag in stem.upper().split("_"):
        if re.fullmatch(r"\d+(\.\d+)?K|FHD|HD|\d+MP|\d+PX", tag):
            entry.resolution = tag
        elif re.fullmatch(r"\d+FPS", tag):
            entry.fps = tag.lower()
        elif re.fullmatch(r"SLOW\d+", tag):
            entry.fps = tag[4:] + "fps"
            entry.type_label = "Video (slow-mo)"
        elif re.fullmatch(r"DLOG2?|REC709|HLG", tag):
            entry.gamma = tag
    return entry
