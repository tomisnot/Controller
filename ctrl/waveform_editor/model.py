"""Waveform generation in SI units, independent of widgets and device drivers."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import math
from typing import Any

import numpy as np


SHAPES = {
    "sine": "正弦 / 单音",
    "dc": "恒定电平",
    "square": "方波 / 门控",
    "triangle": "三角波 / 包络",
    "gaussian": "高斯脉冲",
    "chirp": "线性扫频",
}


@dataclass(frozen=True)
class DeviceProfile:
    """Host-provided limits. Defaults describe an offline example, not an instrument."""

    kind: str = "AWG"
    name: str = "AWG · 电压输出"
    amplitude_limit: float = 1.0
    max_sample_rate: float = 1e9
    max_samples: int = 200_000

    def __post_init__(self):
        if self.kind not in ("AWG", "VSG"):
            raise ValueError("设备类型应为 AWG 或 VSG")
        if not math.isfinite(self.amplitude_limit) or self.amplitude_limit <= 0:
            raise ValueError("幅度上限必须为有限正数")
        if not math.isfinite(self.max_sample_rate) or self.max_sample_rate <= 0:
            raise ValueError("采样率上限必须为有限正数")
        if not isinstance(self.max_samples, int) or not 2 <= self.max_samples <= 2_000_000:
            raise ValueError("样本数上限应在 2 到 2000000 之间")

    @property
    def unit(self):
        return "V" if self.kind == "AWG" else "FS"


@dataclass(frozen=True)
class WaveformResult:
    sample_rate_hz: float
    time_s: np.ndarray
    channels: dict[str, np.ndarray]
    warnings: tuple[str, ...] = ()

    @property
    def duration_s(self):
        return len(self.time_s) / self.sample_rate_hz

    def to_payload(self):
        return {
            "sample_rate_hz": self.sample_rate_hz,
            "channels": {key: value.tolist() for key, value in self.channels.items()},
            "warnings": list(self.warnings),
        }

    def to_waveform(self, definition):
        """Capture an adopted result/config pair for storage or driver hand-off."""
        from .waveform import Waveform
        return Waveform.from_result(self, definition)


def default_definition(kind="AWG"):
    return {
        "schema_version": 1,
        "name": "高斯激发脉冲" if kind == "AWG" else "微波 I/Q 脉冲",
        "kind": kind,
        "mode": "basic",
        "sample_rate_hz": 100e6,
        "duration_s": 20e-6,
        "carrier_hz": 6.8e9,
        "power_dbm": -10.0,
        "basic": {"shape": "gaussian", "amplitude": 0.7, "frequency_hz": 1e6,
                  "end_frequency_hz": 4e6, "phase_deg": 0.0, "offset_v": 0.0,
                  "duty": 0.5, "sigma_fraction": 0.16},
        "segments": [
            {"shape": "gaussian", "duration_s": 5e-6, "amplitude": 0.7,
             "frequency_hz": 1e6, "end_frequency_hz": 1e6, "phase_deg": 0.0},
            {"shape": "dc", "duration_s": 3e-6, "amplitude": 0.0,
             "frequency_hz": 0.0, "end_frequency_hz": 0.0, "phase_deg": 0.0},
            {"shape": "chirp", "duration_s": 12e-6, "amplitude": 0.55,
             "frequency_hz": 0.5e6, "end_frequency_hz": 3e6, "phase_deg": 90.0},
        ],
        "script": example_script(kind),
        "script_params": {"amplitude": 0.7, "frequency_mhz": 1.0, "width": 0.16},
    }


def example_script(kind):
    expression = "envelope * np.cos(phase)" if kind == "AWG" else "envelope * np.exp(1j * phase)"
    return (
        "# t 为秒；fs 为 Sa/s；duration 为秒；np 为 NumPy\n"
        "# params 来自下方参数表。修改参数即可复用脚本。\n"
        "x = t / duration\n"
        "envelope = params['amplitude'] * np.exp(\n"
        "    -0.5 * ((x - 0.5) / params['width']) ** 2)\n"
        "phase = 2 * np.pi * params['frequency_mhz'] * 1e6 * t\n"
        f"samples = {expression}\n"
    )


def number(value, label):
    if isinstance(value, bool):
        raise ValueError(f"{label}必须是数值")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label}必须是数值") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label}必须是有限数值")
    return result


def validate_definition(definition, profile):
    """Validate the complete editable document, including inactive tier data."""
    if isinstance(definition, dict) and definition.get("schema_version") == 3:
        from .tasks import validate_instance
        return validate_instance(definition, profile)
    if isinstance(definition, dict) and definition.get("schema_version") == 2:
        from .recipe import validate_recipe
        return validate_recipe(definition, profile)
    if not isinstance(definition, dict) or definition.get("schema_version") != 1:
        raise ValueError("波形方案格式应为 schema_version=1")
    result = deepcopy(definition)
    if result.get("kind") != profile.kind:
        raise ValueError(f"当前组件为 {profile.kind}，方案为 {result.get('kind')}")
    if result.get("mode") not in ("basic", "segments", "script"):
        raise ValueError("未知编辑档位")
    if not isinstance(result.get("name"), str) or not result["name"].strip():
        raise ValueError("请填写波形名称")
    fs = number(result.get("sample_rate_hz"), "采样率")
    duration = number(result.get("duration_s"), "持续时间")
    if not 0 < fs <= profile.max_sample_rate or duration <= 0:
        raise ValueError("采样率或持续时间超出范围")
    sample_count = duration * fs
    if not math.isfinite(sample_count) or not 2 <= round(sample_count) <= profile.max_samples:
        raise ValueError(f"样本数应在 2 到 {profile.max_samples:,} 之间")
    for key in ("carrier_hz", "power_dbm"):
        result[key] = number(result.get(key), key)
    if result["carrier_hz"] <= 0:
        raise ValueError("载波频率必须大于零")
    if not isinstance(result.get("script"), str) or len(result["script"]) > 100_000:
        raise ValueError("脚本内容无效或超过 100000 字符")
    if not isinstance(result.get("script_params"), dict):
        raise ValueError("脚本参数应为 JSON 对象")
    json.dumps(result["script_params"], allow_nan=False)
    if not isinstance(result.get("segments"), list) or not 1 <= len(result["segments"]) <= 200:
        raise ValueError("分段数应在 1 到 200 之间")
    for item in [result.get("basic")] + result["segments"]:
        if not isinstance(item, dict) or item.get("shape") not in SHAPES:
            raise ValueError("未知波形形状")
        for key in ("amplitude", "frequency_hz", "end_frequency_hz", "phase_deg"):
            number(item.get(key), key)
        if number(item["amplitude"], "幅度") < 0:
            raise ValueError("幅度应大于或等于零")
    basic = result["basic"]
    number(basic.get("offset_v"), "直流偏置")
    if not 0 < number(basic.get("duty"), "占空比") < 1:
        raise ValueError("占空比应介于 0 和 1 之间")
    if not 0 < number(basic.get("sigma_fraction"), "高斯宽度") <= 1:
        raise ValueError("高斯宽度应介于 0 和 1 之间")
    for segment in result["segments"]:
        if number(segment.get("duration_s"), "分段时长") <= 0:
            raise ValueError("分段时长必须大于零")
    result["sample_rate_hz"] = fs
    result["duration_s"] = duration
    return result


def _shape(item, t, duration, fs, kind):
    shape = item["shape"]
    amplitude = float(item["amplitude"])
    frequency = float(item["frequency_hz"])
    end = float(item["end_frequency_hz"]) if shape == "chirp" else frequency
    if shape != "dc" and max(abs(frequency), abs(end)) >= fs / 2:
        raise ValueError("波形频率必须小于采样率的一半；VSG 此处指基带频偏")
    phase = np.deg2rad(float(item["phase_deg"])) + 2 * np.pi * frequency * t
    if shape == "chirp":
        phase = phase + np.pi * (end - frequency) * t * t / duration
    envelope = np.full(len(t), amplitude)
    if shape == "gaussian":
        sigma = float(item.get("sigma_fraction", 0.16)) * duration
        envelope *= np.exp(-0.5 * ((t - duration / 2) / sigma) ** 2)
    if shape == "dc":
        phase = np.full(len(t), np.deg2rad(float(item["phase_deg"])))
    cycle = np.mod(phase / (2 * np.pi), 1.0)
    if kind == "VSG":
        if shape == "square":
            envelope *= cycle < float(item.get("duty", 0.5))
        elif shape == "triangle":
            envelope *= 1 - np.abs(2 * cycle - 1)
        return envelope * np.exp(1j * phase)
    if shape == "dc":
        return envelope
    if shape == "square":
        return amplitude * np.where(cycle < float(item.get("duty", 0.5)), 1.0, -1.0)
    if shape == "triangle":
        return amplitude * (1 - 4 * np.abs(cycle - 0.5))
    return envelope * np.cos(phase)


def _built_in(definition, t, fs, kind):
    if definition.get("schema_version") == 2:
        from .recipe import synthesize_recipe
        return synthesize_recipe(definition, t, fs, kind)
    if definition["mode"] == "basic":
        values = _shape(definition["basic"], t, len(t) / fs, fs, kind)
        if kind == "AWG":
            values += float(definition["basic"]["offset_v"])
        return values
    segments = definition["segments"]
    total = sum(float(item["duration_s"]) for item in segments)
    if not math.isclose(total, definition["duration_s"], abs_tol=0.01 / fs, rel_tol=1e-10):
        raise ValueError("分段总时长必须等于波形时长")
    edges = np.rint(np.cumsum([0] + [float(item["duration_s"]) for item in segments]) * fs).astype(int)
    if np.any(np.diff(edges) < 1):
        raise ValueError("每段至少需要一个采样点，请提高采样率或增加时长")
    values = np.zeros(len(t), dtype=complex if kind == "VSG" else float)
    for index, segment in enumerate(segments):
        start, stop = edges[index:index + 2]
        local_t = np.arange(stop - start) / fs
        values[start:stop] = _shape(segment, local_t, (stop - start) / fs, fs, kind)
    return values


def _channels(samples, count, kind):
    keys = ("Y",) if kind == "AWG" else ("I", "Q")
    if isinstance(samples, dict):
        if set(samples) != set(keys):
            raise ValueError(f"输出通道应为 {', '.join(keys)}")
        arrays = {key: np.asarray(samples[key]) for key in keys}
    else:
        values = np.asarray(samples)
        arrays = {"Y": values} if kind == "AWG" else {"I": values.real, "Q": values.imag}
    for key, values in arrays.items():
        if values.shape != (count,):
            raise ValueError(f"{key} 需要 {count} 个样本，实际形状为 {values.shape}")
        if np.iscomplexobj(values):
            raise ValueError(f"{key} 通道必须为实数")
        values = np.array(values, dtype=float, copy=True)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"{key} 包含 NaN 或无穷值")
        values.setflags(write=False)
        arrays[key] = values
    return arrays


def generate(definition: dict[str, Any], profile: DeviceProfile) -> WaveformResult:
    """Generate exact preview/export samples. Script documents execute trusted Python.

    GUI callers run this function in a disposable worker process with a timeout.
    The process boundary prevents UI blocking; it is not an OS security sandbox.
    """
    if isinstance(definition, dict) and definition.get("schema_version") == 3:
        from .tasks import generate_task
        return generate_task(definition, profile)[1]
    definition = validate_definition(definition, profile)
    fs = definition["sample_rate_hz"]
    count = round(definition["duration_s"] * fs)
    t = np.arange(count, dtype=float) / fs
    if definition["mode"] == "script":
        def synthesize(recipe):
            recipe = deepcopy(recipe)
            if recipe.get("mode") == "script":
                raise ValueError("synthesize 只接受基础或分段方案")
            recipe.update(sample_rate_hz=fs, duration_s=count / fs)
            return generate(recipe, profile).channels

        env = {"np": np, "t": t.copy(), "fs": fs, "duration": count / fs,
               "params": deepcopy(definition["script_params"]), "synthesize": synthesize}
        exec(compile(definition["script"], "<waveform>", "exec"), env)
        if "samples" not in env:
            raise ValueError("脚本必须设置 samples")
        samples = env["samples"]
    else:
        samples = _built_in(definition, t, fs, profile.kind)
    channels = _channels(samples, count, profile.kind)
    magnitude = np.abs(channels["Y"]) if profile.kind == "AWG" else np.hypot(channels["I"], channels["Q"])
    peak = float(np.max(magnitude))
    if peak > profile.amplitude_limit + 1e-10:
        raise ValueError(f"峰值 {peak:.6g} {profile.unit} 超过配置上限 {profile.amplitude_limit:g} {profile.unit}")
    warnings = []
    if not math.isclose(count / fs, definition["duration_s"], abs_tol=1e-15, rel_tol=1e-12):
        warnings.append(f"时长已量化为 {count / fs * 1e6:.9g} µs")
    items = definition.get("blocks", []) if definition.get("schema_version") == 2 else ([definition["basic"]] if definition["mode"] == "basic" else definition["segments"])
    if definition["mode"] != "script" and any(item.get("shape") in ("square", "triangle") for item in items):
        warnings.append("方波和三角波包含高次谐波，请结合设备带宽检查输出")
    if any(abs(values[-1] - values[0]) > profile.amplitude_limit * 0.05 for values in channels.values()):
        warnings.append("首尾样本不连续，循环播放时请检查边界")
    t.setflags(write=False)
    return WaveformResult(fs, t, channels, tuple(warnings))


def script_from_definition(definition):
    """Promote an editable recipe to Python while preserving its exact samples."""
    if definition.get("schema_version") == 3:
        if "resolved" not in definition:
            raise ValueError("请先生成专用任务，再展开为通用脚本")
        definition = definition["resolved"]
    if definition["mode"] == "script":
        return definition["script"]
    recipe = deepcopy(definition)
    recipe["script"] = ""
    # JSON syntax is loaded explicitly so booleans/null remain valid Python input.
    return ("# 当前设计的精确生成版本；可在 samples 各通道上继续加工。\n"
            "import json\n"
            f"recipe = json.loads({json.dumps(recipe, ensure_ascii=False)!r})\n"
            "samples = synthesize(recipe)\n"
            "# 示例：samples = {key: value * 0.8 for key, value in samples.items()}\n")
