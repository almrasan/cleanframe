"""Application-wide logging: rotating file in the user data folder plus stderr."""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

from cleanframe.paths import log_dir

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: int = logging.INFO) -> Path:
    log_file = log_dir() / "cleanframe.log"
    root = logging.getLogger()
    if getattr(root, "_cleanframe_configured", False):
        return log_file
    root.setLevel(level)

    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(file_handler)

    if sys.stderr is not None:  # stderr is None in windowed PyInstaller builds
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(stream)

    root._cleanframe_configured = True  # type: ignore[attr-defined]
    return log_file
