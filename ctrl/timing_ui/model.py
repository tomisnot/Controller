"""The editable timing plan: a line is an initial level plus ordered edges.

An edge is either an absolute time or "this other edge plus a delay" - a relation.
The plan is the in-memory working copy for both documents: the table view reads
columns derived from the edges, the signal view reads the edges and their relations
directly. The document that gets stored is decided by plan.form.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

DO = "do"
AO = "ao"
KINDS = (DO, AO)


class TimingError(Exception):
    """A plan that cannot resolve: unknown reference, cycle, overlap, out of span."""

    def __init__(self, message, path=""):
        super().__init__(message)
        self.message = message
        self.path = path


@dataclass
class Param:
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
                raise TimingError(f"{self.label} 只能是 {self.choices}", f"{path}.{self.key}")
            return
        if not isinstance(self.value, (int, float)):
            raise TimingError(f"{self.label} 需要数值", f"{path}.{self.key}")
        if self.minimum is not None and self.value < self.minimum:
            raise TimingError(f"{self.label} 低于下限 {self.minimum}", f"{path}.{self.key}")
        if self.maximum is not None and self.value > self.maximum:
            raise TimingError(f"{self.label} 高于上限 {self.maximum}", f"{path}.{self.key}")

    def copy(self):
        return replace(self)


@dataclass
class Device:
    id: str
    label: str
    kind: str = "simple"
    params: list = field(default_factory=list)
    trigger_channel: str = ""

    @property
    def binding(self):
        return f"{self.id}/{self.trigger_channel}" if self.trigger_channel else self.id

    def param(self, key):
        return next((item for item in self.params if item.key == key), None)

    def copy(self):
        return replace(self, params=[item.copy() for item in self.params])


T0 = "t0"
DaqError = TimingError   # the copied views still speak the old name


@dataclass
class Edge:
    """One transition. Either absolute (``at``) or ``ref`` + ``delay`` - a relation."""

    id: str
    value: float
    at: float | None = None
    ref: str = ""
    delay: float = 0.0

    @property
    def is_relative(self):
        return bool(self.ref)

    def copy(self):
        return Edge(self.id, self.value, self.at, self.ref, self.delay)


@dataclass
class Line:
    """One physical output: initial level, then the edges that flip it."""

    id: str
    label: str
    number: int = 0
    kind: str = DO
    unit: str = ""
    initial: float = 0.0
    edges: list = field(default_factory=list)
    device: Device | None = None
    _plan: object = field(default=None, repr=False, compare=False)

    def copy(self):
        return Line(self.id, self.label, self.number, self.kind, self.unit,
                    self.initial, [edge.copy() for edge in self.edges],
                    self.device.copy() if self.device else None)


@dataclass
class Segment:
    """A stretch between two edges: what both the capsules and the table show."""

    start_ns: float
    end_ns: float
    value: float


@dataclass
class Plan:
    name: str = "时序"
    span_ns: float = 1_000_000.0
    resolution_ns: float = 1.0
    lines: list = field(default_factory=list)
    form: str = "table"

    # -- lookups ----------------------------------------------------------- #
    def line(self, line_id):
        return next((item for item in self.lines if item.id == line_id), None)

    def edge(self, edge_id):
        for line in self.lines:
            for edge in line.edges:
                if edge.id == edge_id:
                    return edge
        return None

    def edge_line(self, edge_id):
        for line in self.lines:
            if any(edge.id == edge_id for edge in line.edges):
                return line
        return None

    # -- resolution -------------------------------------------------------- #
    def resolve(self):
        """Every edge as an absolute time; references walk the chain, cycles fail."""
        times = {}

        def walk(edge, stack):
            if edge.id in times:
                return times[edge.id]
            if edge.id in stack:
                raise TimingError("边沿的引用成环了", f"edge[{edge.id}]")
            if edge.is_relative:
                if edge.ref == T0:
                    base = 0.0
                else:
                    target = self.edge(edge.ref)
                    if target is None:
                        raise TimingError(f"引用了不存在的边沿 {edge.ref}",
                                          f"edge[{edge.id}].ref")
                    base = walk(target, stack + (edge.id,))
                value = base + float(edge.delay)
            else:
                value = float(edge.at or 0.0)
            times[edge.id] = value
            return value

        for line in self.lines:
            for edge in line.edges:
                walk(edge, ())
        return times

    def segments(self, line_or_id=None):
        """Lines as stretches between resolved edges; the UI draws these."""
        times = self.resolve()
        targets = [line_or_id] if line_or_id is not None else self.lines
        result = {}
        for item in targets:
            line = self.line(item) if isinstance(item, str) else item
            if line is None:
                continue
            ordered = sorted(line.edges, key=lambda edge: times[edge.id])
            rows = []
            level = float(line.initial)
            previous = 0.0
            for edge in ordered:
                moment = times[edge.id]
                if moment > previous:
                    rows.append(Segment(previous, moment, level))
                level = float(edge.value)
                previous = moment
            if previous < self.span_ns:
                rows.append(Segment(previous, float(self.span_ns), level))
            result[line.id] = rows
        return result

    def boundaries(self):
        """Every distinct absolute edge time: the table columns."""
        times = sorted(set(self.resolve().values()))
        values = [0.0] + [moment for moment in times if 0.0 < moment < self.span_ns]
        return values + [float(self.span_ns)]

    # -- checks ------------------------------------------------------------ #
    def check(self):
        if self.span_ns <= 0:
            raise TimingError("时间跨度必须为正", "plan.span_ns")
        if self.resolution_ns <= 0:
            raise TimingError("分辨率必须为正", "plan.resolution_ns")
        seen = set()
        for line in self.lines:
            if line.id in seen:
                raise TimingError(f"通道 ID 重复 {line.id}", f"line[{line.id}]")
            seen.add(line.id)
        ids = set()
        for line in self.lines:
            for edge in line.edges:
                if edge.id in ids:
                    raise TimingError(f"边沿 ID 重复 {edge.id}", f"edge[{edge.id}]")
                ids.add(edge.id)
        times = self.resolve()
        for line in self.lines:
            previous = None
            for edge in sorted(line.edges, key=lambda item: times[item.id]):
                moment = times[edge.id]
                if moment < 0 or moment > self.span_ns:
                    raise TimingError("边沿超出时间跨度", f"edge[{edge.id}]")
                previous = moment
            if line.device is not None:
                for parameter in line.device.params:
                    parameter.check(f"line[{line.id}].device")
        return self

    # -- edits (pure) ------------------------------------------------------ #
    def with_edge_time(self, edge_id, time_ns):
        """Move an edge. A constrained edge carries its relation group with it, so the
        distances that bind the group never change; only the distance field can edit them."""
        def edit(plan):
            edge = plan.edge(edge_id)
            if edge is None:
                raise TimingError(f"没有边沿 {edge_id}", f"edge[{edge_id}]")
            times = plan.resolve()
            delta = float(time_ns) - times[edge_id]
            anchor, seen = edge, set()
            while anchor.is_relative:
                if anchor.id in seen:
                    raise TimingError("边沿的引用成环了", f"edge[{edge_id}]")
                seen.add(anchor.id)
                if not anchor.ref or anchor.ref == T0:
                    anchor.delay += delta
                    return
                parent = plan.edge(anchor.ref)
                if parent is None:
                    raise TimingError(f"引用了不存在的边沿 {anchor.ref}",
                                      f"edge[{anchor.id}].ref")
                anchor = parent
            anchor.at = float(anchor.at or 0.0) + delta
        return self._edit(edit)

    def with_edge_absolute(self, edge_id, time_ns):
        """Resolve a relative edge into an absolute time (drops the relation)."""
        def edit(plan):
            edge = plan.edge(edge_id)
            if edge is None:
                raise TimingError(f"没有边沿 {edge_id}", f"edge[{edge_id}]")
            edge.at, edge.ref, edge.delay = float(time_ns), "", 0.0
        return self._edit(edit)

    def with_relation(self, edge_id, ref, delay_ns):
        """Make one edge follow another: the relation is the point, not the time."""
        def edit(plan):
            edge = plan.edge(edge_id)
            if edge is None:
                raise TimingError(f"没有边沿 {edge_id}", f"edge[{edge_id}]")
            if ref and ref != T0 and plan.edge(ref) is None:
                raise TimingError(f"引用了不存在的边沿 {ref}", f"edge[{edge_id}].ref")
            if ref == edge_id:
                raise TimingError("边沿不能参考自己", f"edge[{edge_id}].ref")
            edge.ref = "" if not ref else ref
            edge.delay = float(delay_ns)
            if not edge.ref:
                edge.at = float(edge.at or 0.0)
        return self._edit(edit)

    def with_edge(self, line_id, at_ns, value=1.0, ref="", delay_ns=0.0):
        def edit(plan):
            line = plan.line(line_id)
            if line is None:
                raise TimingError(f"没有通道 {line_id}", f"line[{line_id}]")
            index = 1
            while plan.edge(f"{line_id}:{index}") is not None:
                index += 1
            plan.lines[plan.lines.index(line)].edges.append(
                Edge(f"{line_id}:{index}", float(value), None if ref else float(at_ns),
                     ref, float(delay_ns)))
        return self._edit(edit)

    def without_edge(self, edge_id):
        def edit(plan):
            for line in plan.lines:
                if any(edge.id == edge_id for edge in line.edges):
                    line.edges = [edge for edge in line.edges if edge.id != edge_id]
                    return
            raise TimingError(f"没有边沿 {edge_id}", f"edge[{edge_id}]")
        return self._edit(edit)

    def with_cell(self, line_id, start_ns, end_ns, on):
        """Table semantics: paint one cell on or off, its neighbours keep their levels."""
        def edit(plan):
            line = plan.line(line_id)
            if line is None:
                raise TimingError(f"没有通道 {line_id}", f"line[{line_id}]")
            start, end = sorted((float(start_ns), float(end_ns)))
            if end <= start:
                raise TimingError("格子需要正的宽度", f"line[{line_id}]")
            times = plan.resolve()
            previous = _level_at(plan, line, start - 1e-9) if start > 0 else float(line.initial)
            following = _level_at(plan, line, end)
            target = _default_level(plan, line, start) if on else float(line.initial)
            at_start, at_end = [], []
            for edge in list(line.edges):
                moment = times[edge.id]
                if abs(moment - start) < 1e-9:
                    at_start.append(edge)
                elif abs(moment - end) < 1e-9:
                    at_end.append(edge)
            if start == 0:
                line.initial = target
            else:
                _set_boundary(line, start, target, previous, at_start)
            _set_boundary(line, end, following, target, at_end)
        return self._edit(edit)

    def with_column(self, index, duration_ns):
        """Table semantics: one column gets longer; every edge after it shifts."""
        def edit(plan):
            edges = plan.boundaries()
            if not 0 <= index < len(edges) - 1:
                raise TimingError("没有这一列", f"column[{index}]")
            delta = float(duration_ns) - (edges[index + 1] - edges[index])
            if delta == 0:
                return
            if edges[index + 1] + delta <= edges[index]:
                raise TimingError("这一列会被压没", f"column[{index}]")
            cut = edges[index + 1]
            plan.span_ns += delta
            times = plan.resolve()
            for line in plan.lines:
                for edge in line.edges:
                    if times[edge.id] >= cut:
                        if edge.is_relative:
                            edge.delay += delta
                        else:
                            edge.at = float(edge.at or 0.0) + delta
        return self._edit(edit)

    def with_param(self, line_id, key, value):
        def edit(plan):
            line = plan.line(line_id)
            if line is None or line.device is None:
                raise TimingError("这条线上没有设备", f"line[{line_id}]")
            parameter = line.device.param(key)
            if parameter is None:
                raise TimingError(f"设备没有参数 {key}", f"line[{line_id}].{key}")
            parameter.value = value
        return self._edit(edit)

    def with_device(self, line_id, device):
        def edit(plan):
            plan.line(line_id).device = device
        return self._edit(edit)

    # -- plumbing ---------------------------------------------------------- #
    def _edit(self, change):
        draft = self.copy()
        change(draft)
        draft.check()          # validate the edit as asked, before normalising
        draft._drop_redundant()
        draft.check()
        return draft

    def _drop_redundant(self):
        """An edge that changes nothing is not an edge - unless something refers to it."""
        try:
            times = self.resolve()
        except TimingError:
            return
        referenced = {edge.ref for line in self.lines for edge in line.edges if edge.ref}
        for line in self.lines:
            # same tick: the last one wins; the others are duplicates
            ordered = sorted(line.edges, key=lambda item: times[item.id])
            collapsed = []
            for edge in ordered:
                if collapsed and abs(times[collapsed[-1].id] - times[edge.id]) < 1e-9:
                    if collapsed[-1].id in referenced:
                        collapsed.append(edge)
                    else:
                        collapsed[-1] = edge
                else:
                    collapsed.append(edge)
            keep = []
            current = float(line.initial)
            for edge in collapsed:
                if (abs(float(edge.value) - current) < 1e-12
                        and edge.id not in referenced):
                    continue
                keep.append(edge)
                current = float(edge.value)
            line.edges = keep

    def copy(self):
        plan = Plan(self.name, self.span_ns, self.resolution_ns,
                    [line.copy() for line in self.lines], self.form)
        for line in plan.lines:
            line._plan = plan
        return plan

    def with_form(self, form):
        if form not in ("table", "edges"):
            raise TimingError("文档形态应为 table 或 edges", "plan.form")
        plan = self.copy()
        plan.form = form
        return plan

    def relations(self):
        return [(line, edge) for line in self.lines for edge in line.edges if edge.is_relative]

    def without_relations(self):
        """Resolve every relation into an absolute instant; the level function is unchanged."""
        def edit(plan):
            times = plan.resolve()
            for line in plan.lines:
                for edge in line.edges:
                    if edge.is_relative:
                        edge.at = times[edge.id]
                        edge.ref, edge.delay = "", 0.0
        return self._edit(edit)

    def __post_init__(self):
        for line in self.lines:
            line._plan = self

@dataclass
class Interval:
    """What a segment looks like once resolved: the widget draws and drags these."""

    start_ns: float
    end_ns: float
    value: float = 1.0

    def copy(self):
        return Interval(self.start_ns, self.end_ns, self.value)


def _line_intervals(plan, line, times=None):
    """Derived segments as intervals, carrying the edge ids that bound them."""
    times = times or plan.resolve()
    ordered = sorted(line.edges, key=lambda edge: times[edge.id])
    rows = []
    level = float(line.initial)
    previous = 0.0
    start_edge = None
    for edge in ordered:
        moment = times[edge.id]
        if moment > previous and abs(level - float(line.initial)) > 1e-12:
            window = Interval(previous, moment, level)
            window.start_edge = start_edge.id if start_edge else ""
            window.end_edge = edge.id
            rows.append(window)
        level = float(edge.value)
        previous = moment
        start_edge = edge
    if previous < plan.span_ns and abs(level - float(line.initial)) > 1e-12:
        window = Interval(previous, float(plan.span_ns), level)
        window.start_edge = start_edge.id if start_edge else ""
        window.end_edge = ""
        rows.append(window)
    return rows


def _install_interval_api():
    """The widget talks intervals; underneath every edit is an edge edit."""

    def sorted_intervals(self):
        plan = getattr(self, "_plan", None)
        if plan is None:
            return []
        return _line_intervals(plan, self)

    Line.sorted_intervals = sorted_intervals

    def intervals(self):
        return {line.id: _line_intervals(self, line) for line in self.lines}

    def with_interval(self, line_id, start_ns, end_ns, value=None):
        start, end = sorted((float(start_ns), float(end_ns)))
        line = self.line(line_id)
        if line is None:
            raise TimingError(f"没有通道 {line_id}", f"line[{line_id}]")
        level = _default_level(self, line, start) if value is None else float(value)
        return (self.with_edge(line_id, start, level)
                    .with_edge(line_id, end, line.initial))

    def with_interval_moved(self, line_id, index, start_ns, end_ns):
        windows = _line_intervals(self, self.line(line_id))
        if not 0 <= index < len(windows):
            raise TimingError("区间不存在", f"line[{line_id}]")
        window = windows[index]
        plan = self
        if window.start_edge:
            plan = plan.with_edge_time(window.start_edge, start_ns)
        elif start_ns > 0:
            plan = plan.with_edge(line_id, start_ns, window.value)
        if window.end_edge:
            plan = plan.with_edge_time(window.end_edge, end_ns)
        elif end_ns < self.span_ns:
            plan = plan.with_edge(line_id, end_ns, self.line(line_id).initial)
        return plan

    def without_interval(self, line_id, index):
        windows = _line_intervals(self, self.line(line_id))
        if not 0 <= index < len(windows):
            raise TimingError("区间不存在", f"line[{line_id}]")
        window = windows[index]
        doomed = {edge_id for edge_id in (window.start_edge, window.end_edge) if edge_id}

        def edit(plan):
            line = plan.line(line_id)
            line.edges = [edge for edge in line.edges if edge.id not in doomed]

        return self._edit(edit)

    def segment_bounds(self, line_id, index):
        windows = _line_intervals(self, self.line(line_id))
        if not 0 <= index < len(windows):
            return None
        return windows[index]

    Plan.intervals = intervals
    Plan.with_interval = with_interval
    Plan.with_interval_moved = with_interval_moved
    Plan.without_interval = without_interval
    Plan.segment_bounds = segment_bounds


_install_interval_api()

def _merged(self):
    """Drop edges that do not change the level: a step of zero height is not an edge."""
    times = self.resolve()
    for line in self.lines:
        keep = []
        current = float(line.initial)
        for edge in sorted(line.edges, key=lambda item: times[item.id]):
            if abs(float(edge.value) - current) < 1e-12:
                continue
            keep.append(edge)
            current = float(edge.value)
        line.edges = keep
    return self


Plan.merged = _merged

def _level_at(plan, line, moment):
    """The level one line holds at an instant, before any edge that lands on it."""
    times = plan.resolve()
    value = float(line.initial)
    for edge in sorted(line.edges, key=lambda item: times[item.id]):
        if times[edge.id] <= moment:
            value = float(edge.value)
        else:
            break
    return value


def _set_boundary(line, tick, want, current, existing):
    """One cell boundary: drop it, retarget it, or create it."""
    if abs(float(want) - float(current)) < 1e-12:
        line.edges = [edge for edge in line.edges if edge not in existing]
    elif existing:
        for edge in existing:
            edge.value = float(want)
    else:
        _append_edge(line._plan, line.id, tick, want)


def _default_level(plan, line, start_ns):
    """What "on" means for this line: 1 for digital, the last value for analog."""
    if line.kind == DO:
        return 1.0
    earlier = [window.value for window in _line_intervals(plan, line)
               if window.end_ns <= start_ns]
    return earlier[-1] if earlier else 1.0


def _step_durations(self):
    edges = self.boundaries()
    return [right - left for left, right in zip(edges, edges[1:])]


Plan.step_durations = _step_durations

def _append_edge(plan, line_id, at_ns, value, ref="", delay_ns=0.0):
    line = plan.line(line_id)
    if line is None:
        raise TimingError(f"没有通道 {line_id}", f"line[{line_id}]")
    index = 1
    while any(edge.id == f"{line_id}:{index}" for edge in line.edges):
        index += 1
    line.edges.append(Edge(f"{line_id}:{index}", float(value),
                           None if ref else float(at_ns), ref, float(delay_ns)))
