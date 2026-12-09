import tempfile
from pathlib import Path
import unittest

from ctrl.device_manager.client import DeviceClient
from ctrl.device_manager.kernel import DeviceManager
from ctrl.device_manager.model import DeviceError
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import virtual_driver_loader
from check.sim_fixtures import register_instruments


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.manager = DeviceManager(Path(self.temp.name) / "devices.sqlite3", virtual_driver_loader())
        register_instruments(self.manager)
        self.service = DeviceService(self.manager).start()
        self.human = DeviceClient(self.service.url, self.service.tokens["human"])
        self.ai = DeviceClient(self.service.url, self.service.tokens["ai"])

    def tearDown(self):
        self.service.close()
        self.manager.close()
        self.temp.cleanup()

    def test_server_binds_identity_and_rejects_impersonation(self):
        with self.assertRaises(DeviceError):
            self.ai.call("execute", command="set_mode", arguments={"mode": "ai"}, actor="human")
        self.assertEqual(self.ai.execute("set_mode", {"mode": "ai"})["error"]["code"], "write_denied")
        with self.assertRaises(DeviceError):
            DeviceClient(self.service.url, "wrong").snapshot()

    def test_two_clients_share_state_and_durable_receipts(self):
        result = self.human.execute("connect", {"device": "dc"}, request_id="connect-1")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.ai.snapshot("dc")["connection"], "connected")
        epoch = self.human.execute("set_mode", {"mode": "ai"})["result"]["control_epoch"]
        lease = self.ai.execute("acquire", {"devices": ["dc"], "owner": "ai-test"}, control_epoch=epoch)["result"]
        revision = self.ai.snapshot("dc")["revision"]
        result = self.ai.execute("configure", {"device": "dc", "values": {"ch1.voltage": 2}, "token": lease["token"], "expected_revision": revision}, request_id="write-1", control_epoch=epoch)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.human.snapshot("dc")["values"]["ch1.voltage"]["confirmed"]["value"], 2)
        self.assertEqual(self.ai.call("operation", request_id="write-1"), result)
        with self.assertRaises(DeviceError):
            self.ai.call("operation", request_id="connect-1")

    def test_catalog_rpc_delta_and_identity_bound_candidate_claim(self):
        start = self.human.snapshot()
        self.assertEqual(start["schema_version"], 1)
        card = self.ai.snapshot("dc")["card"]
        self.assertFalse(card["commands"]["connect"]["available"])
        self.assertEqual(self.human.call("registry")["registry_revision"], start["registry_revision"])
        self.assertEqual(self.human.execute("connect", {"device": "dc"})["status"], "completed")
        delta = self.human.call("sync", after=start["cursor"], stream_id=start["stream_id"],
                                registry_revision=start["registry_revision"])
        self.assertEqual([row["spec"]["id"] for row in delta["devices"]], ["dc"])
        self.assertEqual(delta["devices"][0]["card"]["state"]["connection"], "connected")
        result = self.ai.execute("discover", {"transport": "sim"})
        free = next(row["candidate"] for row in result["result"]["candidates"] if not row["blocker"])
        args = {"candidate_id": free["id"], "expected_registry_revision": start["registry_revision"],
                "reason": "确认备用设备",
                "spec": {"id": "spare", "label": "备用", "driver": "ctrl/device_manager/sim.py",
                         "parameters": {"level": {"label": "电平", "kind": "number"}}}}
        self.assertEqual(self.ai.execute("claim_candidate", args)["error"]["code"], "human_confirmation_required")
        self.assertEqual(self.human.execute("claim_candidate", args)["status"], "completed")
        after = self.human.call("sync", after=delta["cursor"], stream_id=start["stream_id"],
                                registry_revision=start["registry_revision"])["snapshot"]
        self.assertEqual(after["registry_revision"], start["registry_revision"] + 1)
        self.assertEqual(after["devices"][-1]["card"]["identity"]["id"], "spare")


if __name__ == "__main__":
    unittest.main()
