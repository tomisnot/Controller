"""Task dialog: configure one task instance.

A task owns one parameter set and produces the waveforms of its channels; the
channels are outputs, so the dialog shows the parameters once. The dialog
borrows the sessions owned by the device block: it edits their shared
parameters, starts generation and asks for adopt/delete.
"""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5 import QtCore, QtWidgets as W

from .fields import field_row, make_field, read_field, write_field
from .tasks import TaskDefinition, validate_instance


class TaskDialog(W.QDialog):
    adopted = QtCore.pyqtSignal(dict)   # {channel: schema-3 definition}
    deleted = QtCore.pyqtSignal(list)   # channels of the removed task

    def __init__(self, kind, channels, sessions, colors=None, parent=None, host=None):
        super().__init__(parent)
        self.kind = kind
        self.host = host
        self.channels = list(channels)
        self.sessions = {channel: sessions[channel] for channel in self.channels}
        self.colors = colors or {}
        self.fields = {}
        self._editing = False
        self._closed = False
        self._rendered_hash = None
        self._preview_pending = False
        self._before = {channel: dict(session.parameters) for channel, session in self.sessions.items()}
        self.setWindowTitle("任务配置")
        self.resize(760, 520)
        self.setStyleSheet("QDialog { background:#ffffff; }")

        root = W.QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(6)
        head = W.QHBoxLayout()
        head.setSpacing(6)
        self.title = W.QPushButton("载入任务文件…")
        self.title.setObjectName("taskDialogTitle")
        self.title.setFlat(True)
        self.title.setCursor(QtCore.Qt.PointingHandCursor)
        self.title.setStyleSheet(
            "QPushButton#taskDialogTitle { border:none; background:transparent; text-align:left;"
            " color:#2f6fd0; font-weight:600; font-size:14px; padding:0; }"
            "QPushButton#taskDialogTitle:hover { color:#1c4f9c; }")
        self.title.clicked.connect(self._load_file)
        head.addWidget(self.title, 1)
        self.code_button = self._button(head, "编辑代码…", self.edit_code)
        self.more_button = W.QToolButton()
        self.more_button.setText("更多")
        self.more_button.setPopupMode(W.QToolButton.InstantPopup)
        menu = W.QMenu(self.more_button)
        menu.addAction("打开任务方案…", self._open_plan)
        menu.addAction("保存任务方案…", self._save_plan)
        menu.addAction("另存任务代码…", self._save_source)
        menu.addAction("查看当前波形…", self._preview)
        menu.addSeparator()
        menu.addAction("删除任务", self._delete)
        self.more_button.setMenu(menu)
        head.addWidget(self.more_button)
        root.addLayout(head)

        self.channel_label = W.QLabel("")
        self.channel_label.setStyleSheet("color:#8b93a1;")
        root.addWidget(self.channel_label)
        self.form = W.QVBoxLayout()
        self.form.setSpacing(3)
        root.addLayout(self.form)
        root.addStretch(1)

        footer = W.QHBoxLayout()
        footer.setSpacing(6)
        self.confirm_button = self._button(footer, "确认", self.confirm)
        self.status = W.QLabel("选择任务文件后确认")
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        root.addLayout(footer)

        for session in self.sessions.values():
            session.changed.connect(self._refresh)
        self._refresh()

    # -- small helpers ----------------------------------------------------- #
    def _button(self, layout, title, callback):
        button = W.QPushButton(title)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def _guard(self, callback):
        try:
            return callback()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.status.setText(str(exc))
            self.status.setToolTip(str(exc))

    def _first(self):
        for channel in self.channels:
            session = self.sessions[channel]
            if session.task is not None:
                return session
        return self.sessions[self.channels[0]] if self.channels else None

    # -- layout ------------------------------------------------------------ #
    def _build_fields(self):
        while self.form.count():
            item = self.form.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.fields = {}
        first = self._first()
        if first is None or first.task is None:
            return
        for field in first.task.meta["parameters"]:
            key = field["key"]
            widget = make_field(field, first.parameters.get(key, field.get("default")))
            if isinstance(widget, W.QCheckBox):
                widget.toggled.connect(lambda *_args: self._edited())
            elif isinstance(widget, W.QComboBox):
                widget.currentIndexChanged.connect(lambda *_args: self._edited())
            else:
                widget.setMinimumWidth(60)
                widget.textEdited.connect(lambda *_args: self._draft())
                widget.editingFinished.connect(self._edited)
            self.fields[key] = widget
            self.form.addLayout(field_row(field, widget))
        self._fill_values()

    def _fill_values(self):
        first = self._first()
        if first is None or self._editing or first.draft_error:
            return
        for key, widget in self.fields.items():
            write_field(widget, first.parameters.get(key))

    # -- editing ----------------------------------------------------------- #
    def _draft(self):
        self._editing = True
        try:
            for session in self.sessions.values():
                session.invalidate("参数正在编辑，回车或失焦后生效")
        finally:
            self._editing = False

    def _edited(self):
        if self._editing:
            return
        first = self._first()
        if first is None or first.task is None or not self.fields:
            return
        self._editing = True
        try:
            parameters = {}
            for field in first.task.meta["parameters"]:
                parameters[field["key"]] = read_field(field, self.fields[field["key"]])
            parameters = first.task.validate_parameters(parameters)
            for session in self.sessions.values():
                session.set_parameters(parameters)
        except (ValueError, TypeError) as exc:
            for session in self.sessions.values():
                session.invalidate(str(exc))
        finally:
            self._editing = False

    # -- task source ------------------------------------------------------- #
    def _set_source(self, source, parameters=None):
        task = TaskDefinition(source)
        if self.host is not None:
            wanted = self.host.channels_for_task(len(task.channels), self.channels)
            if wanted is None:
                raise ValueError(
                    f"任务声明 {len(task.channels)} 个通道，这台设备没有足够的空通道")
            if list(wanted) != list(self.channels):
                self._rebind(wanted)
        values = dict(parameters) if isinstance(parameters, dict) else None
        if values is None:
            first = self._first()
            if first is not None and first.task is not None:
                values = dict(first.parameters)
        for channel in self.channels:
            session = self.sessions[channel]
            try:
                session.set_source(source, values)
            except (ValueError, TypeError):
                session.set_source(source, None)
        self._rendered_hash = None
        self._refresh()

    def _rebind(self, channels):
        for session in self.sessions.values():
            try:
                session.changed.disconnect(self._refresh)
            except TypeError:
                pass
        sessions = {channel: self.host.session_for(channel) for channel in channels}
        self.channels = [str(channel) for channel in channels]
        self.sessions = sessions
        for session in sessions.values():
            session.changed.connect(self._refresh)
        self._before = {channel: dict(session.parameters)
                        for channel, session in sessions.items()}
        self._rendered_hash = None

    def _load_file(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "载入任务定义", "", "Python (*.py)")
        if not path:
            return
        try:
            self._set_source(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            self.status.setToolTip(str(exc))

    def edit_code(self):
        first = self._first()
        code = W.QPlainTextEdit(first.task.source if first is not None and first.task else
                                "# TASK = {...}：协议见 waveform_editor/README.md\n"
                                "# def build(parameters, profile): ...\n")
        dialog = W.QDialog(self)
        dialog.setWindowTitle("任务定义代码 · 可信本地 Python")
        dialog.resize(760, 560)
        box = W.QVBoxLayout(dialog)
        box.addWidget(W.QLabel("TASK 声明公开参数；build(parameters, profile) 返回 v2 波形定义。"))
        box.addWidget(code)
        error = W.QLabel()
        error.setTextFormat(QtCore.Qt.PlainText)
        error.setWordWrap(True)
        box.addWidget(error)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Apply | W.QDialogButtonBox.Cancel)

        def apply():
            try:
                self._set_source(code.toPlainText())
                dialog.accept()
            except (ValueError, TypeError) as exc:
                error.setText(str(exc))

        buttons.button(W.QDialogButtonBox.Apply).clicked.connect(apply)
        buttons.rejected.connect(dialog.reject)
        box.addWidget(buttons)
        dialog.exec_()

    # -- confirmation ------------------------------------------------------ #
    def confirm(self):
        """Write the task definition for every channel; no code is executed here."""
        for channel in self.channels:
            session = self.sessions[channel]
            if session.task is None or session.draft_error:
                self.status.setText("请先载入任务定义")
                return
        definitions = {}
        for channel in self.channels:
            try:
                definitions[channel] = self.sessions[channel].definition()
            except (ValueError, TypeError) as exc:
                self.status.setText(str(exc))
                return
        self.adopted.emit(definitions)
        self.accept()

    def _delete(self):
        if W.QMessageBox.question(
                self, "删除任务", "从这台设备移除该任务？未提交的修改会一起丢弃。") != W.QMessageBox.Yes:
            return
        self.deleted.emit(list(self.channels))
        self.accept()

    def _preview(self):
        sessions = [self.sessions[channel] for channel in self.channels
                    if self.sessions[channel].task is not None]
        if not sessions:
            self.status.setText("请先载入任务定义")
            return
        missing = [session for session in sessions if not self._has_result(session)]
        if missing:
            self._preview_pending = True
            for session in missing:
                self._guard(session.generate)
            self.status.setText("正在生成预览…")
            return
        self._show_preview(sessions)

    @staticmethod
    def _has_result(session):
        try:
            session.current_result()
            return True
        except ValueError:
            return False

    def _maybe_preview(self):
        if not self._preview_pending:
            return
        sessions = [self.sessions[channel] for channel in self.channels
                    if self.sessions[channel].task is not None]
        if sessions and all(self._has_result(session) for session in sessions):
            self._preview_pending = False
            self._show_preview(sessions)

    def _show_preview(self, sessions):
        results = [session.current_result() for session in sessions]
        import pyqtgraph as pg
        dialog = W.QDialog(self)
        dialog.setWindowTitle("当前生成结果 · 不下发设备")
        dialog.resize(650, 320)
        box = W.QVBoxLayout(dialog)
        plot = pg.PlotWidget(background="w")
        plot.setLabel("bottom", "时间", units="s")
        plot.addLegend()
        for row, result in enumerate(results):
            for key, values in result.channels.items():
                plot.plot(result.time_s, values, name=key if len(results) == 1 else f"{row + 1}/{key}",
                          pen=pg.mkPen(("#168575", "#6b78b5", "#d08a3f", "#9a6ad1")[row % 4]))
        box.addWidget(plot)
        note = W.QLabel("\n".join(warning for result in results for warning in result.warnings))
        note.setTextFormat(QtCore.Qt.PlainText)
        note.setWordWrap(True)
        box.addWidget(note)
        dialog.exec_()

    # -- plans ------------------------------------------------------------- #
    def _open_plan(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "打开任务方案", "", "JSON (*.json)")
        if not path:
            return
        if Path(path).stat().st_size > 2 * 1024 * 1024:
            raise ValueError("方案超过 2 MiB")
        definition = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        try:
            definition = validate_instance(definition, self.kind)
        except (ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            return
        self._set_source(definition["task"]["source"], definition["parameters"])

    def _save_plan(self):
        first = self._first()
        if first is None or first.task is None:
            self.status.setText("请先加载任务")
            return
        try:
            definition = first.definition()
        except (ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            return
        path, _ = W.QFileDialog.getSaveFileName(self, "保存任务方案", "task.json", "JSON (*.json)")
        if path:
            Path(path).write_text(
                json.dumps(definition, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

    def _save_source(self):
        first = self._first()
        if first is None or first.task is None:
            self.status.setText("请先加载任务")
            return
        path, _ = W.QFileDialog.getSaveFileName(
            self, "另存任务代码", first.task.meta["id"] + ".py", "Python (*.py)")
        if path:
            Path(path).write_text(first.task.source, encoding="utf-8")

    # -- refresh / lifetime ------------------------------------------------ #
    def _refresh(self):
        if self._closed:
            return
        first = self._first()
        task = first.task if first is not None else None
        if task is None:
            self.title.setText("载入任务文件…")
            self.code_button.setEnabled(False)
            self.channel_label.setText("")
        else:
            self.title.setText(f"{task.meta['name']} · v{task.meta['version']}")
            self.title.setToolTip(f"{task.meta['id']} · {task.sha256[:12]}")
            self.code_button.setEnabled(True)
            self.channel_label.setText("输出通道：" + "  ".join(str(c) for c in self.channels))
        if task is not None and task.sha256 != self._rendered_hash:
            self._build_fields()
            self._rendered_hash = task.sha256
        elif task is not None:
            self._fill_values()
        sessions = list(self.sessions.values())
        ready = bool(sessions) and all(
            session.task is not None and not session.draft_error for session in sessions)
        self.confirm_button.setEnabled(ready)
        errors = [session.draft_error.strip().splitlines()[-1]
                  for session in sessions if session.draft_error]
        if errors:
            message = errors[-1]
        elif ready:
            message = f"{len(sessions)} 个输出通道 · 确认后写入设备"
        else:
            message = "请载入任务文件或编辑代码"
        self.status.setText(message)
        self.status.setToolTip("\n".join(errors) or "\n".join(
            warning for session in sessions if session.result
            for warning in session.result.warnings))
        self._maybe_preview()

    def reject(self):
        self._restore()
        super().reject()

    def _restore(self):
        for channel, values in self._before.items():
            session = self.sessions.get(channel)
            if session is None or session.task is None:
                continue
            try:
                session.set_parameters(values)
            except (ValueError, TypeError):
                pass

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        for session in self.sessions.values():
            try:
                session.changed.disconnect(self._refresh)
            except TypeError:
                pass
