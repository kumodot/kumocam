import sys as _sys

__version__ = "0.16.1"

# macOS builds are an early alpha, and the UI says so next to the version.
VERSION_LABEL = __version__ + (" Mac alpha" if _sys.platform == "darwin" else "")
