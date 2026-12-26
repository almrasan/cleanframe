import numpy as np
import pytest

from cleanframe.core.ffmpeg_tools import FFmpegError, find_ffmpeg, probe_streams
from cleanframe.core.validation import VideoValidationError, validate_video
from cleanframe.core.video_reader import VideoReader
from tests.conftest import FPS, FRAMES, H, W


def test_validate_reports_properties(video_with_audio, ffmpeg):
    info = validate_video(video_with_audio, ffmpeg)
    assert (info.width, info.height) == (W, H)
    assert info.fps == pytest.approx(FPS, rel=0.01)
    assert info.frame_count == FRAMES
    assert info.has_audio and info.audio_codec == "aac"
    assert info.fps_fraction == 25


def test_validate_no_audio(video_no_audio, ffmpeg):
    assert not validate_video(video_no_audio, ffmpeg).has_audio


@pytest.mark.parametrize("name,content", [
    ("missing.mp4", None),
    ("notes.txt", b"hello"),
    ("empty.mp4", b""),
    ("garbage.mp4", b"\x00\x01not a video" * 100),
])
def test_validate_rejects_bad_files(tmp_path, name, content):
    path = tmp_path / name
    if content is not None:
        path.write_bytes(content)
    with pytest.raises(VideoValidationError):
        validate_video(path)


def test_reader_random_access_matches_sequential(video_no_audio):
    with VideoReader(video_no_audio) as r:
        seq = {i: f.copy() for i, f in r.frames(0)}
        assert len(seq) == FRAMES
        for idx in (30, 5, 5, 6, 39, 0):
            assert np.array_equal(r.read(idx), seq[idx]), idx
        assert r.read(FRAMES + 5) is None
        assert r.read(-1) is None
        assert np.array_equal(r.read(1), seq[1])


def test_find_ffmpeg_bad_preferred_falls_back():
    assert find_ffmpeg("C:/definitely/not/ffmpeg.exe")


def test_probe_invalid_file(tmp_path, ffmpeg):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"nope" * 50)
    with pytest.raises(FFmpegError):
        probe_streams(bad, ffmpeg)
