"""Corrupt-frame tolerance of VideoReader.frames(), with a scripted capture object."""

import cv2
import numpy as np

from cleanframe.core.video_reader import VideoReader


class ScriptedCapture:
    """Mimics cv2.VideoCapture; frames listed in ``bad`` fail to decode."""

    def __init__(self, count: int, bad: set[int], reported_count: int | None = None):
        self.count, self.bad, self.pos = count, bad, 0
        self.reported = count if reported_count is None else reported_count

    def read(self):
        i = self.pos
        self.pos += 1
        if i >= self.count or i in self.bad:
            return False, None
        return True, np.full((4, 4, 3), i, np.uint8)

    def set(self, prop, value):
        assert prop == cv2.CAP_PROP_POS_FRAMES
        self.pos = int(value)
        return True

    def release(self):
        pass


def make_reader(cap: ScriptedCapture) -> VideoReader:
    r = object.__new__(VideoReader)
    r.path, r._cap, r.width, r.height, r.fps = __import__("pathlib").Path("scripted.mp4"), cap, 4, 4, 25.0
    r.frame_count, r.fourcc, r._next_index, r.bad_frames = cap.reported, "test", 0, []
    return r


def test_default_stops_at_first_failure():
    r = make_reader(ScriptedCapture(10, {4}))
    assert [i for i, _ in r.frames(0)] == [0, 1, 2, 3]


def test_tolerant_mode_skips_corrupt_frames_and_keeps_indices():
    r = make_reader(ScriptedCapture(10, {4, 5, 8}))
    got = list(r.frames(0, max_consecutive_bad=5))
    assert [i for i, _ in got] == list(range(10))
    assert [i for i, f in got if f is None] == [4, 5, 8]
    assert all(f[0, 0, 0] == i for i, f in got if f is not None)
    assert r.bad_frames == [4, 5, 8]


def test_trailing_failures_are_end_of_stream_not_corruption():
    # Container claims 12 frames but only 10 decode: no placeholders at the end.
    r = make_reader(ScriptedCapture(10, set(), reported_count=12))
    got = list(r.frames(0, max_consecutive_bad=5))
    assert [i for i, _ in got] == list(range(10)) and r.bad_frames == []


def test_gives_up_after_too_many_consecutive_failures():
    r = make_reader(ScriptedCapture(40, set(range(5, 30))))
    got = list(r.frames(0, max_consecutive_bad=3))
    assert [i for i, _ in got] == [0, 1, 2, 3, 4]
