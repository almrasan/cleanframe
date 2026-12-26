"""Streaming video export: decode -> inpaint -> pipe raw frames into FFmpeg.

Only one frame is held in memory at a time. The original audio track is
muxed from the source file. Output is written to a temporary file, re-opened
and checked, and only then moved into place, so a failed or cancelled export
never leaves a broken file at the destination. The source file is never
written to.

Frame timing is preserved: the output has the source frame rate and the same
number of frames. Unreadable source frames are replaced by the previous
frame instead of being dropped, so audio stays in sync.
"""

from __future__ import annotations

import collections
import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from cleanframe.core.ffmpeg_tools import CREATE_NO_WINDOW, FFmpegError, find_ffmpeg
from cleanframe.core.mask import MaskModel
from cleanframe.core.validation import VideoInfo, validate_video
from cleanframe.core.video_reader import VideoReader
from cleanframe.engines.base import InpaintEngine

log = logging.getLogger(__name__)

ENCODER_PRESETS = ("ultrafast", "veryfast", "faster", "fast", "medium", "slow")
AUDIO_MODES = ("aac", "copy", "none")
MAX_CONSECUTIVE_BAD_FRAMES = 25


class ExportCancelled(Exception):
    pass


class ExportValidationError(RuntimeError):
    """FFmpeg reported success but the output file is not what was expected."""


@dataclass
class ExportOptions:
    crf: int = 18
    preset: str = "medium"
    audio: str = "aac"
    audio_bitrate: str = "192k"

    def validate(self) -> None:
        if not 0 <= self.crf <= 51:
            raise ValueError("CRF must be between 0 and 51")
        if self.preset not in ENCODER_PRESETS:
            raise ValueError(f"Unknown encoder preset {self.preset!r}")
        if self.audio not in AUDIO_MODES:
            raise ValueError(f"Unknown audio mode {self.audio!r}")


@dataclass
class ExportJob:
    input_path: Path
    output_path: Path
    mask: np.ndarray  # uint8, 255 = restore; resized to the video if needed
    range_start: int = 0
    range_end: int | None = None  # inclusive; None = until the end
    options: ExportOptions = field(default_factory=ExportOptions)


@dataclass
class ExportResult:
    output_path: Path
    frames_written: int
    frames_processed: int
    audio_included: bool
    seconds: float
    corrupt_frames: int = 0      # unreadable source frames replaced by the previous frame
    fallback_frames: int = 0     # frames restored by the fallback engine after an engine error
    verified: bool = False       # output re-opened and checked
    engine_name: str = ""
    warnings: list[str] = field(default_factory=list)


ProgressFn = Callable[[int, int], None]


def build_ffmpeg_command(
    ffmpeg: str,
    width: int,
    height: int,
    info: VideoInfo,
    output: Path,
    options: ExportOptions,
) -> list[str]:
    rate = info.fps_fraction
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}",
        "-r", f"{rate.numerator}/{rate.denominator}", "-i", "pipe:0",
    ]
    use_audio = options.audio != "none" and info.has_audio
    if use_audio:
        cmd += ["-i", str(info.path), "-map", "0:v:0", "-map", "1:a:0?"]
    else:
        cmd += ["-map", "0:v:0"]
    cmd += [
        # yuv420p needs even dimensions
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-c:v", "libx264", "-preset", options.preset, "-crf", str(options.crf),
        "-pix_fmt", "yuv420p",
    ]
    if use_audio:
        if options.audio == "copy":
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", options.audio_bitrate]
        cmd += ["-shortest"]
    if output.suffix.lower() in (".mp4", ".mov", ".m4v"):
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(output))
    return cmd


def same_file(a: Path, b: Path) -> bool:
    """True when ``a`` and ``b`` name the same file (case, links, relative paths)."""
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def verify_output(path: Path, ffmpeg: str, width: int, height: int, frames: int,
                  expect_audio: bool) -> list[str]:
    """Re-open the encoded file and compare it with what was written.

    Raises :class:`ExportValidationError` for a broken file and returns
    non-fatal warnings (some containers only estimate their frame count).
    """
    try:
        info = validate_video(path, ffmpeg)
    except Exception as exc:
        raise ExportValidationError(f"The exported file could not be read back: {exc}") from exc
    exp_w, exp_h = width + width % 2, height + height % 2  # yuv420p padding
    if (info.width, info.height) != (exp_w, exp_h):
        raise ExportValidationError(
            f"The exported video is {info.width}x{info.height}; expected {exp_w}x{exp_h}.")
    if expect_audio and not info.has_audio:
        raise ExportValidationError("The exported file has no audio track although audio was requested.")
    if info.frame_count < frames * 0.9:
        raise ExportValidationError(
            f"The exported file contains about {info.frame_count} frames; {frames} were encoded.")
    warnings: list[str] = []
    if abs(info.frame_count - frames) > max(2, round(frames * 0.02)):
        warnings.append(f"The container reports {info.frame_count} frames; {frames} were encoded.")
    return warnings


class VideoExporter:
    def __init__(
        self,
        engine: InpaintEngine,
        ffmpeg_path: str | None = None,
        mask_expand_px: int = 0,
        fallback_engine: InpaintEngine | None = None,
        verify: bool = True,
    ) -> None:
        self.engine = engine
        self.ffmpeg_path = ffmpeg_path
        self.mask_expand_px = mask_expand_px
        self.fallback_engine = fallback_engine
        self.verify = verify

    def _restore(self, engine: InpaintEngine, fallback: InpaintEngine | None, frame: np.ndarray,
                 mask: np.ndarray, index: int, stats: dict) -> np.ndarray:
        try:
            return engine.inpaint(frame, mask)
        except Exception as exc:
            if fallback is None:
                raise RuntimeError(f"{engine.display_name} failed on frame {index}: {exc}") from exc
            if stats["fallback"] == 0:
                log.warning("%s failed on frame %d (%s); using %s for failing frames",
                            engine.display_name, index, exc, fallback.display_name)
            stats["fallback"] += 1
            return fallback.inpaint(frame, mask)

    def export(
        self,
        job: ExportJob,
        progress: ProgressFn | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ExportResult:
        job.options.validate()
        ffmpeg = find_ffmpeg(self.ffmpeg_path)
        info = validate_video(job.input_path, ffmpeg)
        output = Path(job.output_path)
        if same_file(output, Path(job.input_path)):
            raise ValueError("The output file must be different from the input file. "
                             "CleanFrame never overwrites the original video.")
        output.parent.mkdir(parents=True, exist_ok=True)
        temp_out = output.with_name(f".{output.stem}.partial{output.suffix}")

        mask_model = MaskModel(info.width, info.height)
        mask_model.set_data(job.mask)
        mask = mask_model.prepared(self.mask_expand_px)
        if not mask.any():
            raise ValueError("The mask is empty. Select the area to restore first.")

        start_t = time.monotonic()
        engine, fallback = self.engine, self.fallback_engine
        warnings: list[str] = []
        try:
            engine.prepare()
        except Exception as exc:
            if fallback is None:
                raise
            log.warning("%s unavailable (%s); exporting with %s", engine.display_name, exc, fallback.display_name)
            warnings.append(f"{engine.display_name} was unavailable ({exc}); "
                            f"{fallback.display_name} was used instead.")
            engine, fallback = fallback, None
            engine.prepare()
        if fallback is not None:
            fallback.prepare()

        total = info.frame_count
        range_end = job.range_end if job.range_end is not None else 1 << 62

        proc: subprocess.Popen | None = None
        stderr_lines: collections.deque[str] = collections.deque(maxlen=40)
        stderr_thread: threading.Thread | None = None
        written = processed = corrupt = 0
        stats = {"fallback": 0}
        pending_dupes = 0  # unreadable frames before the first readable one
        last_out: np.ndarray | None = None
        width = height = 0
        audio = job.options.audio != "none" and info.has_audio
        success = verified = False

        def write(data: np.ndarray) -> None:
            try:
                proc.stdin.write(np.ascontiguousarray(data).tobytes())
            except (BrokenPipeError, OSError) as exc:
                proc.wait(timeout=10)
                if stderr_thread:
                    stderr_thread.join(timeout=5)
                raise FFmpegError("FFmpeg stopped while encoding.", "\n".join(stderr_lines)) from exc

        try:
            with VideoReader(info.path) as reader:
                for index, frame in reader.frames(0, MAX_CONSECUTIVE_BAD_FRAMES):
                    if cancel_event is not None and cancel_event.is_set():
                        raise ExportCancelled()
                    if frame is None:
                        # Keep timing and audio sync by repeating the previous output frame.
                        corrupt += 1
                        if last_out is None:
                            pending_dupes += 1
                            continue
                        out_frame = last_out
                    else:
                        if frame.shape[:2] != mask.shape:
                            raise RuntimeError(
                                f"Frame {index} has size {frame.shape[1]}x{frame.shape[0]}; "
                                "videos that change resolution are not supported."
                            )
                        if proc is None:
                            height, width = frame.shape[:2]
                            cmd = build_ffmpeg_command(ffmpeg, width, height, info, temp_out, job.options)
                            log.info("Starting FFmpeg: %s", subprocess.list2cmdline(cmd))
                            proc = subprocess.Popen(
                                cmd,
                                stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE,
                                creationflags=CREATE_NO_WINDOW,
                            )
                            stderr_thread = threading.Thread(
                                target=_drain, args=(proc.stderr, stderr_lines), daemon=True
                            )
                            stderr_thread.start()
                        if job.range_start <= index <= range_end:
                            out_frame = self._restore(engine, fallback, frame, mask, index, stats)
                            processed += 1
                        else:
                            out_frame = frame
                        last_out = out_frame
                    for _ in range(pending_dupes + 1):
                        write(out_frame)
                        written += 1
                    pending_dupes = 0
                    if progress:
                        progress(written, max(total, written))

            if proc is None or written == 0:
                raise RuntimeError("No frames could be read from the input video.")
            proc.stdin.close()
            rc = proc.wait()
            if stderr_thread:
                stderr_thread.join(timeout=5)
            if rc != 0:
                raise FFmpegError(f"FFmpeg failed with exit code {rc}.", "\n".join(stderr_lines))
            if not temp_out.is_file() or temp_out.stat().st_size == 0:
                raise FFmpegError("FFmpeg did not produce an output file.", "\n".join(stderr_lines))
            if self.verify:
                warnings += verify_output(temp_out, ffmpeg, width, height, written, audio)
                verified = True
            temp_out.replace(output)
            success = True
        finally:
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc is not None and proc.stdin and not proc.stdin.closed:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            if not success and temp_out.exists():
                temp_out.unlink(missing_ok=True)

        if corrupt:
            warnings.append(f"{corrupt} unreadable source frame(s) were replaced by the previous frame.")
        if stats["fallback"]:
            warnings.append(f"{stats['fallback']} frame(s) were restored with {fallback.display_name} "
                            f"because {engine.display_name} failed on them.")
        elapsed = time.monotonic() - start_t
        log.info("Exported %s (%d frames, %d processed, %d corrupt, %d fallback) in %.1fs",
                 output, written, processed, corrupt, stats["fallback"], elapsed)
        for w in warnings:
            log.warning("Export warning: %s", w)
        return ExportResult(output, written, processed, audio, elapsed, corrupt, stats["fallback"],
                            verified, engine.display_name, warnings)


def _drain(stream, sink: collections.deque[str]) -> None:
    for raw in iter(stream.readline, b""):
        line = raw.decode("utf-8", "replace").rstrip()
        if line:
            sink.append(line)
    stream.close()
