import numpy as np
import pytest

from cleanframe.core.mask import MaskModel


def test_rect_and_erase():
    m = MaskModel(100, 80)
    m.add_rect(10, 10, 30, 20)
    assert m.data[15, 20] == 255 and m.data[5, 5] == 0
    assert np.count_nonzero(m.data) == 20 * 10
    m.add_rect(30, 20, 10, 10, erase=True)  # reversed corners
    assert m.is_empty()


def test_rect_is_clipped_to_bounds():
    m = MaskModel(50, 50)
    m.add_rect(-20, -20, 500, 10)
    assert np.count_nonzero(m.data) == 50 * 10


def test_brush_draws_continuous_stroke():
    m = MaskModel(200, 100)
    m.brush((10, 50), (190, 50), radius=5)
    assert m.data[50, 10:190].all()
    assert m.data[50 - 4, 100] == 255 and m.data[50 + 10, 100] == 0


def test_undo_redo():
    m = MaskModel(40, 40)
    m.begin_edit()
    m.add_rect(0, 0, 10, 10)
    m.begin_edit()
    m.add_rect(20, 20, 30, 30)
    assert m.undo()
    assert m.data[25, 25] == 0 and m.data[5, 5] == 255
    assert m.undo() and m.is_empty()
    assert not m.undo()
    assert m.redo() and m.data[5, 5] == 255
    m.begin_edit()  # new edit clears redo
    assert not m.can_redo


def test_prepared_expands_mask():
    m = MaskModel(50, 50)
    m.add_rect(20, 20, 30, 30)
    grown = m.prepared(expand_px=3)
    assert np.count_nonzero(grown) > np.count_nonzero(m.data)
    assert grown[18, 25] == 255
    assert np.array_equal(m.prepared(0), m.data)


def test_save_load_roundtrip_with_resize(tmp_path):
    m = MaskModel(64, 48)
    m.add_rect(8, 8, 32, 24)
    path = tmp_path / "maské.png"  # non-ASCII path
    m.save(path)
    other = MaskModel(128, 96)
    other.load(path)
    assert other.data.shape == (96, 128)
    assert other.data[30, 40] == 255 and other.data[80, 100] == 0
    assert other.can_undo


def test_invalid_size():
    with pytest.raises(ValueError):
        MaskModel(0, 10)


def test_prepared_is_binary_and_does_not_modify_mask():
    m = MaskModel(40, 40)
    m.data[10:20, 10:20] = 200  # e.g. from an anti-aliased loaded image
    m.data[0, 0] = 60
    before = m.data.copy()
    out = m.prepared(2)
    assert set(np.unique(out)) <= {0, 255}
    assert out[0, 0] == 0 and out[15, 15] == 255
    assert np.array_equal(m.data, before)


def test_brush_erase_and_radius_floor():
    m = MaskModel(60, 60)
    m.add_rect(0, 0, 60, 60)
    m.brush((30, 30), (30, 30), radius=0, erase=True)  # radius is clamped to 1
    assert m.data[30, 30] == 0 and m.data[0, 0] == 255


def test_fit_handles_color_and_resizes():
    color = np.zeros((20, 30, 3), np.uint8)
    color[5:10, 5:10] = 255
    fitted = MaskModel.fit(color, 60, 40)
    assert fitted.shape == (40, 60) and fitted.dtype == np.uint8
    assert fitted[15, 15] == 255 and fitted[0, 0] == 0


def test_coverage_and_history_limit():
    m = MaskModel(10, 10, history_limit=3)
    for i in range(5):
        m.begin_edit()
        m.add_rect(i, 0, i + 1, 10)
    assert m.coverage() == 0.5
    undone = 0
    while m.undo():
        undone += 1
    assert undone == 3


def test_load_rejects_non_image(tmp_path):
    bad = tmp_path / "mask.png"
    bad.write_bytes(b"not an image")
    with pytest.raises(OSError):
        MaskModel(10, 10).load(bad)
