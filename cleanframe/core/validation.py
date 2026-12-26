"""Validation of imported video files."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from cleanframe.core.ffmpeg_tools import FFmpegError, probe_streams
from cleanframe.core.video_reader import VideoOpenError, VideoReader

log = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = (
    ".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".wmv", ".mpg", ".mpeg", ".ts",
)
MAX_DIMENSION = 8192


class VideoValidationError(ValueError):
    pass


@dataclass(frozen=True)
class VideoInfo:
    path: Path
    width: int
    height: int
    fps: float
    frame_count: int
    codec: str
    has_audio: bool
    audio_codec: str | None

    @property
    def duration(self) -> float:
        return self.frame_count / self.fps if self.fps else 0.0

    @property
    def fps_fraction(self) -> Fraction:
        """Exact rate for FFmpeg, e.g. 29.97 -> 30000/1001."""
        return Fraction(self.fps).limit_denominator(1001)


def file_filter() -> str:
    patterns = " ".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
    return f"Video files ({patterns});;All files (*.*)"


def validate_video(path: str | Path, ffmpeg: str | None = None) -> VideoInfo:
    """Check that ``path`` is a readable video and return its properties.

    ``ffmpeg`` is optional; when given, audio streams are detected too.
    """
    path = Path(path)
    if not path.exists():
        raise VideoValidationError(f"File not found: {path}")
    if not path.is_file():
        raise VideoValidationError(f"Not a file: {path}")
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise VideoValidationError(
            f"Unsupported file type '{path.suffix}'. Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
        )
    if path.stat().st_size == 0:
        raise VideoValidationError(f"File is empty: {path.name}")

    try:
        reader = VideoReader(path)
    except VideoOpenError as exc:
        raise VideoValidationError(f"{exc}. The file may be corrupt or use an unsupported codec.") from exc
    with reader:
        if reader.width <= 0 or reader.height <= 0:
            raise VideoValidationError("The file has no readable video stream.")
        if reader.width > MAX_DIMENSION or reader.height > MAX_DIMENSION:
            raise VideoValidationError(
                f"Resolution {reader.width}x{reader.height} exceeds the {MAX_DIMENSION}px limit."
            )
        first = reader.read(0)
        if first is None:
            raise VideoValidationError("No frames could be decoded from this file.")
        frame_count = reader.frame_count
        if frame_count <= 0:
            frame_count = sum(1 for _ in reader.frames(0))
        info_kwargs = dict(
            path=path,
            width=first.shape[1],
            height=first.shape[0],
            fps=reader.fps,
            frame_count=max(1, frame_count),
            codec=reader.fourcc,
        )

    has_audio, audio_codec = False, None
    if ffmpeg:
        try:
            streams = probe_streams(path, ffmpeg)
            has_audio, audio_codec = streams.has_audio, streams.audio_codec
        except FFmpegError as exc:
            log.warning("Audio probe failed for %s: %s", path, exc)
    return VideoInfo(has_audio=has_audio, audio_codec=audio_codec, **info_kwargs)
