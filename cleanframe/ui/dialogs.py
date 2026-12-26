"""Dialogs: export, processing progress, batch, settings, shortcuts."""

from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from cleanframe.core.ffmpeg_tools import FFmpegError, ffmpeg_version, find_ffmpeg
from cleanframe.core.timecode import format_duration
from cleanframe.core.validation import SUPPORTED_EXTENSIONS, VideoValidationError, file_filter, validate_video
from cleanframe.engines.base import InpaintEngine
from cleanframe.engines.registry import FALLBACK_ENGINE, create_engine
from cleanframe.processing.batch import BatchItem, output_path_for
from cleanframe.processing.exporter import ENCODER_PRESETS, ExportOptions, same_file
from cleanframe.settings import AppSettings
from cleanframe.ui.theme import C, S
from cleanframe.ui.widgets import label

OWNERSHIP_TEXT = "I own this video or have permission to modify it."
OWNERSHIP_TIP = (
    "CleanFrame is meant for restoring your own footage (e.g. removing your old logo,\n"
    "a burned-in timestamp or a sensor smudge). Do not use it to strip ownership or\n"
    "attribution marks from content that belongs to someone else."
)

QUALITY_PRESETS = [("High (CRF 16)", 16), ("Balanced (CRF 20)", 20), ("Small file (CRF 26)", 26)]
AUDIO_CHOICES = [("Keep audio (AAC)", "aac"), ("Copy original audio stream", "copy"), ("Remove audio", "none")]


def _form() -> QFormLayout:
    form = QFormLayout()
    form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
    form.setHorizontalSpacing(S.LG)
    form.setVerticalSpacing(S.MD)
    return form


def _header(title: str, subtitle: str) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, S.SM)
    lay.setSpacing(2)
    lay.addWidget(label(title, "DialogTitle"))
    lay.addWidget(label(subtitle, "Muted", wrap=True))
    return w


class _OptionsMixin:
    """Quality / preset / audio controls shared by export and batch dialogs."""

    def _build_options(self, settings: AppSettings, form: QFormLayout) -> None:
        self.quality = QComboBox()
        for text, crf in QUALITY_PRESETS:
            self.quality.addItem(text, crf)
        idx = next((i for i, (_, c) in enumerate(QUALITY_PRESETS) if c == settings.crf), -1)
        if idx < 0:
            self.quality.addItem(f"Custom (CRF {settings.crf})", settings.crf)
            idx = self.quality.count() - 1
        self.quality.setCurrentIndex(idx)
        self.quality.setToolTip("Lower CRF = higher quality and larger files.")

        self.preset = QComboBox()
        self.preset.addItems(ENCODER_PRESETS)
        self.preset.setCurrentText(settings.encoder_preset)
        self.preset.setToolTip("Slower presets compress better but take longer.")

        self.audio = QComboBox()
        for text, key in AUDIO_CHOICES:
            self.audio.addItem(text, key)
        keys = [k for _, k in AUDIO_CHOICES]
        self.audio.setCurrentIndex(keys.index(settings.audio_mode) if settings.audio_mode in keys else 0)
        form.addRow("Quality", self.quality)
        form.addRow("Encoder speed", self.preset)
        form.addRow("Audio", self.audio)

    def options(self) -> ExportOptions:
        return ExportOptions(crf=int(self.quality.currentData()), preset=self.preset.currentText(),
                             audio=self.audio.currentData())


class ExportDialog(QDialog, _OptionsMixin):
    def __init__(self, settings: AppSettings, input_path: Path, has_audio: bool, frames: int,
                 fps: float, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Restored Video")
        self.setMinimumWidth(520)
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(S.XL, S.XL, S.XL, S.LG)
        lay.setSpacing(S.LG)
        lay.addWidget(_header("Export", f"{input_path.name} · {frames} frames to process · "
                                         f"{format_duration(frames / fps if fps else 0)}"))
        form = _form()
        out_dir = Path(settings.last_export_dir) if settings.last_export_dir and Path(settings.last_export_dir).is_dir() else input_path.parent
        default = out_dir / f"{input_path.stem}{settings.output_suffix}.{settings.container}"
        self.path_edit = QLineEdit(str(default))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        form.addRow("Save to", row)
        self._build_options(settings, form)
        if not has_audio:
            self.audio.setEnabled(False)
            self.audio.setToolTip("The source video has no audio track.")
        lay.addLayout(form)

        self.ownership = QCheckBox(OWNERSHIP_TEXT)
        self.ownership.setToolTip(OWNERSHIP_TIP)
        lay.addWidget(self.ownership)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Export")
        self.ok.setObjectName("Primary")
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self._accept)
        self.ownership.toggled.connect(self.ok.setEnabled)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        self._input = input_path

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export as", self.path_edit.text(),
                                              "MP4 video (*.mp4);;Matroska video (*.mkv);;QuickTime (*.mov)")
        if path:
            self.path_edit.setText(path)

    def output_path(self) -> Path:
        return Path(self.path_edit.text().strip())

    def _accept(self) -> None:
        out = self.output_path()
        if not out.name or out.suffix.lower() not in (".mp4", ".mkv", ".mov"):
            QMessageBox.warning(self, "Export", "Choose an output file ending in .mp4, .mkv or .mov.")
            return
        try:
            same = out.resolve() == self._input.resolve()
        except OSError:
            same = False
        if same:
            QMessageBox.warning(self, "Export", "The output must not overwrite the source video.")
            return
        if not out.parent.exists():
            QMessageBox.warning(self, "Export", f"Folder does not exist:\n{out.parent}")
            return
        if out.exists():
            answer = QMessageBox.question(self, "Export", f"{out.name} already exists. Replace it?")
            if answer != QMessageBox.Yes:
                return
        self.accept()


class ProgressDialog(QDialog):
    """Modal progress with ETA, cancel, and a final success / error state."""

    def __init__(self, title: str, subtitle: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(480)
        self.setWindowFlag(Qt.WindowCloseButtonHint, False)
        self._started = time.monotonic()
        self._cancel_cb = None
        self._output: Path | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(S.XL, S.XL, S.XL, S.LG)
        lay.setSpacing(S.MD)
        self.title = label(title, "DialogTitle")
        lay.addWidget(self.title)
        self.subtitle = label(subtitle, "Muted", wrap=True)
        lay.addWidget(self.subtitle)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        self.stats = label("Starting...", "Faint")
        lay.addWidget(self.stats)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setVisible(False)
        self.details.setMaximumHeight(160)
        lay.addWidget(self.details)
        row = QHBoxLayout()
        row.addStretch(1)
        self.open_btn = QPushButton("Show in folder")
        self.open_btn.setVisible(False)
        self.open_btn.clicked.connect(self._open_folder)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self._cancel)
        self.close_btn = QPushButton("Close")
        self.close_btn.setObjectName("Primary")
        self.close_btn.setVisible(False)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.open_btn)
        row.addWidget(self.cancel_btn)
        row.addWidget(self.close_btn)
        lay.addLayout(row)

    def on_cancel(self, cb) -> None:
        self._cancel_cb = cb

    def _cancel(self) -> None:
        self.cancel_btn.setEnabled(False)
        self.stats.setText("Cancelling...")
        if self._cancel_cb:
            self._cancel_cb()

    def reject(self) -> None:  # Esc key
        if self.close_btn.isVisible():
            super().reject()
        elif self.cancel_btn.isEnabled():
            self._cancel()

    def set_progress(self, done: int, total: int) -> None:
        if total <= 0:
            return
        if self.bar.maximum() != total:
            self.bar.setRange(0, total)
        self.bar.setValue(min(done, total))
        elapsed = max(1e-6, time.monotonic() - self._started)
        rate = done / elapsed
        eta = (total - done) / rate if rate > 0 else 0
        if self.cancel_btn.isEnabled():
            self.stats.setText(f"Frame {done:,} of {total:,}  ·  {rate:.1f} fps  ·  "
                               f"{int(100 * done / total)}%  ·  about {format_duration(eta)} left")

    def set_download_progress(self, done: int, total: int) -> None:
        self.set_progress(done, total)
        if self.cancel_btn.isEnabled():
            size = f" of {total / 1e6:.0f} MB" if total else ""
            self.stats.setText(f"{done / 1e6:.0f} MB{size}")

    def finish_download(self, _path: str) -> None:
        self.finish_success("Model downloaded and verified.")

    def finish_export(self, result) -> None:
        engine = f" with {result.engine_name}" if getattr(result, "engine_name", "") else ""
        checked = " Output verified." if getattr(result, "verified", False) else ""
        self.finish_success(
            f"Saved {result.output_path.name}: {result.frames_written:,} frames "
            f"({result.frames_processed:,} restored{engine}) in {format_duration(result.seconds)}"
            + (", audio kept." if result.audio_included else ".") + checked,
            result.output_path,
        )
        warnings = getattr(result, "warnings", [])
        if warnings:
            self.details.setPlainText("Notes:\n" + "\n".join(f"- {w}" for w in warnings))
            self.details.setVisible(True)
            self.stats.setStyleSheet(f"color: {C.WARNING};")

    def finish_success(self, message: str, output: Path | None = None) -> None:
        self._output = output
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.title.setText("Done")
        self.stats.setText(message)
        self.stats.setStyleSheet(f"color: {C.SUCCESS};")
        self._final()
        self.open_btn.setVisible(output is not None)

    def finish_error(self, message: str, details: str = "") -> None:
        self.title.setText("Processing failed")
        self.stats.setText(message)
        self.stats.setStyleSheet(f"color: {C.DANGER};")
        self.stats.setWordWrap(True)
        if details and details != message:
            self.details.setPlainText(details)
            self.details.setVisible(True)
        self._final()

    def finish_cancelled(self) -> None:
        self.title.setText("Cancelled")
        self.stats.setText("Processing was cancelled. No output file was written.")
        self._final()

    def _final(self) -> None:
        self.cancel_btn.setVisible(False)
        self.close_btn.setVisible(True)
        self.close_btn.setFocus()

    def _open_folder(self) -> None:
        if self._output and self._output.exists():
            if os.name == "nt":
                import subprocess

                subprocess.Popen(["explorer", "/select,", str(self._output)])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._output.parent)))


class BatchDialog(QDialog, _OptionsMixin):
    """Apply the current mask to many videos; runs a BatchThread itself."""

    STATUS_COLORS = {"done": C.SUCCESS, "failed": C.DANGER, "running": C.ACCENT, "cancelled": C.WARNING}

    def __init__(self, settings: AppSettings, mask: np.ndarray, engine_factory, ffmpeg_path: str | None,
                 expand_px: int, initial: list[Path], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Batch Processing")
        self.resize(760, 560)
        self.settings, self.mask, self.engine_factory = settings, mask, engine_factory
        self.ffmpeg_path, self.expand_px = ffmpeg_path, expand_px
        self.thread = None
        self.items: list[BatchItem] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(S.XL, S.XL, S.XL, S.LG)
        lay.setSpacing(S.LG)
        lay.addWidget(_header(
            "Batch processing",
            "The current selection mask is applied to every file (scaled to each video's size). "
            "Use it for clips that share the same framing. Files are processed one after another."))

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["File", "Status", "Details"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.add_btn = QPushButton("Add files...")
        self.add_btn.clicked.connect(self._add_files)
        self.remove_btn = QPushButton("Remove selected")
        self.remove_btn.clicked.connect(self._remove_selected)
        row.addWidget(self.add_btn)
        row.addWidget(self.remove_btn)
        row.addStretch(1)
        lay.addLayout(row)

        form = _form()
        default_dir = settings.last_export_dir if settings.last_export_dir and Path(settings.last_export_dir).is_dir() else ""
        self.out_dir = QLineEdit(default_dir)
        self.out_dir.setPlaceholderText("Same folder as each source file")
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse_dir)
        r = QHBoxLayout()
        r.addWidget(self.out_dir, 1)
        r.addWidget(browse)
        form.addRow("Output folder", r)
        self.suffix = QLineEdit(settings.output_suffix)
        form.addRow("File name suffix", self.suffix)
        self._build_options(settings, form)
        lay.addLayout(form)

        self.overall = QProgressBar()
        self.overall.setFixedHeight(8)
        self.overall.setVisible(False)
        lay.addWidget(self.overall)

        self.ownership = QCheckBox("I own these videos or have permission to modify them.")
        self.ownership.setToolTip(OWNERSHIP_TIP)
        lay.addWidget(self.ownership)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        self.start_btn = QPushButton("Start batch")
        self.start_btn.setObjectName("Primary")
        self.start_btn.clicked.connect(self._start_or_cancel)
        buttons.addWidget(self.close_btn)
        buttons.addWidget(self.start_btn)
        lay.addLayout(buttons)

        self.ownership.toggled.connect(self._refresh)
        self.table.itemSelectionChanged.connect(self._refresh)
        self._add_paths(initial)
        self._refresh()

    # -- file list --------------------------------------------------------
    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add videos", self.settings.last_open_dir, file_filter())
        self._add_paths([Path(p) for p in paths])

    def _add_paths(self, paths: list[Path]) -> None:
        existing = {str(p).lower() for p in self._input_paths()}
        rejected = []
        for p in paths:
            if str(p).lower() in existing:
                continue
            if p.suffix.lower() not in SUPPORTED_EXTENSIONS or not p.is_file():
                rejected.append(p.name)
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            item = QTableWidgetItem(p.name)
            item.setData(Qt.UserRole, str(p))
            item.setToolTip(str(p))
            self.table.setItem(r, 0, item)
            self.table.setItem(r, 1, QTableWidgetItem("Pending"))
            self.table.setItem(r, 2, QTableWidgetItem(""))
            existing.add(str(p).lower())
        if rejected:
            QMessageBox.warning(self, "Batch", "Skipped unsupported files:\n" + "\n".join(rejected))
        self._refresh()

    def _input_paths(self) -> list[Path]:
        return [Path(self.table.item(r, 0).data(Qt.UserRole)) for r in range(self.table.rowCount())]

    def _remove_selected(self) -> None:
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)
        self._refresh()

    def _browse_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.out_dir.text())
        if d:
            self.out_dir.setText(d)

    def _running(self) -> bool:
        return self.thread is not None and self.thread.isRunning()

    def _refresh(self) -> None:
        running = self._running()
        self.add_btn.setEnabled(not running)
        self.remove_btn.setEnabled(not running and bool(self.table.selectedIndexes()))
        self.close_btn.setEnabled(not running)
        if running:
            self.start_btn.setText("Cancel batch")
            self.start_btn.setObjectName("")
            self.start_btn.setEnabled(True)
        else:
            self.start_btn.setText("Start batch")
            self.start_btn.setObjectName("Primary")
            self.start_btn.setEnabled(self.ownership.isChecked() and self.table.rowCount() > 0)
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)

    # -- running ------------------------------------------------------------
    def _start_or_cancel(self) -> None:
        if self._running():
            self.start_btn.setEnabled(False)
            self.start_btn.setText("Cancelling...")
            self.thread.cancel()
            return
        from cleanframe.ui.workers import BatchThread

        out_dir_text = self.out_dir.text().strip()
        if out_dir_text and not Path(out_dir_text).is_dir():
            QMessageBox.warning(self, "Batch", f"Output folder does not exist:\n{out_dir_text}")
            return
        suffix = self.suffix.text().strip()
        container = self.settings.container
        items = []
        for p in self._input_paths():
            out_dir = Path(out_dir_text) if out_dir_text else p.parent
            out = output_path_for(p, out_dir, suffix, container)
            if same_file(out, p):
                QMessageBox.warning(self, "Batch", f"Output for {p.name} would overwrite the source. "
                                                   "Use a suffix or a different folder.")
                return
            items.append(BatchItem(p, out))
        try:
            engine: InpaintEngine = self.engine_factory()
        except Exception as exc:
            QMessageBox.critical(self, "Batch", str(exc))
            return
        ok, reason = engine.availability()
        fallback = None
        if engine.slow and self.settings.ai_fallback_to_opencv:
            fallback = create_engine(FALLBACK_ENGINE, self.settings.opencv_radius)
        if not ok:
            if fallback is None:
                QMessageBox.critical(self, "Batch", f"{engine.display_name} is not available: {reason}")
                return
            answer = QMessageBox.question(
                self, "Batch", f"{engine.display_name} is not available:\n{reason}\n\n"
                f"Process the batch with {fallback.display_name} instead?")
            if answer != QMessageBox.Yes:
                return
            engine, fallback = fallback, None
        self.items = items
        for r in range(self.table.rowCount()):
            self._set_status(r, "pending", "")
        self.overall.setRange(0, len(items) * 1000)
        self.overall.setValue(0)
        self.overall.setVisible(True)
        self.settings.output_suffix = suffix
        if out_dir_text:
            self.settings.last_export_dir = out_dir_text
        self.thread = BatchThread(items, self.mask, engine, self.options(), self.ffmpeg_path, self.expand_px,
                                  fallback_engine=fallback, verify=self.settings.verify_output)
        self.thread.itemChanged.connect(self._set_status)
        self.thread.progressed.connect(self._on_progress)
        self.thread.finishedAll.connect(self._on_finished)
        self.thread.start()
        self._refresh()

    def _set_status(self, row: int, status: str, message: str) -> None:
        item = self.table.item(row, 1)
        item.setText(status.capitalize())
        item.setForeground(QColor(self.STATUS_COLORS.get(status, C.TEXT)))
        self.table.item(row, 2).setText(message)
        self.table.item(row, 2).setToolTip(message)

    def _on_progress(self, i: int, done: int, total: int) -> None:
        self.overall.setValue(i * 1000 + int(1000 * done / max(1, total)))
        self.table.item(i, 2).setText(f"{int(100 * done / max(1, total))}%")

    def _on_finished(self) -> None:
        self.overall.setValue(self.overall.maximum())
        done = sum(1 for it in self.items if it.status == "done")
        failed = sum(1 for it in self.items if it.status == "failed")
        self.thread.wait()
        self.thread = None
        self._refresh()
        QMessageBox.information(self, "Batch finished",
                                f"{done} of {len(self.items)} videos exported." +
                                (f"\n{failed} failed - see the Details column." if failed else ""))

    def reject(self) -> None:
        if self._running():
            return
        super().reject()

    def closeEvent(self, e) -> None:
        if self._running():
            e.ignore()
        else:
            super().closeEvent(e)


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(S.XL, S.XL, S.XL, S.LG)
        lay.setSpacing(S.LG)
        lay.addWidget(_header("Settings", "Tools and defaults. Changes apply immediately after saving."))
        form = _form()

        self.ffmpeg = QLineEdit(settings.ffmpeg_path)
        self.ffmpeg.setPlaceholderText("Automatic (bundled FFmpeg)")
        b1 = QPushButton("Browse...")
        b1.clicked.connect(lambda: self._pick_file(self.ffmpeg, "FFmpeg (ffmpeg.exe ffmpeg)"))
        r1 = QHBoxLayout()
        r1.addWidget(self.ffmpeg, 1)
        r1.addWidget(b1)
        form.addRow("FFmpeg", r1)
        self.ffmpeg_status = label("", "Faint", wrap=True)
        form.addRow("", self.ffmpeg_status)

        self.model = QLineEdit(settings.lama_model_path)
        self.model.setPlaceholderText("Default download location")
        b2 = QPushButton("Browse...")
        b2.clicked.connect(lambda: self._pick_file(self.model, "TorchScript model (*.pt *.pth)"))
        r2 = QHBoxLayout()
        r2.addWidget(self.model, 1)
        r2.addWidget(b2)
        form.addRow("LaMa model", r2)

        self.max_side = QSpinBox()
        self.max_side.setRange(256, 2048)
        self.max_side.setSingleStep(64)
        self.max_side.setValue(settings.lama_max_side)
        self.max_side.setSuffix(" px")
        self.max_side.setToolTip("Largest region LaMa processes at once. Lower is faster and uses less RAM.")
        form.addRow("LaMa working size", self.max_side)

        self.threads = QSpinBox()
        self.threads.setRange(0, max(1, os.cpu_count() or 1))
        self.threads.setValue(max(0, settings.lama_threads))
        self.threads.setSpecialValueText("Automatic")
        self.threads.setToolTip("CPU threads for LaMa. Automatic leaves one core free for the interface.")
        form.addRow("LaMa CPU threads", self.threads)

        self.fallback = QCheckBox("Use OpenCV when LaMa is unavailable or fails on a frame")
        self.fallback.setChecked(settings.ai_fallback_to_opencv)
        form.addRow("AI fallback", self.fallback)

        self.verify = QCheckBox("Re-open and check every exported file")
        self.verify.setChecked(settings.verify_output)
        self.verify.setToolTip("Confirms resolution, frame count and audio before the file is moved into place.")
        form.addRow("Verify output", self.verify)

        self.container = QComboBox()
        self.container.addItems(["mp4", "mkv", "mov"])
        self.container.setCurrentText(settings.container)
        form.addRow("Default container", self.container)

        self.suffix = QLineEdit(settings.output_suffix)
        form.addRow("Output suffix", self.suffix)
        lay.addLayout(form)

        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        row.addWidget(cancel)
        row.addWidget(save)
        lay.addLayout(row)
        self.ffmpeg.editingFinished.connect(self._check_ffmpeg)
        self._check_ffmpeg()

    def _pick_file(self, edit: QLineEdit, filt: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select file", edit.text(), filt)
        if path:
            edit.setText(path)
            if edit is self.ffmpeg:
                self._check_ffmpeg()

    def _check_ffmpeg(self) -> None:
        text = self.ffmpeg.text().strip()
        if text and not Path(text).is_file():
            self.ffmpeg_status.setText("File not found - the automatic FFmpeg will be used instead.")
            self.ffmpeg_status.setStyleSheet(f"color: {C.WARNING};")
            return
        try:
            exe = find_ffmpeg(text or None)
            self.ffmpeg_status.setText(f"Using {exe}\n{ffmpeg_version(exe)}")
            self.ffmpeg_status.setStyleSheet("")
        except (FFmpegError, OSError) as exc:
            self.ffmpeg_status.setText(str(exc))
            self.ffmpeg_status.setStyleSheet(f"color: {C.DANGER};")

    def _save(self) -> None:
        s = self.settings
        s.ffmpeg_path = self.ffmpeg.text().strip()
        s.lama_model_path = self.model.text().strip()
        s.lama_max_side = self.max_side.value()
        s.lama_threads = self.threads.value()
        s.ai_fallback_to_opencv = self.fallback.isChecked()
        s.verify_output = self.verify.isChecked()
        s.container = self.container.currentText()
        s.output_suffix = self.suffix.text().strip()
        s.save()
        self.accept()


SHORTCUTS = [
    ("File", [("Ctrl+O", "Open video"), ("Ctrl+E", "Export"), ("Ctrl+B", "Batch processing")]),
    ("Playback", [("Space", "Play / pause"), ("Left / Right", "Previous / next frame"),
                  ("Shift+Left / Right", "Back / forward 1 second"), ("Home / End", "First / last frame"),
                  ("I / O", "Set range in / out"), ("Alt+X", "Clear range")]),
    ("Selection", [("R", "Rectangle tool"), ("B", "Brush tool"), ("E", "Eraser tool"), ("H", "Pan tool"),
                   ("[ / ]", "Smaller / larger brush"), ("Alt+drag", "Erase with rectangle or brush"),
                   ("Ctrl+Z / Ctrl+Y", "Undo / redo"), ("Delete", "Clear mask"), ("M", "Toggle mask overlay")]),
    ("View", [("1 / 2 / 3", "Original / Restored / Split"), ("F", "Fit to window"),
              ("Ctrl+= / Ctrl+-", "Zoom in / out"), ("Mouse wheel", "Zoom at cursor"),
              ("Middle drag", "Pan"), ("Ctrl+Shift+L / R", "Show / hide media or processing panel")]),
]


class ShortcutsDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(S.XL, S.XL, S.XL, S.LG)
        lay.setSpacing(S.MD)
        for group, items in SHORTCUTS:
            lay.addWidget(label(group.upper(), "PanelHeader"))
            form = QFormLayout()
            form.setHorizontalSpacing(S.XL)
            for keys, desc in items:
                k = label(keys, "Mono")
                form.addRow(k, label(desc, "Muted"))
            lay.addLayout(form)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)


def check_video(path: Path, ffmpeg: str | None):
    """validate_video wrapper returning (info, error_message)."""
    try:
        return validate_video(path, ffmpeg), None
    except VideoValidationError as exc:
        return None, str(exc)
    except Exception as exc:  # unexpected decoder failure
        return None, f"Could not read this file: {exc}"
