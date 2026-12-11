"""Waveform front end: one device, one editor, its own output set.

AWG and VSG are two thin modules next to this one; each states its own kind, so
nothing has to be inferred from the registry.
"""
from __future__ import annotations

from copy import deepcopy

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, device_id, device_label, set_glow
from ctrl.param_state import field_style
from ctrl.pick import Slot
from ctrl.waveform_editor import WaveformEditor, unit_of

CHANNELS = {"AWG": ("Y",), "VSG": ("I", "Q")}


class WaveformBlock(ComplexBlock):
    """Compact or full editor presentation, selected by the current snapshot."""

    waveformModeChanged = QtCore.pyqtSignal(str, str)

    def __init__(self, device, ports=None, parent=None, kind="AWG"):
        super().__init__(device, None, parent, placeholder=False)
        self.mode = "compact"
        self.kind = kind
        self.editor = WaveformEditor(self.kind, self)
        self.session = self.editor.specialized.session
        self.task_button = QtWidgets.QPushButton("编辑波形…")
        self.task_button.setObjectName("deviceBlockTask")
        self.task_button.setFlat(True)
        self.task_button.setCursor(QtCore.Qt.PointingHandCursor)
        self.task_button.setStyleSheet(
            "QPushButton#deviceBlockTask { border:none; background:transparent;"
            " text-align:left; color:#2f6fd0; font-weight:600; font-size:14px; padding:0; }"
            "QPushButton#deviceBlockTask:hover { color:#1c4f9c; }")
        self.task_button.setMinimumHeight(22)
        self.task_button.clicked.connect(self._open_editor)
        self.layout().addWidget(self.task_button)
        self.form = QtWidgets.QVBoxLayout()
        self.form.setSpacing(4)
        self.layout().addLayout(self.form)
        self.header_button = None
        self._has_adopted = False
        self.fields = {}
        self._statuses = {}
        self._selected_paths = set()
        self._rendered_hash = None
        self._editing = False
        self._definitions = {}
        self._units = {cid: unit_of(self.kind) for cid in CHANNELS[self.kind]}
        self._channels = set(CHANNELS[self.kind])
        self.session.changed.connect(self._refresh)
        self.editor.adopted.connect(self._adopted)
        self.editor.definition_changed.connect(self._waveform_edited)
        self._dialog = None
        self._apply_mode()
        self._refresh()

    @property
    def default_size(self):
        return (4, 4) if self.mode == "full" else (2, 2)

    def header_action(self):
        """The compact/full switch, placed next to the device title by the cell."""
        if self.header_button is None:
            self.header_button = QtWidgets.QPushButton("完整" if self.mode == "compact" else "极简")
            self.header_button.setObjectName("deviceBlockHeader")
            self.header_button.setCursor(QtCore.Qt.PointingHandCursor)
            self.header_button.setMinimumWidth(60)
            self.header_button.setFixedHeight(24)
            self.header_button.setStyleSheet(
                "QPushButton#deviceBlockHeader { border:1px solid #d8dce2; border-radius:5px;"
                " background:#fbfbfc; color:#2f6fd0; font-size:13px; padding:1px 8px; }"
                "QPushButton#deviceBlockHeader:hover { border-color:#3b82f6; }")
            self.header_button.clicked.connect(self._toggle_mode)
        return self.header_button

    def _apply_mode(self):
        full = self.mode == "full"
        self.task_button.setVisible(not full)
        for index in range(self.form.count()):
            widget = self.form.itemAt(index).widget()
            if widget:
                widget.setVisible(not full)
        if self.header_button is not None:
            self.header_button.setText("极简" if full else "完整")
        if full:
            if self.layout().indexOf(self.editor) < 0:
                self.layout().addWidget(self.editor, 1)
            self.editor.show()
        else:
            self.editor.hide()
            self.layout().removeWidget(self.editor)

    def set_view(self, mode):
        """Restore the component variant without emitting an edit."""
        if mode not in ("compact", "full"):
            mode = "compact"
        if mode == self.mode:
            return
        self.mode = mode
        self._apply_mode()
        self._refresh()

    def _toggle_mode(self):
        self.set_view("full" if self.mode == "compact" else "compact")
        self.waveformModeChanged.emit(device_id(self.device), self.mode)
        self.commitRequested.emit(self.device_id())

    def _refresh(self):
        if self.mode == "full":
            return
        task = self.session.task
        self.task_button.setText(
            f"任务 {task.meta['name']} · v{task.meta['version']}" if task else "编辑波形…")
        self.task_button.setToolTip(self.editor.specialized.status.toolTip())
        if task and task.sha256 != self._rendered_hash:
            self._build_fields()
            self._rendered_hash = task.sha256
        if task and not self._editing and not self.session.draft_error:
            for key, widget in self.fields.items():
                blocked = widget.blockSignals(True)
                value = self.session.parameters[key]
                if isinstance(widget, QtWidgets.QCheckBox):
                    widget.setChecked(value)
                elif isinstance(widget, QtWidgets.QComboBox):
                    widget.setCurrentText(value)
                else:
                    widget.setText(str(value))
                widget.blockSignals(blocked)

    def _build_fields(self):
        while self.form.count():
            item = self.form.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.fields = {}
        parameters = self.session.task.meta["parameters"]
        label_width = max((QtWidgets.QLabel(field["label"]).sizeHint().width()
                           for field in parameters), default=0)
        for field in parameters:
            key, kind = field["key"], field["type"]
            row = QtWidgets.QWidget()
            line = QtWidgets.QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            caption = QtWidgets.QLabel(field["label"])
            caption.setObjectName("deviceBlockLabel")
            caption.setTextFormat(QtCore.Qt.PlainText)
            caption.setFixedWidth(label_width)
            caption.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            line.addWidget(caption)
            if kind == "boolean":
                widget = QtWidgets.QCheckBox()
                widget.toggled.connect(self._parameters_edited)
            elif kind == "enum":
                widget = QtWidgets.QComboBox()
                widget.addItems(field["choices"])
                widget.currentIndexChanged.connect(self._parameters_edited)
            else:
                widget = QtWidgets.QLineEdit()
                widget.setObjectName("deviceBlockField")
                widget.textEdited.connect(lambda _text, name=key: self._editing_started(name))
                widget.returnPressed.connect(self._parameters_edited)
            widget.setToolTip(field.get("description", key))
            widget.installEventFilter(self)
            if not isinstance(widget, QtWidgets.QCheckBox):
                widget.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                                     QtWidgets.QSizePolicy.Fixed)
            line.addWidget(widget, 1)
            if field.get("unit"):
                unit = QtWidgets.QLabel(field["unit"])
                unit.setObjectName("deviceBlockUnit")
                unit.setTextFormat(QtCore.Qt.PlainText)
                unit.setFixedWidth(44)
                line.addWidget(unit)
            self.fields[key] = widget
            self.form.addWidget(row)
        self.form.addStretch(1)
        for name, (state, text) in self._statuses.items():
            field = self.fields.get(name)
            if field is not None:
                field.setStyleSheet(field_style(state))
                field.setToolTip(text or name)
        self._apply_marks()
        if self.mode == "full":
            for index in range(self.form.count()):
                widget = self.form.itemAt(index).widget()
                if widget:
                    widget.hide()

    def _editing_started(self, key=""):
        self._editing = True
        try:
            self.session.invalidate("参数正在编辑，回车后生效")
            self.draftChanged.emit(self.device_id())
        finally:
            self._editing = False

    def _parameters_edited(self, *_):
        if self._editing or self.session.task is None:
            return
        self._editing = True
        try:
            parameters = {}
            for field in self.session.task.meta["parameters"]:
                key, kind = field["key"], field["type"]
                widget = self.fields[key]
                if kind == "boolean":
                    value = widget.isChecked()
                elif kind == "enum":
                    value = widget.currentText()
                elif kind == "integer":
                    value = int(widget.text())
                else:
                    value = float(widget.text())
                parameters[key] = value
            self.session.set_parameters(parameters)
            channel = sorted(self._channels)[0] if self._channels else ""
            try:
                self._definitions[channel] = self.session.definition()
            except (ValueError, KeyError, TypeError):
                pass
        except (ValueError, TypeError) as exc:
            self.session.invalidate(str(exc))
            self._editing = False
            for name in self.fields:
                self.set_status(self.device_id(), f"{self._channel()}~{name}", "failed", str(exc))
            self.draftChanged.emit(self.device_id())
            return
        self._editing = False
        self.draftChanged.emit(self.device_id())
        self.commitRequested.emit(self.device_id())

    def _open_editor(self):
        if self._dialog is not None:
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"{device_label(self.device)} · 波形编辑器")
        dialog.resize(760, 560)
        box = QtWidgets.QVBoxLayout(dialog)
        box.addWidget(self.editor)
        self.editor.show()
        self._dialog = dialog
        dialog.finished.connect(self._close_editor)
        dialog.exec_()

    def _close_editor(self):
        self.editor.setParent(self)
        self.editor.hide()
        self._dialog = None
        self._apply_mode()
        self._refresh()

    def mark_selected(self, paths):
        self._selected_paths = set(paths)
        self._apply_marks()

    def _apply_marks(self):
        prefix = f"{self.device_id()}/waveform["
        for key, field in self.fields.items():
            set_glow(field, any(path.startswith(prefix) and path.endswith("]." + key)
                                for path in self._selected_paths))

    def pick_fields(self):
        """Task parameters are sweepable only while the compact form shows them."""
        if self.mode != "compact":
            return {}
        return dict(self.fields)

    def pick_slot(self, key):
        fields = {item["key"]: item for item in (self.session.task.meta["parameters"]
                                                 if self.session.task else [])}
        field = fields.get(key, {})
        channel = sorted(self._channels)[0] if self._channels else ""
        uid = self.device_id()
        return Slot(uid, f"{uid}/waveform[{channel}].{key}", "waveform.task_param",
                    {"channel": channel, "parameter": key},
                    value=self.session.parameters.get(key),
                    unit=field.get("unit", ""),
                    label=f"{device_label(self.device)} · {field.get('label', key)}",
                    type=field.get("type", "number")).as_dict()

    def eventFilter(self, obj, event):
        if self._picking and event.type() == QtCore.QEvent.MouseButtonPress:
            key = next((name for name, field in self.pick_fields().items() if field is obj), "")
            if key:
                self.slotPicked.emit(self.pick_slot(key))
            return True
        return super().eventFilter(obj, event)

    def status_keys(self):
        if self.session.task is None or not self.fields:
            return ()
        channel = sorted(self._channels)[0] if self._channels else ""
        return tuple(f"{channel}~{key}" for key in self.fields)

    def set_status(self, uid, key, state, text):
        if uid != self.device_id():
            return
        if "~" not in key:
            if key in self._channels:
                for name in self.fields:
                    self.set_status(uid, f"{key}~{name}", state, text)
            return
        channel, name = key.split("~", 1)
        field = self.fields.get(name)
        if field is None:
            return
        self._statuses[name] = (state, text)
        field.setStyleSheet(field_style(state))
        field.setToolTip(text or name)

    def load(self, config):
        parameters = (config or {}).get("parameters") or {}
        view = ((parameters.get("view") or {}).get("target")) or "compact"
        self.set_view(view)
        waveforms = {}
        for cid, entry in parameters.items():
            target = entry.get("target") if isinstance(entry, dict) else None
            if isinstance(target, dict) and "definition" in target:
                waveforms[cid] = {"definition": target["definition"],
                                  "unit": target.get("unit", self._units.get(cid, "V"))}
        if waveforms:
            self.set_adopted(waveforms)

    def _channel(self):
        return sorted(self._channels)[0] if self._channels else ""

    def _definition(self, cid):
        return self._definitions.get(cid)

    @staticmethod
    def _clean(definition):
        if not isinstance(definition, dict):
            return definition
        return {key: value for key, value in deepcopy(definition).items() if key != "resolved"}

    def snapshot_fragment(self, config):
        parameters = {"view": {"target": self.mode}}
        for cid in (self._definitions or {self._channel(): None}):
            definition = self._definition(cid)
            if definition is None:
                continue
            parameters[cid] = {"target": {"definition": self._clean(definition),
                                          "unit": self._units.get(cid, "V")}}
        return {"parameters": parameters}

    def _field_value(self, name):
        widget = self.fields.get(name)
        if widget is None:
            return None
        field = next((item for item in (self.session.task.meta["parameters"] if self.session.task else [])
                      if item["key"] == name), {})
        kind = field.get("type", "number")
        if kind == "boolean":
            return widget.isChecked()
        if kind == "enum":
            return widget.currentText()
        text = widget.text().strip()
        if kind == "integer":
            return int(text)
        if kind == "number":
            return float(text)
        return text

    def dirty_keys(self, config):
        parameters = (config or {}).get("parameters") or {}
        keys = []
        if ((parameters.get("view") or {}).get("target") or "compact") != self.mode:
            keys.append("view")
        cid = self._channel()
        entry = parameters.get(cid) or {}
        committed = (entry.get("target") or {}).get("definition")
        current = self._definition(cid)
        if current is not None and self._clean(current) != self._clean(committed):
            keys.append(cid)
            old_params = (committed or {}).get("parameters") or {}
            new_params = (self._clean(current) or {}).get("parameters") or {}
            for name in set(old_params) | set(new_params):
                if old_params.get(name) != new_params.get(name):
                    keys.append(f"{cid}~{name}")
        old_params = (committed or {}).get("parameters") or {}
        for name in self.fields:
            try:
                value = self._field_value(name)
            except (TypeError, ValueError):
                keys.append(f"{cid}~{name}")
                continue
            if old_params.get(name) != value:
                keys.append(f"{cid}~{name}")
        return tuple(dict.fromkeys(keys))

    def set_adopted(self, waveforms):
        if not waveforms:
            return
        try:
            self._channels = set(waveforms)
            definitions = {}
            for cid, value in waveforms.items():
                definition = value.get("definition", value) if isinstance(value, dict) else value
                if isinstance(definition, dict):
                    definitions[cid] = definition
            if not definitions:
                return
            self._definitions = definitions
            first = next(iter(definitions.values()))
            self.editor.set_definition(first)
            self._has_adopted = True
        except (ValueError, KeyError, TypeError):
            pass
        self._refresh()

    def _waveform_edited(self, _definition):
        return

    def _adopted(self, payload):
        result = payload["result"]
        if set(result.channels) != set(CHANNELS[self.kind]):
            return
        for cid in result.channels:
            self._definitions[cid] = payload["definition"]
        self._has_adopted = True
        self.draftChanged.emit(self.device_id())
        self.commitRequested.emit(self.device_id())

    def shutdown(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        if self._dialog is not None:
            self._dialog.reject()
        self.editor.shutdown()


def build(device, ports, parent, values, kind):
    block = WaveformBlock(device, ports, parent, kind)
    block.setToolTip(device_label(device))
    return block
