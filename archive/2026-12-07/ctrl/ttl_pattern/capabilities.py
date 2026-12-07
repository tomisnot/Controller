"""Device capabilities injected by the host.

Nothing here is a device driver: a capability only says *what shapes the pattern
may take* — how many digital channels, how many analog channels, the analog
range/precision, the time unit, the edge budget, the maximum window.  The presets
below are **examples** used by the demo; when the module is wired into the main
program these numbers must come from the device's own declaration.
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import ANALOG, DIGITAL, PatternError, Timebase, TTLPattern


@dataclass(frozen=True)
class Capability:
    """What one target device can represent."""

    name: str
    unit_ps: int
    digital_channel_ids: tuple[str, ...] = ()
    analog_channel_ids: tuple[str, ...] = ()
    max_edges_per_channel: int = 64
    analog_range_v: tuple[float, float] = (-10.0, 10.0)
    analog_resolution_v: float = 0.01
    max_window_ticks: int | None = None
    default_initial_level: int = 0
    default_initial_voltage: float = 0.0
    note: str = ""

    # -- introspection ----------------------------------------------------- #
    @property
    def channel_ids(self) -> tuple[str, ...]:
        return self.digital_channel_ids + self.analog_channel_ids

    @property
    def channel_count(self) -> int:
        return len(self.channel_ids)

    @property
    def digital_count(self) -> int:
        return len(self.digital_channel_ids)

    @property
    def analog_count(self) -> int:
        return len(self.analog_channel_ids)

    @property
    def unit_label(self) -> str:
        if self.unit_ps >= 1_000_000:
            return f"{self.unit_ps / 1_000_000:g} µs"
        if self.unit_ps >= 1000:
            return f"{self.unit_ps / 1000:g} ns"
        return f"{self.unit_ps:g} ps"

    def kind_of(self, channel_id: str) -> str:
        if channel_id in self.analog_channel_ids:
            return ANALOG
        return DIGITAL

    def quantize_voltage(self, value: float) -> float:
        """Snap a voltage to the declared precision and clamp it into range."""
        low, high = self.analog_range_v
        step = max(float(self.analog_resolution_v), 1e-12)
        snapped = round(float(value) / step) * step
        snapped = min(max(snapped, low), high)
        return round(snapped, 9)

    def make_pattern(self, window: int = 100) -> TTLPattern:
        pattern = TTLPattern.blank(self.digital_channel_ids, self.analog_channel_ids,
                                   window=window, timebase=Timebase(unit_ps=self.unit_ps))
        for channel in pattern.channels:
            channel.initial_value = float(
                self.default_initial_voltage if channel.is_analog
                else self.default_initial_level)
        return pattern

    # -- validation -------------------------------------------------------- #
    def check(self, pattern: TTLPattern) -> list[str]:
        """Human-readable list of capability violations (empty when fine)."""
        problems: list[str] = []
        known = set(self.channel_ids)
        unknown = {channel.id for channel in pattern.channels} - known
        if unknown:
            problems.append(f"通道超出设备能力：{', '.join(sorted(unknown))}")
        if len(pattern.channels) > self.channel_count:
            problems.append(f"通道数 {len(pattern.channels)} 超过 {self.channel_count}")
        for channel in pattern.channels:
            expected = self.kind_of(channel.id) if channel.id in known else channel.kind
            if channel.kind != expected:
                problems.append(f"通道 {channel.id} 声明为 {channel.kind}，设备是 {expected}")
            if len(channel.edges) > self.max_edges_per_channel:
                problems.append(
                    f"通道 {channel.id} 有 {len(channel.edges)} 个边沿，"
                    f"超过上限 {self.max_edges_per_channel}")
        if pattern.timebase.unit_ps != self.unit_ps:
            problems.append(
                f"时间单位 {pattern.timebase.unit_ps} ps 与设备 {self.unit_ps} ps 不一致")
        if self.max_window_ticks is not None and pattern.window > self.max_window_ticks:
            problems.append(
                f"窗口 {pattern.window} tick 超过设备上限 {self.max_window_ticks}")
        low, high = self.analog_range_v
        for channel in pattern.channels_of(ANALOG):
            values = [channel.initial_value] + [edge.value for edge in channel.edges]
            for value in values:
                if not low <= float(value) <= high:
                    problems.append(
                        f"通道 {channel.id} 的 {value:g} V 超出 {low:g}..{high:g} V")
                    break
        return problems

    def warnings(self, pattern: TTLPattern) -> list[str]:
        """Soft findings: values that will be quantised on the way to the device."""
        notes: list[str] = []
        step = float(self.analog_resolution_v)
        if step <= 0:
            return notes
        for channel in pattern.channels_of(ANALOG):
            values = [channel.initial_value] + [edge.value for edge in channel.edges]
            off_grid = [value for value in values
                        if abs(float(value) / step - round(float(value) / step)) > 1e-6]
            if off_grid:
                notes.append(
                    f"通道 {channel.id} 的 {len(off_grid)} 个值不在 {step:g} V 精度格上，"
                    "下发前会被量化")
        return notes


# --------------------------------------------------------------------------- #
# example presets (demo only; real values must come from device declarations)
# --------------------------------------------------------------------------- #
def _numeric(prefix: str, count: int) -> tuple[str, ...]:
    return tuple(f"{prefix}{index}" for index in range(count))


LEVEL_GRID = Capability(
    name="电平网格型（示例：24 路数字、1 µs）",
    unit_ps=1_000_000,
    digital_channel_ids=_numeric("D", 24),
    max_edges_per_channel=10_000,
    note="按采样点输出电平；最小脉宽 = 1 个 tick。数值示例，接设备后覆盖。",
)

EDGE_LIST = Capability(
    name="边沿列表型（示例：8 路数字、1 ns）",
    unit_ps=1000,
    digital_channel_ids=tuple("ABCDEFGH"),
    max_edges_per_channel=8,
    note="按边沿输出；每条通道若干脉冲。数值示例，接设备后覆盖。",
)

SINGLE_EDGE = Capability(
    name="单沿型（示例：8 路数字、5 ps）",
    unit_ps=5,
    digital_channel_ids=tuple("ABCDEFGH"),
    max_edges_per_channel=1,
    note="每路只翻转一次。数值示例，接设备后覆盖。",
)

MIXED = Capability(
    name="数字+模拟（示例：8 路数字 + 4 路模拟、1 µs、±10 V / 0.01 V）",
    unit_ps=1_000_000,
    digital_channel_ids=tuple("ABCDEFGH"),
    analog_channel_ids=("Vx", "Vy", "Vz", "Vb"),
    max_edges_per_channel=256,
    analog_range_v=(-10.0, 10.0),
    analog_resolution_v=0.01,
    note="模拟通道的基本元素是电压台阶（时刻 + 电压）。数值示例，接设备后覆盖。",
)

PRESETS = {item.name: item for item in (LEVEL_GRID, EDGE_LIST, SINGLE_EDGE, MIXED)}


def require(pattern: TTLPattern, capability: Capability) -> None:
    """Raise PatternError when a pattern cannot be expressed by a device."""
    problems = capability.check(pattern)
    if problems:
        raise PatternError("；".join(problems), "capability")

