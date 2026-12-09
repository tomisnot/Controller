import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from ctrl.device_manager.kernel import DeviceManager
from ctrl.device_manager.model import DeviceError, Observation
from ctrl.device_manager.sim import virtual_driver_loader
from check.sim_fixtures import instrument_specs, register_instruments


class KernelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "devices.sqlite3"
        self.m = DeviceManager(self.path, virtual_driver_loader())
        register_instruments(self.m)

    def tearDown(self):
        if not self.m._closed:
            self.m.close()
        self.temp.cleanup()

    def ok(self, command, **args):
        receipt = self.m.execute(command, args)
        self.assertEqual(receipt["status"], "completed", receipt)
        return receipt["result"]

    def prepare(self, device="dc"):
        self.ok("connect", device=device)
        return self.ok("acquire", devices=[device], owner="test")["token"]

    def configure(self, values, token, device="dc", **kwargs):
        return self.m.execute("configure", {"device": device, "values": values, "token": token,
                              "expected_revision": self.m.snapshot(device)["revision"]}, **kwargs)

    def test_headless_identity_and_snapshot_isolation(self):
        subprocess.run([sys.executable, "-c", "import sys; import ctrl.device_manager; assert 'PyQt5' not in sys.modules; assert 'ctrl.bridge.core' not in sys.modules"], check=True, timeout=10)
        view = self.m.snapshot("dc")
        view["spec"]["parameters"]["ch1.voltage"]["maximum"] = 999
        self.assertEqual(self.m.snapshot("dc")["spec"]["parameters"]["ch1.voltage"]["maximum"], 10)
        self.ok("update", device="dc", expected_revision=view["revision"], changes={"label": " renamed "})
        self.assertEqual(self.m.snapshot("dc")["spec"]["id"], "dc")

    def test_validate_whole_patch_before_any_hardware_write(self):
        token = self.prepare()
        result = self.configure({"ch1.voltage": 3, "ch2.voltage": 11}, token)
        self.assertEqual(result["error"]["code"], "out_of_range")
        self.assertEqual(self.m._entries["dc"].backend.writes, [])
        self.assertEqual(self.m.snapshot("dc")["values"], {})
        for bad in (True, float("inf"), "3"):
            if type(bad) is float:
                with self.assertRaises(ValueError):
                    self.configure({"ch1.voltage": bad}, token)
            else:
                self.assertEqual(self.configure({"ch1.voltage": bad}, token)["status"], "failed")

    def test_target_acknowledgment_and_readback_are_distinct(self):
        token = self.prepare()
        self.assertEqual(self.configure({"ch1.voltage": 2}, token)["status"], "completed")
        value = self.m.snapshot("dc")["values"]["ch1.voltage"]
        self.assertEqual(value["desired"], 2)
        self.assertEqual(value["confirmed"]["value"], 2)
        self.assertNotIn("observed", value)
        self.ok("read", device="dc")
        self.assertFalse(self.m.snapshot("dc")["values"]["ch1.voltage"]["observed"]["stale"])
        self.configure({"ch1.voltage": 3}, token)
        self.assertTrue(self.m.snapshot("dc")["values"]["ch1.voltage"]["observed"]["stale"])

    def test_sent_only_does_not_invent_confirmation(self):
        token = self.prepare()
        backend = self.m._entries["dc"].backend
        backend.write = lambda key, value: Observation(value, "transport", "sent")
        self.configure({"ch1.voltage": 2}, token)
        self.assertNotIn("confirmed", self.m.snapshot("dc")["values"]["ch1.voltage"])

    def test_stale_revision_refuses_without_io(self):
        token = self.prepare()
        revision = self.m.snapshot("dc")["revision"]
        self.ok("read", device="dc")
        result = self.m.execute("configure", {"device": "dc", "values": {"ch1.voltage": 2}, "token": token, "expected_revision": revision})
        self.assertEqual(result["error"]["code"], "revision_conflict")
        self.assertEqual(self.m._entries["dc"].backend.writes, [])

    def test_multi_device_reservation_is_atomic(self):
        self.prepare()
        self.ok("connect", device="rf")
        result = self.m.execute("acquire", {"devices": ["rf", "dc"], "owner": "run-1"})
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(self.m.snapshot("rf")["lease"])

    def test_owner_token_and_active_output_prevent_release(self):
        token = self.prepare()
        self.assertEqual(self.configure({"output_enabled": True}, "wrong")["error"]["code"], "lease_required")
        self.configure({"output_enabled": True}, token)
        self.assertEqual(self.m.execute("release", {"devices": ["dc"], "token": token})["error"]["code"], "needs_reconciliation")
        self.ok("stop", device="dc")
        self.ok("release", devices=["dc"], token=token)
        self.ok("disconnect", device="dc")

    def test_duplicate_request_never_repeats_hardware_effect(self):
        token = self.prepare()
        args = {"device": "dc", "values": {"ch1.voltage": 2}, "token": token, "expected_revision": self.m.snapshot("dc")["revision"]}
        first = self.m.execute("configure", args, request_id="same")
        self.assertEqual(first, self.m.execute("configure", args, request_id="same"))
        self.assertEqual(len(self.m._entries["dc"].backend.writes), 1)
        with self.assertRaises(DeviceError) as caught:
            self.m.execute("read", {"device": "dc"}, request_id="same")
        self.assertEqual(caught.exception.code, "request_conflict")

    def test_partial_failure_preserves_evidence_and_quarantines(self):
        token = self.prepare()
        backend = self.m._entries["dc"].backend
        write = backend.write
        def failing(key, value):
            if key == "ch2.voltage":
                backend.fail_next = "write_after"
            return write(key, value)
        backend.write = failing
        args = {"device": "dc", "values": {"ch1.voltage": 2, "ch2.voltage": 3}, "token": token, "expected_revision": self.m.snapshot("dc")["revision"]}
        result = self.m.execute("configure", args, request_id="partial")
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["error"]["details"]["completed_parameters"], ["ch1.voltage"])
        self.assertTrue(self.m.snapshot("dc")["quarantined"])
        self.assertEqual(backend.values["ch2.voltage"], 3)
        self.assertEqual(self.m.execute("configure", args, request_id="partial"), result)
        self.assertEqual(len(backend.writes), 2)
        self.ok("stop", device="dc")
        self.assertFalse(self.m.snapshot("dc")["quarantined"])

    def test_restart_does_not_restore_outputs_or_fresh_observations(self):
        token = self.prepare()
        self.configure({"ch1.voltage": 5, "output_enabled": True}, token)
        self.ok("read", device="dc")
        self.m.close()
        self.m = DeviceManager(self.path, virtual_driver_loader())
        state = self.m.snapshot("dc")
        self.assertEqual(state["connection"], "disconnected")
        self.assertTrue(state["values"]["ch1.voltage"]["observed"]["stale"])
        self.ok("connect", device="dc")
        self.ok("read", device="dc")
        self.assertEqual(self.m.snapshot("dc")["values"]["ch1.voltage"]["desired"], 5)
        self.assertEqual(self.m.snapshot("dc")["values"]["ch1.voltage"]["observed"]["value"], 0)

    def test_database_single_owner(self):
        with self.assertRaises(DeviceError) as caught:
            DeviceManager(self.path, virtual_driver_loader())
        self.assertEqual(caught.exception.code, "manager_already_running")

    def test_state_and_event_rollback_together(self):
        original = self.m.snapshot("dc")
        self.m._store.db.execute("CREATE TRIGGER reject_event BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT, 'test'); END")
        state = dict(self.m._entries["dc"].state, revision=999)
        with self.assertRaises(Exception):
            self.m._store.commit([(self.m._entries["dc"].spec.to_dict(), state)], {"kind": "test"})
        persisted = next(s for spec, s in self.m._store.load() if spec["id"] == "dc")
        self.assertEqual(persisted["revision"], original["revision"])
        self.m._store.db.execute("DROP TRIGGER reject_event")

    def test_real_process_crash_recovers_pending_operation_without_replay(self):
        self.m.close()
        code = '''
import os, sys
from ctrl.device_manager import DeviceManager
from ctrl.device_manager.sim import virtual_driver_loader
m = DeviceManager(sys.argv[1], virtual_driver_loader())
m.execute('connect', {'device':'dc'})
token = m.execute('acquire', {'devices':['dc'], 'owner':'crash'})['result']['token']
m._entries['dc'].backend.write = lambda *args: os._exit(0)
m.execute('configure', {'device':'dc', 'values':{'ch1.voltage':3}, 'token':token, 'expected_revision':m.snapshot('dc')['revision']}, request_id='crash-write')
'''
        subprocess.run([sys.executable, "-c", code, str(self.path)], check=True, timeout=10)
        self.m = DeviceManager(self.path, virtual_driver_loader())
        self.assertEqual(self.m.operation("crash-write")["status"], "unknown")
        self.assertTrue(self.m.snapshot("dc")["quarantined"])
        self.assertEqual(self.m.snapshot("dc")["activity"], "unknown")
        self.ok("connect", device="dc")
        self.ok("stop", device="dc")
        self.ok("reclaim", device="dc")
        self.assertIsNone(self.m.snapshot("dc")["lease"])

    def test_takeover_between_steps_blocks_next_ai_write(self):
        self.ok("connect", device="dc")
        epoch = self.ok("set_mode", mode="ai")["control_epoch"]
        token = self.m.execute("acquire", {"devices": ["dc"], "owner": "ai-run"}, actor="ai", control_epoch=epoch)["result"]["token"]
        entered, release = threading.Event(), threading.Event()
        backend = self.m._entries["dc"].backend
        write = backend.write
        def blocking(key, value):
            entered.set()
            release.wait(5)
            return write(key, value)
        backend.write = blocking
        result = []
        worker = threading.Thread(target=lambda: result.append(self.configure({"ch1.voltage": 2, "ch2.voltage": 3}, token, actor="ai", control_epoch=epoch)))
        worker.start()
        self.assertTrue(entered.wait(3))
        self.ok("set_mode", mode="human")
        release.set()
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(backend.writes, [("ch1.voltage", 2)])
        self.ok("stop", device="dc")
        self.ok("reclaim", device="dc")
        self.assertEqual(self.m.execute("acquire", {"devices": ["dc"], "owner": "late"}, actor="ai", control_epoch=epoch)["status"], "failed")

    def test_busy_device_rejects_reservation_and_other_devices_progress(self):
        self.ok("connect", device="dc")
        entered, release = threading.Event(), threading.Event()
        read = self.m._entries["dc"].backend.read
        def blocking(key):
            entered.set()
            release.wait(5)
            return read(key)
        self.m._entries["dc"].backend.read = blocking
        worker = threading.Thread(target=lambda: self.m.execute("read", {"device": "dc"}))
        worker.start()
        self.assertTrue(entered.wait(3))
        self.assertEqual(self.m.execute("acquire", {"devices": ["dc"], "owner": "new"})["error"]["code"], "busy")
        self.ok("connect", device="rf")
        release.set()
        worker.join(5)
        self.assertFalse(worker.is_alive())

    def test_waveform_upload_and_synthetic_acquisition(self):
        token = self.prepare("awg")
        result = self.ok("invoke", device="awg", action="upload", arguments={"samples": [0, 1, 0, -1], "sample_rate_hz": 1e6}, token=token)
        self.assertEqual(result["result"]["samples"], 4)
        token = self.prepare("daq")
        arguments = {"device": "daq", "action": "acquire", "arguments": {"count": 64, "sample_rate_hz": 1000}, "token": token}
        first = self.ok("invoke", **arguments)["result"]
        self.assertTrue(first["synthetic"])
        self.assertEqual(first, self.ok("invoke", **arguments)["result"])

    def test_read_allowed_while_locked_and_ai_cannot_claim_human(self):
        self.ok("connect", device="dc")
        self.ok("set_mode", mode="locked")
        self.assertEqual(self.m.execute("read", {"device": "dc"}, actor="ai")["status"], "completed")
        self.assertEqual(self.m.execute("set_mode", {"mode": "ai"}, actor="ai")["error"]["code"], "write_denied")
        self.ok("stop", device="dc")

    def test_event_cursor_and_restart_reset(self):
        start = self.m.snapshot()
        self.ok("connect", device="dc")
        changes = self.m.changes(start["cursor"], limit=1, stream_id=start["stream_id"])
        self.assertTrue(changes["has_more"])
        next_page = self.m.changes(changes["cursor"])
        self.assertGreater(next_page["events"][0]["seq"], changes["cursor"])
        self.m.close()
        self.m = DeviceManager(self.path, virtual_driver_loader())
        self.assertTrue(self.m.changes(stream_id=start["stream_id"])["reset_required"])

    def test_bad_driver_capability_claim_rejected_at_registration(self):
        spec = instrument_specs()[2].to_dict()
        spec.update(id="invalid-awg", endpoint={"transport": "sim", "name": "invalid"})
        spec["actions"]["upload"]["mutates"] = False
        result = self.m.execute("register", {"spec": spec})
        self.assertEqual(result["error"]["code"], "invalid_schema")
        self.assertNotIn("invalid-awg", self.m._entries)

    def test_shutdown_waits_for_accepted_operation_receipt(self):
        token = self.prepare()
        entered, release = threading.Event(), threading.Event()
        original = self.m._entries["dc"].backend.write
        def blocked(name, value):
            entered.set()
            release.wait(5)
            return original(name, value)
        self.m._entries["dc"].backend.write = blocked
        results = []
        worker = threading.Thread(target=lambda: results.append(self.configure({"ch1.voltage": 2}, token, request_id="closing-write")))
        worker.start()
        self.assertTrue(entered.wait(3))
        closer = threading.Thread(target=self.m.close)
        closer.start()
        self.assertTrue(closer.is_alive())
        release.set()
        worker.join(5)
        closer.join(5)
        self.assertFalse(worker.is_alive())
        self.assertFalse(closer.is_alive())
        self.m = DeviceManager(self.path, virtual_driver_loader())
        self.assertEqual(self.m.operation("closing-write")["status"], "completed")
        self.assertEqual(self.m.snapshot("dc")["connection"], "disconnected")

    def test_two_same_device_calls_do_not_overlap(self):
        self.ok("connect", device="dc")
        entered, release, second_entered = threading.Event(), threading.Event(), threading.Event()
        original = self.m._entries["dc"].backend.read
        calls = []
        def read(name):
            calls.append(name)
            if len(calls) == 1:
                entered.set()
                release.wait(5)
            else:
                second_entered.set()
            return original(name)
        self.m._entries["dc"].backend.read = read
        first = threading.Thread(target=lambda: self.m.execute("read", {"device": "dc", "parameters": ["ch1.voltage"]}))
        second = threading.Thread(target=lambda: self.m.execute("read", {"device": "dc", "parameters": ["ch2.voltage"]}))
        first.start()
        self.assertTrue(entered.wait(3))
        second.start()
        self.assertFalse(second_entered.wait(0.05))
        release.set()
        first.join(5)
        second.join(5)
        self.assertTrue(second_entered.is_set())


if __name__ == "__main__":
    unittest.main()
