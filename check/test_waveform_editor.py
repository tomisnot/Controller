"""Focused regression checks for waveform physics and script promotion."""
import unittest

import numpy as np

from ctrl.waveform_editor.model import default_definition, generate, script_from_definition


class GenerationTests(unittest.TestCase):
    def test_awg_amplitude_offset_and_frequency(self):
        definition = default_definition()
        definition["basic"].update(shape="sine", amplitude=0.4, offset_v=0.1, phase_deg=0)
        result = generate(definition, "AWG")
        expected = 0.1 + 0.4 * np.cos(2 * np.pi * 1e6 * result.time_s)
        np.testing.assert_allclose(result.channels["Y"], expected, atol=1e-13)
        self.assertAlmostEqual(result.duration_s, 20e-6)
        self.assertEqual(len(result.time_s), 2000)

    def test_vsg_positive_sideband_and_carrier_independence(self):
        kind = "VSG"
        definition = default_definition("VSG")
        definition["basic"].update(shape="sine", amplitude=0.7, phase_deg=90)
        result = generate(definition, kind)
        z = result.channels["I"] + 1j * result.channels["Q"]
        np.testing.assert_allclose(abs(z), 0.7, atol=1e-13)
        self.assertAlmostEqual(z[0].imag, 0.7)
        frequency = np.fft.fftfreq(len(z), 1 / result.sample_rate_hz)[np.argmax(abs(np.fft.fft(z)))]
        self.assertAlmostEqual(frequency, 1e6)
        definition["carrier_hz"] = 3e9
        changed = generate(definition, kind)
        np.testing.assert_array_equal(changed.channels["I"], result.channels["I"])

    def test_all_shapes_and_lossless_script_promotion(self):
        for kind in ("AWG", "VSG"):
            for mode in ("basic", "segments"):
                definition = default_definition(kind)
                definition["mode"] = mode
                original = generate(definition, kind)
                definition["script"] = script_from_definition(definition)
                definition["mode"] = "script"
                promoted = generate(definition, kind)
                for key in original.channels:
                    np.testing.assert_array_equal(original.channels[key], promoted.channels[key])
            for shape in ("dc", "sine", "square", "triangle", "gaussian", "chirp"):
                definition = default_definition(kind)
                definition["basic"]["shape"] = shape
                result = generate(definition, kind)
                self.assertEqual(len(result.time_s), 2000)

    def test_segment_wait_and_cumulative_rounding(self):
        definition = default_definition()
        definition["mode"] = "segments"
        result = generate(definition, "AWG")
        np.testing.assert_array_equal(result.channels["Y"][500:800], np.zeros(300))
        definition["sample_rate_hz"] = 1e6
        definition["duration_s"] = 4e-6
        definition["segments"] = [dict(definition["segments"][1], duration_s=v)
                                   for v in (1.4e-6, 1.4e-6, 1.2e-6)]
        self.assertEqual(len(generate(definition, "AWG").time_s), 4)

    def test_invalid_data_is_rejected(self):
        for script in ("samples = np.full(len(t), np.nan)",
                       "samples = np.zeros(3)", "samples = np.ones(len(t)) * 2",
                       "samples = np.ones(len(t)) * 1j"):
            definition = default_definition()
            definition.update(mode="script", script=script)
            with self.assertRaises(ValueError):
                generate(definition, "AWG")
        definition = default_definition()
        definition["basic"]["frequency_hz"] = 60e6
        with self.assertRaises(ValueError):
            generate(definition, "AWG")
        definition = default_definition("VSG")
        definition.update(mode="script", script="samples = np.full(len(t), .8 + .8j)")
        with self.assertRaises(ValueError):
            generate(definition, "VSG")


if __name__ == "__main__":
    unittest.main()
