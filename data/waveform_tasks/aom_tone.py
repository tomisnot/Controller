"""Cyclic AWG tone for the virtual Raman AWG. Units shown in the dedicated editor are MHz and V.

This is RF voltage, not optical intensity. The buffer holds exactly 256 cycles;
sampling rate follows frequency so arbitrary allowed frequencies stay coherent.
Real devices with discrete sample-rate clocks require a device-specific compiler.
"""
TASK = {
    "schema_version": 1, "id": "aom.tone", "version": "1", "name": "AOM 单音", "kind": "AWG",
    "parameters": [
        {"key": "frequency_mhz", "label": "频率", "type": "number", "unit": "MHz", "default": 80.0,
         "minimum": 1.0, "maximum": 100.0},
        {"key": "amplitude_v", "label": "峰值幅度", "type": "number", "unit": "V", "default": 0.35,
         "minimum": 0.0, "maximum": 1.0},
    ],
}


def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset, block
    frequency = parameters["frequency_mhz"] * 1e6
    sample_rate = frequency * 8
    if sample_rate > profile["max_sample_rate"]:
        raise ValueError("本任务要求每周期 8 点；当前频率超出设备采样率范围")
    duration = 256 / frequency
    definition = preset("AWG")
    definition.update(name=TASK["name"], sample_rate_hz=sample_rate)
    definition["blocks"] = [block("连续单音", shape="rect", duration=duration,
                                  frequency=frequency, end_frequency=frequency,
                                  amplitude=parameters["amplitude_v"], phase=0)]
    return definition
