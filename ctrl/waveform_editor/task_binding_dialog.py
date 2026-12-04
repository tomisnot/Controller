"""Optional UI adapter for explicitly loading/updating an existing device registry."""
from pathlib import Path
from PyQt5 import QtWidgets as W, QtCore
from .task_bindings import RegistryTaskBindings


class TaskBindingDialog(W.QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor, self.bindings = editor, editor.bindings
        self.setWindowTitle("设备与任务关联")
        self.resize(540, 210)
        form = W.QFormLayout(self)
        row = W.QHBoxLayout()
        self.path = W.QLineEdit(str(self.bindings.registry.path) if self.bindings else "")
        row.addWidget(self.path, 1)
        browse = W.QPushButton("选择…")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)
        form.addRow("注册表", row)
        self.devices = W.QComboBox()
        form.addRow("设备", self.devices)
        self.slot = W.QLineEdit(editor.slot)
        form.addRow("任务槽位 / 通道", self.slot)
        self.info = W.QLabel("关联只保存任务代码引用；当前参数随波形方案保存。")
        self.info.setTextFormat(QtCore.Qt.PlainText)
        self.info.setWordWrap(True)
        form.addRow(self.info)
        actions = W.QHBoxLayout()
        for title, callback in (("载入 / 刷新注册表", self.reload), ("载入关联任务", self.load), ("更新关联", self.bind)):
            button = W.QPushButton(title)
            button.clicked.connect(lambda checked=False, fn=callback: self.guard(fn))
            actions.addWidget(button)
        form.addRow(actions)
        if self.bindings:
            self.populate()

    def guard(self, fn):
        try:
            fn()
        except (ValueError, OSError, TypeError, KeyError, StopIteration) as exc:
            self.info.setText(str(exc))

    def browse(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "选择已有设备注册表", "", "JSON (*.json)")
        if path:
            self.path.setText(path)
            self.guard(self.reload)

    def reload(self):
        if not self.path.text().strip():
            raise ValueError("请选择已有注册表")
        if self.bindings and Path(self.path.text()).resolve() == self.bindings.registry.path.resolve():
            self.bindings.registry.reload()
        else:
            from ctrl.device_panel.registry import RegistryDocument
            self.bindings = RegistryTaskBindings(RegistryDocument(self.path.text()))
        self.populate()
        self.info.setText("注册表已显式载入")

    def populate(self):
        selected = self.devices.currentData() or self.editor.device_id
        self.devices.clear()
        for device in self.bindings.registry.data["devices"]:
            self.devices.addItem(device["name"], device["id"])
        index = self.devices.findData(selected)
        if index >= 0:
            self.devices.setCurrentIndex(index)

    def attach(self):
        if self.bindings is None or not self.devices.currentData():
            raise ValueError("请载入注册表并选择设备")
        if Path(self.path.text()).resolve() != Path(self.bindings.registry.path).resolve():
            raise ValueError("注册表路径已编辑，请先载入")
        self.editor.bindings = self.bindings
        self.editor.device_id = self.devices.currentData()
        self.editor.slot = self.slot.text().strip()

    def bind(self):
        self.attach()
        reference = self.editor.bind_current()
        self.info.setText(f"已更新当前设备关联：{reference['id']} / {reference['version']} / {reference['sha256'][:12]}")

    def load(self):
        self.attach()
        self.editor.load_bound_task(reload=True)
        self.info.setText("已载入固定版本任务及其默认参数；未下发设备")
