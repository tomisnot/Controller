"""Offscreen integration of the actual device service ports and canvas."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtTest, QtWidgets

from ctrl.device_manager import DeviceManager
from ctrl.device_manager.catalog import editable_spec
from ctrl.device_manager.sim import demo_specs, virtual_drivers
from ctrl.device_panel import DevicePanel
from ctrl.device_panel.registration_ui import CandidatesDialog
from ctrl.device_panel.service_ports import ServicePorts
from ctrl.workspace import open_window
from ctrl.workspace.registry import build_from_snapshot
from examples.device_registry import example_devices


class LocalClient:
    """Keep the real kernel and client contract, without opening a socket."""
    def __init__(self, manager):
        self.manager = manager

    def snapshot(self):
        return self.manager.snapshot()

    def call(self, op, **args):
        return getattr(self.manager, op)(**args)

    def execute(self, command, arguments):
        return self.manager.execute(command, arguments)


class ServicePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        path = tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        self.manager = DeviceManager(Path(path.name) / "state.sqlite3", virtual_drivers())
        self.addCleanup(self.manager.close)
        for spec in [demo_specs()[0], *example_devices()]:
            self.command("register", spec=editable_spec(spec))
        self.ports = ServicePorts(LocalClient(self.manager), initial=self.manager.snapshot())
        self.addCleanup(self.ports.shutdown)
        self.panel = DevicePanel(self.ports.registry, self.ports)
        self.addCleanup(self.panel.close)

    def command(self, command, **args):
        receipt = self.manager.execute(command, args)
        self.assertEqual(receipt["status"], "completed", receipt)
        return receipt["result"]

    def wait_for(self, predicate):
        for _ in range(150):
            if predicate():
                return
            QtTest.QTest.qWait(10)
        self.fail("未在时限内收到设备投影更新")

    def test_card_commands_and_feedback_are_parameter_specific(self):
        self.panel.connection_action("dc", "reconnect")
        self.wait_for(lambda: self.ports.connections["dc"] == "connected")
        card = self.panel.cards["dc"]
        self.ports.stage("dc", "ch1.voltage", "1.25")
        self.panel.submit_parameter("dc", "ch1.voltage")
        self.wait_for(lambda: card.inputs["ch1.voltage"].property("state") == "confirmed")
        self.assertEqual(self.manager.snapshot("dc")["values"]["ch1.voltage"]["observed"]["value"], 1.25)
        self.assertNotEqual(card.inputs["ch2.voltage"].property("state"), "confirmed")
        self.assertFalse(self.panel.cards["observer_demo"].indicator.isEnabled())
        self.assertEqual(self.ports.registry.device("observer_demo")["address"], "无命令通道")
        self.ports.stage("dc", "ch1.voltage", "2")
        lease = self.command("acquire", devices=["dc"], owner="external")
        self.command("configure", device="dc", values={"ch1.voltage": 3}, token=lease["token"],
                     expected_revision=lease["revisions"]["dc"])
        self.command("release", devices=["dc"], token=lease["token"])
        self.ports.refresh()
        self.wait_for(lambda: card.inputs["ch1.voltage"].property("state") == "error")
        self.assertEqual(card.inputs["ch1.voltage"].text(), "2")

    def test_registry_controls_and_canvas_consume_same_service_updates(self):
        canvas = open_window(build_from_snapshot(self.ports.snapshot))
        canvas.attach_devices(self.ports)
        self.addCleanup(canvas.close)
        self.assertEqual(len(canvas.plan_result()["scopes"][0]["channels"]), 32)
        self.ports.registry.edit("dc", "新设备名称", "时序设备")
        self.wait_for(lambda: self.ports.registry.device("dc")["name"] == "新设备名称")
        self.assertEqual(self.manager.snapshot("dc")["card"]["identity"]["category"], "时序设备")
        self.command("remove", device="observer_demo",
                     expected_revision=self.manager.snapshot("observer_demo")["revision"])
        self.ports.refresh()
        # Removing a device is already a human act: the canvas drops its block instead
        # of leaving a dangling reference to be cleaned up by hand.
        self.wait_for(lambda: all(item.device_id != "observer_demo"
                                  for item in canvas.document().blocks))
        self.assertNotIn("observer_demo", self.panel.cards)
        self.assertFalse(any(item.device_id == "observer_demo"
                             for item in canvas.document().blocks))

    def test_external_write_and_failed_read_are_reflected_per_parameter(self):
        self.command("connect", device="dc")
        key = "ch1.voltage"
        lease = self.command("acquire", devices=["dc"], owner="external")
        for value in (1, 2):
            self.command("configure", device="dc", values={key: value}, token=lease["token"],
                         expected_revision=self.manager.snapshot("dc")["revision"])
            if value == 1:
                self.command("read", device="dc")
        self.command("release", devices=["dc"], token=lease["token"])
        self.ports.refresh()
        field = self.panel.cards["dc"].inputs[key]
        self.wait_for(lambda: field.text() == "2")
        self.assertEqual(field.property("state"), "normal")
        self.assertIn("设备确认", field.toolTip())

        self.command("read", device="dc")
        self.ports.refresh()
        self.wait_for(lambda: field.property("state") == "confirmed")
        self.manager._entries["dc"].backend.fail_next = "read"
        failed = self.manager.execute("read", {"device": "dc", "parameters": [key]})
        self.assertEqual(failed["error"]["code"], "read_failed")
        self.ports.refresh()
        self.wait_for(lambda: field.property("state") == "error")
        self.assertIn("读回失败", field.toolTip())
        state = self.manager.snapshot("dc")["card"]["state"]["values"]
        self.assertTrue(state[key]["observed"]["stale"])
        self.assertFalse(state["ch2.voltage"]["observed"]["stale"])

        self.command("read", device="dc", parameters=[key])
        self.ports.refresh()
        self.wait_for(lambda: field.property("state") == "confirmed")

    def test_service_loss_expires_connection_and_external_status(self):
        self.command("connect", device="dc")
        self.manager.drivers.register_status_source("detector", lambda _: "running")
        self.command("read_status", device="observer_demo")
        card = self.panel.cards["dc"]
        observer = self.panel.cards["observer_demo"].body
        self.ports.refresh()
        self.wait_for(lambda: card.indicator.state() == "connected")
        self.assertEqual(observer.status_label.text(), "运行中")
        with patch.object(self.ports.client, "call", side_effect=OSError("模拟服务失联")):
            self.ports.refresh()
            self.wait_for(lambda: not self.ports.service_online)
            self.assertEqual(card.indicator.state(), "unknown")
            self.assertFalse(card.indicator.isEnabled())
            self.assertIn("上次观测", observer.status_label.text())
        self.ports.refresh()
        self.wait_for(lambda: card.indicator.state() == "connected")
        self.assertEqual(observer.status_label.text(), "运行中")

    def test_candidate_conflict_offers_correction_instead_of_claim(self):
        self.command("discover", transport="sim")
        dialog = CandidatesDialog(self.ports)
        self.addCleanup(dialog.close)
        dialog.show()
        self.wait_for(lambda: dialog.items.count() == 2)
        self.assertFalse(dialog.claim.isVisible())
        self.assertTrue(dialog.correct.isVisible())
        dialog.items.setCurrentRow(1)
        self.assertTrue(dialog.claim.isEnabled())


if __name__ == "__main__":
    unittest.main()
