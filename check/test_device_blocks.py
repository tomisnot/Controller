"""A device declares its block; the host only resolves and inserts it."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

from PyQt5 import QtWidgets

from ctrl.device_blocks import (ComplexBlock, ParamBlock, block_for, entry_factory)


def complex_spec(entry="ctrl.app.demo_blocks:build_block"):
    return {"id": "awg_1", "label": "Raman AWG", "kind": "complex",
            "settings": {"block": entry} if entry else {}}


class EntryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def test_a_declared_entry_resolves(self):
        self.assertTrue(callable(entry_factory("ctrl.app.demo_blocks:build_block")))

    def test_a_missing_entry_is_none(self):
        self.assertIsNone(entry_factory("ctrl.nothing_here:build_block"))

    def test_the_device_block_wins(self):
        block = block_for(complex_spec(), None, None)
        self.assertEqual(type(block).__name__, "WaveformBlock")
        block.deleteLater()

    def test_a_complex_device_without_an_entry_is_a_placeholder(self):
        block = block_for(complex_spec(entry=None), None, None)
        self.assertIsInstance(block, ComplexBlock)
        block.deleteLater()

    def test_a_simple_device_is_a_parameter_block(self):
        spec = {"id": "dc", "label": "电源", "kind": "simple",
                "parameters": {"voltage": {"label": "电压", "unit": "V", "initial": 1.0}}}
        block = block_for(spec, None, None)
        self.assertIsInstance(block, ParamBlock)
        self.assertIn("voltage", block.fields)
        block.deleteLater()

    def test_a_broken_entry_falls_back_with_a_note(self):
        spec = complex_spec(entry="ctrl.app.demo_blocks:missing")
        block = block_for(spec, None, None)
        self.assertIsInstance(block, ComplexBlock)
        block.deleteLater()

    def test_the_task_line_is_the_button(self):
        from ctrl.device_blocks import block_for
        block = block_for(complex_spec(), None, None)
        opened = []
        block.editRequested.connect(opened.append)
        buttons = block.findChildren(QtWidgets.QPushButton)
        self.assertEqual(len(buttons), 1)
        self.assertTrue(buttons[0].text().startswith("任务"))
        buttons[0].click()
        self.assertEqual(opened, ["awg_1"])
        block.deleteLater()

    def test_clicking_a_card_selects_it(self):
        import json
        import tempfile
        from ctrl.device_panel.demo_backend import create_demo_backend
        from ctrl.device_panel.panel import DevicePanel
        from PyQt5 import QtTest, QtCore

        root = Path(__file__).resolve().parents[1]
        demo = json.loads((root / "data/device_panel_demo/registry.json").read_text(encoding="utf-8"))
        path = Path(tempfile.mkdtemp()) / "registry.json"
        path.write_text(json.dumps(demo, ensure_ascii=False), encoding="utf-8")
        registry, state = create_demo_backend(path)
        panel = DevicePanel(registry, state)
        panel.resize(1200, 700)
        panel.show()
        self.app.processEvents()
        card = panel.cards["blue"]
        QtTest.QTest.mouseClick(card.content, QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, QtCore.QPoint(4, card.content.height() - 4))
        self.assertEqual(panel.selected, "blue")
        self.assertTrue(panel.details.isVisible())
        current = panel.tree.currentItem()
        self.assertEqual(tuple(current.data(0, QtCore.Qt.UserRole)[:2]), ("device", "blue"))
        panel.close()
        state.shutdown()


class PanelCardTest(unittest.TestCase):
    """The device page embeds whatever the device hands it."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def test_a_complex_card_hosts_the_declared_block(self):
        import json
        import tempfile
        from ctrl.device_panel.demo_backend import create_demo_backend
        from ctrl.device_panel.panel import DevicePanel

        root = Path(__file__).resolve().parents[1]
        demo = json.loads((root / "data/device_panel_demo/registry.json").read_text(encoding="utf-8"))
        for row in demo["devices"]:
            if row["id"] == "awg":
                row.setdefault("settings", {})["block"] = "ctrl.app.demo_blocks:build_block"
        path = Path(tempfile.mkdtemp()) / "registry.json"
        path.write_text(json.dumps(demo, ensure_ascii=False), encoding="utf-8")
        registry, state = create_demo_backend(path)
        panel = DevicePanel(registry, state)
        panel.resize(1200, 700)
        panel.show()
        self.app.processEvents()
        card = panel.cards["awg"]
        self.assertEqual(type(card.body).__name__, "WaveformBlock")
        panel.close()
        state.shutdown()


if __name__ == "__main__":
    unittest.main()