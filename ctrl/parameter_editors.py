"""Editors for a simple device parameter, chosen by value kind and widget hint."""
from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets


def format_value(value):
    """Numbers read as compact scientific text; everything else as-is."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return "0" if value == 0 else f"{value:.6g}"
    return str(value)


class ParameterEditor:
    """One widget plus the two operations the block needs."""

    def __init__(self, widget, getter, setter):
        self.widget = widget
        self._get = getter
        self._set = setter

    def value(self):
        return self._get()

    def set_value(self, value):
        self._set(value)

    def set_read_only(self, flag):
        if isinstance(self.widget, QtWidgets.QLineEdit):
            self.widget.setReadOnly(flag)
        else:
            self.widget.setEnabled(not flag)


def _text_dialog(parent, title, text, *, rich):
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(520, 340)
    box = QtWidgets.QVBoxLayout(dialog)
    editor = QtWidgets.QTextEdit()
    if rich:
        editor.setAcceptRichText(True)
        editor.setHtml(text)
    else:
        editor.setAcceptRichText(False)
        editor.setPlainText(text)
    box.addWidget(editor)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok
                                         | QtWidgets.QDialogButtonBox.Cancel)
    box.addWidget(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    dialog.text = lambda: editor.toHtml() if rich else editor.toPlainText()
    return dialog


def make_editor(profile, value, *, on_change=None, on_commit=None, parent=None):
    """Build the widget for one parameter; returns a ParameterEditor."""
    hint = profile.widget or "auto"
    if hint == "auto":
        if profile.choices:
            hint = "combo"
        elif profile.kind == "boolean":
            hint = "boolean"
        elif profile.kind in ("number", "integer"):
            hint = "scientific"
        elif profile.kind == "samples":
            hint = "multiline"
        else:
            hint = "line"

    if hint in ("line", "scientific"):
        field = QtWidgets.QLineEdit(format_value(value) if profile.kind != "string" else str(value or ""))
        field.setObjectName("deviceBlockField")
        if profile.kind == "integer":
            field.setValidator(QtGui.QIntValidator(-2 ** 31, 2 ** 31 - 1, field))
        elif profile.kind == "number":
            validator = QtGui.QDoubleValidator(field)
            validator.setNotation(QtGui.QDoubleValidator.ScientificNotation)
            field.setValidator(validator)
        field.textEdited.connect(lambda text: on_change and on_change(text))
        field.returnPressed.connect(lambda: on_commit and on_commit())
        return ParameterEditor(field, field.text,
                               lambda item: field.setText(
                                   format_value(item) if profile.kind != "string" else str(item or "")))

    if hint == "combo":
        combo = QtWidgets.QComboBox()
        combo.setObjectName("deviceBlockField")
        combo.addItems([str(item) for item in profile.choices])
        combo.setCurrentText(format_value(value))
        combo.activated.connect(lambda _index: on_commit and on_commit())
        return ParameterEditor(combo, combo.currentText,
                               lambda item: combo.setCurrentText(format_value(item)))

    if hint == "boolean":
        check = QtWidgets.QCheckBox()
        check.setObjectName("deviceBlockField")
        check.setChecked(bool(value))
        check.toggled.connect(lambda _state: on_commit and on_commit())

        def set_checked(item):
            check.blockSignals(True)
            check.setChecked(bool(item))
            check.blockSignals(False)

        return ParameterEditor(check, check.isChecked, set_checked)

    if hint == "color":
        button = QtWidgets.QPushButton()
        button.setObjectName("deviceBlockField")
        state = {"value": str(value or "#ffffff")}

        def paint():
            button.setText(state["value"])
            button.setStyleSheet("background:" + state["value"] + ";")

        def choose():
            colour = QtWidgets.QColorDialog.getColor(QtGui.QColor(state["value"]), button, "选择颜色")
            if colour.isValid():
                state["value"] = colour.name()
                paint()
                on_commit and on_commit()

        button.clicked.connect(choose)
        paint()
        return ParameterEditor(button, lambda: state["value"],
                               lambda item: (state.update(value=str(item or "")), paint()))

    if hint in ("multiline", "richtext"):
        rich = hint == "richtext"
        button = QtWidgets.QPushButton("编辑…")
        button.setObjectName("deviceBlockField")
        state = {"value": str(value or "")}

        def summary():
            text = "富文本" if rich else state["value"].replace(chr(10), " ")[:24]
            button.setText(text or "编辑…")

        def edit():
            dialog = _text_dialog(button, profile.label, state["value"], rich=rich)
            if dialog.exec_() == QtWidgets.QDialog.Accepted:
                state["value"] = dialog.text()
                summary()
                on_commit and on_commit()

        button.clicked.connect(edit)
        summary()
        return ParameterEditor(button, lambda: state["value"],
                               lambda item: (state.update(value=str(item or "")), summary()))

    raise ValueError(f"未知参数控件 {hint}")
