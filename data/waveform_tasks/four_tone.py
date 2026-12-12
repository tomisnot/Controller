"""Four-channel demo task for the dedicated editor.

TASK.channels declares four outputs; one task instance then occupies four
physical channels and the task block shows four badges. build() receives
profile["channel"] and offsets each channel's phase so the four generated
columns are visibly different.
"""
TASK = {
    "schema_version": 1, "id": "four.tone", "version": "1", "name": "四通道单音", "kind": "AWG",
    "channels": [{"key": "1", "label": "通道 1"}, {"key": "2", "label": "通道 2"},
                 {"key": "3", "label": "通道 3"}, {"key": "4", "label": "通道 4"}],
    "parameters": [
        {"key": "frequency_mhz", "label": "频率", "type": "number", "unit": "MHz", "default": 50.0,
         "minimum": 1.0, "maximum": 100.0},
        {"key": "amplitude_v", "label": "峰值幅度", "type": "number", "unit": "V", "default": 0.2,
         "minimum": 0.0, "maximum": 1.0},
        {"key": "phase_step_deg", "label": "通道相位差", "type": "number", "unit": "°", "default": 90.0,
         "minimum": 0.0, "maximum": 360.0},
    ],
}


def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset, block
    frequency = parameters["frequency_mhz"] * 1e6
    sample_rate = frequency * 8
    if sample_rate > profile["max_sample_rate"]:
        raise ValueError("本任务要求每周期 8 点；当前频率超出设备采样率范围")
    channel = str(profile.get("channel") or "")
    declared = [str(item["key"]) if isinstance(item, dict) else str(item) for item in TASK["channels"]]
    index = declared.index(channel) if channel in declared else 0
    phase = (index * parameters["phase_step_deg"]) % 360.0
    duration = 256 / frequency
    definition = preset("AWG")
    definition.update(name=f"{TASK['name']} · {channel or declared[0]}", sample_rate_hz=sample_rate)
    definition["blocks"] = [block("四通道单音", shape="rect", duration=duration,
                                  frequency=frequency, end_frequency=frequency,
                                  amplitude=parameters["amplitude_v"], phase=phase)]
    return definition
