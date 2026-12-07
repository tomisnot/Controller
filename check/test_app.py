"""The console shell: three pages assembled from existing components."""
import os
import shutil
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

from PyQt5 import QtWidgets

from ctrl.app.shell import ConsoleWindow, PlaceholderPage, RunPage, TimingPage
from ctrl.timing_ui.compile import to_pattern
from examples.timing_devices import dg_plan, ps_plan


class ShellTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
        cls.root = Path(__file__).resolve().parents[1]

    def window(self):
        window = ConsoleWindow(self.root / "data/app/registry.json",
                               self.root / "data/app")
        window.resize(1280, 800)
        window.show()
        self.app.processEvents()
        return window

    def test_the_console_has_three_pages(self):
        window = self.window()
        self.assertEqual(window.tabs.count(), 3)
        titles = [window.tabs.tabText(index) for index in range(3)]
        self.assertEqual(titles, ["设备配置", "实验编排", "设备管理"])
        window.close()

    def test_each_timing_device_is_an_instance_of_the_template(self):
        window = self.window()
        self.assertIsInstance(window.daq, TimingPage)
        self.assertIsInstance(window.dg.editor, window.daq.editor.__class__)
        self.assertIsInstance(window.ps.editor, window.daq.editor.__class__)
        window.close()

    def test_the_dg_page_carries_relations(self):
        plan = dg_plan()
        self.assertTrue(all(edge.is_relative for line in plan.lines for edge in line.edges))
        self.assertEqual(plan.resolve()["dg_a"], 1000.0)
        to_pattern(plan)

    def test_the_pulse_streamer_page_compiles(self):
        plan = ps_plan()
        pattern = to_pattern(plan)
        self.assertEqual(len(pattern.channels), 8)
        self.assertTrue(any(channel.edges for channel in pattern.channels))

    def test_formal_client_uses_service_ports_and_service_devices(self):
        from ctrl.app.demo_registry import demo_document
        from ctrl.app.waveform_blocks import WaveformBlock
        from ctrl.device_manager import DeviceClient, DeviceManager
        from ctrl.device_manager.service import DeviceService
        from ctrl.device_manager.sim import virtual_drivers
        from ctrl.device_panel.service_ports import ServicePorts

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service_data, gui_data = root / "service", root / "gui"
            gui_data.mkdir()
            for name in ("base_snapshot.json", "registry.json"):
                shutil.copy2(self.root / "data/app" / name, gui_data / name)
            manager = DeviceManager(service_data / "devices.sqlite3", virtual_drivers(),
                                     registry_file=service_data / "registry.json")
            document = demo_document(self.root / "data/app/registry.json")
            document["registry_revision"] = manager.registry()["registry_revision"]
            receipt = manager.execute("registry_apply", {"document": document, "reason": "测试 44 台设备"})
            self.assertEqual(receipt["status"], "completed", receipt)
            service = DeviceService(manager).start()
            window = None
            try:
                client = DeviceClient(service.url, service.tokens["human"])
                window = ConsoleWindow(self.root / "data/app/registry.json",
                                       gui_data, client=client)
                self.assertIsInstance(window.device_state, ServicePorts)
                self.assertEqual(len(window.device_state.records), 44)
                self.assertEqual(len(window.config.canvas.cells), 44)
                self.assertIn("blue", window.config.canvas.cells)
                awg = window.config.canvas.cells["awg"].body
                self.assertIsInstance(awg, WaveformBlock)
                self.assertEqual(awg.editor.session.task.meta["id"], "example.aom_tone")
                self.assertEqual({device.id for device in window.daq.editor._devices},
                                 set(window.device_state.records))
                window.close()
                window = None
                self.assertEqual(len(client.snapshot()["devices"]), 44)
            finally:
                if window is not None:
                    window.close()
                service.close()
                manager.close()


class RunPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def page(self):
        from examples.timing_demo import demo_plan
        page = RunPage(lambda: demo_plan(), tempfile.mkdtemp())
        page.resize(900, 400)
        page.show()
        self.app.processEvents()
        return page

    def test_preview_reports_a_hash(self):
        page = self.page()
        page._preview()
        self.assertIn("预览通过", page.state.text())
        page.close()

    def test_commit_lists_one_snapshot(self):
        page = self.page()
        page._commit()
        self.assertIn("已提交", page.state.text())
        self.assertGreaterEqual(page.list.rowCount(), 1)   # batch + its point snapshots
        page.close()


class BaseStateTest(unittest.TestCase):
    """One fixed registry and one frozen snapshot; the console only displays them."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
        cls.root = Path(__file__).resolve().parents[1]

    def test_the_base_snapshot_loads(self):
        from ctrl.app.workspace_data import load_base
        plan = load_base(self.root / "data/app")
        self.assertEqual(len(plan.lines), 32)
        self.assertTrue(plan.lines[0].edges)

    def test_the_registry_names_the_devices_the_timing_pages_use(self):
        from ctrl.app.workspace_data import load_base, registry_path
        from ctrl.timing_ui.picker import devices_from_registry
        devices = devices_from_registry(registry_path(self.root / "data/app"))
        plan = load_base(self.root / "data/app")
        ids = {device.id for device in devices}
        bound = [line.device.id for line in plan.lines if line.device]
        self.assertTrue(bound)
        self.assertTrue(set(bound) <= ids)
        self.assertIn("daq", ids)


if __name__ == "__main__":
    unittest.main()