"""End-to-end UI tests (headless, via pytest-qt)."""

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt

from cleanframe.processing.exporter import ExportJob, ExportOptions
from cleanframe.settings import AppSettings
from cleanframe.ui import icons
from cleanframe.ui.theme import apply_theme
from cleanframe.ui.viewer import TOOL_BRUSH, TOOL_RECT, VIEW_SPLIT
from cleanframe.ui.workers import ExportThread
from cleanframe.engines import create_engine
from tests.conftest import FRAMES, H, OVERLAY, W, background


@pytest.fixture
def window(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication

    from cleanframe.ui.main_window import MainWindow

    apply_theme(QApplication.instance())
    settings = AppSettings()
    settings.save = lambda *a, **k: None  # keep tests from touching disk settings
    win = MainWindow(settings)
    win.resize(1280, 800)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    yield win
    win.close()


def _drag(qtbot, canvas, a, b):
    pa = canvas.image_to_widget(QPointF(*a)).toPoint()
    pb = canvas.image_to_widget(QPointF(*b)).toPoint()
    qtbot.mousePress(canvas, Qt.LeftButton, pos=pa)
    qtbot.mouseMove(canvas, pos=(pa + pb) / 2)
    qtbot.mouseMove(canvas, pos=pb)
    qtbot.mouseRelease(canvas, Qt.LeftButton, pos=pb)


def test_icons_render(qtbot):
    for name in icons.names():
        assert not icons.icon(name).pixmap(24, 24).isNull(), name


def test_initial_state_has_no_dead_controls(window):
    # Without media, every action that needs media is disabled instead of doing nothing.
    assert not window.a_export.isEnabled()
    assert not window.a_play.isEnabled()
    assert not window.inspector.export_btn.isEnabled()
    assert window.a_open.isEnabled()
    assert window.inspector.export_hint.text()


def test_open_select_preview_and_navigate(window, qtbot, video_with_audio):
    assert window.open_video(video_with_audio)
    canvas = window.canvas
    qtbot.waitUntil(canvas.has_frame, timeout=5000)
    assert window.inspector.clip_name.text() == video_with_audio.name
    assert window.a_play.isEnabled() and not window.a_export.isEnabled()

    # Rectangle selection over the synthetic overlay
    window.set_tool(TOOL_RECT)
    x0, y0, x1, y1 = OVERLAY
    _drag(qtbot, canvas, (x0, y0), (x1, y1))
    assert not window.mask.is_empty()
    assert window.a_export.isEnabled() and window.a_undo.isEnabled()

    # Brush adds to the mask
    before = np.count_nonzero(window.mask.data)
    window.set_tool(TOOL_BRUSH)
    _drag(qtbot, canvas, (20, 20), (60, 20))
    assert np.count_nonzero(window.mask.data) > before

    # Undo removes the brush stroke
    window.undo()
    assert np.count_nonzero(window.mask.data) == before

    # Split view produces a real restored preview frame
    window.set_view(VIEW_SPLIT)
    qtbot.waitUntil(lambda: canvas._proc is not None, timeout=5000)
    restored = canvas._proc[y0:y1, x0:x1].astype(int)
    assert np.abs(restored - background(0)[y0:y1, x0:x1].astype(int)).mean() < 20

    # Frame navigation and range
    window.seek(10)
    qtbot.waitUntil(lambda: window.timeline.position == 10)
    window.set_in()
    window.seek(20)
    window.set_out()
    assert (window.range_in, window.range_out) == (10, 20)
    assert window.inspector.in_spin.value() == 10 and window.inspector.out_spin.value() == 20
    window.reset_range()
    assert (window.range_in, window.range_out) == (0, None)


def test_playback_advances_and_stops_at_end(window, qtbot, video_no_audio):
    window.open_video(video_no_audio)
    qtbot.waitUntil(window.canvas.has_frame, timeout=5000)
    window.seek(FRAMES - 8)
    window.toggle_play()
    assert window.playing
    qtbot.waitUntil(lambda: not window.playing, timeout=10000)
    assert window.current == FRAMES - 1


def test_rejects_invalid_file(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"junk" * 64)
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a))
    assert not window.open_video(bad)
    assert shown and window.info is None


def test_export_thread_runs_in_background(qtbot, video_with_audio, overlay_mask, tmp_path):
    out = tmp_path / "ui_export.mp4"
    job = ExportJob(video_with_audio, out, overlay_mask, options=ExportOptions(preset="ultrafast"))
    th = ExportThread(job, create_engine("opencv_telea"), None, 2)
    results = []
    th.succeeded.connect(results.append)
    with qtbot.waitSignal(th.succeeded, timeout=60000):
        th.start()
    th.wait()
    assert out.is_file() and results[0].frames_written == FRAMES


def test_export_thread_cancel(qtbot, video_no_audio, overlay_mask, tmp_path):
    out = tmp_path / "cancelled.mp4"
    th = ExportThread(ExportJob(video_no_audio, out, overlay_mask), create_engine("opencv_telea"), None, 0)
    th.progressed.connect(lambda d, t: th.cancel())
    with qtbot.waitSignal(th.cancelled, timeout=60000):
        th.start()
    th.wait()
    assert not out.exists()


# --- redesigned shell ---------------------------------------------------------------
def test_layout_regions_exist_and_menus_live_in_header(window):
    assert window.menuWidget() is window.header
    titles = [a.text().replace("&", "") for a in window.header.menubar.actions()]
    assert titles == ["File", "Edit", "View", "Playback", "Tools", "Help"]
    for w in (window.sidebar, window.viewer_toolbar, window.canvas, window.timeline_panel,
              window.inspector, window.status):
        assert w.isVisible()
    assert not window.header.export_btn.isEnabled()  # no media yet


def test_responsive_sidebar_and_panel_toggles(window, qtbot):
    window.resize(1500, 900)
    qtbot.waitUntil(lambda: not window.sidebar.compact)
    window.resize(1100, 800)
    qtbot.waitUntil(lambda: window.sidebar.compact)
    from cleanframe.ui.theme import S

    assert window.sidebar.width() == S.SIDEBAR_COMPACT_W
    window.toggle_right_panel()
    assert not window.inspector.isVisible() and not window.header.right_toggle.isChecked()
    window.toggle_right_panel()
    assert window.inspector.isVisible() and window.a_right_panel.isChecked()


def test_button_loading_state_restores_enabled_state(qtbot):
    from cleanframe.ui.widgets import Button

    b = Button("Export", "export", variant="primary")
    qtbot.addWidget(b)
    b.set_loading(True, "Exporting...")
    assert b.loading and not b.isEnabled() and b.text() == "Exporting..."
    b.setEnabled(True)  # state changes during loading are deferred
    assert not b.isEnabled()
    b.set_loading(False)
    assert not b.loading and b.isEnabled() and b.text() == "Export"


def test_engine_picker_switches_engine_and_lama_reports_status(window, tmp_path):
    window.settings.lama_model_path = str(tmp_path / "missing.pt")
    window.inspector.engine.cards["lama"].click()
    assert window.settings.engine == "lama"
    assert window.inspector.lama_box.isVisibleTo(window.inspector)
    assert not window.inspector.radius.isVisibleTo(window.inspector)
    assert window.inspector.lama_status.text()
    window.inspector.engine.cards["opencv_ns"].click()
    assert window.settings.engine == "opencv_ns" and window.preview_engine.id == "opencv_ns"


def test_restoration_check_runs_after_selection(window, qtbot, video_no_audio):
    window.open_video(video_no_audio)
    qtbot.waitUntil(window.canvas.has_frame, timeout=5000)
    # The window may be in compact mode (panel hidden), so check the widgets' own state.
    assert not window.sidebar.card.isHidden() and window.sidebar.drop_zone.isHidden()
    window.set_tool(TOOL_RECT)
    x0, y0, x1, y1 = OVERLAY
    _drag(qtbot, window.canvas, (x0, y0), (x1, y1))
    qtbot.waitUntil(lambda: window.inspector.verdict.text() not in ("Checking...", "No selection"),
                    timeout=5000)
    assert window.inspector.check_box.count() >= 1
    assert window.header.export_btn.isEnabled()
