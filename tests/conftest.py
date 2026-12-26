from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from cleanframe.core.ffmpeg_tools import CREATE_NO_WINDOW, find_ffmpeg

# Keep settings/logs/models written by tests out of the real user profile,
# and run Qt headless so the suite works without a display.
os.environ.setdefault("CLEANFRAME_HOME", str(Path(__file__).parent / ".cleanframe_home"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Some tests open broken files on purpose; keep FFmpeg (inside OpenCV) from printing about them.
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")

W, H, FPS, FRAMES = 320, 240, 25, 40
OVERLAY = (230, 190, 300, 225)  # x0, y0, x1, y1 of the synthetic overlay


def background(index: int) -> np.ndarray:
    """Smooth, slowly moving gradient: easy to restore, easy to verify."""
    x = np.linspace(0, 1, W, dtype=np.float32)
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    shift = index / FRAMES
    b = 60 + 120 * x + 0 * y
    g = 50 + 100 * y + 30 * shift + 0 * x
    r = 90 + 60 * (x * y) + 0 * x
    return np.clip(np.dstack([b, g, r]), 0, 255).astype(np.uint8)


def overlay_frame(index: int) -> np.ndarray:
    frame = background(index)
    x0, y0, x1, y1 = OVERLAY
    frame[y0:y1, x0:x1] = 255
    frame[y0 + 10:y1 - 10, x0 + 10:x1 - 10] = 20
    return frame


def write_video(path: Path, with_audio: bool, frame_fn=overlay_frame) -> Path:
    ffmpeg = find_ffmpeg()
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={FRAMES / FPS}",
                "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(path)]
    data = b"".join(frame_fn(i).tobytes() for i in range(FRAMES))
    subprocess.run(cmd, input=data, check=True, creationflags=CREATE_NO_WINDOW)
    return path


@pytest.fixture(scope="session")
def ffmpeg() -> str:
    return find_ffmpeg()


@pytest.fixture(scope="session")
def video_with_audio(tmp_path_factory) -> Path:
    return write_video(tmp_path_factory.mktemp("media") / "with audio.mp4", True)


@pytest.fixture(scope="session")
def video_no_audio(tmp_path_factory) -> Path:
    return write_video(tmp_path_factory.mktemp("media") / "silent.mp4", False)


@pytest.fixture
def overlay_mask() -> np.ndarray:
    mask = np.zeros((H, W), np.uint8)
    x0, y0, x1, y1 = OVERLAY
    mask[y0:y1, x0:x1] = 255
    return mask
