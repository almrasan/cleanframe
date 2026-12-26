"""Reusable components of the CleanFrame design system.

All styling comes from :mod:`cleanframe.ui.theme` through object names and
dynamic properties; components only set structure, sizes and state.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QToolButton,
    QVBoxLayout, QWidget,
)

from cleanframe.ui import icons
from cleanframe.ui.theme import C, S, repolish


# ------------------------------------------------------------------ text
def label(text: str, role: str | None = None, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setObjectName(role)
    lab.setWordWrap(wrap)
    return lab


def divider(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def kbd(text: str) -> QLabel:
    k = label(text, "Kbd")
    k.setAlignment(Qt.AlignCenter)
    return k


# ------------------------------------------------------------------ spinner
class Spinner(QWidget):
    """Small indeterminate activity indicator. Only animates while running."""

    def __init__(self, size: int = 14, color: str = C.ACCENT, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._color = QColor(color)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._advance)
        self.hide()

    def start(self) -> None:
        self.show()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    def _advance(self) -> None:
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, _e) -> None:
        paint_spinner(self, self.rect(), self._angle, self._color)


def paint_spinner(device, rect, angle: int, color: QColor) -> None:
    p = QPainter(device)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(rect).adjusted(1.5, 1.5, -1.5, -1.5)
    track = QColor(color)
    track.setAlpha(50)
    p.setPen(QPen(track, 2))
    p.drawEllipse(r)
    p.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(r, -angle * 16, 100 * 16)
    p.end()


def _spinner_icon(angle: int, color: str, size: int = 16) -> QIcon:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    paint_spinner(pm, QRectF(0, 0, size, size), angle, QColor(color))
    ic = QIcon()
    ic.addPixmap(pm, QIcon.Normal)
    ic.addPixmap(pm, QIcon.Disabled)
    return ic


# ------------------------------------------------------------------ buttons
class Button(QPushButton):
    """Push button with design-system variants and a loading state.

    variant: primary | secondary | ghost | danger;  size: md | sm.
    """

    def __init__(self, text: str = "", icon_name: str | None = None, variant: str = "secondary",
                 size: str = "md", tooltip: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self._variant = variant
        self._icon_name = icon_name
        self.setProperty("variant", variant)
        self.setProperty("size", size)
        self.setProperty("loading", False)
        self.setCursor(Qt.PointingHandCursor)
        self.setIconSize(QSize(16, 16))
        if tooltip:
            self.setToolTip(tooltip)
        self._apply_icon()
        self._idle_text = text
        self._idle_enabled = True
        self._angle = 0
        self._spin = QTimer(self)
        self._spin.setInterval(60)
        self._spin.timeout.connect(self._advance)

    def _apply_icon(self) -> None:
        if not self._icon_name:
            self.setIcon(QIcon())
        elif self._variant == "primary":
            self.setIcon(icons.icon(self._icon_name, C.ACCENT_TEXT, C.ACCENT_TEXT, C.ACCENT_TEXT))
        elif self._variant == "danger":
            self.setIcon(icons.icon(self._icon_name, C.DANGER, C.DANGER, C.DANGER))
        else:
            self.setIcon(icons.icon(self._icon_name, C.TEXT_MUTED, C.TEXT, C.TEXT))

    def set_variant(self, variant: str) -> None:
        self._variant = variant
        self.setProperty("variant", variant)
        self._apply_icon()
        repolish(self)

    @property
    def loading(self) -> bool:
        return bool(self.property("loading"))

    def set_loading(self, loading: bool, text: str | None = None) -> None:
        if loading == self.loading:
            if loading and text:
                self.setText(text)
            return
        if loading:
            self._idle_text, self._idle_enabled = self.text(), self.isEnabled()
            self.setText(text or self.text())
            super().setEnabled(False)
            self.setProperty("loading", True)
            self._spin.start()
            self._advance()
        else:
            self.setProperty("loading", False)
            self._spin.stop()
            self.setText(self._idle_text)
            super().setEnabled(self._idle_enabled)
            self._apply_icon()
        repolish(self)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802 (Qt naming)
        if self.loading:
            self._idle_enabled = bool(enabled)  # applied when loading ends
            return
        super().setEnabled(enabled)

    def _advance(self) -> None:
        self._angle = (self._angle + 30) % 360
        color = "#D9DAFF" if self._variant == "primary" else C.TEXT_MUTED
        self.setIcon(_spinner_icon(self._angle, color))


class IconButton(QToolButton):
    """Square icon-only button with tooltip (toolbar, transport, panel toggles)."""

    def __init__(self, icon_name: str, tooltip: str, checkable: bool = False, size: int = 30,
                 icon_size: int = 18, variant: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.icon_name = icon_name
        self.setIcon(icons.icon(icon_name))
        self.setIconSize(QSize(icon_size, icon_size))
        self.setToolTip(tooltip)
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size, size)
        self.setAutoRaise(True)
        if variant:
            self.setProperty("variant", variant)

    def set_icon_name(self, name: str) -> None:
        if name != self.icon_name:
            self.icon_name = name
            self.setIcon(icons.icon(name))


def tool_button(icon_name: str, tooltip: str, checkable: bool = False, size: int = 18,
                text: str | None = None) -> QToolButton:
    """Backwards-compatible helper used by dialogs and older code."""
    btn = QToolButton()
    btn.setIcon(icons.icon(icon_name))
    btn.setIconSize(QSize(size, size))
    btn.setToolTip(tooltip)
    btn.setCheckable(checkable)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setAutoRaise(True)
    if text:
        btn.setText(text)
        btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    return btn


class ToolTile(QToolButton):
    """Checkable tool with icon above a caption (selection tools in the sidebar)."""

    def __init__(self, icon_name: str, caption: str, tooltip: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolTile")
        self.caption = caption
        self.setIcon(icons.icon(icon_name, C.TEXT_MUTED, C.TEXT, C.TEXT))
        self.setIconSize(QSize(20, 20))
        self.setText(caption)
        self.setToolTip(tooltip)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.set_compact(False)

    def set_compact(self, compact: bool) -> None:
        if compact:
            self.setToolButtonStyle(Qt.ToolButtonIconOnly)
            self.setFixedHeight(38)
        else:
            self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            self.setFixedHeight(54)


class Segmented(QFrame):
    """Mutually exclusive text options (e.g. Original | Restored | Split)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str, str]], parent=None) -> None:
        """options: (key, text, tooltip)."""
        super().__init__(parent)
        self.setObjectName("Segmented")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QToolButton] = {}
        for key, text, tip in options:
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self._group.addButton(b)
            lay.addWidget(b)
            self._buttons[key] = b

    def set_value(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def value(self) -> str:
        for k, b in self._buttons.items():
            if b.isChecked():
                return k
        return ""

    def set_option_enabled(self, key: str, enabled: bool) -> None:
        self._buttons[key].setEnabled(enabled)


class ChoiceCard(QPushButton):
    """Selectable card with title, badge and description (engine picker)."""

    def __init__(self, key: str, title: str, description: str, icon_name: str, badge: str = "",
                 parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.setObjectName("ChoiceCard")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        self._icon_name = icon_name
        lay.addWidget(self._icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.title = label(title, "Strong")
        top.addWidget(self.title)
        top.addStretch(1)
        self.badge = Pill(badge, "neutral") if badge else None
        if self.badge:
            top.addWidget(self.badge)
        col.addLayout(top)
        self.description = label(description, "Faint", wrap=True)
        col.addWidget(self.description)
        lay.addLayout(col, 1)
        for w in (self._icon, self.title, self.description):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        if self.badge:
            self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.toggled.connect(self._refresh_icon)
        self._refresh_icon()

    def _refresh_icon(self, *_a) -> None:
        color = C.ACCENT_HOVER if self.isChecked() else C.TEXT_MUTED
        self._icon.setPixmap(icons.icon(self._icon_name, color, color, color).pixmap(18, 18))

    def sizeHint(self) -> QSize:  # let the wrapped description define the height
        return self.layout().sizeHint()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        return self.layout().heightForWidth(w)


# ------------------------------------------------------------------ status
class Pill(QLabel):
    """Small rounded status label. tone: neutral | accent | success | warning | danger."""

    def __init__(self, text: str = "", tone: str = "neutral", parent=None) -> None:
        super().__init__(text, parent)
        self.setObjectName("Pill")
        self.setAlignment(Qt.AlignCenter)
        self.setProperty("tone", tone)

    def set(self, text: str, tone: str | None = None) -> None:
        self.setText(text)
        if tone is not None and tone != self.property("tone"):
            self.setProperty("tone", tone)
            repolish(self)


class StatusDot(QWidget):
    def __init__(self, color: str = C.TEXT_FAINT, size: int = 8, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(self.rect().adjusted(0, 0, -1, -1))


# ------------------------------------------------------------------ layout
class Section(QWidget):
    """Titled panel section with an optional trailing widget in the header row."""

    def __init__(self, title: str, trailing: QWidget | None = None, parent=None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(S.LG, S.LG, S.LG, S.LG)
        outer.setSpacing(S.MD)
        head = QHBoxLayout()
        head.setSpacing(S.SM)
        self.header = label(title.upper(), "SectionTitle")
        head.addWidget(self.header)
        head.addStretch(1)
        if trailing is not None:
            head.addWidget(trailing)
        outer.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(S.SM + 2)
        outer.addLayout(self.body)


class KeyValueGrid(QWidget):
    def __init__(self, keys: list[str], parent=None) -> None:
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(S.MD)
        grid.setVerticalSpacing(S.XS + 1)
        self.values: dict[str, QLabel] = {}
        for row, key in enumerate(keys):
            grid.addWidget(label(key, "Muted"), row, 0)
            v = label("—")
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(v, row, 1)
            self.values[key] = v
        grid.setColumnStretch(1, 1)

    def set(self, key: str, value: str, faint: bool = False) -> None:
        v = self.values[key]
        v.setText(value)
        v.setObjectName("Faint" if faint else "")
        repolish(v)

    def clear(self) -> None:
        for k in self.values:
            self.set(k, "—", faint=True)


_NOTICE_ICON = {"info": ("info", C.INFO), "warning": ("alert", C.WARNING), "critical": ("alert_octagon", C.DANGER),
                "success": ("check_circle", C.SUCCESS)}


class Notice(QFrame):
    """Icon + title + wrapped detail. level: info | warning | critical | success."""

    def __init__(self, level: str, title: str, detail: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Notice")
        self.setProperty("level", level)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)
        name, color = _NOTICE_ICON.get(level, _NOTICE_ICON["info"])
        ic = QLabel()
        ic.setPixmap(icons.solid(name, color).pixmap(16, 16))
        ic.setFixedSize(16, 16)
        lay.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "Strong", wrap=True))
        if detail:
            col.addWidget(label(detail, "Faint", wrap=True))
        lay.addLayout(col, 1)


class LabeledSlider(QWidget):
    """Caption + value on one row, slider below."""

    valueChanged = Signal(int)

    def __init__(self, caption: str, minimum: int, maximum: int, value: int,
                 suffix: str = "", tooltip: str = "", parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(S.XS + 2)
        row = QHBoxLayout()
        self._caption = label(caption, "Muted")
        self._value = label("", "MonoMuted")
        self._value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self._caption)
        row.addStretch(1)
        row.addWidget(self._value)
        lay.addLayout(row)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.setCursor(Qt.PointingHandCursor)
        lay.addWidget(self.slider)
        self._suffix = suffix
        self.setToolTip(tooltip)
        self.slider.valueChanged.connect(self._on_change)
        self._on_change(self.slider.value(), emit=False)

    def _on_change(self, v: int, emit: bool = True) -> None:
        self._value.setText(f"{v}{self._suffix}")
        if emit:
            self.valueChanged.emit(v)

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, v: int) -> None:  # noqa: N802 (Qt naming)
        self.slider.setValue(v)
