"""Device registry acceptance from authoring and identity to the canvas."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ctrl.device_manager import DeviceManager, DeviceSpec
from ctrl.device_manager.addressing import normalize_endpoint, transport_catalog
from ctrl.device_manager.catalog import REGISTRY_VERSION, editable_spec
from ctrl.device_manager.model import DeviceError
from ctrl.device_manager.sim import virtual_driver_loader, virtual_identity


from ctrl.device_manager.model import Parameter

DEFAULT_PARAMETERS = {"level": Parameter(label="电平")}


def virtual_spec(uid, address=None, **kwargs):
    """A simple device needs at least one parameter; tests may override that."""
    kwargs.setdefault("parameters", DEFAULT_PARAMETERS)
    return DeviceSpec(uid, uid, "ctrl/device_manager/sim.py", endpoint={"transport": "sim", "name": address or uid}, **kwargs)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "data/runtime"
        root.mkdir(parents=True, exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.file = self.path / "registry.json"
        self.manager = self.open_manager()

    def open_manager(self, drivers=None):
        manager = DeviceManager(self.path / "devices.sqlite3", drivers or virtual_driver_loader(), registry_file=self.file)
        self.addCleanup(manager.close)
        return manager

    def execute(self, command, **args):
        return self.manager.execute(command, args)

    def success(self, command, **args):
        receipt = self.execute(command, **args)
        self.assertEqual(receipt["status"], "completed", receipt)
        return receipt["result"]

    def register(self, spec):
        return self.success("register", spec=editable_spec(spec))

    def fails(self, code, command, **args):
        receipt = self.execute(command, **args)
        self.assertEqual(receipt.get("error", {}).get("code"), code, receipt)

    def test_structured_transports_and_noncommand_card(self):
        inputs = {
            "vxi11": {"host": "Example.test"}, "hislip": {"host": "192.0.2.2"},
            "tcp_socket": {"host": "2001:db8::2", "port": 10013},
            "usb_tmc": {"vendor_id": 1234, "product_id": 5678, "serial": "A1234"},
            "usb_serial": {"port": "com3"}, "rs232": {"port": "COM4"},
            "rs485": {"port": "COM5", "station": 4}, "gpib": {"board": 0, "primary": 12},
            "ni_daq": {"device": "Dev1"}, "gpib_board": {"board": 1},
            "gateway": {"gateway": "multiplexer", "channel": "B"}, "none": {},
        }
        catalog = transport_catalog()
        for kind, fields in inputs.items():
            with self.subTest(kind=kind):
                self.assertEqual(normalize_endpoint({"transport": kind, **fields})["transport"], kind)
                self.assertTrue({"enumeration", "identity", "address_stability"}.issubset(catalog[kind]))
        with self.assertRaises(DeviceError):
            normalize_endpoint({"transport": "gpib", "board": 0, "primary": 31})
        station = DeviceSpec("viewer", "Detector", "", endpoint={"transport": "none"}, status_source="detector")
        card = self.register(station)["card"]
        self.assertEqual(set(card), {"version", "identity", "description", "state", "commands"})
        self.assertEqual(card["identity"]["evidence"]["kind"], "manual")
        self.assertEqual(card["identity"]["address_label"], "无命令通道")
        self.assertEqual(card["state"]["external_status"], {"source": "detector", "state": "unknown"})
        self.assertEqual(card["commands"], {})
        self.fails("no_command_channel", "connect", device="viewer")
        blank = self.register(DeviceSpec("blank", "未填", "ctrl/device_manager/sim.py"))["card"]
        self.assertEqual(blank["state"]["availability"], "unconfigured")
        self.fails("endpoint_unconfigured", "connect", device="blank")

    def test_external_status_source_does_not_require_a_connection(self):
        drivers = virtual_driver_loader()
        drivers.register_status_source("camera-status", lambda spec: "running")
        self.manager.close()
        self.manager = self.open_manager(drivers)
        observer = DeviceSpec("camera", "相机", "", endpoint={"transport": "none"}, status_source="camera-status")
        self.register(observer)
        before = self.manager.snapshot("camera")["card"]
        self.assertTrue(before["commands"]["read_status"]["available"])
        self.assertNotIn("connect", before["commands"])
        observed = self.success("read_status", device="camera")["card"]["state"]
        self.assertEqual(observed["external_status"]["state"], "running")
        self.assertEqual(observed["external_status"]["source"], "camera-status")
        self.assertIsNone(observed["session_id"])
        self.manager.close()
        self.manager = self.open_manager(drivers)
        self.assertTrue(self.manager.snapshot("camera")["card"]["state"]["external_status"]["stale"])

    def test_registry_edit_preview_conflict_and_durable_atomic_publish(self):
        self.register(virtual_spec("a", category="时序设备"))
        draft = json.loads(self.file.read_text(encoding="utf-8"))
        revision = draft["registry_revision"]
        draft["devices"][0]["endpoint"]["name"] = "b"
        self.file.write_text(json.dumps(draft), encoding="utf-8")
        self.assertEqual(self.manager.snapshot("a")["spec"]["endpoint"]["name"], "a")
        preview = self.manager.registry_preview()
        self.assertEqual(preview["changed"], ["a"])
        draft["devices"][0]["label"] = "新名称"
        self.file.write_text(json.dumps(draft), encoding="utf-8")
        self.fails("registry_file_conflict", "registry_apply_file", reason="改址",
                  expected_digest=preview["file_digest"])
        result = self.success("registry_apply_file", reason="人工核对换线后的地址",
                              expected_digest=self.manager.registry_preview()["file_digest"])
        self.assertEqual(result["registry_revision"], revision + 1)
        bound = next(event for event in self.manager.changes()["events"] if event["kind"] == "registry_applied")
        self.assertEqual(bound["actor"], "human")
        self.assertEqual(bound["bindings"][0]["before"]["endpoint"]["name"], "a")
        self.assertEqual(bound["bindings"][0]["after"]["endpoint"]["name"], "b")
        self.assertEqual(bound["bindings"][0]["evidence"]["kind"], "manual")
        self.assertEqual(bound["reason"], "人工核对换线后的地址")
        self.assertTrue(bound["at"])
        self.assertEqual(result["registry_file"]["state"], "synced")
        self.manager.close()
        self.manager = self.open_manager()
        self.assertEqual(self.manager.snapshot("a")["spec"]["endpoint"]["name"], "b")
        self.fails("registry_conflict", "registry_apply", document=draft, reason="旧文件")

    def test_gui_update_waits_for_pending_file_edit_and_restart_reads_file(self):
        registered = self.register(virtual_spec("device"))
        document = json.loads(self.file.read_text(encoding="utf-8"))
        document["devices"][0]["label"] = "手工修改"
        local = json.dumps(document, ensure_ascii=False).encode()
        self.file.write_bytes(local)
        self.fails("registry_file_conflict", "update", device="device", changes={"category": "延时"},
                   expected_revision=registered["revision"])
        self.assertEqual(self.manager.snapshot("device")["card"]["identity"]["label"], "device")
        self.assertEqual(self.file.read_bytes(), local)
        self.manager.close()
        self.manager = self.open_manager()
        self.assertEqual(self.manager.snapshot("device")["card"]["identity"]["label"], "手工修改")

    def test_identity_is_checked_on_each_new_session(self):
        self.register(virtual_spec("awg", identity=virtual_identity("awg")))
        connected = self.success("connect", device="awg")
        session = connected["card"]["state"]["session_id"]
        self.assertTrue(session)
        self.assertEqual(connected["card"]["state"]["identity_status"], "verified")
        self.success("disconnect", device="awg")
        disconnected = self.manager.snapshot("awg")
        self.assertIsNone(disconnected["card"]["state"]["session_id"])
        self.assertTrue(disconnected["card"]["state"]["observed_identity"]["stale"])
        self.success("update", device="awg", changes={"endpoint": {"transport": "sim", "name": "other"}},
                     expected_revision=disconnected["revision"], reason="换端点")
        self.fails("identity_mismatch", "connect", device="awg")
        snapshot = self.manager.snapshot("awg")
        self.assertEqual(snapshot["card"]["state"]["availability"], "identity_mismatch")
        self.assertIsNone(snapshot["card"]["state"]["session_id"])
        self.fails("not_connected", "acquire", devices=["awg"], owner="run_1")
        self.success("update", device="awg", changes={"endpoint": {"transport": "sim", "name": "awg"}},
                     expected_revision=snapshot["revision"], reason="纠正端点")
        self.assertNotEqual(self.success("connect", device="awg")["session_id"], session)

    def test_candidate_authority_conflict_and_replay(self):
        self.register(virtual_spec("dc", identity=virtual_identity("dc")))
        current = self.manager.snapshot()["registry_revision"]
        proposed = self.manager.execute("propose_candidate", {
            "endpoint": {"transport": "sim", "name": "manual"}, "reason": "AI 提议"}, actor="ai")
        self.assertEqual(proposed["status"], "completed")
        self.assertEqual(self.manager.snapshot()["registry_revision"], current)
        listed = self.success("discover", transport="sim")["candidates"]
        occupied, free = listed
        self.assertEqual(occupied["blocker"]["code"], "address_in_use")
        self.assertEqual(self.manager.candidates(device="dc")[2]["blocker"]["code"], "identity_mismatch")
        args = {"candidate_id": free["candidate"]["id"], "expected_registry_revision": current,
                "reason": "已确认",
                "spec": {"id": "spare", "label": "备用", "driver": "ctrl/device_manager/sim.py",
                         "parameters": {"level": {"label": "电平", "kind": "number"}}}}
        ai = self.manager.execute("claim_candidate", args, actor="ai")
        self.assertEqual(ai["error"]["code"], "human_confirmation_required")
        control = self.success("set_mode", mode="shared")["control_epoch"]
        attempt = self.manager.execute("register", {"spec": editable_spec(virtual_spec("auto", "spare-awg"))},
                                       actor="ai", control_epoch=control)
        self.assertEqual(attempt["error"]["code"], "human_confirmation_required")
        occupied_args = dict(args, candidate_id=occupied["candidate"]["id"])
        self.fails("address_in_use", "claim_candidate", **occupied_args)
        first = self.manager.execute("claim_candidate", args, request_id="claim-once")
        second = self.manager.execute("claim_candidate", args, request_id="claim-once")
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "completed", first)
        self.assertEqual(self.manager.snapshot("spare")["spec"]["identity"], virtual_identity("spare-awg"))
        self.assertEqual(self.success("connect", device="spare")["card"]["state"]["identity_status"], "verified")
        self.manager.close()
        self.manager = self.open_manager()
        claimed = next(row for row in self.manager.candidates(include_resolved=True)
                       if row["candidate"]["id"] == args["candidate_id"])
        self.assertEqual(claimed["candidate"]["confirmed_by"], "human")

    def test_resource_group_is_exclusive_and_blocks_file_apply(self):
        a = virtual_spec("chan_a", resource_id="awg_chassis")
        b = virtual_spec("chan_b", resource_id="awg_chassis")
        self.register(a)
        self.register(b)
        self.success("connect", device=a.id)
        self.fails("resource_in_use", "connect", device=b.id)
        self.assertEqual(self.manager.snapshot(b.id)["card"]["state"]["resource_blocker"], a.id)
        lease = self.success("acquire", devices=[a.id], owner="experiment")["token"]
        draft = self.manager.registry()
        draft["devices"][1]["endpoint"]["name"] = "new-b"
        self.fails("resource_in_use", "registry_apply", document=draft, reason="实验中换线")
        self.success("release", devices=[a.id], token=lease)
        self.success("disconnect", device=a.id)
        self.success("registry_apply", document=draft, reason="结束后换线")
        self.success("connect", device=b.id)
        self.fails("resource_in_use", "connect", device=a.id)

    def test_failed_catalog_transaction_leaves_all_definitions_unchanged(self):
        self.register(virtual_spec("device"))
        draft = self.manager.registry()
        draft["devices"][0]["label"] = "拟改名"
        draft["devices"].append(editable_spec(virtual_spec("other")))
        original_commit = self.manager._store.commit

        def inject(rows, event, **extras):
            if event["kind"] == "registry_applied":
                raise OSError("injected registry persistence failure")
            return original_commit(rows, event, **extras)

        with patch.object(self.manager._store, "commit", side_effect=inject):
            self.fails("storage_fault", "registry_apply", document=draft, reason="故障场景")
        snapshot = self.manager.snapshot()
        self.assertEqual([row["spec"]["label"] for row in snapshot["devices"]], ["device"])
        self.assertEqual(snapshot["registry_revision"], draft["registry_revision"])
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["devices"][0]["label"], "device")


class ParameterWidgetTest(unittest.TestCase):
    def test_a_widget_hint_is_validated_and_empty_ones_are_not_written(self):
        shaped = DeviceSpec("plot", "图", "ctrl/device_manager/sim.py",
                            parameters={"colour": Parameter("颜色", kind="string", widget="color")},
                            endpoint={"transport": "sim", "name": "plot"})
        self.assertEqual(shaped.to_dict()["parameters"]["colour"]["widget"], "color")
        plain = DeviceSpec("plain", "普通", "ctrl/device_manager/sim.py",
                           parameters={"voltage": Parameter("电压")},
                           endpoint={"transport": "sim", "name": "plain"})
        self.assertNotIn("widget", plain.to_dict()["parameters"]["voltage"])
        with self.assertRaises(DeviceError):
            Parameter("坏", widget="colour")


class DeviceClassTest(unittest.TestCase):
    """The four device classes are filled in by a human and decide what must be declared."""

    def test_the_default_class_is_simple(self):
        self.assertEqual(virtual_spec("plain").kind, "simple")

    def test_a_timing_device_must_declare_its_timing(self):
        with self.assertRaises(DeviceError):
            virtual_spec("timing_like", kind="timing")

    def test_an_independent_device_has_no_command_channel(self):
        with self.assertRaises(DeviceError):
            virtual_spec("independent_like", kind="independent")

    def test_an_independent_device_with_no_endpoint_is_fine(self):
        spec = DeviceSpec("observer", "观察者", "", kind="independent",
                          endpoint={"transport": "none"}, status_source="observer")
        self.assertEqual(spec.kind, "independent")

    def test_describe_carries_the_class(self):
        from ctrl.device_manager.catalog import describe
        identity, _ = describe(virtual_spec("complex_one", kind="complex"))
        self.assertEqual(identity["kind"], "complex")

    def test_a_complex_device_must_declare_a_frontend_module_when_published(self):
        from ctrl.device_manager.catalog import validate_specs
        spec = virtual_spec("complex_one", kind="complex", parameters={})
        with self.assertRaises(DeviceError) as raised:
            validate_specs({"complex_one": spec}, strict=True)
        self.assertIn("frontend", str(raised.exception))
        declared = virtual_spec("complex_one", kind="complex", parameters={},
                                frontend="ctrl/frontends/waveform_awg.py")
        validate_specs({"complex_one": declared}, strict=True)
        self.assertEqual(declared.to_dict()["frontend"], "ctrl/frontends/waveform_awg.py")

    def test_a_complex_device_declares_no_plain_parameters(self):
        from ctrl.device_manager.catalog import validate_specs
        hardware = virtual_spec("complex_one", kind="complex",
                                frontend="ctrl/frontends/waveform_awg.py")
        with self.assertRaises(DeviceError) as raised:
            validate_specs({"complex_one": hardware}, strict=True)
        self.assertIn("普通参数", str(raised.exception))

    def test_settings_carry_only_timing(self):
        with self.assertRaises(DeviceError):
            virtual_spec("odd", settings={"gain": {"kind": "AWG"}})


if __name__ == "__main__":
    unittest.main()