"""Real headless process/launcher lifecycle, always using an isolated temporary store."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from ctrl.device_manager.client import DeviceClient

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = ROOT / "ctrl" / "device_manager" / "launch.py"


class ProcessTests(unittest.TestCase):
    def test_service_reconnect_and_shutdown_without_gui(self):
        with tempfile.TemporaryDirectory() as directory:
            endpoint = Path(directory) / "endpoint.json"
            process = subprocess.Popen([sys.executable, "-m", "ctrl.device_manager", "--demo", "--data", directory],
                                       cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            try:
                deadline = time.monotonic() + 8
                while not endpoint.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(endpoint.exists(), "service failed to publish endpoint")
                config = json.loads(endpoint.read_text(encoding="utf-8"))
                client = DeviceClient(config["url"], config["tokens"]["human"])
                self.assertEqual(len(client.snapshot()["devices"]), 4)
                subprocess.run([sys.executable, str(LAUNCH), "--data", directory, "--service-only"],
                               check=True, timeout=8, capture_output=True, cwd=str(ROOT))
                self.assertEqual(json.loads(endpoint.read_text(encoding="utf-8"))["pid"], process.pid)
                subprocess.run([sys.executable, str(LAUNCH), "--data", directory, "--stop-service"],
                               check=True, timeout=8, capture_output=True, cwd=str(ROOT))
                process.communicate(timeout=8)
                self.assertEqual(process.returncode, 0)
                self.assertFalse(endpoint.exists())
                self.assertTrue((Path(directory) / "devices.sqlite3").exists())
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()
