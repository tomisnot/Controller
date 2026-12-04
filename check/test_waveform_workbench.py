"""Regression checks for the shared recipe and compact workbench entry point."""
import os
from pathlib import Path
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PyQt5 import QtWidgets, QtGui

from ctrl.waveform_editor.model import DeviceProfile, generate, script_from_definition
from ctrl.waveform_editor.recipe import preset, TEMPLATES, evaluate, block
from ctrl.waveform_editor.workbench import WaveformWorkbench


class RecipeTests(unittest.TestCase):
    def test_presets_and_script_roundtrip(self):
        for kind in ("AWG", "VSG"):
            profile = DeviceProfile(kind=kind)
            for name in TEMPLATES:
                recipe = preset(kind, name)
                result = generate(recipe, profile)
                recipe["script"] = script_from_definition(recipe)
                recipe["duration_s"] = result.duration_s
                recipe["mode"] = "script"
                scripted = generate(recipe, profile)
                for key in result.channels:
                    np.testing.assert_array_equal(result.channels[key], scripted.channels[key])

    def test_sum_direct_repeated_and_reference(self):
        recipe = preset("VSG")
        recipe["blocks"] = [block(shape="rect", output="direct", amplitude="-0.2", repeat="3")]
        result = generate(recipe, DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["I"][0], -.2)
        self.assertEqual(result.channels["I"][250], 0)
        recipe["blocks"].append(block(shape="rect", output="direct", amplitude="0.1"))
        self.assertAlmostEqual(generate(recipe, DeviceProfile(kind="VSG")).channels["I"][0], -.1)
        recipe["blocks"] = [block(shape="rect", start="0.125e-6", frequency="1e6",
                                  end_frequency="1e6", phase_reference="global")]
        result = generate(recipe, DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["I"][12], .6 * np.cos(2 * np.pi * .12))

    def test_expression_validation(self):
        self.assertEqual(evaluate("2 * width + gap", {"width": 2, "gap": 1}), 5)
        for expression in ("__import__('os')", "2 ** 1000", "1 / 0", "nan", "(1, 2)"):
            with self.assertRaises(ValueError):
                evaluate(expression, {})


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QtGui.QFont("Microsoft YaHei UI", 9))

    def setUp(self):
        self.editor = WaveformWorkbench()
        self.editor.resize(1010, 640)
        self.editor.show()

    def tearDown(self):
        self.editor.shutdown()
        self.editor.close()

    def wait_result(self):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            self.app.processEvents()
            if self.editor._result_revision == self.editor._revision:
                return
            time.sleep(.02)
        self.fail(self.editor.status.text())

    def test_shared_views_edit_undo_and_worker(self):
        self.wait_result()
        original = self.editor.get_definition()
        revision = self.editor._revision
        self.editor.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(self.editor.get_definition(), original)
        self.assertEqual(self.editor._revision, revision)
        self.editor.parameter_fields["width"].setText("3")
        self.editor._edited()
        self.assertAlmostEqual(self.editor.get_definition()["parameters"]["width"], 3e-6)
        self.editor.undo()
        self.assertEqual(self.editor.get_definition(), original)
        self.editor.template.setCurrentIndex(self.editor.template.findData("echo"))
        self.wait_result()
        self.assertEqual(len(self.editor.get_definition()["blocks"]), 3)
        self.assertTrue(self.editor.adopt_button.isEnabled())
        self.editor.promote_to_script()
        self.editor.generate_preview()
        self.wait_result()
        self.assertEqual(self.editor.get_definition()["mode"], "script")

    def test_render_views_and_invalid_draft(self):
        output = os.environ.get("WAVEFORM_SCREENSHOT_DIR")
        self.editor.template.setCurrentIndex(self.editor.template.findData("free"))
        self.wait_result()
        for view, name in enumerate(("quick", "composition", "custom")):
            self.editor.tabs.setCurrentIndex(view)
            self.app.processEvents()
            if output:
                self.editor.grab().save(str(Path(output) / f"waveform_v2_{name}.png"))
        self.editor.resize(820, 585)
        self.editor.tabs.setCurrentIndex(1)
        self.app.processEvents()
        if output:
            self.editor.grab().save(str(Path(output) / "waveform_v2_compact.png"))
        self.editor.table.item(0, 2).setText("-1")
        self.assertFalse(self.editor.adopt_button.isEnabled())
        with self.assertRaises(ValueError):
            self.editor.get_definition()


if __name__ == "__main__":
    unittest.main()
