"""One window, four pages: devices, DAQ timing, other timing devices, runs."""
from __future__ import annotations

from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.app.device_config import DeviceConfigPage
from examples.timing_devices import dg_plan, ps_plan
from ctrl.timing_ui.widget import DaqEditor


class TimingPage(QtWidgets.QWidget):
    """An instance of the timing template: devices that speak the same language."""

    def __init__(self, plan, devices=None, parent=None):
        super().__init__(parent)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.title = QtWidgets.QLabel(plan.name)
        self.title.setObjectName("pageTitle")
        self.editor = DaqEditor(plan)
        if devices:
            self.editor.set_devices(devices)
        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(14, 10, 14, 4)
        top.addWidget(self.title)
        top.addStretch(1)
        box.addLayout(top)
        box.addWidget(self.editor, 1)


class OtherTimingPage(QtWidgets.QWidget):
    """DG (edges with relations) and PulseStreamer (whole sequence) share one page."""

    def __init__(self, devices=None, parent=None):
        super().__init__(parent)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.dg = TimingPage(dg_plan(), devices)
        self.ps = TimingPage(ps_plan(), devices)
        splitter.addWidget(self.dg)
        splitter.addWidget(self.ps)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        box.addWidget(splitter, 1)


class RunPage(QtWidgets.QWidget):
    """Commit the DAQ plan as a run snapshot and list what has been committed."""

    def __init__(self, plan_getter, data_root, parent=None, *, service=None):
        super().__init__(parent)
        self._plan_getter = plan_getter
        self._root = Path(data_root)
        self._service = service
        box = QtWidgets.QVBoxLayout(self)
        bar = QtWidgets.QHBoxLayout()
        self.commit = QtWidgets.QPushButton("提交这一份快照")
        self.preview = QtWidgets.QPushButton("先预览")
        self.state = QtWidgets.QLabel("未提交")
        self.state.setObjectName("daqHint")
        bar.addWidget(self.commit)
        bar.addWidget(self.preview)
        bar.addStretch(1)
        bar.addWidget(self.state)
        box.addLayout(bar)
        self.list = QtWidgets.QTableWidget(0, 4)
        self.list.setHorizontalHeaderLabels(["快照", "点", "作者", "时间"])
        self.list.verticalHeader().setVisible(False)
        self.list.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.list.horizontalHeader().setStretchLastSection(True)
        box.addWidget(self.list, 1)
        box.addWidget(QtWidgets.QLabel("快照 = 这一次实验要发生什么；运行记录以后接执行层。"))
        self.commit.clicked.connect(self._commit)
        self.preview.clicked.connect(self._preview)
        self._reload()

    def service(self):
        if self._service is None:
            from ctrl.app.workspace_data import open_store
            self._service = open_store(self._root)
        return self._service

    def _spec(self):
        from ctrl.timing_ui.snapshot import to_spec
        return to_spec(self._plan_getter())

    def _preview(self):
        from ctrl.run_snapshot.compiler import prepare
        try:
            prepared = prepare(self._spec())
        except Exception as exc:
            self.state.setText(f"预览失败：{exc}")
            return
        self.state.setText(f"预览通过 · {prepared.snapshot.hash[:20]}…")

    def _commit(self):
        try:
            result = self.service().commit(self._spec(), "控制台提交")
        except Exception as exc:
            self.state.setText(f"提交失败：{exc}")
            return
        self.state.setText(f"已提交 · {result['hash'][:20]}…")
        self._reload()

    def _reload(self):
        try:
            rows = self.service().list()
        except Exception:
            rows = []
        rows = rows.get("items", []) if isinstance(rows, dict) else rows
        self.list.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = (str(item.get("snapshot_id", ""))[:18] + "…",
                      str(item.get("points", "")),
                      str(item.get("author_kind", "")),
                      str(item.get("at", "")))
            for column, value in enumerate(values):
                entry = QtWidgets.QTableWidgetItem(value)
                entry.setFlags(entry.flags() & ~QtCore.Qt.ItemIsEditable)
                self.list.setItem(row, column, entry)

    def close(self):
        if self._service is not None:
            self._service.close()


class PlaceholderPage(QtWidgets.QWidget):
    """A page that exists in the plan but is not built yet."""

    def __init__(self, title, note, parent=None):
        super().__init__(parent)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        heading = QtWidgets.QLabel(title)
        heading.setStyleSheet("font-size:16px; font-weight:600;")
        box.addWidget(heading)
        text = QtWidgets.QLabel(note)
        text.setWordWrap(True)
        text.setStyleSheet("color:#5b6472;")
        box.addWidget(text)
        box.addStretch(1)


class ConsoleWindow(QtWidgets.QMainWindow):
    """Three pages: device configuration (with timing blocks), experiment, management."""

    def __init__(self, registry_path, data_root, devices=None, *, client=None):
        super().__init__()
        self.client = client
        self.data_root = Path(data_root)
        self.setWindowTitle("实验室控制台")
        self.resize(1440, 940)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.setCentralWidget(self.tabs)
        from ctrl.app.workspace_data import load_base, open_store, registry_path as base_registry
        self.service = open_store(data_root)
        plan = load_base(data_root)
        self.devices = self._device_page(registry_path, client)
        if client is not None:
            devices = self._service_timing_devices()
            from ctrl.app.workspace_data import bind_plan
            plan = bind_plan(plan, devices)
        elif devices is None and base_registry(data_root).exists():
            from ctrl.timing_ui.picker import devices_from_registry
            devices = devices_from_registry(base_registry(data_root))
            from ctrl.app.workspace_data import bind_plan
            plan = bind_plan(plan, devices)
        from examples.timing_devices import dg_plan, ps_plan
        self.daq = TimingPage(plan, devices)
        self.dg = TimingPage(dg_plan(), devices)
        self.ps = TimingPage(ps_plan(), devices)
        self.runs = RunPage(lambda: self.daq.editor.plan(), data_root, service=self.service)
        self.config = DeviceConfigPage(data_root, open_run=self.open_run)
        self.experiment = PlaceholderPage(
            "实验编排",
            "这一页还没做：将来在这里编排实验步骤与依赖。"
            "DAQ / DG / PulseStreamer 的前端现在作为设备块放在「设备配置」里。")
        self.tabs.addTab(self.config, "设备配置")
        self.tabs.addTab(self.experiment, "实验编排")
        self.tabs.addTab(self.devices, "设备管理")
        self._load_config_devices()
        self.statusBar().showMessage("设备配置｜实验编排｜设备管理")

    def _load_config_devices(self):
        from ctrl.device_blocks import block_for
        rows = {row["id"]: row for row in self.device_state.registry.data["devices"]}
        editors = {"daq": self.daq.editor, "dg": self.dg.editor, "ps": self.ps.editor}

        def factory(uid, device):
            if uid in editors:
                return editors[uid]
            block = block_for(device, self.device_state, None)
            if hasattr(block, "set_storage_path"):
                block.set_storage_path(self.data_root / "waveforms" / f"{uid}.json")
                block.waveformAdopted.connect(
                    lambda record, uid=uid: self.statusBar().showMessage(
                        f"{uid}：波形已采用并保存 · 未下发设备"))
            return block

        self.config.set_devices(rows, factory)

    def open_run(self):
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("运行 · 提交快照")
        dialog.resize(860, 520)
        box = QtWidgets.QVBoxLayout(dialog)
        box.addWidget(self.runs)
        dialog.show()
        self._run_dialog = dialog

    def _service_timing_devices(self):
        from ctrl.timing_ui.model import Device, Param
        result = []
        for uid, record in self.device_state.records.items():
            card = record["card"]
            identity = card["identity"]
            params = []
            for key, item in card["description"]["parameters"].items():
                if item["kind"] == "samples":
                    continue
                params.append(Param(key, item.get("label", key), item.get("unit", ""),
                                    item.get("initial", 0.0), item.get("minimum"), item.get("maximum")))
            result.append(Device(uid, identity["label"], identity["kind"], params))
        return result

    def _device_page(self, registry_path, client=None):
        from ctrl.device_panel.panel import DevicePanel
        if client is None:
            from examples.device_demo import create_demo_backend
            self.registry, self.device_state = create_demo_backend(Path(registry_path))
        else:
            from ctrl.device_panel.service_ports import ServicePorts
            snapshot = client.snapshot()
            self.device_state = ServicePorts(client, self, initial=snapshot)
            self.registry = self.device_state.registry
            self.device_state.connectionLost.connect(self.statusBar().showMessage)
        panel = DevicePanel(self.registry, self.device_state)
        panel.messageRaised.connect(self.statusBar().showMessage)
        panel.openDeviceRequested.connect(
            lambda uid: self.statusBar().showMessage(f"{uid}：专用面板尚未接入"))
        return panel

    def closeEvent(self, event):
        self.runs._service = None
        if getattr(self, "service", None) is not None:
            self.service.close()
        if getattr(self, "config", None) is not None:
            self.config.shutdown()
        manager = getattr(self, "device_state", None)
        if manager is not None:
            manager.shutdown()
        super().closeEvent(event)
