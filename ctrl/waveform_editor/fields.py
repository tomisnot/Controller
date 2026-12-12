"""Widgets for one TASK parameter declaration (shared by page and dialog)."""
from PyQt5 import QtCore, QtWidgets


def make_field(field, value, *, readonly=False):
    kind = field["type"]
    if kind == "boolean":
        widget = QtWidgets.QCheckBox()
        widget.setChecked(bool(value))
        if readonly:
            widget.setEnabled(False)
    elif kind == "enum":
        widget = QtWidgets.QComboBox()
        widget.addItems(field["choices"])
        widget.setCurrentText(str(value))
        if readonly:
            widget.setEnabled(False)
    else:
        widget = QtWidgets.QLineEdit()
        widget.setText(str(value))
        widget.setReadOnly(readonly)
    widget.setToolTip(field.get("description", field["key"]))
    return widget


def read_field(field, widget):
    kind = field["type"]
    if kind == "boolean":
        return widget.isChecked()
    if kind == "enum":
        return widget.currentText()
    text = widget.text().strip()
    if kind == "integer":
        return int(text)
    return float(text)


def write_field(widget, value):
    blocked = widget.blockSignals(True)
    if isinstance(widget, QtWidgets.QCheckBox):
        widget.setChecked(bool(value))
    elif isinstance(widget, QtWidgets.QComboBox):
        widget.setCurrentText(str(value))
    else:
        widget.setText(str(value))
    widget.blockSignals(blocked)


def field_row(field, widget, *, transparent=False):
    row = QtWidgets.QHBoxLayout()
    row.setSpacing(4)
    caption = QtWidgets.QLabel(field["label"])
    caption.setTextFormat(QtCore.Qt.PlainText)
    if transparent:
        caption.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
    row.addWidget(caption)
    row.addWidget(widget, 1)
    if field.get("unit"):
        unit = QtWidgets.QLabel(field["unit"])
        unit.setTextFormat(QtCore.Qt.PlainText)
        if transparent:
            unit.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        row.addWidget(unit)
    return row
