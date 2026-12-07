"""Light theme tokens and the application stylesheet.

Light background by request. Status colours are darker than a dark-theme palette so
they hold contrast on white, and every status also carries a glyph and text.
"""

from __future__ import annotations

# --- tokens ------------------------------------------------------------------ #
BG = "#f4f6f8"
PANEL = "#ffffff"
PANEL2 = "#eef1f5"
RAISE = "#e6eaf0"
LINE = "#dfe4ea"
LINE2 = "#c6ced8"
FG = "#1c2733"
MUTED = "#5d6b7a"
FAINT = "#8b97a5"
ACCENT = "#0f8a78"
ACCENT_SOFT = "#e3f4f1"

# status colours (projection only; see ctrl.workspace.evidence)
C_CONFLICT = "#c2620e"
C_FAILED = "#c93a37"
C_DRAFT = "#b8860b"
C_PENDING = "#1f6fd0"
C_MISMATCH = "#c93a37"
C_STALE = "#7b8794"
C_ACCEPTED = "#0e8f96"
C_CONFIRMED = "#1f9d57"
C_NEUTRAL = "#8b97a5"
C_AI = "#7a4fd0"

STATE_COLOR = {
    "conflict": C_CONFLICT, "failed": C_FAILED, "draft": C_DRAFT,
    "pending": C_PENDING, "mismatch": C_MISMATCH, "stale": C_STALE,
    "accepted": C_ACCEPTED, "confirmed": C_CONFIRMED, "neutral": C_NEUTRAL,
}

SEVERITY_COLOR = {"error": C_FAILED, "warning": C_CONFLICT, "info": C_PENDING}

# link colours
C_REF = "#1f6fd0"
C_TRIGGER = "#c47f1a"
C_CONFIG = "#8b97a5"
C_NEGATIVE = "#b8478f"

# twelve track colours, reused for blocks and channels
TRACK_COLORS = (
    "#c0392b", "#c47f1a", "#b5a017", "#3f9b4a", "#178a7c", "#1f6fd0",
    "#4b58c9", "#8a55c9", "#b8478f", "#6b7785", "#5f9b2e", "#1c93b5",
)

STYLE = f"""
QWidget {{ color: {FG}; font-size: 14px; }}
QMainWindow, QWidget#CanvasWindow {{ background: {BG}; }}
QMenuBar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
QMenuBar::item {{ padding: 4px 10px; }}
QMenuBar::item:selected {{ background: {ACCENT_SOFT}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE2}; }}
QMenu::item {{ padding: 4px 18px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
QToolBar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; spacing: 6px; padding: 3px 6px; }}
QToolBar QToolButton {{ padding: 4px 10px; border-radius: 4px; font-size: 14px; }}
QToolBar QToolButton:hover {{ background: {ACCENT_SOFT}; }}
QToolBar QToolButton:checked {{ background: {ACCENT_SOFT}; color: {ACCENT}; }}
QPushButton {{
    background: {PANEL}; border: 1px solid {LINE2}; border-radius: 5px;
    padding: 4px 12px; min-height: 24px;
}}
QPushButton:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {FAINT}; background: {PANEL2}; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #0b7264; }}
QPushButton#danger {{ border-color: #e0a5a4; color: {C_FAILED}; }}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background: {PANEL}; border: 1px solid {LINE2}; border-radius: 4px;
    padding: 3px 6px; min-height: 24px; selection-background-color: {ACCENT_SOFT};
}}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QHeaderView::section {{
    background: {PANEL2}; color: {MUTED}; border: 0; border-bottom: 1px solid {LINE};
    padding: 5px 7px; font-weight: 600; font-size: 13px;
}}
QTableWidget {{ background: {PANEL}; gridline-color: {LINE}; border: 1px solid {LINE}; }}
QTableWidget::item {{ padding: 4px 6px; }}
QTableWidget::item:selected {{ background: {ACCENT_SOFT}; color: {FG}; }}
QTreeWidget {{ background: {PANEL}; border: 1px solid {LINE}; }}
QTreeWidget::item {{ height: 26px; }}
QTreeWidget::item:selected {{ background: {ACCENT_SOFT}; color: {FG}; }}
QListWidget {{ background: {PANEL}; border: 1px solid {LINE}; }}
QListWidget::item {{ padding: 4px 6px; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {FG}; }}
QSplitter::handle {{ background: {LINE}; }}
QScrollBar:vertical {{ background: {PANEL2}; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #c3cfdc; border-radius: 6px; min-height: 26px; }}
QScrollBar:horizontal {{ background: {PANEL2}; height: 12px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #c3cfdc; border-radius: 6px; min-width: 26px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {PANEL}; color: {FG}; border: 1px solid {LINE2}; padding: 4px 6px; }}
QLabel#sectionTitle {{ font-size: 15px; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; font-size: 13px; }}
QWidget#statusStrip {{ background: {PANEL}; border-top: 1px solid {LINE}; }}
QWidget#sidePanel {{ background: {PANEL}; }}
QLabel#runMoment {{ font-size: 14px; }}
QLabel#runHint {{ color: {C_CONFLICT}; font-size: 13px; }}
"""


def state_color(state):
    return STATE_COLOR.get(state, C_NEUTRAL)
