"""Illustrative corrected Gaussian, not a measured laboratory calibration.

Only peak voltage and sigma are exposed. Fixed time-domain corrections c2/c4
and the ±4 sigma support are part of the versioned task source. Peak voltage is
the actual discrete envelope peak, normalized after correction.
"""
TASK = {
    "schema_version": 1, "id": "example.corrected_gaussian", "version": "1",
    "name": "修正高斯波包", "kind": "AWG",
    "parameters": [
        {"key": "peak_v", "label": "峰值", "type": "number", "unit": "V", "default": 0.6,
         "minimum": 0.0, "maximum": 1.0},
        {"key": "sigma_us", "label": "σ", "type": "number", "unit": "µs", "default": 2.0,
         "minimum": 0.1, "maximum": 100.0},
    ],
}


def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset
    definition = preset("AWG")
    sigma = parameters["sigma_us"] * 1e-6
    definition.update(name=TASK["name"], mode="script", sample_rate_hz=100e6, duration_s=8 * sigma,
                      script_params=dict(sigma=sigma, peak=parameters["peak_v"], c2=0.08, c4=-0.002))
    definition["script"] = """u = (t - duration / 2) / params['sigma']
envelope = np.exp(-0.5 * u**2) * (1 + params['c2'] * u**2 + params['c4'] * u**4)
samples = params['peak'] * envelope / np.max(np.abs(envelope))
"""
    return definition
