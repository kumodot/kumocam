"""Proof that a copy is identical to the camera file.

The importer hashes every file while reading it from the camera, then reads
the copy back from the disk (bypassing the system cache) and compares. Each
success is one line in <target>/.kumocam_manifest.jsonl, so the proof is
still there days later. Files are only ever deleted from the camera on the
strength of that proof, never because of a matching name.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime
from typing import Dict, Iterator, List, Optional, Tuple

CHUNK = 8 * 1024 * 1024
MANIFEST_NAME = ".kumocam_manifest.jsonl"
MTIME_SLACK = 2.0   # seconds; FAT/exFAT cards store coarse timestamps


class CopyCancelled(Exception):
    """The user cancelled in the middle of a file."""


def new_hash():
    return hashlib.blake2b(digest_size=32)


def hash_file(path: str, step=lambda n: None, cancelled=lambda: False,
              uncached: bool = False) -> str:
    """Hash of the file content. uncached=True reads from the disk itself
    instead of the copy Windows still holds in memory."""
    h = new_hash()
    for block in (_read_uncached(path) if uncached else _read(path)):
        if cancelled():
            raise CopyCancelled()
        h.update(block)
        step(len(block))
    return h.hexdigest()


def _read(path: str) -> Iterator[bytes]:
    with open(path, "rb") as fh:
        while True:
            block = fh.read(CHUNK)
            if not block:
                return
            yield block


def _read_uncached(path: str) -> Iterator[memoryview]:
    if sys.platform == "darwin":
        import fcntl
        with open(path, "rb", buffering=0) as fh:
            fcntl.fcntl(fh, fcntl.F_NOCACHE, 1)
            while block := fh.read(CHUNK):
                yield block
        return
    if os.name != "nt":
        yield from _read(path)
        return

    import ctypes
    import mmap
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                wintypes.HANDLE]
    k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                             ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    no_buffering, sequential = 0x20000000, 0x08000000
    handle = k32.CreateFileW(path, 0x80000000, 0x7, None, 3,
                             no_buffering | sequential, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        yield from _read(path)   # e.g. a network share that refuses the flag
        return
    try:
        buffer = mmap.mmap(-1, CHUNK)   # page aligned, as unbuffered I/O needs
        address = ctypes.addressof(ctypes.c_char.from_buffer(buffer))
        count = wintypes.DWORD()
        while True:
            if not k32.ReadFile(handle, address, CHUNK, ctypes.byref(count), None):
                error = ctypes.get_last_error()
                if error == 38:   # end of file
                    return
                raise ctypes.WinError(error)
            if count.value == 0:
                return
            yield memoryview(buffer)[:count.value]
    finally:
        k32.CloseHandle(handle)


class Manifest:
    """Verified copies recorded in one target folder."""

    def __init__(self, target: str):
        self.target = os.path.abspath(target)
        self.path = os.path.join(self.target, MANIFEST_NAME)
        self._entries: Dict[Tuple[str, int], List[dict]] = {}
        try:
            with open(self.path, encoding="utf-8") as fh:
                for text in fh:
                    try:
                        entry = json.loads(text)
                        self._index(entry)
                    except (ValueError, KeyError, TypeError):
                        continue   # a line cut short by a power loss
        except OSError:
            pass

    def _index(self, entry: dict):
        key = (entry["name"].lower(), int(entry["size"]))
        float(entry["mtime"]), float(entry["copy_mtime"]), entry["copy"]
        self._entries.setdefault(key, []).append(entry)

    def add(self, src: str, src_stat: os.stat_result, digest: str, copy: str):
        entry = {
            "name": os.path.basename(src),
            "size": src_stat.st_size,
            "mtime": src_stat.st_mtime,
            "hash": "blake2b-256:" + digest,
            "copy": os.path.relpath(copy, self.target).replace("\\", "/"),
            "copy_mtime": os.stat(copy).st_mtime,
            "checked": datetime.now().isoformat(timespec="seconds"),
        }
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._index(entry)

    def by_copy(self) -> Dict[str, dict]:
        """Latest entry per copy, keyed by its normalized full path."""
        return {os.path.normcase(os.path.normpath(os.path.join(self.target, e["copy"]))): e
                for entries in self._entries.values() for e in entries}

    def proof(self, src: str) -> Optional[str]:
        """Path of the verified copy, if the camera file is still the one
        that was hashed and the copy is still there, unchanged."""
        try:
            st = os.stat(src)
        except OSError:
            return None
        key = (os.path.basename(src).lower(), st.st_size)
        for entry in self._entries.get(key, []):
            if abs(entry["mtime"] - st.st_mtime) > MTIME_SLACK:
                continue
            copy = os.path.join(self.target, entry["copy"])
            try:
                cs = os.stat(copy)
            except OSError:
                continue
            if (cs.st_size == st.st_size
                    and abs(cs.st_mtime - entry["copy_mtime"]) <= MTIME_SLACK
                    and cs.st_dev != st.st_dev):   # never "saved" on the camera itself
                return os.path.normpath(copy)
        return None
