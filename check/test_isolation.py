"""Run the component checks from a tree that contains no legacy source.

The isolated copy keeps only the new components plus ``check/``; if any of them
reach back into the old GUI/bridge packages the import assertion fails.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

CHECK_NAMES = [
    "check.test_waveform_model", "check.test_waveform_tasks",
    "check.test_waveform_editor", "check.test_waveform_workbench",
    "check.test_waveform_engine", "check.test_device_panel",
    "check.test_device_panel_embedding", "check.test_device_panel_widgets",
    "check.test_device_manager_kernel", "check.test_device_registry",
    "check.test_run_snapshot.SnapshotTests",
]


class IsolationTests(unittest.TestCase):
    def test_new_tree_without_legacy_packages(self):
        # QSaveFile atomic replacement needs normal workspace ACLs on Windows;
        # the sandbox's system temp directory may deny that operation.
        base = ROOT / "data/runtime"
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="isolated-new-", dir=base) as directory:
            isolated = Path(directory)
            self.assertEqual(isolated.resolve().parent, base.resolve())
            for relative in ("ctrl/device_manager", "ctrl/device_panel", "ctrl/waveform_editor",
                             "ctrl/run_snapshot", "ctrl/timing", "examples", "check",
                             "data/waveform_tasks"):
                shutil.copytree(ROOT / relative, isolated / relative,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for name in ("ctrl/device_blocks.py", "ctrl/pick.py", "ctrl/param_state.py",
                         "ctrl/parameter_editors.py", "ctrl/protocol.py", "ctrl/units.py"):
                shutil.copy2(ROOT / name, isolated / name)
            self.assertFalse((isolated / "ctrl/gui").exists())
            self.assertFalse((isolated / "ctrl/bridge").exists())
            script = '''
import sys, unittest
import ctrl.run_snapshot
assert not any(n in sys.modules for n in ("PyQt5", "ctrl.workspace", "ctrl.daq"))
from ctrl.waveform_editor import Waveform
assert "PyQt5" not in sys.modules
import ctrl.device_manager.client
import ctrl.device_manager.service
import ctrl.waveform_editor.worker
import ctrl.device_panel.registration_editor
import ctrl.device_manager.service
names = %r
suite = unittest.defaultTestLoader.loadTestsFromNames(names)
result = unittest.TextTestRunner(verbosity=1).run(suite)
assert not any(n == p or n.startswith(p + ".") for n in sys.modules for p in ("ctrl.gui", "ctrl.bridge"))
sys.exit(not result.wasSuccessful())
''' % (CHECK_NAMES,)
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(isolated),
                       PYTHONIOENCODING="utf-8")
            process = subprocess.run([sys.executable, "-W", "ignore::DeprecationWarning", "-c", script],
                                     cwd=isolated, env=env, capture_output=True, text=True,
                                     encoding="utf-8", timeout=300)
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)


if __name__ == "__main__":
    unittest.main()