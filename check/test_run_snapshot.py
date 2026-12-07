"""Acceptance checks for frozen run configuration and append-only run history."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ctrl.device_manager import DeviceClient, DeviceManager, DeviceSpec, Parameter
from ctrl.device_manager.model import DeviceError
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import virtual_drivers
from ctrl.run_snapshot import RunSnapshots, SnapshotError, object_entry, prepare


def device(uid, *, parameters=None, channels=None, resources=None):
    return {"id": uid, "driver": {"entry": "virtual", "version": "1"},
            "endpoint": {"transport": "sim", "name": uid}, "simulated": True,
            "parameters": parameters or {}, "channels": channels or {}, "resources": resources or []}


def spec():
    return {
        "devices": [device("vsg", parameters={"carrier": {"kind": "number", "unit": "MHz", "range": [0, 50]}})],
        "parameters": [{"path": "vsg.carrier", "device": "vsg", "target": 16.75, "unit": "MHz"}],
        "environment": {"core": "0.4.2", "modules": {"orchestration": "1.1"}, "machine": "virtual-lab"},
        "stop": {"intent": "keep", "on_abort": "sink"},
        "expect": {"artifacts": [], "terminal_state": "completed"},
    }


def timing(device_id="daq"):
    return {"device": device_id, "clock": "internal", "resolution_ns": 10, "span_ns": 100,
            "channels": [{"id": "line", "initial": 0, "intervals": [{"start_ns": 20, "end_ns": 40}]}]}


def timed():
    configuration = spec()
    configuration["devices"].append(device("daq", channels={"line": {"kind": "digital_output"}}))
    configuration["timing"] = [timing()]
    return configuration


TASK_SOURCE = '''
raise RuntimeError("snapshot preparation must never run task source")
TASK = {
    "schema_version": 1, "id": "pulse", "version": "2", "name": "Pulse",
    "kind": "AWG", "parameters": [
        {"key": "width", "label": "Width", "unit": "us", "type": "number", "default": 5}
    ],
}
def build(parameters, profile):
    return {}
'''


def waveform_spec():
    configuration = spec()
    source, source_entry = object_entry(TASK_SOURCE, encoding="utf-8")
    calibration, calibration_entry = object_entry({"id": "awg-flat", "version": "2"})
    samples, sample_entry = object_entry([0, 0.3, -0.5])
    configuration["objects"] = {source: source_entry, calibration: calibration_entry, samples: sample_entry}
    configuration["devices"].append(device("awg", channels={
        "ch1": {"kind": "waveform_output", "unit": "V", "range": [-1, 1]}}))
    configuration["tasks"] = [{"id": "pulse", "device": "awg", "slots": ["ch1"],
                               "public": {"width": 5}, "source_sha256": source, "calibration": calibration}]
    configuration["compiled"] = [{"device": "awg", "channel": "ch1", "samples": samples, "sample_rate_hz": 2000}]
    return configuration


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "data/device_manager"
        root.mkdir(parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.service = RunSnapshots(self.path)
        self.addCleanup(self.service.close)

    def reject(self, draft, code, path):
        result = self.service.preview(draft)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["diagnostics"][0]["code"], code, result)
        self.assertIn(path, result["diagnostics"][0]["path"])
        with self.assertRaises(SnapshotError):
            self.service.commit(draft, "invalid")
        self.assertEqual(self.service.list()["items"], [])

    def test_same_normalized_content_has_one_identity_and_multiple_publications(self):
        original = timed()
        alternate = dict(reversed(list(deepcopy(original).items())))
        alternate["parameters"][0].update(unit="Hz", target="1.675e7")
        alternate["timing"][0].update(resolution_ns=10.0, span_ns={"value": "0.100", "unit": "µs"})
        alternate["timing"][0]["channels"][0]["initial"] = "-0.0"
        alternate["presentation"] = {"layout": [70, 30], "color": "#123456", "selected": "vsg"}
        preview = self.service.preview(original)
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(preview["hash"], self.service.preview(alternate)["hash"])
        self.assertEqual(self.service.list()["items"], [])
        changed = deepcopy(original)
        changed["timing"][0]["channels"][0]["intervals"][0]["end_ns"] = 50
        other_driver = deepcopy(original)
        other_driver["devices"][0]["driver"]["version"] = "2"
        self.assertNotEqual(self.service.preview(other_driver)["hash"], preview["hash"])
        with self.assertRaises(SnapshotError) as exc:
            self.service.commit(changed, "stale preview", expected_hash=preview["hash"])
        self.assertEqual(exc.exception.code, "snapshot_conflict")
        self.assertEqual(self.service.list()["items"], [])
        first = self.service.commit(original, "first selection", author_id="alice")
        second = self.service.commit(alternate, "second selection", author_id="lab-program", actor="program")
        self.assertEqual(first, second)
        self.assertEqual(first["snapshot_id"], preview["hash"])
        self.assertEqual(self.service.get(first["snapshot_id"])["author"]["id"], "alice")
        matches = self.service.list({"device": "daq", "author": "lab-program", "kind": "batch"})
        self.assertEqual([row["hash"] for row in matches["items"]], [first["hash"]])
        self.assertEqual(self.service.diff(first["hash"], second["hash"])["slots"], {})

    def test_assets_are_checked_frozen_and_detached_from_working_files(self):
        draft = waveform_spec()
        source = self.path / "pulse.py"
        source.write_text(TASK_SOURCE, encoding="utf-8")
        missing = deepcopy(draft)
        del missing["objects"][missing["tasks"][0]["source_sha256"]]
        self.reject(missing, "missing_asset", "tasks[0].source_sha256")
        corrupt = deepcopy(draft)
        corrupt["objects"][draft["tasks"][0]["source_sha256"]]["data"] = "changed"
        self.reject(corrupt, "asset_digest_mismatch", "objects[")

        receipt = self.service.commit(draft, "pin source and waveform")
        with RunSnapshots(self.path) as reopened:
            uid = receipt["hash"]
            source_ref = draft["tasks"][0]["source_sha256"]
            source.write_text("unrelated new working copy", encoding="utf-8")
            draft["objects"][source_ref]["data"] = "also changed in the request"
            actual = reopened.get(uid)
            actual["objects"][source_ref]["data"] = "returned data is detached"
            self.assertEqual(reopened.get(uid)["objects"][source_ref]["data"], TASK_SOURCE)
            program = next(item for item in actual["compiled"] if item["kind"] == "waveform")
            self.assertEqual(actual["objects"][program["samples"]]["data"], ["0", "0.3", "-0.5"])

    def test_validator_reports_paths_for_missing_references_ranges_quantization_and_conflicts(self):
        absent = spec()
        absent["parameters"][0]["device"] = "missing"
        self.reject(absent, "missing_device", "parameters[0].device")

        bad_axis = spec()
        bad_axis["plan"] = {"axes": [{"path": "vsg.unknown", "values": [1]}]}
        self.reject(bad_axis, "dangling_reference", "plan.axes[0].path")

        high = spec()
        high["parameters"][0]["target"] = 51
        self.reject(high, "out_of_range", "parameters[0].target")

        drift = timed()
        drift["timing"][0]["channels"][0]["intervals"][0]["end_ns"] = 25
        self.reject(drift, "off_grid", "intervals[0].end_ns")

        overlap = timed()
        overlap["timing"][0]["channels"][0]["intervals"].append({"start_ns": 30, "end_ns": 60})
        self.reject(overlap, "resource_conflict", "intervals[1]")

        resource = timed()
        for dev in resource["devices"]:
            dev["resources"] = [{"kind": "chassis", "id": "slot-bank", "slot": 2}]
        self.reject(resource, "resource_conflict", "devices[daq].resources")

        live = spec()
        live["devices"][0]["settings"] = {"calibration_file": "settings.json"}
        self.reject(live, "invalid_reference", "settings.calibration_file")

        nonfinite = spec()
        nonfinite["parameters"][0]["target"] = float("nan")
        self.reject(nonfinite, "invalid_number", "parameters[0].target")

    def test_trigger_graph_rejects_cycles_and_known_inactive_sources(self):
        cyclic = timed()
        cyclic["devices"].append(device("dg", channels={"line": {"kind": "digital_output"}}))
        cyclic["timing"].append(timing("dg"))
        cyclic["timing"][0]["triggers"] = [{"source": "dg.line", "target": "daq.start"}]
        cyclic["timing"][1]["triggers"] = [{"source": "daq.line", "target": "dg.start"}]
        self.reject(cyclic, "unreachable_trigger", ".triggers[0].source")

        silent = deepcopy(cyclic)
        silent["timing"][0]["channels"][0].pop("intervals")
        silent["timing"][0]["triggers"].clear()
        self.reject(silent, "unreachable_trigger", "timing[1].triggers[0].source")

    def test_external_promises_and_frozen_outputs_are_explicit(self):
        draft = timed()
        draft["externals"] = [{"id": "detector", "protocol": {"kind": "tcp", "address": "detector"},
                               "declares": ["ready", "edge"], "timeout_ns": 1_000,
                               "on_timeout": "abort"}]
        draft["plan"] = {"gate": ["detector"]}
        draft["timing"][0]["triggers"] = [{"source": "detector.edge", "target": "daq.start"}]
        point = self.service.commit(draft, "external trigger")
        frozen = self.service.get(point["hash"])
        self.assertEqual({x["what"] for x in frozen["uncontrolled"]}, {"detector/ready", "detector/edge"})
        self.assertEqual(frozen["externals"][0]["timeout_ns"], 1000)
        self.assertEqual(frozen["timing"][0]["triggers"][0]["source"], "detector/edge")
        self.assertEqual(frozen["compiled"][1]["edges"], [[20, 1], [40, 0]])

    def test_analog_quantization_and_ramp_program(self):
        draft = timed()
        draft["devices"][1]["channels"].update(ao={"kind": "analog_output", "unit": "V",
                                                    "range": [-10, 10], "resolution": 0.1, "ramp": True})
        analog = {"id": "ao", "intervals": [{"start_ns": 0, "end_ns": 10, "value": "0.15"}]}
        draft["timing"][0]["channels"].append(analog)
        self.reject(draft, "off_grid", "channels[1].intervals[0].value")
        analog["intervals"][0].update(end_ns=40, value="0.4", mode="ramp")
        frozen = prepare(draft).snapshot.value()
        self.assertEqual(frozen["timing"][0]["channels"][1]["analog_resolution"], "0.1")
        self.assertEqual(frozen["compiled"][-1]["ramps"], [{"start_ns": 0, "end_ns": 40, "from": "0", "to": "0.4"}])

    def test_expression_mismatch_preserves_display_and_uses_frozen_expansion(self):
        draft = spec()
        draft["parameters"][0].update(expression="base + detuning", expanded=17.25, bindings={"base": 16, "detuning": 1})
        view = self.service.compiled(spec=draft)
        row = view["compiled"][0]["parameters"][0]
        self.assertEqual(row["value"], "17.25")
        self.assertEqual(view["diagnostics"][0]["code"], "formula_expansion")
        frozen = self.service.commit(draft, "formula result is authoritative")
        parameter = self.service.get(frozen["hash"])["parameters"][0]
        self.assertEqual((parameter["expression"], parameter["expanded"]), ("base + detuning", "17250000"))

    def test_500_points_are_compact_and_rerun_from_frozen_assets_after_restart(self):
        draft = waveform_spec()
        draft["plan"] = {"axes": [{"path": "vsg.carrier", "values": [i / 10 for i in range(500)]}],
                         "repeat_per_point": 2}
        batch = self.service.commit(draft, "batch")
        self.assertEqual(len(batch["points"]), 500)
        self.assertEqual(len(self.service.list({"kind": "batch"})["items"]), 1)
        count, offset = 0, 0
        while offset is not None:
            page = self.service.list({"kind": "point"}, limit=150, offset=offset)
            count += len(page["items"])
            offset = page["next_offset"]
        self.assertEqual(count, 500)
        uid = batch["points"][499]["snapshot_id"]
        point = self.service.derive(batch["hash"], {"vsg.carrier": 49.9})
        self.assertEqual(point["snapshot_id"], uid)
        self.assertEqual(point["parent"], batch["hash"])
        self.assertNotIn("objects", point)
        self.assertNotIn("devices", point)
        self.assertEqual(point["overrides"], {"vsg/carrier": "49900000"})
        draft["devices"].clear()
        draft["objects"].clear()
        with RunSnapshots(self.path) as reopened:
            effective = reopened.get(uid)
            self.assertEqual(effective["compiled"][0]["parameters"][0]["value"], "49.9")
            self.assertEqual(effective["expect"]["points"], 1)
            self.assertTrue(effective["objects"])
            rerun = reopened.submit("rerun one point", snapshot_id=uid, request_id="point-rerun")
            self.assertEqual(rerun["points"], [batch["points"][499]])
            self.assertEqual(reopened.store.status(rerun["run_id"])["snapshot_id"], uid)

    def test_runs_are_atomic_idempotent_and_finish_only_with_required_results(self):
        draft = spec()
        draft["expect"]["artifacts"] = ["counts.csv"]
        with patch.object(self.service.store, "_event", side_effect=OSError("injected SQL failure")):
            with self.assertRaises(OSError):
                self.service.submit("test", request_id="run-1", spec=draft)
        self.assertEqual(self.service.list()["items"], [])
        with RunSnapshots(self.path) as other, ThreadPoolExecutor(max_workers=2) as workers:
            submissions = [workers.submit(service.submit, "test", request_id="run-1", spec=draft)
                           for service in (other, self.service)]
            first, second = [item.result(timeout=10) for item in submissions]
        self.assertEqual(first, second)
        uid = first["run_id"]
        store = self.service.store
        self.assertEqual([item["kind"] for item in store.events(uid)["events"]], ["accepted"])
        with self.assertRaises(SnapshotError) as exc:
            self.service.submit("different", request_id="run-1", spec=draft)
        self.assertEqual(exc.exception.code, "request_conflict")
        with self.assertRaises(SnapshotError):
            store.finish(uid, "completed", {})
        store.append(uid, "phase", {"state": "running"})
        self.assertEqual(store.status(uid)["state"], "running")
        store.append(uid, "point_completed", {"point_id": "p1", "repetition": 1})
        with self.assertRaises(SnapshotError):
            store.finish(uid, "completed", {})
        store.put_artifact(uid, "counts.csv", b"count\n3\n", media_type="text/csv")
        with self.assertRaises(SnapshotError) as exc:
            store.put_artifact(uid, "counts.csv", b"different")
        self.assertEqual(exc.exception.code, "artifact_conflict")
        store.finish(uid, "completed", {"evidence": "acquired"})
        with RunSnapshots(self.path) as reopened:
            self.assertEqual(reopened.store.status(uid)["state"], "completed")
            self.assertEqual(reopened.store.artifact(uid, "counts.csv"), b"count\n3\n")
            self.assertEqual(reopened.get(first["hash"])["expect"]["artifacts"], ["counts.csv"])


class RegistrySnapshotTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "data/device_manager"
        root.mkdir(parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.manager = DeviceManager(self.path / "devices.sqlite3", virtual_drivers(),
                                     registry_file=self.path / "registry.json")
        self.addCleanup(self.manager.close)
        self.service = RunSnapshots(self.path / "runs", self.manager)
        self.addCleanup(self.service.close)
        self.command("register", spec=DeviceSpec(
            "vsg", "VSG", "virtual", "sim://vsg",
            parameters={"carrier": Parameter("Carrier", unit="MHz", minimum=0, maximum=50)},
            settings={"initial": {"carrier": 16.75}},
        ).to_dict())
        self.command("register", spec=DeviceSpec(
            "daq", "DAQ", "virtual", "sim://daq",
            channels={"line": {"kind": "digital_output", "number": 0}},
            settings={"timing": {"role": "grid", "span_ns": 100, "resolution_ns": 10}},
        ).to_dict())
        self.draft = timed()
        self.draft["devices"] = ["vsg", "daq"]
        self.draft["plan"] = {"axes": [{"path": "vsg/carrier", "values": [10, 20]}], "repeat_per_point": 2}

    def command(self, command, **arguments):
        receipt = self.manager.execute(command, arguments)
        self.assertEqual(receipt["status"], "completed", receipt)
        return receipt["result"]

    def test_live_readback_and_dirty_registry_file_do_not_change_the_snapshot(self):
        preview = self.service.preview(self.draft)
        self.assertTrue(preview["ok"], preview)
        original_hash = preview["hash"]
        self.command("connect", device="vsg")
        self.command("read", device="vsg", parameters=["carrier"])
        self.assertIsNotNone(self.manager.snapshot("vsg")["values"]["carrier"]["observed"])
        self.assertEqual(self.service.preview(self.draft)["hash"], original_hash)
        self.command("disconnect", device="vsg")
        self.path.joinpath("registry.json").write_text("unsubmitted local draft", encoding="utf-8")
        self.assertEqual(self.service.preview(self.draft)["hash"], original_hash)
        first = self.service.submit("freeze one revision", request_id="registry-1", spec=self.draft,
                                    expected_registry_revision=preview["registry_revision"], expected_hash=original_hash)
        self.command("update", device="vsg", changes={"endpoint": {"transport": "sim", "name": "address-b"}},
                     expected_revision=self.manager.snapshot("vsg")["revision"], reason="new physical endpoint")
        with self.assertRaises(SnapshotError) as raised:
            self.service.commit(self.draft, "old preview", expected_registry_revision=preview["registry_revision"])
        self.assertEqual(raised.exception.code, "registry_conflict")
        new_preview = self.service.preview(self.draft)
        second = self.service.commit(self.draft, "freeze second address",
                                     expected_registry_revision=new_preview["registry_revision"])
        diff = self.service.diff(first["hash"], second["hash"])["slots"]
        self.assertTrue(any(item["path"] == "devices.definitions.vsg.endpoint.name" for item in diff["devices"]))
        snapshot = self.service.get(first["hash"])
        self.assertEqual(snapshot["compiled"][-1]["edges"], [[20, 1], [40, 0]])
        vsg = next(row for row in snapshot["devices"] if row["id"] == "vsg")
        self.assertEqual(snapshot["objects"][vsg["revision"]]["data"]["endpoint"]["name"], "vsg")
        self.assertEqual(first, self.service.submit("freeze one revision", request_id="registry-1", spec=self.draft,
                                                    expected_registry_revision=preview["registry_revision"],
                                                    expected_hash=original_hash))

    def test_live_registry_is_rechecked_at_publication_and_ai_uses_existing_write_epoch(self):
        revision = self.service.preview(self.draft)["registry_revision"]
        prepare_snapshot = self.service._prepare

        def change_after_compile(*args):
            prepared = prepare_snapshot(*args)
            self.command("update", device="vsg", changes={"label": "Changed"},
                         expected_revision=self.manager.snapshot("vsg")["revision"], reason="concurrent edit")
            return prepared

        with patch.object(self.service, "_prepare", side_effect=change_after_compile):
            with self.assertRaises(DeviceError) as stale:
                self.service.commit(self.draft, "snapshot of changed registry", expected_registry_revision=revision)
        self.assertEqual(stale.exception.code, "registry_conflict")
        self.assertEqual(self.service.list()["items"], [])
        revision = self.service.preview(self.draft)["registry_revision"]
        with self.assertRaises(DeviceError) as denied:
            self.service.commit(self.draft, "ai", actor="ai", expected_registry_revision=revision)
        self.assertEqual(denied.exception.code, "write_denied")
        epoch = self.command("set_mode", mode="ai")["control_epoch"]
        with self.assertRaises(DeviceError) as denied:
            self.service.commit(self.draft, "ai", actor="ai", expected_registry_revision=revision, control_epoch="old")
        self.assertEqual(denied.exception.code, "stale_control")
        accepted = self.service.commit(self.draft, "ai", actor="ai", expected_registry_revision=revision, control_epoch=epoch)
        self.assertEqual(self.service.get(accepted["hash"])["author"]["kind"], "ai")


class SnapshotRPCTests(unittest.TestCase):
    def test_versioned_snapshot_reads_and_idempotent_submission_over_loopback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with DeviceManager(root / "device.sqlite3", virtual_drivers()) as manager, RunSnapshots(root / "runs", manager) as runs:
                declared = DeviceSpec("vsg", "VSG", "virtual", "sim://vsg",
                                      parameters={"carrier": Parameter("Carrier", unit="MHz")},
                                      settings={"initial": {"carrier": 16.75}})
                self.assertEqual(manager.execute("register", {"spec": declared.to_dict()})["status"], "completed")
                service = DeviceService(manager, run_snapshots=runs).start()
                try:
                    human = DeviceClient(service.url, service.tokens["human"])
                    ai = DeviceClient(service.url, service.tokens["ai"])
                    payload = spec()
                    payload["devices"] = ["vsg"]
                    preview = ai.call("snapshot.preview", spec=payload)
                    self.assertTrue(preview["ok"], preview)
                    params = {"spec": payload, "reason": "loopback", "request_id": "rpc-run",
                              "expected_registry_revision": preview["registry_revision"]}
                    with self.assertRaises(DeviceError) as denied:
                        ai.call("experiment.submit", **params)
                    self.assertEqual(denied.exception.code, "write_denied")
                    run = human.call("experiment.submit", **params)
                    self.assertEqual(human.call("experiment.submit", **params), run)
                    self.assertEqual(ai.call("experiment.status", run_id=run["run_id"])["snapshot_id"], preview["hash"])
                    frozen = ai.call("snapshot.get", id=run["snapshot_id"], slots=["parameters"])
                    self.assertEqual(frozen["parameters"][0]["target"], "16750000")
                    self.assertNotIn("objects", frozen)
                finally:
                    service.close()


if __name__ == "__main__":
    unittest.main()
