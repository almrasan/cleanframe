"""Line-icon set drawn from inline SVG (24x24 grid, 1.75 px strokes, round caps).

Icons are rendered on demand with separate pixmaps for the normal, hover
(Active), checked (On) and disabled states, so tool buttons communicate state
through the glyph colour as well as the background. They stay crisp at any
DPI because each size is rendered from vector data.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from cleanframe.ui.theme import C

_PATHS: dict[str, str] = {
    # files & app
    "open": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "import": '<path d="M12 4v10"/><path d="M8 10l4 4 4-4"/><path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
    "export": '<path d="M12 15V4"/><path d="M8 8l4-4 4 4"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    "batch": '<rect x="3" y="4" width="14" height="10" rx="2"/><path d="M7 18h12a2 2 0 0 0 2-2V8"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v2.5M12 19v2.5M4.6 4.6l1.8 1.8M17.6 17.6l1.8 1.8M2.5 12H5M19 12h2.5M4.6 19.4l1.8-1.8M17.6 6.4l1.8-1.8"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.6v.6"/><path d="M12 17h.01"/>',
    "keyboard": '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
    "panel_left": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    "panel_right": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    # selection tools
    "rect": '<rect x="4" y="6" width="16" height="12" rx="1" stroke-dasharray="3 2.2"/>',
    "brush": '<path d="M14.5 4.5l5 5L10 19H5v-5z"/><path d="M12.5 6.5l5 5"/>',
    "eraser": '<path d="M7 20h12"/><path d="M4.5 14.5l9-9a2 2 0 0 1 2.8 0l2.2 2.2a2 2 0 0 1 0 2.8L12 17H7z"/><path d="M9 10l5 5"/>',
    "pan": '<path d="M12 3v18M3 12h18"/><path d="M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    "clear": '<path d="M4 7h16"/><path d="M10 11v6M14 11v6"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/><path d="M9 7V4h6v3"/>',
    "mask_load": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="M21 15l-5-5L5 21"/>',
    "mask_save": '<path d="M5 3h11l3 3v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8V3M7 21v-7h10v7"/>',
    "eye": '<path d="M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12s-3.5 6.5-9.5 6.5S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    "eye_off": '<path d="M3 3l18 18"/><path d="M10.6 5.6A9.6 9.6 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.9 3.6M6.4 6.5C3.9 8.2 2.5 12 2.5 12s3.5 6.5 9.5 6.5c1.6 0 3-.4 4.2-1"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "grow": '<rect x="8" y="8" width="8" height="8" rx="1"/><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    # transport
    "play": '<path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/>',
    "pause": '<rect x="6.5" y="5" width="3.8" height="14" rx="1" fill="currentColor"/><rect x="13.7" y="5" width="3.8" height="14" rx="1" fill="currentColor"/>',
    "step_back": '<path d="M17 6v12l-8-6z" fill="currentColor"/><path d="M7 6v12"/>',
    "step_fwd": '<path d="M7 6v12l8-6z" fill="currentColor"/><path d="M17 6v12"/>',
    "to_start": '<path d="M6 5v14"/><path d="M18 5v14L9 12z" fill="currentColor"/>',
    "to_end": '<path d="M18 5v14"/><path d="M6 5v14l9-7z" fill="currentColor"/>',
    "mark_in": '<path d="M8 4v16"/><path d="M8 4h6M8 20h6"/>',
    "mark_out": '<path d="M16 4v16"/><path d="M10 4h6M10 20h6"/>',
    "range": '<path d="M5 5v14M19 5v14"/><path d="M5 12h14"/><path d="M8 9l-3 3 3 3M16 9l3 3-3 3"/>',
    # view
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "zoom_in": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4M11 8v6M8 11h6"/>',
    "zoom_out": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4M8 11h6"/>',
    "split": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 3v18"/>',
    # processing
    "download": '<path d="M12 4v11"/><path d="M7 10l5 5 5-5"/><path d="M5 20h14"/>',
    "sparkle": '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx=".5"/><path d="M9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
    "wand": '<path d="M4 20L15 9"/><path d="M14 4v2M18 6l-1.4 1.4M20 10h-2M12 6l1.4 1.4"/><path d="M13.5 10.5l1 1"/>',
    "scan": '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M4 12h16"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    # status
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "check_circle": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.8 2.8L16.5 9.5"/>',
    "alert": '<path d="M12 4L2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.3"/>',
    "alert_octagon": '<path d="M8.2 3h7.6L21 8.2v7.6L15.8 21H8.2L3 15.8V8.2z"/><path d="M12 8v5M12 16v.3"/>',
}


def _svg(name: str, color: str) -> bytes:
    body = _PATHS[name].replace("currentColor", color)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    ).encode()


def _render(svg: bytes, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    renderer = QSvgRenderer(QByteArray(svg))
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pm


def _pixmap(name: str, color: str, size: int) -> QPixmap:
    return _render(_svg(name, color), size)


_SIZES = (16, 18, 20, 24, 32, 48)


@lru_cache(maxsize=512)
def icon(name: str, color: str = C.TEXT_MUTED, active_color: str | None = C.TEXT,
         checked_color: str | None = C.TEXT) -> QIcon:
    """Icon with normal / hover / checked / disabled renditions."""
    ic = QIcon()
    for size in _SIZES:
        ic.addPixmap(_pixmap(name, color, size), QIcon.Normal, QIcon.Off)
        ic.addPixmap(_pixmap(name, active_color or color, size), QIcon.Active, QIcon.Off)
        ic.addPixmap(_pixmap(name, checked_color or color, size), QIcon.Normal, QIcon.On)
        ic.addPixmap(_pixmap(name, checked_color or color, size), QIcon.Active, QIcon.On)
        ic.addPixmap(_pixmap(name, C.TEXT_FAINT, size), QIcon.Disabled, QIcon.Off)
        ic.addPixmap(_pixmap(name, C.TEXT_FAINT, size), QIcon.Disabled, QIcon.On)
    return ic


def solid(name: str, color: str) -> QIcon:
    """Single-colour icon (e.g. on an accent button) with a dimmed disabled state."""
    return icon(name, color, color, color)


# Film frame with a "restored" sparkle; solid shapes so it stays legible at 16 px.
_LOGO = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    f'<rect x="1" y="1" width="30" height="30" rx="8" fill="{C.ACCENT}"/>'
    '<rect x="5" y="7" width="22" height="18" rx="3" fill="#FFFFFF"/>'
    f'<path d="M7 10h2v3H7zM7 14.5h2v3H7zM7 19h2v3H7z'
    f'M23 10h2v3h-2zM23 14.5h2v3h-2zM23 19h2v3h-2z" fill="{C.ACCENT}"/>'
    f'<path d="M16 9Q16.9 15.1 23 16Q16.9 16.9 16 23Q15.1 16.9 9 16Q15.1 15.1 16 9z" '
    f'transform="translate(16 16) scale(.9) translate(-16 -16)" fill="{C.ACCENT}"/></svg>'
).encode()


def logo_pixmap(size: int = 28) -> QPixmap:
    return _render(_LOGO, size)


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    ic = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(_render(_LOGO, size))
    return ic


def names() -> list[str]:
    return sorted(_PATHS)


ICON_SIZE = QSize(18, 18)
