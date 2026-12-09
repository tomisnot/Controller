"""Device blocks: one widget per device, and only the device decides what is inside."""
from __future__ import annotations

import json

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.device_manager.model import DeviceError, Parameter
from ctrl.param_state import field_style
from ctrl.parameter_editors import make_editor
from ctrl.pick import Slot


def set_glow(widget, on):
    """Mark a widget as a chosen sweep variable, and keep the mark off afterwards."""
    if on:
        if getattr(widget, "_pick_glow", None) is not None:
            return
        effect = QtWidgets.QGraphicsDropShadowEffect(widget)
        effect.setColor(QtGui.QColor(245, 197, 24, 235))
        effect.setBlurRadius(20)
        effect.setOffset(0, 0)
        widget.setGraphicsEffect(effect)
        widget._pick_glow = effect
    elif getattr(widget, "_pick_glow", None) is not None:
        widget.setGraphicsEffect(None)
        widget._pick_glow = None


def device_kind(device):
    if isinstance(device, dict):
        kind = device.get("kind", "")
    else:
        kind = getattr(device, "kind", "")
    return (kind or "").strip() or "simple"


def device_id(device):
    return device.get("id") if isinstance(device, dict) else device.id


def device_label(device):
    if isinstance(device, dict):
        return device.get("label") or device.get("id", "")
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
        for key, item in declared.items():
            rows.append((key, item.get("label", key), item.get("unit", ""), None))
    return rows


class DeviceBlock(QtWidgets.QFrame):
    """The body of one device. Hosts only care that it is a widget."""

    changed = QtCore.pyqtSignal(str, str, object)    # device id, parameter, typed value
    editingChanged = QtCore.pyqtSignal(str, str, str)  # while typing, before submit
    commitFinished = QtCore.pyqtSignal(str, str)     # device id, parameter
    validationChanged = QtCore.pyqtSignal(str, str, str)
    editRequested = QtCore.pyqtSignal(str)           # the device wants its own panel
    slotPicked = QtCore.pyqtSignal(dict)             # one sweepable value was chosen

    def __init__(self, device, values=None, parent=None):
        super().__init__(parent)
        self.device = device
        self.values = dict(values or {})
        self._picking = False
        self.setObjectName("deviceBlock")

    def set_pick_mode(self, on):
        """Host toggles this block into "click a value" mode."""
        self._picking = bool(on)
        for field in self.pick_fields().values():
            field.setCursor(QtCore.Qt.CrossCursor if on else QtCore.Qt.ArrowCursor)

    def pick_fields(self):
        """One widget per sweepable parameter, keyed by parameter name."""
        return {}

    def mark_selected(self, paths):
        """Highlight the widgets that are already chosen as sweep variables."""

    def pick_slot(self, key):
        raise NotImplementedError

    def device_id(self):
        return device_id(self.device)

    def refresh(self, values):
        self.values = dict(values or {})

    def set_status(self, uid, key, state, text):
        """Contract for simple and complex device blocks. Default: no visual."""
        return None

    def status_keys(self):
        """Which current-snapshot parameter keys this block projects. Complex blocks may override."""
        return ()


class ParamBlock(DeviceBlock):
    """A simple device: one row per declared parameter."""

    def __init__(self, device, values=None, parent=None):
        super().__init__(device, values, parent)
        self.fields = {}
        self.editors = {}
        self.profiles = {}
        self.errors = {}
        self.statuses = {}
        if isinstance(device, dict):
            for key, item in device.get("parameters", {}).items():
                self.profiles[key] = Parameter(**{k: v for k, v in item.items() if k != "key"})
        else:
            self.profiles = {p.key: Parameter(p.label, unit=p.unit, minimum=p.minimum,
                                             maximum=p.maximum, choices=p.choices) for p in device.params}
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        for key, label, unit, initial in parameter_rows(device):
            self.values.setdefault(key, initial)
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(6)
            name = QtWidgets.QLabel(label)
            name.setObjectName("deviceBlockLabel")
            name.setMinimumWidth(name.sizeHint().width())
            name.setSizePolicy(QtWidgets.QSizePolicy.Minimum, QtWidgets.QSizePolicy.Fixed)
            profile = self.profiles[key]
            editor = make_editor(
                profile, self.values.get(key, initial),
                on_change=lambda text, name=key: self.editingChanged.emit(
                    device_id(self.device), name, text),
                on_commit=lambda name=key: self._commit(name),
                parent=self)
            field = editor.widget
            editor.set_read_only(not profile.writable)
            if isinstance(field, QtWidgets.QLineEdit):
                field.setFixedWidth(70)
                field.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            elif not isinstance(field, QtWidgets.QCheckBox):
                field.setFixedWidth(96)
            field.installEventFilter(self)
            unit_label = QtWidgets.QLabel(unit)
            unit_label.setObjectName("deviceBlockUnit")
            unit_label.setFixedWidth(30)
            row.addWidget(name)
            row.addWidget(field)
            row.addWidget(unit_label)
            row.addStretch(1)
            box.addLayout(row)
            self.fields[key] = field
            self.editors[key] = editor
        box.addStretch(1)

    def _commit(self, key):
        editor = self.editors.get(key)
        if editor is None:
            return
        profile = self.profiles[key]
        raw = editor.value()
        if isinstance(raw, str):
            if raw == "" and self.values.get(key) is None and profile.kind != "string":
                self.commitFinished.emit(self.device_id(), key)
                return
            try:
                value = profile.parse_text(raw, key)
            except (ValueError, DeviceError) as exc:
                self.errors[key] = str(exc)
                self.set_status(self.device_id(), key, "failed", str(exc))
                self.validationChanged.emit(self.device_id(), key, str(exc))
                self.commitFinished.emit(self.device_id(), key)
                return
        else:
            try:
                value = profile.validate(raw, key)
            except (ValueError, DeviceError) as exc:
                self.errors[key] = str(exc)
                self.set_status(self.device_id(), key, "failed", str(exc))
                self.validationChanged.emit(self.device_id(), key, str(exc))
                self.commitFinished.emit(self.device_id(), key)
                return
        self.errors.pop(key, None)
        self.set_status(self.device_id(), key, "dirty", "已修改，待提交")
        self.validationChanged.emit(self.device_id(), key, "")
        if self.values.get(key) == value:
            self.commitFinished.emit(self.device_id(), key)
            return
        self.values[key] = value
        self.changed.emit(device_id(self.device), key, value)
        self.commitFinished.emit(self.device_id(), key)

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            key = next((name for name, field in self.pick_fields().items() if field is obj), "")
            if key:
                self.slotPicked.emit(self.pick_slot(key))
            return True
        if (event.type() == QtCore.QEvent.FocusIn
                and isinstance(obj, QtWidgets.QLineEdit) and obj in self.fields.values()):
            key = next((name for name, field in self.fields.items() if field is obj), "")
            if key:
                self.editingChanged.emit(self.device_id(), key, obj.text())
        return super().eventFilter(obj, event)

    def pick_fields(self):
        """Every writable parameter is a slot; the value type comes from the registry."""
        return {key: field for key, field in self.fields.items()
                if key in self.profiles and self.profiles[key].writable}

    def mark_selected(self, paths):
        for key, field in self.fields.items():
            set_glow(field, f"{self.device_id()}/{key}" in paths)

    def pick_slot(self, key):
        profile = self.profiles[key]
        value = self.values.get(key)
        if value is None:
            value = self.editors[key].value()
        return Slot(device=self.device_id(), kind="param", key={"name": key},
                    value=value, unit=profile.unit, label=profile.label,
                    type=profile.kind).as_dict()

    def status_keys(self):
        return tuple(self.fields)

    def set_status(self, uid, key, state, text):
        field = self.fields.get(key)
        if field is None or uid != self.device_id():
            return
        self.statuses[key] = (state, text)
        field.setStyleSheet(field_style(state))
        field.setToolTip(text or key)

    def refresh(self, values):
        super().refresh(values)
        for key, editor in self.editors.items():
            if key in self.values and key not in self.errors:
                editor.set_value(self.values[key])
            state, text = self.statuses.get(key, ("neutral", ""))
            self.set_status(self.device_id(), key, state, text)


class ComplexBlock(DeviceBlock):
    """Fallback body for a complex device without a dedicated component."""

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
    """Give me a device, get a block: the component type decides what is inside."""
    if factory is not None:
        block = factory(device, values, parent)
        if block is not None:
            return block
    return block_for(device, None, parent, values)


def block_for(device, ports=None, parent=None, values=None):
    kind = device_kind(device)
    settings = device.get("settings") if isinstance(device, dict) else getattr(device, "settings", None)
    if kind == "timing":
        from ctrl.timing_ui.blocks import TimingBlock
        return TimingBlock(device, values, parent)
    if isinstance(settings, dict) and "waveform_profile" in settings:
        from ctrl.app.waveform_blocks import WaveformBlock
        return WaveformBlock(device, ports, parent)
    if kind == "simple" or parameter_rows(device):
        return ParamBlock(device, values, parent)
    return ComplexBlock(device, values, parent)


def _text(value):
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
