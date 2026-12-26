"""Design system: colour, spacing, typography and radius tokens plus the global stylesheet.

Every widget gets its look from here. Components select variants through
object names (``#Panel``) or dynamic properties (``variant="primary"``),
never through inline colour values, so the whole application stays
consistent and can be re-themed in one place.

Direction: dark charcoal workspace, one accent colour (#5D5FEF) reserved for
primary actions, selection and focus; neutral greys for everything else; no
gradients.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication


class C:
    """Colour tokens."""

    VIEWER = "#0B0B0D"        # behind the video: darkest, so footage reads true
    BG = "#111214"            # window background, gaps between panels
    SURFACE = "#18191C"       # panels: header, sidebars, timeline, status bar
    SURFACE_2 = "#1F2024"     # inputs, cards, raised controls
    SURFACE_3 = "#27292E"     # hover on surface_2
    BORDER = "#26282D"        # hairlines between regions
    BORDER_STRONG = "#363940" # input outlines
    TEXT = "#ECEDF0"
    TEXT_MUTED = "#A0A3AB"
    TEXT_FAINT = "#868993"   # 5:1 on SURFACE, passes WCAG AA for small text
    ACCENT = "#5D5FEF"
    ACCENT_HOVER = "#7173F3"
    ACCENT_PRESSED = "#4B4DD8"
    ACCENT_TEXT = "#FFFFFF"
    ACCENT_SOFT = "rgba(93, 95, 239, 38)"   # selected backgrounds
    ACCENT_LINE = "rgba(93, 95, 239, 140)"
    SELECTION = ACCENT        # mask overlay / text selection
    SUCCESS = "#3CC48E"
    WARNING = "#E9B949"
    DANGER = "#EF5D5D"
    INFO = "#6FA8FF"


class S:
    """Spacing scale (px) and radii."""

    XXS, XS, SM, MD, LG, XL, XXL = 2, 4, 8, 12, 16, 24, 32
    RADIUS_SM = 4
    RADIUS = 6
    RADIUS_LG = 8
    CONTROL_H = 30      # buttons, inputs
    CONTROL_H_SM = 26
    HEADER_H = 48
    STATUS_H = 28
    SIDEBAR_W = 248
    SIDEBAR_COMPACT_W = 56
    INSPECTOR_W = 304


class T:
    """Type scale (px)."""

    CAPTION = 11
    SMALL = 12
    BODY = 13
    TITLE = 15
    DISPLAY = 18


FONT_FAMILY = "Segoe UI"
FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", "Arial"]
FONT_SIZE = 9  # pt, application default (13 px at 96 dpi)
MONO_FAMILY = "Cascadia Mono, Consolas, monospace"

# Small SVG glyphs referenced by the stylesheet (Qt needs them as files).
_ASSETS = {
    "check.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M3.5 8.5l3 3 6-7" '
                 'fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "chevron.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M4 6l4 4 4-4" '
                   f'fill="none" stroke="{C.TEXT_MUTED}" stroke-width="1.6" stroke-linecap="round" '
                   'stroke-linejoin="round"/></svg>',
    "chevron_disabled.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M4 6l4 4 4-4" '
                            f'fill="none" stroke="{C.TEXT_FAINT}" stroke-width="1.6" stroke-linecap="round" '
                            'stroke-linejoin="round"/></svg>',
}


def _asset_dir() -> Path:
    from cleanframe.paths import data_dir

    path = data_dir() / "ui"
    path.mkdir(parents=True, exist_ok=True)
    for name, svg in _ASSETS.items():
        f = path / name
        if not f.exists() or f.read_text(encoding="utf-8") != svg:
            f.write_text(svg, encoding="utf-8")
    return path


def build_stylesheet(assets: Path | None = None) -> str:
    a = (assets.as_posix() + "/") if assets else ""
    check = f'image: url("{a}check.svg");' if assets else ""
    chevron = f'image: url("{a}chevron.svg");' if assets else ""
    chevron_dis = f'image: url("{a}chevron_disabled.svg");' if assets else ""
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {C.TEXT}; font-size: {T.BODY}px; }}
QMainWindow, QDialog {{ background: {C.BG}; }}
QDialog {{ background: {C.SURFACE}; }}
QToolTip {{ background: {C.SURFACE_2}; color: {C.TEXT}; border: 1px solid {C.BORDER_STRONG};
            padding: 5px 8px; border-radius: {S.RADIUS_SM}px; font-size: {T.SMALL}px; }}

/* ---------------------------------------------------------------- regions */
#AppHeader {{ background: {C.SURFACE}; border-bottom: 1px solid {C.BORDER}; }}
#Sidebar, #Inspector, #InspectorBody, #SidebarBody {{ background: {C.SURFACE}; }}
#Sidebar {{ border-right: 1px solid {C.BORDER}; }}
#Inspector {{ border-left: 1px solid {C.BORDER}; }}
#ViewerToolbar {{ background: {C.BG}; border-bottom: 1px solid {C.BORDER}; }}
#TimelinePanel {{ background: {C.SURFACE}; border-top: 1px solid {C.BORDER}; }}
#AppStatus {{ background: {C.SURFACE}; border-top: 1px solid {C.BORDER}; }}
#AppStatus QLabel {{ color: {C.TEXT_MUTED}; font-size: {T.CAPTION}px; }}

/* ---------------------------------------------------------------- type */
#Brand {{ font-size: {T.TITLE}px; font-weight: 600; letter-spacing: 0.2px; }}
#BrandTag {{ color: {C.TEXT_FAINT}; font-size: {T.CAPTION}px; }}
#DocTitle {{ color: {C.TEXT_MUTED}; font-size: {T.SMALL}px; }}
#SectionTitle {{ color: {C.TEXT_FAINT}; font-size: {T.CAPTION}px; font-weight: 600; letter-spacing: 0.8px; }}
#PanelHeader {{ color: {C.TEXT_FAINT}; font-size: {T.CAPTION}px; font-weight: 600; letter-spacing: 0.8px; }}
#DialogTitle {{ font-size: {T.DISPLAY}px; font-weight: 600; }}
#Strong {{ font-weight: 600; }}
#Muted {{ color: {C.TEXT_MUTED}; }}
#Faint {{ color: {C.TEXT_FAINT}; font-size: {T.SMALL}px; }}
#Caption {{ color: {C.TEXT_FAINT}; font-size: {T.CAPTION}px; }}
#Mono {{ font-family: {MONO_FAMILY}; font-size: {T.BODY}px; color: {C.TEXT}; }}
#MonoMuted {{ font-family: {MONO_FAMILY}; font-size: {T.SMALL}px; color: {C.TEXT_FAINT}; }}
#Timecode {{ font-family: {MONO_FAMILY}; font-size: 15px; color: {C.TEXT}; font-weight: 600; }}
#Divider {{ background: {C.BORDER}; }}
#Kbd {{ color: {C.TEXT_FAINT}; font-family: {MONO_FAMILY}; font-size: {T.CAPTION}px;
        border: 1px solid {C.BORDER_STRONG}; border-radius: 3px; padding: 0 4px; }}

/* ---------------------------------------------------------------- cards */
#Card {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: {S.RADIUS_LG}px; }}
#MediaCard {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: {S.RADIUS_LG}px; }}
#DropZone {{ background: transparent; border: 1px dashed {C.BORDER_STRONG}; border-radius: {S.RADIUS_LG}px; }}
#DropZone:hover {{ border-color: {C.ACCENT}; background: {C.ACCENT_SOFT}; }}
#Notice {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: {S.RADIUS}px; }}
#Notice[level="warning"] {{ border-color: rgba(233, 185, 73, 90); }}
#Notice[level="critical"] {{ border-color: rgba(239, 93, 93, 110); }}
#Pill {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: 10px;
         padding: 1px 8px; color: {C.TEXT_MUTED}; font-size: {T.CAPTION}px; }}
#Pill[tone="accent"] {{ color: #C9CAFF; background: {C.ACCENT_SOFT}; border-color: {C.ACCENT_LINE}; }}
#Pill[tone="success"] {{ color: {C.SUCCESS}; border-color: rgba(60, 196, 142, 90); }}
#Pill[tone="warning"] {{ color: {C.WARNING}; border-color: rgba(233, 185, 73, 90); }}
#Pill[tone="danger"] {{ color: {C.DANGER}; border-color: rgba(239, 93, 93, 110); }}

/* ---------------------------------------------------------------- menus */
QMenuBar {{ background: transparent; border: none; padding: 0; }}
QMenuBar::item {{ padding: 5px 9px; border-radius: {S.RADIUS_SM}px; background: transparent; color: {C.TEXT_MUTED}; }}
QMenuBar::item:selected {{ background: {C.SURFACE_3}; color: {C.TEXT}; }}
QMenuBar::item:pressed {{ background: {C.SURFACE_3}; color: {C.TEXT}; }}
QMenu {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER_STRONG}; border-radius: {S.RADIUS}px; padding: 4px; }}
QMenu::item {{ padding: 6px 28px 6px 10px; border-radius: {S.RADIUS_SM}px; }}
QMenu::item:selected {{ background: {C.SURFACE_3}; }}
QMenu::item:disabled {{ color: {C.TEXT_FAINT}; }}
QMenu::separator {{ height: 1px; background: {C.BORDER}; margin: 4px 6px; }}
QMenu::icon {{ padding-left: 6px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}

/* ---------------------------------------------------------------- buttons */
QPushButton {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER_STRONG}; color: {C.TEXT};
               border-radius: {S.RADIUS}px; padding: 0 12px; min-height: {S.CONTROL_H - 2}px; font-weight: 500; }}
QPushButton:hover {{ background: {C.SURFACE_3}; border-color: #454952; }}
QPushButton:pressed {{ background: {C.BORDER}; }}
QPushButton:focus {{ border-color: {C.ACCENT}; }}
QPushButton:disabled {{ color: {C.TEXT_FAINT}; border-color: {C.BORDER}; background: {C.SURFACE}; }}
QPushButton:default {{ border-color: {C.BORDER_STRONG}; }}

QPushButton#Primary, QPushButton[variant="primary"] {{
    background: {C.ACCENT}; border: 1px solid {C.ACCENT}; color: {C.ACCENT_TEXT}; font-weight: 600; }}
QPushButton#Primary:hover, QPushButton[variant="primary"]:hover {{ background: {C.ACCENT_HOVER}; border-color: {C.ACCENT_HOVER}; }}
QPushButton#Primary:pressed, QPushButton[variant="primary"]:pressed {{ background: {C.ACCENT_PRESSED}; border-color: {C.ACCENT_PRESSED}; }}
QPushButton#Primary:focus, QPushButton[variant="primary"]:focus {{ border-color: #A9AAFF; }}
QPushButton#Primary:disabled, QPushButton[variant="primary"]:disabled {{
    background: {C.SURFACE_3}; border-color: {C.SURFACE_3}; color: {C.TEXT_FAINT}; }}
QPushButton[variant="primary"][loading="true"]:disabled {{ background: {C.ACCENT_PRESSED}; border-color: {C.ACCENT_PRESSED}; color: #D9DAFF; }}
QPushButton[loading="true"]:disabled {{ color: {C.TEXT_MUTED}; }}

QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; color: {C.TEXT_MUTED}; }}
QPushButton[variant="ghost"]:hover {{ background: {C.SURFACE_3}; color: {C.TEXT}; }}
QPushButton[variant="ghost"]:pressed {{ background: {C.BORDER}; }}
QPushButton[variant="ghost"]:disabled {{ background: transparent; color: {C.TEXT_FAINT}; }}
QPushButton[variant="danger"] {{ color: {C.DANGER}; }}
QPushButton[variant="danger"]:hover {{ border-color: rgba(239, 93, 93, 140); }}
QPushButton[size="sm"] {{ min-height: {S.CONTROL_H_SM - 2}px; padding: 0 9px; font-size: {T.SMALL}px; }}
QPushButton#Danger {{ color: {C.DANGER}; }}

QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: {S.RADIUS}px;
               padding: 4px; color: {C.TEXT_MUTED}; }}
QToolButton:hover {{ background: {C.SURFACE_3}; color: {C.TEXT}; }}
QToolButton:pressed {{ background: {C.BORDER}; }}
QToolButton:checked {{ background: {C.ACCENT_SOFT}; border-color: {C.ACCENT_LINE}; color: {C.TEXT}; }}
QToolButton:disabled {{ color: {C.TEXT_FAINT}; background: transparent; border-color: transparent; }}
QToolButton:focus {{ border-color: {C.ACCENT_LINE}; }}
QToolButton[variant="transport"] {{ border-radius: 15px; }}
QToolButton[variant="play"] {{ background: {C.SURFACE_3}; border-radius: 17px; }}
QToolButton[variant="play"]:hover {{ background: #33363C; }}
QToolButton[variant="play"]:checked {{ background: {C.ACCENT}; border-color: {C.ACCENT}; }}
QToolButton[variant="play"]:disabled {{ background: {C.SURFACE_2}; }}
QToolButton#ToolTile {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: {S.RADIUS}px;
                        padding: 6px 4px; color: {C.TEXT_MUTED}; font-size: {T.CAPTION}px; }}
QToolButton#ToolTile:hover {{ background: {C.SURFACE_3}; color: {C.TEXT}; }}
QToolButton#ToolTile:checked {{ background: {C.ACCENT_SOFT}; border-color: {C.ACCENT}; color: {C.TEXT}; }}
QToolButton#ToolTile:disabled {{ background: {C.SURFACE}; color: {C.TEXT_FAINT}; border-color: {C.BORDER}; }}

/* segmented control */
#Segmented {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: {S.RADIUS}px; }}
#Segmented QToolButton {{ border: 1px solid transparent; border-radius: {S.RADIUS_SM}px; padding: 3px 11px;
                          color: {C.TEXT_MUTED}; font-size: {T.SMALL}px; font-weight: 500; }}
#Segmented QToolButton:hover {{ color: {C.TEXT}; background: transparent; }}
#Segmented QToolButton:checked {{ background: {C.SURFACE_3}; color: {C.TEXT}; border-color: {C.BORDER_STRONG}; }}
#Segmented QToolButton:disabled {{ color: {C.TEXT_FAINT}; }}

/* engine choice cards */
QPushButton#ChoiceCard {{ text-align: left; background: {C.SURFACE_2}; border: 1px solid {C.BORDER};
    border-radius: {S.RADIUS}px; padding: 8px 10px; min-height: 0; font-weight: 400; }}
QPushButton#ChoiceCard:hover {{ border-color: #454952; background: {C.SURFACE_3}; }}
QPushButton#ChoiceCard:checked {{ border-color: {C.ACCENT}; background: {C.ACCENT_SOFT}; }}
QPushButton#ChoiceCard:disabled {{ color: {C.TEXT_FAINT}; }}

/* ---------------------------------------------------------------- inputs */
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER_STRONG};
    border-radius: {S.RADIUS}px; padding: 0 8px; min-height: {S.CONTROL_H - 2}px;
    selection-background-color: {C.ACCENT}; selection-color: #FFFFFF; }}
QPlainTextEdit {{ padding: 6px 8px; font-family: {MONO_FAMILY}; font-size: {T.SMALL}px; color: {C.TEXT_MUTED}; }}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color: #454952; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QComboBox:on {{ border-color: {C.ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {C.TEXT_FAINT}; background: {C.SURFACE};
    border-color: {C.BORDER}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ {chevron} width: 12px; height: 12px; }}
QComboBox::down-arrow:disabled {{ {chevron_dis} }}
QComboBox QAbstractItemView {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER_STRONG}; outline: 0;
    selection-background-color: {C.SURFACE_3}; selection-color: {C.TEXT}; padding: 4px; border-radius: {S.RADIUS}px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QSpinBox#Compact {{ min-height: {S.CONTROL_H_SM - 2}px; padding: 0 6px; font-family: {MONO_FAMILY}; font-size: {T.SMALL}px; }}

QCheckBox {{ spacing: 8px; color: {C.TEXT}; }}
QCheckBox:disabled {{ color: {C.TEXT_FAINT}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {C.BORDER_STRONG};
                        background: {C.SURFACE_2}; }}
QCheckBox::indicator:hover {{ border-color: {C.ACCENT}; }}
QCheckBox::indicator:checked {{ background: {C.ACCENT}; border-color: {C.ACCENT}; {check} }}
QCheckBox::indicator:checked:disabled {{ background: {C.SURFACE_3}; border-color: {C.SURFACE_3}; }}

QSlider {{ min-height: 18px; }}
QSlider::groove:horizontal {{ height: 4px; background: {C.SURFACE_3}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {C.ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
                              background: #F2F2F5; border: 2px solid {C.SURFACE}; }}
QSlider::handle:horizontal:hover {{ background: #FFFFFF; border-color: {C.ACCENT}; }}
QSlider::sub-page:horizontal:disabled {{ background: {C.BORDER_STRONG}; }}
QSlider::handle:horizontal:disabled {{ background: {C.TEXT_FAINT}; }}

QProgressBar {{ background: {C.SURFACE_3}; border: none; border-radius: 3px; max-height: 6px;
                text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {C.ACCENT}; border-radius: 3px; }}

QTableWidget {{ background: {C.SURFACE_2}; border: 1px solid {C.BORDER}; border-radius: {S.RADIUS}px;
                gridline-color: {C.BORDER}; selection-background-color: {C.ACCENT_SOFT}; selection-color: {C.TEXT}; }}
QHeaderView::section {{ background: {C.SURFACE}; color: {C.TEXT_FAINT}; border: none;
                        border-bottom: 1px solid {C.BORDER}; padding: 6px 8px; font-weight: 600;
                        font-size: {T.CAPTION}px; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {C.BORDER_STRONG}; border-radius: 3px; min-height: 30px; margin: 2px 3px; }}
QScrollBar::handle:vertical:hover {{ background: #4A4E57; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {C.BORDER_STRONG}; border-radius: 3px; min-width: 30px; margin: 3px 2px; }}

QStatusBar {{ background: {C.SURFACE}; border-top: 1px solid {C.BORDER}; color: {C.TEXT_MUTED}; }}
QStatusBar::item {{ border: none; }}
QSplitter::handle {{ background: {C.BORDER}; }}
QMessageBox {{ background: {C.SURFACE}; }}
QMessageBox QLabel {{ color: {C.TEXT}; }}
QDialogButtonBox QPushButton {{ min-width: 76px; }}
"""


STYLESHEET = build_stylesheet()  # without image assets; apply_theme() uses the full version


def app_font() -> QFont:
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(FONT_SIZE)
    font.setHintingPreference(QFont.PreferNoHinting)
    return font


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(app_font())
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(C.BG))
    pal.setColor(QPalette.WindowText, QColor(C.TEXT))
    pal.setColor(QPalette.Base, QColor(C.SURFACE_2))
    pal.setColor(QPalette.AlternateBase, QColor(C.SURFACE))
    pal.setColor(QPalette.Text, QColor(C.TEXT))
    pal.setColor(QPalette.Button, QColor(C.SURFACE_2))
    pal.setColor(QPalette.ButtonText, QColor(C.TEXT))
    pal.setColor(QPalette.Highlight, QColor(C.ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor(C.SURFACE_2))
    pal.setColor(QPalette.ToolTipText, QColor(C.TEXT))
    pal.setColor(QPalette.PlaceholderText, QColor(C.TEXT_FAINT))
    pal.setColor(QPalette.Link, QColor(C.ACCENT_HOVER))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(C.TEXT_FAINT))
    app.setPalette(pal)
    try:
        assets = _asset_dir()
    except OSError:
        assets = None  # read-only profile: everything still works, checkboxes just lose the tick glyph
    app.setStyleSheet(build_stylesheet(assets))


def repolish(widget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()
