"""Host ownership and embedding checks, independent of visual review."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest

from PyQt5 import QtCore, QtTest, QtWidgets as W
from ctrl.device_panel import DevicePanel
from ctrl.device_panel.demo_backend import create_demo_backend


class EmbeddingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        base = Path(__file__).resolve().parents[1] / "data/device_panel_demo"
        base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=base)
        self.registry, self.state = create_demo_backend(Path(self.temp.name) / "registry.json")
        self.host = W.QMainWindow()
        self.host.resize(1250, 800)
        self.tabs = W.QTabWidget()
        self.host.setCentralWidget(self.tabs)

    def tearDown(self):
        for panel in self.host.findChildren(DevicePanel):
            panel.shutdown()
        self.state.shutdown()
        self.host.close()
        self.temp.cleanup()

    def test_embed_signal_remove_and_reattach_without_stopping_backend(self):
        panel = DevicePanel(self.registry, self.state)
        self.assertNotIsInstance(panel, W.QMainWindow)
        self.tabs.addTab(panel, "设备")
        self.host.show()
        self.app.processEvents()
        requested = []
        panel.openDeviceRequested.connect(requested.append)
        QtTest.QTest.mouseClick(panel.cards["awg"].body.open_button, QtCore.Qt.LeftButton)
        self.assertEqual(requested, ["awg"])
        panel.inspect("blue")
        self.assertTrue(panel.details.isVisible())
        self.assertIs(self.host.centralWidget(), self.tabs)
        self.state.stage("red", "power", "-25")
        panel.shutdown()
        panel.shutdown()
        self.tabs.removeTab(0)
        panel.deleteLater()
        self.app.processEvents()
        self.state.connection_action("trap", "reconnect")
        QtTest.QTest.qWait(700)
        self.assertEqual(self.state.connections["trap"], "connected")
        replacement = DevicePanel(self.registry, self.state)
        self.tabs.addTab(replacement, "设备")
        self.assertEqual(replacement.cards["red"].inputs["power"].text(), "-25")
        self.assertEqual(replacement.cards["trap"].indicator.state(), "connected")

    def test_custom_body_cleanup_on_rebuild_and_shutdown(self):
        created = []
        class Body(W.QLabel):
            def __init__(self, parent):
                super().__init__("宿主自定义相机界面", parent)
                self.stops = 0
            def shutdown(self):
                self.stops += 1
        def factory(device, state, parent):
            if device["id"] == "camera":
                body = Body(parent)
                created.append(body)
                return body
            return None
        panel = DevicePanel(self.registry, self.state, body_factory=factory)
        self.tabs.addTab(panel, "设备")
        self.assertIs(panel.cards["camera"].body, created[0])
        self.registry.edit("camera", "相机 A", "相机")
        self.assertEqual(created[0].stops, 1)
        self.assertEqual(len(created), 2)
        panel.shutdown()
        panel.shutdown()
        self.assertEqual(created[1].stops, 1)


if __name__ == "__main__":
    unittest.main()
