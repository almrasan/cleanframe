"""Editable binary mask with undo/redo.

The mask is a uint8 array (0 = keep, 255 = restore) at the video's native
resolution. Undo snapshots are PNG-compressed so a long editing session
stays within a few MB even at 4K.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


class MaskModel:
    def __init__(self, width: int, height: int, history_limit: int = 40) -> None:
        if width <= 0 or height <= 0:
            raise ValueError("mask size must be positive")
        self.width = width
        self.height = height
        self.data = np.zeros((height, width), dtype=np.uint8)
        self._undo: list[bytes] = []
        self._redo: list[bytes] = []
        self._limit = history_limit

    # -- history -------------------------------------------------------
    @staticmethod
    def _encode(arr: np.ndarray) -> bytes:
        ok, buf = cv2.imencode(".png", arr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise RuntimeError("mask snapshot failed")
        return buf.tobytes()

    @staticmethod
    def _decode(blob: bytes) -> np.ndarray:
        return cv2.imdecode(np.frombuffer(blob, np.uint8), cv2.IMREAD_GRAYSCALE)

    def begin_edit(self) -> None:
        """Call once before each user edit (a drag counts as one edit)."""
        self._undo.append(self._encode(self.data))
        if len(self._undo) > self._limit:
            self._undo.pop(0)
        self._redo.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._encode(self.data))
        self.data = self._decode(self._undo.pop())
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._encode(self.data))
        self.data = self._decode(self._redo.pop())
        return True

    # -- editing -------------------------------------------------------
    def add_rect(self, x0: float, y0: float, x1: float, y1: float, erase: bool = False) -> None:
        xa, xb = sorted((int(round(x0)), int(round(x1))))
        ya, yb = sorted((int(round(y0)), int(round(y1))))
        xa, ya = max(xa, 0), max(ya, 0)
        xb, yb = min(xb, self.width), min(yb, self.height)
        if xb > xa and yb > ya:
            self.data[ya:yb, xa:xb] = 0 if erase else 255

    def brush(self, p0: tuple[float, float], p1: tuple[float, float], radius: int, erase: bool = False) -> None:
        value = 0 if erase else 255
        a = (int(round(p0[0])), int(round(p0[1])))
        b = (int(round(p1[0])), int(round(p1[1])))
        radius = max(1, int(radius))
        cv2.line(self.data, a, b, value, thickness=radius * 2, lineType=cv2.LINE_8)
        cv2.circle(self.data, a, radius, value, -1)
        cv2.circle(self.data, b, radius, value, -1)

    def clear(self) -> None:
        self.data[:] = 0

    def set_data(self, arr: np.ndarray) -> None:
        self.data = self.fit(arr, self.width, self.height)

    # -- queries -------------------------------------------------------
    def is_empty(self) -> bool:
        return not self.data.any()

    def coverage(self) -> float:
        return float(np.count_nonzero(self.data)) / self.data.size

    def prepared(self, expand_px: int = 0) -> np.ndarray:
        """Mask used for inpainting: binarised and optionally grown."""
        out = np.where(self.data > 127, 255, 0).astype(np.uint8)
        if expand_px > 0 and out.any():
            k = 2 * int(expand_px) + 1
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
            out = cv2.dilate(out, kernel)
        return out

    # -- persistence ---------------------------------------------------
    def save(self, path: str | Path) -> None:
        path = Path(path)
        ok, buf = cv2.imencode(".png", self.data)
        if not ok:
            raise OSError("Could not encode mask")
        path.write_bytes(buf.tobytes())  # write_bytes handles non-ASCII paths

    def load(self, path: str | Path) -> None:
        raw = np.fromfile(str(path), dtype=np.uint8)
        img = cv2.imdecode(raw, cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise OSError(f"Not a readable image: {Path(path).name}")
        self.begin_edit()
        self.set_data(img)

    @staticmethod
    def fit(arr: np.ndarray, width: int, height: int) -> np.ndarray:
        """Binarise ``arr`` and scale it to width x height."""
        if arr.ndim == 3:
            arr = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
        if arr.shape[:2] != (height, width):
            arr = cv2.resize(arr, (width, height), interpolation=cv2.INTER_NEAREST)
        return np.where(arr > 127, 255, 0).astype(np.uint8)
