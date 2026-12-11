"""Device blocks: one widget per device, and only the device decides what is inside."""
from __future__ import annotations

import json

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.device_manager.model import DeviceError, Parameter
from ctrl.param_state import field_style
from ctrl.parameter_editors import format_value, make_editor
from ctrl.protocol import builder as frontend_builder
from ctrl.units import format_value as format_unit, is_base, to_base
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
    """The body of one device.

    The block is only an editor: widgets hold the uncommitted value. The host
    compares the block's current fragment with the snapshot to paint the light,
    and writes that fragment when Enter commits the device.

    The contract — which methods are required, which are optional, and how
    addresses resolve — lives in ctrl/protocol.py. Methods here return empty
    defaults so a device only implements what it actually needs.
    """

    editingChanged = QtCore.pyqtSignal(str, str, str)  # while typing, before submit
    validationChanged = QtCore.pyqtSignal(str, str, str)
    draftChanged = QtCore.pyqtSignal(str)            # device id: the editor moved
    commitRequested = QtCore.pyqtSignal(str)         # device id: write it into the snapshot
    editRequested = QtCore.pyqtSignal(str)           # the device wants its own panel
    slotPicked = QtCore.pyqtSignal(dict)             # one sweepable value was chosen

    def __init__(self, device, values=None, parent=None):
        super().__init__(parent)
        self.device = device
        self._picking = False
        self.setObjectName("deviceBlock")

    def load(self, config):
        """Render the committed device config once, when the block is built."""

    def snapshot_fragment(self, config):
        """The device parameters this block would write right now."""
        return {}

    def dirty_keys(self, config):
        """Keys whose editor value differs from the committed snapshot value."""
        return ()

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

    def set_status(self, uid, key, state, text):
        """Contract for simple and complex device blocks. Default: no visual."""
        return None

    def status_keys(self):
        """Which current-snapshot parameter keys this block projects."""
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
        self.unit_labels = {}
        self.display_units = {}
        initial_values = dict(values or {})
        if isinstance(device, dict):
            for key, item in device.get("parameters", {}).items():
                self.profiles[key] = Parameter(**{k: v for k, v in item.items() if k != "key"})
        else:
            self.profiles = {p.key: Parameter(p.label, unit=p.unit, minimum=p.minimum,
                                             maximum=p.maximum, choices=p.choices) for p in device.params}
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        rows = list(parameter_rows(device))
        label_width = max((QtWidgets.QLabel(label).sizeHint().width()
                           for _key, label, _unit, _initial in rows), default=0)
        for key, label, unit, initial in rows:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(6)
            name = QtWidgets.QLabel(label)
            name.setObjectName("deviceBlockLabel")
            name.setFixedWidth(label_width)
            name.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            name.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Fixed)
            profile = self.profiles[key]
            value = initial_values.get(key, initial)
            editor = make_editor(
                profile, value,
                on_change=lambda text, name=key: self._draft(name, text),
                on_commit=lambda name=key: self.commitRequested.emit(self.device_id()),
                parent=self)
            field = editor.widget
            editor.set_read_only(not profile.writable)
            if isinstance(field, QtWidgets.QLineEdit):
                field.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            if not isinstance(field, QtWidgets.QCheckBox):
                field.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                    QtWidgets.QSizePolicy.Fixed)
            field.installEventFilter(self)
            unit_label = QtWidgets.QLabel(unit, self)
            unit_label.setObjectName("deviceBlockUnit")
            unit_label.setFixedWidth(44)
            self.unit_labels[key] = unit_label
            row.addWidget(name)
            row.addWidget(field, 1)
            row.addWidget(unit_label)
            unit_label.setVisible(bool(unit))
            box.addLayout(row)
            self.fields[key] = field
            self.editors[key] = editor
            self._render(key, value)
        box.addStretch(1)

    def _draft(self, key, text):
        self.editingChanged.emit(self.device_id(), key, str(text))
        self.draftChanged.emit(self.device_id())

    def _render(self, key, value):
        profile = self.profiles[key]
        if is_base(profile.unit) and profile.kind == "number":
            text, display = format_unit(value, profile.unit)
            field = self.fields[key]
            if isinstance(field, QtWidgets.QLineEdit):
                blocked = field.blockSignals(True)
                field.setText(text)
                field.blockSignals(blocked)
            self.display_units[key] = display
            self.unit_labels[key].setText(display)
        else:
            self.editors[key].set_value(value)

    def _target(self, config, key):
        entry = ((config or {}).get("parameters") or {}).get(key) or {}
        return entry.get("target")

    def _parse(self, key, raw, current=None):
        if key in self.display_units:
            raw = to_base(float(str(raw).strip()), self.display_units[key])
        profile = self.profiles[key]
        if isinstance(raw, str):
            if raw == "" and current is None and profile.kind != "string":
                return None
            return profile.parse_text(raw, key)
        return profile.validate(raw, key)

    @staticmethod
    def _same(left, right):
        try:
            return abs(float(left) - float(right)) <= 1e-12 * max(1.0, abs(float(right)))
        except (TypeError, ValueError):
            return left == right

    def _differs(self, config, key):
        """True when the widget differs from what the snapshot holds."""
        raw = self.editors[key].value()
        current = self._target(config, key)
        if isinstance(raw, bool) or isinstance(current, bool):
            return bool(raw) != bool(current)
        return str(raw) != format_value(current)

    def load(self, config):
        self.errors.clear()
        for key in self.fields:
            value = self._target(config, key)
            if value is not None:
                self._render(key, value)

    def dirty_keys(self, config):
        keys = []
        for key in self.fields:
            if not self._differs(config, key):
                continue
            try:
                value = self._parse(key, self.editors[key].value(), self._target(config, key))
            except (ValueError, DeviceError, TypeError):
                keys.append(key)
                continue
            if not self._same(value, self._target(config, key)):
                keys.append(key)
        return tuple(keys)

    def snapshot_fragment(self, config):
        parameters = {}
        for key in self.fields:
            current = self._target(config, key)
            if not self._differs(config, key):
                value = current
            else:
                try:
                    value = self._parse(key, self.editors[key].value(), current)
                except (ValueError, DeviceError, TypeError) as exc:
                    message = "需要数值" if isinstance(exc, TypeError) else str(exc)
                    self.errors[key] = message
                    self.set_status(self.device_id(), key, "failed", message)
                    self.validationChanged.emit(self.device_id(), key, message)
                    raise DeviceError(message) from exc
                self.errors.pop(key, None)
                self.validationChanged.emit(self.device_id(), key, "")
            if value is not None:
                parameters[key] = {"target": value}
        return {"parameters": parameters}

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            key = next((name for name, field in self.pick_fields().items() if field is obj), "")
            if key:
                self.slotPicked.emit(self.pick_slot(key))
            return True
        return super().eventFilter(obj, event)

    def pick_fields(self):
        """Every writable parameter is a slot; the value type comes from the registry."""
        return {key: field for key, field in self.fields.items()
                if key in self.profiles and self.profiles[key].writable}

    def mark_selected(self, paths):
        for key, field in self.fields.items():
            set_glow(field, f"{self.device_id()}/{key}" in paths)

    def _committed_value(self, key):
        """The editor's value expressed in the parameter's storage unit.

        The widget shows an adaptive unit (GHz, µs); a sweep slot must carry the
        value the snapshot stores, or the axis would be written back in a unit
        nobody declared.
        """
        profile = self.profiles[key]
        raw = self.editors[key].value()
        if key in self.display_units:
            try:
                return to_base(float(str(raw).strip()), self.display_units[key])
            except (TypeError, ValueError):
                return raw
        if profile.kind in ("number", "integer"):
            try:
                number = float(str(raw).strip())
            except (TypeError, ValueError):
                return raw
            return int(number) if profile.kind == "integer" and number.is_integer() else number
        return raw

    def pick_slot(self, key):
        profile = self.profiles[key]
        uid = self.device_id()
        return Slot(uid, f"{uid}/{key}", "param", {"name": key},
                    value=self._committed_value(key), unit=profile.unit,
                    display_unit=self.display_units.get(key, profile.unit),
                    label=profile.label, type=profile.kind).as_dict()

    def status_keys(self):
        return tuple(self.fields)

    def set_status(self, uid, key, state, text):
        field = self.fields.get(key)
        if field is None or uid != self.device_id():
            return
        self.statuses[key] = (state, text)
        field.setStyleSheet(field_style(state))
        field.setToolTip(text or key)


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


class UnavailableBlock(DeviceBlock):
    """Explicit placeholder: the registry declared a block that could not be built."""

    def __init__(self, device, reason):
        super().__init__(device)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        note = QtWidgets.QLabel(f"前端块不可用\n{reason}")
        note.setObjectName("deviceBlockNote")
        note.setWordWrap(True)
        box.addWidget(note)
        box.addStretch(1)


def block_for(device, ports=None, parent=None, values=None):
    """Resolve a block: the registry names the module; kind only covers defaults."""
    path = device.get("frontend") if isinstance(device, dict) else getattr(device, "frontend", "")
    if path:
        try:
            build = frontend_builder(path)
            block = build(device, ports, parent, values)
        except Exception as exc:
            return UnavailableBlock(device, str(exc))
        if block is None:
            return UnavailableBlock(device, f"前端块 {path} 没有返回设备块")
        return block
    kind = device_kind(device)
    if kind == "timing":
        from ctrl.timing_ui.blocks import TimingBlock
        return TimingBlock(device, values, parent)
    if kind == "complex":
        return ComplexBlock(device, values, parent)
    if kind == "simple" or parameter_rows(device):
        return ParamBlock(device, values, parent)
    return ComplexBlock(device, values, parent)


def _text(value):
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
