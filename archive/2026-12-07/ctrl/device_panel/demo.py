"""Standalone host for the reusable panel; owns all demonstration-only behavior."""
import argparse
import os
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path,
                        default=Path(__file__).resolve().parents[2] / "data/device_panel_demo/registry.json")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--endpoint", type=Path, help="读取运行中设备服务的连接文件")
    args = parser.parse_args(argv)
    if args.smoke:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt5 import QtCore, QtGui, QtWidgets as W
    from .demo_backend import create_demo_backend
    from .panel import DevicePanel

    class DemoWindow(W.QMainWindow):
        def __init__(self):
            super().__init__()
            if args.endpoint:
                from ctrl.device_manager import DeviceClient
                from .service_ports import ServicePorts
                client = DeviceClient.from_endpoint(args.endpoint, timeout=8)
                self.state = ServicePorts(client, self, initial=client.snapshot())
                self.registry = self.state.registry
            else:
                self.registry, self.state = create_demo_backend(args.registry)
            self.panel = DevicePanel(self.registry, self.state)
            self.setCentralWidget(self.panel)
            self.setWindowTitle("设备管理" if args.endpoint else "设备管理 · 可嵌入组件示例")
            self.resize(1280, 830)
            self.setMinimumSize(900, 580)
            if not args.endpoint:
                toolbar = self.addToolBar("演示")
                toolbar.setMovable(False)
                toolbar.addAction("模拟外部更新", self.state.simulate_update)
            self.panel.messageRaised.connect(self.statusBar().showMessage)
            self.panel.openDeviceRequested.connect(self.open_device)
            self.editors = {}

        def open_device(self, uid):
            device = self.registry.device(uid)
            if device["kind"] != "complex":
                self.statusBar().showMessage(device["name"] + "：请在主工作台打开专用面板")
                return
            if uid in self.editors:
                self.editors[uid][0].show()
                self.editors[uid][0].raise_()
                return
            from ctrl.waveform_editor import DeviceProfile, WaveformEditor
            dialog = W.QDialog(self)
            dialog.setWindowTitle(device["name"] + " · 离线波形编辑（不上传设备）")
            dialog.resize(1020, 700)
            box = W.QVBoxLayout(dialog)
            box.addWidget(W.QLabel("采用只返回本演示窗口，不下发设备"))
            profile = (device.get("settings") or {}).get("waveform_profile", "AWG")
            editor = WaveformEditor(DeviceProfile(kind="VSG" if profile == "VSG" else "AWG"))
            box.addWidget(editor)
            receipt = W.QLabel("尚未采用波形")
            box.addWidget(receipt)
            editor.adopted.connect(lambda bundle: receipt.setText("已收到离线波形 · 尚未下发设备"))
            self.editors[uid] = dialog, editor

            def finished(_):
                editor.shutdown()
                self.editors.pop(uid, None)
                dialog.deleteLater()

            dialog.finished.connect(finished)
            dialog.show()

        def closeEvent(self, event):
            self.panel.shutdown()
            for dialog, editor in list(self.editors.values()):
                dialog.close()
            self.state.shutdown()
            super().closeEvent(event)

    W.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling)
    app = W.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(QtGui.QFont("Microsoft YaHei UI", 9))
    try:
        window = DemoWindow()
    except Exception as exc:
        if args.smoke:
            raise
        W.QMessageBox.critical(None, "设备管理页无法打开", str(exc))
        return 1
    window.show()
    if args.smoke:
        app.processEvents()
        print(f"DevicePanel QWidget: {len(window.panel.cards)} devices; standalone host constructed")
        window.close()
        return 0
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
