"""Sequential batch export that applies one mask to several videos."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cleanframe.processing.exporter import ExportCancelled, ExportJob, ExportOptions, VideoExporter

log = logging.getLogger(__name__)


@dataclass
class BatchItem:
    input_path: Path
    output_path: Path
    status: str = "pending"  # pending | running | done | failed | cancelled
    message: str = ""


def output_path_for(input_path: Path, out_dir: Path, suffix: str, container: str) -> Path:
    return out_dir / f"{input_path.stem}{suffix}.{container}"


def run_batch(
    items: list[BatchItem],
    mask: np.ndarray,
    exporter: VideoExporter,
    options: ExportOptions,
    on_item: Callable[[int, BatchItem], None] | None = None,
    on_progress: Callable[[int, int, int], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[BatchItem]:
    """Process every item; a failure in one file does not stop the others.

    The mask is scaled to each video's resolution, so it is meant for
    clips that share framing (e.g. a series recorded with the same layout).
    """
    for i, item in enumerate(items):
        if cancel_event is not None and cancel_event.is_set():
            item.status, item.message = "cancelled", "Cancelled"
            if on_item:
                on_item(i, item)
            continue
        item.status, item.message = "running", ""
        if on_item:
            on_item(i, item)
        job = ExportJob(item.input_path, item.output_path, mask, options=options)
        try:
            result = exporter.export(
                job,
                progress=(lambda d, t, i=i: on_progress(i, d, t)) if on_progress else None,
                cancel_event=cancel_event,
            )
            item.status = "done"
            item.message = f"{result.frames_written} frames"
        except ExportCancelled:
            item.status, item.message = "cancelled", "Cancelled"
        except Exception as exc:  # report and continue with the next file
            log.exception("Batch item failed: %s", item.input_path)
            item.status, item.message = "failed", str(exc)
        if on_item:
            on_item(i, item)
    return items
