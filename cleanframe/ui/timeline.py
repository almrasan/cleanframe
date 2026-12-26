"""Bottom panel: transport controls and the timeline ruler with playhead and processing range."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QSpinBox, QVBoxLayout, QWidget

from cleanframe.core.timecode import frame_to_timecode
from cleanframe.ui.theme import C, FONT_FAMILIES, S
from cleanframe.ui.widgets import IconButton, label


def _font(size: int, weight=QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


class Timeline(QWidget):
    seekRequested = Signal(int)
    MARGIN = 16
    RULER_H = 22

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.frame_count = 0
        self.fps = 25.0
        self.position = 0
        self.range_in = 0
        self.range_out: int | None = None
        self._hover_x: float | None = None
        self.setToolTip("Click or drag to scrub. I / O set the processing range.")

    def set_media(self, frame_count: int, fps: float) -> None:
        self.frame_count, self.fps = max(0, frame_count), fps
        self.position, self.range_in, self.range_out = 0, 0, None
        self.update()

    def set_position(self, frame: int) -> None:
        self.position = frame
        self.update()

    def set_range(self, start: int, end: int | None) -> None:
        self.range_in, self.range_out = start, end
        self.update()

    # geometry
    def _track(self) -> QRectF:
        return QRectF(self.MARGIN, 0, max(1, self.width() - 2 * self.MARGIN), self.height())

    def frame_to_x(self, frame: float) -> float:
        t = self._track()
        n = max(1, self.frame_count - 1)
        return t.left() + t.width() * (frame / n)

    def x_to_frame(self, x: float) -> int:
        t = self._track()
        n = max(1, self.frame_count - 1)
        return int(round(min(max((x - t.left()) / t.width(), 0.0), 1.0) * n))

    def _tick_step(self) -> tuple[int, int]:
        px_per_frame = self._track().width() / max(1, self.frame_count - 1)
        fps = max(1, round(self.fps))
        candidates = [1, 2, 5, 10, fps, 2 * fps, 5 * fps, 10 * fps, 30 * fps, 60 * fps,
                      120 * fps, 300 * fps, 600 * fps, 1800 * fps, 3600 * fps]
        major = next((c for c in candidates if c * px_per_frame >= 96), candidates[-1])
        minor = max(1, major // 5) if (major // 5) * px_per_frame >= 7 else major
        return major, minor

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C.SURFACE))
        track = QRectF(self.MARGIN, self.RULER_H + 8, self._track().width(), self.height() - self.RULER_H - 18)

        if self.frame_count <= 0:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C.SURFACE_2))
            p.drawRoundedRect(track, 4, 4)
            p.setPen(QColor(C.TEXT_FAINT))
            p.setFont(_font(11))
            p.drawText(track, Qt.AlignCenter, "Import a video to see its timeline")
            return

        # ticks
        major, minor = self._tick_step()
        p.setFont(_font(10))
        for f in range(0, self.frame_count, minor):
            x = self.frame_to_x(f)
            is_major = f % major == 0
            p.setPen(QColor(C.TEXT_FAINT if is_major else C.BORDER_STRONG))
            p.drawLine(QPointF(x, self.RULER_H - (8 if is_major else 4)), QPointF(x, self.RULER_H))
            if is_major:
                p.setPen(QColor(C.TEXT_FAINT))
                p.drawText(QPointF(x + 4, 12), frame_to_timecode(f, self.fps))

        # clip bar
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C.SURFACE_3))
        p.drawRoundedRect(track, 4, 4)

        # processing range
        r_out = self.range_out if self.range_out is not None else self.frame_count - 1
        x0, x1 = self.frame_to_x(self.range_in), self.frame_to_x(r_out)
        band = QRectF(x0, track.top(), max(3.0, x1 - x0), track.height())
        fill = QColor(C.ACCENT)
        fill.setAlpha(64)
        p.setBrush(fill)
        p.drawRoundedRect(band, 4, 4)
        partial = self.range_in > 0 or self.range_out is not None
        if partial:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C.ACCENT))
            for x in ((x0,) if self.range_in > 0 else ()) + ((x1,) if self.range_out is not None else ()):
                p.drawRoundedRect(QRectF(x - 1.5, track.top() - 2, 3, track.height() + 4), 1.5, 1.5)

        # hover guide
        if self._hover_x is not None:
            p.setPen(QPen(QColor(255, 255, 255, 40), 1))
            p.drawLine(QPointF(self._hover_x, self.RULER_H), QPointF(self._hover_x, self.height()))

        # playhead
        x = self.frame_to_x(self.position)
        p.setPen(QPen(QColor("#FFFFFF"), 1.5))
        p.drawLine(QPointF(x, 6), QPointF(x, self.height() - 4))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawPolygon(QPolygonF([QPointF(x - 5, 3), QPointF(x + 5, 3), QPointF(x + 5, 9),
                                 QPointF(x, 14), QPointF(x - 5, 9)]))

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and self.frame_count > 0:
            self.seekRequested.emit(self.x_to_frame(e.position().x()))

    def mouseMoveEvent(self, e) -> None:
        self._hover_x = e.position().x() if self.frame_count else None
        if e.buttons() & Qt.LeftButton and self.frame_count > 0:
            self.seekRequested.emit(self.x_to_frame(e.position().x()))
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hover_x = None
        self.update()


class TimelinePanel(QWidget):
    """Transport row above the timeline."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("TimelinePanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, S.SM, 0, S.XS)
        outer.setSpacing(S.XS)

        row = QHBoxLayout()
        row.setContentsMargins(S.LG, 0, S.LG, 0)
        row.setSpacing(S.SM)
        left = QHBoxLayout()
        left.setSpacing(S.SM)
        self.tc_label = QLabel("00:00:00:00")
        self.tc_label.setObjectName("Timecode")
        self.tc_label.setToolTip("Current timecode")
        self.tc_total = label("/ 00:00:00:00", "MonoMuted")
        self.frame_spin = QSpinBox()
        self.frame_spin.setObjectName("Compact")
        self.frame_spin.setRange(0, 0)
        self.frame_spin.setKeyboardTracking(False)
        self.frame_spin.setFixedWidth(92)
        self.frame_spin.setPrefix("Frame ")
        self.frame_spin.setToolTip("Go to frame")
        left.addWidget(self.tc_label)
        left.addWidget(self.tc_total)
        left.addSpacing(S.SM)
        left.addWidget(self.frame_spin)
        left_w = QWidget()
        left_w.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)

        center = QHBoxLayout()
        center.setSpacing(S.XS)
        self.btn_start = IconButton("to_start", "First frame (Home)", variant="transport")
        self.btn_back = IconButton("step_back", "Previous frame (Left)", variant="transport")
        self.btn_play = IconButton("play", "Play / pause (Space)", size=34, icon_size=18, variant="play")
        self.btn_play.setCheckable(True)
        self.btn_fwd = IconButton("step_fwd", "Next frame (Right)", variant="transport")
        self.btn_end = IconButton("to_end", "Last frame (End)", variant="transport")
        for b in (self.btn_start, self.btn_back, self.btn_play, self.btn_fwd, self.btn_end):
            center.addWidget(b)

        right = QHBoxLayout()
        right.setSpacing(S.XS)
        self.btn_in = IconButton("mark_in", "Set range in at the current frame (I)")
        self.btn_out = IconButton("mark_out", "Set range out at the current frame (O)")
        self.btn_clear_range = IconButton("range", "Restore the whole video (Alt+X)")
        right.addStretch(1)
        for b in (self.btn_in, self.btn_out, self.btn_clear_range):
            right.addWidget(b)
        right_w = QWidget()
        right_w.setLayout(right)
        right.setContentsMargins(0, 0, 0, 0)

        # Equal side columns keep the transport exactly centred.
        row.addWidget(left_w, 1)
        row.addLayout(center)
        row.addWidget(right_w, 1)
        outer.addLayout(row)
        self.timeline = Timeline()
        outer.addWidget(self.timeline)

    def set_playing(self, playing: bool) -> None:
        self.btn_play.set_icon_name("pause" if playing else "play")
        self.btn_play.setChecked(playing)

    def set_enabled(self, enabled: bool) -> None:
        for w in (self.btn_start, self.btn_back, self.btn_play, self.btn_fwd, self.btn_end, self.frame_spin,
                  self.btn_in, self.btn_out, self.btn_clear_range):
            w.setEnabled(enabled)

