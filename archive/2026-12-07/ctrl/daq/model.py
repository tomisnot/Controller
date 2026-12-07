"""DAQ plan: the timing device that only switches things. Independent of any canvas.

A line is a physical output. An interval is one stretch where that line is on. What
the line switches is a device with a few parameters - the DAQ never sets them, it only
decides when the line is high. That is the whole model, and it is deliberately small so
it can be embedded anywhere.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

DO = "do"
AO = "ao"
KINDS = (DO, AO)


class DaqError(Exception):
    """A plan that cannot run: reversed interval, overlap, out of span."""

    def __init__(self, message, path=""):
        super().__init__(message)
        self.message = message
        self.path = path


@dataclass
class Param:
    """One knob of the device a line switches. The DAQ carries it, never uses it."""

    key: str
    label: str
    unit: str = ""
    value: float = 0.0
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple = ()

    def check(self, path):
        if self.choices:
            if self.value not in self.choices:
                raise DaqError(f"{self.label} 只能是 {self.choices}", f"{path}.{self.key}")
            return
        if not isinstance(self.value, (int, float)):
            raise DaqError(f"{self.label} 需要数值", f"{path}.{self.key}")
        if self.minimum is not None and self.value < self.minimum:
            raise DaqError(f"{self.label} 低于下限 {self.minimum}", f"{path}.{self.key}")
        if self.maximum is not None and self.value > self.maximum:
            raise DaqError(f"{self.label} 高于上限 {self.maximum}", f"{path}.{self.key}")

    def copy(self):
        return replace(self)


@dataclass
class Device:
    """What a line switches. Parameters belong to the device, not to each interval."""

    id: str
    label: str
    kind: str = "简单设备"
    params: list = field(default_factory=list)

    def param(self, key):
        return next((item for item in self.params if item.key == key), None)

    def copy(self):
        return Device(self.id, self.label, self.kind,
                      [item.copy() for item in self.params])


@dataclass
class Interval:
    """One stretch where the line is on: [start, end) in the plan's own time."""

    start_ns: float
    end_ns: float
    value: float = 1.0

    def copy(self):
        return Interval(self.start_ns, self.end_ns, self.value)


@dataclass
class Line:
    """One physical output: a label, a device, and the intervals it is high."""

    id: str
    label: str
    number: int = 0
    kind: str = DO
    unit: str = ""
    initial: float = 0.0
    intervals: list = field(default_factory=list)
    device: Device | None = None

    def sorted_intervals(self):
        return sorted(self.intervals, key=lambda item: (item.start_ns, item.end_ns))

    def check(self, span_ns, path):
        if self.kind not in KINDS:
            raise DaqError(f"未知线型 {self.kind}", path)
        if self.number < 0:
            raise DaqError("通道号不能为负", path)
        previous = None
        for index, item in enumerate(self.sorted_intervals()):
            spot = f"{path}.interval[{index}]"
            if item.end_ns <= item.start_ns:
                raise DaqError("区间必须正长度", spot)
            if item.start_ns < 0 or item.end_ns > span_ns:
                raise DaqError("区间超出时间跨度", spot)
            if previous is not None and item.start_ns < previous.end_ns:
                raise DaqError("同一路上的区间重叠了", spot)
            previous = item
        if self.device is not None:
            for parameter in self.device.params:
                parameter.check(f"line[{self.id}].device")


@dataclass
class Plan:
    """A DAQ's whole configuration: lines, their intervals, their devices."""

    name: str = "DAQ"
    span_ns: float = 1_000_000.0
    resolution_ns: float = 1.0
    lines: list = field(default_factory=list)

    # -- lookups ----------------------------------------------------------- #
    def line(self, line_id):
        return next((item for item in self.lines if item.id == line_id), None)

    def check(self):
        if self.span_ns <= 0:
            raise DaqError("时间跨度必须为正", "plan.span_ns")
        if self.resolution_ns <= 0:
            raise DaqError("分辨率必须为正", "plan.resolution_ns")
        seen = set()
        for item in self.lines:
            if item.id in seen:
                raise DaqError(f"通道 ID 重复 {item.id}", f"line[{item.id}]")
            seen.add(item.id)
            item.check(self.span_ns, f"line[{item.id}]")
        return self

    # -- edits (pure: return a new plan) ------------------------------------ #
    def with_interval(self, line_id, start_ns, end_ns, value=None):
        def edit(plan):
            target = plan.line(line_id)
            if target is None:
                raise DaqError(f"没有通道 {line_id}", f"line[{line_id}]")
            start, end = sorted((float(start_ns), float(end_ns)))
            # A digital line is either on or off: "an interval" means on.
            level = (1.0 if target.kind == DO else target.initial) \
                if value is None else float(value)
            target.intervals.append(Interval(start, end, level))
        return self._edit(edit)

    def without_interval(self, line_id, index):
        def edit(plan):
            target = plan.line(line_id)
            ordered = target.sorted_intervals()
            if not 0 <= index < len(ordered):
                raise DaqError("区间不存在", f"line[{line_id}]")
            target.intervals = [item for item in target.intervals
                                if item is not ordered[index]]
        return self._edit(edit)

    def boundaries(self):
        """Every interval edge plus the ends: the columns both views share."""
        edges = {0.0, float(self.span_ns)}
        for line in self.lines:
            for window in line.intervals:
                edges.add(window.start_ns)
                edges.add(window.end_ns)
        return sorted(edges)

    def step_durations(self):
        edges = self.boundaries()
        return [right - left for left, right in zip(edges, edges[1:])]

    def with_column(self, index, duration_ns):
        """Table semantics: change one column's duration; everything after shifts."""
        def edit(plan):
            edges = plan.boundaries()
            if not 0 <= index < len(edges) - 1:
                raise DaqError("没有这一列", f"column[{index}]")
            current = edges[index + 1] - edges[index]
            delta = float(duration_ns) - current
            if delta == 0:
                return
            if edges[index + 1] + delta <= edges[index]:
                raise DaqError("这一列会被压没", f"column[{index}]")
            cut = edges[index + 1]
            for line in plan.lines:
                for window in line.intervals:
                    if window.start_ns >= cut:
                        window.start_ns += delta
                    if window.end_ns >= cut:
                        window.end_ns += delta
            plan.span_ns += delta
        return self._edit(edit)

    def with_cell(self, line_id, start_ns, end_ns, on):
        """Table semantics: one cell of one line is switched on or off."""
        def edit(plan):
            line = plan.line(line_id)
            if line is None:
                raise DaqError(f"没有通道 {line_id}", f"line[{line_id}]")
            start, end = sorted((float(start_ns), float(end_ns)))
            if end <= start:
                raise DaqError("格子需要正的宽度", f"line[{line_id}]")
            kept = []
            for window in line.sorted_intervals():
                if window.end_ns <= start or window.start_ns >= end:
                    kept.append(window.copy())
                    continue
                if window.start_ns < start:
                    kept.append(Interval(window.start_ns, start, window.value))
                if window.end_ns > end:
                    kept.append(Interval(end, window.end_ns, window.value))
            line.intervals = kept
            if on:
                if line.kind == DO:
                    level = 1.0
                else:
                    earlier = [window.value for window in line.sorted_intervals()
                               if window.end_ns <= start]
                    level = earlier[-1] if earlier else 1.0
                line.intervals.append(Interval(start, end, level))
        return self._edit(edit)

    def with_interval_moved(self, line_id, index, start_ns, end_ns):
        def edit(plan):
            target = plan.line(line_id)
            ordered = target.sorted_intervals()
            if not 0 <= index < len(ordered):
                raise DaqError("区间不存在", f"line[{line_id}]")
            item = ordered[index]
            start, end = sorted((float(start_ns), float(end_ns)))
            item.start_ns, item.end_ns = start, end
        return self._edit(edit)

    def with_param(self, line_id, key, value):
        def edit(plan):
            target = plan.line(line_id)
            if target is None or target.device is None:
                raise DaqError("这条线上没有设备", f"line[{line_id}]")
            parameter = target.device.param(key)
            if parameter is None:
                raise DaqError(f"设备没有参数 {key}", f"line[{line_id}].{key}")
            parameter.value = value
        return self._edit(edit)

    def with_device(self, line_id, device):
        def edit(plan):
            plan.line(line_id).device = device
        return self._edit(edit)

    def _edit(self, change):
        draft = self.copy()
        change(draft)
        draft.merged()
        draft.check()
        return draft

    def merged(self):
        """Touching runs of the same level are one interval, not two."""
        for line in self.lines:
            merged = []
            for item in line.sorted_intervals():
                last = merged[-1] if merged else None
                if (last is not None
                        and abs(last.end_ns - item.start_ns) < 1e-9
                        and abs(last.value - item.value) < 1e-12):
                    last.end_ns = item.end_ns
                else:
                    merged.append(item.copy())
            line.intervals = merged
        return self

    def copy(self):
        return Plan(self.name, self.span_ns, self.resolution_ns,
                    [Line(item.id, item.label, item.number, item.kind, item.unit,
                          item.initial,
                          [window.copy() for window in item.intervals],
                          item.device.copy() if item.device else None)
                     for item in self.lines])
