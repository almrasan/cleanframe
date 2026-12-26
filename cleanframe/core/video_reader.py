"""Frame-accurate, streaming access to video frames via OpenCV.

Frames are decoded one at a time; nothing holds more than the current frame,
so memory use stays flat regardless of video length.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger(__name__)


class VideoOpenError(IOError):
    pass


class VideoReader:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._cap = cv2.VideoCapture(str(self.path))
        if not self._cap.isOpened():
            self._cap.release()
            raise VideoOpenError(f"Could not open video: {self.path.name}")
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(self._cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self.fps = fps if 0.5 < fps < 1000 else 25.0
        self.frame_count = max(0, int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        fourcc = int(self._cap.get(cv2.CAP_PROP_FOURCC))
        self.fourcc = "".join(chr((fourcc >> 8 * i) & 0xFF) for i in range(4)).strip("\x00 ")
        self._next_index = 0
        self.bad_frames: list[int] = []

    # -- random access -------------------------------------------------
    def read(self, index: int) -> np.ndarray | None:
        """Return frame ``index`` (BGR uint8) or None when past the end."""
        if index < 0:
            return None
        if index != self._next_index:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = self._cap.read()
        if not ok or frame is None:
            self._next_index = -1  # force a seek next time
            return None
        self._next_index = index + 1
        return frame

    # -- sequential access ---------------------------------------------
    def frames(self, start: int = 0, max_consecutive_bad: int = 0) -> Iterator[tuple[int, np.ndarray | None]]:
        """Yield ``(index, frame)`` from ``start`` to the end.

        With ``max_consecutive_bad > 0`` an unreadable frame inside the stream
        does not end iteration: the reader seeks past it and yields
        ``(index, None)`` for it once a later frame decodes. Failures at the
        end of the stream are treated as end-of-file, not as corruption.
        Indices of skipped frames are collected in ``bad_frames``.
        """
        if start != self._next_index:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, start)
        index = start
        pending_bad: list[int] = []
        self.bad_frames: list[int] = []
        while True:
            ok, frame = self._cap.read()
            if ok and frame is not None:
                for bad in pending_bad:
                    self.bad_frames.append(bad)
                    yield bad, None
                pending_bad.clear()
                self._next_index = index + 1
                yield index, frame
                index += 1
                continue
            self._next_index = -1
            past_end = self.frame_count > 0 and index >= self.frame_count - 1
            if max_consecutive_bad <= 0 or past_end or len(pending_bad) >= max_consecutive_bad:
                if pending_bad:
                    log.info("Treating %d unreadable trailing frame(s) as end of stream", len(pending_bad))
                return
            log.warning("Frame %d of %s could not be decoded; skipping", index, self.path.name)
            pending_bad.append(index)
            index += 1
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None  # type: ignore[assignment]

    def __enter__(self) -> "VideoReader":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __del__(self) -> None:  # safety net; close() is the real API
        try:
            self.close()
        except Exception:
            pass
