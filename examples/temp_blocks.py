"""四区温控台：每区一行，配置存在设备自己的 stages 键下。

这是“复杂设备”的最小样板：注册表只声明 frontend 和 values，
内部结构（几个区、哪些字段、地址长什么样）全部由本文件和 temp_values.py 决定。
"""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, set_glow
from ctrl.param_state import field_style
from ctrl.pick import Slot
from examples.temp_values import FIELDS as FIELD_KEYS, ZONES

LABELS = {"setpoint": ("设定点", "°C"), "ramp": ("斜率", "°C/min")}
FIELDS = tuple((key, *LABELS[key]) for key in FIELD_KEYS)


def _number(text, label):
    text = str(text).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f"{label} 需要数值") from exc


class TempBlock(ComplexBlock):
    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent, placeholder=False)
        self.fields = {}
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(2, 2, 2, 2)
        box.setSpacing(3)
        for zone in ZONES:
            row = QtWidgets.QHBoxLayout()
            name = QtWidgets.QLabel(zone)
            name.setFixedWidth(24)
            row.addWidget(name)
            for key, label, unit in FIELDS:
                edit = QtWidgets.QLineEdit()
                edit.setPlaceholderText(label)
                edit.installEventFilter(self)
                edit.textEdited.connect(lambda _text: self.draftChanged.emit(self.device_id()))
                edit.returnPressed.connect(
                    lambda _checked=False: self.commitRequested.emit(self.device_id()))
                row.addWidget(edit, 1)
                unit_label = QtWidgets.QLabel(unit)
                unit_label.setFixedWidth(48)
                row.addWidget(unit_label)
                self.fields[(zone, key)] = edit
            box.addLayout(row)
        box.addStretch(1)

    @property
    def default_size(self):
        return (2, 2)

    def _stages(self, config):
        return (config or {}).get("stages") or {}

    def _value(self, zone, key):
        return _number(self.fields[(zone, key)].text(), key)

    # ---- 快照读写 ----

    def load(self, config):
        stages = self._stages(config)
        for (zone, key), edit in self.fields.items():
            value = (stages.get(zone) or {}).get(key)
            edit.setText("" if value is None else f"{float(value):g}")

    def dirty_keys(self, config):
        stages = self._stages(config)
        keys = []
        for (zone, key), edit in self.fields.items():
            old = (stages.get(zone) or {}).get(key)
            try:
                new = self._value(zone, key)
            except ValueError:
                keys.append(f"{zone}.{key}")
                continue
            if not edit.text().strip():
                continue
            if old is None or abs(float(old) - new) > 1e-9:
                keys.append(f"{zone}.{key}")
        return tuple(keys)

    def snapshot_fragment(self, config):
        stages = {}
        for zone, key in self.fields:
            try:
                value = self._value(zone, key)
            except ValueError as exc:
                self.set_status(self.device_id(), f"{zone}.{key}", "failed", str(exc))
                raise
            if value is not None:
                stages.setdefault(zone, {})[key] = value
        return {"stages": stages}

    # ---- 指示灯 ----

    def status_keys(self):
        return tuple(f"{zone}.{key}" for zone, key in self.fields)

    def set_status(self, uid, key, state, text):
        edit = self.fields.get(tuple(str(key).split(".", 1)))
        if edit is None:
            return
        edit.setStyleSheet(field_style(state))
        edit.setToolTip(text or key)

    # ---- 编排 ----

    def pick_fields(self):
        return {f"{zone}.{key}": edit for (zone, key), edit in self.fields.items()}

    def pick_slot(self, name):
        zone, _, key = str(name).partition(".")
        uid = self.device_id()
        return Slot(uid, f"{uid}/stages.{zone}.{key}", "temp.zone",
                    {"zone": zone, "key": key}, value=self._value(zone, key),
                    unit="°C" if key == "setpoint" else "°C/min",
                    display_unit="°C" if key == "setpoint" else "°C/min",
                    label=f"{zone} · {key}", type="number").as_dict()

    def mark_selected(self, paths):
        uid = self.device_id()
        for (zone, key), edit in self.fields.items():
            set_glow(edit, f"{uid}/stages.{zone}.{key}" in paths)

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            name = next((item for item, widget in self.pick_fields().items() if widget is obj), "")
            if name:
                self.slotPicked.emit(self.pick_slot(name))
            return True
        return super().eventFilter(obj, event)


def build_block(device, ports=None, parent=None, values=None):
    return TempBlock(device, ports, parent)
