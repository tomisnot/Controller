"""Verify persistence and draft/state separation in the review prototype."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from copy import deepcopy

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtCore, QtGui, QtTest, QtWidgets
from ctrl.device_panel.demo_backend import DemoDeviceState as DemoState, seed_registry, create_demo_backend
from ctrl.device_panel.registry import RegistryDocument
from ctrl.device_panel.panel import DevicePanel, DragTitle, MIME, CARD_WIDTH


def Registry(path):
    return RegistryDocument(path, initial=seed_registry())


def make_panel(path):
    registry, state = create_demo_backend(path)
    panel = DevicePanel(registry, state)
    panel.resize(1280, 830)
    return panel


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        base = Path(__file__).resolve().parents[1] / "data/device_panel_demo"
        base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=base)
        self.path = Path(self.temp.name) / "registry.json"
        self.registry = Registry(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_name_preserves_id_order_and_restart(self):
        before = [d["id"] for d in self.registry.data["devices"]]
        self.registry.edit("blue", "蓝光 EOM", "射频源")
        loaded = Registry(self.path)
        self.assertEqual(loaded.device("blue")["name"], "蓝光 EOM")
        self.assertEqual(before, [d["id"] for d in loaded.data["devices"]])

    def test_move_one_device_and_order_persist(self):
        self.registry.edit("red", "Red EOM", "AWG", "awg", move=True)
        loaded = Registry(self.path)
        self.assertEqual(loaded.device("red")["category"], "AWG")
        self.assertEqual(loaded.device("blue")["category"], "射频源")
        self.assertEqual(loaded.device("raman")["category"], "射频源")
        ids = [d["id"] for d in loaded.data["devices"]]
        self.assertEqual(ids.index("red")+1, ids.index("awg"))

    def test_external_changes_require_explicit_load_and_invalid_is_atomic(self):
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["devices"][0]["name"] = "文件编辑"
        self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.registry.device("blue")["name"], "Blue EOM")
        with self.assertRaises(ValueError):
            self.registry.edit("blue", "不得覆盖", "射频源")
        self.registry.reload()
        self.assertEqual(self.registry.device("blue")["name"], "文件编辑")
        self.path.write_text('{"version":2}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.registry.reload()
        self.assertEqual(self.registry.device("blue")["name"], "文件编辑")

    def test_draft_survives_snapshot_then_submission(self):
        state = DemoState(self.registry)
        state.stage("blue", "frequency", "123")
        self.assertEqual(state.values["blue"]["frequency"], 80)
        state.simulate_update()
        self.assertEqual(state.drafts["blue"]["frequency"], "123")
        self.assertEqual(state.values["blue"]["frequency"], 80.01)
        state.submit("blue")
        self.assertEqual(state.status("blue")[0], "pending")
        QtTest.QTest.qWait(700)
        self.assertEqual(state.values["blue"]["frequency"], 123)
        self.assertFalse(state.drafts["blue"])
        self.assertEqual(state.status("blue")[0], "confirmed")

    def test_bad_values_and_offline_preserve_snapshot(self):
        state = DemoState(self.registry)
        for value in ("nan", "inf", "9000", "oops"):
            state.stage("blue", "frequency", value)
            state.submit("blue")
            self.assertEqual(state.status("blue")[0], "error")
            self.assertEqual(state.values["blue"]["frequency"], 80)
        state.stage("trap", "frequency", "100")
        state.submit("trap")
        self.assertEqual(state.values["trap"]["frequency"], 85)
        self.assertEqual(state.drafts["trap"]["frequency"], "100")

    def test_single_parameter_submission_preserves_other_drafts(self):
        state = DemoState(self.registry)
        state.stage("blue", "frequency", "100")
        state.stage("blue", "power", "-10")
        state.submit("blue", "frequency")
        QtTest.QTest.qWait(700)
        self.assertEqual(state.values["blue"]["frequency"], 100)
        self.assertEqual(state.values["blue"]["power"], -12)
        self.assertEqual(state.drafts["blue"], {"power": "-10"})

    def test_entry_bodies_and_enter_submission(self):
        from ctrl.device_blocks import DeviceBlock
        from ctrl.device_panel.widgets import DeviceEntry
        window = make_panel(self.path)
        try:
            window.show()
            self.app.processEvents()
            for uid in ("awg", "vsg"):
                self.assertIsInstance(window.cards[uid].body, DeviceBlock)
            for uid in ("camera", "slm"):
                self.assertIsInstance(window.cards[uid].body, DeviceEntry)
            self.assertFalse(window.cards["camera"].body.status_label.isHidden())
            self.assertFalse(window.cards["awg"].inputs)
            self.assertFalse(window.cards["camera"].inputs)
            edit = window.cards["blue"].inputs["frequency"]
            edit.setFocus()
            edit.selectAll()
            QtTest.QTest.keyClicks(edit, "125")
            QtTest.QTest.keyClick(edit, QtCore.Qt.Key_Return)
            self.assertEqual(window.state.status("blue")[0], "pending")
            QtTest.QTest.qWait(700)
            self.assertEqual(window.state.values["blue"]["frequency"], 125)
            card = window.cards["blue"]
            QtTest.QTest.mouseClick(card.findChild(DragTitle), QtCore.Qt.LeftButton)
            self.assertFalse(card.content.isHidden())
        finally:
            window.close()
            window.state.shutdown()

    def test_connection_menu_disconnect_reconnect_and_fixed_width(self):
        window = make_panel(self.path)
        try:
            window.show()
            self.app.processEvents()
            window.state.stage("trap", "frequency", "100")
            # Exercise the reused menu builder and real signal wiring via a button click.
            observed = []
            def choose_reconnect(menu, *args):
                observed.extend(a.text() for a in menu.actions())
                menu.actions()[0].trigger()
            with patch.object(QtWidgets.QMenu, "exec_", choose_reconnect):
                QtTest.QTest.mouseClick(window.cards["trap"].indicator, QtCore.Qt.LeftButton)
            self.assertEqual(observed, ["重连"])
            self.assertEqual(window.state.connections["trap"], "connecting")
            self.assertFalse(window.cards["trap"].indicator.isEnabled())
            QtTest.QTest.qWait(700)
            self.assertEqual(window.state.connections["trap"], "connected")
            self.assertEqual(window.state.drafts["trap"]["frequency"], "100")
            self.assertEqual(window.state.values["trap"]["frequency"], 85)
            self.assertTrue(window.cards["trap"].content.isVisible())
            observed.clear()
            with patch.object(QtWidgets.QMenu, "exec_", choose_reconnect):
                QtTest.QTest.mouseClick(window.cards["trap"].indicator, QtCore.Qt.LeftButton)
            self.assertEqual(observed, ["断连"])
            self.assertEqual(window.state.connections["trap"], "disconnected")
            self.assertTrue(window.cards["trap"].content.isVisible())
            # Parameter errors do not masquerade as connection errors.
            window.state.stage("blue", "frequency", "nan")
            window.state.submit("blue")
            self.assertEqual(window.cards["blue"].indicator.state(), "connected")
            self.assertFalse(window.cards["slm"].indicator.isEnabled())
            for width in (950, 1450, 1100):
                window.resize(width, 830)
                self.app.processEvents()
                self.app.processEvents()
                self.assertEqual({c.width() for c in window.cards.values()}, {CARD_WIDTH})
            window.search.setText("Trap RF")
            self.app.processEvents()
            self.assertEqual(window.cards["trap"].width(), CARD_WIDTH)
            self.assertLess(window.cards["trap"].x(), 10)
        finally:
            window.close()
            window.state.shutdown()

    def test_connection_failure_retry_and_action_guards(self):
        state = DemoState(self.registry)
        state.stage("blue", "frequency", "100")
        state.submit("blue")
        with self.assertRaises(ValueError):
            state.connection_action("blue", "disconnect")
        QtTest.QTest.qWait(700)
        state.set_actions_locked(True)
        with self.assertRaises(ValueError):
            state.connection_action("trap", "reconnect")
        state.set_actions_locked(False)
        with self.assertRaises(ValueError):
            state.connection_action("slm", "retry")
        data = deepcopy(self.registry.data)
        next(d for d in data["devices"] if d["id"] == "trap")["address"] = "tcp://example.invalid"
        self.registry.commit(data)
        state.connection_action("trap", "reconnect")
        with self.assertRaises(ValueError):
            state.connection_action("trap", "reconnect")
        QtTest.QTest.qWait(700)
        self.assertEqual(state.connections["trap"], "failed")
        self.assertIn("demo://", state.connection_errors["trap"])
        data = deepcopy(self.registry.data)
        next(d for d in data["devices"] if d["id"] == "trap")["address"] = "demo://trap"
        self.registry.commit(data)
        state.connection_action("trap", "reconnect")
        QtTest.QTest.qWait(700)
        self.assertEqual(state.connections["trap"], "connected")
        state.connections["trap"] = "unknown"
        state.connection_action("trap", "retry")
        QtTest.QTest.qWait(700)
        self.assertEqual(state.connections["trap"], "connected")

    def test_gui_edit_filter_details_and_drop(self):
        window = make_panel(self.path)
        try:
            window.show()
            self.app.processEvents()
            edit = window.cards["blue"].inputs["frequency"]
            edit.selectAll()
            QtTest.QTest.keyClicks(edit, "122")
            self.assertEqual(window.state.drafts["blue"]["frequency"], "122")
            self.assertEqual(window.state.values["blue"]["frequency"], 80)
            window.state.simulate_update()
            self.assertEqual(edit.text(), "122")
            window.search.setText("VSG")
            self.assertFalse(window.cards["vsg"].isHidden())
            self.assertTrue(window.cards["blue"].isHidden())
            window.search.clear()
            window.inspect("blue")
            self.app.processEvents()
            window.name_input.setText("蓝光 EOM")
            window.save_properties("blue")
            self.assertEqual(window.registry.device("blue")["name"], "蓝光 EOM")
            self.assertEqual(window.state.drafts["blue"]["frequency"], "122")
            # Drop one device without moving other devices that use its driver.
            target = window.tree.topLevelItem(3)
            self.assertEqual(target.data(0, QtCore.Qt.UserRole), ("category", "VSG"))
            point = window.tree.visualItemRect(target).center()
            mime = QtCore.QMimeData()
            mime.setData(MIME, b"red")
            event = QtGui.QDropEvent(QtCore.QPointF(point), QtCore.Qt.MoveAction, mime,
                                    QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            window.tree.dropEvent(event)
            self.app.processEvents()
            self.assertEqual(Registry(self.path).device("red")["category"], "VSG")
            self.assertEqual(Registry(self.path).device("blue")["category"], "射频源")
            self.assertEqual(window.state.values["awg"]["rate"], 250.01)
        finally:
            window.close()
            window.state.shutdown()


if __name__ == "__main__":
    unittest.main()
