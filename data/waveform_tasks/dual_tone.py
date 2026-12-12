"""Two-channel demo task for testing the dedicated multi-channel editor.

TASK.channels declares two channels; the dedicated page shows one task block
with two channel columns. build() receives profile["channel"] and gives the
second channel a 90 degree phase so the two generated columns are visibly
different.
"""
TASK = {
    "schema_version": 1, "id": "dual.tone", "version": "1", "name": "双通道单音", "kind": "AWG",
    "channels": [{"key": "1", "label": "1"}, {"key": "2", "label": "2"}],
    "parameters": [
        {"key": "frequency_mhz", "label": "频率", "type": "number", "unit": "MHz", "default": 50.0,
         "minimum": 1.0, "maximum": 100.0},
        {"key": "amplitude_v", "label": "峰值幅度", "type": "number", "unit": "V", "default": 0.25,
         "minimum": 0.0, "maximum": 1.0},
    ],
}


def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset, block
    frequency = parameters["frequency_mhz"] * 1e6
    sample_rate = frequency * 8
    if sample_rate > profile["max_sample_rate"]:
        raise ValueError("本任务要求每周期 8 点；当前频率超出设备采样率范围")
    channel = str(profile.get("channel") or "")
    phase = 90 if channel == "2" else 0
    duration = 256 / frequency
    definition = preset("AWG")
    definition.update(name=TASK["name"], sample_rate_hz=sample_rate)
    definition["blocks"] = [block("双通道单音", shape="rect", duration=duration,
                                  frequency=frequency, end_frequency=frequency,
                                  amplitude=parameters["amplitude_v"], phase=phase)]
    return definition
