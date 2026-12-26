import threading

import numpy as np
import pytest

from cleanframe.core.ffmpeg_tools import FFmpegError
from cleanframe.core.validation import validate_video
from cleanframe.core.video_reader import VideoReader
from cleanframe.engines import create_engine
from cleanframe.processing.batch import BatchItem, run_batch
from cleanframe.processing.exporter import ExportCancelled, ExportJob, ExportOptions, VideoExporter
from tests.conftest import FRAMES, H, OVERLAY, W, background


pytestmark = pytest.mark.slow  # real FFmpeg encodes


def region_error(frame, idx):
    x0, y0, x1, y1 = OVERLAY
    return float(np.abs(frame[y0:y1, x0:x1].astype(int) - background(idx)[y0:y1, x0:x1].astype(int)).mean())


def exporter():
    return VideoExporter(create_engine("opencv_telea"), mask_expand_px=2)


def test_export_restores_and_keeps_audio(video_with_audio, overlay_mask, tmp_path, ffmpeg):
    out = tmp_path / "out.mp4"
    calls = []
    result = exporter().export(
        ExportJob(video_with_audio, out, overlay_mask), progress=lambda d, t: calls.append((d, t))
    )
    assert out.is_file() and result.frames_written == FRAMES and result.audio_included
    assert calls[-1] == (FRAMES, FRAMES)
    info = validate_video(out, ffmpeg)
    assert (info.width, info.height, info.frame_count) == (W, H, FRAMES)
    assert info.has_audio
    with VideoReader(out) as r:
        for idx in (0, FRAMES // 2, FRAMES - 1):
            assert region_error(r.read(idx), idx) < 15
    assert not list(tmp_path.glob(".*partial*"))


def test_export_range_only_processes_selected_frames(video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "range.mkv"
    result = exporter().export(ExportJob(video_no_audio, out, overlay_mask, range_start=10, range_end=19))
    assert result.frames_processed == 10 and not result.audio_included
    with VideoReader(out) as r:
        assert region_error(r.read(5), 5) > 60   # untouched
        assert region_error(r.read(15), 15) < 15  # restored


def test_export_remove_audio(video_with_audio, overlay_mask, tmp_path, ffmpeg):
    out = tmp_path / "mute.mp4"
    exporter().export(ExportJob(video_with_audio, out, overlay_mask, options=ExportOptions(audio="none")))
    assert not validate_video(out, ffmpeg).has_audio


def test_export_copy_audio(video_with_audio, overlay_mask, tmp_path, ffmpeg):
    out = tmp_path / "copy.mp4"
    exporter().export(ExportJob(video_with_audio, out, overlay_mask, options=ExportOptions(audio="copy")))
    assert validate_video(out, ffmpeg).has_audio


def test_export_rejects_empty_mask(video_no_audio, tmp_path):
    with pytest.raises(ValueError, match="empty"):
        exporter().export(ExportJob(video_no_audio, tmp_path / "x.mp4", np.zeros((H, W), np.uint8)))


def test_export_rejects_overwriting_input(video_no_audio, overlay_mask):
    with pytest.raises(ValueError):
        exporter().export(ExportJob(video_no_audio, video_no_audio, overlay_mask))


def test_cancel_leaves_no_output(video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "cancel.mp4"
    cancel = threading.Event()

    def progress(done, total):
        if done == 5:
            cancel.set()

    with pytest.raises(ExportCancelled):
        exporter().export(ExportJob(video_no_audio, out, overlay_mask), progress, cancel)
    assert not out.exists() and not list(tmp_path.iterdir())


def test_ffmpeg_failure_is_reported(video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "bad.mp4"
    opts = ExportOptions(audio="none")
    exp = exporter()
    # An invalid bitrate-free failure: unknown output extension makes FFmpeg fail.
    with pytest.raises(FFmpegError) as err:
        exp.export(ExportJob(video_no_audio, tmp_path / "bad.unknownext", overlay_mask, options=opts))
    assert err.value.details()
    assert not out.exists() and not list(tmp_path.iterdir())


def test_batch_continues_after_failure(video_with_audio, video_no_audio, overlay_mask, tmp_path):
    bad = tmp_path / "broken.mp4"
    bad.write_bytes(b"junk" * 100)
    items = [
        BatchItem(video_with_audio, tmp_path / "a.mp4"),
        BatchItem(bad, tmp_path / "b.mp4"),
        BatchItem(video_no_audio, tmp_path / "c.mp4"),
    ]
    events = []
    run_batch(items, overlay_mask, exporter(), ExportOptions(preset="ultrafast"),
              on_item=lambda i, it: events.append((i, it.status)))
    assert [it.status for it in items] == ["done", "failed", "done"]
    assert (tmp_path / "a.mp4").exists() and (tmp_path / "c.mp4").exists()
    assert (1, "failed") in events


def test_options_validation():
    with pytest.raises(ValueError):
        ExportOptions(crf=99).validate()
    with pytest.raises(ValueError):
        ExportOptions(audio="mp3").validate()


# --- robustness ------------------------------------------------------------------------
from cleanframe.engines.base import EngineUnavailableError, InpaintEngine  # noqa: E402
from cleanframe.processing.exporter import ExportValidationError, same_file, verify_output  # noqa: E402


class FailingEngine(InpaintEngine):
    id, display_name, slow = "failing", "Failing engine", True

    def __init__(self, fail_on=lambda n: True, fail_prepare=False):
        self.calls = 0
        self.fail_on, self.fail_prepare = fail_on, fail_prepare

    def prepare(self):
        if self.fail_prepare:
            raise EngineUnavailableError("model missing")

    def inpaint(self, frame, mask):
        self.calls += 1
        if self.fail_on(self.calls):
            raise RuntimeError("DefaultCPUAllocator: can't allocate memory")
        return frame.copy()


def test_export_result_is_verified_and_preserves_timing(video_with_audio, overlay_mask, tmp_path, ffmpeg):
    out = tmp_path / "verified.mp4"
    result = exporter().export(ExportJob(video_with_audio, out, overlay_mask))
    assert result.verified and not result.warnings and result.engine_name
    src, dst = validate_video(video_with_audio, ffmpeg), validate_video(out, ffmpeg)
    assert dst.fps == pytest.approx(src.fps, rel=0.001)
    assert (dst.width, dst.height, dst.frame_count) == (src.width, src.height, src.frame_count)


def test_engine_error_without_fallback_aborts_cleanly(video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "x.mp4"
    with pytest.raises(RuntimeError, match="frame"):
        VideoExporter(FailingEngine()).export(ExportJob(video_no_audio, out, overlay_mask))
    assert not list(tmp_path.iterdir())


def test_fallback_engine_restores_failing_frames(video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "fallback.mp4"
    primary = FailingEngine(fail_on=lambda n: n % 4 == 0)
    exp = VideoExporter(primary, mask_expand_px=2, fallback_engine=create_engine("opencv_telea"))
    result = exp.export(ExportJob(video_no_audio, out, overlay_mask))
    assert result.fallback_frames == FRAMES // 4 and result.warnings
    with VideoReader(out) as r:
        assert region_error(r.read(3), 3) < 15  # frame 4 (index 3) came from the fallback


def test_unavailable_engine_switches_to_fallback(video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "switched.mp4"
    exp = VideoExporter(FailingEngine(fail_prepare=True), mask_expand_px=2,
                        fallback_engine=create_engine("opencv_telea"))
    result = exp.export(ExportJob(video_no_audio, out, overlay_mask))
    assert result.engine_name.startswith("OpenCV") and "unavailable" in result.warnings[0]
    with pytest.raises(EngineUnavailableError):
        VideoExporter(FailingEngine(fail_prepare=True)).export(
            ExportJob(video_no_audio, tmp_path / "y.mp4", overlay_mask))


def test_corrupt_frames_are_replaced_and_frame_count_kept(video_no_audio, overlay_mask, tmp_path, monkeypatch):
    real_frames = VideoReader.frames

    def flaky(self, start=0, max_consecutive_bad=0):
        for i, f in real_frames(self, start, max_consecutive_bad):
            yield i, (None if i in (0, 7, 8) else f)

    monkeypatch.setattr(VideoReader, "frames", flaky)
    out = tmp_path / "corrupt.mp4"
    result = exporter().export(ExportJob(video_no_audio, out, overlay_mask))
    monkeypatch.undo()
    assert result.corrupt_frames == 3 and result.frames_written == FRAMES
    assert any("unreadable" in w for w in result.warnings)
    with VideoReader(out) as r:
        f6, f7 = r.read(6).astype(int), r.read(7).astype(int)
        assert np.abs(f6 - f7).mean() < 2  # frame 7 repeats frame 6


def test_same_file_detection(tmp_path):
    a = tmp_path / "Clip.mp4"
    a.write_bytes(b"x")
    assert same_file(a, tmp_path / "." / "Clip.mp4")
    assert not same_file(a, tmp_path / "other.mp4")
    import os

    if os.name == "nt":
        assert same_file(a, tmp_path / "CLIP.MP4")


def test_verify_output_detects_mismatch(video_no_audio, ffmpeg):
    with pytest.raises(ExportValidationError, match="expected"):
        verify_output(video_no_audio, ffmpeg, W + 2, H, FRAMES, False)
    with pytest.raises(ExportValidationError, match="audio"):
        verify_output(video_no_audio, ffmpeg, W, H, FRAMES, True)
    with pytest.raises(ExportValidationError, match="frames"):
        verify_output(video_no_audio, ffmpeg, W, H, FRAMES * 2, False)
    assert verify_output(video_no_audio, ffmpeg, W, H, FRAMES, False) == []


def test_source_file_is_never_modified(video_with_audio, overlay_mask, tmp_path):
    import hashlib

    before = hashlib.md5(video_with_audio.read_bytes()).hexdigest()
    exporter().export(ExportJob(video_with_audio, tmp_path / "o.mp4", overlay_mask))
    assert hashlib.md5(video_with_audio.read_bytes()).hexdigest() == before
