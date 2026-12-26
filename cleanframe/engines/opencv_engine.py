"""Classical inpainting with OpenCV (Telea / Navier-Stokes). CPU only, fast.

Both methods propagate colour from the mask boundary inward. They work well
for thin or small overlays on smooth backgrounds and blur wide areas or fine
texture; :mod:`cleanframe.core.analysis` warns about those cases.
"""

from __future__ import annotations

import cv2
import numpy as np

from cleanframe.engines.base import InpaintEngine, check_inputs, expand_box, mask_bbox

_METHODS = {
    "telea": (cv2.INPAINT_TELEA, "OpenCV - Telea"),
    "ns": (cv2.INPAINT_NS, "OpenCV - Navier-Stokes"),
}
MIN_RADIUS, MAX_RADIUS = 1, 50


class OpenCVInpaintingEngine(InpaintEngine):
    def __init__(self, method: str = "telea", radius: int = 5) -> None:
        if method not in _METHODS:
            raise ValueError(f"unknown OpenCV method {method!r}")
        self.method = method
        self.radius = min(MAX_RADIUS, max(MIN_RADIUS, int(radius)))
        self._flag, self.display_name = _METHODS[method]
        self.id = f"opencv_{method}"

    def inpaint(self, frame: np.ndarray, mask: np.ndarray) -> np.ndarray:
        check_inputs(frame, mask)
        box = mask_bbox(mask)
        if box is None:
            return frame.copy()
        h, w = frame.shape[:2]
        # Only the neighbourhood of the mask influences the result, so work on
        # a padded crop instead of the whole frame (much faster at 1080p+).
        x0, y0, x1, y1 = expand_box(box, self.radius * 3 + 8, w, h)
        crop_mask = np.ascontiguousarray(mask[y0:y1, x0:x1])
        restored = cv2.inpaint(np.ascontiguousarray(frame[y0:y1, x0:x1]), crop_mask, self.radius, self._flag)
        out = frame.copy()
        sel = crop_mask > 0
        out[y0:y1, x0:x1][sel] = restored[sel]  # pixels outside the mask stay bit-exact
        return out


OpenCVEngine = OpenCVInpaintingEngine  # backwards-compatible name
