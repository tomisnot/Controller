"""Device blocks: one widget per device, and only the device decides what is inside."""
from __future__ import annotations

import importlib

from PyQt5 import QtCore, QtWidgets

_CACHE = {}


def device_kind(device):
    """Accept both the registry spelling (simple) and the label spelling (简单设备)."""
    if isinstance(device, dict):
        kind = device.get("kind", "")
    else:
        kind = getattr(device, "kind", "")
    kind = (kind or "").strip()
    return {"简单设备": "simple", "复杂设备": "complex",
            "独立设备": "independent", "时序设备": "timing"}.get(kind, kind or "simple")


def device_id(device):
    return device.get("id") if isinstance(device, dict) else device.id


def device_label(device):
    if isinstance(device, dict):
        return device.get("label") or device.get("name") or device.get("id", "")
    return device.label


def parameter_rows(device):
    """[(key, label, unit, value)] from a timing Device or a registry spec."""
    rows = []
    params = getattr(device, "params", None)
    if params is not None:
        for item in params:
            rows.append((item.key, item.label, item.unit, item.value))
        return rows
    if isinstance(device, dict):
        declared = device.get("parameters") or {}
        if isinstance(declared, dict):
            for key, item in declared.items():
                rows.append((key, item.get("label", key), item.get("unit", ""), item.get("initial")))
        else:
            for item in declared:
                rows.append((item.get("key", ""), item.get("label", ""),
                             item.get("unit", ""), item.get("initial")))
    return rows


def entry_factory(entry):
    """Resolve "module:callable" (or "module", implying build_block); None when unusable."""
    if not isinstance(entry, str) or not entry.strip():
        return None
    if entry in _CACHE:
        return _CACHE[entry]
    text = entry.strip()
    module, callable_name = (text.split(":", 1) + ["build_block"])[:2]
    module = module.replace("\\", "/").removesuffix(".py").strip("/").replace("/", ".")
    try:
        factory = getattr(importlib.import_module(module), callable_name)
    except Exception:
        factory = None
    _CACHE[entry] = factory
    return factory


def declared_entry(device):
    """The block entry a device registered, if any."""
    settings = device.get("settings") if isinstance(device, dict) else getattr(device, "settings", None)
    if isinstance(settings, dict):
        return settings.get("block")
    return None


class DeviceBlock(QtWidgets.QFrame):
    """The body of one device. Hosts only care that it is a widget."""

    changed = QtCore.pyqtSignal(str, str, float)     # device id, parameter, value
    draftChanged = QtCore.pyqtSignal(str, str, str)  # while typing, before submit
    editRequested = QtCore.pyqtSignal(str)           # the device wants its own panel

    def __init__(self, device, values=None, parent=None):
        super().__init__(parent)
        self.device = device
        self.values = dict(values or {})
        self.setObjectName("deviceBlock")

    def device_id(self):
        return device_id(self.device)

    def refresh(self, values):
        self.values = dict(values or {})


class ParamBlock(DeviceBlock):
    """A simple device: one row per declared parameter."""

    def __init__(self, device, values=None, parent=None):
        super().__init__(device, values, parent)
        self.fields = {}
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        for key, label, unit, initial in parameter_rows(device):
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(6)
            name = QtWidgets.QLabel(label)
            name.setObjectName("deviceBlockLabel")
            name.setMinimumWidth(name.sizeHint().width())
            name.setSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Fixed)
            field = QtWidgets.QLineEdit(_text(self.values.get(key, initial)))
            field.setObjectName("deviceBlockField")
            field.setFixedWidth(70)
            field.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            unit_label = QtWidgets.QLabel(unit)
            unit_label.setObjectName("deviceBlockUnit")
            unit_label.setFixedWidth(30)
            field.textEdited.connect(
                lambda text, name=key: self.draftChanged.emit(device_id(self.device), name, text))
            field.editingFinished.connect(
                lambda name=key, box=field: self._commit(name, box))
            row.addWidget(name)
            row.addWidget(field)
            row.addWidget(unit_label)
            row.addStretch(1)
            box.addLayout(row)
            self.fields[key] = field
        box.addStretch(1)

    def _commit(self, key, field):
        try:
            value = float(field.text())
        except ValueError:
            return
        if self.values.get(key) == value:
            return
        self.values[key] = value
        self.changed.emit(device_id(self.device), key, value)

    def refresh(self, values):
        super().refresh(values)
        for key, field in self.fields.items():
            if key in self.values:
                field.setText(_text(self.values[key]))


class ComplexBlock(DeviceBlock):
    """Fallback body for a complex device that declared no block entry."""

    def __init__(self, device, values=None, parent=None, placeholder=True):
        super().__init__(device, values, parent)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        if not placeholder:
            return
        note = QtWidgets.QLabel("复杂设备 · 自带面板")
        note.setObjectName("deviceBlockNote")
        box.addWidget(note)
        button = QtWidgets.QPushButton("打开专用面板")
        button.setObjectName("deviceBlockButton")
        button.clicked.connect(lambda: self.editRequested.emit(device_id(self.device)))
        box.addWidget(button)


def build_block(device, values=None, parent=None, factory=None):
    """Give me a device, get a block: the device decides what is inside."""
    if factory is not None:
        block = factory(device, values, parent)
        if block is not None:
            return block
    return ParamBlock(device, values, parent) if parameter_rows(device) else ComplexBlock(device, values, parent)


def block_for(device, ports=None, parent=None, values=None):
    """Registry-side entry point: a declared block wins, everything else is a fallback."""
    kind = device_kind(device)
    entry = declared_entry(device)
    if entry:
        factory = entry_factory(entry)
        if factory is not None:
            try:
                block = factory(device, ports, parent)
            except Exception as exc:
                block = ComplexBlock(device, values, parent, placeholder=False)
                note = QtWidgets.QLabel(f"块入口失败：{exc}")
                note.setObjectName("deviceBlockNote")
                block.layout().addWidget(note)
            if block is not None:
                return block
    if kind == "simple" or (kind != "complex" and parameter_rows(device)):
        return ParamBlock(device, values, parent)
    return ComplexBlock(device, values, parent)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)
