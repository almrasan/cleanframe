"""Left sidebar: media, selection tools and mask editing."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
    QWidget,
)

from cleanframe.core.timecode import format_duration
from cleanframe.core.validation import VideoInfo
from cleanframe.settings import AppSettings
from cleanframe.ui import icons
from cleanframe.ui.theme import C, S
from cleanframe.ui.viewer import TOOL_BRUSH, TOOL_ERASER, TOOL_PAN, TOOL_RECT
from cleanframe.ui.widgets import Button, IconButton, LabeledSlider, Section, ToolTile, divider, label

TOOLS = [
    (TOOL_RECT, "rect", "Rectangle", "Rectangle selection (R)\nDrag to add. Alt+drag to remove."),
    (TOOL_BRUSH, "brush", "Brush", "Brush (B)\nPaint the area to restore. [ and ] change the size."),
    (TOOL_ERASER, "eraser", "Eraser", "Eraser (E)\nRemove parts of the selection."),
    (TOOL_PAN, "pan", "Pan", "Pan (H)\nDrag to move the view. The middle mouse button also pans."),
]
THUMB_W, THUMB_H = 216, 122


class DropZone(QPushButton):
    """Large import target shown while no video is loaded."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(112)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(S.MD, S.MD, S.MD, S.MD)
        lay.setSpacing(4)
        ic = QLabel()
        ic.setPixmap(icons.solid("import", C.ACCENT_HOVER).pixmap(22, 22))
        ic.setAlignment(Qt.AlignCenter)
        title = label("Import video", "Strong")
        title.setAlignment(Qt.AlignCenter)
        hint = label("Click or drop a file  ·  Ctrl+O", "Caption")
        hint.setAlignment(Qt.AlignCenter)
        for w in (ic, title, hint):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)


class MediaCard(QFrame):
    """Thumbnail and key facts of the loaded clip."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("MediaCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 10)
        lay.setSpacing(8)
        self.thumb = QLabel()
        self.thumb.setFixedHeight(THUMB_H)
        self.thumb.setMinimumWidth(80)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet(f"background: {C.VIEWER}; border-radius: 5px;")
        self.thumb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay.addWidget(self.thumb)
        text = QVBoxLayout()
        text.setContentsMargins(4, 0, 4, 0)
        text.setSpacing(2)
        self.name = label("", "Strong")
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.meta = label("", "Caption")
        text.addWidget(self.name)
        text.addWidget(self.meta)
        lay.addLayout(text)

    def set_info(self, info: VideoInfo) -> None:
        metrics = self.name.fontMetrics()
        self.name.setText(metrics.elidedText(info.path.name, Qt.ElideMiddle, THUMB_W))
        self.name.setToolTip(str(info.path))
        fps = f"{info.fps:.3f}".rstrip("0").rstrip(".")
        self.meta.setText(f"{info.width}×{info.height}  ·  {fps} fps  ·  {format_duration(info.duration)}")
        self.thumb.clear()

    def set_thumbnail(self, frame: np.ndarray) -> None:
        h, w = frame.shape[:2]
        img = QImage(frame.data, w, h, frame.strides[0], QImage.Format_BGR888)
        size = QSize(max(80, self.thumb.width()), THUMB_H)
        pm = QPixmap.fromImage(img).scaled(size * self.devicePixelRatioF(), Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation)
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        self.thumb.setPixmap(pm)


class MediaSidebar(QWidget):
    importRequested = Signal()
    recentRequested = Signal(str)
    toolRequested = Signal(str)

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.settings = settings
        self.compact = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- compact rail (narrow windows) ---------------------------------
        self.rail = QWidget()
        rl = QVBoxLayout(self.rail)
        rl.setContentsMargins(S.SM, S.MD, S.SM, S.MD)
        rl.setSpacing(S.XS)
        self.rail_import = IconButton("import", "Import video (Ctrl+O)", size=38, icon_size=20)
        rl.addWidget(self.rail_import, 0, Qt.AlignHCenter)
        rl.addSpacing(S.SM)
        self.rail_tools: dict[str, IconButton] = {}
        for key, ic, _cap, tip in TOOLS:
            b = IconButton(ic, tip, checkable=True, size=38, icon_size=20)
            b.clicked.connect(lambda _=False, k=key: self.toolRequested.emit(k))
            self.rail_tools[key] = b
            rl.addWidget(b, 0, Qt.AlignHCenter)
        rl.addSpacing(S.SM)
        self.rail_undo = IconButton("undo", "Undo (Ctrl+Z)", size=38, icon_size=20)
        self.rail_redo = IconButton("redo", "Redo (Ctrl+Y)", size=38, icon_size=20)
        rl.addWidget(self.rail_undo, 0, Qt.AlignHCenter)
        rl.addWidget(self.rail_redo, 0, Qt.AlignHCenter)
        rl.addStretch(1)
        self.rail_import.clicked.connect(self.importRequested)
        outer.addWidget(self.rail)

        # --- full panel ------------------------------------------------------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("SidebarBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Media
        self.replace_btn = Button("Replace", "import", variant="ghost", size="sm",
                                  tooltip="Import a different video (Ctrl+O)")
        media = Section("Media", self.replace_btn)
        self.drop_zone = DropZone()
        self.drop_zone.clicked.connect(self.importRequested)
        self.replace_btn.clicked.connect(self.importRequested)
        self.card = MediaCard()
        self.card.hide()
        media.body.addWidget(self.drop_zone)
        media.body.addWidget(self.card)
        self.recent_title = label("RECENT", "SectionTitle")
        media.body.addSpacing(S.XS)
        media.body.addWidget(self.recent_title)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(2)
        media.body.addLayout(self.recent_box)
        lay.addWidget(media)
        lay.addWidget(divider())

        # Tools
        tools = Section("Selection tools")
        grid = QGridLayout()
        grid.setSpacing(S.SM)
        self.tool_tiles: dict[str, ToolTile] = {}
        for i, (key, ic, cap, tip) in enumerate(TOOLS):
            t = ToolTile(ic, cap, tip)
            t.clicked.connect(lambda _=False, k=key: self.toolRequested.emit(k))
            self.tool_tiles[key] = t
            grid.addWidget(t, i // 2, i % 2)
        tools.body.addLayout(grid)
        self.tool_hint = label("", "Faint", wrap=True)
        tools.body.addWidget(self.tool_hint)
        lay.addWidget(tools)
        lay.addWidget(divider())

        # Mask
        self.coverage = label("Empty", "Caption")
        mask = Section("Mask", self.coverage)
        self.brush = LabeledSlider("Brush size", 2, 200, settings.brush_radius, " px",
                                   "Brush radius in video pixels ([ and ] keys).")
        self.expand = LabeledSlider("Grow mask", 0, 30, settings.mask_expand_px, " px",
                                    "Expands the mask before restoring, to cover soft or glowing edges.")
        mask.body.addWidget(self.brush)
        mask.body.addWidget(self.expand)
        self.overlay = QCheckBox("Show mask overlay")
        self.overlay.setChecked(settings.show_mask_overlay)
        self.overlay.setToolTip("Toggle the selection overlay (M).")
        mask.body.addWidget(self.overlay)
        row = QHBoxLayout()
        row.setSpacing(S.XS)
        self.undo_btn = IconButton("undo", "Undo (Ctrl+Z)")
        self.redo_btn = IconButton("redo", "Redo (Ctrl+Y)")
        self.load_mask_btn = IconButton("mask_load", "Load a mask image (white = restore)")
        self.save_mask_btn = IconButton("mask_save", "Save the mask as a PNG image")
        self.clear_btn = Button("Clear", "clear", variant="ghost", size="sm", tooltip="Clear the whole mask (Delete)")
        for w in (self.undo_btn, self.redo_btn, self.load_mask_btn, self.save_mask_btn):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.clear_btn)
        mask.body.addLayout(row)
        lay.addWidget(mask)
        lay.addStretch(1)

        self.scroll.setWidget(body)
        outer.addWidget(self.scroll)
        self.set_compact(False)
        self.set_clip(None)

    # ------------------------------------------------------------------ API
    def set_compact(self, compact: bool) -> None:
        self.compact = compact
        self.rail.setVisible(compact)
        self.scroll.setVisible(not compact)
        self.setFixedWidth(S.SIDEBAR_COMPACT_W if compact else S.SIDEBAR_W)

    def set_clip(self, info: VideoInfo | None) -> None:
        self.drop_zone.setVisible(info is None)
        self.card.setVisible(info is not None)
        self.replace_btn.setVisible(info is not None)
        if info is not None:
            self.card.set_info(info)

    def set_thumbnail(self, frame: np.ndarray) -> None:
        self.card.set_thumbnail(frame)

    def set_recent(self, paths: list[str], current: Path | None) -> None:
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        shown = 0
        for p in paths:
            path = Path(p)
            if current is not None and path == current:
                continue
            if not path.exists():
                continue
            b = Button(path.name, "clock", variant="ghost", size="sm", tooltip=str(path))
            b.setStyleSheet("text-align: left;")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, s=str(path): self.recentRequested.emit(s))
            self.recent_box.addWidget(b)
            shown += 1
            if shown == 4:
                break
        self.recent_title.setVisible(shown > 0)

    def set_tool(self, tool: str, hint: str) -> None:
        for k, t in self.tool_tiles.items():
            t.setChecked(k == tool)
        for k, b in self.rail_tools.items():
            b.setChecked(k == tool)
        self.tool_hint.setText(hint)

    def set_tools_enabled(self, enabled: bool) -> None:
        for w in (*self.tool_tiles.values(), *self.rail_tools.values()):
            w.setEnabled(enabled)
