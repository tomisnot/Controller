"""Task orchestration: chosen variables, value generators, and the pick switch."""
from __future__ import annotations

import ast
from copy import deepcopy
import math
import re

from PyQt5 import QtCore, QtWidgets

from ctrl import units

MAX_POINTS = 100_000
MAX_VALUES = 10_000
NUMERIC = {"number", "integer"}
TRUE = {"1", "true", "yes", "on", "是", "真"}
FALSE = {"0", "false", "no", "off", "否", "假"}
MODES = ("list", "linear", "log", "script")
DIRECTIONS = ("left", "right", "middle")


def storage_scale(display_unit, storage_unit):
    """How many storage units one value typed in the display unit is worth."""
    return units.to_base(1.0, display_unit) / units.to_base(1.0, storage_unit)


def parse_list(slot, text):
    """Return (values, error) from a comma/space separated list."""
    text = str(text or "").strip()
    if not text:
        return [], ""
    kind = str(slot.get("type") or "string")
    if kind in ("number", "integer"):
        tokens = [token for token in re.split(r"[,，\s]+", text) if token]
        try:
            values = [float(token) for token in tokens]
        except ValueError:
            return [], "需要数值"
        if kind == "integer":
            if any(not value.is_integer() for value in values):
                return [], "需要整数"
            return [int(value) for value in values], ""
        return values, ""
    if kind == "boolean":
        values = []
        for token in [item for item in re.split(r"[,，\s]+", text) if item]:
            lowered = token.lower()
            if lowered in TRUE:
                values.append(True)
            elif lowered in FALSE:
                values.append(False)
            else:
                return [], "需要 true/false"
        return values, ""
    return [item.strip() for item in re.split(r"[,，]", text) if item.strip()], ""


def offsets(count, direction):
    if direction == "right":
        return [-index for index in range(count)]
    if direction == "middle":
        return [-(index // 2) if index % 2 == 0 else index // 2 + 1 for index in range(count)]
    return list(range(count))


def _linspace(start, stop, count):
    count = int(count)
    if count < 1:
        raise ValueError("点数需要正整数")
    if count == 1:
        return [float(start)]
    return [float(start) + (float(stop) - float(start)) * index / (count - 1)
            for index in range(count)]


def _logspace(start, stop, count):
    start, stop = float(start), float(stop)
    if start <= 0 or stop <= 0:
        raise ValueError("对数范围需要正数")
    count = int(count)
    if count < 1:
        raise ValueError("点数需要正整数")
    if count == 1:
        return [start]
    ratio = (stop / start) ** (1 / (count - 1))
    return [start * ratio ** index for index in range(count)]


def _guard(node):
    allowed = (ast.Expression, ast.Constant, ast.List, ast.Tuple, ast.UnaryOp, ast.UAdd, ast.USub,
               ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
               ast.Call, ast.Name, ast.Load)
    if not isinstance(node, allowed):
        raise ValueError("只允许数字、四则运算和 range/linspace/logspace")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in ("range", "linspace", "logspace"):
            raise ValueError("只允许 range/linspace/logspace")
        if node.keywords:
            raise ValueError("不支持关键字参数")
    if isinstance(node, ast.Name) and node.id not in ("range", "linspace", "logspace"):
        raise ValueError(f"未知名字 {node.id}")


def evaluate(expression):
    """Evaluate a small numeric expression into a list of floats."""
    text = str(expression or "").strip()
    if not text:
        raise ValueError("表达式为空")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError("表达式语法错误") from exc
    for node in ast.walk(tree):
        _guard(node)
    namespace = {"range": range, "linspace": _linspace, "logspace": _logspace}
    result = eval(compile(tree, "<values>", "eval"), {"__builtins__": {}}, namespace)
    items = list(result) if isinstance(result, (list, tuple, range)) else [result]
    try:
        return [float(item) for item in items]
    except (TypeError, ValueError) as exc:
        raise ValueError("表达式需要产生数值") from exc


def generate(slot, mode, direction, start, step, count, expression, text):
    kind = str(slot.get("type") or "string")
    if kind not in NUMERIC:
        return parse_list(slot, text)
    if mode == "list":
        return parse_list(slot, text)
    if mode == "script":
        try:
            values = evaluate(expression)
        except ValueError as exc:
            return [], str(exc)
    else:
        try:
            count = int(str(count).strip())
            start = float(str(start).strip())
            step = float(str(step).strip())
        except (TypeError, ValueError):
            return [], "需要起点、步长和点数"
        if count <= 0:
            return [], "点数需要正整数"
        if count > MAX_VALUES:
            return [], f"单轴最多 {MAX_VALUES} 个值"
        if mode == "log" and (start <= 0 or step <= 0):
            return [], "对数的起点和比例需要正数"
        values = ([start + offset * step for offset in offsets(count, direction)]
                  if mode == "linear"
                  else [start * step ** offset for offset in offsets(count, direction)])
    if kind == "integer":
        if any(abs(value - round(value)) > 1e-9 for value in values):
            return [], "整数变量需要整数值"
        return [int(round(value)) for value in values], ""
    return values, ""


def _mode_button(text):
    button = QtWidgets.QPushButton(text)
    button.setCheckable(True)
    button.setObjectName("axisMode")
    button.setCursor(QtCore.Qt.PointingHandCursor)
    return button


def _short(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class AxisRow(QtWidgets.QFrame):
    """One variable: identity on the header, value generator in the body."""

    changed = QtCore.pyqtSignal()
    removeRequested = QtCore.pyqtSignal(str)

    def __init__(self, slot, axis=None, number=1, parent=None):
        super().__init__(parent)
        self.slot = slot
        self.path = slot.get("path", "")
        self._loading = True
        self._numeric = str(slot.get("type") or "string") in NUMERIC
        self._mode = "list"
        self._direction = "left"
        self._unit = str(slot.get("unit") or "")
        self._display_unit = str(slot.get("display_unit") or self._unit)
        self._scale = storage_scale(self._display_unit, self._unit) if self._numeric else 1.0
        axis = axis or {}
        self.setObjectName("axisRow")

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(6)

        header = QtWidgets.QHBoxLayout()
        self.expand_button = QtWidgets.QToolButton()
        self.expand_button.setCheckable(True)
        self.expand_button.setArrowType(QtCore.Qt.RightArrow)
        self.expand_button.setAutoRaise(True)
        self.expand_button.clicked.connect(self._toggle)
        header.addWidget(self.expand_button)
        index = QtWidgets.QLabel(str(number))
        index.setObjectName("axisIndex")
        index.setFixedWidth(18)
        header.addWidget(index)
        title = QtWidgets.QLabel(f"{slot.get('device', '')} · {slot.get('label') or self.path}")
        title.setObjectName("axisTitle")
        header.addWidget(title)
        path = QtWidgets.QLabel(self.path)
        path.setObjectName("axisPath")
        header.addWidget(path)
        self.unit_label = QtWidgets.QLabel(self._display_unit if self._numeric else "")
        self.unit_label.setObjectName("axisUnit")
        header.addWidget(self.unit_label)
        header.addStretch(1)
        self.status = QtWidgets.QLabel("")
        self.status.setObjectName("axisStatus")
        header.addWidget(self.status)
        remove = QtWidgets.QPushButton("移除")
        remove.setObjectName("axisRemove")
        remove.clicked.connect(lambda: self.removeRequested.emit(self.path))
        header.addWidget(remove)
        outer.addLayout(header)

        self.body = QtWidgets.QWidget()
        body = QtWidgets.QVBoxLayout(self.body)
        body.setContentsMargins(28, 0, 0, 0)
        body.setSpacing(6)

        modes = QtWidgets.QHBoxLayout()
        self.mode_buttons = {}
        if self._numeric:
            modes.addWidget(QtWidgets.QLabel("方式"))
            group = QtWidgets.QButtonGroup(self)
            for key, text in (("list", "列表"), ("linear", "线性"), ("log", "对数"), ("script", "表达式")):
                button = _mode_button(text)
                group.addButton(button)
                button.clicked.connect(lambda _checked=False, mode=key: self.set_mode(mode))
                modes.addWidget(button)
                self.mode_buttons[key] = button
        else:
            modes.addWidget(QtWidgets.QLabel("字符串/布尔只有列表"))
        modes.addStretch(1)
        body.addLayout(modes)

        self.direction_row = QtWidgets.QWidget()
        direction_layout = QtWidgets.QHBoxLayout(self.direction_row)
        direction_layout.setContentsMargins(0, 0, 0, 0)
        direction_layout.addWidget(QtWidgets.QLabel("方向"))
        self.direction_buttons = {}
        dgroup = QtWidgets.QButtonGroup(self)
        for key, text in (("left", "从左"), ("right", "从右"), ("middle", "中间向外")):
            button = _mode_button(text)
            dgroup.addButton(button)
            button.clicked.connect(lambda _checked=False, value=key: self._direction_changed(value))
            direction_layout.addWidget(button)
            self.direction_buttons[key] = button
        direction_layout.addStretch(1)
        body.addWidget(self.direction_row)

        self.list_edit = QtWidgets.QLineEdit()
        self.list_edit.setPlaceholderText("值，逗号或空格分隔")
        self.list_edit.textChanged.connect(self._changed)
        body.addWidget(self.list_edit)

        self.linear_widget = QtWidgets.QWidget()
        linear = QtWidgets.QHBoxLayout(self.linear_widget)
        linear.setContentsMargins(0, 0, 0, 0)
        self.start_edit = QtWidgets.QLineEdit()
        self.start_edit.setPlaceholderText("起点")
        self.step_edit = QtWidgets.QLineEdit()
        self.step_edit.setPlaceholderText("步长")
        self.count_edit = QtWidgets.QLineEdit()
        self.count_edit.setPlaceholderText("点数")
        for edit in (self.start_edit, self.step_edit, self.count_edit):
            edit.textChanged.connect(self._changed)
        linear.addWidget(self.start_edit)
        linear.addWidget(self.step_edit)
        linear.addWidget(self.count_edit)
        body.addWidget(self.linear_widget)

        self.script_edit = QtWidgets.QLineEdit()
        self.script_edit.setPlaceholderText("linspace(1, 3, 5) / range(1, 5)")
        self.script_edit.textChanged.connect(self._changed)
        body.addWidget(self.script_edit)

        self.preview = QtWidgets.QLabel("")
        self.preview.setObjectName("axisPreview")
        body.addWidget(self.preview)
        outer.addWidget(self.body)

        self.mode_buttons and self._restore(axis)
        if not self._numeric:
            self.list_edit.setText(", ".join(str(value) for value in (axis.get("values") or [])))
            self.direction_row.hide()
            self.linear_widget.hide()
            self.script_edit.hide()
        self._loading = False
        self._refresh()
        self.set_expanded(not axis.get("values"))

    def _restore(self, axis):
        if not self._numeric:
            return
        mode = axis.get("mode", "list")
        values = [float(value) / self._scale for value in (axis.get("values") or [])]
        self.list_edit.setText(", ".join(_short(value) for value in values)
                               if mode == "list" else "")
        for edit, key in ((self.start_edit, "start"), (self.step_edit, "step")):
            if axis.get(key) is not None:
                edit.setText(_short(float(axis[key]) / self._scale))
        if axis.get("count") is not None:
            self.count_edit.setText(str(axis["count"]))
        self.script_edit.setText(axis.get("expression") or "")
        self._set_direction(axis.get("direction", "left"))
        self.set_mode(mode)

    def _toggle(self):
        self.set_expanded(self.expand_button.isChecked())

    def set_expanded(self, on):
        self.expand_button.setChecked(bool(on))
        self.expand_button.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)
        self.body.setVisible(bool(on))

    def set_mode(self, mode):
        self._mode = mode if mode in MODES else "list"
        for key, button in self.mode_buttons.items():
            button.setChecked(key == self._mode)
        self.list_edit.setVisible(self._mode == "list")
        self.linear_widget.setVisible(self._mode in ("linear", "log"))
        self.script_edit.setVisible(self._mode == "script")
        self.direction_row.setVisible(self._mode in ("linear", "log"))
        self.step_edit.setPlaceholderText("比例" if self._mode == "log" else "步长")
        self._touch()

    def _set_direction(self, direction):
        self._direction = direction if direction in DIRECTIONS else "left"
        for key, button in self.direction_buttons.items():
            button.setChecked(key == self._direction)

    def _direction_changed(self, direction):
        self._set_direction(direction)
        self._touch()

    def _changed(self):
        if not self._loading:
            self._touch()

    def _touch(self):
        self._refresh()
        if not self._loading:
            self.changed.emit()

    def _display_values(self):
        """Values as typed, in the display unit shown next to the row."""
        return generate(self.slot, self._mode, self._direction,
                        self.start_edit.text(), self.step_edit.text(), self.count_edit.text(),
                        self.script_edit.text(), self.list_edit.text())

    def values(self):
        """Values as applied, in the storage unit the snapshot declares."""
        values, error = self._display_values()
        if not self._numeric or error or not values or self._scale == 1:
            return values, error
        return [value * self._scale for value in values], ""

    def axis(self):
        values, error = self.values()
        if error or not values:
            return None, error
        axis = {"path": self.path, "mode": self._mode, "direction": self._direction,
                "values": values, "unit": self._unit}
        if self._display_unit and self._display_unit != self._unit:
            axis["display_unit"] = self._display_unit
        if self._mode in ("linear", "log"):
            try:
                axis.update(start=float(self.start_edit.text()) * self._scale,
                            step=float(self.step_edit.text()) * self._scale,
                            count=int(self.count_edit.text()))
            except ValueError:
                pass
        if self._mode == "script":
            axis["expression"] = self.script_edit.text().strip()
        return axis, ""

    def _refresh(self):
        values, error = self._display_values()
        suffix = f" {self._display_unit}" if self._numeric and self._display_unit else ""
        if error:
            self.status.setText(error)
            self.status.setStyleSheet("color:#c0392b")
            self.preview.setText("")
            return
        if not values:
            self.status.setText("未设置")
            self.status.setStyleSheet("color:#888")
            self.preview.setText("")
            return
        self.status.setText(f"{len(values)} 个值")
        self.status.setStyleSheet("color:#2e7d32")
        head = ", ".join(_short(value) for value in values[:6])
        self.preview.setText(f"预览：{head}{' …' if len(values) > 6 else ''}{suffix}")


class TaskPage(QtWidgets.QWidget):
    """Top-level page next to device configuration and device management."""

    pickToggled = QtCore.pyqtSignal(bool)
    planChanged = QtCore.pyqtSignal(list)
    removeRequested = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(24, 24, 24, 24)
        box.setSpacing(10)

        top = QtWidgets.QHBoxLayout()
        self.pick_button = QtWidgets.QPushButton("选取扫描参数")
        self.pick_button.setObjectName("taskPick")
        self.pick_button.setCheckable(True)
        self.pick_button.setFixedWidth(150)
        self.pick_button.setToolTip("进入选取态后点设备块里的一个参数；Esc 退出")
        self.pick_button.toggled.connect(self.pickToggled)
        top.addWidget(self.pick_button)
        self.combination = QtWidgets.QLabel("组合：笛卡尔积")
        self.combination.setObjectName("taskCombination")
        top.addWidget(self.combination)
        self.summary = QtWidgets.QLabel("没有选择变量")
        self.summary.setObjectName("taskSummary")
        top.addWidget(self.summary)
        top.addStretch(1)
        box.addLayout(top)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.container = QtWidgets.QWidget()
        self.rows_layout = QtWidgets.QVBoxLayout(self.container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(6)
        self.rows_layout.addStretch(1)
        self.scroll.setWidget(self.container)
        box.addWidget(self.scroll, 1)

        self.empty = QtWidgets.QLabel("还没有扫描变量。点上方按钮，到设备配置页点一个值。")
        self.empty.setObjectName("taskEmpty")
        self.empty.setAlignment(QtCore.Qt.AlignCenter)
        box.addWidget(self.empty)

        self.setStyleSheet("""
            QFrame#axisRow { background:#ffffff; border:1px solid #dfe3e8; border-radius:6px; }
            QLabel#axisTitle { font-size:16px; font-weight:600; }
            QLabel#axisIndex { font-size:15px; color:#7a8794; font-weight:600; }
            QLabel#axisPath { font-size:13px; color:#7a8794; }
            QLabel#axisUnit { font-size:13px; color:#b8860b; }
            QLabel#axisStatus { font-size:15px; }
            QLabel#axisPreview { font-size:14px; color:#33414f; }
            QPushButton#axisMode { font-size:15px; padding:3px 10px; border:1px solid #cfd6dd;
                                   border-radius:4px; background:#f7f9fa; }
            QPushButton#axisMode:checked { background:#e8f0fe; border-color:#3b82f6; color:#1a56db; }
            QPushButton#axisRemove { font-size:14px; color:#c0392b; border:none; }
            QLabel#taskEmpty { font-size:16px; color:#7a8794; }
            QLabel#taskSummary { font-size:16px; color:#33414f; font-weight:600; }
            QLabel#taskResult { font-size:14px; }
        """)

        self.rows = []
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._emit_plan)

    def set_picking(self, on):
        self.pick_button.blockSignals(True)
        self.pick_button.setChecked(bool(on))
        self.pick_button.setText("退出选取" if on else "选取扫描参数")
        self.pick_button.blockSignals(False)

    def set_slots(self, slots, axes=None):
        known = {axis.get("path"): axis for axis in (axes or [])}
        while self.rows_layout.count() > 1:
            item = self.rows_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.rows = []
        for index, slot in enumerate(slots):
            row = AxisRow(slot, known.get(slot.get("path")), index + 1)
            row.changed.connect(self._schedule)
            row.removeRequested.connect(self.removeRequested)
            self.rows_layout.insertWidget(index, row)
            self.rows.append(row)
        self.empty.setVisible(not slots)
        self._emit_plan()

    def flush(self):
        if self._timer.isActive():
            self._timer.stop()
        self._emit_plan()

    def set_problems(self, problems):
        """Address problems override the generator status; clearing restores it."""
        reasons = {path: reason for path, reason in problems}
        for row in self.rows:
            reason = reasons.get(row.path)
            if reason:
                row.status.setText(reason)
                row.status.setStyleSheet("color:#c0392b")
            else:
                row._refresh()

    def _schedule(self):
        self._timer.start()

    def _emit_plan(self):
        axes, errors, total = [], 0, 1
        for row in self.rows:
            axis, error = row.axis()
            if error:
                errors += 1
                row.status.setText(error)
                row.status.setStyleSheet("color:#c0392b")
            elif axis:
                axes.append(axis)
                total *= len(axis["values"])
        if errors:
            self.summary.setText("有未完成的扫描值")
        elif not axes:
            self.summary.setText("1 点（不扫描）")
        elif total > MAX_POINTS:
            self.summary.setText(f"{len(axes)} 个轴 · {total} 点，超出上限")
        else:
            self.summary.setText(f"{len(axes)} 个轴 · {total} 点")
        self.planChanged.emit(axes)

