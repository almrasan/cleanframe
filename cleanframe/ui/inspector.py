"""Right sidebar: clip facts, restoration engine, restoration check, frame range and output."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from cleanframe.core.analysis import Assessment
from cleanframe.core.validation import VideoInfo
from cleanframe.core.timecode import format_duration
from cleanframe.engines.registry import ENGINES
from cleanframe.settings import AppSettings
from cleanframe.ui.theme import S
from cleanframe.ui.widgets import (
    Button, ChoiceCard, KeyValueGrid, LabeledSlider, Notice, Pill, Section, Spinner, divider, label,
)

_ENGINE_ICONS = {"opencv_telea": "wand", "opencv_ns": "layers", "lama": "sparkle"}
_VERDICT_TONE = {"empty": "neutral", "likely_clean": "success", "fair": "warning", "difficult": "danger"}


class EnginePicker(QWidget):
    """Engine choice cards; mirrors the old QComboBox API used elsewhere."""

    changed = Signal(str)

    def __init__(self, current: str, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(S.SM - 2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.cards: dict[str, ChoiceCard] = {}
        for e in ENGINES:
            card = ChoiceCard(e.id, e.short, e.description, _ENGINE_ICONS.get(e.id, "wand"),
                              "AI · optional" if e.ai else "CPU")
            card.setToolTip(e.label)
            self._group.addButton(card)
            card.clicked.connect(lambda _=False, k=e.id: self.changed.emit(k))
            self.cards[e.id] = card
            lay.addWidget(card)
        self.set_value(current)

    def value(self) -> str:
        for k, c in self.cards.items():
            if c.isChecked():
                return k
        return ""

    currentData = value  # QComboBox-compatible

    def set_value(self, key: str) -> None:
        card = self.cards.get(key) or next(iter(self.cards.values()))
        card.setChecked(True)

    def set_badge(self, key: str, text: str, tone: str) -> None:
        badge = self.cards[key].badge
        if badge is not None:
            badge.set(text, tone)


class Inspector(QScrollArea):
    WIDTH = S.INSPECTOR_W

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Inspector")
        self.setFixedWidth(self.WIDTH)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("InspectorBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # --- Clip ---------------------------------------------------------
        clip = Section("Clip")
        self.clip_name = label("No video loaded", "Strong", wrap=True)
        clip.body.addWidget(self.clip_name)
        self.clip_grid = KeyValueGrid(["Resolution", "Frame rate", "Duration", "Frames", "Video codec", "Audio"])
        self._clip_vals = self.clip_grid.values  # backwards-compatible name
        clip.body.addWidget(self.clip_grid)
        lay.addWidget(clip)
        lay.addWidget(divider())

        # --- Engine ---------------------------------------------------------
        eng = Section("Restoration engine")
        self.engine = EnginePicker(settings.engine)
        eng.body.addWidget(self.engine)
        self.radius = LabeledSlider("Inpaint radius", 1, 25, settings.opencv_radius, " px",
                                    "How far OpenCV looks around each pixel. Larger is smoother but softer.")
        eng.body.addWidget(self.radius)

        self.lama_box = QWidget()
        lb = QVBoxLayout(self.lama_box)
        lb.setContentsMargins(0, 0, 0, 0)
        lb.setSpacing(S.SM)
        status_row = QHBoxLayout()
        status_row.setSpacing(S.SM)
        self.lama_spinner = Spinner(12)
        self.lama_status = label("", "Faint", wrap=True)
        status_row.addWidget(self.lama_spinner, 0, Qt.AlignTop)
        status_row.addWidget(self.lama_status, 1)
        lb.addLayout(status_row)
        self.lama_side = LabeledSlider("Working size", 256, 1024, max(256, min(1024, settings.lama_max_side)),
                                       " px", "Longest side LaMa processes at once. Lower is faster and uses less "
                                       "memory; 384-512 suits 8 GB systems.")
        self.lama_side.slider.setSingleStep(64)
        self.lama_side.slider.setPageStep(128)
        lb.addWidget(self.lama_side)
        lrow = QHBoxLayout()
        lrow.setSpacing(S.SM)
        self.lama_download_btn = Button("Download model", "download", size="sm",
                                        tooltip="Download big-lama.pt (about 200 MB) and verify its checksum")
        self.lama_choose_btn = Button("Use file...", "folder", variant="ghost", size="sm",
                                      tooltip="Use a big-lama.pt TorchScript file you already have")
        lrow.addWidget(self.lama_download_btn, 1)
        lrow.addWidget(self.lama_choose_btn)
        lb.addLayout(lrow)
        eng.body.addWidget(self.lama_box)
        lay.addWidget(eng)
        lay.addWidget(divider())

        # --- Restoration check ---------------------------------------------
        self.verdict = Pill("No selection", "neutral")
        check = Section("Restoration check", self.verdict)
        self.check_box = QVBoxLayout()
        self.check_box.setSpacing(S.SM - 2)
        check.body.addLayout(self.check_box)
        self.check_note = label(
            "Inpainting fills the selection with plausible pixels from its surroundings. It cannot "
            "recover what was hidden, so results are never guaranteed to be perfect.", "Caption", wrap=True)
        check.body.addWidget(self.check_note)
        lay.addWidget(check)
        lay.addWidget(divider())

        # --- Range ------------------------------------------------------------
        self.range_label = Pill("Whole video", "neutral")
        rng = Section("Frame range", self.range_label)
        spins = QHBoxLayout()
        spins.setSpacing(S.SM)
        self.in_spin = QSpinBox()
        self.out_spin = QSpinBox()
        for sp, cap in ((self.in_spin, "In"), (self.out_spin, "Out")):
            sp.setObjectName("Compact")
            sp.setRange(0, 0)
            sp.setKeyboardTracking(False)
            sp.setAlignment(Qt.AlignRight)
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addWidget(label(cap, "Caption"))
            col.addWidget(sp)
            spins.addLayout(col, 1)
        self.in_spin.setToolTip("First frame to restore")
        self.out_spin.setToolTip("Last frame to restore")
        rng.body.addLayout(spins)
        row3 = QHBoxLayout()
        row3.setSpacing(S.SM)
        self.set_in_btn = Button("Set in", "mark_in", size="sm", tooltip="Use the current frame as range start (I)")
        self.set_out_btn = Button("Set out", "mark_out", size="sm", tooltip="Use the current frame as range end (O)")
        self.reset_range_btn = Button("All", None, variant="ghost", size="sm", tooltip="Restore every frame (Alt+X)")
        row3.addWidget(self.set_in_btn, 1)
        row3.addWidget(self.set_out_btn, 1)
        row3.addWidget(self.reset_range_btn)
        rng.body.addLayout(row3)
        self.range_detail = label("", "Caption")
        rng.body.addWidget(self.range_detail)
        lay.addWidget(rng)
        lay.addWidget(divider())

        # --- Output -------------------------------------------------------------
        out = Section("Output")
        self.export_btn = Button("Export video", "export", variant="primary",
                                 tooltip="Render the restored video (Ctrl+E)")
        self.export_btn.setMinimumHeight(36)
        self.batch_btn = Button("Batch process", "batch", tooltip="Apply this mask to several videos (Ctrl+B)")
        out.body.addWidget(self.export_btn)
        out.body.addWidget(self.batch_btn)
        self.export_hint = label("", "Caption", wrap=True)
        out.body.addWidget(self.export_hint)
        lay.addWidget(out)

        lay.addStretch(1)
        self.setWidget(body)
        self.set_assessment(None)

    # ------------------------------------------------------------------ API
    def set_clip(self, info: VideoInfo | None) -> None:
        if info is None:
            self.clip_name.setText("No video loaded")
            self.clip_grid.clear()
            return
        self.clip_name.setText(info.path.name)
        self.clip_name.setToolTip(str(info.path))
        g = self.clip_grid
        g.set("Resolution", f"{info.width} × {info.height}")
        g.set("Frame rate", f"{info.fps:.3f}".rstrip("0").rstrip(".") + " fps")
        g.set("Duration", format_duration(info.duration))
        g.set("Frames", f"{info.frame_count:,}")
        g.set("Video codec", info.codec.upper() or "Unknown", faint=not info.codec)
        if info.has_audio:
            g.set("Audio", (info.audio_codec or "yes").upper())
        else:
            g.set("Audio", "None", faint=True)

    def set_range_text(self, pill: str, detail: str, partial: bool) -> None:
        self.range_label.set(pill, "accent" if partial else "neutral")
        self.range_detail.setText(detail)
        self.range_detail.setVisible(bool(detail))

    def set_assessment(self, assessment: Assessment | None, pending: bool = False) -> None:
        while self.check_box.count():
            item = self.check_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if pending:
            self.verdict.set("Checking...", "neutral")
            return
        if assessment is None or assessment.verdict == "empty":
            self.verdict.set("No selection", "neutral")
            self.check_box.addWidget(label("Select the overlay to see how well it can be restored.",
                                           "Faint", wrap=True))
            return
        self.verdict.set(assessment.summary, _VERDICT_TONE[assessment.verdict])
        if not assessment.advisories:
            self.check_box.addWidget(Notice(
                "success", "No obvious difficulties",
                "Small selection on a calm, static background. Check the Split view before exporting."))
        for a in assessment.advisories:
            self.check_box.addWidget(Notice(a.level, a.title, a.detail))
