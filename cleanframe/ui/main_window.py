"""Main application window.

Layout (top to bottom, left to right)::

    +--------------------------------------------------------------+
    | AppHeader: brand | menus |   document   | panels | Import Export |
    +-----------+--------------------------------------+-----------+
    | Media     | ViewerToolbar                        | Inspector |
    | sidebar   | ViewerCanvas (preview)               | (process- |
    | (tools,   |                                      |  ing      |
    |  mask)    +--------------------------------------+  settings)|
    |           | TimelinePanel (transport + timeline) |           |
    +-----------+--------------------------------------+-----------+
    | AppStatusBar: state / progress | cursor | engine | FFmpeg    |
    +--------------------------------------------------------------+

Decoding, preview restoration, analysis and export run on worker threads;
this class only wires signals and keeps widget state consistent.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QMainWindow, QMessageBox, QVBoxLayout, QWidget,
)

from cleanframe import __app_name__, __version__
from cleanframe.core.ffmpeg_tools import FFmpegError, find_ffmpeg
from cleanframe.core.mask import MaskModel
from cleanframe.core.timecode import format_duration, frame_to_timecode
from cleanframe.core.validation import VideoInfo, file_filter
from cleanframe.engines import create_engine
from cleanframe.engines.base import InpaintEngine
from cleanframe.engines.lama_engine import default_model_path, release_cached_models, torch_installed
from cleanframe.engines.registry import FALLBACK_ENGINE
from cleanframe.paths import log_dir
from cleanframe.processing.exporter import ExportJob
from cleanframe.settings import AppSettings
from cleanframe.ui import icons
from cleanframe.ui.chrome import AppHeader, AppStatusBar
from cleanframe.ui.dialogs import (
    BatchDialog, ExportDialog, ProgressDialog, SettingsDialog, ShortcutsDialog, check_video,
)
from cleanframe.ui.inspector import Inspector
from cleanframe.ui.sidebar import MediaSidebar
from cleanframe.ui.theme import C
from cleanframe.ui.timeline import TimelinePanel
from cleanframe.ui.viewer import (
    TOOL_BRUSH, TOOL_ERASER, TOOL_HINTS, TOOL_PAN, TOOL_RECT, VIEW_ORIGINAL, VIEW_RESULT, VIEW_SPLIT,
    ViewerCanvas, ViewerToolbar,
)
from cleanframe.ui.workers import ExportThread, FrameServer, ModelDownloadThread

log = logging.getLogger(__name__)

COMPACT_SIDEBAR_BELOW = 1320   # window width (px) where the media panel becomes an icon rail
COMPACT_HEADER_BELOW = 1180


class MainWindow(QMainWindow):
    def __init__(self, settings: AppSettings | None = None) -> None:
        super().__init__()
        self.settings = settings or AppSettings.load()
        self.info: VideoInfo | None = None
        self.mask: MaskModel | None = None
        self.current = 0
        self.range_in = 0
        self.range_out: int | None = None
        self.playing = False
        self._awaiting = False
        self._need_thumb = False
        self._export_thread: ExportThread | None = None
        self._download_thread: ModelDownloadThread | None = None
        self.preview_engine: InpaintEngine | None = None
        self._engine_ok = False
        self._engine_reason = ""

        self.ffmpeg: str | None = None
        self.ffmpeg_error = ""
        self._locate_ffmpeg()

        self.server = FrameServer()
        # Bound methods (not lambdas) so Qt queues these onto the GUI thread.
        self.server.frameReady.connect(self._on_frame)
        self.server.previewStatus.connect(self._on_preview_status)
        self.server.error.connect(self._on_server_error)
        self.server.assessmentReady.connect(self._on_assessment)

        self.play_timer = QTimer(self)
        self.play_timer.setTimerType(Qt.PreciseTimer)
        self.play_timer.timeout.connect(self._tick)
        self.assess_timer = QTimer(self)
        self.assess_timer.setSingleShot(True)
        self.assess_timer.setInterval(450)
        self.assess_timer.timeout.connect(self._request_assessment)

        self.setWindowTitle(f"{__app_name__} - Video Watermark Restoration Studio")
        self.setWindowIcon(icons.app_icon())
        self.resize(1480, 900)
        self.setMinimumSize(1024, 640)
        self._build_ui()
        self._build_actions()
        self._build_menus()
        self._connect()
        self._rebuild_engine()
        self._restore_geometry()
        self.sidebar.set_recent(self.settings.recent_files, None)
        self.set_tool(self.canvas.tool)
        self._update_state()

    # ================================================================ build
    def _build_ui(self) -> None:
        self.header = AppHeader()
        self.setMenuWidget(self.header)  # the header hosts the menu bar

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.sidebar = MediaSidebar(self.settings)
        body.addWidget(self.sidebar)

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.viewer_toolbar = ViewerToolbar()
        cl.addWidget(self.viewer_toolbar)
        self.canvas = ViewerCanvas()
        self.canvas.brush_radius = self.settings.brush_radius
        self.canvas.show_overlay = self.settings.show_mask_overlay
        cl.addWidget(self.canvas, 1)
        self.timeline_panel = TimelinePanel()
        cl.addWidget(self.timeline_panel)
        body.addWidget(center, 1)

        self.inspector = Inspector(self.settings)
        body.addWidget(self.inspector)
        root.addLayout(body, 1)

        self.status = AppStatusBar()
        root.addWidget(self.status)
        self.setCentralWidget(central)

        # Short aliases (also used by tests and older code paths).
        tp, vt = self.timeline_panel, self.viewer_toolbar
        self.timeline = tp.timeline
        self.tc_label, self.tc_total, self.frame_spin = tp.tc_label, tp.tc_total, tp.frame_spin
        self.btn_start, self.btn_back, self.btn_play = tp.btn_start, tp.btn_back, tp.btn_play
        self.btn_fwd, self.btn_end = tp.btn_fwd, tp.btn_end
        self.view_seg, self.zoom_label, self.btn_fit = vt.view_seg, vt.zoom_label, vt.btn_fit
        self.tool_buttons = self.sidebar.tool_tiles
        self.rail_undo, self.rail_redo = self.sidebar.rail_undo, self.sidebar.rail_redo
        self.rail_settings = self.header.settings_btn
        self.viewer_toolbar.set_overlay(self.settings.show_mask_overlay)
        self.status.set_ffmpeg(self.ffmpeg is not None, self.ffmpeg or self.ffmpeg_error)
        self.header.left_toggle.setChecked(True)
        self.header.right_toggle.setChecked(True)

    def _act(self, text: str, slot, shortcut=None, icon_name: str | None = None, tip: str = "") -> QAction:
        a = QAction(text, self)
        if shortcut:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        if icon_name:
            a.setIcon(icons.icon(icon_name))
        if tip:
            a.setStatusTip(tip)
        a.triggered.connect(slot)
        self.addAction(a)  # shortcuts work even when menus are closed
        return a

    def _build_actions(self) -> None:
        A = self._act
        self.a_open = A("&Open Video...", self.open_dialog, QKeySequence.Open, "open")
        self.a_export = A("&Export...", self.export_video, "Ctrl+E", "export")
        self.a_batch = A("&Batch Processing...", self.batch_process, "Ctrl+B", "batch")
        self.a_settings = A("Se&ttings...", self.open_settings, "Ctrl+,", "settings")
        self.a_exit = A("E&xit", self.close, "Alt+F4")

        self.a_undo = A("&Undo", self.undo, QKeySequence.Undo, "undo")
        self.a_redo = A("&Redo", self.redo, ["Ctrl+Y", "Ctrl+Shift+Z"], "redo")
        self.a_clear = A("&Clear Mask", self.clear_mask, "Delete", "clear")
        self.a_load_mask = A("&Load Mask...", self.load_mask, None, "mask_load")
        self.a_save_mask = A("&Save Mask...", self.save_mask, None, "mask_save")

        self.a_view = {
            VIEW_ORIGINAL: A("&Original", lambda: self.set_view(VIEW_ORIGINAL), "1"),
            VIEW_RESULT: A("&Restored", lambda: self.set_view(VIEW_RESULT), "2"),
            VIEW_SPLIT: A("&Split Before/After", lambda: self.set_view(VIEW_SPLIT), "3", "split"),
        }
        self.a_fit = A("&Fit to Window", self.canvas.fit_to_view, "F", "fit")
        self.a_zoom_in = A("Zoom &In", lambda: self.canvas.zoom_by(1.25), ["Ctrl+=", "Ctrl++"], "zoom_in")
        self.a_zoom_out = A("Zoom O&ut", lambda: self.canvas.zoom_by(0.8), "Ctrl+-", "zoom_out")
        self.a_zoom_100 = A("Actual &Pixels (100%)", lambda: self.canvas.zoom_to(1.0), "Ctrl+1")
        self.a_overlay = A("Show &Mask Overlay", lambda c: self._on_overlay(c), "M", "eye")
        self.a_overlay.setCheckable(True)
        self.a_overlay.setChecked(self.settings.show_mask_overlay)
        self.a_left_panel = A("&Media Panel", self.toggle_left_panel, "Ctrl+Shift+L", "panel_left")
        self.a_right_panel = A("&Processing Panel", self.toggle_right_panel, "Ctrl+Shift+R", "panel_right")
        for a in (self.a_left_panel, self.a_right_panel):
            a.setCheckable(True)
            a.setChecked(True)

        self.a_play = A("&Play / Pause", self.toggle_play, "Space", "play")
        self.a_prev = A("Previous &Frame", lambda: self.step(-1), "Left", "step_back")
        self.a_next = A("&Next Frame", lambda: self.step(1), "Right", "step_fwd")
        self.a_back_sec = A("Back 1 Second", lambda: self.step(-self._fps_int()), "Shift+Left")
        self.a_fwd_sec = A("Forward 1 Second", lambda: self.step(self._fps_int()), "Shift+Right")
        self.a_home = A("First Frame", lambda: self.seek(0), "Home", "to_start")
        self.a_end = A("Last Frame", lambda: self.seek(self._last_frame()), "End", "to_end")
        self.a_in = A("Set Range &In", self.set_in, "I", "mark_in")
        self.a_out = A("Set Range &Out", self.set_out, "O", "mark_out")
        self.a_reset_range = A("&Clear Range", self.reset_range, "Alt+X", "range")

        self.a_tools = {
            TOOL_RECT: A("&Rectangle", lambda: self.set_tool(TOOL_RECT), "R", "rect"),
            TOOL_BRUSH: A("&Brush", lambda: self.set_tool(TOOL_BRUSH), "B", "brush"),
            TOOL_ERASER: A("&Eraser", lambda: self.set_tool(TOOL_ERASER), "E", "eraser"),
            TOOL_PAN: A("&Pan", lambda: self.set_tool(TOOL_PAN), "H", "pan"),
        }
        for a in self.a_tools.values():
            a.setCheckable(True)
        self.a_brush_smaller = A("Smaller Brush", lambda: self._nudge_brush(-1), "[")
        self.a_brush_larger = A("Larger Brush", lambda: self._nudge_brush(1), "]")

        self.a_shortcuts = A("&Keyboard Shortcuts", lambda: ShortcutsDialog(self).exec(), "F1", "keyboard")
        self.a_logs = A("Open &Log Folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir()))),
                        None, "folder")
        self.a_about = A("&About CleanFrame", self.about, None, "info")

    def _build_menus(self) -> None:
        mb = self.header.menubar
        m = mb.addMenu("&File")
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        m.addAction(self.a_export)
        m.addAction(self.a_batch)
        m.addSeparator()
        m.addAction(self.a_settings)
        m.addSeparator()
        m.addAction(self.a_exit)

        m = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_clear, self.a_load_mask, self.a_save_mask):
            m.addAction(a)

        m = mb.addMenu("&View")
        for a in self.a_view.values():
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_fit, self.a_zoom_in, self.a_zoom_out, self.a_zoom_100):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_overlay, self.a_left_panel, self.a_right_panel):
            m.addAction(a)

        m = mb.addMenu("&Playback")
        for a in (self.a_play, self.a_prev, self.a_next, self.a_back_sec, self.a_fwd_sec, self.a_home, self.a_end):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_in, self.a_out, self.a_reset_range):
            m.addAction(a)

        m = mb.addMenu("&Tools")
        for a in self.a_tools.values():
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_brush_smaller)
        m.addAction(self.a_brush_larger)

        m = mb.addMenu("&Help")
        for a in (self.a_shortcuts, self.a_logs):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_about)

    def _connect(self) -> None:
        hd, sb, ins, tp, vt = self.header, self.sidebar, self.inspector, self.timeline_panel, self.viewer_toolbar
        hd.import_btn.clicked.connect(self.open_dialog)
        hd.export_btn.clicked.connect(self.export_video)
        hd.settings_btn.clicked.connect(self.open_settings)
        hd.help_btn.clicked.connect(lambda: self.a_shortcuts.trigger())
        hd.left_toggle.clicked.connect(lambda c: self.set_left_panel(c))
        hd.right_toggle.clicked.connect(lambda c: self.set_right_panel(c))

        sb.importRequested.connect(self.open_dialog)
        sb.recentRequested.connect(lambda p: self.open_video(Path(p)))
        sb.toolRequested.connect(self.set_tool)
        sb.rail_undo.clicked.connect(self.undo)
        sb.rail_redo.clicked.connect(self.redo)
        sb.brush.valueChanged.connect(self._on_brush)
        sb.expand.valueChanged.connect(self._on_expand)
        sb.overlay.toggled.connect(self._on_overlay)
        sb.undo_btn.clicked.connect(self.undo)
        sb.redo_btn.clicked.connect(self.redo)
        sb.clear_btn.clicked.connect(self.clear_mask)
        sb.load_mask_btn.clicked.connect(self.load_mask)
        sb.save_mask_btn.clicked.connect(self.save_mask)

        tp.btn_start.clicked.connect(lambda: self.seek(0))
        tp.btn_back.clicked.connect(lambda: self.step(-1))
        tp.btn_play.clicked.connect(self.toggle_play)
        tp.btn_fwd.clicked.connect(lambda: self.step(1))
        tp.btn_end.clicked.connect(lambda: self.seek(self._last_frame()))
        tp.btn_in.clicked.connect(self.set_in)
        tp.btn_out.clicked.connect(self.set_out)
        tp.btn_clear_range.clicked.connect(self.reset_range)
        tp.frame_spin.valueChanged.connect(self._on_frame_spin)
        self.timeline.seekRequested.connect(self._on_timeline_seek)

        vt.view_seg.changed.connect(self.set_view)
        vt.btn_fit.clicked.connect(self.canvas.fit_to_view)
        vt.btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_by(1.25))
        vt.btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_by(0.8))
        vt.overlay_btn.clicked.connect(self._on_overlay)

        self.canvas.maskEdited.connect(self._on_mask_edited)
        self.canvas.fileDropped.connect(lambda p: self.open_video(Path(p)))
        self.canvas.zoomChanged.connect(lambda z: self.zoom_label.setText(f"{z * 100:.0f}%"))
        self.canvas.cursorMoved.connect(
            lambda x, y: self.status.set_cursor(f"X {x}  Y {y}" if x >= 0 else ""))

        ins.in_spin.valueChanged.connect(self._on_in_spin)
        ins.out_spin.valueChanged.connect(self._on_out_spin)
        ins.set_in_btn.clicked.connect(self.set_in)
        ins.set_out_btn.clicked.connect(self.set_out)
        ins.reset_range_btn.clicked.connect(self.reset_range)
        ins.engine.changed.connect(self._on_engine_changed)
        ins.radius.valueChanged.connect(self._on_radius)
        ins.lama_side.valueChanged.connect(self._on_lama_side)
        ins.lama_download_btn.clicked.connect(self.download_lama)
        ins.lama_choose_btn.clicked.connect(self.choose_lama_model)
        ins.export_btn.clicked.connect(self.export_video)
        ins.batch_btn.clicked.connect(self.batch_process)

    # ================================================================ helpers
    def _locate_ffmpeg(self) -> None:
        try:
            self.ffmpeg = find_ffmpeg(self.settings.ffmpeg_path or None)
            self.ffmpeg_error = ""
            log.info("Using FFmpeg at %s", self.ffmpeg)
        except FFmpegError as exc:
            self.ffmpeg, self.ffmpeg_error = None, str(exc)
            log.error("FFmpeg not available: %s", exc)

    def _fps_int(self) -> int:
        return max(1, round(self.info.fps)) if self.info else 25

    def _last_frame(self) -> int:
        return self.info.frame_count - 1 if self.info else 0

    def _has_mask(self) -> bool:
        return self.mask is not None and not self.mask.is_empty()

    def _busy(self) -> bool:
        return self._export_thread is not None or self._download_thread is not None

    def _fallback_allowed(self) -> bool:
        return bool(self.preview_engine and self.preview_engine.slow and self.settings.ai_fallback_to_opencv)

    # ================================================================ state
    def _update_state(self) -> None:
        has_video = self.info is not None
        has_mask = self._has_mask()
        for a in (self.a_play, self.a_prev, self.a_next, self.a_back_sec, self.a_fwd_sec, self.a_home,
                  self.a_end, self.a_in, self.a_out, self.a_reset_range, self.a_fit, self.a_zoom_in,
                  self.a_zoom_out, self.a_zoom_100, self.a_load_mask, *self.a_view.values()):
            a.setEnabled(has_video)
        self.timeline_panel.set_enabled(has_video)
        vt = self.viewer_toolbar
        for w in (vt.view_seg, vt.btn_fit, vt.btn_zoom_in, vt.btn_zoom_out, self.inspector.set_in_btn,
                  self.inspector.set_out_btn, self.inspector.reset_range_btn, self.inspector.in_spin,
                  self.inspector.out_spin, self.sidebar.load_mask_btn):
            w.setEnabled(has_video)
        self.sidebar.set_tools_enabled(has_video)
        can_undo = bool(self.mask and self.mask.can_undo)
        can_redo = bool(self.mask and self.mask.can_redo)
        for w in (self.a_undo, self.rail_undo, self.sidebar.undo_btn):
            w.setEnabled(can_undo)
        for w in (self.a_redo, self.rail_redo, self.sidebar.redo_btn):
            w.setEnabled(can_redo)
        for w in (self.a_clear, self.a_save_mask, self.sidebar.clear_btn, self.sidebar.save_mask_btn):
            w.setEnabled(has_mask)

        engine_ok, engine_reason = self._engine_ok, self._engine_reason
        engine_usable = engine_ok or self._fallback_allowed()
        busy = self._busy()
        can_export = has_video and has_mask and self.ffmpeg is not None and engine_usable and not busy
        for w in (self.a_export, self.inspector.export_btn, self.header.export_btn):
            w.setEnabled(can_export)
        can_batch = has_mask and self.ffmpeg is not None and engine_usable and not busy
        for w in (self.a_batch, self.inspector.batch_btn):
            w.setEnabled(can_batch)
        if not has_video:
            hint = "Import a video to start."
        elif not has_mask:
            hint = "Select the area to restore to enable export."
        elif self.ffmpeg is None:
            hint = "FFmpeg is missing. Set its location in Settings."
        elif not engine_ok and engine_usable:
            hint = f"{engine_reason} OpenCV will be offered as a fallback when you export."
        elif not engine_ok:
            hint = engine_reason
        else:
            hint = "Exports are written to a new file. The original video is never modified."
        self.inspector.export_hint.setText(hint)

        if self.mask is not None and has_mask:
            self.sidebar.coverage.setText(f"{self.mask.coverage() * 100:.2f}% of frame")
        else:
            self.sidebar.coverage.setText("Empty")
        self.timeline_panel.set_playing(self.playing)
        for t, a in self.a_tools.items():
            a.setChecked(self.canvas.tool == t)
            a.setEnabled(has_video)
        for k, a in self.a_view.items():
            a.setCheckable(True)
            a.setChecked(self.canvas.view_mode == k)

    def _engine_status(self) -> tuple[bool, str]:
        return self._engine_ok, self._engine_reason

    # ================================================================ panels & responsive layout
    def set_left_panel(self, visible: bool) -> None:
        self.sidebar.setVisible(visible)
        self.header.left_toggle.setChecked(visible)
        self.a_left_panel.setChecked(visible)

    def set_right_panel(self, visible: bool) -> None:
        self.inspector.setVisible(visible)
        self.header.right_toggle.setChecked(visible)
        self.a_right_panel.setChecked(visible)

    def toggle_left_panel(self) -> None:
        self.set_left_panel(not self.sidebar.isVisible())

    def toggle_right_panel(self) -> None:
        self.set_right_panel(not self.inspector.isVisible())

    def _apply_responsive(self) -> None:
        w = self.width()
        compact = w < COMPACT_SIDEBAR_BELOW
        if compact != self.sidebar.compact:
            self.sidebar.set_compact(compact)
        self.header.set_compact(w < COMPACT_HEADER_BELOW)
        self.viewer_toolbar.hint.setVisible(w >= COMPACT_HEADER_BELOW)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._apply_responsive()

    # ================================================================ video
    def open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import video", self.settings.last_open_dir, file_filter())
        if path:
            self.open_video(Path(path))

    def open_video(self, path: Path) -> bool:
        self.pause()
        self.status.set_busy(f"Opening {path.name}...")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            info, error = check_video(path, self.ffmpeg)
        finally:
            QApplication.restoreOverrideCursor()
            self.status.set_idle()
        if error:
            log.warning("Rejected %s: %s", path, error)
            QMessageBox.warning(self, "Cannot open video", error)
            return False
        if self.mask is not None and self._has_mask() and self.info and (
                (self.info.width, self.info.height) == (info.width, info.height)):
            keep = QMessageBox.question(
                self, "Keep selection?",
                "The new video has the same resolution. Keep the current selection mask?")
            mask = self.mask if keep == QMessageBox.Yes else MaskModel(info.width, info.height)
        else:
            mask = MaskModel(info.width, info.height)

        self.info = info
        self.mask = mask
        self.current = 0
        self.range_in, self.range_out = 0, None
        self._need_thumb = True
        self.canvas.set_mask(mask)
        self.canvas.fit_to_view()
        self.timeline.set_media(info.frame_count, info.fps)
        self.inspector.set_clip(info)
        self.sidebar.set_clip(info)
        for sp in (self.inspector.in_spin, self.inspector.out_spin, self.frame_spin):
            sp.blockSignals(True)
            sp.setRange(0, info.frame_count - 1)
            sp.blockSignals(False)
        self._sync_range_widgets()
        self.tc_label.setText(frame_to_timecode(0, info.fps))
        self.tc_total.setText(f"/ {frame_to_timecode(self._last_frame(), info.fps)}")
        self.server.open(info.path)
        self._sync_preview(request=False)
        self.settings.last_open_dir = str(path.parent)
        self.settings.add_recent(str(path))
        self.settings.save()
        self.sidebar.set_recent(self.settings.recent_files, path)
        self.setWindowTitle(f"{path.name} - {__app_name__}")
        self.header.set_document(f"{path.name}  ·  {info.width}×{info.height}")
        self.status.show_message(
            f"Loaded {path.name}: {info.width}x{info.height}, {info.fps:.2f} fps, "
            f"{format_duration(info.duration)}" + ("" if info.has_audio else ", no audio"), 6000)
        log.info("Opened %s (%dx%d, %.3f fps, %d frames, audio=%s)", path, info.width, info.height,
                 info.fps, info.frame_count, info.audio_codec)
        self._schedule_assessment()
        self._update_state()
        return True

    def _fill_recent(self) -> None:
        self.recent_menu.clear()
        files = [p for p in self.settings.recent_files if Path(p).exists()]
        if not files:
            a = self.recent_menu.addAction("No recent files")
            a.setEnabled(False)
            return
        for p in files:
            self.recent_menu.addAction(Path(p).name, lambda p=p: self.open_video(Path(p))).setToolTip(p)

    # ================================================================ navigation
    def seek(self, index: int) -> None:
        if not self.info:
            return
        index = max(0, min(int(index), self._last_frame()))
        self.current = index
        self.timeline.set_position(index)
        self.tc_label.setText(frame_to_timecode(index, self.info.fps))
        self.frame_spin.blockSignals(True)
        self.frame_spin.setValue(index)
        self.frame_spin.blockSignals(False)
        self.server.request(index)

    def step(self, delta: int) -> None:
        self.pause()
        self.seek(self.current + delta)

    def _on_timeline_seek(self, index: int) -> None:
        self.pause()
        self.seek(index)

    def _on_frame_spin(self, value: int) -> None:
        self.pause()
        self.seek(value)

    def toggle_play(self) -> None:
        if not self.info:
            return
        if self.playing:
            self.pause()
            return
        if self.current >= self._last_frame():
            self.seek(0)
        self.playing = True
        self._awaiting = False
        self.play_timer.start(max(1, int(1000 / self.info.fps)))
        self._update_state()

    def pause(self) -> None:
        if self.playing:
            self.playing = False
            self.play_timer.stop()
            self._update_state()

    def _tick(self) -> None:
        if self._awaiting:
            return  # decoder is behind; play at the speed it can sustain
        if self.current >= self._last_frame():
            self.pause()
            return
        self._awaiting = True
        self.seek(self.current + 1)

    def _on_preview_status(self, text: str) -> None:
        self.canvas.set_busy(text)

    def _on_server_error(self, message: str) -> None:
        self.status.show_message(message, 8000, C.DANGER)

    def _on_frame(self, index: int, original, processed) -> None:
        self._awaiting = False
        if original is None:
            if self.playing:
                self.pause()
            return
        if self._need_thumb:
            self._need_thumb = False
            self.sidebar.set_thumbnail(original)
        if index != self.current and not self.playing:
            return  # a newer request is in flight
        self.canvas.set_frame(original, processed)

    # ================================================================ tools & mask
    def set_tool(self, tool: str) -> None:
        self.canvas.set_tool(tool)
        hint = TOOL_HINTS.get(tool, "")
        self.viewer_toolbar.hint.setText(hint)
        self.sidebar.set_tool(tool, hint)
        self._update_state()

    def set_view(self, mode: str) -> None:
        self.canvas.set_view_mode(mode)
        self.view_seg.set_value(mode)
        self._sync_preview()
        self._update_state()

    def _on_brush(self, v: int) -> None:
        self.canvas.brush_radius = v
        self.settings.brush_radius = v
        self.canvas.update()

    def _nudge_brush(self, direction: int) -> None:
        v = self.sidebar.brush.value()
        step = max(1, round(v * 0.15))
        self.sidebar.brush.setValue(v + direction * step)

    def _on_expand(self, v: int) -> None:
        self.settings.mask_expand_px = v
        self._sync_preview()
        self._schedule_assessment()

    def _on_overlay(self, checked: bool) -> None:
        checked = bool(checked)
        self.canvas.show_overlay = checked
        self.settings.show_mask_overlay = checked
        self.a_overlay.setChecked(checked)
        self.viewer_toolbar.set_overlay(checked)
        if self.sidebar.overlay.isChecked() != checked:
            self.sidebar.overlay.blockSignals(True)
            self.sidebar.overlay.setChecked(checked)
            self.sidebar.overlay.blockSignals(False)
        self.canvas.update()

    def _on_mask_edited(self) -> None:
        self._sync_preview()
        self._schedule_assessment()
        self._update_state()

    def undo(self) -> None:
        if self.mask and self.mask.undo():
            self.canvas.update()
            self._on_mask_edited()

    def redo(self) -> None:
        if self.mask and self.mask.redo():
            self.canvas.update()
            self._on_mask_edited()

    def clear_mask(self) -> None:
        if self.mask and not self.mask.is_empty():
            self.mask.begin_edit()
            self.mask.clear()
            self.canvas.update()
            self._on_mask_edited()

    def load_mask(self) -> None:
        if not self.mask:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Load mask", self.settings.last_open_dir,
                                              "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not path:
            return
        try:
            self.mask.load(path)
        except OSError as exc:
            QMessageBox.warning(self, "Load mask", str(exc))
            return
        self.canvas.update()
        self._on_mask_edited()

    def save_mask(self) -> None:
        if not self._has_mask():
            return
        default = str(Path(self.settings.last_open_dir or "") / f"{self.info.path.stem}_mask.png")
        path, _ = QFileDialog.getSaveFileName(self, "Save mask", default, "PNG image (*.png)")
        if not path:
            return
        try:
            self.mask.save(path)
            self.status.show_message(f"Mask saved to {path}", 5000)
        except OSError as exc:
            QMessageBox.warning(self, "Save mask", str(exc))

    # ================================================================ range
    def set_in(self) -> None:
        if not self.info:
            return
        self.range_in = self.current
        if self.range_out is not None and self.range_out < self.range_in:
            self.range_out = None
        self._range_changed()

    def set_out(self) -> None:
        if not self.info:
            return
        self.range_out = self.current
        if self.range_out < self.range_in:
            self.range_in = 0
        self._range_changed()

    def reset_range(self) -> None:
        self.range_in, self.range_out = 0, None
        self._range_changed()

    def _on_in_spin(self, v: int) -> None:
        self.range_in = v
        if self.range_out is not None and self.range_out < v:
            self.range_out = v
        self._range_changed()

    def _on_out_spin(self, v: int) -> None:
        self.range_out = None if v >= self._last_frame() else v
        if v < self.range_in:
            self.range_in = v
        self._range_changed()

    def _range_changed(self) -> None:
        self._sync_range_widgets()
        self._sync_preview()
        self._schedule_assessment()

    def _sync_range_widgets(self) -> None:
        ins = self.inspector
        out = self.range_out if self.range_out is not None else self._last_frame()
        for sp, v in ((ins.in_spin, self.range_in), (ins.out_spin, out)):
            sp.blockSignals(True)
            sp.setValue(v)
            sp.blockSignals(False)
        self.timeline.set_range(self.range_in, self.range_out)
        if not self.info:
            ins.set_range_text("Whole video", "", False)
            return
        n = out - self.range_in + 1
        whole = self.range_in == 0 and self.range_out is None
        if whole:
            ins.set_range_text("Whole video", f"All {n:,} frames will be restored.", False)
        else:
            ins.set_range_text(f"{n:,} frames", f"{format_duration(n / self.info.fps)} will be restored; "
                               "other frames are copied unchanged.", True)

    # ================================================================ engine & preview
    def _rebuild_engine(self) -> None:
        s = self.settings
        previous = self.preview_engine
        try:
            self.preview_engine = create_engine(s.engine, s.opencv_radius, s.lama_model_path, s.lama_max_side,
                                                s.lama_threads)
        except ValueError:
            s.engine = FALLBACK_ENGINE
            self.preview_engine = create_engine(s.engine, s.opencv_radius)
        if previous is not None and previous.slow and not self.preview_engine.slow:
            release_cached_models()  # give LaMa's memory back when it is no longer selected
        is_lama = self.preview_engine.slow
        ins = self.inspector
        ins.engine.blockSignals(True)
        ins.engine.set_value(s.engine)
        ins.engine.blockSignals(False)
        ins.radius.setVisible(not is_lama)
        ins.lama_box.setVisible(is_lama)
        ok, reason = self.preview_engine.availability()
        self._engine_ok, self._engine_reason = ok, reason
        if torch_installed():
            ins.engine.set_badge("lama", "AI · ready" if ok else "AI · setup", "accent" if ok else "warning")
        else:
            ins.engine.set_badge("lama", "AI · not installed", "neutral")
        if is_lama:
            st = ins.lama_status
            if ok:
                st.setText("Model ready. Runs on the CPU: expect about 0.5-3 s per frame. "
                           "The first preview loads the model.")
                st.setStyleSheet("")
            else:
                extra = "" if not s.ai_fallback_to_opencv else " OpenCV can be used instead."
                st.setText(reason + extra)
                st.setStyleSheet(f"color: {C.WARNING};")
            ins.lama_download_btn.setVisible(torch_installed() and not ok)
            ins.lama_choose_btn.setVisible(torch_installed())
            ins.lama_side.setVisible(torch_installed())
        self.status.set_engine(self.preview_engine.display_name + ("" if ok else " · unavailable"), ok)
        self._sync_preview()
        self._schedule_assessment()
        self._update_state()

    def _on_engine_changed(self, key: str) -> None:
        if key and key != self.settings.engine:
            self.settings.engine = key
            self._rebuild_engine()

    def _on_radius(self, v: int) -> None:
        self.settings.opencv_radius = v
        self._rebuild_engine()

    def _on_lama_side(self, v: int) -> None:
        v = max(256, round(v / 64) * 64)
        if v != self.settings.lama_max_side:
            self.settings.lama_max_side = v
            self._rebuild_engine()

    def _sync_preview(self, request: bool = True) -> None:
        """Send current mask/engine/range to the frame server and refresh."""
        wants = self.canvas.view_mode != VIEW_ORIGINAL
        engine_ok = self.preview_engine is not None and self._engine_ok
        process = bool(wants and self._has_mask() and engine_ok)
        mask = self.mask.prepared(self.settings.mask_expand_px) if process else None
        self.server.configure(process, self.preview_engine if process else None, mask,
                              (self.range_in, self.range_out))
        if wants and self._has_mask() and not engine_ok:
            self.canvas.set_busy(f"{self.preview_engine.display_name} unavailable: {self._engine_reason}",
                                 spinning=False)
        else:
            self.canvas.set_busy("")
        if request and self.info:
            self.server.request(self.current)

    # ================================================================ restoration check
    def _schedule_assessment(self) -> None:
        if self.info is None or not self._has_mask():
            self.assess_timer.stop()
            self.inspector.set_assessment(None)
            return
        self.inspector.set_assessment(None, pending=True)
        self.assess_timer.start()

    def _request_assessment(self) -> None:
        if self.info is None or not self._has_mask():
            return
        last = self.range_out if self.range_out is not None else self._last_frame()
        self.server.request_assessment(self.mask.prepared(self.settings.mask_expand_px),
                                       self.settings.engine, self.range_in, last)

    def _on_assessment(self, assessment) -> None:
        if not self._has_mask() or self.assess_timer.isActive():
            return  # stale: the selection changed since this was requested
        self.inspector.set_assessment(assessment)

    # ================================================================ LaMa model
    def download_lama(self) -> None:
        dest = Path(self.settings.lama_model_path) if self.settings.lama_model_path else default_model_path()
        answer = QMessageBox.question(
            self, "Download LaMa model",
            "Download the LaMa inpainting model big-lama.pt (about 200 MB) from "
            "github.com/Sanster/models?\n\n"
            "LaMa is released by Samsung Research under the Apache License 2.0. The file is checked "
            f"against its published MD5 checksum before use.\n\nSaved to:\n{dest}")
        if answer != QMessageBox.Yes:
            return
        dlg = ProgressDialog("Downloading model", "big-lama.pt from github.com/Sanster/models", self)
        th = ModelDownloadThread(dest)
        self._download_thread = th
        ins = self.inspector
        ins.lama_download_btn.set_loading(True, "Downloading...")
        ins.lama_spinner.start()
        dlg.on_cancel(th.cancel)
        th.progressed.connect(dlg.set_download_progress)
        th.progressed.connect(lambda d, t: self.status.set_busy(f"Downloading model  {d / 1e6:.0f} MB", d, t))
        th.succeeded.connect(dlg.finish_download)
        th.failed.connect(dlg.finish_error)
        th.cancelled.connect(dlg.finish_cancelled)
        self._update_state()
        th.start()
        dlg.exec()
        th.wait()
        self._download_thread = None
        ins.lama_download_btn.set_loading(False)
        ins.lama_spinner.stop()
        self.status.set_idle()
        self._rebuild_engine()

    def choose_lama_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select LaMa model", "", "TorchScript model (*.pt *.pth)")
        if path:
            self.settings.lama_model_path = path
            self.settings.save()
            self._rebuild_engine()
            if not self._engine_ok:
                QMessageBox.warning(self, "LaMa model", f"This file cannot be used:\n{self._engine_reason}")

    # ================================================================ export
    def _new_engine(self) -> InpaintEngine:
        s = self.settings
        return create_engine(s.engine, s.opencv_radius, s.lama_model_path, s.lama_max_side, s.lama_threads)

    def _fallback_engine(self) -> InpaintEngine:
        return create_engine(FALLBACK_ENGINE, self.settings.opencv_radius)

    def export_video(self) -> None:
        if not (self.info and self._has_mask()) or self._busy():
            return
        if self.ffmpeg is None:
            QMessageBox.critical(self, "Export", self.ffmpeg_error)
            return
        engine = self._new_engine()
        fallback: InpaintEngine | None = None
        ok, reason = engine.availability()
        if not ok:
            if not (engine.slow and self.settings.ai_fallback_to_opencv):
                QMessageBox.warning(self, "Export", f"{engine.display_name} is not available.\n{reason}")
                return
            alt = self._fallback_engine()
            box = QMessageBox(QMessageBox.Warning, "AI engine unavailable",
                              f"{engine.display_name} cannot run:\n{reason}", parent=self)
            box.setInformativeText(f"Export with {alt.display_name} instead? It is fast but softer on large "
                                   "or detailed areas.")
            use_alt = box.addButton(f"Use {alt.display_name}", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is not use_alt:
                return
            engine = alt
        elif engine.slow and self.settings.ai_fallback_to_opencv:
            fallback = self._fallback_engine()  # used per frame if LaMa fails (e.g. out of memory)
        self.pause()
        out_last = self.range_out if self.range_out is not None else self._last_frame()
        dlg = ExportDialog(self.settings, self.info.path, self.info.has_audio,
                           out_last - self.range_in + 1, self.info.fps, self)
        if dlg.exec() != ExportDialog.Accepted:
            return
        opts = dlg.options()
        output = dlg.output_path()
        s = self.settings
        s.crf, s.encoder_preset, s.audio_mode = opts.crf, opts.preset, opts.audio
        s.last_export_dir = str(output.parent)
        s.container = output.suffix.lstrip(".").lower()
        s.save()

        job = ExportJob(self.info.path, output, self.mask.data.copy(), self.range_in, self.range_out, opts)
        thread = ExportThread(job, engine, self.ffmpeg, s.mask_expand_px, fallback, s.verify_output)
        progress = ProgressDialog("Exporting", f"{self.info.path.name}  ->  {output.name}  ·  "
                                               f"{engine.display_name}", self)
        progress.on_cancel(thread.cancel)
        thread.progressed.connect(progress.set_progress)
        thread.progressed.connect(self._on_export_progress)
        thread.succeeded.connect(progress.finish_export)
        thread.failed.connect(progress.finish_error)
        thread.cancelled.connect(progress.finish_cancelled)
        self._export_thread = thread
        for b in (self.inspector.export_btn, self.header.export_btn):
            b.set_loading(True, "Exporting...")
        self.status.set_busy("Exporting...")
        self._update_state()
        thread.start()
        progress.exec()
        thread.wait()
        self._export_thread = None
        for b in (self.inspector.export_btn, self.header.export_btn):
            b.set_loading(False)
        self.status.set_idle()
        self.status.show_message(progress.title.text() + ": " + progress.stats.text(), 8000)
        self._update_state()

    def _on_export_progress(self, done: int, total: int) -> None:
        pct = int(100 * done / max(1, total))
        self.status.set_busy(f"Exporting  {pct}%  ·  frame {done:,} of {total:,}", done, total)

    def batch_process(self) -> None:
        if not self._has_mask():
            QMessageBox.information(self, "Batch", "Select the area to restore first; the mask is applied to every file.")
            return
        if self.ffmpeg is None:
            QMessageBox.critical(self, "Batch", self.ffmpeg_error)
            return
        self.pause()
        initial = [self.info.path] if self.info else []
        dlg = BatchDialog(self.settings, self.mask.data.copy(), self._new_engine, self.ffmpeg,
                          self.settings.mask_expand_px, initial, self)
        dlg.exec()
        self.settings.save()

    # ================================================================ misc
    def open_settings(self) -> None:
        if SettingsDialog(self.settings, self).exec():
            self._locate_ffmpeg()
            self.status.set_ffmpeg(self.ffmpeg is not None, self.ffmpeg or self.ffmpeg_error)
            self.inspector.lama_side.blockSignals(True)
            self.inspector.lama_side.setValue(self.settings.lama_max_side)
            self.inspector.lama_side.blockSignals(False)
            self._rebuild_engine()

    def about(self) -> None:
        QMessageBox.about(
            self, f"About {__app_name__}",
            f"<h3>{__app_name__} {__version__}</h3>"
            "<p>Video Watermark Restoration Studio.</p>"
            "<p>Restore footage you own or are licensed to edit by removing unwanted overlays "
            "such as your own outdated logo, burned-in timestamps or sensor dust.</p>"
            "<p>Built with PySide6, OpenCV, FFmpeg and optionally LaMa "
            "(Samsung Research, Apache-2.0).</p>"
            f"<p style='color:{C.TEXT_MUTED}'>Logs: {log_dir()}</p>")

    def _restore_geometry(self) -> None:
        qs = QSettings(__app_name__, __app_name__)
        geo = qs.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        self.set_left_panel(qs.value("left_panel", True, type=bool))
        self.set_right_panel(qs.value("right_panel", True, type=bool))
        self._apply_responsive()

    def closeEvent(self, e) -> None:
        if self._busy():
            QMessageBox.information(self, __app_name__, "Wait for the current task to finish or cancel it first.")
            e.ignore()
            return
        self.pause()
        qs = QSettings(__app_name__, __app_name__)
        qs.setValue("geometry", self.saveGeometry())
        qs.setValue("left_panel", self.sidebar.isVisible())
        qs.setValue("right_panel", self.inspector.isVisible())
        self.settings.save()
        self.server.shutdown()
        super().closeEvent(e)

