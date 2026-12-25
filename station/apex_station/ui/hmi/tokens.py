"""Design tokens and the Qt style sheet for the APEx station HMI (High-Performance HMI, ISA-101 spirit).

Rules that keep the screens calm (follow them in every new widget):

* **Neutral by default.** Surfaces are layered near-black / deep navy; structure (borders, map walls,
  idle icons) is steel blue. Nothing is bright unless it means something.
* **Electric blue = act / robot.** Primary buttons, the selection, the robot and its planned path.
* **Status colours only for status.** OK green, warning amber, alarm red, offline grey. A healthy system
  shows almost no colour, so a problem stands out at once. Zone colours (team drawing) are muted fills.
* **Tabular numbers** everywhere (values and times do not jump), 4 px spacing grid, 10 px panel radius.
* **Restrained motion**: 120-180 ms fades/slides, never looping animation except an active alarm.

Every colour lives here; widgets read tokens, never hard-coded hex values.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Palette:
    # surfaces, darkest (window) to most raised
    bg: str = "#06090e"
    chrome: str = "#0a0f17"          # top bar, tab strip
    surface: str = "#0d1420"         # panels
    raised: str = "#121c2b"          # cards inside panels, table headers
    raised_2: str = "#172437"        # inputs, hover
    overlay: str = "#1c2b42"         # menus, tooltips, pressed
    # lines
    border: str = "#1a2638"
    border_strong: str = "#26374f"
    # structure (steel blue)
    steel: str = "#4d6b8e"
    steel_dim: str = "#2a3f5a"
    steel_light: str = "#86a2c4"
    # text
    text: str = "#dfe7f1"
    text_2: str = "#9cadc2"
    text_3: str = "#63768e"
    # action / robot (electric blue)
    accent: str = "#2d8cff"
    accent_hover: str = "#56a3ff"
    accent_dim: str = "#163a66"
    robot: str = "#38a9ff"
    # status
    ok: str = "#25b06d"
    warn: str = "#f0a43a"
    alarm: str = "#ee4747"
    offline: str = "#56677d"
    info: str = "#3c9fd6"
    # map
    map_bg: str = "#070c13"
    map_floor: str = "#0d1624"
    map_grid: str = "#132033"
    map_wall: str = "#3f5c80"
    map_furniture: str = "#142033"
    map_furniture_edge: str = "#1e2e45"
    map_route: str = "#2f4766"
    map_keepout: str = "#3a2e1a"


P = Palette()

# zone colours from the team drawing (zones.yaml "color"), muted so they never read as alarms
ZONE = {
    "green": "#3fb27f", "blue": "#4f86f7", "red": "#d9707a", "magenta": "#c46fd6", "grey": "#7d8da2",
    "orange": "#d99a4e", "cyan": "#4fb8c9", "yellow": "#c9b64f",
}

# status words -> status colour (orders, robot steps, cell modes, links)
STATUS = {
    "ok": P.ok, "warn": P.warn, "alarm": P.alarm, "offline": P.offline, "info": P.info, "accent": P.accent,
    # orders
    "Pending": P.warn, "Approved": P.text_2, "Queued": P.text_2, "Loading": P.accent, "InTransit": P.accent,
    "In transit": P.accent, "Delivered": P.ok, "Closed": P.text_3, "Cancelled": P.offline,
    # robot steps
    "IDLE": P.text_2, "FAULT": P.alarm, "LOAD_SHORTFALL": P.alarm, "OFFLINE": P.offline,
    "AWAIT_RECEIPT": P.warn, "AWAIT_RETURN_CONFIRM": P.warn,
}

SPACE = 4          # grid unit (px)
RADIUS = 10        # panels
RADIUS_SM = 6      # controls
MOTION_MS = 160    # standard transition

FONT_CANDIDATES = ["Inter", "Segoe UI Variable Text", "Segoe UI", "Roboto", "Noto Sans", "DejaVu Sans"]
MONO_CANDIDATES = ["JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Monospace"]


def _pick(cands: list[str], fallback: str) -> str:
    fams = set(QFontDatabase.families())
    return next((c for c in cands if c in fams), fallback)


def ui_font(size: float = 10.0, weight: QFont.Weight = QFont.Normal) -> QFont:
    """The UI sans-serif with tabular (fixed-width) digits."""
    f = QFont(_pick(FONT_CANDIDATES, QApplication.font().family()))
    f.setPointSizeF(size)
    f.setWeight(weight)
    try:
        f.setFeature(QFont.Tag("tnum"), 1)           # Qt >= 6.7
    except (AttributeError, TypeError):
        pass
    return f


def mono_font(size: float = 9.0) -> QFont:
    f = QFont(_pick(MONO_CANDIDATES, "Monospace"))
    f.setPointSizeF(size)
    f.setStyleHint(QFont.Monospace)
    return f


def alpha(color: str, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(a)
    return c


def rgba(color: str, a: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a:.3f})"


def stylesheet(font: str) -> str:
    p = P
    return f"""
* {{ font-family: "{font}"; }}
QWidget {{ background: transparent; color: {p.text}; font-size: 10pt; }}
QMainWindow, #Root {{ background: {p.bg}; }}
QToolTip {{ background: {p.overlay}; color: {p.text}; border: 1px solid {p.border_strong}; padding: 6px 8px;
            border-radius: 6px; }}

/* ---------- top bar + tab strip ---------- */
#TopBar {{ background: {p.chrome}; border-bottom: 1px solid {p.border}; }}
#TopBar QLabel#Brand {{ font-size: 13pt; font-weight: 700; letter-spacing: 0.5px; }}
#TopBar QLabel#BrandSub {{ color: {p.text_3}; font-size: 8pt; letter-spacing: 1.5px; }}
#TopBar QLabel#Clock {{ font-size: 13pt; font-weight: 600; }}
#TopBar QLabel#Date {{ color: {p.text_3}; font-size: 8.5pt; }}
#TabStrip {{ background: {p.chrome}; border-bottom: 1px solid {p.border}; }}
#TabStrip QPushButton#Tab {{
    background: transparent; color: {p.text_2}; border: none; border-bottom: 2px solid transparent;
    padding: 10px 18px 9px 18px; font-size: 10.5pt; font-weight: 500; border-radius: 0;
}}
#TabStrip QPushButton#Tab:hover {{ color: {p.text}; }}
#TabStrip QPushButton#Tab:checked {{ color: {p.text}; border-bottom: 2px solid {p.accent}; font-weight: 600; }}

/* ---------- panels ---------- */
QFrame#Panel {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: {RADIUS}px; }}
QFrame#Card {{ background: {p.raised}; border: 1px solid {p.border}; border-radius: 8px; }}
QFrame#Card:hover {{ border-color: {p.border_strong}; }}
QFrame#Card[selected="true"] {{ border-color: {p.accent}; }}
QLabel#PanelTitle {{ color: {p.text_2}; font-size: 8.5pt; font-weight: 600; letter-spacing: 1.2px; }}
QLabel#H1 {{ font-size: 15pt; font-weight: 600; }}
QLabel#H2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#Value {{ font-size: 18pt; font-weight: 600; }}
QLabel#Muted {{ color: {p.text_2}; }}
QLabel#Faint {{ color: {p.text_3}; font-size: 9pt; }}
QLabel#Caption {{ color: {p.text_3}; font-size: 8.5pt; font-weight: 600; letter-spacing: 1px; }}
QFrame#Divider {{ background: {p.border}; max-height: 1px; min-height: 1px; border: none; }}

/* ---------- inputs ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: {p.raised_2}; border: 1px solid {p.border_strong}; border-radius: {RADIUS_SM}px;
    padding: 6px 10px; selection-background-color: {p.accent_dim};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {p.accent}; }}
QLineEdit#Search {{ padding-left: 32px; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {p.overlay}; border: 1px solid {p.border_strong};
                               selection-background-color: {p.accent_dim}; outline: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {p.border_strong}; border-radius: 4px;
                        background: {p.raised_2}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; }}

/* ---------- buttons ---------- */
QPushButton {{
    background: {p.raised_2}; color: {p.text}; border: 1px solid {p.border_strong}; border-radius: {RADIUS_SM}px;
    padding: 7px 14px; font-weight: 500;
}}
QPushButton:hover {{ background: {p.overlay}; border-color: {p.steel_dim}; }}
QPushButton:pressed {{ background: {p.border_strong}; }}
QPushButton:disabled {{ color: {p.text_3}; background: {p.surface}; border-color: {p.border}; }}
QPushButton[variant="primary"] {{ background: {p.accent}; border-color: {p.accent}; color: white; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {p.accent_hover}; border-color: {p.accent_hover}; }}
QPushButton[variant="primary"]:disabled {{ background: {p.accent_dim}; border-color: {p.accent_dim}; color: {p.text_2}; }}
QPushButton[variant="ghost"] {{ background: transparent; border-color: transparent; color: {p.text_2}; }}
QPushButton[variant="ghost"]:hover {{ background: {p.raised_2}; color: {p.text}; }}
QPushButton[variant="danger"] {{ background: transparent; border-color: {rgba(p.alarm, .6)}; color: {p.alarm}; }}
QPushButton[variant="danger"]:hover {{ background: {p.alarm}; color: white; }}
QPushButton[variant="danger"]:disabled {{ border-color: {p.border}; color: {p.text_3}; background: transparent; }}
QPushButton[variant="stop"] {{
    background: {p.alarm}; border: 1px solid #ff7b7b; color: white; font-weight: 800; letter-spacing: 2px;
    font-size: 10.5pt; padding: 8px 18px; border-radius: 8px;
}}
QPushButton[variant="stop"]:hover {{ background: #ff5c5c; }}
QPushButton[variant="big"] {{ background: {p.accent}; border-color: {p.accent}; color: white; font-weight: 700;
                              font-size: 12pt; padding: 12px 20px; border-radius: 8px; }}
QPushButton[variant="big"]:hover {{ background: {p.accent_hover}; }}
QPushButton[variant="big"]:disabled {{ background: {p.accent_dim}; border-color: {p.accent_dim}; color: {p.text_2}; }}
QPushButton[variant="seg"] {{ background: transparent; border: none; border-radius: 5px; padding: 6px 12px;
                              color: {p.text_2}; }}
QPushButton[variant="seg"]:checked {{ background: {p.overlay}; color: {p.text}; font-weight: 600; }}
QPushButton[variant="chip"] {{ background: {p.raised}; border: 1px solid {p.border_strong}; border-radius: 14px;
                               padding: 5px 12px; color: {p.text_2}; }}
QPushButton[variant="chip"]:checked {{ background: {p.accent_dim}; border-color: {p.accent}; color: {p.text}; }}
QPushButton[variant="sub"] {{ background: transparent; border: none; border-radius: 6px; padding: 7px 14px;
                              color: {p.text_2}; font-weight: 500; }}
QPushButton[variant="sub"]:hover {{ color: {p.text}; background: {p.raised}; }}
QPushButton[variant="sub"]:checked {{ color: {p.text}; background: {p.raised_2}; font-weight: 600; }}
QFrame#Segmented {{ background: {p.raised}; border: 1px solid {p.border}; border-radius: 7px; }}

/* ---------- tables / lists ---------- */
QTableView, QTreeView, QListWidget, QListView {{
    background: {p.surface}; alternate-background-color: {p.raised}; border: none; border-radius: 6px;
    gridline-color: transparent; selection-background-color: {p.accent_dim}; selection-color: {p.text};
    outline: none;
}}
QTableView::item, QListWidget::item {{ padding: 5px 8px; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: {p.surface}; color: {p.text_3}; padding: 7px 8px; border: none;
    border-bottom: 1px solid {p.border}; font-size: 8.5pt; font-weight: 600;
}}
QTableCornerButton::section {{ background: {p.surface}; border: none; }}

/* ---------- misc ---------- */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border_strong}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border_strong}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{ background: {p.raised_2}; border: none; border-radius: 3px; max-height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {p.steel_light}; border-radius: 3px; }}
QSplitter::handle {{ background: transparent; }}
QMenu {{ background: {p.overlay}; border: 1px solid {p.border_strong}; padding: 4px; border-radius: 8px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {p.accent_dim}; }}
QDialog, QMessageBox {{ background: {p.surface}; }}
QFrame#Toast {{ border-radius: 8px; border: 1px solid {p.border_strong}; background: {p.overlay}; }}
"""


def apply_theme(app: QApplication) -> None:
    """Fusion style + palette + style sheet + the tabular-digit UI font for the whole app."""
    app.setStyle("Fusion")
    font = ui_font(10)
    app.setFont(font)
    pal = QPalette()
    for role, color in (
        (QPalette.Window, P.bg), (QPalette.WindowText, P.text), (QPalette.Base, P.surface),
        (QPalette.AlternateBase, P.raised), (QPalette.Text, P.text), (QPalette.Button, P.raised_2),
        (QPalette.ButtonText, P.text), (QPalette.Highlight, P.accent_dim), (QPalette.HighlightedText, P.text),
        (QPalette.ToolTipBase, P.overlay), (QPalette.ToolTipText, P.text), (QPalette.PlaceholderText, P.text_3),
    ):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(font.family()))
