"""Common interface for inpainting engines.

Every engine takes one BGR uint8 frame and a uint8 mask (255 = restore) of
the same size and returns a new frame. Engines never modify their inputs and
must leave pixels outside the mask untouched, so they are interchangeable in
the preview, the exporter and batch processing.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class EngineUnavailableError(RuntimeError):
    """The engine cannot run (missing dependency, model or resources)."""


class InpaintEngine(ABC):
    id: str = ""
    display_name: str = ""
    #: True when one frame can take seconds; the UI then shows progress for previews.
    slow: bool = False

    def availability(self) -> tuple[bool, str]:
        """(usable, human readable reason). Must be cheap: called on the UI thread."""
        return True, "Ready"

    def prepare(self) -> None:
        """Load heavy resources. Called from a worker thread before use."""

    @abstractmethod
    def inpaint(self, frame: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """Return a new BGR frame with masked pixels (mask > 0) restored."""

    def close(self) -> None:
        """Release per-instance resources (shared model caches may stay loaded)."""


# Name used in the documentation and the engine selection UI.
InpaintingEngine = InpaintEngine


def mask_bbox(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    """Bounding box (x0, y0, x1, y1) of non-zero pixels, exclusive end."""
    rows = np.flatnonzero(mask.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(mask.any(axis=0))
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def expand_box(
    box: tuple[int, int, int, int], pad: int, width: int, height: int
) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = box
    return max(0, x0 - pad), max(0, y0 - pad), min(width, x1 + pad), min(height, y1 + pad)


def check_inputs(frame: np.ndarray, mask: np.ndarray) -> None:
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
        raise ValueError("frame must be a BGR uint8 image")
    if mask.ndim != 2 or mask.shape != frame.shape[:2]:
        raise ValueError(
            f"mask size {mask.shape[::-1]} does not match frame size {frame.shape[1::-1]}"
        )
