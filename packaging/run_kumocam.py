"""PyInstaller entry point for KumoCam."""

import os
import sys

if not getattr(sys, "frozen", False):   # run from source, any working folder
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kumocam.main import main

def selftest() -> int:
    """Check that a packaged build has what it needs (used by CI)."""
    import cv2
    import exifread, numpy, piexif, PIL, PySide6  # noqa: F401,E401
    from kumocam import VERSION_LABEL
    from kumocam.core.converter import find_ffmpeg, pick_ffmpeg_and_encoder
    from kumocam.core.probe import find_ffprobe
    ffmpeg, ffprobe = find_ffmpeg(), find_ffprobe()
    _, h264 = pick_ffmpeg_and_encoder("libx264")
    cv2.Stitcher_create()
    print(f"KumoCam {VERSION_LABEL}")
    print(f"PySide6 {PySide6.__version__}, OpenCV {cv2.__version__}")
    print(f"ffmpeg: {ffmpeg}\nffprobe: {ffprobe}\nH.264 encoder: {h264}")
    return 0 if ffmpeg and ffprobe else 1


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else main())
