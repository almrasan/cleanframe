from cleanframe.settings import AppSettings


def test_roundtrip(tmp_path):
    path = tmp_path / "s.json"
    s = AppSettings(brush_radius=33, engine="lama")
    s.add_recent("C:/a.mp4")
    s.add_recent("C:/b.mp4")
    s.add_recent("c:/A.mp4")
    s.save(path)
    loaded = AppSettings.load(path)
    assert loaded.brush_radius == 33 and loaded.engine == "lama"
    assert loaded.recent_files == ["c:/A.mp4", "C:/b.mp4"]


def test_corrupt_and_invalid_values_fall_back(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json", encoding="utf-8")
    assert AppSettings.load(path) == AppSettings()
    path.write_text('{"brush_radius": "big", "crf": true, "unknown": 1, "opencv_radius": 9}', encoding="utf-8")
    loaded = AppSettings.load(path)
    assert loaded.brush_radius == AppSettings().brush_radius
    assert loaded.crf == AppSettings().crf
    assert loaded.opencv_radius == 9
