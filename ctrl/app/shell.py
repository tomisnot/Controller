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
from ctrl.app import sequence as run_sequence
from ctrl.app.orchestration import TaskPage
from ctrl.app.waveform_blocks import WaveformBlock
from ctrl.device_blocks import DeviceBlock, ParamBlock, block_for
from ctrl.device_manager.model import DeviceError
from ctrl.device_panel.panel import DevicePanel
from ctrl.device_panel.service_ports import ServicePorts
from ctrl.timing_ui.blocks import TimingBlock
from ctrl.timing_ui.mapping import plan_from_device, restore_timing, timing_configuration, trigger_inputs
from ctrl.timing_ui.model import TimingError


class RunPage(QtWidgets.QWidget):
    runStarted = QtCore.pyqtSignal()
    submitted = QtCore.pyqtSignal(object, object)
    requestFailed = QtCore.pyqtSignal(str)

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
        self.state = QtWidgets.QLabel("当前快照是唯一计划；回车保存，运行直接提交")
        self.state.setTextFormat(QtCore.Qt.PlainText)
        self.state.setWordWrap(True)
        bar.addWidget(self.run_button)
        bar.addWidget(self.export_button)
        bar.addWidget(self.import_button)
        bar.addWidget(self.state, 1)
        box.addLayout(bar)
        box.addStretch(1)
        self.run_button.clicked.connect(self._run)
        self.export_button.clicked.connect(lambda: self._export_current())
        self.import_button.clicked.connect(lambda: self._import_current())

    def _set_busy(self, value):
        self._busy = value
        self.run_button.setEnabled(not value)
        self.export_button.setEnabled(not value)
        self.import_button.setEnabled(not value)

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
    def __init__(self, data_root, *, client, initial_path=None, initial_snapshot=None):
        super().__init__()
        self.setWindowTitle("实验室控制台")
        self.resize(1440, 940)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.setCentralWidget(self.tabs)

        self.device_state = ServicePorts(client, self, initial=client.snapshot())
        self.registry = self.device_state.registry
        self.snapshot = CurrentSnapshot(Path(data_root).parent, initial_path, initial_snapshot, self)
        self.config = DeviceConfigPage(data_root, open_run=self.open_run)
        self.runs = RunPage(self.device_state, self._run_snapshot,
                           self._export_current, self._import_current)
        self.picked_slots = []
        self._picking = False
        self._submitted_snapshot = None
        self._sequence = None
        self._sequence_timer = QtCore.QTimer(self)
        self._sequence_timer.setInterval(1000)
        self._sequence_timer.timeout.connect(self._sequence_tick)
        self.snapshot.statusChanged.connect(self._parameter_status)
        self.runs.runStarted.connect(self._run_started)
        self.runs.submitted.connect(self._snapshot_submitted)
        self.runs.requestFailed.connect(self._run_failed)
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
            block = block_for(device, self.device_state, self.config.canvas, self.snapshot.values(device))
            if isinstance(block, TimingBlock):
                block.editor.planEdited.connect(lambda plan, uid=uid: self._timing_edited(uid, plan))
                block.editor.set_block_factory(self._load_parameter_block)
            if isinstance(block, WaveformBlock):
                block.set_view(self.snapshot.view(uid))
                block.set_adopted(self.snapshot.waveforms(uid))
                block.waveformAdopted.connect(lambda data, uid=uid: self._adopt_waveform(uid, data))
                block.waveformEdited.connect(self._task_parameters_edited)
                block.waveformEditing.connect(self.snapshot.begin_edit)
                block.waveformCommitFinished.connect(self._task_parameters_commit_finished)
                block.waveformFailed.connect(self._task_parameters_failed)
                block.waveformModeChanged.connect(self._view_changed)
            if isinstance(block, DeviceBlock):
                self._connect_parameters(block)
            return block

        self.config.set_devices(definitions, factory)
        self.tasks.flush()
        self._refresh_selection()
        self.timing_blocks = {}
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
        if all(item["path"] != path for item in self.picked_slots):
            self.tasks.flush()
            self.picked_slots.append(slot)
            self._refresh_selection()
            note = "" if slot.get("freezable") else "（该类型暂不能作为扫描变量）"
            self.statusBar().showMessage(
                f"已选扫描参数：{path} = {slot.get('value')} {slot.get('unit') or ''}{note}")

    def _refresh_selection(self):
        """One source for both views: yellow block marks and the orchestration table."""
        paths = {slot.get("path") for slot in self.picked_slots if slot.get("path")}
        self.tasks.set_slots(self.picked_slots, self.snapshot.plan.get("axes", []))
        for cell in self.config.canvas.cells.values():
            marker = getattr(cell.body, "mark_selected", None)
            if marker is not None:
                marker(paths)

    def _plan_changed(self, axes):
        self.snapshot.set_plan(axes)

    def _remove_slot(self, path):
        self.picked_slots = [slot for slot in self.picked_slots if slot.get("path") != path]
        self.snapshot.remove_axis(path)
        self._refresh_selection()

    def _connect_parameters(self, block):
        block.slotPicked.connect(self._slot_picked)
        block.changed.connect(self._parameter_edited)
        block.validationChanged.connect(self.snapshot.validate_field)
        block.editingChanged.connect(self._parameter_typing)
        uid = block.device_id()
        for key in block.status_keys():
            block.set_status(uid, key, *self.snapshot.status(uid, key))

    def _parameter_status(self, uid, key, state, text):
        cell = self.config.canvas.cells.get(uid)
        if cell is not None and hasattr(cell.body, "set_status"):
            cell.body.set_status(uid, key, state, text)

    def _set_locked(self, locked):
        for tab in (self.config, self.devices):
            tab.setEnabled(not locked)
        self.config.setStyleSheet("QWidget { background:#f0f1f3; color:#6b7280; }" if locked else "")
        self.devices.setStyleSheet("QWidget { background:#f0f1f3; color:#6b7280; }" if locked else "")
        self.runs.setEnabled(not locked)

    def _run_started(self):
        self.tasks.flush()
        # The snapshot as it is at the moment Run is pressed.
        self._submitted_snapshot = self.snapshot.export_document()
        self.snapshot.set_running(True)
        self._set_locked(True)

    def _run_snapshot(self):
        spec = self.snapshot.spec(self.definitions)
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
        self.snapshot.mark_all_failed(message)
        self._set_locked(False)

    def _snapshot_submitted(self, receipt, spec):
        if not spec:
            return
        snapshot_id = receipt.get("snapshot_id", "")
        self.snapshot.mark_all_compiled(spec, snapshot_id)
        base = self._submitted_snapshot or self.snapshot.export_document()
        points = run_sequence.points(self.snapshot.plan)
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
                         "points": len(points), "plan": deepcopy(self.snapshot.plan)}
        (folder / "plan.json").write_text(
            json.dumps(plan_document, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        first = run_sequence.document(base, points[0])
        (folder / "point-0001.json").write_text(
            json.dumps(first, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        self._sequence = {"points": points, "index": 0, "base": deepcopy(base),
                          "folder": folder, "count": len(points)}
        self._submitted_snapshot = None
        self.runs.state.setText(f"编排准备 · {len(points)} 点 · 已备份 plan 与首点")
        QtCore.QTimer.singleShot(0, self._sequence_start)

    def _sequence_start(self):
        if self._sequence is None:
            return
        self.runs._set_busy(True)
        self.snapshot.set_running(True)
        self._set_locked(True)
        self.tabs.setCurrentWidget(self.config)
        first = next(iter(self._sequence["points"][0]), "")
        uid = first.split("/", 1)[0]
        spot = self.config.canvas.place.get(uid)
        if spot:
            self.config.canvas.set_page(spot["page"])
        self._sequence_tick()
        self._sequence_timer.start()

    def _sequence_tick(self):
        sequence = self._sequence
        if sequence is None:
            return
        if sequence["index"] >= sequence["count"]:
            self._finish_sequence("编排完成")
            return
        overrides = sequence["points"][sequence["index"]]
        devices = deepcopy(sequence["base"].get("devices") or {})
        touched = set()
        for path, value in overrides.items():
            uid = run_sequence.apply(devices, path, value)
            if uid:
                touched.add(uid)
        self.snapshot.devices = devices
        self.snapshot.save()
        self._refresh_device_blocks(touched)
        self._refresh_waveform_fields(overrides)
        sequence["index"] += 1
        shown = "，".join(f"{path}={value}" for path, value in list(overrides.items())[:2])
        self.runs.state.setText(f"编排 {sequence['index']}/{sequence['count']} · {shown}")

    def _refresh_device_blocks(self, uids):
        for uid in uids:
            cell = self.config.canvas.cells.get(uid)
            if cell is None:
                continue
            config = self.snapshot.devices.get(uid) or {}
            values = {key: entry.get("target")
                      for key, entry in (config.get("parameters") or {}).items()
                      if isinstance(entry, dict) and "target" in entry}
            refresh = getattr(cell.body, "refresh", None)
            if refresh is not None:
                refresh(values)

    def _refresh_waveform_fields(self, overrides):
        for path, value in overrides.items():
            if "/waveform[" not in path:
                continue
            uid, _, key = path.partition("/")
            channel, _, name = key[len("waveform["):].partition("].")
            cell = self.config.canvas.cells.get(uid)
            block = cell.body if cell is not None else None
            if block is None or not hasattr(block, "session"):
                continue
            try:
                block.session.parameters[name] = value
                block._refresh()
            except (KeyError, TypeError, ValueError):
                pass

    def _finish_sequence(self, message, restore=True):
        sequence = self._sequence
        if sequence is None:
            return
        self._sequence_timer.stop()
        self._sequence = None
        if restore:
            base = sequence["base"]
            self.snapshot.devices = deepcopy(base.get("devices") or {})
            self.snapshot.compile = deepcopy(base.get("compile") or {})
            self.snapshot.save()
            self._project_devices()
        self.snapshot.set_running(False)
        self._set_locked(False)
        self.runs._set_busy(False)
        self.runs.state.setText(f"{message} · {sequence['count']} 点 · {sequence['folder'].name}")

    def _load_parameter_block(self, device, values, parent):
        spec = self.definitions[device.id]
        block = block_for(spec, self.device_state, parent, self.snapshot.values(spec))
        if isinstance(block, WaveformBlock):
            block.set_view(self.snapshot.view(device.id))
            block.set_adopted(self.snapshot.waveforms(device.id))
            block.waveformEdited.connect(self._task_parameters_edited)
            block.waveformEditing.connect(self.snapshot.begin_edit)
            block.waveformCommitFinished.connect(self._task_parameters_commit_finished)
            block.waveformFailed.connect(self._task_parameters_failed)
            block.waveformModeChanged.connect(self._view_changed)
        if isinstance(block, DeviceBlock):
            self._connect_parameters(block)
        return block

    def _parameter_typing(self, uid, key, _text):
        self.snapshot.begin_edit(uid, key)

    def _parameter_commit_finished(self, uid, key):
        self.snapshot.end_edit(uid, key)

    def _task_parameters_commit_finished(self, uid):
        self.snapshot.end_edit_all(uid)

    def _parameter_edited(self, uid, key, value):
        self.snapshot.parameter(uid, key, value)
        cell = self.config.canvas.cells[uid]
        if isinstance(cell.body, ParamBlock):
            cell.body.refresh(self.snapshot.values(self.definitions[uid]))
        self._save_snapshot()

    def _timing_edited(self, uid, plan):
        self.snapshot.timing(uid, timing_configuration(plan))
        self._save_snapshot()

    def _adopt_waveform(self, uid, data):
        for cid in self._waveform_channels(uid):
            self.snapshot.validate_field(uid, cid, "")
        self.snapshot.waveform(uid, data, self.definitions.get(uid))
        self._save_snapshot()

    def _waveform_channels(self, uid):
        definition = self.definitions.get(uid, {})
        return [cid for cid, channel in (definition.get("channels") or {}).items()
                if channel.get("kind") in {"waveform_output", "rf_output"}
                and channel.get("direction", "out") in {"out", "inout"}]

    def _task_parameters_edited(self, uid, parameters):
        for cid in self._waveform_channels(uid):
            self.snapshot.validate_field(uid, cid, "")
        if self.snapshot.update_task_parameters(uid, parameters):
            self._save_snapshot()
        else:
            for cid in self._waveform_channels(uid):
                self.snapshot.validate_field(uid, cid, "请先采用波形，再编辑任务参数")

    def _task_parameters_failed(self, uid, message):
        for cid in self._waveform_channels(uid):
            self.snapshot.validate_field(uid, cid, message)

    def _view_changed(self, uid, mode):
        self.snapshot.parameter(uid, "view", mode)
        self._save_snapshot()

    def _save_snapshot(self):
        try:
            self.snapshot.save()
        except (OSError, ValueError) as exc:
            self.statusBar().showMessage(f"当前快照保存失败 · {exc}")

    def submission_spec(self):
        return self.snapshot.spec(self.definitions)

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
            base = self._sequence["base"]
            self.snapshot.devices = deepcopy(base.get("devices") or {})
            self.snapshot.compile = deepcopy(base.get("compile") or {})
            self._sequence = None
        self._save_snapshot()
        self.config.shutdown()
        self.device_state.shutdown()
        super().closeEvent(event)
