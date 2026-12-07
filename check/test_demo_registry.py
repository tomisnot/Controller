"""Approved demo registry conversion and idempotent formal-service import."""
from copy import deepcopy
from pathlib import Path
import unittest

from ctrl.app.demo_registry import demo_document, ensure_demo_devices
from ctrl.device_manager.catalog import parse_registry

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/app/registry.json"


class FakeClient:
    def __init__(self, current, *, retired=()):
        self.current = deepcopy(current)
        self.retired = set(retired)
        self.calls = 0

    def call(self, op, **args):
        if op != "registry":
            raise AssertionError(op)
        return deepcopy(self.current)

    def snapshot(self):
        return {"devices": [{"card": {"identity": {"id": row["id"]},
                                  "state": {"connection": "disconnected"}}}
                             for row in self.current["devices"]]}

    def execute(self, command, arguments):
        if command != "registry_apply":
            raise AssertionError(command)
        self.calls += 1
        retired = self.retired.intersection(row["id"] for row in arguments["document"]["devices"])
        if retired:
            return {"status": "failed", "error": {"code": "retired_device_id",
                                                      "details": {"device": sorted(retired)[0]}}}
        self.current = deepcopy(arguments["document"])
        return {"status": "completed"}


class DemoRegistryTests(unittest.TestCase):
    def test_approved_registry_converts_to_strict_formal_schema(self):
        document = demo_document(SOURCE)
        revision, categories, specs = parse_registry(document)
        self.assertEqual(revision, 0)
        self.assertEqual(len(specs), 44)
        self.assertEqual(specs["camera"].endpoint, {"transport": "none"})
        self.assertFalse(any(p.writable for p in specs["camera"].parameters.values()))
        self.assertEqual(specs["daq"].settings["timing"]["span_ns"], 424_400_000.0)
        self.assertEqual(len(specs["daq"].channels), 32)
        self.assertEqual(specs["awg"].settings["block"], "ctrl.app.waveform_blocks:build_block")
        self.assertEqual(specs["vsg"].settings["waveform_profile"], "VSG")

    def test_import_merges_extras_and_is_idempotent(self):
        current = {"version": 2, "registry_revision": 7, "categories": ["未分类"],
                   "devices": [{"id": "extra", "label": "Extra", "driver": "virtual",
                                "endpoint": {"transport": "sim", "name": "extra"},
                                "parameters": {}, "settings": {"initial": {}}}]}
        client = FakeClient(current)
        imported = ensure_demo_devices(client, SOURCE)
        self.assertEqual(len(imported["devices"]), 45)
        self.assertEqual(imported["registry_revision"], 7)
        self.assertEqual(imported["devices"][-1]["id"], "extra")
        self.assertEqual(client.calls, 1)
        ensure_demo_devices(client, SOURCE)
        self.assertEqual(client.calls, 1)

    def test_import_preserves_edited_formal_device(self):
        demo = demo_document(SOURCE)
        edited = deepcopy(next(row for row in demo["devices"] if row["id"] == "awg"))
        edited["label"] = "用户修改后的 AWG"
        edited["settings"].pop("app_demo_source")
        current = {"version": 2, "registry_revision": 3, "categories": demo["categories"],
                   "devices": [edited]}
        imported = ensure_demo_devices(FakeClient(current), SOURCE)
        self.assertEqual(next(row for row in imported["devices"] if row["id"] == "awg")["label"],
                         "用户修改后的 AWG")

    def test_import_skips_retired_demo_ids(self):
        current = {"version": 2, "registry_revision": 0, "categories": [], "devices": []}
        imported = ensure_demo_devices(FakeClient(current, retired={"awg"}), SOURCE)
        self.assertEqual(len(imported["devices"]), 43)
        self.assertNotIn("awg", {row["id"] for row in imported["devices"]})


if __name__ == "__main__":
    unittest.main()
