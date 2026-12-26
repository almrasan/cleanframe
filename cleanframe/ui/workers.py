"""Background workers so decoding, inpainting and encoding never block the UI."""

from __future__ import annotations

import logging
import threading
import time
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QThread, Signal

from cleanframe.core.analysis import assess
from cleanframe.core.ffmpeg_tools import FFmpegError
from cleanframe.core.video_reader import VideoOpenError, VideoReader
from cleanframe.engines.base import InpaintEngine
from cleanframe.engines.lama_engine import DownloadCancelled, download_model
from cleanframe.processing.batch import BatchItem, run_batch
from cleanframe.processing.exporter import ExportCancelled, ExportJob, ExportOptions, VideoExporter

log = logging.getLogger(__name__)


class FrameServer(QObject):
    """Decodes (and optionally restores) single frames on a worker thread.

    Requests are coalesced: if the user scrubs faster than frames can be
    decoded, only the most recent request is served.
    """

    frameReady = Signal(int, object, object)  # index, original BGR, processed BGR | None
    previewStatus = Signal(str)               # "" when idle
    error = Signal(str)
    assessmentReady = Signal(object)          # cleanframe.core.analysis.Assessment

    ANALYSIS_SAMPLES = 5

    def __init__(self) -> None:
        super().__init__()
        self._cond = threading.Condition()
        self._pending: int | None = None
        self._stop = False
        self._path: Path | None = None
        self._path_changed = False
        self._engine: InpaintEngine | None = None
        self._mask: np.ndarray | None = None
        self._range: tuple[int, int | None] = (0, None)
        self._process = False
        self._analysis: tuple[np.ndarray, str, int, int] | None = None
        self._thread = threading.Thread(target=self._run, name="FrameServer", daemon=True)
        self._thread.start()

    # -- API (main thread) ----------------------------------------------
    def open(self, path: Path) -> None:
        with self._cond:
            self._path = path
            self._path_changed = True
            self._pending = 0
            self._cond.notify()

    def request(self, index: int) -> None:
        with self._cond:
            self._pending = index
            self._cond.notify()

    def configure(self, process: bool, engine: InpaintEngine | None, mask: np.ndarray | None,
                  frame_range: tuple[int, int | None]) -> None:
        with self._cond:
            self._process, self._engine, self._mask, self._range = process, engine, mask, frame_range

    def request_assessment(self, mask: np.ndarray, engine_id: str, first: int, last: int) -> None:
        """Assess the selection on a few frames spread over [first, last] (latest request wins)."""
        with self._cond:
            self._analysis = (mask, engine_id, first, last)
            self._cond.notify()

    def shutdown(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify()
        self._thread.join(timeout=5)

    # -- worker thread ----------------------------------------------------
    def _run(self) -> None:
        reader: VideoReader | None = None
        cache_idx, cache_frame = -1, None
        try:
            while True:
                with self._cond:
                    while self._pending is None and self._analysis is None and not self._stop:
                        self._cond.wait()
                    if self._stop:
                        return
                    index, self._pending = self._pending, None
                    analysis = None
                    if index is None:  # frames first; an assessment waits for an idle moment
                        analysis, self._analysis = self._analysis, None
                    path_changed, self._path_changed = self._path_changed, False
                    path = self._path
                    process, engine, mask, frange = self._process, self._engine, self._mask, self._range

                if path_changed:
                    if reader:
                        reader.close()
                    reader, cache_idx, cache_frame = None, -1, None
                    try:
                        reader = VideoReader(path)
                    except VideoOpenError as exc:
                        self.error.emit(str(exc))
                        continue
                if reader is None:
                    continue

                if index is None:
                    if analysis is not None:
                        self._run_assessment(reader, *analysis)
                        cache_idx = -1  # the reader moved; re-read the current frame next time
                    continue

                if index == cache_idx and cache_frame is not None:
                    frame = cache_frame
                else:
                    frame = reader.read(index)
                    if frame is None:
                        self.frameReady.emit(index, None, None)  # past the end
                        continue
                    cache_idx, cache_frame = index, frame

                processed = None
                end = frange[1] if frange[1] is not None else 1 << 62
                if process and engine is not None and mask is not None and frange[0] <= index <= end:
                    slow = engine.slow
                    if slow:
                        loading = getattr(engine, "_model", True) is None
                        self.previewStatus.emit(f"Loading {engine.display_name} model..." if loading
                                                else f"Restoring frame with {engine.display_name}...")
                    try:
                        processed = engine.inpaint(frame, mask)
                    except Exception as exc:
                        log.exception("Preview inpaint failed")
                        self.error.emit(f"Preview failed: {exc}")
                    if slow:
                        self.previewStatus.emit("")
                self.frameReady.emit(index, frame, processed)
        finally:
            if reader:
                reader.close()

    def _run_assessment(self, reader: VideoReader, mask: np.ndarray, engine_id: str, first: int, last: int) -> None:
        try:
            last = max(first, last)
            n = min(self.ANALYSIS_SAMPLES, last - first + 1)
            idx = sorted({int(round(first + (last - first) * k / max(1, n - 1))) for k in range(n)})
            frames = [f for f in (reader.read(i) for i in idx) if f is not None]
            self.assessmentReady.emit(assess(frames, mask, engine_id))
        except Exception:
            log.exception("Restoration assessment failed")


class _Throttle:
    """Limit progress signals to ~15 per second (plus the final one)."""

    def __init__(self, emit) -> None:
        self._emit = emit
        self._last = 0.0

    def __call__(self, done: int, total: int) -> None:
        now = time.monotonic()
        if done >= total or now - self._last > 0.066:
            self._last = now
            self._emit(done, total)


class ExportThread(QThread):
    progressed = Signal(int, int)
    succeeded = Signal(object)        # ExportResult
    failed = Signal(str, str)         # message, details
    cancelled = Signal()

    def __init__(self, job: ExportJob, engine: InpaintEngine, ffmpeg_path: str | None, expand_px: int,
                 fallback_engine: InpaintEngine | None = None, verify: bool = True) -> None:
        super().__init__()
        self.job, self.engine, self.ffmpeg_path, self.expand_px = job, engine, ffmpeg_path, expand_px
        self.fallback_engine, self.verify = fallback_engine, verify
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        exporter = VideoExporter(self.engine, self.ffmpeg_path, self.expand_px, self.fallback_engine, self.verify)
        try:
            result = exporter.export(self.job, _Throttle(self.progressed.emit), self.cancel_event)
            self.succeeded.emit(result)
        except ExportCancelled:
            self.cancelled.emit()
        except FFmpegError as exc:
            log.error("Export failed: %s", exc.details())
            self.failed.emit(str(exc), exc.details())
        except Exception as exc:
            log.exception("Export failed")
            self.failed.emit(str(exc), traceback.format_exc())
        finally:
            self.engine.close()


class BatchThread(QThread):
    itemChanged = Signal(int, str, str)   # index, status, message
    progressed = Signal(int, int, int)    # index, done, total
    finishedAll = Signal()

    def __init__(self, items: list[BatchItem], mask: np.ndarray, engine: InpaintEngine,
                 options: ExportOptions, ffmpeg_path: str | None, expand_px: int,
                 fallback_engine: InpaintEngine | None = None, verify: bool = True) -> None:
        super().__init__()
        self.fallback_engine, self.verify = fallback_engine, verify
        self.items, self.mask, self.engine, self.options = items, mask, engine, options
        self.ffmpeg_path, self.expand_px = ffmpeg_path, expand_px
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        throttle_state = {"t": 0.0}

        def on_progress(i: int, done: int, total: int) -> None:
            now = time.monotonic()
            if done >= total or now - throttle_state["t"] > 0.066:
                throttle_state["t"] = now
                self.progressed.emit(i, done, total)

        try:
            run_batch(
                self.items, self.mask,
                VideoExporter(self.engine, self.ffmpeg_path, self.expand_px, self.fallback_engine, self.verify),
                self.options,
                on_item=lambda i, it: self.itemChanged.emit(i, it.status, it.message),
                on_progress=on_progress,
                cancel_event=self.cancel_event,
            )
        finally:
            self.engine.close()
            self.finishedAll.emit()


class ModelDownloadThread(QThread):
    progressed = Signal(int, int)
    succeeded = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, dest: Path) -> None:
        super().__init__()
        self.dest = dest
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            path = download_model(self.dest, _Throttle(self.progressed.emit), self.cancel_event.is_set)
            self.succeeded.emit(str(path))
        except DownloadCancelled:
            self.cancelled.emit()
        except Exception as exc:
            log.exception("Model download failed")
            self.failed.emit(str(exc))
