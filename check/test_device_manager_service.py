import tempfile
from pathlib import Path
import unittest

from ctrl.device_manager.client import DeviceClient
from ctrl.device_manager.kernel import DeviceManager
from ctrl.device_manager.model import DeviceError
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import seed_demo, virtual_drivers


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.manager = DeviceManager(Path(self.temp.name) / "devices.sqlite3", virtual_drivers())
        seed_demo(self.manager)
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


if __name__ == "__main__":
    unittest.main()
