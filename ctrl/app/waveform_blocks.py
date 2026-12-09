"""Registry-driven waveform block with frontend-owned editor mode."""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, device_id, device_label, set_glow
from ctrl.param_state import field_style
from ctrl.pick import SWEEPABLE, Slot
from ctrl.waveform_editor import DeviceProfile, WaveformEditor


def _profile(device, settings):
    raw = settings.get("waveform_profile")
    if isinstance(raw, str):
        return DeviceProfile(kind=raw, name=device_label(device))
    if isinstance(raw, dict):
        allowed = {"kind", "name", "amplitude_limit", "max_sample_rate", "max_samples"}
        return DeviceProfile(**{key: value for key, value in raw.items() if key in allowed})
    raise ValueError("waveform_profile 应为 AWG/VSG 或能力对象")


class WaveformBlock(ComplexBlock):
    """Compact or full editor presentation, selected by the current snapshot."""

    waveformAdopted = QtCore.pyqtSignal(dict)
    waveformEdited = QtCore.pyqtSignal(str, dict)
    waveformEditing = QtCore.pyqtSignal(str, str)
    waveformCommitFinished = QtCore.pyqtSignal(str)
    waveformFailed = QtCore.pyqtSignal(str, str)
    waveformModeChanged = QtCore.pyqtSignal(str, str)

    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent, placeholder=False)
        settings = device["settings"]
        self.mode = "compact"
        self.editor = WaveformEditor(_profile(device, settings), self)
        self.session = self.editor.specialized.session
        self.task_button = QtWidgets.QPushButton("编辑波形…")
        self.task_button.setObjectName("deviceBlockLink")
        self.task_button.setFlat(True)
        self.task_button.setCursor(QtCore.Qt.PointingHandCursor)
        self.task_button.clicked.connect(self._open_editor)
        self.mode_button = QtWidgets.QPushButton("切换完整编辑器")
        self.mode_button.setObjectName("deviceBlockLink")
        self.mode_button.setFlat(True)
        self.mode_button.setCursor(QtCore.Qt.PointingHandCursor)
        self.mode_button.clicked.connect(self._toggle_mode)
        self.layout().addWidget(self.mode_button)
        self.layout().addWidget(self.task_button)
        self.form = QtWidgets.QHBoxLayout()
        self.form.setSpacing(6)
        self.layout().addLayout(self.form)
        self.adoption = QtWidgets.QLabel("尚未采用波形")
        self.layout().addWidget(self.adoption)
        self._has_adopted = False
        self.fields = {}
        self._statuses = {}
        self._selected_paths = set()
        self._rendered_hash = None
        self._editing = False
        self._channels = {cid for cid, channel in device.get("channels", {}).items()
                          if channel.get("kind") in {"waveform_output", "rf_output"}
                          and channel.get("direction", "out") in {"out", "inout"}}
        self.session.changed.connect(self._refresh)
        self.editor.adopted.connect(self._adopted)
        self.editor.definition_changed.connect(self._waveform_edited)
        self._dialog = None
        self._apply_mode()
        self._refresh()

    @property
    def default_size(self):
        return (4, 4) if self.mode == "full" else (2, 2)

    def _apply_mode(self):
        full = self.mode == "full"
        self.mode_button.setText("切换极简编辑器" if full else "切换完整编辑器")
        self.task_button.setVisible(not full)
        self.adoption.setVisible(not full)
        for index in range(self.form.count()):
            widget = self.form.itemAt(index).widget()
            if widget:
                widget.setVisible(not full)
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
            if item.widget():
                item.widget().deleteLater()
        self.fields = {}
        for field in self.session.task.meta["parameters"]:
            key, kind = field["key"], field["type"]
            caption = QtWidgets.QLabel(field["label"])
            caption.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(caption)
            if kind == "boolean":
                widget = QtWidgets.QCheckBox()
                widget.toggled.connect(self._parameters_edited)
            elif kind == "enum":
                widget = QtWidgets.QComboBox()
                widget.addItems(field["choices"])
                widget.currentIndexChanged.connect(self._parameters_edited)
            else:
                widget = QtWidgets.QLineEdit()
                widget.setFixedWidth(58)
                widget.setObjectName("deviceBlockField")
                widget.textEdited.connect(lambda _text, name=key: self._editing_started(name))
                widget.returnPressed.connect(self._parameters_edited)
            widget.setToolTip(field.get("description", key))
            widget.installEventFilter(self)
            self.fields[key] = widget
            self.form.addWidget(widget)
            unit = QtWidgets.QLabel(field.get("unit", ""))
            unit.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(unit)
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
            channel = sorted(self._channels)[0] if self._channels else ""
            if key and channel:
                self.waveformEditing.emit(self.device_id(), f"{channel}~{key}")
            self.session.invalidate("参数正在编辑，回车后生效")
        finally:
            self._editing = False

    def _parameters_edited(self, *_):
        if self._editing or self.session.task is None:
            return
        self._editing = True
        try:
            before = dict(self.session.parameters)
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
            if parameters != before:
                self.waveformEdited.emit(self.device_id(), parameters)
        except (ValueError, TypeError) as exc:
            self.session.invalidate(str(exc))
            self.waveformFailed.emit(self.device_id(), str(exc))
        finally:
            self._editing = False
            self.waveformCommitFinished.emit(self.device_id())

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
        """Only offered once the service can resolve a task parameter."""
        if "waveform.task_param" not in SWEEPABLE or self.mode != "compact":
            return {}
        return dict(self.fields)

    def pick_slot(self, key):
        fields = {item["key"]: item for item in (self.session.task.meta["parameters"]
                                                 if self.session.task else [])}
        field = fields.get(key, {})
        channel = sorted(self._channels)[0] if self._channels else ""
        return Slot(device=self.device_id(), kind="waveform.task_param",
                    key={"channel": channel, "parameter": key},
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
        if event.type() == QtCore.QEvent.FocusIn and obj in self.fields.values():
            key = next((name for name, field in self.fields.items() if field is obj), "")
            channel = sorted(self._channels)[0] if self._channels else ""
            if key and channel:
                self.waveformEditing.emit(self.device_id(), f"{channel}~{key}")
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

    def set_adopted(self, waveforms):
        if not waveforms:
            return
        try:
            self._channels = set(waveforms)
            first = next(iter(waveforms.values()))
            definition = first["definition"] if isinstance(first, dict) else first
            self.editor.set_definition(definition)
            self._has_adopted = True
            self.adoption.setText("当前快照已采用波形")
        except (ValueError, KeyError, TypeError) as exc:
            self.adoption.setText("波形计划恢复失败")
            self.adoption.setToolTip(str(exc))
        self._refresh()

    def _waveform_edited(self, _definition):
        if self._has_adopted:
            self.adoption.setText("采用版本已保存 · 当前编辑待采用")

    def _adopted(self, payload):
        result = payload["result"]
        expected = {cid for cid, channel in self.device["channels"].items()
                    if channel["kind"] in {"waveform_output", "rf_output"}
                    and channel.get("direction", "out") in {"out", "inout"}}
        if set(result.channels) != expected:
            self.adoption.setText("生成的波形通道必须完整覆盖登记的输出通道")
            return
        self.waveformAdopted.emit({cid: {"definition": payload["definition"],
                                         "sample_rate_hz": result.sample_rate_hz,
                                         "unit": self.session.profile.unit}
                                   for cid in result.channels})
        self._has_adopted = True
        self.adoption.setText("当前快照已采用波形")

    def shutdown(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        if self._dialog is not None:
            self._dialog.reject()
        self.editor.shutdown()


def build_block(device, ports=None, parent=None):
    block = WaveformBlock(device, ports, parent)
    block.setToolTip(device_label(device))
    return block
