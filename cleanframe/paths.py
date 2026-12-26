"""Per-user locations for settings, logs and downloaded models."""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "CleanFrame"


def _base_dir(env_var: str, fallback: Path) -> Path:
    override = os.environ.get("CLEANFRAME_HOME")
    if override:
        return Path(override)
    root = os.environ.get(env_var)
    return (Path(root) if root else fallback) / APP_DIR_NAME


def config_dir() -> Path:
    path = _base_dir("APPDATA", Path.home() / ".config")
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    path = _base_dir("LOCALAPPDATA", Path.home() / ".local" / "share")
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_dir() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    path = data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path
