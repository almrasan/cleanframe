"""Persistent application settings stored as JSON in the user config folder."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from cleanframe.paths import config_dir

log = logging.getLogger(__name__)


@dataclass
class AppSettings:
    # Selection / mask
    brush_radius: int = 18
    mask_expand_px: int = 4
    show_mask_overlay: bool = True

    # Engine
    engine: str = "opencv_telea"  # opencv_telea | opencv_ns | lama
    opencv_radius: int = 5
    lama_model_path: str = ""
    lama_max_side: int = 512
    lama_threads: int = 0            # 0 = all cores but one
    ai_fallback_to_opencv: bool = True  # use OpenCV when LaMa is unavailable or fails
    verify_output: bool = True       # re-open exported files and check them

    # Export
    crf: int = 18
    encoder_preset: str = "medium"
    audio_mode: str = "aac"  # aac | copy | none
    container: str = "mp4"
    output_suffix: str = "_restored"

    # Paths / misc
    ffmpeg_path: str = ""
    last_open_dir: str = ""
    last_export_dir: str = ""
    recent_files: list[str] = field(default_factory=list)

    @classmethod
    def default_path(cls) -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls, path: Path | None = None) -> "AppSettings":
        path = path or cls.default_path()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("settings root is not an object")
        except (OSError, ValueError) as exc:
            log.warning("Ignoring unreadable settings file %s: %s", path, exc)
            return cls()
        known = {f.name: f for f in fields(cls)}
        defaults = cls()
        kwargs = {}
        for key, value in data.items():
            if key not in known:
                continue
            expected = type(getattr(defaults, key))
            if isinstance(value, expected) and not (expected is int and isinstance(value, bool)):
                kwargs[key] = value
            else:
                log.warning("Ignoring setting %s with invalid value %r", key, value)
        return cls(**kwargs)

    def save(self, path: Path | None = None) -> None:
        path = path or self.default_path()
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            log.error("Could not save settings to %s: %s", path, exc)

    def add_recent(self, file_path: str, limit: int = 8) -> None:
        items = [p for p in self.recent_files if p.lower() != file_path.lower()]
        self.recent_files = [file_path, *items][:limit]
