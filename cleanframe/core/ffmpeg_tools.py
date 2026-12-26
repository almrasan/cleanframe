"""Locating FFmpeg and reading stream information from it.

Lookup order: explicit path from settings -> CLEANFRAME_FFMPEG env var ->
ffmpeg.exe next to the frozen executable -> PATH -> the binary bundled with
the ``imageio-ffmpeg`` package.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class FFmpegError(RuntimeError):
    """FFmpeg is missing or reported a failure."""

    def __init__(self, message: str, stderr_tail: str = "") -> None:
        super().__init__(message)
        self.stderr_tail = stderr_tail

    def details(self) -> str:
        if not self.stderr_tail:
            return str(self)
        return f"{self}\n\nFFmpeg output:\n{self.stderr_tail}"


def _candidates(preferred: str | None) -> list[str]:
    out: list[str] = []
    if preferred:
        out.append(preferred)
    env = os.environ.get("CLEANFRAME_FFMPEG")
    if env:
        out.append(env)
    if getattr(sys, "frozen", False):
        out.append(str(Path(sys.executable).with_name("ffmpeg.exe")))
    which = shutil.which("ffmpeg")
    if which:
        out.append(which)
    try:
        import imageio_ffmpeg

        out.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as exc:  # package missing or binary not shipped
        log.debug("imageio-ffmpeg not usable: %s", exc)
    return out


def find_ffmpeg(preferred: str | None = None) -> str:
    for candidate in _candidates(preferred):
        if candidate and Path(candidate).is_file():
            return candidate
    raise FFmpegError(
        "FFmpeg was not found. Install FFmpeg or set its location in Settings."
    )


def ffmpeg_version(ffmpeg: str) -> str:
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        timeout=15,
    )
    first = (result.stdout or "").splitlines()
    return first[0] if first else "unknown"


@dataclass(frozen=True)
class StreamInfo:
    has_video: bool
    has_audio: bool
    audio_codec: str | None
    duration: float | None


_AUDIO_RE = re.compile(r"Stream #\d+:\d+\S*: Audio: ([\w-]+)")
_VIDEO_RE = re.compile(r"Stream #\d+:\d+\S*: Video: ")
_DURATION_RE = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


def probe_streams(path: str | Path, ffmpeg: str) -> StreamInfo:
    """Read stream layout from ``ffmpeg -i`` (no ffprobe needed)."""
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-i", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FFmpegError(f"Could not run FFmpeg: {exc}") from exc
    text = result.stderr or ""
    if "Invalid data found" in text or "No such file" in text:
        raise FFmpegError("FFmpeg could not read this file.", _tail(text))
    audio = _AUDIO_RE.search(text)
    dur = _DURATION_RE.search(text)
    duration = None
    if dur:
        h, m, s = dur.groups()
        duration = int(h) * 3600 + int(m) * 60 + float(s)
    return StreamInfo(
        has_video=bool(_VIDEO_RE.search(text)),
        has_audio=audio is not None,
        audio_codec=audio.group(1) if audio else None,
        duration=duration,
    )


def _tail(text: str, lines: int = 15) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])
