"""A small reusable device picker: search a list, pick one, hand it back."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

from .model import Device, Param


def devices_from_registry(path):
    """Read a device registry file into binding-ready Devices (no I/O on import)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    devices = []
    for row in data.get("devices", []):
        params = []
        declarations = row.get("parameters", {})
        if isinstance(declarations, dict):
            for key, item in declarations.items():
                params.append(Param(key, item.get("label", key),
                                    item.get("unit", ""),
                                    item.get("initial", 0.0),
                                    item.get("minimum"), item.get("maximum")))
        else:
            for item in declarations:
                params.append(Param(item.get("key", ""), item.get("label", ""),
                                    item.get("unit", ""), item.get("initial", 0.0),
                                    item.get("minimum"), item.get("maximum")))
        devices.append(Device(row["id"], row.get("label", row.get("name", row["id"])),
                              row.get("category", "未分类"), params))
    return devices


class DevicePicker(QtWidgets.QDialog):
    """Type to filter, double-click or OK to bind."""

    def __init__(self, devices, current=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("接一台设备")
        self.resize(560, 460)
        self._devices = list(devices)
        self._picked = None
        layout = QtWidgets.QVBoxLayout(self)
        self._search = QtWidgets.QLineEdit()
        self._search.setPlaceholderText("输入名字或 ID 过滤…")
        layout.addWidget(self._search)
        self._list = QtWidgets.QListWidget()
        self._list.setAlternatingRowColors(True)
        layout.addWidget(self._list, 1)
        buttons = QtWidgets.QHBoxLayout()
        self._count = QtWidgets.QLabel("")
        self._count.setObjectName("daqHint")
        buttons.addWidget(self._count)
        buttons.addStretch(1)
        unbind = QtWidgets.QPushButton("解除绑定")
        cancel = QtWidgets.QPushButton("取消")
        ok = QtWidgets.QPushButton("接这台")
        ok.setDefault(True)
        buttons.addWidget(unbind)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout.addLayout(buttons)
        self._search.textChanged.connect(self._filter)
        self._list.itemDoubleClicked.connect(lambda _item: self._accept())
        ok.clicked.connect(self._accept)
        cancel.clicked.connect(self.reject)
        unbind.clicked.connect(self._unbind)
        self._filter("")
        if current:
            for index in range(self._list.count()):
                if self._list.item(index).data(QtCore.Qt.UserRole) == current:
                    self._list.setCurrentRow(index)
                    break

    def _filter(self, text):
        needle = text.strip().lower()
        self._list.clear()
        shown = 0
        for device in self._devices:
            haystack = f"{device.label} {device.id} {device.kind}".lower()
            if needle and needle not in haystack:
                continue
            item = QtWidgets.QListWidgetItem(f"{device.label}    {device.id}    {device.kind}")
            item.setData(QtCore.Qt.UserRole, device.id)
            item.setToolTip("、".join(parameter.label for parameter in device.params)
                            or "没有参数")
            self._list.addItem(item)
            shown += 1
        self._count.setText(f"{shown} 台")
        if shown:
            self._list.setCurrentRow(0)

    def _accept(self):
        item = self._list.currentItem()
        if item is None:
            return
        device_id = item.data(QtCore.Qt.UserRole)
        self._picked = next((device for device in self._devices
                             if device.id == device_id), None)
        if self._picked is not None:
            self.accept()

    def _unbind(self):
        self._picked = None
        self.done(2)

    def selected(self):
        return self._picked


def pick_device(parent, devices, current=None):
    """Returns (done, device): device None means unbind, done False means cancel."""
    dialog = DevicePicker(devices, current, parent)
    code = dialog.exec_()
    if code == 2:
        return True, None
    if code == QtWidgets.QDialog.Accepted:
        return True, dialog.selected()
    return False, None
