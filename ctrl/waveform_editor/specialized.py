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

    taskDeleted = QtCore.pyqtSignal(list)

    def __init__(self, kind="AWG", parent=None, *, session=None):
        super().__init__(parent)
        self._owns_session = session is None
        self.kind = kind
        self.session = session or TaskSession(kind, self)
        self._editing, self._closed, self._rendered_hash = False, False, None
        self.fields = {}
        self.fields_by_channel = {}
        self.sessions = {}
        self.channels = []
        self.groups = []
        self._group_mode = False
        self._menu_group = 0
        root = W.QVBoxLayout(self)
        root.setContentsMargins(3, 2, 3, 2)
        root.setSpacing(3)
        self.head_bar = W.QWidget()
        head = W.QHBoxLayout(self.head_bar)
        head.setContentsMargins(0, 0, 0, 0)
        self.title = W.QPushButton("加载任务定义…")
        self.title.setObjectName("taskLink")
        self.title.setFlat(True)
        self.title.setCursor(QtCore.Qt.PointingHandCursor)
        self.title.setStyleSheet(
            "QPushButton#taskLink { border:none; background:transparent; text-align:left;"
            " color:#2f6fd0; font-weight:600; padding:0; }"
            "QPushButton#taskLink:hover { color:#1c4f9c; }")
        self.title.clicked.connect(self._title_clicked)
        head.addWidget(self.title, 1)
        self.load_button = self._button(head, "载入代码", self._load_code)
        self.edit_button = self._button(head, "编辑代码…", self.edit_code)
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
        self.more_button = more
        head.addWidget(more)
        root.addWidget(self.head_bar)
        self.form = W.QGridLayout()
        self.form.setHorizontalSpacing(5)
        self.form.setVerticalSpacing(3)
        root.addLayout(self.form)
        actions = W.QHBoxLayout()
        self.actions_bar = W.QWidget()
        actions = W.QHBoxLayout(self.actions_bar)
        actions.setContentsMargins(0, 0, 0, 0)
        self.generate_button = self._button(actions, "生成", self.generate_preview)
        self.cancel_button = self._button(actions, "取消", self._cancel)
        self.adopt_button = self._button(actions, "采用", self.adopt_current)
        self.status = W.QLabel("只暴露任务代码声明的参数")
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        root.addWidget(self.actions_bar)
        self.session.changed.connect(self._refresh)
        self.session.ready.connect(self.waveform_ready)
        self.session.failed.connect(self.generation_failed)
        self._refresh()

    def _button(self, layout, title, callback):
        button = W.QPushButton(title)
        button.clicked.connect(lambda: self._guard(callback))
        layout.addWidget(button)
        return button

    def _title_clicked(self):
        if self._group_mode:
            return
        self.edit_code() if self.session.task else self._load_code()

    def _group_action(self, index, callback):
        self._menu_group = index
        self._guard(callback)

    def _guard(self, callback):
        try:
            return callback()
        except (ValueError, OSError, KeyError, TypeError, StopIteration) as exc:
            self.status.setText(str(exc))
            self.status.setToolTip(str(exc))

    def _new_session(self, channel, source=None, parameters=None):
        session = TaskSession(self.kind, self, channel=channel)
        session.changed.connect(self._refresh)
        session.ready.connect(self.waveform_ready)
        session.failed.connect(self.generation_failed)
        if source:
            session.set_source(source, parameters)
        return session

    def reset(self):
        for session in self.sessions.values():
            session.shutdown()
        if self._owns_session and self.session not in self.sessions.values():
            self.session.shutdown()
        self.sessions = {}
        self.groups = []
        self._group_mode = False
        self.channels = []
        self.fields = {}
        self.fields_by_channel = {}
        self.session = self._new_session(None)
        self._rendered_hash = None
        self._build_fields()
        self._refresh()

    def set_groups(self, groups):
        """Mirror the host's task cards: one parameter block per task instance."""
        for session in self.sessions.values():
            session.shutdown()
        if self._owns_session and self.session not in self.sessions.values():
            self.session.shutdown()
        self.sessions = {}
        self.groups = []
        self.fields_by_channel = {}
        self._group_mode = True
        for spec in groups:
            channels = [str(channel) for channel in spec.get("channels") or []]
            definitions = spec.get("definitions") or {}
            source = None
            if definitions:
                first = next(iter(definitions.values()))
                source = ((first or {}).get("task") or {}).get("source")
            task = TaskDefinition(source) if source else None
            sessions = {}
            for channel in channels:
                definition = definitions.get(channel) or {}
                sessions[channel] = self._new_session(
                    channel, source, definition.get("parameters") if definition else None)
            self.sessions.update(sessions)
            self.groups.append({"channels": channels, "source": source, "task": task})
        self.channels = [channel for group in self.groups for channel in group["channels"]]
        self.session = next(iter(self.sessions.values()), self._new_session(None))
        self._rendered_hash = None
        self._build_fields()
        self._refresh()

    def _load_group_file(self, index):
        path, _ = W.QFileDialog.getOpenFileName(self, "载入任务定义", "", "Python (*.py)")
        if path:
            try:
                self._set_group_source(index, Path(path).read_text(encoding="utf-8-sig"))
            except (ValueError, OSError, TypeError) as exc:
                self.status.setText(str(exc))
                self.status.setToolTip(str(exc))

    def _delete_group(self, index):
        group = self.groups[index]
        channels = list(group["channels"])
        for channel in channels:
            session = self.sessions.pop(channel, None)
            if session is not None:
                session.shutdown()
        self.groups.pop(index)
        self.session = next(iter(self.sessions.values()), self._new_session(None))
        self._build_fields()
        self._refresh()
        self.taskDeleted.emit(channels)

    def _set_group_source(self, index, source):
        task = TaskDefinition(source)
        group = self.groups[index]
        if len(task.channels) != len(group["channels"]):
            raise ValueError(f"任务声明 {len(task.channels)} 通道，当前任务块有 {len(group['channels'])} 通道")
        for channel in group["channels"]:
            session = self.sessions.get(channel)
            if session is not None:
                session.set_source(source, None)
        group["source"] = source
        group["task"] = task
        self._build_fields()
        self._refresh()

    def _session_for(self, channel=None):
        if self._group_mode:
            return self.sessions.get(channel or (self.channels[0] if self.channels else ""))
        return self.session

    def _build_fields(self):
        while self.form.count():
            item = self.form.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.fields = {}
        self.fields_by_channel = {}
        if self._group_mode:
            for index, group in enumerate(self.groups):
                channels = group["channels"]
                task = group["task"]
                box = W.QGroupBox(" ".join(str(channel) for channel in channels))
                box.setObjectName("taskGroupBlock")
                outer = W.QVBoxLayout(box)
                head = W.QHBoxLayout()
                if task is None:
                    file_button = W.QPushButton("选择任务文件…")
                    file_button.clicked.connect(lambda _checked=False, i=index: self._load_group_file(i))
                else:
                    file_button = W.QPushButton(task.meta.get("name") or "任务文件")
                    file_button.setFlat(True)
                    file_button.setCursor(QtCore.Qt.PointingHandCursor)
                    file_button.setStyleSheet(
                        "QPushButton { border:none; background:transparent; text-align:left;"
                        " color:#2f6fd0; font-weight:600; padding:0; }"
                        "QPushButton:hover { color:#1c4f9c; }")
                    file_button.clicked.connect(lambda _checked=False, i=index: self.edit_code(i))
                head.addWidget(file_button, 1)
                more = W.QToolButton()
                more.setText("更多")
                more.setPopupMode(W.QToolButton.InstantPopup)
                menu = W.QMenu(more)
                menu.addAction("打开任务方案…", lambda _checked=False, i=index: self._group_action(
                    i, self._open_definition))
                menu.addAction("保存任务方案…", lambda _checked=False, i=index: self._group_action(
                    i, self._save_definition))
                menu.addAction("另存任务代码…", lambda _checked=False, i=index: self._group_action(
                    i, self._save_source))
                menu.addAction("查看当前波形…", lambda _checked=False, i=index: self._group_action(
                    i, self.show_preview))
                menu.addAction("展开到通用工作台", lambda _checked=False, i=index: self._group_action(
                    i, self.expand_to_free))
                more.setMenu(menu)
                head.addWidget(more)
                delete = W.QPushButton("删除")
                delete.clicked.connect(lambda _checked=False, i=index: self._delete_group(i))
                head.addWidget(delete)
                outer.addLayout(head)
                grid = W.QGridLayout()
                grid.setHorizontalSpacing(8)
                grid.setVerticalSpacing(2)
                for column, channel in enumerate(channels):
                    session = self.sessions.get(channel)
                    state = session.task if session else None
                    holder = W.QVBoxLayout()
                    channel_fields = {}
                    if state is not None:
                        for field in state.meta["parameters"]:
                            key, kind = field["key"], field["type"]
                            row = W.QHBoxLayout()
                            caption = W.QLabel(field["label"])
                            caption.setTextFormat(QtCore.Qt.PlainText)
                            row.addWidget(caption)
                            if kind == "boolean":
                                widget = W.QCheckBox()
                                widget.toggled.connect(lambda *_, c=channel: self._parameters_edited(c))
                            elif kind == "enum":
                                widget = W.QComboBox()
                                widget.addItems(field["choices"])
                                widget.currentIndexChanged.connect(lambda *_, c=channel: self._parameters_edited(c))
                            else:
                                widget = W.QLineEdit()
                                widget.setMinimumWidth(45)
                                widget.textEdited.connect(lambda *_, c=channel: self._draft_edited(c))
                                widget.editingFinished.connect(lambda c=channel: self._parameters_edited(c))
                            widget.setToolTip(field.get("description", key))
                            channel_fields[key] = widget
                            row.addWidget(widget, 1)
                            unit = W.QLabel(field.get("unit", ""))
                            unit.setTextFormat(QtCore.Qt.PlainText)
                            row.addWidget(unit)
                            holder.addLayout(row)
                    self.fields_by_channel[channel] = channel_fields
                    cell = W.QWidget()
                    cell.setLayout(holder)
                    grid.addWidget(cell, 0, column)
                outer.addLayout(grid)
                self.form.addWidget(box, index, 0, 1, 6)
            if self.fields_by_channel:
                self.fields = dict(next(iter(self.fields_by_channel.values())))
            return
        task = self.session.task
        if task is None:
            return
        for i, field in enumerate(task.meta["parameters"]):
            key, kind = field["key"], field["type"]
            caption = W.QLabel(field["label"])
            caption.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(caption, i // 2, (i % 2) * 3)
            if kind == "boolean":
                widget = W.QCheckBox()
                widget.toggled.connect(lambda *_: self._parameters_edited())
            elif kind == "enum":
                widget = W.QComboBox()
                widget.addItems(field["choices"])
                widget.currentIndexChanged.connect(lambda *_: self._parameters_edited())
            else:
                widget = W.QLineEdit()
                widget.setMinimumWidth(45)
                widget.textEdited.connect(lambda *_: self._draft_edited())
                widget.editingFinished.connect(lambda: self._parameters_edited())
            widget.setToolTip(field.get("description", key))
            self.fields[key] = widget
            self.form.addWidget(widget, i // 2, (i % 2) * 3 + 1)
            unit = W.QLabel(field.get("unit", ""))
            unit.setTextFormat(QtCore.Qt.PlainText)
            self.form.addWidget(unit, i // 2, (i % 2) * 3 + 2)

    def _draft_edited(self, channel=None):
        session = self._session_for(channel)
        if session is None:
            return
        self._editing = True
        try:
            session.invalidate("参数正在编辑，回车或失焦后生效")
        finally:
            self._editing = False

    def _parameters_edited(self, channel=None):
        if self._editing:
            return
        session = self._session_for(channel)
        if session is None or session.task is None:
            return
        fields = self.fields_by_channel.get(channel) if self._group_mode else self.fields
        if not fields:
            return
        self._editing = True
        try:
            parameters = {}
            for field in session.task.meta["parameters"]:
                key, kind = field["key"], field["type"]
                widget = fields[key]
                if kind == "boolean":
                    value = widget.isChecked()
                elif kind == "enum":
                    value = widget.currentText()
                elif kind == "integer":
                    value = int(widget.text())
                else:
                    value = float(widget.text())
                parameters[key] = value
            session.set_parameters(parameters)
        except (ValueError, TypeError) as exc:
            session.invalidate(str(exc))
        finally:
            self._editing = False

    def _refresh(self):
        if self._closed:
            return
        self.head_bar.setVisible(not self._group_mode)
        for button in (self.generate_button, self.cancel_button, self.adopt_button):
            button.setVisible(not self._group_mode)
        if self._group_mode:
            self._refresh_groups()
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

    def _refresh_groups(self):
        sessions = list(self.sessions.values())
        first = sessions[0] if sessions else None
        task = first.task if first else None
        if self._group_mode:
            self.title.setText(f"{len(self.groups)} 个任务")
            self.title.setToolTip("每个任务块对应前端已分配的一个任务")
        elif task:
            self.title.setText(f"任务 {task.meta['name']} · v{task.meta['version']} · {len(sessions)} 通道")
            self.title.setToolTip(f"{task.meta['id']} · {task.meta['version']} · {task.sha256[:12]}")
        else:
            self.title.setText("加载任务定义…")
        for channel, session in self.sessions.items():
            if session.task is None or self._editing or session.draft_error:
                continue
            for key, widget in self.fields_by_channel.get(channel, {}).items():
                blocked = widget.blockSignals(True)
                value = session.parameters.get(key)
                if isinstance(widget, W.QCheckBox):
                    widget.setChecked(value)
                elif isinstance(widget, W.QComboBox):
                    widget.setCurrentText(value)
                else:
                    widget.setText(str(value))
                widget.blockSignals(blocked)
        valid = bool(sessions) and all(
            session.task is not None and not session.error
            and session.result_revision == session.revision for session in sessions)
        self.adopt_button.setEnabled(valid)
        self.expand_action.setEnabled(valid)
        self.preview_action.setEnabled(valid)
        self.cancel_button.setEnabled(any(session.process is not None for session in sessions))
        self.generate_button.setEnabled(bool(sessions) and all(
            session.task is not None and not session.draft_error for session in sessions))
        errors = [session.error.strip().splitlines()[-1] for session in sessions if session.error]
        if errors:
            message = errors[-1]
        elif any(session.process is not None for session in sessions):
            message = "生成中…"
        elif valid:
            message = f"{len(self.groups)} 个任务 · 可采用" if self._group_mode else f"{len(sessions)} 通道 · 可采用"
        else:
            message = "待生成" if sessions and all(session.task for session in sessions) else "请载入任务 Python 文件或编辑代码"
        self.status.setText(message)
        self.status.setToolTip("\n".join(errors) or "\n".join(
            warning for session in sessions if session.result
            for warning in session.result.warnings))
        if task and self.session.task is not None and not any(session.draft_error for session in sessions):
            self.definition_changed.emit(self.get_definition())

    def set_task_source(self, source, parameters=None):
        if self._group_mode and self.groups:
            self._set_group_source(0, source)
            return
        task = TaskDefinition(source)
        channels = list(task.channels)
        if len(channels) > 1:
            group = task.group_id(channels)
            definitions = {}
            for channel in channels:
                values = parameters.get(channel) if isinstance(parameters, dict) and channel in parameters else None
                values = values or task.defaults()
                definitions[channel] = task.slice(channel, values, group)
            self.set_groups([{"channels": channels, "definitions": definitions}])
            return
        self.channels = channels
        self.session.set_source(source, parameters if isinstance(parameters, dict) else None)
        self._rendered_hash = None
        self._build_fields()
        self._refresh()

    def load_task_file(self, path):
        task = TaskDefinition.from_file(path)
        self.set_task_source(task.source)

    def get_definition(self):
        if self._group_mode:
            first = next(iter(self.sessions.values()), None)
            if first is not None:
                return first.definition()
        return self.session.definition()

    def set_definition(self, definition):
        definition = validate_instance(definition, self.session.kind)
        if self._group_mode and self.groups:
            self._set_group_source(0, definition["task"]["source"])
            return
        task = TaskDefinition(definition["task"]["source"])
        if len(task.channels) > 1:
            parameters = {channel: definition.get("parameters") for channel in task.channels}
            self.set_task_source(definition["task"]["source"], parameters)
            return
        self.set_task_source(definition["task"]["source"], definition["parameters"])

    def _cancel(self):
        if self._group_mode:
            for session in self.sessions.values():
                session.cancel("已取消生成")
            return
        self.session.cancel("已取消生成")

    def generate_preview(self):
        if self._group_mode:
            for session in self.sessions.values():
                if session.task is not None:
                    session.generate()
            return
        self.session.generate()

    def current_result(self):
        return self.session.current_result()

    def adopt_current(self):
        if self._group_mode:
            sessions = list(self.sessions.values())
            if not sessions or any(
                    session.task is None or session.error
                    or session.result_revision != session.revision for session in sessions):
                raise ValueError("每个任务块都需要先完成当前版本的生成")
            definitions = {channel: session.definition() for channel, session in self.sessions.items()}
            results = {channel: session.current_result() for channel, session in self.sessions.items()}
            self.adopted.emit(dict(definitions=definitions, results=results,
                                   revision=max(session.revision for session in sessions)))
            return
        result = self.current_result()
        self.adopted.emit(dict(definition=self.get_definition(), result=result, revision=self.session.revision))

    def expand_to_free(self):
        if self._group_mode:
            group = self.groups[self._menu_group]
            session = self.sessions.get(group["channels"][0]) if group["channels"] else None
            if session is None or session.task is None:
                raise ValueError("请先加载任务")
            self.freeRequested.emit(session.expanded_definition())
            return
        self.freeRequested.emit(self.session.expanded_definition())

    def show_preview(self):
        if self._group_mode:
            group = self.groups[self._menu_group]
            results = [self.sessions[channel].current_result() for channel in group["channels"]
                       if channel in self.sessions and self.sessions[channel].task is not None]
            if not results:
                raise ValueError("该任务还没有生成结果")
        else:
            results = [self.current_result()]
        import pyqtgraph as pg
        dialog = W.QDialog(self)
        dialog.setWindowTitle("当前生成结果 · 不下发设备")
        dialog.resize(650, 320)
        box = W.QVBoxLayout(dialog)
        plot = pg.PlotWidget(background="w")
        plot.setLabel("bottom", "时间", units="s")
        plot.addLegend()
        for row, result in enumerate(results):
            for index, (key, values) in enumerate(result.channels.items()):
                plot.plot(result.time_s, values, name=key if len(results) == 1 else f"{row + 1}/{key}",
                          pen=pg.mkPen(("#168575", "#6b78b5", "#d08a3f", "#9a6ad1")[row % 4]))
        box.addWidget(plot)
        note = W.QLabel("\n".join(w for result in results for w in result.warnings))
        note.setTextFormat(QtCore.Qt.PlainText)
        note.setWordWrap(True)
        box.addWidget(note)
        dialog.exec_()

    def _load_code(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "载入任务定义", "", "Python (*.py)")
        if path:
            self.load_task_file(path)

    def _save_source(self):
        task = self.groups[self._menu_group]["task"] if self._group_mode else self.session.task
        if task is None:
            raise ValueError("请先加载任务")
        path, _ = W.QFileDialog.getSaveFileName(self, "另存任务代码", task.meta["id"] + ".py", "Python (*.py)")
        if path:
            Path(path).write_text(task.source, encoding="utf-8")

    def _save_definition(self):
        if self._group_mode:
            group = self.groups[self._menu_group]
            session = self.sessions.get(group["channels"][0]) if group["channels"] else None
            if session is None or session.task is None:
                raise ValueError("请先加载任务")
            definition = session.definition()
        else:
            definition = self.get_definition()
        path, _ = W.QFileDialog.getSaveFileName(self, "保存任务方案", "task.json", "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps(definition, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

    def _open_definition(self):
        path, _ = W.QFileDialog.getOpenFileName(self, "打开任务方案", "", "JSON (*.json)")
        if not path:
            return
        if Path(path).stat().st_size > 2 * 1024 * 1024:
            raise ValueError("方案超过 2 MiB")
        definition = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not self._group_mode:
            self.set_definition(definition)
            return
        group = self.groups[self._menu_group]
        task = TaskDefinition((definition.get("task") or {}).get("source"))
        if len(task.channels) != len(group["channels"]):
            raise ValueError(f"任务声明 {len(task.channels)} 通道，当前任务块有 {len(group['channels'])} 通道")
        self._set_group_source(self._menu_group, task.source)
        for channel in group["channels"]:
            session = self.sessions.get(channel)
            if session is not None:
                session.set_parameters(definition.get("parameters") or task.defaults())

    def edit_code(self, index=0):
        task = None
        if self._group_mode:
            if not self.groups:
                return
            task = self.groups[index]["task"]
        else:
            task = self.session.task
        dialog = W.QDialog(self)
        dialog.setWindowTitle("任务定义代码 · 可信本地 Python")
        dialog.resize(760, 560)
        box = W.QVBoxLayout(dialog)
        box.addWidget(W.QLabel("TASK 声明公开参数；build(parameters, profile) 返回 v2 波形定义。应用代码不更新设备关联。"))
        code = W.QPlainTextEdit(task.source if task else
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
                if self._group_mode:
                    self._set_group_source(index, code.toPlainText())
                else:
                    self.set_task_source(code.toPlainText())
                dialog.accept()
            except (ValueError, TypeError) as exc:
                error.setText(str(exc))
        buttons.button(W.QDialogButtonBox.Apply).clicked.connect(apply)
        buttons.rejected.connect(dialog.reject)
        box.addWidget(buttons)
        dialog.exec_()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        sessions = list(self.sessions.values()) if self._group_mode else [self.session]
        for session in sessions:
            try:
                session.changed.disconnect(self._refresh)
                session.ready.disconnect(self.waveform_ready)
                session.failed.disconnect(self.generation_failed)
            except TypeError:
                pass
            if self._owns_session or session is not self.session:
                session.shutdown()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)


