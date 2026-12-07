"""Real waveform-editor blocks with the legacy compact task panel."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, device_id, device_label
from ctrl.waveform_editor import DeviceProfile, SpecializedWaveformEditor
from ctrl.waveform_editor.task_session import TaskSession

ROOT = Path(__file__).resolve().parents[2]


def _profile(device, settings):
    raw = settings.get("waveform_profile", "AWG")
    if isinstance(raw, str):
        return DeviceProfile(kind=raw, name=device_label(device))
    if isinstance(raw, dict):
        allowed = {"kind", "name", "amplitude_limit", "max_sample_rate", "max_samples"}
        return DeviceProfile(**{key: value for key, value in raw.items() if key in allowed})
    raise ValueError("waveform_profile 应为 AWG/VSG 或能力对象")


def _task_path(source):
    path = (ROOT / source).resolve()
    if ROOT not in path.parents:
        raise ValueError("波形任务源码必须位于项目目录内")
    return path


class WaveformBlock(ComplexBlock):
    """Legacy task link + parameter row, backed by the real waveform session."""

    waveformAdopted = QtCore.pyqtSignal(dict)

    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent, placeholder=False)
        settings = device.get("settings", {}) if isinstance(device, dict) else getattr(device, "settings", {})
        self.session = TaskSession(_profile(device, settings), self)
        self.editor = SpecializedWaveformEditor(session=self.session, parent=self)
        self.editor.hide()
        self.task_button = QtWidgets.QPushButton("加载波形任务…")
        self.task_button.setObjectName("deviceBlockLink")
        self.task_button.setFlat(True)
        self.task_button.setCursor(QtCore.Qt.PointingHandCursor)
        self.task_button.clicked.connect(self._open_editor)
        self.layout().addWidget(self.task_button)
        self.form = QtWidgets.QHBoxLayout()
        self.form.setSpacing(6)
        self.layout().addLayout(self.form)
        self.fields = {}
        self._rendered_hash = None
        self._editing = False
        self.session.changed.connect(self._refresh)
        self.editor.adopted.connect(self._adopted)
        self._dialog = None
        self.storage_path = ROOT / "data/app/waveforms" / f"{device_id(device)}.json"
        try:
            task = settings.get("waveform_task") or {}
            if task.get("source"):
                self.editor.load_task_file(_task_path(task["source"]))
            elif self.session.profile.kind == "AWG":
                self.editor.load_task_file(ROOT / "examples/waveform_tasks/aom_tone.py")
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.editor.status.setText(str(exc))
            self.editor.status.setToolTip(str(exc))
        self._refresh()

    def _refresh(self):
        task = self.session.task
        self.task_button.setText(
            f"任务 {task.meta['name']} · v{task.meta['version']}" if task else "加载波形任务…")
        self.task_button.setToolTip(self.editor.status.toolTip() or self.editor.status.text())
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
                widget.textEdited.connect(self._draft_edited)
                widget.editingFinished.connect(self._parameters_edited)
            widget.setToolTip(field.get("description", key))
            self.fields[key] = widget
            self.form.addWidget(widget)
            unit = QtWidgets.QLabel(field.get("unit", ""))
            unit.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(unit)
        self.form.addStretch(1)

    def _draft_edited(self):
        self._editing = True
        try:
            self.session.invalidate("参数正在编辑，回车或失焦后生效")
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
        except (ValueError, TypeError) as exc:
            self.session.invalidate(str(exc))
        finally:
            self._editing = False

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
        self._refresh()

    def set_storage_path(self, path):
        self.storage_path = Path(path)
        if not self.storage_path.exists():
            return
        try:
            record = json.loads(self.storage_path.read_text(encoding="utf-8"))
            self.editor.set_definition(record["definition"])
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.editor.status.setText(f"采用记录恢复失败：{exc}")
            self.editor.status.setToolTip(str(exc))
        self._refresh()

    def _adopted(self, payload):
        record = {"schema_version": 1, "device_id": device_id(self.device),
                  "definition": payload["definition"],
                  "result": payload["result"].to_payload(),
                  "revision": payload["revision"]}
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.storage_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            temporary.replace(self.storage_path)
        except OSError as exc:
            self.editor.status.setText(f"采用记录保存失败：{exc}")
            self.editor.status.setToolTip(str(exc))
            self._refresh()
            return
        self.editor.status.setText("已采用并保存 · 未下发设备")
        self._refresh()
        self.waveformAdopted.emit(record)

    def shutdown(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        if self._dialog is not None:
            self._dialog.reject()
        self.editor.shutdown()
        self.session.shutdown()


def build_block(device, ports=None, parent=None):
    block = WaveformBlock(device, ports, parent)
    block.setToolTip(device_label(device))
    return block
