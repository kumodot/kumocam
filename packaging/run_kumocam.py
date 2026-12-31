"""PyInstaller entry point for KumoCam."""

import os
import sys

if not getattr(sys, "frozen", False):   # run from source, any working folder
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kumocam.main import main

if __name__ == "__main__":
    sys.exit(main())
