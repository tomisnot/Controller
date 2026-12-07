"""Compact client of the device service. Widgets never own device truth."""
from __future__ import annotations

import json
from pathlib import Path
import uuid

from PyQt5 import QtCore, QtGui, QtWidgets

from .client import DeviceClient
from .model import DeviceError, Parameter
from .sim import demo_specs


def text_value(value):
    if value is None:
        return "—"
    if type(value) is float:
        return f"{value:.8g}"
    return json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value


class Signals(QtCore.QObject):
    done = QtCore.pyqtSignal(str, object, object)


class Task(QtCore.QRunnable):
    def __init__(self, task_id, fn):
        super().__init__()
        self.task_id, self.fn, self.signals = task_id, fn, Signals()

    def run(self):
        try:
            value, error = self.fn(), None
        except Exception as exc:
            value, error = None, exc
        self.signals.done.emit(self.task_id, value, error)


class DeviceWindow(QtWidgets.QMainWindow):
    def __init__(self, client):
        super().__init__()
        self.client = client
        self._closing = False
        self.workspace = {}
        self.devices = {}
        self.selected = None
        self.tokens = {}
        self.drafts = {}
        self.tasks = {}
        self.command_pending = False
        self.refresh_pending = False
        self.pool = QtCore.QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.wave_windows = []
        self._signature = None
        self.last_cursor = None
        self.events_pending = False
        self.setWindowTitle("设备管理 · 独立内核")
        self.resize(1080, 590)
        self.setMinimumSize(830, 440)
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(3)
        self.overview = QtWidgets.QLabel("正在连接设备服务…")
        top.addWidget(self.overview, 1)
        self.mode = QtWidgets.QComboBox()
        for label, value in (("人工操作", "human"), ("AI 操作", "ai"), ("共同操作", "shared"), ("锁定写入", "locked")):
            self.mode.addItem(label, value)
        self.mode.activated.connect(lambda: self.command("set_mode", {"mode": self.mode.currentData()}))
        top.addWidget(self.mode)
        self._button(top, "刷新", self.refresh)
        self._button(top, "+ 设备", self.add_device)
        self._button(top, "关闭服务", self.stop_service)
        layout.addLayout(top)
        split = QtWidgets.QSplitter()
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderLabels(["设备", "连接", "输出", "占用者"])
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setColumnWidth(0, 145)
        self.list.setColumnWidth(1, 56)
        self.list.setColumnWidth(2, 55)
        self.list.currentItemChanged.connect(self.select_device)
        split.addWidget(self.list)
        detail = QtWidgets.QWidget()
        panel = QtWidgets.QVBoxLayout(detail)
        panel.setContentsMargins(3, 0, 0, 0)
        panel.setSpacing(2)
        self.identity = QtWidgets.QLabel("选择设备")
        self.identity.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        panel.addWidget(self.identity)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(2)
        self.buttons = {}
        for label, name in (("连接", "connect"), ("断开", "disconnect"), ("回读", "read"), ("占用", "acquire"), ("释放", "release"), ("停止输出", "stop"), ("回收占用", "reclaim")):
            self.buttons[name] = self._button(row, label, lambda checked=False, n=name: self.device_command(n))
        row.addStretch()
        panel.addLayout(row)
        self.parameters = QtWidgets.QTableWidget(0, 6)
        self.parameters.setHorizontalHeaderLabels(["参数", "目标", "确认", "读回", "编辑值", "单位"])
        self.parameters.verticalHeader().setVisible(False)
        self.parameters.verticalHeader().setDefaultSectionSize(22)
        self.parameters.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.parameters.horizontalHeader().setSectionResizeMode(5, QtWidgets.QHeaderView.ResizeToContents)
        self.parameters.cellChanged.connect(self.edit_value)
        panel.addWidget(self.parameters, 1)
        edits = QtWidgets.QHBoxLayout()
        edits.setSpacing(3)
        self.apply = self._button(edits, "应用修改", self.apply_changes)
        self._button(edits, "丢弃输入 / 重载", self.discard)
        self.conflict = QtWidgets.QLabel("")
        edits.addWidget(self.conflict, 1)
        panel.addLayout(edits)
        actions = QtWidgets.QHBoxLayout()
        actions.setSpacing(3)
        self.actions = QtWidgets.QComboBox()
        actions.addWidget(self.actions, 1)
        self.run_action = self._button(actions, "执行动作", self.invoke_action)
        self.wave_button = self._button(actions, "波形编辑…", self.open_waveform)
        self._button(actions, "设备属性…", self.edit_properties)
        self._button(actions, "移除", self.remove_device)
        panel.addLayout(actions)
        self.evidence = QtWidgets.QLabel("读回是设备证据；~ 表示过期。")
        self.evidence.setWordWrap(True)
        panel.addWidget(self.evidence)
        split.addWidget(detail)
        split.setSizes([340, 730])
        layout.addWidget(split, 1)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(150)
        self.log.setMaximumHeight(110)
        layout.addWidget(self.log)
        self.setCentralWidget(body)
        self.setStyleSheet("QWidget {font-size: 12px;} QPushButton {padding: 2px 5px; min-height: 19px;} "
                           "QLineEdit,QComboBox {padding: 1px 3px;} QHeaderView::section {padding: 2px;} "
                           "QTreeView::item {height: 23px;} QTableWidget {gridline-color: #dce1e7;}")
        self.statusBar().showMessage("界面关闭后服务继续运行；设备输出应先停止、再释放占用。")
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(800)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def _button(self, layout, label, callback):
        button = QtWidgets.QPushButton(label)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def async_call(self, fn, callback):
        if self._closing:
            return
        task_id = uuid.uuid4().hex
        task = Task(task_id, fn)
        task.signals.done.connect(self._task_done)
        self.tasks[task_id] = (task, callback)
        self.pool.start(task)

    @QtCore.pyqtSlot(str, object, object)
    def _task_done(self, task_id, value, error):
        task = self.tasks.pop(task_id, None)
        if task and not self._closing:
            task[1](value, error)

    def refresh(self):
        if self.refresh_pending or self._closing:
            return
        self.refresh_pending = True
        self.async_call(self.client.snapshot, self.refreshed)

    def refreshed(self, value, error):
        self.refresh_pending = False
        if error:
            self.overview.setText("服务失联 · 当前显示已过期")
            self.statusBar().showMessage(str(error))
            self.workspace["offline"] = True
            self.render_detail()
            return
        if self.workspace.get("stream_id") != value["stream_id"]:
            self.tokens.clear()
            self.last_cursor = value["cursor"]
            self.events_pending = False
        elif value["cursor"] < self.workspace.get("cursor", 0):
            return
        self.workspace = value
        self.devices = {d["spec"]["id"]: d for d in value["devices"]}
        count = sum(d["connection"] == "connected" for d in value["devices"])
        self.overview.setText(f"设备 {len(self.devices)}   在线 {count}   " + ("虚拟环境" if all(d["spec"]["simulated"] for d in value["devices"]) else "含真实设备"))
        self.mode.setCurrentIndex(self.mode.findData(value["mode"]))
        self.list.blockSignals(True)
        old = self.selected
        self.list.clear()
        for key, device in self.devices.items():
            lease = device["lease"] or {}
            item = QtWidgets.QTreeWidgetItem([device["spec"]["label"], {"connected": "在线", "disconnected": "离线", "connecting": "连接中"}.get(device["connection"], device["connection"]),
                                            "待核对" if device["quarantined"] else ("未连接" if device["connection"] != "connected" else {"idle": "空闲", "active": "输出中", "unknown": "未知"}[device["activity"]]), lease.get("owner", "—")])
            item.setData(0, QtCore.Qt.UserRole, key)
            self.list.addTopLevelItem(item)
            if key == old:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.topLevelItemCount():
            self.list.setCurrentItem(self.list.topLevelItem(0))
        self.list.blockSignals(False)
        current = self.list.currentItem()
        self.selected = current.data(0, QtCore.Qt.UserRole) if current else None
        self.render_detail()
        if self.last_cursor is not None and value["cursor"] > self.last_cursor and not self.events_pending:
            cursor = self.last_cursor
            self.events_pending = True
            self.async_call(lambda: self.client.call("changes", after=cursor, limit=50, stream_id=value["stream_id"]), self.show_events)

    def show_events(self, value, error):
        if error or value.get("reset_required"):
            self.events_pending = False
            return
        if value["stream_id"] != self.workspace.get("stream_id"):
            return
        for event in value["events"]:
            if event["kind"] not in ("io_started", "io_finished", "operation_accepted"):
                self.log.appendPlainText(f"{event['at'][11:19]}  {event.get('device', '')}  {event['kind']}  {event.get('status', '')}")
        self.last_cursor = value["cursor"]
        if value["has_more"]:
            self.async_call(lambda: self.client.call("changes", after=value["cursor"], limit=50, stream_id=value["stream_id"]), self.show_events)
        else:
            self.events_pending = False

    def select_device(self, item, previous=None):
        self.selected = item.data(0, QtCore.Qt.UserRole) if item else None
        self.render_detail()

    def render_detail(self):
        device = self.devices.get(self.selected)
        if not device:
            self.parameters.setRowCount(0)
            return
        spec = device["spec"]
        self.identity.setText(f"{spec['id']}  ·  {spec['address']}  ·  {spec['driver']}  ·  r{device['revision']}")
        signature = (spec["id"], json.dumps(spec["parameters"], sort_keys=True))
        rebuilding = self._signature != signature
        self.parameters.blockSignals(True)
        self.parameters.setRowCount(len(spec["parameters"]))
        draft = self.drafts.get(self.selected, {})
        for row, (key, metadata) in enumerate(spec["parameters"].items()):
            values = device["values"].get(key, {})
            cells = [metadata["label"], text_value(values.get("desired")), "—", "—", "", metadata["unit"]]
            for column, name in ((2, "confirmed"), (3, "observed")):
                evidence = values.get(name)
                if evidence:
                    cells[column] = ("~ " if evidence["stale"] else "") + text_value(evidence["value"])
            for column, text in enumerate(cells):
                editing_here = (self.parameters.state() == QtWidgets.QAbstractItemView.EditingState and
                                self.parameters.currentRow() == row and self.parameters.currentColumn() == column)
                if column == 4 and not rebuilding and self.parameters.item(row, column) and (key in draft.get("values", {}) or editing_here):
                    continue  # Never overwrite input during external refresh.
                item = QtWidgets.QTableWidgetItem(text)
                item.setData(QtCore.Qt.UserRole, key)
                if column != 4 or not metadata["writable"]:
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
                elif column == 4:
                    saved = draft.get("values", {}).get(key)
                    default = values.get("desired", (values.get("observed") or {}).get("value"))
                    item.setText(saved if saved is not None else (text_value(default) if default is not None else ""))
                    item.setToolTip(f"{key} | {metadata['kind']} | {metadata.get('minimum')} … {metadata.get('maximum')} {metadata['unit']}")
                if column in (2, 3):
                    evidence = values.get("confirmed" if column == 2 else "observed")
                    if evidence:
                        item.setToolTip(f"{evidence['source']} · {evidence['quality']}\n{evidence['observed_at']}")
                self.parameters.setItem(row, column, item)
        self.parameters.blockSignals(False)
        self._signature = signature
        current_action = self.actions.currentData()
        self.actions.clear()
        for key, action in spec["actions"].items():
            self.actions.addItem(action["label"], key)
        if self.actions.findData(current_action) >= 0:
            self.actions.setCurrentIndex(self.actions.findData(current_action))
        editable = self.workspace.get("mode") in ("human", "shared") and not self.workspace.get("offline") and not self.command_pending
        online = device["connection"] == "connected"
        for key, button in self.buttons.items():
            button.setEnabled(not self.command_pending and not self.workspace.get("offline") and
                              (key in ("read", "stop", "reclaim") or editable))
        self.buttons["connect"].setEnabled(editable and not online)
        self.buttons["disconnect"].setEnabled(editable and online and not device["lease"])
        self.buttons["read"].setEnabled(online and not self.command_pending and not self.workspace.get("offline"))
        self.buttons["acquire"].setEnabled(editable and online and not device["lease"] and not device["quarantined"])
        self.buttons["release"].setEnabled(editable and self.selected in self.tokens)
        self.apply.setEnabled(editable and online and self.selected in self.tokens and bool(draft))
        self.wave_button.setEnabled(editable and self.selected in self.tokens and "upload" in spec["actions"])
        self.run_action.setEnabled(online and not self.command_pending and not self.workspace.get("offline"))
        conflict = draft and draft["revision"] != device["revision"]
        self.conflict.setText("状态已变化；输入保留，请重载后再编辑" if conflict else ("未提交修改" if draft else ""))
        self.conflict.setStyleSheet("color: #b35b00;" if conflict else "")
        self.evidence.setText((device["error"] or {}).get("message", "读回是设备证据；~ 表示过期。参数采用表中单位，布尔值输入 true / false。"))

    def edit_value(self, row, column):
        if column != 4 or not self.selected:
            return
        item = self.parameters.item(row, column)
        draft = self.drafts.setdefault(self.selected, {"revision": self.devices[self.selected]["revision"], "values": {}})
        draft["values"][item.data(QtCore.Qt.UserRole)] = item.text()
        self.render_detail()

    def discard(self):
        self.drafts.pop(self.selected, None)
        self._signature = None
        self.render_detail()

    def parse(self, value, meta, key):
        parsed = value if meta["kind"] == "string" else json.loads(value)
        return Parameter(**meta).validate(parsed, key)

    def apply_changes(self):
        device = self.selected
        draft = self.drafts.get(device)
        if not draft:
            return
        try:
            values = {key: self.parse(value, self.devices[device]["spec"]["parameters"][key], key) for key, value in draft["values"].items()}
        except (ValueError, DeviceError) as exc:
            self.statusBar().showMessage(str(exc))
            return
        def applied(result):
            self.drafts.pop(device, None)
            self._signature = None
        self.command("configure", {"device": device, "values": values, "token": self.tokens.get(device), "expected_revision": draft["revision"]}, applied)

    def device_command(self, command):
        if not self.selected:
            return
        device = self.selected
        args = {"device": device}
        if command == "acquire":
            args = {"devices": [device], "owner": "GUI"}
        elif command == "release":
            args = {"devices": [device], "token": self.tokens.get(device)}
        def completed(result):
            if command == "acquire":
                self.tokens[device] = result["token"]
            elif command in ("release", "reclaim"):
                self.tokens.pop(device, None)
        self.command(command, args, completed)

    def command(self, name, args, callback=None):
        if self.command_pending:
            return
        self.command_pending = True
        self.render_detail()
        request_id = uuid.uuid4().hex
        def finished(receipt, error):
            self.command_pending = False
            if error:
                self.statusBar().showMessage(f"{error}  请求：{request_id}")
                self.log.appendPlainText(f"{name} · 结果待确认 · request_id={request_id}")
            elif receipt["status"] != "completed":
                self.statusBar().showMessage(receipt.get("error", {}).get("message", receipt["status"]))
                self.log.appendPlainText(json.dumps({"command": name, "request_id": request_id, "status": receipt["status"], "error": receipt.get("error")}, ensure_ascii=False))
            else:
                if callback:
                    callback(receipt["result"])
                self.statusBar().showMessage(f"{name} 完成 · {request_id[:12]}")
            self.refresh()
            self.render_detail()
        self.async_call(lambda: self.client.execute(name, args, request_id=request_id, control_epoch=self.workspace.get("control_epoch")), finished)

    def invoke_action(self):
        device, action = self.selected, self.actions.currentData()
        if not device or not action:
            return
        spec = self.devices[device]["spec"]["actions"][action]
        arguments = {}
        if spec["parameters"]:
            dialog = QtWidgets.QDialog(self)
            dialog.setWindowTitle(spec["label"])
            form = QtWidgets.QFormLayout(dialog)
            form.setContentsMargins(6, 6, 6, 6)
            form.setSpacing(3)
            fields = {}
            for key, meta in spec["parameters"].items():
                widget = QtWidgets.QLineEdit()
                widget.setPlaceholderText(f"{meta['kind']} · {meta['unit']} · {meta.get('minimum')} … {meta.get('maximum')}")
                fields[key] = widget
                form.addRow(meta["label"], widget)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            form.addRow(buttons)
            if dialog.exec_() != QtWidgets.QDialog.Accepted:
                return
            try:
                arguments = {key: self.parse(w.text(), spec["parameters"][key], key) for key, w in fields.items()}
            except (ValueError, DeviceError) as exc:
                self.statusBar().showMessage(str(exc))
                return
        def show(result):
            value = result["result"]
            dialog = QtWidgets.QDialog(self)
            dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose)
            dialog.setWindowTitle(spec["label"] + " · 结果")
            layout = QtWidgets.QVBoxLayout(dialog)
            view = QtWidgets.QPlainTextEdit(json.dumps(value, ensure_ascii=False, indent=2))
            view.setReadOnly(True)
            layout.addWidget(view)
            dialog.resize(520, 350)
            dialog.show()
        self.command("invoke", {"device": device, "action": action, "arguments": arguments, "token": self.tokens.get(device)}, show)

    def open_waveform(self):
        from ctrl.waveform_editor import WaveformEditor
        from ctrl.waveform_editor.model import DeviceProfile
        device = self.selected
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"{device} · 波形装载")
        dialog.resize(960, 560)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.setContentsMargins(2, 2, 2, 2)
        editor = WaveformEditor(DeviceProfile(kind="AWG", name=device))
        layout.addWidget(editor)
        def adopt(bundle):
            result = bundle["result"].to_waveform(bundle["definition"])
            samples = result.channels["Y"].tolist()
            self.command("invoke", {"device": device, "action": "upload", "arguments": {"samples": samples, "sample_rate_hz": result.sample_rate_hz}, "token": self.tokens.get(device)})
        editor.adopted.connect(adopt)
        dialog.finished.connect(lambda _: editor.shutdown())
        self.wave_windows.append((dialog, editor))
        dialog.show()

    def add_device(self):
        choices = demo_specs()
        choice, ok = QtWidgets.QInputDialog.getItem(self, "登记虚拟设备", "设备类型", [s.label for s in choices], 0, False)
        if not ok:
            return
        device_id, ok = QtWidgets.QInputDialog.getText(self, "稳定设备 ID", "字母、数字、点、连字符或下划线")
        if not ok:
            return
        spec = choices[[s.label for s in choices].index(choice)].to_dict()
        spec.pop("endpoint", None)  # Rebuild the structured simulated endpoint from the new address.
        spec.update(id=device_id, label=device_id + " · 虚拟", address="sim://" + device_id)
        self.command("register", {"spec": spec})

    def edit_properties(self):
        if not self.selected:
            return
        device = self.devices[self.selected]
        spec = device["spec"]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("设备属性 · 离线时可修改")
        form = QtWidgets.QFormLayout(dialog)
        label, address = QtWidgets.QLineEdit(spec["label"]), QtWidgets.QLineEdit(spec["address"])
        form.addRow("身份 / 驱动", QtWidgets.QLabel(f"{spec['id']} / {spec['driver']}"))
        form.addRow("名称", label)
        form.addRow("地址", address)
        form.addRow("通道", QtWidgets.QLabel(", ".join(spec["channels"])))
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() == QtWidgets.QDialog.Accepted:
            self.command("update", {"device": self.selected, "changes": {"label": label.text(), "address": address.text()}, "expected_revision": device["revision"]})

    def remove_device(self):
        if self.selected:
            self.command("remove", {"device": self.selected, "expected_revision": self.devices[self.selected]["revision"]})

    def stop_service(self):
        def finished(value, error):
            if error:
                self.statusBar().showMessage(str(error))
            else:
                self.close()
        self.async_call(lambda: self.client.call("shutdown"), finished)

    def closeEvent(self, event):
        self._closing = True
        self.timer.stop()
        for dialog, editor in self.wave_windows:
            editor.shutdown()
            dialog.close()
        self.pool.waitForDone()
        super().closeEvent(event)


def main(endpoint):
    import sys
    config = json.loads(Path(endpoint).read_text(encoding="utf-8"))
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QtGui.QFont("Microsoft YaHei UI", 9))
    window = DeviceWindow(DeviceClient(config["url"], config["tokens"]["human"]))
    window.show()
    return app.exec_()
