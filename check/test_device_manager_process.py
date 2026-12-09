"""Real headless process/launcher lifecycle, always using an isolated temporary store."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from ctrl.device_manager.client import DeviceClient
from ControllerService import ensure_service

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = ROOT / "ControllerService.py"


class ProcessTests(unittest.TestCase):
    def test_service_reconnect_and_shutdown_without_gui(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / "registry.json"
            shutil.copyfile(ROOT / "data/registry.json", registry)
            endpoint = Path(directory) / "endpoint.json"
            process = subprocess.Popen([sys.executable, str(LAUNCH), "--registry", str(registry), "--data", directory],
                                       cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            try:
                deadline = time.monotonic() + 8
                while not endpoint.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(endpoint.exists(), "service failed to publish endpoint")
                config = json.loads(endpoint.read_text(encoding="utf-8"))
                client = DeviceClient(config["url"], config["tokens"]["human"])
                self.assertEqual(len(client.snapshot()["devices"]), 60)
                subprocess.run([sys.executable, str(LAUNCH), "--registry", str(registry), "--data", directory, "--service-only"],
                               check=True, timeout=8, capture_output=True, cwd=str(ROOT))
                self.assertEqual(json.loads(endpoint.read_text(encoding="utf-8"))["pid"], process.pid)
                subprocess.run([sys.executable, str(LAUNCH), "--registry", str(registry), "--data", directory, "--stop-service"],
                               check=True, timeout=8, capture_output=True, cwd=str(ROOT))
                process.communicate(timeout=8)
                self.assertEqual(process.returncode, 0)
                self.assertFalse(endpoint.exists())
                self.assertTrue((Path(directory) / "devices.sqlite3").exists())
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.communicate(timeout=5)

    def test_ensure_service_starts_once_and_reuses_live_endpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / "registry.json"
            shutil.copyfile(ROOT / "data/registry.json", registry)
            endpoint = Path(directory) / "endpoint.json"
            client = ensure_service(directory, registry, timeout=8)
            try:
                self.assertEqual(len(client.snapshot()["devices"]), 60)
                self.assertEqual(client.timeout, 30)
                pid = json.loads(endpoint.read_text(encoding="utf-8"))["pid"]
                again = ensure_service(directory, registry, timeout=8)
                self.assertEqual(again.url, client.url)
                self.assertEqual(json.loads(endpoint.read_text(encoding="utf-8"))["pid"], pid)
            finally:
                client.call("shutdown")
            self.assertTrue(client._service_exited.wait(8))
            self.assertFalse(endpoint.exists())

    def test_ensure_service_refreshes_changed_registry_file(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / "registry.json"
            shutil.copyfile(ROOT / "data/registry.json", registry)
            client = ensure_service(directory, registry, timeout=8)
            try:
                document = json.loads(registry.read_text(encoding="utf-8"))
                awg = next(row for row in document["devices"] if row["id"] == "awg")
                awg["label"] = "Raman AWG updated"
                registry.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
                ensure_service(directory, registry, timeout=8)
                snapshot = client.snapshot()
                active = next(row for row in snapshot["devices"] if row["spec"]["id"] == "awg")
                self.assertEqual(active["spec"]["label"], "Raman AWG updated")
            finally:
                client.call("shutdown")
                self.assertTrue(client._service_exited.wait(8))

    def test_empty_registry_stays_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / "registry.json"
            registry.write_text(json.dumps({"version": 2, "registry_revision": 0, "categories": [], "devices": []}))
            client = ensure_service(directory, registry, timeout=8)
            try:
                self.assertEqual(client.snapshot()["devices"], [])
            finally:
                client.call("shutdown")
                self.assertTrue(client._service_exited.wait(8))


if __name__ == "__main__":
    unittest.main()
