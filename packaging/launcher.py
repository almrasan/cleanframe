"""Frozen-executable entry point (PyInstaller needs a script, not a package)."""

import sys

from cleanframe.app import main

if __name__ == "__main__":
    sys.exit(main())
