"""Pure model of a multi-channel level pattern: digital (0/1) and analog (volts).

The model answers one question per channel: *what is the output value at every
instant?*  It is fully specified by

    timebase (unit + optional origin) + window
    + per channel: kind + initial value + ordered transitions

Digital transitions carry 0/1, analog transitions carry a voltage ("台阶": at
that instant the output becomes this value).  A transition is either absolute
(``at``) or relative to another transition (``ref`` + ``delay``); the relative
form is what delay-generator style hardware needs.

No device, no Qt, no I/O.  Every edit goes through a "copy -> validate ->
commit" transaction so a rejected edit never corrupts the document.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

DIGITAL = "digital"
ANALOG = "analog"
KINDS = (DIGITAL, ANALOG)
DIGITAL_LEVELS = (0, 1)
DEFAULT_UNIT_PS = 1000  # 1 ns


class PatternError(ValueError):
    """An edit that would produce an invalid pattern."""

    def __init__(self, message: str, path: str = ""):
        super().__init__(message)
        self.path = path


class CycleError(PatternError):
    """A reference chain that never reaches an absolute transition."""


@dataclass(frozen=True)
class Issue:
    path: str
    message: str
    severity: str = "error"  # "error" | "warning"


# --------------------------------------------------------------------------- #
# time base
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Timebase:
    """One tick = ``unit_ps`` picoseconds; ``origin`` stays unset until a host binds it."""

    unit_ps: int = DEFAULT_UNIT_PS
    origin: str | None = None

    def __post_init__(self) -> None:
        if int(self.unit_ps) <= 0:
            raise PatternError("timebase unit must be positive", "timebase.unit_ps")

    @property
    def unit_ns(self) -> float:
        return self.unit_ps / 1000.0

    @property
    def unit_label(self) -> str:
        if self.unit_ps >= 1_000_000:
            return f"{self.unit_ps / 1_000_000:g} µs"
        if self.unit_ps >= 1000:
            return f"{self.unit_ps / 1000:g} ns"
        return f"{self.unit_ps:g} ps"

    def to_ns(self, ticks: float) -> float:
        return ticks * self.unit_ps / 1000.0

    def to_ticks(self, nanoseconds: float) -> int:
        return int(round(nanoseconds * 1000.0 / self.unit_ps))

    def format(self, ticks: float) -> str:
        """Human value in the most natural unit for this magnitude."""
        if ticks == 0:
            return "0"
        value = ticks * self.unit_ps
        if abs(value) >= 1_000_000:
            return f"{value / 1_000_000:g} µs"
        if abs(value) >= 1000:
            return f"{value / 1000:g} ns"
        return f"{value:g} ps"


# --------------------------------------------------------------------------- #
# document nodes
# --------------------------------------------------------------------------- #
@dataclass
class Edge:
    """One transition; ``at`` XOR (``ref``, ``delay``); ``value`` is the new level/voltage."""

    id: str
    value: float
    at: int | None = None
    ref: str | None = None
    delay: int | None = None

    @property
    def is_relative(self) -> bool:
        return self.ref is not None

    def copy(self) -> "Edge":
        return Edge(self.id, self.value, self.at, self.ref, self.delay)

    def to_dict(self) -> dict:
        data = {"id": self.id, "value": _number_out(self.value)}
        if self.ref is None:
            data["at"] = int(self.at) if self.at is not None else 0
        else:
            data["ref"] = self.ref
            data["delay"] = int(self.delay) if self.delay is not None else 0
        return data


@dataclass
class Channel:
    """One output: digital (0/1 levels) or analog (voltage steps)."""

    id: str
    kind: str = DIGITAL
    name: str = ""
    initial_value: float = 0
    edges: list[Edge] = field(default_factory=list)
    next_index: int = 0

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise PatternError(f"未知通道类型：{self.kind}", f"channel[{self.id}].kind")
        self.initial_value = _coerce_value(self.kind, self.initial_value)

    @property
    def is_analog(self) -> bool:
        return self.kind == ANALOG

    @property
    def initial_level(self) -> int:
        return int(round(float(self.initial_value)))

    def copy(self) -> "Channel":
        return Channel(self.id, self.kind, self.name, self.initial_value,
                       [edge.copy() for edge in self.edges], self.next_index)

    def new_edge_id(self) -> str:
        edge_id = f"{self.id}:{self.next_index}"
        self.next_index += 1
        return edge_id


@dataclass
class Dimension:
    """A drawn annotation. ``link`` mirrors a real edge->edge relation, ``note`` is inert."""

    kind: str
    a: str
    b: str
    label: str = ""

    def copy(self) -> "Dimension":
        return Dimension(self.kind, self.a, self.b, self.label)


# --------------------------------------------------------------------------- #
# pattern
# --------------------------------------------------------------------------- #
@dataclass
class TTLPattern:
    timebase: Timebase = field(default_factory=Timebase)
    window: int = 1000
    channels: list[Channel] = field(default_factory=list)
    dimensions: list[Dimension] = field(default_factory=list)
    markers: list[int] = field(default_factory=list)  # authoring boundaries, no value change

    # -- construction ------------------------------------------------------ #
    @classmethod
    def blank(cls, digital: Sequence[str] = (), analog: Sequence[str] = (),
              window: int = 1000, timebase: Timebase | None = None) -> "TTLPattern":
        pattern = cls(timebase=timebase or Timebase(), window=max(1, int(window)))
        for channel_id in digital:
            pattern.channels.append(Channel(id=channel_id, kind=DIGITAL, name=channel_id))
        for channel_id in analog:
            pattern.channels.append(Channel(id=channel_id, kind=ANALOG, name=channel_id))
        pattern.validate()
        return pattern

    def copy(self) -> "TTLPattern":
        return TTLPattern(self.timebase, self.window,
                          [channel.copy() for channel in self.channels],
                          [dimension.copy() for dimension in self.dimensions],
                          list(self.markers))

    # -- lookups ----------------------------------------------------------- #
    def channel(self, channel_id: str) -> Channel:
        for channel in self.channels:
            if channel.id == channel_id:
                return channel
        raise PatternError(f"未知通道：{channel_id}", "channels")

    def channel_index(self, channel_id: str) -> int:
        for index, channel in enumerate(self.channels):
            if channel.id == channel_id:
                return index
        raise PatternError(f"未知通道：{channel_id}", "channels")

    def channels_of(self, kind: str) -> list[Channel]:
        return [channel for channel in self.channels if channel.kind == kind]

    def find_edge(self, edge_id: str) -> tuple[Channel, Edge]:
        for channel in self.channels:
            for edge in channel.edges:
                if edge.id == edge_id:
                    return channel, edge
        raise PatternError(f"未知边沿：{edge_id}", "edges")

    def edge_ids(self) -> list[str]:
        return [edge.id for channel in self.channels for edge in channel.edges]

    # -- resolution -------------------------------------------------------- #
    def resolve(self) -> dict[str, int]:
        """edge id -> absolute tick. Raises CycleError on a reference loop."""
        resolved: dict[str, int] = {}
        for channel in self.channels:
            for edge in channel.edges:
                self._resolve_edge(edge.id, (), resolved)
        return resolved

    def _resolve_edge(self, edge_id: str, stack: tuple[str, ...],
                      resolved: dict[str, int]) -> int:
        if edge_id in resolved:
            return resolved[edge_id]
        if edge_id in stack:
            chain = " -> ".join(stack + (edge_id,))
            raise CycleError(f"引用成环：{chain}", f"edge[{edge_id}]")
        _, edge = self.find_edge(edge_id)
        if edge.ref is None:
            if edge.at is None:
                raise PatternError(f"边沿 {edge_id} 既没有时刻也没有引用",
                                   f"edge[{edge_id}]")
            value = int(edge.at)
        else:
            if edge.delay is None:
                raise PatternError(f"边沿 {edge_id} 是相对引用但没有延时",
                                   f"edge[{edge_id}]")
            value = self._resolve_edge(edge.ref, stack + (edge_id,), resolved) + int(edge.delay)
        resolved[edge_id] = value
        return value

    def absolute_edges(self, channel_id: str) -> list[tuple[int, float, Edge]]:
        """[(tick, value, edge)] sorted by time for one channel."""
        resolved = self.resolve()
        channel = self.channel(channel_id)
        rows = [(resolved[edge.id], float(edge.value), edge) for edge in channel.edges]
        rows.sort(key=lambda row: (row[0], row[1]))
        return rows

    def value_at(self, channel_id: str, tick: int) -> float:
        channel = self.channel(channel_id)
        value = float(channel.initial_value)
        for moment, new_value, _ in self.absolute_edges(channel_id):
            if moment <= tick:
                value = new_value
            else:
                break
        return value

    def level_at(self, channel_id: str, tick: int) -> int:
        """Digital convenience: the 0/1 level at ``tick``."""
        return int(round(self.value_at(channel_id, tick)))

    # -- derived views ----------------------------------------------------- #
    def boundaries(self) -> list[int]:
        """Every instant where any channel can change value, plus 0 and window."""
        moments = {0, int(self.window)}
        moments.update(moment for moment in self.markers
                       if 0 < moment < int(self.window))
        resolved = self.resolve()
        for channel in self.channels:
            for edge in channel.edges:
                moments.add(resolved[edge.id])
        return sorted(moments)

    def segments(self) -> list[dict]:
        """[{start, end, values: {channel_id: value}}] - the table view's data."""
        edges = self.boundaries()
        result = []
        for index in range(len(edges) - 1):
            start, end = edges[index], edges[index + 1]
            if end <= start:
                continue
            result.append({
                "start": start,
                "end": end,
                "values": {channel.id: self.value_at(channel.id, start)
                           for channel in self.channels},
            })
        return result

    def samples(self) -> dict[str, list]:
        """Per channel, one value per tick over [0, window)."""
        window = int(self.window)
        result: dict[str, list] = {}
        for channel in self.channels:
            values = [channel.initial_value] * window
            for moment, value, _ in self.absolute_edges(channel.id):
                if 0 <= moment < window:
                    for tick in range(moment, window):
                        values[tick] = value
            result[channel.id] = values
        return result

    def single_edges(self) -> dict[str, int]:
        """Single-transition compile (delay-generator style): one tick per channel."""
        result: dict[str, int] = {}
        for channel in self.channels:
            rows = self.absolute_edges(channel.id)
            if len(rows) != 1:
                raise PatternError(
                    f"通道 {channel.id} 需要恰好一个跳变，实际有 {len(rows)} 个",
                    f"channel[{channel.id}]")
            result[channel.id] = rows[0][0]
        return result

    def totals(self) -> dict:
        return {
            "window_ticks": int(self.window),
            "window_ns": self.timebase.to_ns(int(self.window)),
            "channel_count": len(self.channels),
            "digital_count": len(self.channels_of(DIGITAL)),
            "analog_count": len(self.channels_of(ANALOG)),
            "edge_count": len(self.edge_ids()),
            "max_edges_per_channel": max((len(channel.edges) for channel in self.channels),
                                         default=0),
        }

    # -- transactions ------------------------------------------------------ #
    def _mutate(self, edit) -> None:
        """Apply ``edit`` to a copy, validate, then commit. Rejected edits change nothing."""
        draft = self.copy()
        edit(draft)
        draft._normalize()
        draft.validate()
        self.timebase = draft.timebase
        self.window = draft.window
        self.channels = draft.channels
        self.dimensions = draft.dimensions
        self.markers = draft.markers

    def _normalize(self) -> None:
        """Sort/dedupe authoring markers and drop the ones outside the window."""
        self.markers = sorted({int(moment) for moment in self.markers
                               if 0 < int(moment) < int(self.window)})

    # -- structural edits -------------------------------------------------- #
    def set_window(self, ticks: int) -> None:
        ticks = int(ticks)
        if ticks <= 0:
            raise PatternError("窗口长度必须为正", "window")

        def edit(draft: TTLPattern) -> None:
            draft.window = ticks
        self._mutate(edit)

    def add_edge(self, channel_id: str, tick: int, value: float,
                 relative_to: str | None = None) -> str:
        """Insert a transition; returns its id. ``value`` is the value after it."""
        tick = int(tick)
        created: list[str] = []

        def edit(draft: TTLPattern) -> None:
            channel = draft.channel(channel_id)
            new_value = _coerce_value(channel.kind, value)
            edge_id = channel.new_edge_id()
            if relative_to is None:
                channel.edges.append(Edge(id=edge_id, value=new_value, at=tick))
            else:
                reference = draft._resolution_of(relative_to)
                channel.edges.append(Edge(id=edge_id, value=new_value, ref=relative_to,
                                          delay=tick - reference))
            created.append(edge_id)
        self._mutate(edit)
        return created[0]

    def _resolution_of(self, edge_id: str) -> int:
        return self.resolve()[edge_id]

    def remove_edge(self, edge_id: str) -> None:
        def edit(draft: TTLPattern) -> None:
            channel, edge = draft.find_edge(edge_id)
            channel.edges = [item for item in channel.edges if item is not edge]
            for other in draft.channels:
                for item in other.edges:
                    if item.ref == edge_id:
                        raise PatternError(
                            f"边沿 {item.id} 仍引用 {edge_id}，先解除引用",
                            f"edge[{item.id}]")
            draft.dimensions = [dim for dim in draft.dimensions
                                if edge_id not in (dim.a, dim.b)]
        self._mutate(edit)

    def set_edge_value(self, edge_id: str, value: float) -> None:
        """Change the value after one transition; neighbours must stay legal."""
        def edit(draft: TTLPattern) -> None:
            channel, edge = draft.find_edge(edge_id)
            edge.value = _coerce_value(channel.kind, value)
        self._mutate(edit)

    def move_edge(self, edge_id: str, tick: int, value: float | None = None) -> None:
        """Move a transition to a tick (and optionally to a new value)."""
        tick = int(tick)

        def edit(draft: TTLPattern) -> None:
            channel, edge = draft.find_edge(edge_id)
            if value is not None:
                edge.value = _coerce_value(channel.kind, value)
            if edge.ref is None:
                edge.at = tick
            else:
                reference = draft._resolution_of(edge.ref)
                edge.delay = tick - reference
        self._mutate(edit)

    def link_edges(self, upper: str, lower: str) -> None:
        """Make ``lower`` follow ``upper`` in time (lower.ref = upper, delay = t_b - t_a)."""
        if upper == lower:
            raise PatternError("边沿不能引用自己", "edges")

        def edit(draft: TTLPattern) -> None:
            resolved = draft.resolve()
            _, edge = draft.find_edge(lower)
            draft.find_edge(upper)
            edge.ref = upper
            edge.delay = resolved[lower] - resolved[upper]
        self._mutate(edit)

    def unlink_edge(self, edge_id: str) -> None:
        def edit(draft: TTLPattern) -> None:
            resolved = draft.resolve()
            _, edge = draft.find_edge(edge_id)
            if edge.ref is None:
                return
            edge.at = resolved[edge_id]
            edge.ref = None
            edge.delay = None
        self._mutate(edit)

    # -- per-cell edits (table view) --------------------------------------- #
    def set_initial_value(self, channel_id: str, value: float) -> None:
        def edit(draft: TTLPattern) -> None:
            channel = draft.channel(channel_id)
            channel.initial_value = _coerce_value(channel.kind, value)
        self._mutate(edit)

    def set_initial_level(self, channel_id: str, level: int) -> None:
        self.set_initial_value(channel_id, level)

    def toggle_cell(self, channel_id: str, segment_index: int) -> float:
        """Flip a digital cell; returns the new level."""
        segments = self.segments()
        if not 0 <= segment_index < len(segments):
            raise PatternError(f"段号超出范围：{segment_index}", "segments")
        current = segments[segment_index]["values"][channel_id]
        new_value = 0 if float(current) else 1
        self.set_cell(channel_id, segment_index, new_value)
        return float(new_value)

    def set_cell(self, channel_id: str, segment_index: int, value: float) -> None:
        """Paint one cell: that segment gets ``value``, neighbours keep theirs."""
        channel = self.channel(channel_id)
        new_value = _coerce_value(channel.kind, value)
        segments = self.segments()
        if not 0 <= segment_index < len(segments):
            raise PatternError(f"段号超出范围：{segment_index}", "segments")
        segment = segments[segment_index]
        start, end = int(segment["start"]), int(segment["end"])
        following = (segments[segment_index + 1]["values"][channel_id]
                     if segment_index + 1 < len(segments) else None)
        previous = (segments[segment_index - 1]["values"][channel_id]
                    if segment_index else float(channel.initial_value))
        resolved = self.resolve()

        def edit(draft: TTLPattern) -> None:
            target = draft.channel(channel_id)
            edges_at = {tick: [] for tick in (start, end)}
            for edge in target.edges:
                moment = resolved.get(edge.id)
                if moment in edges_at:
                    edges_at[moment].append(edge)

            def set_stage(tick: int, want: float, current: float) -> None:
                existing = edges_at[tick]
                if float(want) == float(current):
                    target.edges = [item for item in target.edges if item not in existing]
                elif existing:
                    for item in existing:
                        item.value = want
                else:
                    target.edges.append(Edge(id=target.new_edge_id(), value=want, at=tick))

            if start == 0:
                target.initial_value = new_value
            else:
                set_stage(start, new_value, previous)
            if following is not None and end > 0:
                set_stage(end, following, new_value)
        self._mutate(edit)

    # -- segment (column) edits -------------------------------------------- #
    def insert_segment(self, index: int, ticks: int | None = None) -> None:
        """Insert an empty segment *before* segment ``index`` and shift later edges."""
        segments = self.segments()
        if not 0 <= index <= len(segments):
            raise PatternError(f"段号超出范围：{index}", "segments")
        boundary = int(segments[index]["start"]) if index < len(segments) else int(self.window)
        length = int(ticks) if ticks else (
            int(segments[index]["end"]) - int(segments[index]["start"]) if index < len(segments) else 1)
        if length <= 0:
            raise PatternError("段长必须为正", "segments")

        def edit(draft: TTLPattern) -> None:
            draft._shift_from(boundary, length)
            draft.window += length
            draft.markers.extend([boundary, boundary + length])
        self._mutate(edit)

    def remove_segment(self, index: int) -> None:
        """Delete one segment: its value changes vanish, later edges move left."""
        segments = self.segments()
        if not 0 <= index < len(segments):
            raise PatternError(f"段号超出范围：{index}", "segments")
        if len(segments) <= 1:
            raise PatternError("至少保留一段", "segments")
        start = int(segments[index]["start"])
        length = int(segments[index]["end"]) - start

        def edit(draft: TTLPattern) -> None:
            resolved = draft.resolve()
            for channel in draft.channels:
                kept = []
                for edge in channel.edges:
                    moment = resolved[edge.id]
                    if moment == start and start != 0:
                        continue  # value change into the removed segment
                    if start < moment <= start + length:
                        _shift_edge(edge, start - moment)
                    kept.append(edge)
                channel.edges = kept
            draft._shift_from(start + length + 1, -length)
            draft.markers = [moment for moment in draft.markers
                             if not (start < moment <= start + length)]
            draft.window -= length
        self._mutate(edit)

    def set_segment_length(self, index: int, ticks: int) -> None:
        segments = self.segments()
        if not 0 <= index < len(segments):
            raise PatternError(f"段号超出范围：{index}", "segments")
        ticks = int(ticks)
        if ticks <= 0:
            raise PatternError("段长必须为正", "segments")
        old = int(segments[index]["end"]) - int(segments[index]["start"])
        delta = ticks - old
        if delta == 0:
            return
        boundary = int(segments[index]["end"])

        def edit(draft: TTLPattern) -> None:
            if boundary < draft.window:
                draft._shift_from(boundary, delta)
            draft.window += delta
        self._mutate(edit)

    def _shift_from(self, boundary: int, delta: int) -> None:
        """Move every edge at/after ``boundary`` by ``delta``, respecting references."""
        self.markers = [moment + delta if moment >= boundary else moment
                        for moment in self.markers]
        resolved = self.resolve()
        moving = {edge.id for channel in self.channels for edge in channel.edges
                  if resolved[edge.id] >= boundary}
        for channel in self.channels:
            for edge in channel.edges:
                if edge.id not in moving:
                    continue
                if edge.ref is None:
                    edge.at = int(edge.at) + delta
                elif edge.ref not in moving:
                    edge.delay = int(edge.delay) + delta

    # -- channel edits ------------------------------------------------------ #
    def invert_channel(self, channel_id: str) -> None:
        """Digital only: swap 0/1 everywhere, including the initial level."""
        def edit(draft: TTLPattern) -> None:
            channel = draft.channel(channel_id)
            if channel.is_analog:
                raise PatternError("只有数字通道支持反转",
                                   f"channel[{channel_id}]")
            channel.initial_value = 1 - int(channel.initial_value)
            for edge in channel.edges:
                edge.value = 1 - int(edge.value)
        self._mutate(edit)

    def clear_channel(self, channel_id: str) -> None:
        def edit(draft: TTLPattern) -> None:
            channel = draft.channel(channel_id)
            removed = {edge.id for edge in channel.edges}
            for other in draft.channels:
                for edge in other.edges:
                    if edge.ref in removed:
                        raise PatternError(
                            f"edge {edge.id} still references channel {channel_id}",
                            f"edge[{edge.id}]")
            channel.edges = []
            draft.dimensions = [dim for dim in draft.dimensions
                                if dim.a not in removed and dim.b not in removed]
        self._mutate(edit)

    # -- dimensions --------------------------------------------------------- #
    def add_note(self, a: str, b: str, label: str = "") -> None:
        def edit(draft: TTLPattern) -> None:
            draft.find_edge(a)
            draft.find_edge(b)
            draft.dimensions.append(Dimension("note", a, b, label))
        self._mutate(edit)

    def add_link(self, a: str, b: str) -> None:
        """Constraint dimension: b follows a in time, and the relation is stored on b."""
        self.link_edges(a, b)

        def edit(draft: TTLPattern) -> None:
            if not any(dim.kind == "link" and dim.a == a and dim.b == b
                       for dim in draft.dimensions):
                draft.dimensions.append(Dimension("link", a, b))
        self._mutate(edit)

    def remove_dimension(self, index: int) -> None:
        def edit(draft: TTLPattern) -> None:
            dimension = draft.dimensions[index]
            draft.dimensions.pop(index)
            if dimension.kind == "link":
                _, edge = draft.find_edge(dimension.b)
                if edge.ref == dimension.a:
                    resolved = draft.resolve()
                    edge.at = resolved[dimension.b]
                    edge.ref = None
                    edge.delay = None
        self._mutate(edit)

    # -- validation --------------------------------------------------------- #
    def validate(self) -> None:
        """Raise PatternError on the first problem; use ``issues`` for the full list."""
        self.resolve()  # a reference loop must surface as CycleError, not as a list entry
        problems = self.issues()
        errors = [item for item in problems if item.severity == "error"]
        if errors:
            first = errors[0]
            raise PatternError(first.message, first.path)

    def issues(self) -> list[Issue]:
        problems: list[Issue] = []
        if int(self.window) <= 0:
            problems.append(Issue("window", "窗口长度必须为正"))
            return problems
        if self.timebase.unit_ps <= 0:
            problems.append(Issue("timebase.unit_ps", "时间单位必须为正"))
        seen_channels: set[str] = set()
        for channel in self.channels:
            if channel.id in seen_channels:
                problems.append(Issue(f"channel[{channel.id}]", "通道 id 重复"))
            seen_channels.add(channel.id)
            if channel.kind not in KINDS:
                problems.append(Issue(f"channel[{channel.id}].kind", "未知通道类型"))
            try:
                _coerce_value(channel.kind, channel.initial_value)
            except PatternError as exc:
                problems.append(Issue(f"channel[{channel.id}].initial_value", str(exc)))
        try:
            resolved = self.resolve()
        except PatternError as exc:
            problems.append(Issue(exc.path or "edges", str(exc)))
            return problems

        seen_edges: set[str] = set()
        for channel in self.channels:
            rows = sorted(((resolved[edge.id], edge) for edge in channel.edges),
                          key=lambda row: row[0])
            previous_time = None
            previous_value = float(channel.initial_value)
            for moment, edge in rows:
                path = f"edge[{edge.id}]"
                if edge.id in seen_edges:
                    problems.append(Issue(path, "边沿 id 重复"))
                seen_edges.add(edge.id)
                try:
                    value = _coerce_value(channel.kind, edge.value)
                except PatternError as exc:
                    problems.append(Issue(path, str(exc)))
                    continue
                if moment == 0:
                    problems.append(Issue(path, "t=0 的边沿等于初始值，应改为初始值"))
                if moment < 0:
                    problems.append(Issue(path, f"边沿时刻为负（{moment} tick）"))
                if moment > int(self.window):
                    problems.append(Issue(path, "边沿超出窗口"))
                if previous_time is not None and moment == previous_time:
                    problems.append(Issue(path, "同一通道两个边沿落在同一时刻"))
                if previous_time is not None and moment < previous_time:
                    problems.append(Issue(path, "同一通道边沿时刻必须递增"))
                if float(value) == previous_value:
                    problems.append(Issue(path, "边沿不改变输出值（与前一个状态相同）"))
                previous_time = moment
                previous_value = float(value)
        for moment in self.markers:
            if not 0 < moment < int(self.window):
                problems.append(Issue("markers", f"分隔标记 {moment} 超出窗口"))
        for dimension in self.dimensions:
            if dimension.a not in seen_edges or dimension.b not in seen_edges:
                problems.append(Issue("dimensions", "标注引用了不存在的边沿"))
            if dimension.kind not in ("link", "note"):
                problems.append(Issue("dimensions", f"未知标注类型: {dimension.kind}"))
        return problems

    # -- persistence -------------------------------------------------------- #
    @classmethod
    def from_dict(cls, data: dict) -> "TTLPattern":
        from .spec import pattern_from_dict

        return pattern_from_dict(data)[0]

    def to_dict(self) -> dict:
        return {
            "format": "ttl-pattern",
            "version": 2,
            "timebase": {"unit_ps": self.timebase.unit_ps, "origin": self.timebase.origin},
            "window": int(self.window),
            "channels": [
                {
                    "id": channel.id,
                    "kind": channel.kind,
                    "name": channel.name,
                    "initial_value": _number_out(channel.initial_value),
                    "next_index": int(channel.next_index),
                    "edges": [edge.to_dict() for edge in channel.edges],
                }
                for channel in self.channels
            ],
            "dimensions": [
                {"kind": dim.kind, "a": dim.a, "b": dim.b, "label": dim.label}
                for dim in self.dimensions
            ],
            "markers": list(self.markers),
        }


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _coerce_value(kind: str, value) -> float:
    """Validate/normalise one transition value for the channel kind."""
    if isinstance(value, bool):
        raise PatternError("值必须是数字", "value")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise PatternError(f"值必须是数字，收到 {value!r}", "value") from exc
    if not math.isfinite(number):
        raise PatternError("值必须是有限数", "value")
    if kind == DIGITAL:
        if number not in DIGITAL_LEVELS:
            raise PatternError(f"数字通道的值只能是 0/1，收到 {number:g}", "value")
        return float(int(number))
    return number


def _number_out(value):
    """JSON-friendly number: ints stay ints so 0/1 documents read cleanly."""
    number = float(value)
    if number.is_integer():
        return int(number)
    return round(number, 9)


def _shift_edge(edge: Edge, delta: int) -> None:
    """Move one edge in place; relative edges keep their reference untouched."""
    if edge.ref is None:
        edge.at = int(edge.at) + delta
    else:
        edge.delay = int(edge.delay) + delta


def shift_to_origin(pattern: TTLPattern) -> tuple[TTLPattern, int]:
    """Copy shifted so the earliest edge sits at 0; returns the shift applied."""
    resolved = pattern.resolve()
    if not resolved:
        return pattern.copy(), 0
    earliest = min(resolved.values())
    if earliest >= 0:
        return pattern.copy(), 0
    shift = -earliest
    draft = pattern.copy()
    for channel in draft.channels:
        for edge in channel.edges:
            if edge.ref is None:
                edge.at = int(edge.at) + shift
    draft.window = int(pattern.window) + shift
    for channel in draft.channels:
        resolved = draft.resolve()
        at_zero = [edge for edge in channel.edges if resolved[edge.id] == 0]
        if at_zero:
            channel.initial_value = float(at_zero[0].value)
            channel.edges = [edge for edge in channel.edges if edge not in at_zero]
    draft.validate()
    return draft, shift
