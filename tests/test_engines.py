import numpy as np
import pytest

from cleanframe.engines import EngineUnavailableError, create_engine
from cleanframe.engines.base import expand_box, mask_bbox
from cleanframe.engines.lama_engine import LamaEngine
from tests.conftest import OVERLAY, background, overlay_frame


def overlay_error(frame, idx=0):
    x0, y0, x1, y1 = OVERLAY
    diff = frame[y0:y1, x0:x1].astype(int) - background(idx)[y0:y1, x0:x1].astype(int)
    return float(np.abs(diff).mean())


def test_mask_bbox():
    m = np.zeros((10, 20), np.uint8)
    assert mask_bbox(m) is None
    m[2:5, 3:9] = 255
    assert mask_bbox(m) == (3, 2, 9, 5)
    assert expand_box((3, 2, 9, 5), 4, 20, 10) == (0, 0, 13, 9)


@pytest.mark.parametrize("engine_id", ["opencv_telea", "opencv_ns"])
def test_opencv_restores_overlay(engine_id, overlay_mask):
    engine = create_engine(engine_id, opencv_radius=5)
    frame = overlay_frame(0)
    before = overlay_error(frame)
    out = engine.inpaint(frame, overlay_mask)
    after = overlay_error(out)
    assert before > 60
    assert after < before / 4, (before, after)
    # pixels outside the mask are untouched and input is not modified
    assert np.array_equal(out[overlay_mask == 0], frame[overlay_mask == 0])
    assert np.array_equal(frame, overlay_frame(0))


def test_empty_mask_returns_copy():
    engine = create_engine("opencv_telea")
    frame = overlay_frame(0)
    out = engine.inpaint(frame, np.zeros(frame.shape[:2], np.uint8))
    assert np.array_equal(out, frame) and out is not frame


def test_unknown_engine():
    with pytest.raises(ValueError):
        create_engine("nope")


def test_lama_reports_missing_model(tmp_path):
    engine = LamaEngine(tmp_path / "missing.pt")
    ok, reason = engine.availability()
    assert not ok and reason
    with pytest.raises(EngineUnavailableError):
        engine.prepare()


# --- common interface ---------------------------------------------------------
@pytest.mark.parametrize("engine_id", ["opencv_telea", "opencv_ns"])
@pytest.mark.parametrize("radius", [1, 5, 25])
def test_opencv_preserves_shape_and_unmasked_pixels(engine_id, radius, overlay_mask):
    frame = overlay_frame(3)
    out = create_engine(engine_id, opencv_radius=radius).inpaint(frame, overlay_mask)
    assert out.shape == frame.shape and out.dtype == np.uint8
    assert np.array_equal(out[overlay_mask == 0], frame[overlay_mask == 0])


def test_larger_radius_changes_result(overlay_mask):
    frame = overlay_frame(0)
    a = create_engine("opencv_telea", opencv_radius=1).inpaint(frame, overlay_mask)
    b = create_engine("opencv_telea", opencv_radius=15).inpaint(frame, overlay_mask)
    assert not np.array_equal(a, b)


def test_engine_rejects_mismatched_mask():
    with pytest.raises(ValueError, match="does not match"):
        create_engine("opencv_telea").inpaint(overlay_frame(0), np.zeros((10, 10), np.uint8))


def test_radius_is_clamped():
    assert create_engine("opencv_ns", opencv_radius=0).radius == 1
    assert create_engine("opencv_ns", opencv_radius=999).radius == 50


def test_new_class_names_and_aliases():
    from cleanframe.engines import LaMaInpaintingEngine, OpenCVInpaintingEngine
    from cleanframe.engines.opencv_engine import OpenCVEngine

    assert OpenCVEngine is OpenCVInpaintingEngine and LamaEngine is LaMaInpaintingEngine
    assert isinstance(create_engine("lama"), LaMaInpaintingEngine)


def test_fallback_when_lama_unavailable(tmp_path):
    from cleanframe.engines import create_with_fallback

    engine, reason = create_with_fallback("lama", 5, lama_model_path=str(tmp_path / "missing.pt"))
    assert engine.id == "opencv_telea" and reason
    engine, reason = create_with_fallback("opencv_ns", 5)
    assert engine.id == "opencv_ns" and reason == ""


# --- LaMa model file validation (no PyTorch or download needed) --------------------
def _fake_torchscript(path, payload=b"x" * 2_000_000):
    import zipfile

    with zipfile.ZipFile(path, "w") as z:
        z.writestr("archive/data.pkl", payload)
    return path


def test_model_check_rejects_small_or_non_archive_files(tmp_path):
    from cleanframe.engines.lama_engine import quick_check_model_file

    assert not quick_check_model_file(tmp_path / "nope.pt").ok
    small = tmp_path / "small.pt"
    small.write_bytes(b"PK" + b"0" * 100)
    status = quick_check_model_file(small)
    assert not status.ok and "incomplete" in status.message
    ckpt = tmp_path / "best.ckpt"
    ckpt.write_bytes(b"\x80\x02" + b"0" * 2_000_000)  # pickle, not a TorchScript zip
    status = quick_check_model_file(ckpt)
    assert not status.ok and "TorchScript" in status.message


def test_model_verification_flags_custom_checksum_and_caches_it(tmp_path):
    from cleanframe.engines import lama_engine as le

    model = _fake_torchscript(tmp_path / "custom.pt")
    assert le.quick_check_model_file(model).ok and le.quick_check_model_file(model).official is None
    status = le.verify_model_file(model)
    assert status.ok and status.official is False and "checksum" in status.message
    assert le._read_sidecar(model) == le.file_md5(model)
    assert le.quick_check_model_file(model).official is False  # cached, no re-hash
    model.write_bytes(model.read_bytes() + b"changed")          # size/mtime change invalidates
    assert le._read_sidecar(model) is None


def test_official_checksum_is_recognised(tmp_path, monkeypatch):
    from cleanframe.engines import lama_engine as le

    model = _fake_torchscript(tmp_path / "big-lama.pt")
    monkeypatch.setattr(le, "LAMA_MD5", le.file_md5(model))
    assert le.verify_model_file(model).official is True


def test_lama_availability_without_torch(tmp_path, monkeypatch):
    from cleanframe.engines import lama_engine as le

    monkeypatch.setattr(le, "torch_installed", lambda: False)
    ok, reason = LamaEngine(_fake_torchscript(tmp_path / "m.pt")).availability()
    assert not ok and "PyTorch" in reason


def test_lama_settings_are_sanitised():
    e = LamaEngine(None, max_side=10, threads=-3)
    assert e.max_side == 256 and e.threads >= 1 and e.slow


def test_out_of_memory_detection():
    from cleanframe.engines.lama_engine import _is_oom

    assert _is_oom(MemoryError())
    assert _is_oom(RuntimeError("[enforce fail at alloc_cpu.cpp] DefaultCPUAllocator: can't allocate memory"))
    assert not _is_oom(RuntimeError("shape mismatch"))
    assert not _is_oom(ValueError("out of memory"))


def test_download_rejects_bad_checksum(tmp_path):
    from cleanframe.engines.lama_engine import download_model

    src = tmp_path / "src.bin"
    src.write_bytes(b"not the model")
    dest = tmp_path / "models" / "big-lama.pt"
    with pytest.raises(OSError, match="checksum"):
        download_model(dest, url=src.as_uri(), expected_md5="0" * 32)
    assert not dest.exists() and not list(dest.parent.glob("*.part"))


def test_download_success_records_checksum(tmp_path):
    import hashlib

    from cleanframe.engines.lama_engine import _read_sidecar, download_model

    data = b"model bytes" * 1000
    src = tmp_path / "src.bin"
    src.write_bytes(data)
    dest = download_model(tmp_path / "m.pt", url=src.as_uri(), expected_md5=hashlib.md5(data).hexdigest())
    assert dest.read_bytes() == data and _read_sidecar(dest) == hashlib.md5(data).hexdigest()


@pytest.mark.slow
def test_torchscript_load_works_without_public_jit_load(tmp_path):
    """torch 2.16 dropped the torch.jit.load alias; the loader must fall back to _serialization."""
    import types

    torch = pytest.importorskip("torch")
    from cleanframe.engines.lama_engine import _torchscript_load

    class Doubler(torch.nn.Module):
        def forward(self, x):
            return x * 2

    path = tmp_path / "m.pt"
    from torch.jit import _serialization
    import torch.jit._script as script

    try:
        scripted = script.script(Doubler())
    except Exception as exc:  # scripting itself may be gone in future torch versions
        pytest.skip(f"cannot script a module here: {exc}")
    _serialization.save(scripted, str(path))

    fake = types.SimpleNamespace(jit=types.SimpleNamespace())  # no .load attribute
    model = _torchscript_load(fake, path)
    assert torch.equal(model(torch.ones(2)), torch.full((2,), 2.0))
