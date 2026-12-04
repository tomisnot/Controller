"""Small shared UI kit for the TTL views: palette, QSS and tiny helpers."""
from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

INK = "#22324a"
MUTED = "#728097"
ACCENT = "#168779"
WARN = "#b3261e"
GRID = "#e4eaf2"

CHANNEL_COLORS = (
    "#00595c", "#b31a1a", "#6a1f7a", "#2647c9",
    "#333333", "#c26a00", "#0f8f3c", "#5c5c00",
    "#0b6f8a", "#8a2b5c", "#4a6b00", "#5b4b8a",
    "#7a1f1f", "#1f6b4a", "#6b5a1f", "#3f3f3f",
)

STYLE = f"""
QWidget#TTLEditor {{ background: #f4f7fb; color: {INK}; }}
QWidget#TTLView {{ background: white; }}
QLabel {{ color: #344660; background: transparent; }}
QLabel#eyebrow {{ color: {ACCENT}; font-size: 11px; font-weight: 700; }}
QLabel#sectionTitle {{ color: #172b45; font-size: 15px; font-weight: 600; }}
QLabel#hint {{ color: {MUTED}; font-size: 11px; }}
QLabel#metric {{ color: #1a354e; font-size: 12px; font-weight: 600; }}
QLabel#warning {{ color: {WARN}; font-size: 12px; }}
QFrame#card {{ background: white; border: 1px solid #e1e7ef; border-radius: 8px; }}
QLineEdit, QComboBox, QSpinBox {{
    color: #263b54; background: white; border: 1px solid #d4deea;
    border-radius: 4px; padding: 3px 6px; min-height: 18px;
    selection-background-color: #c6eee7;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {ACCENT}; }}
QPushButton {{
    color: #314761; background: white; border: 1px solid #d4deea;
    border-radius: 5px; padding: 4px 10px;
}}
QPushButton:hover {{ background: #eaf5f3; border-color: #64b4a8; }}
QPushButton:checked {{ background: {ACCENT}; color: white; border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #a5afbd; background: #f1f4f8; }}
QTableWidget {{
    background: white; border: 1px solid #d9e2ec; gridline-color: {GRID};
    selection-background-color: #d9ecff; selection-color: {INK};
}}
QHeaderView::section {{ background: #eef3f8; color: #51647b; border: 0; padding: 4px; }}
QToolTip {{ color: {INK}; background: white; border: 1px solid #d4deea; padding: 3px; }}
QScrollBar:vertical {{ background: #f0f4f8; width: 12px; }}
QScrollBar::handle:vertical {{ background: #c3cfdc; border-radius: 6px; min-height: 24px; }}
QSplitter::handle {{ background: {GRID}; }}
"""


def channel_color(index: int) -> QtGui.QColor:
    return QtGui.QColor(CHANNEL_COLORS[index % len(CHANNEL_COLORS)])


def label(text: str, name: str = "") -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


def button(text: str, callback=None, tooltip: str = "",
           checkable: bool = False) -> QtWidgets.QPushButton:
    widget = QtWidgets.QPushButton(text)
    if callback is not None:
        widget.clicked.connect(callback)
    if tooltip:
        widget.setToolTip(tooltip)
    widget.setCheckable(checkable)
    return widget


def hint(text: str) -> QtWidgets.QLabel:
    widget = label(text, "hint")
    widget.setWordWrap(True)
    return widget


def row_layout(spacing: int = 6) -> QtWidgets.QHBoxLayout:
    box = QtWidgets.QHBoxLayout()
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(spacing)
    return box


def pen(color: str, width: float = 1.0, dashed: bool = False) -> QtGui.QPen:
    item = QtGui.QPen(QtGui.QColor(color))
    item.setWidthF(width)
    if dashed:
        item.setStyle(QtCore.Qt.DashLine)
    return item
