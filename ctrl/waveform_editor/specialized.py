"""Compact embeddable task view. Task source and example selection belong to hosts."""
import json
from pathlib import Path

from PyQt5 import QtCore, QtWidgets as W

from .task_session import TaskSession
from .tasks import TaskDefinition, validate_instance


class SpecializedWaveformEditor(W.QWidget):
    definition_changed = QtCore.pyqtSignal(dict)
    waveform_ready = QtCore.pyqtSignal(object)
    adopted = QtCore.pyqtSignal(dict)
    generation_failed = QtCore.pyqtSignal(str)
    freeRequested = QtCore.pyqtSignal(dict)

    def __init__(self, profile=None, parent=None, *, session=None, bindings=None, device_id=None, slot="default"):
        super().__init__(parent)
        self._owns_session = session is None
        self.session = session or TaskSession(profile, self)
        self.profile = self.session.profile
        self.bindings, self.device_id, self.slot = bindings, device_id, slot
        self._editing, self._closed, self._rendered_hash = False, False, None
        self.fields = {}
        root = W.QVBoxLayout(self)
        root.setContentsMargins(3, 2, 3, 2)
        root.setSpacing(3)
        head = W.QHBoxLayout()
        self.title = W.QPushButton("加载任务定义…")
        self.title.setObjectName("taskLink")
        self.title.setFlat(True)
        self.title.setCursor(QtCore.Qt.PointingHandCursor)
        self.title.setStyleSheet(
            "QPushButton#taskLink { border:none; background:transparent; text-align:left;"
            " color:#2f6fd0; font-weight:600; padding:0; }"
            "QPushButton#taskLink:hover { color:#1c4f9c; }")
        self.title.clicked.connect(lambda: self.edit_code() if self.session.task else self._load_code())
        head.addWidget(self.title, 1)
        self._button(head, "载入代码", self._load_code)
        self._button(head, "编辑代码…", self.edit_code)
        self.binding_button = self._button(head, "关联…", self.binding_dialog)
        self.binding_button.setEnabled(self.bindings is not None)
        more = W.QToolButton()
        more.setText("更多")
        more.setPopupMode(W.QToolButton.InstantPopup)
        menu = W.QMenu(more)
        menu.addAction("打开任务方案…", lambda: self._guard(self._open_definition))
        menu.addAction("保存任务方案…", lambda: self._guard(self._save_definition))
        menu.addAction("另存任务代码…", lambda: self._guard(self._save_source))
        self.preview_action = menu.addAction("查看当前波形…", lambda: self._guard(self.show_preview))
        self.expand_action = menu.addAction("展开到通用工作台", lambda: self._guard(self.expand_to_free))
        more.setMenu(menu)
        head.addWidget(more)
        root.addLayout(head)
        self.form = W.QGridLayout()
        self.form.setHorizontalSpacing(5)
        self.form.setVerticalSpacing(3)
        root.addLayout(self.form)
        actions = W.QHBoxLayout()
        self.generate_button = self._button(actions, "生成", self.generate_preview)
        self.cancel_button = self._button(actions, "取消", lambda: self.session.cancel("已取消生成"))
        self.adopt_button = self._button(actions, "采用", self.adopt_current)
        self.status = W.QLabel("只暴露任务代码声明的参数")
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        root.addLayout(actions)
        self.session.changed.connect(self._refresh)
        self.session.ready.connect(self.waveform_ready)
        self.session.failed.connect(self.generation_failed)
        self._refresh()

    def _button(self, layout, title, callback):
        button = W.QPushButton(title)
        button.clicked.connect(lambda: self._guard(callback))
        layout.addWidget(button)
        return button

    def _guard(self, callback):
        try:
            return callback()
        except (ValueError, OSError, KeyError, TypeError, StopIteration) as exc:
            self.status.setText(str(exc))
            self.status.setToolTip(str(exc))

    def _build_fields(self):
        while self.form.count():
            item = self.form.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.fields = {}
        for i, field in enumerate(self.session.task.meta["parameters"]):
            key, kind = field["key"], field["type"]
            caption = W.QLabel(field["label"])
            caption.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(caption, i // 2, (i % 2) * 3)
            if kind == "boolean":
                widget = W.QCheckBox()
                widget.toggled.connect(self._parameters_edited)
            elif kind == "enum":
                widget = W.QComboBox()
                widget.addItems(field["choices"])
                widget.currentIndexChanged.connect(self._parameters_edited)
            else:
                widget = W.QLineEdit()
                widget.setMinimumWidth(45)
                widget.textEdited.connect(self._draft_edited)
                widget.editingFinished.connect(self._parameters_edited)
            widget.setToolTip(field.get("description", key))
            self.fields[key] = widget
            self.form.addWidget(widget, i // 2, (i % 2) * 3 + 1)
            unit = W.QLabel(field.get("unit", ""))
            unit.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(unit, i // 2, (i % 2) * 3 + 2)

    def _draft_edited(self):
        self._editing = True
        try:
            self.session.invalidate("参数正在编辑，回车或失焦后生效")
        finally:
            self._editing = False

    def _parameters_edited(self, *_):
        if self._editing:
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

    def _refresh(self):
        if self._closed:
            return
        task = self.session.task
        if task and task.sha256 != self._rendered_hash:
            self._build_fields()
            self._rendered_hash = task.sha256
        if task:
            self.title.setText(f"任务 {task.meta['name']} · v{task.meta['version']}")
            self.title.setToolTip(f"{task.meta['id']} · {task.meta['version']} · {task.sha256[:12]}")
            if not self._editing and not self.session.draft_error:
                for key, widget in self.fields.items():
                    blocked = widget.blockSignals(True)
                    value = self.session.parameters[key]
                    if isinstance(widget, W.QCheckBox):
                        widget.setChecked(value)
                    elif isinstance(widget, W.QComboBox):
                        widget.setCurrentText(value)
                    else:
                        widget.setText(str(value))
                    widget.blockSignals(blocked)
        valid = task is not None and not self.session.error and self.session.result_revision == self.session.revision
        self.adopt_button.setEnabled(valid)
        self.expand_action.setEnabled(valid)
        self.preview_action.setEnabled(valid)
        self.cancel_button.setEnabled(self.session.process is not None)
        self.generate_button.setEnabled(task is not None and not self.session.draft_error)
        if self.session.error:
            message = self.session.error.strip().splitlines()[-1]
        elif self.session.process:
            message = "生成中…"
        elif valid:
            result = self.session.result
            message = f"{len(result.time_s):,} 点 · {result.duration_s * 1e6:g} µs · 可采用"
        else:
            message = "待生成" if task else "请载入任务 Python 文件或编辑代码"
        self.status.setText(message)
        self.status.setToolTip(self.session.error or "\n".join(self.session.result.warnings if valid else []))
        if task and not self.session.draft_error:
            self.definition_changed.emit(self.get_definition())

    def set_task_source(self, source, parameters=None):
        self.session.set_source(source, parameters)

    def load_task_file(self, path):
        task = TaskDefinition.from_file(path)
        self.set_task_source(task.source)

    def get_definition(self):
        return self.session.definition()

    def set_definition(self, definition):
        definition = validate_instance(definition, self.profile)
        self.set_task_source(definition["task"]["source"], definition["parameters"])

    def generate_preview(self):
        self.session.generate()

    def current_result(self):
        return self.session.current_result()

    def adopt_current(self):
        result = self.current_result()
        self.adopted.emit(dict(definition=self.get_definition(), result=result, revision=self.session.revision))

    def expand_to_free(self):
        self.freeRequested.emit(self.session.expanded_definition())

    def show_preview(self):
        result = self.current_result()
        import pyqtgraph as pg
        dialog = W.QDialog(self)
        dialog.setWindowTitle("当前生成结果 · 不下发设备")
        dialog.resize(650, 320)
        box = W.QVBoxLayout(dialog)
        plot = pg.PlotWidget(background="w")
        plot.setLabel("bottom", "时间", units="s")
        plot.addLegend()
        for index, (key, values) in enumerate(result.channels.items()):
            plot.plot(result.time_s, values, name=key, pen=pg.mkPen(("#168575", "#6b78b5")[index % 2]))
        box.addWidget(plot)
        note = W.QLabel("\n".join(result.warnings))
        note.setTextFormat(QtCore.Qt.PlainText)
        note.setWordWrap(True)
        box.addWidget(note)
        dialog.exec_()

    def bind_current(self, bindings=None, device_id=None, slot=None):
        self.current_result()  # Publish only a successfully generated current source/parameter revision.
        target = bindings or self.bindings
        uid = device_id or self.device_id
        if target is None or not uid:
            raise ValueError("请先指定注册表和设备")
        reference = target.bind(uid, slot or self.slot, self.session.task)
        self.status.setText("设备任务关联已保存；未上传波形")
        return reference

    def load_bound_task(self, *, reload=True):
        if self.bindings is None or not self.device_id:
            raise ValueError("请先指定注册表和设备")
        task = self.bindings.load(self.device_id, self.slot, reload=reload)
        self.set_task_source(task.source)

    def _load_code(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "载入任务定义", "", "Python (*.py)")
        if path:
            self.load_task_file(path)

    def _save_source(self):
        if self.session.task is None:
            raise ValueError("请先加载任务")
        path, _ = W.QFileDialog.getSaveFileName(self, "另存任务代码", self.session.task.meta["id"] + ".py", "Python (*.py)")
        if path:
            Path(path).write_text(self.session.task.source, encoding="utf-8")

    def _save_definition(self):
        definition = self.get_definition()
        path, _ = W.QFileDialog.getSaveFileName(self, "保存任务方案", "task.json", "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps(definition, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

    def _open_definition(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "打开任务方案", "", "JSON (*.json)")
        if path:
            if Path(path).stat().st_size > 2 * 1024 * 1024:
                raise ValueError("方案超过 2 MiB")
            self.set_definition(json.loads(Path(path).read_text(encoding="utf-8-sig")))

    def edit_code(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("任务定义代码 · 可信本地 Python")
        dialog.resize(760, 560)
        box = W.QVBoxLayout(dialog)
        box.addWidget(W.QLabel("TASK 声明公开参数；build(parameters, profile) 返回 v2 波形定义。应用代码不更新设备关联。"))
        code = W.QPlainTextEdit(self.session.task.source if self.session.task else
                               "# TASK = {...}：协议见 waveform_editor/README.md\n# def build(parameters, profile): ...\n")
        code.setObjectName("taskSourceEditor")
        box.addWidget(code)
        error = W.QLabel()
        error.setTextFormat(QtCore.Qt.PlainText)
        error.setWordWrap(True)
        box.addWidget(error)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Apply | W.QDialogButtonBox.Cancel)
        def apply():
            try:
                self.set_task_source(code.toPlainText())
                dialog.accept()
            except (ValueError, TypeError) as exc:
                error.setText(str(exc))
        buttons.button(W.QDialogButtonBox.Apply).clicked.connect(apply)
        buttons.rejected.connect(dialog.reject)
        box.addWidget(buttons)
        dialog.exec_()

    def binding_dialog(self):
        from .task_binding_dialog import TaskBindingDialog
        TaskBindingDialog(self).exec_()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self.session.changed.disconnect(self._refresh)
        self.session.ready.disconnect(self.waveform_ready)
        self.session.failed.disconnect(self.generation_failed)
        if self._owns_session:
            self.session.shutdown()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)
