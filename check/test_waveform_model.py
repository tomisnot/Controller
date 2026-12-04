"""Output contract: numeric identity, independent ownership and RF semantics."""
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from ctrl.waveform_editor import DeviceProfile, Waveform, default_definition, generate
from ctrl.waveform_editor.tasks import TaskDefinition, generate_task


class WaveformTests(unittest.TestCase):
    def test_awg_snapshot_owns_data_and_definition(self):
        definition = default_definition()
        result = generate(definition, DeviceProfile())
        result = replace(result, channels={k: v.copy() for k, v in result.channels.items()})
        waveform = result.to_waveform(definition)
        np.testing.assert_array_equal(waveform.channels["Y"], result.channels["Y"])
        np.testing.assert_array_equal(waveform.time_s, result.time_s)
        self.assertEqual(waveform.duration_s, result.duration_s)
        self.assertEqual(waveform.unit, "V")
        result.channels["Y"][0] = 42
        definition["basic"]["amplitude"] = 42
        self.assertNotEqual(waveform.channels["Y"][0], 42)
        self.assertNotEqual(waveform.definition["basic"]["amplitude"], 42)
        edited = waveform.definition
        edited["basic"]["amplitude"] = 99
        self.assertNotEqual(waveform.definition["basic"]["amplitude"], 99)
        with self.assertRaises(ValueError):
            waveform.channels["Y"].setflags(write=True)
        with self.assertRaises(TypeError):
            waveform.channels["other"] = np.zeros(2)

    def test_vsg_rf_is_separate_and_task_source_not_executed(self):
        definition = default_definition("VSG")
        result = generate(definition, DeviceProfile(kind="VSG"))
        task_snapshot = dict(schema_version=3, name="task name", kind="VSG",
                             resolved=definition, task={"source": "raise RuntimeError()"})
        with patch("builtins.exec", side_effect=AssertionError("must not execute")):
            waveform = result.to_waveform(task_snapshot)
        self.assertEqual(waveform.name, "task name")
        self.assertEqual(waveform.unit, "FS")
        self.assertEqual(waveform.carrier_hz, definition["carrier_hz"])
        self.assertEqual(waveform.power_dbm, definition["power_dbm"])
        for channel in ("I", "Q"):
            np.testing.assert_array_equal(waveform.channels[channel], result.channels[channel])
        del task_snapshot["resolved"]
        with self.assertRaises(ValueError):
            result.to_waveform(task_snapshot)

    def test_specialized_examples_keep_formula_outputs(self):
        root = Path(__file__).resolve().parents[1] / "examples/waveform_tasks"
        for name in ("aom_tone", "corrected_gaussian"):
            instance = TaskDefinition.from_file(root / (name + ".py")).instance()
            resolved, result = generate_task(instance, DeviceProfile())
            instance["resolved"] = resolved
            waveform = result.to_waveform(instance)
            np.testing.assert_array_equal(waveform.channels["Y"], result.channels["Y"])
            self.assertEqual(waveform.definition, instance)

    def test_reject_invalid_arrays_metadata_and_time(self):
        for arrays in ({"Y": []}, {"Y": [float("nan")]}, {"Y": [[1]]},
                       {"Y": [1j]}, {"Q": [1]}, {"Y": ["1"]}):
            with self.subTest(arrays=arrays), self.assertRaises(ValueError):
                Waveform("test", "AWG", 10, arrays)
        for fs in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                Waveform("test", "AWG", fs, {"Y": [0]})
        with self.assertRaises(ValueError):
            Waveform("test", "VSG", 10, {"I": [0], "Q": [0, 1]}, carrier_hz=1, power_dbm=0)
        with self.assertRaises(ValueError):
            Waveform("test", "VSG", 10, {"I": [0], "Q": [0]})
        definition = default_definition()
        result = generate(definition, DeviceProfile())
        with self.assertRaises(ValueError):
            replace(result, time_s=result.time_s + 1).to_waveform(definition)
        with self.assertRaises(ValueError):
            replace(result, sample_rate_hz=1).to_waveform(definition)


if __name__ == "__main__":
    unittest.main()
