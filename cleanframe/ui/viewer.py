"""Video viewer with zoom/pan, mask editing tools and before/after comparison."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QWidget

from cleanframe.core.mask import MaskModel
from cleanframe.ui import icons
from cleanframe.ui.theme import C, FONT_FAMILIES, S

TOOL_RECT, TOOL_BRUSH, TOOL_ERASER, TOOL_PAN = "rect", "brush", "eraser", "pan"
VIEW_ORIGINAL, VIEW_RESULT, VIEW_SPLIT = "original", "result", "split"

_OVERLAY_TABLE = [0] + [QColor(93, 95, 239, 125).rgba()] * 255

TOOL_HINTS = {
    TOOL_RECT: "Rectangle  ·  drag to add, Alt+drag to remove",
    TOOL_BRUSH: "Brush  ·  paint to add, Alt to erase, [ ] size",
    TOOL_ERASER: "Eraser  ·  paint to remove from the selection",
    TOOL_PAN: "Pan  ·  drag to move the view, wheel to zoom",
}


def _font(px: int, weight=QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def bgr_to_qimage(arr: np.ndarray) -> QImage:
    """Wrap a BGR uint8 array without copying (caller keeps ``arr`` alive)."""
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, arr.strides[0], QImage.Format_BGR888)


class ViewerCanvas(QWidget):
    maskEdited = Signal()
    fileDropped = Signal(str)
    zoomChanged = Signal(float)
    cursorMoved = Signal(int, int)  # image coords, -1 when outside

    MIN_ZOOM, MAX_ZOOM = 0.05, 16.0

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(320, 200)
        self._orig: np.ndarray | None = None
        self._proc: np.ndarray | None = None
        self._mask: MaskModel | None = None
        self.view_mode = VIEW_ORIGINAL
        self.split = 0.5
        self.tool = TOOL_RECT
        self.brush_radius = 18
        self.show_overlay = True
        self.busy_text = ""
        self._fit = True
        self._zoom = 1.0
        self._pan = QPointF(0, 0)
        self._drag: str | None = None
        self._drag_erase = False
        self._press_widget = QPointF()
        self._press_img = QPointF()
        self._cur_img = QPointF()
        self._last_img = QPointF()
        self._mouse: QPointF | None = None
        self._pan_origin = QPointF()
        self._drop_hover = False
        self._spin_angle = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(60)
        self._spin_timer.timeout.connect(self._spin)

    # ------------------------------------------------------------ state
    def set_frame(self, original: np.ndarray | None, processed: np.ndarray | None) -> None:
        self._orig = np.ascontiguousarray(original) if original is not None else None
        self._proc = np.ascontiguousarray(processed) if processed is not None else None
        self.update()

    def has_frame(self) -> bool:
        return self._orig is not None

    def set_mask(self, mask: MaskModel | None) -> None:
        self._mask = mask
        self.update()

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self._update_cursor()
        self.update()

    def set_view_mode(self, mode: str) -> None:
        self.view_mode = mode
        self.update()

    def set_busy(self, text: str, spinning: bool | None = None) -> None:
        """Show a status chip; ``spinning`` (default: when text is set) adds an activity arc."""
        spin = bool(text) if spinning is None else spinning
        if spin and not self._spin_timer.isActive():
            self._spin_timer.start()
        elif not spin:
            self._spin_timer.stop()
        if text != self.busy_text:
            self.busy_text = text
            self.update()

    def _spin(self) -> None:
        self._spin_angle = (self._spin_angle + 30) % 360
        self.update()

    def clear(self) -> None:
        self._orig = self._proc = None
        self._mask = None
        self.fit_to_view()

    # ------------------------------------------------------------ geometry
    def _img_size(self) -> tuple[int, int]:
        if self._orig is None:
            return 0, 0
        return self._orig.shape[1], self._orig.shape[0]

    def scale(self) -> float:
        iw, ih = self._img_size()
        if not iw:
            return 1.0
        if self._fit:
            margin = 24
            return max(0.01, min((self.width() - margin) / iw, (self.height() - margin) / ih))
        return self._zoom

    def image_rect(self) -> QRectF:
        iw, ih = self._img_size()
        s = self.scale()
        w, h = iw * s, ih * s
        cx = self.width() / 2 + (0 if self._fit else self._pan.x())
        cy = self.height() / 2 + (0 if self._fit else self._pan.y())
        return QRectF(cx - w / 2, cy - h / 2, w, h)

    def widget_to_image(self, pos: QPointF) -> QPointF:
        r = self.image_rect()
        s = self.scale()
        return QPointF((pos.x() - r.left()) / s, (pos.y() - r.top()) / s)

    def image_to_widget(self, pt: QPointF) -> QPointF:
        r = self.image_rect()
        s = self.scale()
        return QPointF(r.left() + pt.x() * s, r.top() + pt.y() * s)

    def fit_to_view(self) -> None:
        self._fit = True
        self._pan = QPointF(0, 0)
        self.zoomChanged.emit(self.scale())
        self.update()

    def zoom_to(self, zoom: float, anchor: QPointF | None = None) -> None:
        if self._orig is None:
            return
        anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        img_pt = self.widget_to_image(anchor)
        if self._fit:
            self._fit = False
        zoom = min(self.MAX_ZOOM, max(self.MIN_ZOOM, zoom))
        self._zoom = zoom
        iw, ih = self._img_size()
        # keep img_pt under the anchor
        self._pan = QPointF(
            anchor.x() - self.width() / 2 - (img_pt.x() - iw / 2) * zoom,
            anchor.y() - self.height() / 2 - (img_pt.y() - ih / 2) * zoom,
        )
        self.zoomChanged.emit(zoom)
        self.update()

    def zoom_by(self, factor: float) -> None:
        self.zoom_to(self.scale() * factor)

    def _clamp_img(self, pt: QPointF) -> QPointF:
        iw, ih = self._img_size()
        return QPointF(min(max(pt.x(), 0), iw), min(max(pt.y(), 0), ih))

    def _split_x(self) -> float:
        r = self.image_rect()
        return r.left() + r.width() * self.split

    # ------------------------------------------------------------ painting
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C.VIEWER))
        if self._orig is None:
            self._paint_empty(p)
            return
        target = self.image_rect()
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.scale() < 2.0)
        orig_img = bgr_to_qimage(self._orig)
        proc_img = bgr_to_qimage(self._proc) if self._proc is not None else None
        mode = self.view_mode

        if mode == VIEW_RESULT and proc_img is not None:
            p.drawImage(target, proc_img)
        else:
            p.drawImage(target, orig_img)
            if self.show_overlay and mode != VIEW_RESULT:
                self._paint_overlay(p, target, clip_right=None)

        if mode == VIEW_SPLIT and proc_img is not None:
            sx = self._split_x()
            p.save()
            p.setClipRect(QRectF(sx, target.top(), target.right() - sx, target.height()))
            p.drawImage(target, proc_img)
            p.restore()
            self._paint_split_handle(p, target, sx)

        # frame border
        p.setPen(QPen(QColor(255, 255, 255, 18), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(target.adjusted(-0.5, -0.5, 0.5, 0.5))

        if self._drag == "rect":
            a = self.image_to_widget(self._press_img)
            b = self.image_to_widget(self._cur_img)
            rr = QRectF(a, b).normalized()
            color = QColor(C.DANGER if self._drag_erase else C.ACCENT_HOVER)
            fill = QColor(color)
            fill.setAlpha(50)
            p.fillRect(rr, fill)
            pen = QPen(color, 1.5, Qt.DashLine)
            p.setPen(pen)
            p.drawRect(rr)
            self._chip(p, f"{int(abs(self._cur_img.x() - self._press_img.x()))} x "
                          f"{int(abs(self._cur_img.y() - self._press_img.y()))}",
                       QPointF(rr.right() + 8, rr.bottom() + 4), align_left=True)

        if self.tool in (TOOL_BRUSH, TOOL_ERASER) and self._mouse is not None and self._drag != "pan":
            r = self.brush_radius * self.scale()
            color = QColor(C.DANGER if self.tool == TOOL_ERASER else "#ffffff")
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(0, 0, 0, 160), 3))
            p.drawEllipse(self._mouse, r, r)
            p.setPen(QPen(color, 1.5))
            p.drawEllipse(self._mouse, r, r)

        spinning = self._spin_timer.isActive()
        if mode != VIEW_ORIGINAL and proc_img is None:
            msg = self.busy_text or "Draw a selection to preview the restored result"
            self._chip(p, msg, QPointF(self.width() / 2, self.height() - 30), spinner=spinning)
        elif self.busy_text:
            self._chip(p, self.busy_text, QPointF(self.width() / 2, self.height() - 30), spinner=spinning)
        if self._drop_hover:
            self._paint_drop_hint(p)

    def _paint_overlay(self, p: QPainter, target: QRectF, clip_right) -> None:
        if self._mask is None:
            return
        data = self._mask.data
        if not data.any():
            return
        img = QImage(data.data, data.shape[1], data.shape[0], data.strides[0], QImage.Format_Indexed8)
        img.setColorTable(_OVERLAY_TABLE)
        p.drawImage(target, img)

    def _paint_split_handle(self, p: QPainter, target: QRectF, sx: float) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#ffffff"), 1.5))
        p.drawLine(QPointF(sx, target.top()), QPointF(sx, target.bottom()))
        cy = target.center().y()
        p.setBrush(QColor(C.ACCENT))
        p.setPen(QPen(QColor("#ffffff"), 1.5))
        p.drawEllipse(QPointF(sx, cy), 12, 12)
        path = QPainterPath()
        path.moveTo(sx - 3, cy - 4); path.lineTo(sx - 7, cy); path.lineTo(sx - 3, cy + 4)
        path.moveTo(sx + 3, cy - 4); path.lineTo(sx + 7, cy); path.lineTo(sx + 3, cy + 4)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        self._chip(p, "ORIGINAL", QPointF(max(target.left(), 0) + 50, max(target.top(), 0) + 20))
        self._chip(p, "RESTORED", QPointF(min(target.right(), self.width()) - 50, max(target.top(), 0) + 20))

    def _chip(self, p: QPainter, text: str, center: QPointF, align_left: bool = False,
              spinner: bool = False) -> None:
        p.setFont(_font(11, QFont.DemiBold))
        fm = p.fontMetrics()
        pad = 22 if spinner else 0
        w, h = fm.horizontalAdvance(text) + 20 + pad, fm.height() + 10
        x = center.x() if align_left else center.x() - w / 2
        rect = QRectF(x, center.y() - h / 2, w, h)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.setBrush(QColor(17, 18, 20, 225))
        p.drawRoundedRect(rect, h / 2, h / 2)
        if spinner:
            arc = QRectF(rect.left() + 11, rect.center().y() - 6, 12, 12)
            track = QColor(C.ACCENT)
            track.setAlpha(60)
            p.setPen(QPen(track, 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(arc)
            p.setPen(QPen(QColor(C.ACCENT_HOVER), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc, -self._spin_angle * 16, 100 * 16)
        p.setPen(QColor(C.TEXT))
        p.drawText(rect.adjusted(pad, 0, 0, 0), Qt.AlignCenter, text)

    def _paint_empty(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(0, 0, min(420, self.width() - 40), 200)
        box.moveCenter(QPointF(self.width() / 2, self.height() / 2))
        border = QColor(C.ACCENT) if self._drop_hover else QColor(C.BORDER_STRONG)
        p.setPen(QPen(border, 1.25, Qt.DashLine))
        fill = QColor(C.ACCENT)
        fill.setAlpha(28 if self._drop_hover else 0)
        p.setBrush(fill)
        p.drawRoundedRect(box, 12, 12)
        ic = icons.solid("film", C.TEXT_FAINT if not self._drop_hover else C.ACCENT_HOVER).pixmap(36, 36)
        p.drawPixmap(QPointF(box.center().x() - 18, box.top() + 34), ic)
        p.setFont(_font(16, QFont.DemiBold))
        p.setPen(QColor(C.TEXT))
        p.drawText(QRectF(box.left(), box.top() + 84, box.width(), 26), Qt.AlignCenter,
                   "Drop to import" if self._drop_hover else "Import a video to begin")
        p.setFont(_font(12))
        p.setPen(QColor(C.TEXT_MUTED))
        p.drawText(QRectF(box.left() + 16, box.top() + 116, box.width() - 32, 60),
                   Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                   "Drop a file here or press Ctrl+O\nMP4  ·  MOV  ·  MKV  ·  AVI  ·  WEBM  ·  and more")

    def _paint_drop_hint(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(C.ACCENT), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(4, 4, -4, -4), 8, 8)
        self._chip(p, "Drop to import", QPointF(self.width() / 2, 36))

    # ------------------------------------------------------------ input
    def _near_split(self, pos: QPointF) -> bool:
        if self.view_mode != VIEW_SPLIT or self._proc is None:
            return False
        r = self.image_rect()
        return abs(pos.x() - self._split_x()) <= 8 and r.top() <= pos.y() <= r.bottom()

    def mousePressEvent(self, e) -> None:
        if self._orig is None:
            return
        pos = e.position()
        self._press_widget = pos
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self.tool == TOOL_PAN):
            self._start_pan(pos)
            return
        if e.button() != Qt.LeftButton:
            return
        if self._near_split(pos):
            self._drag = "split"
            return
        if self._mask is None or self.view_mode == VIEW_RESULT:
            return
        img = self._clamp_img(self.widget_to_image(pos))
        self._drag_erase = bool(e.modifiers() & Qt.AltModifier)
        if self.tool == TOOL_RECT:
            self._drag = "rect"
            self._press_img = self._cur_img = img
        elif self.tool in (TOOL_BRUSH, TOOL_ERASER):
            self._drag = "brush"
            self._mask.begin_edit()
            erase = self.tool == TOOL_ERASER or self._drag_erase
            self._mask.brush((img.x(), img.y()), (img.x(), img.y()), self.brush_radius, erase)
            self._last_img = img
        self.update()

    def _start_pan(self, pos: QPointF) -> None:
        if self._fit:
            self._zoom = self.scale()
            self._fit = False
        self._drag = "pan"
        self._pan_origin = QPointF(self._pan)
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position()
        self._mouse = pos
        if self._orig is not None:
            img = self.widget_to_image(pos)
            iw, ih = self._img_size()
            if 0 <= img.x() < iw and 0 <= img.y() < ih:
                self.cursorMoved.emit(int(img.x()), int(img.y()))
            else:
                self.cursorMoved.emit(-1, -1)
        if self._drag == "pan":
            self._pan = self._pan_origin + (pos - self._press_widget)
        elif self._drag == "split":
            r = self.image_rect()
            if r.width() > 0:
                self.split = min(1.0, max(0.0, (pos.x() - r.left()) / r.width()))
        elif self._drag == "rect":
            self._cur_img = self._clamp_img(self.widget_to_image(pos))
        elif self._drag == "brush" and self._mask is not None:
            img = self._clamp_img(self.widget_to_image(pos))
            erase = self.tool == TOOL_ERASER or self._drag_erase
            self._mask.brush((self._last_img.x(), self._last_img.y()), (img.x(), img.y()), self.brush_radius, erase)
            self._last_img = img
        self._update_cursor(pos)
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        drag, self._drag = self._drag, None
        if drag == "rect" and self._mask is not None:
            a, b = self._press_img, self._cur_img
            if abs(a.x() - b.x()) >= 2 and abs(a.y() - b.y()) >= 2:
                self._mask.begin_edit()
                self._mask.add_rect(a.x(), a.y(), b.x(), b.y(), erase=self._drag_erase)
                self.maskEdited.emit()
        elif drag == "brush":
            self.maskEdited.emit()
        elif drag == "pan":
            self.zoomChanged.emit(self.scale())
        self._update_cursor(e.position())
        self.update()

    def leaveEvent(self, _e) -> None:
        self._mouse = None
        self.cursorMoved.emit(-1, -1)
        self.update()

    def wheelEvent(self, e) -> None:
        if self._orig is None:
            return
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.zoom_to(self.scale() * (1.15 ** steps), e.position())

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self._fit:
            self.zoomChanged.emit(self.scale())

    def _update_cursor(self, pos: QPointF | None = None) -> None:
        if self._drag == "pan":
            return
        if pos is not None and self._near_split(pos):
            self.setCursor(Qt.SplitHCursor)
        elif self.tool == TOOL_PAN:
            self.setCursor(Qt.OpenHandCursor)
        elif self.tool in (TOOL_BRUSH, TOOL_ERASER):
            self.setCursor(Qt.BlankCursor if self._orig is not None else Qt.ArrowCursor)
        else:
            self.setCursor(Qt.CrossCursor)

    # ------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._drop_hover = True
            self.update()

    def dragLeaveEvent(self, _e) -> None:
        self._drop_hover = False
        self.update()

    def dropEvent(self, e) -> None:
        self._drop_hover = False
        self.update()
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.fileDropped.emit(url.toLocalFile())
                break


class ViewerToolbar(QWidget):
    """Strip above the preview: compare mode, tool hint, overlay and zoom controls."""

    def __init__(self, parent=None) -> None:
        from cleanframe.ui.widgets import IconButton, Segmented, label

        super().__init__(parent)
        self.setObjectName("ViewerToolbar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(44)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(S.MD, 0, S.MD, 0)
        lay.setSpacing(S.SM)
        self.view_seg = Segmented([
            (VIEW_ORIGINAL, "Original", "Show the source frame (1)"),
            (VIEW_RESULT, "Restored", "Preview the restored frame (2)"),
            (VIEW_SPLIT, "Split", "Before / after with a draggable divider (3)"),
        ])
        self.view_seg.set_value(VIEW_ORIGINAL)
        lay.addWidget(self.view_seg)
        lay.addSpacing(S.SM)
        self.hint = label("", "Caption")
        lay.addWidget(self.hint, 1)
        self.overlay_btn = IconButton("eye", "Show / hide mask overlay (M)", checkable=True)
        self.btn_zoom_out = IconButton("zoom_out", "Zoom out (Ctrl+-)")
        self.zoom_label = label("Fit", "MonoMuted")
        self.zoom_label.setFixedWidth(44)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.btn_zoom_in = IconButton("zoom_in", "Zoom in (Ctrl+=)")
        self.btn_fit = IconButton("fit", "Fit to window (F)")
        for w in (self.overlay_btn, self.btn_zoom_out, self.zoom_label, self.btn_zoom_in, self.btn_fit):
            lay.addWidget(w)

    def set_overlay(self, on: bool) -> None:
        self.overlay_btn.setChecked(on)
        self.overlay_btn.set_icon_name("eye" if on else "eye_off")
