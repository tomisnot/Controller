"""Validated waveform hand-off, independent of Qt, bridges and device drivers.

Generation recipes stay in model/engine/tasks. This type owns a frozen snapshot
of their output; hardware-specific encoding belongs in a driver adapter.
"""
from dataclasses import dataclass, field
import json
import math
from types import MappingProxyType
from typing import Mapping

import numpy as np


@dataclass(frozen=True, eq=False)
class Waveform:
    name: str
    kind: str
    sample_rate_hz: float
    channels: Mapping[str, np.ndarray]
    definition_json: str = field(default="{}", repr=False)
    carrier_hz: float | None = None
    power_dbm: float | None = None
    warnings: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("波形名称不能为空")
        if self.kind not in ("AWG", "VSG"):
            raise ValueError("波形类型应为 AWG 或 VSG")
        if not math.isfinite(self.sample_rate_hz) or self.sample_rate_hz <= 0:
            raise ValueError("采样率必须为有限正数")
        expected = {"Y"} if self.kind == "AWG" else {"I", "Q"}
        if set(self.channels) != expected:
            raise ValueError("AWG 需要 Y 通道；VSG 需要 I、Q 通道")
        owned = {}
        count = None
        for key, values in self.channels.items():
            raw = np.asarray(values)
            if raw.ndim != 1 or raw.dtype.kind not in "fiu" or not raw.size or not np.isfinite(raw).all():
                raise ValueError("通道必须为非空、有限的一维实数数组")
            if count is not None and raw.size != count:
                raise ValueError("所有通道样本数必须一致")
            count = raw.size
            # Immutable bytes backing prevents callers from re-enabling writes.
            owned[key] = np.frombuffer(np.asarray(raw, dtype=np.float64).tobytes(), dtype=np.float64)
        object.__setattr__(self, "channels", MappingProxyType(owned))
        if self.kind == "VSG":
            if self.carrier_hz is None or not math.isfinite(self.carrier_hz) or self.carrier_hz <= 0:
                raise ValueError("VSG 载波频率必须为有限正数")
            if self.power_dbm is None or not math.isfinite(self.power_dbm):
                raise ValueError("VSG 功率必须为有限 dBm 数值")
        elif self.carrier_hz is not None or self.power_dbm is not None:
            raise ValueError("AWG 输出不包含 VSG 射频设置")
        definition = json.loads(self.definition_json)
        if not isinstance(definition, dict):
            raise ValueError("波形配置快照必须为 JSON 对象")
        object.__setattr__(self, "definition_json", json.dumps(definition, ensure_ascii=False, allow_nan=False))
        object.__setattr__(self, "warnings", tuple(self.warnings))

    @property
    def definition(self):
        """A fresh editable copy; changes never mutate this waveform snapshot."""
        return json.loads(self.definition_json)

    @property
    def unit(self):
        return "V" if self.kind == "AWG" else "FS"

    @property
    def sample_count(self):
        return len(next(iter(self.channels.values())))

    @property
    def duration_s(self):
        return self.sample_count / self.sample_rate_hz

    @property
    def time_s(self):
        """Uniform sample timestamps, starting at zero; duration excludes no samples."""
        return np.arange(self.sample_count) / self.sample_rate_hz

    @classmethod
    def from_result(cls, result, definition):
        """Use one adopted result/config pair. Never execute task source here."""
        resolved = definition
        if definition.get("schema_version") == 3:
            resolved = definition.get("resolved")
            if not isinstance(resolved, dict):
                raise ValueError("专用任务需使用包含输出配置快照的采用结果")
        if resolved["kind"] != definition["kind"]:
            raise ValueError("任务类型与输出配置不一致")
        if resolved["sample_rate_hz"] != result.sample_rate_hz:
            raise ValueError("配置与生成结果的采样率不一致")
        waveform = cls(
            name=definition["name"], kind=definition["kind"],
            sample_rate_hz=result.sample_rate_hz, channels=result.channels,
            definition_json=json.dumps(definition, ensure_ascii=False, allow_nan=False),
            carrier_hz=resolved["carrier_hz"] if definition["kind"] == "VSG" else None,
            power_dbm=resolved["power_dbm"] if definition["kind"] == "VSG" else None,
            warnings=result.warnings,
        )
        times = np.asarray(result.time_s)
        if times.shape != (waveform.sample_count,) or not np.allclose(
            times, waveform.time_s, rtol=1e-10, atol=1e-10 / waveform.sample_rate_hz
        ):
            raise ValueError("时间轴与采样率、样本数不一致")
        return waveform
