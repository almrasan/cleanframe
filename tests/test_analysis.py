"""Restoration check heuristics: each advisory is triggered by the situation it describes."""

import numpy as np

from cleanframe.core.analysis import CRITICAL, INFO, WARNING, assess, half_width, ring_mask
from tests.conftest import OVERLAY, background


def _mask(h=240, w=320, box=OVERLAY):
    m = np.zeros((h, w), np.uint8)
    x0, y0, x1, y1 = box
    m[y0:y1, x0:x1] = 255
    return m


def _titles(a):
    return {adv.title for adv in a.advisories}


def test_empty_mask_has_no_verdict():
    a = assess([background(0)], np.zeros((240, 320), np.uint8), "opencv_telea")
    assert a.verdict == "empty" and not a.advisories


def test_small_overlay_on_smooth_static_background_is_likely_clean():
    m = _mask(box=(150, 100, 180, 115))
    a = assess([background(0), background(0)], m, "opencv_telea")
    assert a.verdict == "likely_clean", a.advisories
    assert a.motion == 0


def test_large_selection_is_critical():
    m = _mask(box=(20, 20, 300, 220))
    a = assess([background(0)], m, "lama")
    assert any(x.level == CRITICAL and x.title == "Large selection" for x in a.advisories)
    assert a.verdict == "difficult"


def test_wide_area_warns_only_for_opencv():
    m = _mask(box=(100, 60, 160, 120))  # 60 px square: half width about 30 px
    assert "Wide area for OpenCV" in _titles(assess([background(0)], m, "opencv_ns"))
    assert "Wide area for OpenCV" not in _titles(assess([background(0)], m, "lama"))


def test_textured_surroundings_warn():
    rng = np.random.default_rng(1)
    noisy = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)
    m = _mask(box=(150, 100, 170, 110))
    a = assess([noisy], m, "opencv_telea")
    assert any(x.title == "Detailed background" and x.level == WARNING for x in a.advisories)


def test_moving_background_warns():
    m = _mask(box=(150, 100, 170, 110))
    still = background(0)
    moved = np.roll(still, 40, axis=1).copy()
    moved[:, :, 1] = 255 - moved[:, :, 1]
    a = assess([still, moved], m, "lama")
    assert "Moving background" in _titles(a)


def test_edge_contact_is_informational():
    m = _mask(box=(0, 0, 20, 10))
    a = assess([background(0)], m, "lama")
    assert any(x.title == "Touches the frame edge" and x.level == INFO for x in a.advisories)


def test_mismatched_frames_are_ignored():
    m = _mask()
    assert assess([np.zeros((10, 10, 3), np.uint8)], m, "lama").verdict == "empty"


def test_geometry_helpers():
    m = _mask(box=(100, 100, 120, 120))
    assert 9 <= half_width(m) <= 11
    ring = ring_mask(m, 5)
    assert ring.any() and not (ring & (m > 0)).any()
