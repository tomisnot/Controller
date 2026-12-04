"""Focused regression checks for waveform physics and the actual Qt worker path."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PyQt5 import QtTest, QtWidgets

from ctrl.waveform_editor.model import DeviceProfile, default_definition, generate, script_from_definition
from ctrl.waveform_editor.widget import WaveformEditor


class GenerationTests(unittest.TestCase):
    def test_awg_amplitude_offset_and_frequency(self):
        definition = default_definition()
        definition["basic"].update(shape="sine", amplitude=0.4, offset_v=0.1, phase_deg=0)
        result = generate(definition, DeviceProfile())
        expected = 0.1 + 0.4 * np.cos(2 * np.pi * 1e6 * result.time_s)
        np.testing.assert_allclose(result.channels["Y"], expected, atol=1e-13)
        self.assertAlmostEqual(result.duration_s, 20e-6)
        self.assertEqual(len(result.time_s), 2000)

    def test_vsg_positive_sideband_and_carrier_independence(self):
        profile = DeviceProfile(kind="VSG")
        definition = default_definition("VSG")
        definition["basic"].update(shape="sine", amplitude=0.7, phase_deg=90)
        result = generate(definition, profile)
        z = result.channels["I"] + 1j * result.channels["Q"]
        np.testing.assert_allclose(abs(z), 0.7, atol=1e-13)
        self.assertAlmostEqual(z[0].imag, 0.7)
        frequency = np.fft.fftfreq(len(z), 1 / result.sample_rate_hz)[np.argmax(abs(np.fft.fft(z)))]
        self.assertAlmostEqual(frequency, 1e6)
        definition["carrier_hz"] = 3e9
        changed = generate(definition, profile)
        np.testing.assert_array_equal(changed.channels["I"], result.channels["I"])

    def test_all_shapes_and_lossless_script_promotion(self):
        for kind in ("AWG", "VSG"):
            profile = DeviceProfile(kind=kind)
            for mode in ("basic", "segments"):
                definition = default_definition(kind)
                definition["mode"] = mode
                original = generate(definition, profile)
                definition["script"] = script_from_definition(definition)
                definition["mode"] = "script"
                promoted = generate(definition, profile)
                for key in original.channels:
                    np.testing.assert_array_equal(original.channels[key], promoted.channels[key])
            for shape in ("dc", "sine", "square", "triangle", "gaussian", "chirp"):
                definition = default_definition(kind)
                definition["basic"]["shape"] = shape
                result = generate(definition, profile)
                self.assertEqual(len(result.time_s), 2000)

    def test_segment_wait_and_cumulative_rounding(self):
        definition = default_definition()
        definition["mode"] = "segments"
        result = generate(definition, DeviceProfile())
        np.testing.assert_array_equal(result.channels["Y"][500:800], np.zeros(300))
        definition["sample_rate_hz"] = 1e6
        definition["duration_s"] = 4e-6
        definition["segments"] = [dict(definition["segments"][1], duration_s=v)
                                   for v in (1.4e-6, 1.4e-6, 1.2e-6)]
        self.assertEqual(len(generate(definition, DeviceProfile()).time_s), 4)

    def test_invalid_data_is_rejected(self):
        for script in ("samples = np.full(len(t), np.nan)",
                       "samples = np.zeros(3)", "samples = np.ones(len(t)) * 2",
                       "samples = np.ones(len(t)) * 1j"):
            definition = default_definition()
            definition.update(mode="script", script=script)
            with self.assertRaises(ValueError):
                generate(definition, DeviceProfile())
        definition = default_definition()
        definition["basic"]["frequency_hz"] = 60e6
        with self.assertRaises(ValueError):
            generate(definition, DeviceProfile())
        definition = default_definition("VSG")
        definition.update(mode="script", script="samples = np.full(len(t), .8 + .8j)")
        with self.assertRaises(ValueError):
            generate(definition, DeviceProfile(kind="VSG"))


class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.editor = WaveformEditor()
        self.editor.auto.setChecked(False)
        self.editor.resize(1100, 720)
        self.editor.show()

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()
        self.app.processEvents()

    def wait_for(self, predicate, timeout=12):
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            QtTest.QTest.qWait(20)
        self.assertTrue(predicate(), self.editor.status.text())

    def preview(self):
        self.editor.generate_preview()
        self.wait_for(lambda: self.editor.adopt_button.isEnabled())

    def test_edit_roundtrip_export_and_adopt(self):
        self.preview()
        self.editor.basic_fields["amplitude"].setText("0.4")
        self.assertFalse(self.editor.adopt_button.isEnabled())
        self.assertAlmostEqual(self.editor.get_definition()["basic"]["amplitude"], 0.4)
        self.preview()
        accepted = []
        self.editor.adopted.connect(accepted.append)
        QtTest.QTest.mouseClick(self.editor.adopt_button, 1)
        self.assertEqual(len(accepted), 1)
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            self.editor.save_definition(folder / "design.json")
            self.editor.export_samples(folder / "waveform.csv")
            self.editor.export_samples(folder / "waveform.npz")
            csv = np.loadtxt(folder / "waveform.csv", delimiter=",", skiprows=1)
            np.testing.assert_array_equal(csv[:, 1], self.editor.current_result().channels["Y"])
            with np.load(folder / "waveform.npz") as data:
                np.testing.assert_array_equal(data["Y"], csv[:, 1])
                self.assertEqual(json.loads(str(data["definition_json"]))["basic"]["amplitude"], 0.4)
            self.editor.basic_fields["amplitude"].setText("0.2")
            self.editor.load_definition(folder / "design.json")
            self.assertEqual(self.editor.basic_fields["amplitude"].text(), "0.4")
            self.preview()

    def test_segment_controls_and_script(self):
        self.preview()
        self.editor.tabs.setCurrentIndex(1)
        self.editor.add_segment()
        self.assertEqual(self.editor.table.rowCount(), 4)
        self.assertAlmostEqual(self.editor.get_definition()["duration_s"], 22e-6)
        self.editor.table.selectRow(3)
        self.editor.remove_segment()
        self.preview()
        expected = self.editor.current_result().channels["Y"].copy()
        self.editor.promote_to_script()
        self.assertEqual(self.editor.tabs.currentIndex(), 2)
        self.preview()
        np.testing.assert_array_equal(self.editor.current_result().channels["Y"], expected)

    def test_stale_generation_and_timeout(self):
        self.preview()
        definition = self.editor.get_definition()
        definition.update(mode="script", script="import time\ntime.sleep(0.4)\nsamples = np.zeros(len(t))")
        self.editor.set_definition(definition)
        self.editor.generate_preview()
        self.editor.name_edit.setText("更新后的方案")
        self.wait_for(lambda: self.editor._process is None)
        self.assertFalse(self.editor.adopt_button.isEnabled())
        definition = self.editor.get_definition()
        definition["script"] = "while True:\n    pass"
        self.editor.set_definition(definition)
        self.editor._timeout.setInterval(1200)
        self.editor.generate_preview()
        self.wait_for(lambda: self.editor._process is None)
        self.assertIn("超时", self.editor.status.text())
        self.assertFalse(self.editor.adopt_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
