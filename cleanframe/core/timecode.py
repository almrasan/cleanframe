"""Frame <-> timecode helpers."""

from __future__ import annotations


def frame_to_timecode(frame: int, fps: float) -> str:
    """HH:MM:SS:FF (non-drop-frame)."""
    fps = fps if fps > 0 else 25.0
    nominal = max(1, round(fps))
    frame = max(0, int(frame))
    total_seconds = int(frame / fps)
    ff = int(round(frame - total_seconds * fps)) % nominal
    hh, rem = divmod(total_seconds, 3600)
    mm, ss = divmod(rem, 60)
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def format_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.1f}s"
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
