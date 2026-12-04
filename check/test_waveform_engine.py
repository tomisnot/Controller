"""Numerical and GUI regressions for nesting, phase history and calibration order."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PyQt5 import QtWidgets as W

from ctrl.waveform_editor.engine import compile_plan, transform, parameter_values
from ctrl.waveform_editor.model import DeviceProfile, generate, script_from_definition, default_definition
from ctrl.waveform_editor.recipe import preset, block, group, resolve
from ctrl.waveform_editor.workbench import WaveformWorkbench
from ctrl.waveform_editor.calibration_dialog import CalibrationDialog


def recipe(rows, kind="AWG"):
    definition = preset(kind)
    definition.update(sample_rate_hz=10e6, blocks=rows)
    return definition


def pulse(**updates):
    return block(shape="rect", duration="1e-6", amplitude="0.2", frequency="0",
                 end_frequency="0", **updates)


class EngineTests(unittest.TestCase):
    def test_nested_sequence_parallel_and_repeat(self):
        inner = group(children=[pulse(output="direct"), pulse(output="direct")])
        outer = group(children=[inner, pulse(output="direct")], arrangement="sequence",
                      gap="0.5e-6", repeat="2", period="auto")
        definition = recipe([outer])
        result = generate(definition, DeviceProfile())
        np.testing.assert_allclose(result.channels["Y"][:10], .4)
        np.testing.assert_array_equal(result.channels["Y"][10:15], 0)
        np.testing.assert_allclose(result.channels["Y"][15:25], .2)
        np.testing.assert_array_equal(result.channels["Y"][:25], result.channels["Y"][25:])
        self.assertEqual(len(resolve(definition)), 6)
        self.assertAlmostEqual(result.duration_s, 5e-6)

    def test_transform_order_and_scope(self):
        summed = group(children=[pulse(output="direct"), pulse(output="direct")], transforms=[transform("square")])
        first = generate(recipe([summed]), DeviceProfile()).channels["Y"]
        summed["transforms"] = []
        for child in summed["children"]:
            child["transforms"] = [transform("square")]
        second = generate(recipe([summed]), DeviceProfile()).channels["Y"]
        np.testing.assert_allclose(first, .16)
        np.testing.assert_allclose(second, .08)

    def test_fir_tail_participates_in_sequence(self):
        first = pulse(output="direct", transforms=[dict(transform("fir"), taps=[1, .5, .25])])
        definition = recipe([group(children=[first, pulse(output="direct")], arrangement="sequence")])
        plan = compile_plan(definition)
        result = generate(definition, DeviceProfile())
        self.assertEqual(plan["end"], 22)
        self.assertAlmostEqual(result.channels["Y"][10], .15)
        self.assertAlmostEqual(result.channels["Y"][11], .05)
        np.testing.assert_allclose(result.channels["Y"][12:], .2)

    def test_hold_and_continuous_phase_history(self):
        first = pulse(phase_reference="hold", frame="osc")
        first.update(frequency="0", end_frequency="500000")
        second = pulse(start="2e-6", phase_reference="hold", frame="osc")
        definition = recipe([first, second], "VSG")
        result = generate(definition, DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["Q"][20], .2)
        second["phase_reference"] = "continuous"
        result = generate(recipe([first, second], "VSG"), DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["Q"][20], -.2)
        second["frame"] = "independent"
        result = generate(recipe([first, second], "VSG"), DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["I"][20], .2)

    def test_group_repeat_reset_and_overlap_diagnostic(self):
        row = pulse(phase_reference="hold")
        row.update(frequency="250000", end_frequency="250000")
        repeated = group(children=[row], repeat="2", period="auto")
        definition = recipe([repeated], "VSG")
        result = generate(definition, DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["Q"][10], .2)
        repeated["reset_phase"] = True
        result = generate(recipe([repeated], "VSG"), DeviceProfile(kind="VSG"))
        self.assertAlmostEqual(result.channels["I"][10], .2)
        with self.assertRaisesRegex(ValueError, "重叠"):
            generate(recipe([row, deepcopy(row)], "VSG"), DeviceProfile(kind="VSG"))

    def test_light_shift_and_frequency_points(self):
        row = pulse(light_shift="2500000", phase_reference="hold")
        definition = recipe([row], "VSG")
        result = generate(definition, DeviceProfile(kind="VSG"))
        phase = 2 * np.pi * 100000 * result.time_s
        np.testing.assert_allclose(result.channels["I"], .2 * np.cos(phase), atol=1e-14)
        row["light_shift"] = 0
        row["frequency_points"] = [[0, 0], [1, 500000]]
        row["phase_points"] = [[0, 90], [1, 90]]
        result = generate(recipe([row], "VSG"), DeviceProfile(kind="VSG"))
        expected = .2 * np.exp(1j * (np.pi / 2 + np.pi * 500000 * result.time_s ** 2 / 1e-6))
        np.testing.assert_allclose(result.channels["I"] + 1j * result.channels["Q"], expected, atol=1e-14)

    def test_aom_lookup_iq_and_domains(self):
        row = pulse(envelope_transforms=[transform("aom")])
        result = generate(recipe([row]), DeviceProfile())
        np.testing.assert_allclose(result.channels["Y"], 2 / np.pi * np.arcsin(np.sqrt(.2)))
        row["amplitude"] = 2
        with self.assertRaisesRegex(ValueError, "AOM"):
            generate(recipe([row]), DeviceProfile())
        row = pulse(transforms=[dict(transform("iq"), matrix=[[0, -1], [1, 0]])])
        result = generate(recipe([row], "VSG"), DeviceProfile(kind="VSG"))
        np.testing.assert_allclose(result.channels["Q"], .2)
        row = pulse(envelope_transforms=[dict(transform("lookup"), points=[[0, 0], [1, .5]])])
        np.testing.assert_allclose(generate(recipe([row]), DeviceProfile()).channels["Y"], .1)

    def test_parameter_dependencies_and_resource_bounds(self):
        definition = preset()
        definition["parameters"]["gap"] = "2 * width"
        self.assertAlmostEqual(parameter_values(definition)["gap"], 4e-6)
        definition["parameters"]["width"] = "gap"
        with self.assertRaisesRegex(ValueError, "循环"):
            compile_plan(definition)
        definition = recipe([group(children=[pulse(repeat="200")], repeat="200")])
        with self.assertRaises(ValueError):
            compile_plan(definition)

    def test_json_and_script_preserve_calibration(self):
        definition = recipe([group(children=[pulse()], repeat="2", transforms=[dict(transform("gain"), gain=.5)])])
        definition["transforms"] = [dict(transform("fir"), taps=[1, .2])]
        expected = generate(definition, DeviceProfile())
        definition = json.loads(json.dumps(definition))
        definition["duration_s"] = expected.duration_s
        definition["script"] = script_from_definition(definition)
        definition["mode"] = "script"
        np.testing.assert_array_equal(generate(definition, DeviceProfile()).channels["Y"], expected.channels["Y"])


class AdvancedGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def test_group_navigation_and_invalid_inspector(self):
        editor = WaveformWorkbench()
        try:
            editor.auto.setChecked(False)
            editor.table.selectRow(0)
            editor.group_selected()
            self.assertIn("children", editor.get_definition()["blocks"][0])
            revision = editor._revision
            editor.enter_group()
            self.assertEqual(editor._scope, (0,))
            self.assertEqual(editor._revision, revision)
            editor.detail_fields["phase_reference"].setCurrentIndex(3)
            self.assertEqual(editor.get_definition()["blocks"][0]["children"][0]["phase_reference"], "hold")
            editor.detail_fields["sigma"].setText("-1")
            editor._detail_edited()
            with self.assertRaises(ValueError):
                editor.get_definition()
            self.assertFalse(editor.adopt_button.isEnabled())
            editor.detail_fields["sigma"].setText("0.2")
            editor._detail_edited()
            editor.leave_group()
            self.assertEqual(editor._scope, ())
            editor.detail_fields["arrangement"].setCurrentIndex(1)
            self.assertEqual(editor.get_definition()["blocks"][0]["arrangement"], "sequence")
        finally:
            editor.shutdown()
            editor.close()

    def test_calibration_dialog_and_dense_layout(self):
        dialog = CalibrationDialog([])
        dialog.kind.setCurrentIndex(dialog.kind.findData("gain"))
        dialog.add()
        dialog.fields["gain"].setText("0.5")
        dialog.kind.setCurrentIndex(dialog.kind.findData("square"))
        dialog.add()
        dialog.move(-1)
        dialog.apply()
        self.assertEqual([step["kind"] for step in dialog.chain], ["square", "gain"])
        self.assertEqual(dialog.chain[1]["gain"], .5)
        editor = WaveformWorkbench()
        try:
            editor.resize(900, 500)
            editor.show()
            self.app.processEvents()
            self.assertEqual(editor.layout().spacing(), 2)
            self.assertEqual(editor.table.verticalHeader().defaultSectionSize(), 21)
            self.assertLessEqual(editor.tabs.height(), 93)
            editor.tabs.setCurrentIndex(1)
            self.app.processEvents()
            self.assertLessEqual(editor.tabs.minimumHeight(), 155)
            self.assertGreater(editor.time_plot.height(), 70)
        finally:
            editor.shutdown()
            editor.close()

    def test_sequential_button_tracks_width_and_legacy_load(self):
        editor = WaveformWorkbench()
        try:
            editor.auto.setChecked(False)
            editor.add_segment()
            self.assertEqual(editor._scope, (0,))
            before = resolve(editor.get_definition())[-1]["start"]
            editor.parameter_fields["width"].setText("4")
            editor._edited()
            after = resolve(editor.get_definition())[-1]["start"]
            self.assertAlmostEqual(after - before, 2e-6)
            editor.add_segment()
            self.assertEqual(len(editor._rows()), 3)
            old = default_definition()
            expected = generate(old, DeviceProfile())
            editor.set_definition(old)
            actual = generate(editor.get_definition(), DeviceProfile())
            np.testing.assert_array_equal(actual.channels["Y"], expected.channels["Y"])
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "recipe.json"
                editor.save_definition(path)
                editor.load_definition(path)
                np.testing.assert_array_equal(generate(editor.get_definition(), DeviceProfile()).channels["Y"], expected.channels["Y"])
        finally:
            editor.shutdown()
            editor.close()
