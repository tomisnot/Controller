"""Run-record submission checks."""

import tempfile
from pathlib import Path
import unittest

from ctrl.run_snapshot import RunSnapshots, SnapshotError


def spec():
    return {"devices": {"dc": {"parameters": {"voltage": {"target": 1}}}},
            "stop": {"intent": "keep", "on_abort": "sink"},
            "environment": {"core": "2", "modules": {}, "machine": "m"},
            "expect": {"artifacts": [], "terminal_state": "completed"}}


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "data/device_manager"
        root.mkdir(parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(directory.cleanup)
        self.service = RunSnapshots(Path(directory.name))
        self.addCleanup(self.service.close)

    def test_submit_records_a_run_without_compiling(self):
        receipt = self.service.submit("run", request_id="one", spec=spec())
        self.assertEqual(receipt["state"], "queued")
        self.assertTrue(receipt["snapshot_id"].startswith("sha256:"))
        self.assertTrue(receipt["run_id"])

    def test_same_request_and_content_returns_the_same_receipt(self):
        first = self.service.submit("run", request_id="one", spec=spec())
        self.assertEqual(first, self.service.submit("run", request_id="one", spec=spec()))
        with self.assertRaises(SnapshotError) as raised:
            self.service.submit("different", request_id="one", spec=spec())
        self.assertEqual(raised.exception.code, "request_conflict")

    def test_snapshot_id_tracks_content(self):
        first = self.service.submit("run", request_id="one", spec=spec())
        changed = spec()
        changed["devices"]["dc"]["parameters"]["voltage"]["target"] = 2
        second = self.service.submit("run", request_id="two", spec=changed)
        self.assertNotEqual(first["snapshot_id"], second["snapshot_id"])


if __name__ == "__main__":
    unittest.main()
