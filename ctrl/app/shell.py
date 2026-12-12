"""The console projects registered devices and runs the current snapshot."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import uuid

from PyQt5 import QtCore, QtWidgets

from ctrl.app.device_config import DeviceConfigPage
from ctrl.app.current_snapshot import CurrentSnapshot
from ctrl.app.plan_file import PlanFile
from ctrl.app import sequence as run_sequence
from ctrl.app.orchestration import TaskPage
from ctrl.device_blocks import DeviceBlock, block_for
from ctrl.device_manager.model import DeviceError
from ctrl.device_panel.panel import DevicePanel
from ctrl.units import format_value as format_unit
from ctrl.device_panel.service_ports import ServicePorts
from ctrl.timing_ui.blocks import TimingBlock
from ctrl.timing_ui.mapping import plan_from_device, restore_timing, timing_configuration, trigger_inputs
from ctrl.timing_ui.model import TimingError


class RunPage(QtWidgets.QWidget):
    runStarted = QtCore.pyqtSignal()
    submitted = QtCore.pyqtSignal(object, object)
    requestFailed = QtCore.pyqtSignal(str)
    commitAllRequested = QtCore.pyqtSignal()
    stopRequested = QtCore.pyqtSignal()

    def __init__(self, ports, run_factory, export_current, import_current, parent=None):
        super().__init__(parent)
        self.ports = ports
        self._run_factory = run_factory
        self._export_current = export_current
        self._import_current = import_current
        self._busy = False
        self.last_result = None
        box = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        self.run_button = QtWidgets.QPushButton("运行")
        self.export_button = QtWidgets.QPushButton("导出当前快照")
        self.import_button = QtWidgets.QPushButton("导入当前快照")
        self.commit_all = QtWidgets.QPushButton("全部提交")
        self.commit_all.setVisible(False)
        self.stop_button = QtWidgets.QPushButton("停止编排")
        self.stop_button.setVisible(False)
        self.state = QtWidgets.QLabel("当前快照是设备配置；回车把设备写入快照，然后运行")
        self.state.setTextFormat(QtCore.Qt.PlainText)
        self.state.setWordWrap(True)
        bar.addWidget(self.run_button)
        bar.addWidget(self.stop_button)
        bar.addWidget(self.commit_all)
        bar.addWidget(self.export_button)
        bar.addWidget(self.import_button)
        bar.addWidget(self.state, 1)
        box.addLayout(bar)
        box.addStretch(1)
        self.run_button.clicked.connect(self._run)
        self.stop_button.clicked.connect(lambda: self.stopRequested.emit())
        self.commit_all.clicked.connect(lambda: self.commitAllRequested.emit())
        self.export_button.clicked.connect(lambda: self._export_current())
        self.import_button.clicked.connect(lambda: self._import_current())

    def _set_busy(self, value):
        self._busy = value
        self.run_button.setEnabled(not value)
        self.commit_all.setEnabled(not value)
        self.export_button.setEnabled(not value)
        self.import_button.setEnabled(not value)

    def show_stop(self, on):
        """The sequence is the only long step the user can interrupt."""
        self.stop_button.setVisible(bool(on))
        self.stop_button.setEnabled(bool(on))

    def _run(self, checked=False, *, submit=True):
        if self._busy:
            return
        self._set_busy(True)
        self.runStarted.emit()
        self.state.setText("正在提交并运行…")

        def finished(result, error):
            if error:
                self.state.setText(f"运行失败 · {error}")
                self.requestFailed.emit(str(error))
            elif result.get("blocked"):
                self.state.setText(str(result["blocked"]))
                self.commit_all.setVisible(True)
            elif result.get("plan_error"):
                self.state.setText(str(result["plan_error"]))
            elif result.get("error"):
                self.state.setText(str(result["error"]))
                self.requestFailed.emit(str(result["error"]))
            else:
                self.last_result = result["receipt"]
                self.state.setText("运行成功 · 快照已备份")
                self.submitted.emit(result["receipt"], result.get("spec"))
            self._set_busy(False)

        self.ports.async_call(self._run_factory, finished)

class ConsoleWindow(QtWidgets.QMainWindow):
    def __init__(self, data_root, *, client):
        super().__init__()
        self.setWindowTitle("实验室控制台")
        self.resize(1440, 940)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.setCentralWidget(self.tabs)

        self.device_state = ServicePorts(client, self, initial=client.snapshot())
        self.registry = self.device_state.registry
        self.snapshot = CurrentSnapshot(Path(data_root).parent, self)
        self.plan = PlanFile(Path(data_root).parent)
        self.config = DeviceConfigPage(data_root, open_run=self.open_run)
        self.runs = RunPage(self.device_state, self._run_snapshot,
                           self._export_current, self._import_current)
        self._picking = False
        self._submitted_snapshot = None
        self._blocked = []
        self._plan_problems = []
        self._sequence = None
        self._sequence_timer = QtCore.QTimer(self)
        self._sequence_timer.setInterval(1000)
        self._sequence_timer.timeout.connect(self._sequence_tick)
        self.runs.runStarted.connect(self._run_started)
        self.runs.submitted.connect(self._snapshot_submitted)
        self.runs.requestFailed.connect(self._run_failed)
        self.runs.commitAllRequested.connect(self._commit_all_blocks)
        self.runs.stopRequested.connect(self._stop_sequence)
        self.devices = DevicePanel(self.registry, self.device_state)
        self.config.layoutError.connect(self.statusBar().showMessage)
        self.devices.messageRaised.connect(self.statusBar().showMessage)
        self.device_state.connectionLost.connect(self.statusBar().showMessage)
        self.devices.openDeviceRequested.connect(self._open_device)
        self.tasks = TaskPage()
        self.tasks.pickToggled.connect(self._toggle_pick)
        self.tasks.planChanged.connect(self._plan_changed)
        self.tasks.removeRequested.connect(self._remove_slot)
        self.tabs.addTab(self.config, "设备配置")
        self.tabs.addTab(self.tasks, "任务编排")
        self.tabs.addTab(self.runs, "运行")
        self.tabs.addTab(self.devices, "设备管理")
        QtWidgets.QShortcut("Esc", self, activated=self._escape_pick)
        self.registry.changed.connect(self._project_devices)
        self._project_devices()
        if self.snapshot.load_error:
            self.statusBar().showMessage(f"当前快照载入失败 · {self.snapshot.load_error}")

    def _import_current(self, document):
        self.snapshot.import_document(document)
        self.config.set_devices({}, None, persist_layout=False)
        self._project_devices()

    def _project_devices(self):
        definitions = {uid: record["spec"] for uid, record in self.device_state.records.items()}
        notes = self.snapshot.reconcile(definitions)
        self.definitions = definitions
        if notes:
            shown = "；".join(notes[:4])
            more = f"；另 {len(notes) - 4} 项" if len(notes) > 4 else ""
            self.statusBar().showMessage(f"当前快照已随注册表同步：{shown}{more}")
        def factory(uid, device):
            block = block_for(device, self.device_state, self.config.canvas)
            if isinstance(block, TimingBlock):
                block.editor.planEdited.connect(lambda plan, uid=uid: self._timing_edited(uid, plan))
                block.editor.set_block_factory(self._load_parameter_block)
            if isinstance(block, DeviceBlock):
                self._connect_block(block)
            return block

        self.timing_blocks = {}
        self.config.set_devices(definitions, factory)
        self._refresh_selection()
        for uid, cell in self.config.canvas.cells.items():
            block = cell.body
            if not isinstance(block, TimingBlock):
                continue
            self.timing_blocks[uid] = block
            inputs = trigger_inputs(definitions, definitions[uid])
            block.editor.set_devices(inputs)
            plan = plan_from_device(definitions[uid])
            saved = self.snapshot.devices.get(uid, {}).get("timing")
            if saved is not None:
                try:
                    plan = restore_timing(plan, saved, inputs)
                except (ValueError, KeyError, TypeError, TimingError) as exc:
                    self.snapshot.validate_field(uid, "timing", str(exc))
                    self.statusBar().showMessage(f"{uid} 时序计划需复核 · {exc}")
                else:
                    self.snapshot.validate_field(uid, "timing", "")
            block.editor.set_plan(plan)

    def _escape_pick(self):
        if self._picking:
            self.tasks.pick_button.setChecked(False)

    def _toggle_pick(self, on):
        if on:
            self.begin_pick()
            self.tabs.setCurrentWidget(self.config)
        else:
            self.end_pick()

    def begin_pick(self):
        """Enter pick mode: the next click on a device value becomes a sweep slot."""
        self._picking = True
        self.tasks.set_picking(True)
        self.config.set_pick_glow(True)
        for cell in self.config.canvas.cells.values():
            set_pick = getattr(cell.body, "set_pick_mode", None)
            if set_pick is not None:
                set_pick(True)
        self.statusBar().showMessage("选取扫描参数：点设备块里的一个数值")

    def end_pick(self):
        self._picking = False
        self.tasks.set_picking(False)
        self.config.set_pick_glow(False)
        for cell in self.config.canvas.cells.values():
            set_pick = getattr(cell.body, "set_pick_mode", None)
            if set_pick is not None:
                set_pick(False)
        self.statusBar().clearMessage()

    def _slot_picked(self, slot):
        path = slot.get("path")
        if not path:
            return
        if self.plan.add_variable(slot):
            self.tasks.flush()
            self._refresh_selection()
            note = ""
            value = slot.get("value")
            if slot.get("type") in ("number", "integer") and isinstance(value, (int, float)):
                text, shown = format_unit(value, slot.get("unit") or "")
                shown = f"{text} {shown}".strip()
            else:
                shown = str(value)
            self.statusBar().showMessage(f"已选扫描参数：{path} = {shown}{note}")

    def _refresh_selection(self):
        """One source for both views: yellow block marks and the orchestration table."""
        paths = {slot.get("path") for slot in self.plan.variables if slot.get("path")}
        self.tasks.set_slots(self.plan.variables, self.plan.axes)
        for cell in self.config.canvas.cells.values():
            marker = getattr(cell.body, "mark_selected", None)
            if marker is not None:
                marker(paths)
        self._validate_plan()

    def _plan_changed(self, axes):
        self.plan.set_axes(axes)
        self._validate_plan()

    def _validate_plan(self):
        """Every axis must still resolve against the snapshot it will be applied to."""
        problems = run_sequence.check(self.snapshot.devices, self.plan.axes, self.definitions)
        self._plan_problems = problems
        self.tasks.set_problems(problems)
        return problems

    def _problem_text(self):
        head = "；".join(f"{path or '轴'} · {reason}" for path, reason in self._plan_problems[:3])
        more = (f"；另 {len(self._plan_problems) - 3} 条"
                if len(self._plan_problems) > 3 else "")
        return f"{len(self._plan_problems)} 条扫描地址不可用：{head}{more}"

    def _remove_slot(self, path):
        self.plan.remove_path(path)
        self._refresh_selection()

    def _connect_block(self, block):
        """The host compares the block's current values with the snapshot."""
        uid = block.device_id()
        block.slotPicked.connect(self._slot_picked)
        block.validationChanged.connect(self.snapshot.validate_field)
        block.draftChanged.connect(lambda _uid, item=block: self._paint_device(item.device_id()))
        block.commitRequested.connect(lambda _uid, item=block: self._commit_block(item.device_id(), item))
        try:
            block.load(self.snapshot.devices.get(uid, {}))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            self.snapshot.mark_write_failed(uid, f"无法渲染：{exc}")
        self._paint_device(uid)

    def _blocks(self, uid):
        """Every live editor for one device: its grid block and any open lane popup."""
        blocks = []
        cell = self.config.canvas.cells.get(uid)
        if cell is not None:
            blocks.append(cell.body)
        for timing in self.timing_blocks.values():
            popup = getattr(timing.editor.canvas, "_popup", None)
            block = getattr(popup, "block", None) if popup is not None else None
            if block is not None and block.device_id() == uid:
                blocks.append(block)
        return blocks

    def _paint_device(self, uid):
        config = self.snapshot.devices.get(uid, {})
        blocks = self._blocks(uid)
        draft, broken = set(), False
        for block in blocks:
            try:
                draft |= set(block.dirty_keys(config))
            except (ValueError, KeyError, TypeError):
                broken = True
        if draft:
            self.snapshot.clear_fresh(uid)      # 绿灯只属于最近一次写入，改过就不再亮
        for block in blocks:
            if broken:
                for key in block.status_keys():
                    block.set_status(uid, key, "failed", "无法读取当前值")
                continue
            for key in block.status_keys():
                state, text = self.snapshot.status(uid, key)
                if key in draft and state != "failed":
                    state, text = "dirty", "有未提交修改"
                block.set_status(uid, key, state, text)

    def _commit_block(self, uid, block=None):
        block = block or (self._blocks(uid) or [None])[0]
        if block is None:
            return True
        config = self.snapshot.devices.get(uid, {})
        try:
            changed = set(block.dirty_keys(config))
            fragment = block.snapshot_fragment(config)
            remove = block.removed_parameters(config) if hasattr(block, "removed_parameters") else ()
        except (ValueError, KeyError, TypeError) as exc:
            self.snapshot.mark_write_failed(uid, str(exc))
            self._paint_device(uid)
            return False
        self.snapshot.commit_fragment(uid, fragment, changed, remove)
        if not self._save_snapshot(uid):
            return False
        for item in self._blocks(uid):
            item.load(self.snapshot.devices.get(uid, {}))
        self._paint_device(uid)
        return True

    def _dirty_devices(self):
        dirty = []
        for uid in self.config.canvas.cells:
            blocks = self._blocks(uid)
            try:
                if any(block.dirty_keys(self.snapshot.devices.get(uid, {})) for block in blocks):
                    dirty.append(uid)
            except (ValueError, KeyError, TypeError):
                dirty.append(uid)
        return dirty

    def _commit_all_blocks(self):
        for uid in self._dirty_devices():
            self._commit_block(uid)
        self.runs.commit_all.setVisible(False)
        self.runs.state.setText("已全部提交，正在运行…")
        self.runs._run()

    def _set_locked(self, locked):
        for tab in (self.config, self.devices):
            tab.setEnabled(not locked)
        self.config.setStyleSheet("QWidget { background:#f0f1f3; color:#6b7280; }" if locked else "")
        self.devices.setStyleSheet("QWidget { background:#f0f1f3; color:#6b7280; }" if locked else "")
        # 运行页保持可用：进度要能看，编排要能停。按钮的忙碌状态由 RunPage 自己管。

    def _run_started(self):
        self.tasks.flush()
        self._blocked = self._dirty_devices()
        self._validate_plan()
        if self._blocked or self._plan_problems:
            return
        # The snapshot as it is at the moment Run is pressed.
        self._submitted_snapshot = self.snapshot.export_document()
        self.snapshot.set_running(True)
        self._set_locked(True)

    def _run_snapshot(self):
        if self._blocked:
            count = len(self._blocked)
            return {"blocked": f"还有 {count} 台设备未提交；点「全部提交」把它们写入快照"}
        if self._plan_problems:
            return {"plan_error": self._problem_text()}
        spec = self.submission_spec()
        receipt = self.device_state.client.call(
            "experiment.submit", spec=spec, request_id=uuid.uuid4().hex, reason="控制台运行")
        return {"receipt": receipt, "spec": spec}

    def _export_current(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出当前快照", "current_snapshot.json", "JSON (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self.snapshot.export_document(), ensure_ascii=False,
                                             indent=2, allow_nan=False) + "\n", encoding="utf-8")
        except (OSError, ValueError) as exc:
            self.statusBar().showMessage(f"导出失败 · {exc}")
        else:
            self.statusBar().showMessage(f"已导出 · {path}")

    def _import_current(self, document=None):
        if document is None:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "导入当前快照", "", "JSON (*.json)")
            if not path:
                return
            document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        try:
            self.snapshot.import_document(document)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.statusBar().showMessage(f"导入失败 · {exc}")
            return
        self.config.set_devices({}, None, persist_layout=False)
        self._project_devices()
        self.statusBar().showMessage("已导入当前快照")

    def _run_failed(self, message):
        self._submitted_snapshot = None
        self.snapshot.mark_run_failed(message)
        self._set_locked(False)

    def _snapshot_submitted(self, receipt, spec):
        if not spec:
            return
        snapshot_id = receipt.get("snapshot_id", "")
        self.snapshot.mark_all_compiled(spec, snapshot_id)
        base = self._submitted_snapshot or self.snapshot.export_document()
        problems = run_sequence.check(self.snapshot.devices, self.plan.axes, self.definitions)
        if problems:
            self._plan_problems = problems
            self.tasks.set_problems(problems)
            self._submitted_snapshot = None
            self.snapshot.set_running(False)
            self._set_locked(False)
            self.runs.state.setText(self._problem_text())
            return
        points = run_sequence.points({"axes": self.plan.axes})
        if points:
            try:
                self._begin_sequence(receipt, base, points)
            except OSError as exc:
                self._submitted_snapshot = None
                self.snapshot.set_running(False)
                self._set_locked(False)
                self.statusBar().showMessage(f"编排备份失败 · {exc}")
            return
        self.snapshot.set_running(False)
        self._set_locked(False)
        self._submitted_snapshot = None
        try:
            target = self.snapshot.archive(snapshot_id, base)
        except (OSError, DeviceError, ValueError) as exc:
            self.statusBar().showMessage(f"快照备份失败 · {exc}")
        else:
            self.statusBar().showMessage(f"运行成功 · 快照已备份到 {target.name}")

    def _begin_sequence(self, receipt, base, points):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        root = self.snapshot.path.parent / "sequences"
        folder = root / stamp
        suffix = 1
        while folder.exists():
            folder = root / f"{stamp}-{suffix}"
            suffix += 1
        (folder / "results").mkdir(parents=True, exist_ok=True)
        plan_document = {"snapshot_id": receipt.get("snapshot_id", ""),
                         "created_at": datetime.now().isoformat(timespec="seconds"),
                         "points": len(points), "plan": self.plan.document()}
        (folder / "plan.json").write_text(
            json.dumps(plan_document, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        self._sequence = {"points": points, "index": 0, "base": deepcopy(base),
                          "definitions": deepcopy(self.definitions),
                          "folder": folder, "count": len(points)}
        self._submitted_snapshot = None
        self.runs.state.setText(f"编排准备 · {len(points)} 点 · 已备份 plan")
        QtCore.QTimer.singleShot(0, self._sequence_start)

    def _sequence_start(self):
        if self._sequence is None:
            return
        self.runs._set_busy(True)
        self.runs.show_stop(True)
        self.snapshot.set_running(True)
        self._set_locked(True)
        self._sequence_tick()
        self._sequence_timer.start()

    def _sequence_tick(self):
        sequence = self._sequence
        if sequence is None:
            return
        if sequence["index"] >= sequence["count"]:
            self._finish_sequence("编排完成")
            return
        index = sequence["index"] + 1
        overrides = sequence["points"][sequence["index"]]
        try:
            document = run_sequence.document(sequence["base"], overrides,
                                             sequence.get("definitions"))
            target = sequence["folder"] / f"point-{index:04d}.json"
            target.write_text(json.dumps(document, ensure_ascii=False, indent=2,
                                          allow_nan=False) + "\n", encoding="utf-8")
        except (run_sequence.SlotError, OSError) as exc:
            self._finish_sequence(f"编排中止 · {exc}")
            return
        sequence["index"] = index
        shown = "，".join(f"{path}={value}" for path, value in list(overrides.items())[:2])
        self.runs.state.setText(f"编排 {index}/{sequence['count']} · {shown}")

    def _stop_sequence(self):
        if self._sequence is not None:
            self._finish_sequence("编排已停止")

    def _finish_sequence(self, message):
        sequence = self._sequence
        if sequence is None:
            return
        self._sequence_timer.stop()
        self._sequence = None
        self.runs.show_stop(False)
        self.snapshot.set_running(False)
        self._set_locked(False)
        self.runs._set_busy(False)
        self.runs.state.setText(f"{message} · {sequence['count']} 点 · {sequence['folder'].name}")

    def _load_parameter_block(self, device, values, parent):
        spec = self.definitions[device.id]
        block = block_for(spec, self.device_state, parent)
        if isinstance(block, DeviceBlock):
            self._connect_block(block)
        return block

    def _timing_edited(self, uid, plan):
        self.snapshot.commit_fragment(uid, {"timing": timing_configuration(plan)})
        self._save_snapshot(uid)

    def _save_snapshot(self, uid=None):
        try:
            self.snapshot.save()
            return True
        except (OSError, ValueError) as exc:
            if uid is not None:
                self.snapshot.mark_write_failed(uid, f"写入快照失败 · {exc}")
            self.statusBar().showMessage(f"当前快照保存失败 · {exc}")
            return False

    def submission_spec(self):
        spec = self.snapshot.spec(self.definitions)
        axes = [{"path": axis.get("path"), "values": deepcopy(axis.get("values") or [])}
                for axis in self.plan.axes if axis.get("path")]
        if axes:
            spec["plan"] = {"axes": axes}
        return spec

    def open_run(self):
        self.tabs.setCurrentWidget(self.runs)

    def _open_device(self, uid):
        spot = self.config.canvas.place.get(uid)
        if spot:
            self.tabs.setCurrentWidget(self.config)
            self.config.canvas.set_page(spot["page"])

    def closeEvent(self, event):
        if self._sequence is not None:
            self._sequence_timer.stop()
            self._sequence = None
        self._save_snapshot()
        self.config.shutdown()
        self.device_state.shutdown()
        super().closeEvent(event)
