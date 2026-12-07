"""The main window: canvas, timeline, nested axis and the run panel.

Four panes, one document:

* the canvas, where blocks are placed freely and parameters are edited in place;
* the timeline editor, where the same channels are edited as a grid or edge table;
* the nested axis, which shows one block's own scale;
* the run panel, which resolves a plan produced by an orchestration policy.

The window holds no hardware truth. Compile output is a pure function of the document;
the run panel is a pure function of (document, plan, facts). While a run is live the
panel is read-only, because a run works on a frozen revision.
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from ..compile import compile_document
from ..contracts import (
    CanvasError, EDGE, EXTERNAL, GATE_REPORTS, MOMENT_BETWEEN, MOMENT_PLAYING,
    MOMENT_PREPARING, OUTCOME_FINAL, OUTCOME_HOLDING, OUTCOME_NOT_OURS, OUTCOME_SELF,
    STOP_KEEP, STOP_POLICIES, STOP_POLICY_SHORT, STOP_POLICY_TEXT, STOP_READY,
    STOP_RELEASE, STOP_REQUESTED, TIMING,
)
from ..demo import demo_facts, demo_plan
from ..document import CanvasDocument
from ..plan import Plan, parse_path, resolve_plan
from ..registry import device_block, project_evidence
from ..runstate import RunState
from . import theme
from .canvas import CanvasView, fmt_time
from .nested import NestedCanvas
from .runpanel import RunPanel
from .timeline import TimelinePanel


class PlanPanel(QtWidgets.QWidget):
    """Compiled plan, diagnostics and the stop-policy choice."""

    stopPolicyChanged = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)
        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("编译产物")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        self.totals = QtWidgets.QLabel("")
        self.totals.setObjectName("faint")
        head.addWidget(self.totals)
        head.addStretch(1)
        head.addWidget(QtWidgets.QLabel("默认停止"))
        self.policy = QtWidgets.QComboBox()
        for item in STOP_POLICIES:
            self.policy.addItem(STOP_POLICY_SHORT[item], item)
        self.policy.setToolTip("提交运行时的默认意图；运行中还可以按另一个按钮改变")
        self.policy.currentIndexChanged.connect(
            lambda _i: self.stopPolicyChanged.emit(self.policy.currentData()))
        head.addWidget(self.policy)
        layout.addLayout(head)

        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["设备", "类型", "起始", "时长", "所属区域", "将收到什么"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        split.addWidget(self.table)

        self.diagnostics = QtWidgets.QListWidget()
        self.diagnostics.setWordWrap(True)
        self.diagnostics.setMaximumWidth(460)
        split.addWidget(self.diagnostics)
        split.setSizes([820, 380])
        layout.addWidget(split)

    def show_plan(self, plan, document):
        totals = plan["totals"]
        self.totals.setText(
            f"{totals['scope_count']} 个时序区域 · {totals['block_count']} 台设备 · "
            f"{totals['error_count']} 错误 · {totals['warning_count']} 警告 · "
            f"{totals['info_count']} 提示")
        self.table.setRowCount(len(plan["devices"]))
        for row, device in enumerate(plan["devices"]):
            scope = document.block(device["parent"]).name if device["parent"] else "无时序"
            values = [
                device["name"],
                {"software": "软件配置", "waveform": "波形", "edge": "时序设备",
                 "external": "外部"}.get(device["kind"], device["kind"]),
                fmt_time(device["start_ns"]),
                fmt_time(device["duration_ns"]) if device["duration_ns"] else "—",
                scope,
                device["program"] + ("；" + "；".join(device["notes"]) if device["notes"] else ""),
            ]
            for column, text in enumerate(values):
                item = QtWidgets.QTableWidgetItem(text)
                if column == 5 and device["notes"]:
                    item.setToolTip("；".join(device["notes"]))
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()
        self.diagnostics.clear()
        for item in plan["diagnostics"]:
            severity = item["severity"]
            label = {"error": "错误", "warning": "警告", "info": "提示"}.get(severity, severity)
            entry = QtWidgets.QListWidgetItem(f"[{label}] {item['message']}")
            entry.setToolTip(item.get("path", ""))
            entry.setForeground(QtGui.QColor(theme.SEVERITY_COLOR.get(severity, theme.MUTED)))
            self.diagnostics.addItem(entry)
        if not plan["diagnostics"]:
            entry = QtWidgets.QListWidgetItem("没有诊断项")
            entry.setForeground(QtGui.QColor(theme.FAINT))
            self.diagnostics.addItem(entry)
        self.policy.blockSignals(True)
        self.policy.setCurrentIndex(self.policy.findData(document.stop_policy))
        self.policy.blockSignals(False)


class CanvasWindow(QtWidgets.QMainWindow):
    """The application window."""

    def __init__(self, document=None, parent=None):
        super().__init__(parent)
        self.setObjectName("CanvasWindow")
        self.setWindowTitle("时序编排画布")
        self.resize(1760, 1000)
        self._document = document or CanvasDocument()
        self._device_cards = None
        self._device_ports = None
        self._device_service_offline = False
        self._plan = compile_document(self._document)
        # A window opened on the fixture gets the fixture's plan; a window attached to
        # the device service replaces it in attach_devices(). Do not sniff the blocks.
        self.plan_document = demo_plan()
        self._facts = demo_facts()
        self._run = RunState()
        self._resolved = resolve_plan(self._document, self.plan_document, self._facts)
        self._history = []
        self._future = []
        self._build()
        self._refresh()

    # ---------------------------------------------------------------- build
    def _build(self):
        self.setStyleSheet(theme.STYLE)

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        outer = QtWidgets.QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)

        self.canvas = CanvasView(self._document)
        self.canvas.blockSelected.connect(self._on_block_selected)
        self.canvas.parameterEdited.connect(self._edit_parameter)
        self.canvas.startChanged.connect(self._edit_start)
        self.canvas.durationChanged.connect(self._edit_duration)
        self.canvas.blockRemovalRequested.connect(self._remove_block)
        self.canvas.nestedRequested.connect(self._enter_nested)
        self.canvas.waveformRequested.connect(self._open_waveform)
        self.canvas.bindingChanged.connect(self._edit_binding)
        self.canvas.timelineRequested.connect(self._show_timeline_for)
        self.canvas.messageRaised.connect(self.statusBar().showMessage)
        self.tabs.addTab(self.canvas, "动作树画布")

        self.timeline = TimelinePanel()
        self.timeline.cellEdited.connect(self._edit_cell)
        self.timeline.durationEdited.connect(self._edit_step_duration)
        self.timeline.edgeEdited.connect(self._edit_edge)
        self.timeline.bindingEdited.connect(self._edit_binding)
        self.timeline.patternEdited.connect(self._edit_pattern)
        self.timeline.blockSelected.connect(self._on_block_selected)
        self.tabs.addTab(self.timeline, "时序编辑（网格 / 边沿表）")

        self.nested = NestedCanvas()
        self.nested.leaveRequested.connect(lambda: self.tabs.setCurrentIndex(0))
        self.nested.cellEdited.connect(self._edit_cell)
        self.nested.edgeEdited.connect(self._edit_edge)
        self.tabs.addTab(self.nested, "块内时间轴")

        self.run_panel = RunPanel()
        self.run_panel.submitRequested.connect(self._submit_run)
        self.run_panel.stopRequested.connect(self._request_stop)
        self.run_panel.advanceRequested.connect(self._advance_run)
        self.run_panel.finishRequested.connect(self._finish_run)
        self.tabs.addTab(self.run_panel, "运行编排")
        outer.addWidget(self.tabs, 3)

        self.plan = PlanPanel()
        self.plan.stopPolicyChanged.connect(self._edit_stop_policy)
        self.plan.setMaximumHeight(230)
        outer.addWidget(self.plan, 0)

        strip = QtWidgets.QWidget()
        strip.setObjectName("statusStrip")
        strip_layout = QtWidgets.QHBoxLayout(strip)
        strip_layout.setContentsMargins(10, 4, 10, 4)
        self.status = QtWidgets.QLabel("")
        self.status.setObjectName("faint")
        strip_layout.addWidget(self.status)
        self.moment = QtWidgets.QLabel("未运行")
        self.moment.setObjectName("runMoment")
        self.progress = QtWidgets.QLabel("")
        self.progress.setObjectName("faint")
        strip_layout.addStretch(1)
        strip_layout.addWidget(self.moment)
        strip_layout.addWidget(self.progress)
        self.stop_keep = QtWidgets.QPushButton("停止")
        self.stop_keep.setToolTip("只停循环；设备保持最后一次输出")
        self.stop_keep.clicked.connect(lambda: self._request_stop(STOP_KEEP))
        self.stop_release = QtWidgets.QPushButton("停止并收掉")
        self.stop_release.setToolTip("停止后按设备能力收掉输出，并逐台回报结局")
        self.stop_release.clicked.connect(lambda: self._request_stop(STOP_RELEASE))
        self.stop_hint = QtWidgets.QLabel("")
        self.stop_hint.setObjectName("runHint")
        strip_layout.addWidget(self.stop_hint)
        strip_layout.addWidget(self.stop_keep)
        strip_layout.addWidget(self.stop_release)
        self.revision_label = QtWidgets.QLabel("")
        self.revision_label.setObjectName("faint")
        strip_layout.addWidget(self.revision_label)
        outer.addWidget(strip)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._build_toolbar()

    def _build_toolbar(self):
        bar = QtWidgets.QToolBar()
        self.toolbar = bar
        bar.setMovable(False)
        self.addToolBar(bar)
        undo = bar.addAction("撤销")
        undo.setShortcut(QtGui.QKeySequence.Undo)
        undo.triggered.connect(self.undo)
        redo = bar.addAction("重做")
        redo.setShortcut(QtGui.QKeySequence.Redo)
        redo.triggered.connect(self.redo)
        bar.addSeparator()
        for text, slot in (("放大", lambda: self.canvas.set_zoom(self.canvas.zoom() * 1.2)),
                           ("缩小", lambda: self.canvas.set_zoom(self.canvas.zoom() / 1.2)),
                           ("适应窗口", self.canvas.fit),
                           ("复位视图", self.canvas.reset_view)):
            action = bar.addAction(text)
            action.triggered.connect(slot)
        bar.addSeparator()
        bar.addAction("整理成列", self._tidy)
        bar.addSeparator()
        bar.addAction("重新编译", self._recompile)
        toggle = bar.addAction("编译产物")
        toggle.setCheckable(True)
        toggle.setChecked(True)
        toggle.setToolTip("显示/隐藏下方的编译产物与诊断面板")
        toggle.toggled.connect(self.plan.setVisible)

    # -------------------------------------------------------------- refresh
    def _refresh(self):
        if self._device_cards is not None:
            project_evidence(self._document, self._device_cards, stale=self._device_service_offline)
        self._plan = compile_document(self._document, device_cards=self._device_cards)
        self._resolved = resolve_plan(self._document, self.plan_document, self._facts)
        self.canvas.set_document(self._document)
        self.canvas.set_run_marks(*self._run_marks())
        self.canvas.set_playhead(self._run.elapsed_ns)
        self.timeline.show_document(self._document)
        self.plan.show_plan(self._plan, self._document)
        self.run_panel.show_plan(self._resolved, self._run)
        if self.nested._block_id:
            try:
                self.nested.show_block(self._document, self.nested._block_id)
            except CanvasError:
                self.nested._block_id = ""
        self.revision_label.setText(
            f"方案「{self._document.name}」 r{self._document.revision} · "
            f"默认停止：{STOP_POLICY_SHORT[self._document.stop_policy]}")
        self._show_run_strip()

    def _run_marks(self):
        """What the plan writes and what it waits for, as read-only canvas marks."""
        scanned = {}
        gate = set()
        for target in self._resolved["targets"]:
            try:
                parsed = parse_path(target["path"])
            except CanvasError:
                continue
            if parsed[0] == "parameter":
                scanned[(parsed[1], parsed[2])] = target["count"]
        for item in self._resolved["gate"]:
            gate.add(item["block_id"])
        return scanned, gate

    def _show_run_strip(self):
        run = self._run
        self.moment.setText(run.moment_label())
        colour = {MOMENT_PREPARING: theme.SEVERITY_COLOR["warning"],
                  MOMENT_PLAYING: theme.ACCENT}.get(
                      run.moment if run.locked else "", theme.MUTED)
        self.moment.setStyleSheet(f"color:{colour}; font-weight:600;")
        self.progress.setText(run.progress_label())
        enabled = run.stop_button_state() in (STOP_READY, STOP_REQUESTED)
        idle = enabled and not run.stop_requested
        self.stop_keep.setEnabled(idle)
        self.stop_release.setEnabled(idle)
        self.stop_hint.setText(run.stop_hint())
        self.progress.setToolTip(run.lock_reason())

    def _waiting_devices(self):
        """Devices the gate will wait for and cannot hear from."""
        return [item["name"] for item in self._resolved["gate"]
                if item["state"] != GATE_REPORTS]

    # ------------------------------------------------------------------- run
    def _submit_run(self):
        if self._device_cards is not None and (self._device_service_offline or self._plan["totals"]["error_count"]):
            self.status.setText("请先核对设备服务和编译诊断")
            return
        resolved = self._resolved
        if resolved["totals"]["error_count"]:
            self.status.setText("已拒绝：编排有错误；先在运行编排页看完诊断再提交")
            return
        try:
            self._run.submit(plan_name=resolved["name"],
                             revision=self._document.revision,
                             stop_policy=self._document.stop_policy,
                             point_total=resolved["point_count"],
                             iterations=resolved["iterations"])
        except CanvasError as exc:
            self.status.setText(f"已拒绝：{exc}")
            return
        self._run.wait_on(self._waiting_devices(), at="刚刚")
        self.tabs.setCurrentWidget(self.run_panel)
        self.status.setText(f"已提交：冻结 r{self._run.frozen_revision}，"
                            f"按「{resolved['name']}」跑；面板已锁定")
        self._refresh()

    def _request_stop(self, intent):
        try:
            self._run.request_stop(intent)
        except CanvasError as exc:
            self.status.setText(f"已拒绝：{exc}")
            return
        self.status.setText(self._run.stop_hint())
        self._refresh()

    def _advance_run(self):
        """Prototype only: step the panel through what a run would report."""
        run = self._run
        if not run.locked:
            return
        span = self._playback_ns()
        if run.stop_requested:
            self._simulate_outcomes()
            run.note_stopped()
            self.status.setText("已停（模拟）：结局逐台列在运行编排页")
        elif run.moment == MOMENT_PREPARING:
            run.wait_on(())
            run.arrive(MOMENT_PLAYING)
            run.elapsed_ns = 0.0
            self.status.setText(f"第 {run.point_index} 点开始播放（模拟）")
        elif run.moment == MOMENT_PLAYING:
            reached = min(span, (run.elapsed_ns or 0.0) + span / 4.0)
            run.elapsed_ns = reached
            if reached >= span:
                run.arrive(MOMENT_BETWEEN)
                self.status.setText(f"第 {run.point_index} 点播放完（模拟）")
            else:
                self.status.setText(f"播放到 {fmt_time(reached)}（模拟）")
        else:
            total = run.point_total
            if total is None or (run.point_index or 0) < total:
                run.arrive(MOMENT_PREPARING, point_index=(run.point_index or 0) + 1)
                run.wait_on(self._waiting_devices(), at="刚刚")
                run.elapsed_ns = 0.0
                self.status.setText(f"进入第 {run.point_index} 点（模拟）")
            else:
                run.note_stopped()
                self.status.setText("全部点跑完（模拟）")
        self._refresh()

    def _playback_ns(self):
        roots = [item for item in self._document.blocks
                 if item.kind == TIMING and not item.parent]
        return max([item.duration_ns for item in roots] or [0.0])

    def _simulate_outcomes(self):
        """Fabricate outcomes so the table can be looked at. Marked as simulated."""
        run = self._run
        run.expect_stop([item["name"] for item in self._resolved["gate"]])
        for item in self._resolved["gate"]:
            block = self._document.block(item["block_id"])
            if block.kind == EXTERNAL:
                result = OUTCOME_NOT_OURS
            elif block.kind == EDGE and "PulseStreamer" in block.device:
                result = OUTCOME_FINAL
            elif block.kind == EDGE:
                result = OUTCOME_SELF
            else:
                result = OUTCOME_HOLDING
            run.mount_outcome(item["name"], result, at="模拟",
                              evidence="模拟推进（未接执行层）")

    def _finish_run(self):
        if self._run.phase == "idle":
            return
        self._run.note_stopped()
        self.status.setText("运行已结束；面板解锁，配置可以再改")
        self._refresh()

    def _on_tab_changed(self, index):
        if index == 1:
            self.timeline.show_document(self._document)

    # -------------------------------------------------------------- editing
    def _commit(self, action, description, redraw=True):
        """Run an edit; on rejection keep the document and report why.

        While a run is live the document is frozen: a run works on the revision it was
        submitted with, so nothing may change under it.
        """
        if self._run.locked:
            self.status.setText(f"已拒绝：{self._run.lock_reason()}")
            return False
        snapshot = self._document.to_dict()
        try:
            action()
        except CanvasError as exc:
            self._document = CanvasDocument.from_dict(snapshot)
            self.status.setText(f"已拒绝：{exc}")
            if redraw:
                self._refresh()
            return False
        self._history.append(snapshot)
        self._history = self._history[-60:]
        self._future.clear()
        self.status.setText(description)
        if redraw:
            self._refresh()
        return True

    def _edit_parameter(self, block_id, key, value):
        block = self._document.block(block_id)
        parameter = block.parameter(key)
        self._commit(lambda: self._document.set_parameter(block_id, key, value),
                     f"已修改 {block.name} · {parameter.label}")

    def _edit_start(self, block_id, start_ns):
        block = self._document.block(block_id)
        self._commit(lambda: self._document.set_start(block_id, start_ns),
                     f"已移动 {block.name} 到 {fmt_time(start_ns)}")

    def _edit_duration(self, block_id, duration_ns):
        block = self._document.block(block_id)
        self._commit(lambda: self._document.set_duration(block_id, duration_ns),
                     f"已设置 {block.name} 时长 {fmt_time(duration_ns)}", redraw=False)
        self.canvas._relayout()
        self.canvas.update()
        self.plan.show_plan(compile_document(self._document, device_cards=self._device_cards), self._document)

    def _edit_delay(self, link_id, delay_ns):
        self.status.setText("已拒绝：延时属于边沿表，请在时序编辑页改")

    def _remove_block(self, block_id):
        def action():
            block = self._document.block(block_id)
            self._document.blocks = [item for item in self._document.blocks
                                     if item.id != block_id]
            for item in self._document.blocks:
                if item.parent == block_id:
                    item.parent = block.parent
            self._document.validate()
        self._commit(action, "已删除块")

    def _open_waveform(self, block_id):
        """Open the waveform workbench for a waveform block. It edits nothing here."""
        block = self._document.block(block_id)
        try:
            from ctrl.waveform_editor import DeviceProfile, WaveformEditor
        except Exception as exc:                      # pragma: no cover - import guard
            self.status.setText(f"波形工作台打不开：{exc}")
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"波形工作台 · {block.name} · {block.task or '未指定任务'}")
        dialog.resize(1500, 900)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        try:
            bench = WaveformEditor(DeviceProfile(kind="VSG" if block.presenter == "iq" else "AWG"))
        except Exception as exc:                      # pragma: no cover - runtime guard
            layout.addWidget(QtWidgets.QLabel(f"波形工作台构造失败：{exc}"))
        else:
            layout.addWidget(bench)
        dialog.exec_()
        self.status.setText(f"已关闭 {block.name} 的波形工作台（改动还不写回方案）")

    def _edit_stop_policy(self, policy):
        self._commit(lambda: self._document.set_stop_policy(policy),
                     f"停止语义：{STOP_POLICY_TEXT[policy]}")

    # -- timeline edits: same document, other editor ------------------------ #
    def _edit_cell(self, block_id, channel_id, index, value, mode):
        channel = self._document.block(block_id).channel(channel_id)
        self._commit(lambda: self._document.set_cell(block_id, channel_id, index, value, mode),
                     f"已修改 {channel.name} 第 {index + 1} 段")

    def _edit_step_duration(self, block_id, channel_id, index, duration_ns):
        channel = self._document.block(block_id).channel(channel_id)
        self._commit(lambda: self._document.set_step_duration(
            block_id, channel_id, index, duration_ns),
            f"已设置 {channel.name} 第 {index + 1} 段时长 {fmt_time(duration_ns)}")

    def _edit_pattern(self, block_id, durations_ns, values):
        """The ttl_pattern editor wrote: the same document, cut a different way."""
        block = self._document.block(block_id)
        self._commit(lambda: self._document.set_timing_steps(
            block_id, durations_ns, values),
            f"已重编 {block.name} 的 {len(durations_ns)} 个时间片")

    def _edit_binding(self, block_id, channel_id, device_id):
        """Both editors write the same wiring fact: which device this line drives."""
        scope = self._document.block(block_id)
        channel = scope.channel(channel_id)
        if device_id:
            device = next((item for item in self._document.blocks
                           if item.device_id == device_id), None)
            description = f"已把 {channel.name} 接到 {device.name if device else device_id}"
        else:
            description = f"已解除 {channel.name} 的接线"
        self._commit(lambda: self._document.set_channel_binding(
            block_id, channel_id, device_id), description)

    def _show_timeline_for(self, block_id):
        self.tabs.setCurrentWidget(self.timeline)
        self.timeline.focus_channel(block_id)

    def _edit_edge(self, block_id, channel_id, at_ns, ref_channel, delay_ns):
        channel = self._document.block(block_id).channel(channel_id)
        self._commit(lambda: self._document.set_edge(
            block_id, channel_id, at_ns, ref_channel, delay_ns),
            f"已修改边沿 {channel.name}")

    def _recompile(self):
        self._refresh()
        self.status.setText("已重新编译")

    def undo(self):
        if self._run.locked:
            self.status.setText(f"已拒绝：{self._run.lock_reason()}")
            return
        if not self._history:
            return
        self._future.append(self._document.to_dict())
        self._document = CanvasDocument.from_dict(self._history.pop())
        self.status.setText("已撤销")
        self._refresh()

    def redo(self):
        if self._run.locked:
            self.status.setText(f"已拒绝：{self._run.lock_reason()}")
            return
        if not self._future:
            return
        self._history.append(self._document.to_dict())
        self._document = CanvasDocument.from_dict(self._future.pop())
        self.status.setText("已重做")
        self._refresh()

    def _tidy(self):
        """Drop hand-picked positions so each scope stacks by start time again.

        Presentation only: positions never change what is compiled.
        """
        self._document.unplace_all()
        self.canvas._relayout()
        self.canvas.fit()
        self.status.setText("已按开始时间重排（只是布局，不改变编译结果）")

    # ------------------------------------------------------------ selection
    def _on_block_selected(self, block_id):
        self.status.setText(f"选中 {self._document.block(block_id).name}")

    def _enter_nested(self, block_id):
        block = self._document.block(block_id)
        if not block.nested and not block.channels:
            self.status.setText(f"{block.name} 没有内部时间轴")
            return
        self.nested.show_block(self._document, block_id)
        self.tabs.setCurrentWidget(self.nested)

    # --------------------------------------------------------------- helpers
    def document(self):
        return self._document

    def plan_result(self):
        return self._plan

    def attach_devices(self, ports):
        """Share the service projection with the device panel and existing plan."""
        self._device_ports = ports
        self.plan_document = Plan("单次预演", origin="设备注册表")
        self._facts = {}
        ports.snapshotChanged.connect(self._update_device_cards)
        ports.connectionLost.connect(self._device_service_lost)
        self.toolbar.addAction("设备管理", self._show_devices)
        self._management_dialog = None
        self._update_device_cards(ports.snapshot)

    def _update_device_cards(self, snapshot):
        was_offline = self._device_service_offline
        self._device_service_offline = False
        cards = {record["card"]["identity"]["id"]: record["card"] for record in snapshot["devices"]}
        if not was_offline and cards == self._device_cards:
            return                      # the 550 ms poll wakes us only when something moved
        self._device_cards = cards
        self._sync_device_blocks()
        self._refresh()

    def _sync_device_blocks(self):
        """Registry changes reach the canvas: a new device lands outside the frames,
        a removed one loses its block. Removing a device is already a human act;
        asking the same person to delete the block too would be doing it twice."""
        if self._device_cards is None or self._run.locked:
            return
        known = set(self._device_cards)
        present = {block.device_id for block in self._document.blocks if block.device_id}
        added = sorted(known - present)
        removed = sorted(present - known)
        if not added and not removed:
            return

        def action():
            def restructure(draft):
                for uid in removed:
                    block = next(item for item in draft.blocks if item.device_id == uid)
                    if block.kind == TIMING:
                        for item in draft.blocks:
                            if item.parent == block.id:
                                item.parent = ""
                    # The wiring dies with the device it named, or the plan would
                    # keep a line pointed at something that no longer exists.
                    for item in draft.blocks:
                        for channel in item.channels:
                            if channel.device_id == uid:
                                channel.device_id = ""
                    draft.blocks = [item for item in draft.blocks if item is not block]
                for uid in added:
                    block = device_block(self._device_cards[uid], parent="")
                    block.summary = "新登记 · 未摆放 · 拖进哪个时序框就归谁"
                    draft.blocks.append(block)
            self._document.edit_structure(restructure)

        parts = []
        if added:
            parts.append(f"新增 {len(added)} 台")
        if removed:
            parts.append(f"移除 {len(removed)} 台")
        self._commit(action, "设备注册表变化：" + " · ".join(parts))

    def _device_service_lost(self, message):
        self._device_service_offline = True
        self.status.setText("设备服务失联 · " + message)
        self._refresh()

    def _show_devices(self):
        if self._management_dialog is None:
            from ctrl.device_panel import DevicePanel
            dialog = QtWidgets.QDialog(self)
            dialog.setWindowTitle("设备管理")
            dialog.resize(1000, 640)
            panel = DevicePanel(self._device_ports.registry, self._device_ports, parent=dialog)
            panel.openDeviceRequested.connect(self._open_registered_device)
            QtWidgets.QVBoxLayout(dialog).addWidget(panel)
            self._management_dialog = dialog
        self._management_dialog.show()
        self._management_dialog.raise_()

    def _open_registered_device(self, uid):
        block = next((item for item in self._document.blocks if item.device_id == uid), None)
        if block is not None and block.kind == TIMING:
            self._enter_nested(block.id)
        elif block is not None and block.presenter in {"wave", "iq"}:
            self._open_waveform(block.id)
        else:
            self.status.setText("当前方案没有该设备的专用操作面板")

    def closeEvent(self, event):
        if self._device_ports is not None:
            if self._management_dialog is not None:
                self._management_dialog.close()
            self._device_ports.shutdown()
        super().closeEvent(event)
