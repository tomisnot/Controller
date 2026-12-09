"""Entry-point checks for the formal console startup path."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from ctrl.device_manager import DeviceClient

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = ROOT / "Controller.py"


class AppLaunchTests(unittest.TestCase):
    def environment(self):
        return {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8"}

    def gui_data(self, root):
        gui = root / "gui"
        gui.mkdir()
        shutil.copy2(ROOT / "data/registry.json", root / "registry.json")
        shutil.copytree(ROOT / "data/waveform_tasks", root / "waveform_tasks",
                        ignore=shutil.ignore_patterns("__pycache__"))
        return gui

    def run_launch(self, service_data, gui_data, shot):
        return subprocess.run(
            [sys.executable, str(LAUNCH), "--service-data", str(service_data),
             "--data", str(gui_data), "--registry", str(gui_data.parent / "registry.json"), "--shot", str(shot)],
            cwd=str(ROOT), env=self.environment(), capture_output=True, text=True,
            encoding="utf-8", timeout=30)

    def wait_exit(self, pid):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            result = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                    capture_output=True, text=True, timeout=5)
            if str(pid) not in result.stdout:
                return
            time.sleep(0.05)
        self.fail(f"device service {pid} did not exit")

    def test_default_launch_starts_and_reuses_formal_service(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service_data, gui_data = root / "service", self.gui_data(root)
            shot = root / "console.png"
            try:
                first = self.run_launch(service_data, gui_data, shot)
                self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
                self.assertTrue(shot.exists())
                endpoint = service_data / "endpoint.json"
                pid = json.loads(endpoint.read_text(encoding="utf-8"))["pid"]
                second = self.run_launch(service_data, gui_data, shot)
                self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
                self.assertEqual(json.loads(endpoint.read_text(encoding="utf-8"))["pid"], pid)
                client = DeviceClient.from_endpoint(endpoint)
                snapshot = client.snapshot()
                self.assertEqual(len(snapshot["devices"]), 60)
                self.assertIn("blue", {row["card"]["identity"]["id"] for row in snapshot["devices"]})
            finally:
                endpoint = service_data / "endpoint.json"
                if endpoint.exists():
                    config = json.loads(endpoint.read_text(encoding="utf-8"))
                    client = DeviceClient(config["url"], config["tokens"]["human"])
                    client.call("shutdown")
                    self.wait_exit(config["pid"])

    def test_service_start_failure_does_not_fall_back_to_demo(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gui_data = self.gui_data(root)
            service_data = root / "not-a-directory"
            service_data.write_text("blocked", encoding="utf-8")
            shot = root / "console.png"
            result = self.run_launch(service_data, gui_data, shot)
            self.assertEqual(result.returncode, 1)
            self.assertIn("无法启动正式设备服务", result.stderr)
            self.assertFalse(shot.exists())


if __name__ == "__main__":
    unittest.main()
