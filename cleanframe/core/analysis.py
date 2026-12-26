"""Heuristic pre-flight check of a restoration job.

Inpainting invents pixels from the surroundings, so the outcome depends on
what is around and behind the selection. This module looks at the mask and a
few sample frames and explains, in plain language, where results are likely
to be imperfect. It never claims a result will be perfect: the best verdict
is "likely clean", meaning nothing obviously hard was detected.

All thresholds are empirical and are applied to the pixels of a ring
around the mask only, so the check is cheap even at 4K.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

INFO, WARNING, CRITICAL = "info", "warning", "critical"

# Tuned on 8-bit footage; see tests/test_analysis.py for the reference cases.
LARGE_COVERAGE = 0.06          # fraction of the frame
OPENCV_MAX_HALF_WIDTH = 12     # px: diffusion blurs visibly beyond ~25 px wide regions
TEXTURE_LAPLACIAN_STD = 14.0   # std of the Laplacian in the ring
MOTION_MEAN_DIFF = 10.0        # mean abs difference of the ring between samples
RING_PX = 12


@dataclass(frozen=True)
class Advisory:
    level: str   # info | warning | critical
    title: str
    detail: str


@dataclass
class Assessment:
    verdict: str                      # likely_clean | fair | difficult | empty
    advisories: list[Advisory] = field(default_factory=list)
    coverage: float = 0.0
    half_width: float = 0.0
    texture: float = 0.0
    motion: float | None = None

    @property
    def summary(self) -> str:
        return {
            "empty": "No selection",
            "likely_clean": "Likely clean",
            "fair": "Some artefacts likely",
            "difficult": "Difficult area",
        }[self.verdict]


def _gray(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame


def ring_mask(mask: np.ndarray, width: int = RING_PX) -> np.ndarray:
    """Pixels just outside the selection: what inpainting has to work from."""
    k = 2 * width + 1
    grown = cv2.dilate((mask > 127).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return (grown > 0) & ~(mask > 127)


def half_width(mask: np.ndarray) -> float:
    """Largest distance from a selected pixel to the selection edge (px)."""
    binary = (mask > 127).astype(np.uint8)
    if not binary.any():
        return 0.0
    padded = cv2.copyMakeBorder(binary, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    return float(cv2.distanceTransform(padded, cv2.DIST_L2, 3).max())


def texture_score(frame: np.ndarray, ring: np.ndarray) -> float:
    if not ring.any():
        return 0.0
    lap = cv2.Laplacian(_gray(frame), cv2.CV_32F, ksize=3)
    return float(lap[ring].std())


def motion_score(frames: list[np.ndarray], ring: np.ndarray) -> float | None:
    if len(frames) < 2 or not ring.any():
        return None
    grays = [_gray(f).astype(np.int16) for f in frames]
    diffs = [float(np.abs(a[ring] - b[ring]).mean()) for a, b in zip(grays, grays[1:])]
    return max(diffs)


def assess(frames: list[np.ndarray], mask: np.ndarray, engine_id: str) -> Assessment:
    """Assess how well ``mask`` can be restored on ``frames`` (BGR samples)."""
    if mask is None or not (mask > 127).any() or not frames:
        return Assessment("empty")
    frames = [f for f in frames if f is not None and f.shape[:2] == mask.shape[:2]]
    if not frames:
        return Assessment("empty")

    binary = mask > 127
    coverage = float(binary.mean())
    hw = half_width(mask)
    ring = ring_mask(mask)
    texture = max(texture_score(f, ring) for f in frames)
    motion = motion_score(frames, ring)
    is_opencv = engine_id.startswith("opencv")
    adv: list[Advisory] = []

    if coverage > LARGE_COVERAGE:
        adv.append(Advisory(
            CRITICAL if coverage > 3 * LARGE_COVERAGE else WARNING,
            "Large selection",
            f"The mask covers {coverage * 100:.1f}% of the frame. Inpainting reconstructs the area "
            "from its surroundings, so large regions lose real detail. Select only the overlay.",
        ))
    if is_opencv and hw > OPENCV_MAX_HALF_WIDTH:
        adv.append(Advisory(
            WARNING,
            "Wide area for OpenCV",
            f"Parts of the selection are about {2 * hw:.0f} px across. OpenCV fills by diffusing "
            "edge colours inward, which looks smeared over wide areas. LaMa AI usually handles "
            "this better.",
        ))
    if texture > TEXTURE_LAPLACIAN_STD:
        adv.append(Advisory(
            WARNING if is_opencv else INFO,
            "Detailed background",
            "The area around the selection has fine texture or edges (foliage, text, patterns). "
            "Restored pixels are plausible guesses, not the original content; expect softness "
            "or repeated texture.",
        ))
    if motion is not None and motion > MOTION_MEAN_DIFF:
        adv.append(Advisory(
            WARNING,
            "Moving background",
            "The background behind the selection changes during the clip. The mask is static "
            "and every frame is restored on its own, so objects passing under it are not "
            "reconstructed and the area may flicker. Limit the frame range where possible.",
        ))
    ys, xs = np.nonzero(binary)
    h, w = mask.shape[:2]
    if ys.min() == 0 or xs.min() == 0 or ys.max() == h - 1 or xs.max() == w - 1:
        adv.append(Advisory(
            INFO,
            "Touches the frame edge",
            "There is no context beyond the frame border, so the edge side is filled from one "
            "direction only.",
        ))

    levels = {a.level for a in adv}
    if CRITICAL in levels or sum(a.level == WARNING for a in adv) >= 2:
        verdict = "difficult"
    elif WARNING in levels:
        verdict = "fair"
    else:
        verdict = "likely_clean"
    return Assessment(verdict, adv, coverage, hw, texture, motion)
