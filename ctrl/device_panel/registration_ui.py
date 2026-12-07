"""Service-backed endpoint and candidate dialogs."""
from PyQt5 import QtCore, QtWidgets as W

from ctrl.device_manager.addressing import endpoint_label, normalize_endpoint
from ctrl.device_manager.model import DeviceError


_INTEGER_FIELDS = {"board", "primary", "secondary", "station", "interface", "vendor_id", "product_id"}
_TRANSPORT_LABELS = {
    "vxi11": "网口 VXI-11", "hislip": "网口 HiSLIP", "tcp_socket": "TCP Socket",
    "usb_tmc": "USB TMC", "usb_serial": "USB 转串口", "rs232": "RS-232", "rs485": "RS-485",
    "gpib": "GPIB", "ni_daq": "NI-DAQ", "gpib_board": "GPIB 板", "gateway": "网关 / 复用器",
    "sim": "虚拟", "none": "无命令通道", "unconfigured": "未配置", "legacy": "兼容地址",
}
_FIELDS = {
    "host": "主机", "port": "端口", "instrument": "仪器服务名", "scope": "地址作用域（可选）",
    "serial": "序列号", "vendor_id": "厂商 ID", "product_id": "产品 ID", "interface": "接口",
    "station": "从站号", "board": "板卡号", "primary": "主地址", "secondary": "次地址",
    "device": "设备名", "gateway": "网关 ID", "channel": "通道号", "name": "虚拟设备名", "address": "地址",
}


class EndpointDialog(W.QDialog):
    def __init__(self, transports, initial, parent, *, proposal=False):
        super().__init__(parent)
        self.setWindowTitle("提议端点" if proposal else "修改设备端点")
        self.transports = transports
        self.initial = initial
        self.endpoint = None
        self.fields = {}
        self.transport = W.QComboBox()
        for value in transports:
            if value not in {"unconfigured", "legacy", "none"} or (
                    not proposal and value in {"none", initial["transport"]}):
                self.transport.addItem(_TRANSPORT_LABELS.get(value, value), value)
        self.transport.setCurrentIndex(max(self.transport.findData(initial["transport"]), 0))
        self.form = W.QFormLayout()
        self.reason = W.QLineEdit()
        self.reason.setPlaceholderText("例如更换线缆后核对了设备资产号")
        self.error = W.QLabel()
        self.error.setTextFormat(QtCore.Qt.PlainText)
        self.error.setWordWrap(True)
        form = W.QFormLayout(self)
        form.addRow("传输形态", self.transport)
        fields = W.QWidget()
        fields.setLayout(self.form)
        form.addRow(fields)
        form.addRow("理由", self.reason)
        form.addRow(self.error)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Save | W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.transport.currentIndexChanged.connect(self._fill)
        self._fill()

    def _fill(self):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.fields.clear()
        kind = self.transport.currentData()
        schema = self.transports[kind]
        for key in schema["required_fields"] + schema["optional_fields"]:
            value = self.initial.get(key, "") if kind == self.initial["transport"] else ""
            edit = W.QLineEdit(str(value))
            self.form.addRow(_FIELDS.get(key, key), edit)
            self.fields[key] = edit
        self.error.clear()

    def _save(self):
        kind = self.transport.currentData()
        raw = {"transport": kind}
        try:
            for key, edit in self.fields.items():
                value = edit.text().strip()
                if not value:
                    continue
                numeric = key in _INTEGER_FIELDS or key == "port" and kind == "tcp_socket"
                raw[key] = int(value, 16 if value.lower().startswith("0x") else 10) if numeric else value
            endpoint = normalize_endpoint(raw)
            if not self.reason.text().strip():
                raise ValueError("请填写理由")
        except (DeviceError, ValueError) as exc:
            self.error.setText(str(exc))
            return
        self.endpoint = endpoint
        self.accept()


def edit_endpoint(parent, ports, uid):
    record = ports.records[uid]
    identity = record["card"]["identity"]
    dialog = EndpointDialog(ports.snapshot["transports"], identity["endpoint"], parent)
    if dialog.exec_() == W.QDialog.Accepted and dialog.endpoint != identity["endpoint"]:
        ports.command("update", {"device": uid, "changes": {"endpoint": dialog.endpoint},
                                 "expected_revision": record["revision"], "reason": dialog.reason.text().strip()})


def preview_file(parent, ports):
    def checked(preview, error):
        if error:
            ports.messageRaised.emit(str(error))
            return
        summary = []
        for label, key in (("新增", "added"), ("修改", "changed"), ("移除", "removed")):
            if preview[key]:
                summary.append(label + "  " + "、".join(preview[key]))
        if preview["order_changed"] or preview["categories_changed"]:
            summary.append("分类或顺序有变化")
        if preview["blockers"]:
            summary.extend(f"{uid}  {item['message']}" for uid, item in preview["blockers"].items())
            W.QMessageBox.information(parent, "暂不能提交", "\n".join(summary))
            return
        description = "\n".join(summary) if summary else "设备定义一致，确认保存注册表格式"
        reason, ok = W.QInputDialog.getText(parent, "提交文件修改", description + "\n\n请输入理由")
        if ok and reason.strip():
            ports.command("registry_apply_file", {"reason": reason.strip(), "expected_digest": preview["file_digest"]})
    ports.async_call(lambda: ports.client.call("registry_preview"), checked)


class CandidatesDialog(W.QDialog):
    correctRequested = QtCore.pyqtSignal(str)

    def __init__(self, ports, parent=None):
        super().__init__(parent)
        self.ports = ports
        self._request = 0
        self._busy = False
        self.setWindowTitle("设备候选")
        self.resize(620, 380)
        layout = W.QVBoxLayout(self)
        tools = W.QHBoxLayout()
        self.transport = W.QComboBox()
        for kind, spec in ports.snapshot.get("transports", {}).items():
            if spec["enumerator_installed"]:
                self.transport.addItem(_TRANSPORT_LABELS.get(kind, kind), kind)
        tools.addWidget(self.transport)
        enumerate_button = W.QPushButton("枚举")
        enumerate_button.setEnabled(bool(self.transport.count()))
        enumerate_button.clicked.connect(self._discover)
        tools.addWidget(enumerate_button)
        propose = W.QPushButton("提出候选")
        propose.clicked.connect(self._propose)
        propose.setEnabled(bool(ports.snapshot))
        tools.addWidget(propose)
        layout.addLayout(tools)
        self.target = W.QComboBox()
        self.target.addItem("登记为新设备", None)
        for uid, record in ports.records.items():
            self.target.addItem(f"改绑 {record['card']['identity']['label']} · {uid}", uid)
        self.target.currentIndexChanged.connect(self.refresh)
        layout.addWidget(self.target)
        self.items = W.QListWidget()
        self.items.currentItemChanged.connect(self._selected)
        layout.addWidget(self.items)
        self.status = W.QLabel()
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = W.QHBoxLayout()
        self.claim = W.QPushButton("确认所选候选")
        self.claim.clicked.connect(self._claim)
        self.correct = W.QPushButton("查看冲突登记")
        self.correct.clicked.connect(self._correct)
        self.dismiss = W.QPushButton("忽略")
        self.dismiss.clicked.connect(self._dismiss)
        actions.addWidget(self.claim)
        actions.addWidget(self.correct)
        actions.addWidget(self.dismiss)
        actions.addStretch()
        close = W.QPushButton("关闭")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        self._selected()
        self.refresh()

    def refresh(self):
        self._request += 1
        request = self._request
        uid = self.target.currentData()
        self.items.clear()

        def filled(values, error):
            if request != self._request or not self.isVisible():
                return
            if error:
                self.status.setText(str(error))
                return
            for value in values:
                candidate = value["candidate"]
                identity = candidate["identity"]
                evidence = identity.get("value") or identity.get("asset_id") or "仅端点"
                text = f"{endpoint_label(candidate['endpoint'])} · {evidence}"
                item = W.QListWidgetItem(text)
                item.setData(QtCore.Qt.UserRole, value)
                self.items.addItem(item)
            self.items.setCurrentRow(0)
            self._selected()
        self.ports.async_call(lambda: self.ports.client.call("candidates", device=uid), filled)

    def _value(self):
        item = self.items.currentItem()
        return item.data(QtCore.Qt.UserRole) if item else None

    def _selected(self, *_):
        value = self._value()
        blocker = value["blocker"] if value else None
        self.claim.setVisible(not blocker)
        self.claim.setEnabled(bool(value) and not self._busy and not self.ports.actions_locked)
        self.correct.setVisible(bool(blocker))
        self.dismiss.setEnabled(bool(value) and not self._busy and not self.ports.actions_locked)
        if blocker:
            reason = {"address_in_use": "端点已登记", "identity_in_use": "身份已登记",
                      "identity_mismatch": "身份不符", "identity_unverified": "缺少可核验身份",
                      "resource_in_use": "物理资源仍在使用"}.get(blocker["code"], blocker["code"])
            self.status.setText(f"{reason} · {blocker['device']}。请先核对登记")
        elif value:
            item = value["candidate"]
            self.status.setText(f"{item['source']} · {item['proposed_by']} · {item['observed_at']}")
        else:
            self.status.setText("暂无待处理候选")

    def _run(self, command, args):
        if self._busy:
            return
        self._busy = True
        self._selected()
        def finished(_, error):
            self._busy = False
            if self.isVisible():
                self._selected()
                if error:
                    self.status.setText(str(error))
                else:
                    self.refresh()
        self.ports.command(command, args, finished)

    def _discover(self):
        self._run("discover", {"transport": self.transport.currentData()})

    def _propose(self):
        dialog = EndpointDialog(self.ports.snapshot["transports"], {"transport": "sim"}, self, proposal=True)
        if dialog.exec_() == W.QDialog.Accepted:
            self._run("propose_candidate", {"endpoint": dialog.endpoint, "reason": dialog.reason.text()})

    def _claim(self):
        row = self._value()
        if row is None or row["blocker"]:
            return
        uid = self.target.currentData()
        options = {"device": uid} if uid else self._new_definition(row["candidate"])
        if options is None:
            return
        reason, ok = W.QInputDialog.getText(self, "确认候选", "确认依据或理由")
        if ok and reason.strip():
            self._run("claim_candidate", {**options, "candidate_id": row["candidate"]["id"],
                                           "reason": reason.strip(),
                                           "expected_registry_revision": self.ports.snapshot["registry_revision"]})

    def _new_definition(self, candidate):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("登记新设备")
        form = W.QFormLayout(dialog)
        uid, name, driver, category = W.QLineEdit(), W.QLineEdit(), W.QComboBox(), W.QComboBox()
        driver.addItems(self.ports.snapshot["drivers"])
        category.setEditable(True)
        category.addItems(self.ports.snapshot["categories"] or ["未分类"])
        for label, control in (("设备 ID", uid), ("名称", name), ("驱动", driver), ("类别", category)):
            form.addRow(label, control)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() != W.QDialog.Accepted:
            return None
        return {"spec": {"id": uid.text().strip(), "label": name.text().strip(),
                         "driver": driver.currentText(), "category": category.currentText(),
                         "simulated": candidate["endpoint"]["transport"] == "sim"}}

    def _correct(self):
        value = self._value()
        if value and value["blocker"]:
            self.correctRequested.emit(value["blocker"]["device"])
            self.accept()

    def _dismiss(self):
        value = self._value()
        if value:
            reason, ok = W.QInputDialog.getText(self, "忽略候选", "理由")
            if ok and reason.strip():
                self._run("dismiss_candidate", {"candidate_id": value["candidate"]["id"], "reason": reason.strip()})
