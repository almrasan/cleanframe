"""Smoke test against the real LaMa model file.

Skipped unless PyTorch is installed and big-lama.pt is present. The file is looked for in
CLEANFRAME_LAMA_MODEL, then in the app's real model folder (%LOCALAPPDATA%\\CleanFrame\\models).
Run only these with:  python -m pytest -m model
"""

import os
import time
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import OVERLAY, H, W, background, overlay_frame

pytestmark = [pytest.mark.model, pytest.mark.slow]


def _model_path() -> Path | None:
    candidates = [os.environ.get("CLEANFRAME_LAMA_MODEL")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(str(Path(local) / "CleanFrame" / "models" / "big-lama.pt"))
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    return None


@pytest.fixture(scope="module")
def lama():
    pytest.importorskip("torch")
    path = _model_path()
    if path is None:
        pytest.skip("big-lama.pt not downloaded")
    from cleanframe.engines import EngineUnavailableError, create_engine
    from cleanframe.engines.lama_engine import release_cached_models, verify_model_file

    status = verify_model_file(Path(path))
    assert status.ok, status.message
    engine = create_engine("lama", lama_model_path=str(path))
    try:
        engine.prepare()
    except EngineUnavailableError as exc:
        if "memory" in str(exc).lower():
            pytest.skip(f"not enough free RAM for LaMa: {exc}")
        raise
    yield engine
    release_cached_models()


def _mask() -> np.ndarray:
    x0, y0, x1, y1 = OVERLAY
    m = np.zeros((H, W), np.uint8)
    m[y0:y1, x0:x1] = 255
    return m


def _overlay_error(frame: np.ndarray, index: int = 0) -> float:
    x0, y0, x1, y1 = OVERLAY
    diff = frame[y0:y1, x0:x1].astype(int) - background(index)[y0:y1, x0:x1].astype(int)
    return float(np.abs(diff).mean())


def test_lama_removes_overlay(lama):
    frame, mask = overlay_frame(0), _mask()
    out = lama.inpaint(frame, mask)
    assert out.shape == frame.shape and out.dtype == np.uint8
    assert _overlay_error(frame) > 50          # the overlay really is there
    assert _overlay_error(out) < 10            # and LaMa filled it close to the background
    assert np.array_equal(out[mask == 0], frame[mask == 0])  # nothing outside the mask changed
    assert np.array_equal(frame, overlay_frame(0))            # input not modified


def test_lama_is_fast_enough_once_loaded(lama):
    frame, mask = overlay_frame(1), _mask()
    lama.inpaint(frame, mask)  # warm-up
    start = time.perf_counter()
    lama.inpaint(frame, mask)
    assert time.perf_counter() - start < 10, "LaMa took over 10 s for one small frame"
