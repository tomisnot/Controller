"""The configuration grid: placement, pages, and a remembered layout."""
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from ctrl.app.device_config import COLS, ROWS, DeviceCanvas, DeviceConfigPage, block_size


class SizeTest(unittest.TestCase):
    def test_a_timing_device_takes_a_page(self):
        self.assertEqual(block_size({"kind": "timing"}), (COLS, 3))

    def test_a_complex_device_takes_two_by_two(self):
        self.assertEqual(block_size({"kind": "complex"}), (2, 2))

    def test_a_simple_device_takes_one_cell(self):
        self.assertEqual(block_size({"kind": "simple"}), (1, 1))

    def test_a_declared_size_wins(self):
        self.assertEqual(block_size({"kind": "timing", "settings": {"size": [4, 3]}}), (4, 3))


class CanvasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def page(self, devices):
        root = Path(tempfile.mkdtemp())
        page = DeviceConfigPage(root)
        page.resize(1200, 800)
        page.show()
        page.set_devices(devices)
        self.app.processEvents()
        return page, root

    def devices(self):
        return {"a": {"id": "a", "label": "A", "kind": "simple"},
                "b": {"id": "b", "label": "B", "kind": "simple"},
                "c": {"id": "c", "label": "C", "kind": "simple"}}

    def test_devices_get_distinct_cells(self):
        page, _ = self.page(self.devices())
        canvas = page.canvas
        spots = [tuple(spot[key] for key in ("page", "row", "col"))
                 for spot in canvas.place.values()]
        self.assertEqual(len(spots), len(set(spots)))
        page.close()

    def test_a_moved_cell_stays_put_after_reload(self):
        page, root = self.page(self.devices())
        canvas = page.canvas
        cell = canvas.cells["a"]
        canvas.begin_drag(cell, cell.mapToGlobal(QtCore.QPoint(20, 10)))
        target = canvas.mapToGlobal(QtCore.QPoint(canvas.width() // 2, canvas.height() // 2))
        canvas.drag_to(target)
        canvas.end_drag()
        spot = dict(canvas.place["a"])
        page._sync()
        page2 = DeviceConfigPage(root)
        page2.resize(1200, 800)
        page2.show()
        page2.set_devices(self.devices())
        self.app.processEvents()
        self.assertEqual(tuple(page2.canvas.place["a"][key] for key in ("page", "row", "col")),
                         (spot["page"], spot["row"], spot["col"]))
        page.close()
        page2.close()

    def test_dragging_to_the_right_edge_turns_the_page(self):
        page, _ = self.page(self.devices())
        canvas = page.canvas
        canvas._edge_dwell = 0.0
        cell = canvas.cells["a"]
        canvas.begin_drag(cell, cell.mapToGlobal(QtCore.QPoint(20, 10)))
        edge = canvas.mapToGlobal(QtCore.QPoint(canvas.width() - 2, canvas.height() // 2))
        canvas.drag_to(edge)
        canvas.end_drag()
        self.assertGreaterEqual(canvas.pages(), 2)
        page.close()

    def test_the_layout_file_is_written(self):
        page, root = self.page(self.devices())
        page._sync()
        data = json.loads((root / "layout.json").read_text(encoding="utf-8"))
        self.assertIn("cells", data)
        self.assertEqual(set(data["cells"]), {"a", "b", "c"})
        page.close()

    def test_a_cell_can_be_resized_and_the_layout_keeps_it(self):
        page, root = self.page(self.devices())
        canvas = page.canvas
        canvas.resize_cell("a", 2, 2)
        page._sync()
        self.assertEqual((canvas.place["a"]["w"], canvas.place["a"]["h"]), (2, 2))
        page2 = DeviceConfigPage(root)
        page2.resize(1200, 800)
        page2.show()
        page2.set_devices(self.devices())
        self.app.processEvents()
        self.assertEqual((page2.canvas.place["a"]["w"], page2.canvas.place["a"]["h"]), (2, 2))
        page.close()
        page2.close()


    def test_dropping_on_an_occupied_slot_pushes_the_other_aside(self):
        page, _ = self.page(self.devices())
        canvas = page.canvas
        before = {uid: dict(spot) for uid, spot in canvas.place.items()}
        canvas.settle("a", before["b"]["page"], before["b"]["col"], before["b"]["row"])
        self.assertEqual((canvas.place["a"]["page"], canvas.place["a"]["col"], canvas.place["a"]["row"]),
                         (before["b"]["page"], before["b"]["col"], before["b"]["row"]))
        moved = [uid for uid in ("b", "c") if canvas.place[uid]["col"] != before[uid]["col"]
                 or canvas.place[uid]["row"] != before[uid]["row"] or canvas.place[uid]["page"] != before[uid]["page"]]
        self.assertTrue(moved)
        positions = [(spot["page"], spot["col"], spot["row"]) for spot in canvas.place.values()]
        self.assertEqual(len(positions), len(set(positions)))
        page.close()

    def test_dragging_sets_a_preview_and_a_slow_edge_flip(self):
        page, _ = self.page(self.devices())
        canvas = page.canvas
        canvas._edge_dwell = 0.0
        cell = canvas.cells["a"]
        canvas.begin_drag(cell, cell.mapToGlobal(QtCore.QPoint(20, 10)))
        target = canvas.mapToGlobal(QtCore.QPoint(canvas.width() - 2, canvas.height() // 2))
        canvas.drag_to(target)
        self.assertIsNotNone(canvas._preview)
        self.assertGreaterEqual(canvas.pages(), 2)
        canvas.drag_to(target)          # dwell elapsed, one more turn at most
        canvas.end_drag()
        self.assertIsNone(canvas._preview)
        page.close()

    def test_a_pushed_block_stays_near_its_home(self):
        page, _ = self.page(self.devices())
        canvas = page.canvas
        home = dict(canvas.place["b"])
        canvas.settle("a", home["page"], home["col"], home["row"])
        self.assertLessEqual(abs(canvas.place["b"]["col"] - home["col"])
                             + abs(canvas.place["b"]["row"] - home["row"]), 2)
        page.close()


class ConsoleTabsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
        cls.root = Path(__file__).resolve().parents[1]

    def test_three_pages_and_a_full_grid(self):
        from ctrl.app.shell import ConsoleWindow
        window = ConsoleWindow(self.root / "data/app/registry.json", self.root / "data/app")
        window.resize(1400, 900)
        window.show()
        self.app.processEvents()
        titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
        self.assertEqual(titles, ["设备配置", "实验编排", "设备管理"])
        self.assertEqual(len(window.config.canvas.cells), 44)
        window.close()


if __name__ == "__main__":
    unittest.main()