"""Window chrome: the application header and the status bar."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenuBar, QProgressBar, QSizePolicy, QVBoxLayout, QWidget

from cleanframe.ui import icons
from cleanframe.ui.theme import C, S
from cleanframe.ui.widgets import Button, IconButton, Pill, Spinner, StatusDot, divider, label


class AppHeader(QWidget):
    """Top bar: brand, menus, document title, panel toggles and primary actions."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AppHeader")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(S.HEADER_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(S.MD, 0, S.MD, 0)
        lay.setSpacing(S.SM)

        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(26))
        logo.setFixedSize(26, 26)
        lay.addWidget(logo)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.setContentsMargins(0, 0, 0, 0)
        brand.addStretch(1)
        brand.addWidget(label("CleanFrame", "Brand"))
        self.tagline = label("Restoration Studio", "BrandTag")
        brand.addWidget(self.tagline)
        brand.addStretch(1)
        lay.addLayout(brand)
        lay.addSpacing(S.MD)
        sep = divider(vertical=True)
        sep.setFixedHeight(20)
        lay.addWidget(sep)
        lay.addSpacing(S.XS)

        self.menubar = QMenuBar()
        self.menubar.setNativeMenuBar(False)
        self.menubar.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        lay.addWidget(self.menubar, 0, Qt.AlignVCenter)

        lay.addStretch(1)
        self.doc_title = label("No video", "DocTitle")
        self.doc_title.setAlignment(Qt.AlignCenter)
        self.doc_title.setMinimumWidth(0)
        self.doc_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.doc_title, 2)
        lay.addStretch(1)

        self.left_toggle = IconButton("panel_left", "Show / hide media panel (Ctrl+Shift+L)", checkable=True)
        self.right_toggle = IconButton("panel_right", "Show / hide processing panel (Ctrl+Shift+R)", checkable=True)
        self.settings_btn = IconButton("settings", "Settings (Ctrl+,)")
        self.help_btn = IconButton("keyboard", "Keyboard shortcuts (F1)")
        for b in (self.left_toggle, self.right_toggle, self.settings_btn, self.help_btn):
            lay.addWidget(b)
        lay.addSpacing(S.XS)
        sep2 = divider(vertical=True)
        sep2.setFixedHeight(20)
        lay.addWidget(sep2)
        lay.addSpacing(S.XS)
        self.import_btn = Button("Import", "import", tooltip="Import a video (Ctrl+O)")
        self.export_btn = Button("Export", "export", variant="primary", tooltip="Render the restored video (Ctrl+E)")
        lay.addWidget(self.import_btn)
        lay.addWidget(self.export_btn)

    def set_document(self, text: str) -> None:
        self.doc_title.setText(text)
        self.doc_title.setToolTip(text)

    def set_compact(self, compact: bool) -> None:
        self.tagline.setVisible(not compact)
        self.doc_title.setVisible(not compact)


class AppStatusBar(QWidget):
    """Bottom bar: processing state, progress, cursor, engine and FFmpeg health."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("AppStatus")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(S.STATUS_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(S.MD, 0, S.MD, 0)
        lay.setSpacing(S.SM)

        self.state_dot = StatusDot(C.SUCCESS)
        self.spinner = Spinner(12)
        self.state = QLabel("Ready")
        self.progress = QProgressBar()
        self.progress.setFixedWidth(140)
        self.progress.setFixedHeight(4)
        self.progress.setTextVisible(False)
        self.progress.hide()
        lay.addWidget(self.state_dot)
        lay.addWidget(self.spinner)
        lay.addWidget(self.state)
        lay.addWidget(self.progress)
        lay.addStretch(1)

        self.cursor = QLabel("")
        self.cursor.setObjectName("MonoMuted")
        lay.addWidget(self.cursor)
        lay.addWidget(self._sep())
        self.engine = Pill("Engine", "neutral")
        lay.addWidget(self.engine)
        lay.addWidget(self._sep())
        self.ffmpeg_dot = StatusDot(C.TEXT_FAINT)
        self.ffmpeg = QLabel("FFmpeg")
        lay.addWidget(self.ffmpeg_dot)
        lay.addWidget(self.ffmpeg)

        self._idle_text = "Ready"
        self._idle_tone = C.SUCCESS
        self._busy = False
        self._msg_timer = QTimer(self)
        self._msg_timer.setSingleShot(True)
        self._msg_timer.timeout.connect(self._restore)

    @staticmethod
    def _sep() -> QWidget:
        d = divider(vertical=True)
        d.setFixedHeight(14)
        return d

    # state ---------------------------------------------------------------
    def set_idle(self, text: str = "Ready", tone: str = C.SUCCESS) -> None:
        self._busy = False
        self._idle_text, self._idle_tone = text, tone
        self.spinner.stop()
        self.progress.hide()
        self.state_dot.show()
        self._restore()

    def set_busy(self, text: str, done: int | None = None, total: int | None = None) -> None:
        self._busy = True
        self._msg_timer.stop()
        self.state_dot.hide()
        if not self.spinner.running:
            self.spinner.start()
        self.state.setText(text)
        if done is not None and total:
            self.progress.setRange(0, total)
            self.progress.setValue(min(done, total))
            self.progress.show()
        else:
            self.progress.hide()

    def show_message(self, text: str, ms: int = 5000, tone: str | None = None) -> None:
        if self._busy:
            return
        self.state.setText(text)
        if tone:
            self.state_dot.set_color(tone)
        self._msg_timer.start(ms)

    def currentMessage(self) -> str:  # noqa: N802 (mirrors QStatusBar)
        return self.state.text()

    def _restore(self) -> None:
        if self._busy:
            return
        self.state.setText(self._idle_text)
        self.state_dot.set_color(self._idle_tone)

    # indicators ------------------------------------------------------------
    def set_cursor(self, text: str) -> None:
        self.cursor.setText(text)

    def set_engine(self, text: str, ok: bool) -> None:
        self.engine.set(text, "accent" if ok else "warning")

    def set_ffmpeg(self, ok: bool, tooltip: str) -> None:
        self.ffmpeg_dot.set_color(C.SUCCESS if ok else C.DANGER)
        self.ffmpeg.setText("FFmpeg ready" if ok else "FFmpeg missing")
        self.ffmpeg.setStyleSheet("" if ok else f"color: {C.DANGER};")
        self.ffmpeg.setToolTip(tooltip)
        self.ffmpeg_dot.setToolTip(tooltip)
