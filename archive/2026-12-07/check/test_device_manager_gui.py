"""Offscreen behavior checks only; no screenshots or visual inspection."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
import tempfile
import time
import unittest

from PyQt5 import QtWidgets

from ctrl.device_manager.client import DeviceClient
from ctrl.device_manager.gui import DeviceWindow
from ctrl.device_manager.kernel import DeviceManager
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import virtual_drivers, seed_demo


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.manager = DeviceManager(Path(self.temp.name) / "devices.sqlite3", virtual_drivers())
        seed_demo(self.manager)
        self.service = DeviceService(self.manager).start()
        self.window = DeviceWindow(DeviceClient(self.service.url, self.service.tokens["human"]))
        self.window.timer.stop()
        self.wait(lambda: bool(self.window.devices))
        self.window.selected = "dc"
        self.window.render_detail()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.service.close()
        self.manager.close()
        self.temp.cleanup()

    def wait(self, predicate):
        deadline = time.monotonic() + 5
        while not predicate() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(predicate())

    def test_external_changes_update_clean_editors_and_keep_dirty_input(self):
        m, w = self.manager, self.window
        m.execute("connect", {"device": "dc"})
        token = m.execute("acquire", {"devices": ["dc"], "owner": "test"})["result"]["token"]
        m.execute("configure", {"device": "dc", "values": {"ch1.voltage": 2}, "token": token, "expected_revision": m.snapshot("dc")["revision"]})
        w.refreshed(m.snapshot(), None)
        self.assertEqual(w.parameters.item(0, 4).text(), "2")
        w.parameters.item(0, 4).setText("3.5")
        revision = w.drafts["dc"]["revision"]
        m.execute("configure", {"device": "dc", "values": {"ch1.voltage": 4}, "token": token, "expected_revision": m.snapshot("dc")["revision"]})
        w.refreshed(m.snapshot(), None)
        self.assertEqual(w.parameters.item(0, 4).text(), "3.5")
        self.assertEqual(w.parameters.item(0, 2).text(), "4")
        self.assertEqual(w.drafts["dc"]["revision"], revision)
        self.assertIn("状态已变化", w.conflict.text())

    def test_window_close_does_not_close_device_service(self):
        self.window.close()
        self.assertEqual(len(self.window.client.snapshot()["devices"]), 4)

    def test_gui_command_uses_shared_kernel(self):
        self.window.device_command("connect")
        self.wait(lambda: not self.window.command_pending)
        self.assertEqual(self.manager.snapshot("dc")["connection"], "connected")
        self.window.device_command("acquire")
        self.wait(lambda: not self.window.command_pending)
        self.assertIn("dc", self.window.tokens)
        self.assertEqual(self.manager.snapshot("dc")["lease"]["owner"], "GUI")

    def test_existing_waveform_editor_uploads_to_kernel(self):
        from ctrl.waveform_editor.model import generate, default_definition, DeviceProfile
        m, w = self.manager, self.window
        m.execute("connect", {"device": "awg"})
        token = m.execute("acquire", {"devices": ["awg"], "owner": "GUI"})["result"]["token"]
        w.refreshed(m.snapshot(), None)
        w.selected = "awg"
        w.tokens["awg"] = token
        w.render_detail()
        w.open_waveform()
        editor = w.wave_windows[-1][1]
        definition = default_definition("AWG")
        result = generate(definition, DeviceProfile())
        editor.adopted.emit({"definition": definition, "result": result, "revision": 1})
        self.wait(lambda: not w.command_pending)
        self.assertEqual(m._entries["awg"].backend.waveform["samples"], next(iter(result.channels.values())).tolist())


if __name__ == "__main__":
    unittest.main()
