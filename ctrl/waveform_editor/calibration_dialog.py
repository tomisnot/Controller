"""Ordered, versioned calibration steps with typed parameter controls."""
from copy import deepcopy
import json

from PyQt5 import QtCore, QtWidgets as W

from .engine import TRANSFORMS, transform, validate_chain


class CalibrationDialog(W.QDialog):
    def __init__(self, chain, parent=None, envelope=False):
        super().__init__(parent)
        self.chain = deepcopy(chain)
        self.envelope = envelope
        self.selected = -1
        self.fields = {}
        self.setWindowTitle("有序校准链 · 包络" if envelope else "有序校准链 · 输出")
        self.resize(590, 330)
        root = W.QVBoxLayout(self)
        root.setContentsMargins(5, 5, 5, 5)
        root.setSpacing(3)
        top = W.QHBoxLayout()
        self.kind = W.QComboBox()
        for key, (title, _) in TRANSFORMS.items():
            if not envelope or key not in ("fir", "iq"):
                self.kind.addItem(title, key)
        top.addWidget(self.kind)
        for title, callback in (("添加", self.add), ("删除", self.remove),
                                ("↑", lambda: self.move(-1)), ("↓", lambda: self.move(1))):
            button = W.QPushButton(title)
            button.clicked.connect(callback)
            top.addWidget(button)
        root.addLayout(top)
        body = W.QHBoxLayout()
        self.list = W.QListWidget()
        self.list.setMaximumWidth(190)
        self.list.currentRowChanged.connect(self.select)
        body.addWidget(self.list)
        self.form_widget = W.QWidget()
        self.form = W.QFormLayout(self.form_widget)
        self.form.setContentsMargins(3, 0, 0, 0)
        self.form.setSpacing(3)
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form_widget)
        body.addWidget(scroll, 1)
        root.addLayout(body, 1)
        self.error = W.QLabel("从上到下执行；FIR 采用零初态，完整尾部计入输出")
        self.error.setWordWrap(True)
        root.addWidget(self.error)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.refresh(0)

    def collect(self):
        if self.selected < 0:
            return
        step = deepcopy(self.chain[self.selected])
        for key, field in self.fields.items():
            if isinstance(field, W.QCheckBox):
                step[key] = field.isChecked()
            elif key in ("name", "version"):
                step[key] = field.text()
            else:
                step[key] = json.loads(field.text())
        validate_chain([step], self.envelope)
        self.chain[self.selected] = step

    def select(self, index):
        try:
            self.collect()
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc))
            blocker = QtCore.QSignalBlocker(self.list)
            self.list.setCurrentRow(self.selected)
            del blocker
            return
        self.selected = index
        while self.form.rowCount():
            self.form.removeRow(0)
        self.fields = {}
        if index < 0:
            return
        for key, value in self.chain[index].items():
            if key == "kind":
                continue
            if isinstance(value, bool):
                field = W.QCheckBox()
                field.setChecked(value)
            else:
                field = W.QLineEdit(value if key in ("name", "version") else json.dumps(value))
                field.setToolTip("数组采用 JSON，例如 [0, 1]；多项式系数按常数项到高次项排列")
            self.fields[key] = field
            titles = {"name": "校准名称", "version": "版本", "enabled": "启用", "gain": "增益",
                      "offset": "偏置", "coefficients": "多项式系数", "points": "映射点 [输入,输出]",
                      "input_max": "输入满量程", "output_max": "输出满量程", "power": "输入为功率比例",
                      "matrix": "I/Q 2×2 矩阵", "taps": "FIR 系数", "low": "下限", "high": "上限"}
            self.form.addRow(titles.get(key, key), field)

    def refresh(self, index):
        self.selected = -1
        blocker = QtCore.QSignalBlocker(self.list)
        self.list.clear()
        for step in self.chain:
            self.list.addItem(("● " if step.get("enabled", True) else "○ ") + step.get("name", step["kind"]))
        del blocker
        self.list.setCurrentRow(min(index, len(self.chain) - 1))
        if not self.chain:
            self.select(-1)

    def change(self, action):
        try:
            self.collect()
            index = action()
            self.refresh(index)
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc))

    def add(self):
        def action():
            if len(self.chain) >= 32:
                raise ValueError("最多 32 个步骤")
            self.chain.append(transform(self.kind.currentData()))
            return len(self.chain) - 1
        self.change(action)

    def remove(self):
        if self.selected >= 0:
            index = self.selected
            self.change(lambda: (self.chain.pop(index), max(0, index - 1))[1])

    def move(self, delta):
        def action():
            index = self.selected
            target = min(max(0, index + delta), len(self.chain) - 1)
            if index >= 0:
                self.chain[index], self.chain[target] = self.chain[target], self.chain[index]
            return target
        self.change(action)

    def apply(self):
        try:
            self.collect()
            validate_chain(self.chain, self.envelope)
            self.accept()
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc))
