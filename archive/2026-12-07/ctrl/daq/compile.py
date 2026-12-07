"""Plan -> signal. The TTL pattern model is the machine's own language; this makes it."""
from __future__ import annotations

from ctrl.ttl_pattern.model import (ANALOG, DIGITAL, TTLPattern, Channel as PatternChannel,
                                    Edge, Timebase)

from .model import AO, DaqError


def initial_level(line):
    """The level at t=0: an interval starting there decides it, not the resting value."""
    for interval in line.sorted_intervals():
        if interval.start_ns <= 0 < interval.end_ns:
            return float(interval.value)
    return float(line.initial)


def edges_of(line, plan):
    """Every level change of one line, as (tick, value), deduped and ordered."""
    resolution = max(1e-9, float(plan.resolution_ns))
    window = max(1, int(round(plan.span_ns / resolution)))
    points = []
    for interval in line.sorted_intervals():
        points.append((int(round(interval.start_ns / resolution)), float(interval.value)))
        points.append((int(round(interval.end_ns / resolution)), float(line.initial)))
    points.sort(key=lambda item: item[0])
    collapsed = []
    for tick, value in points:
        if collapsed and collapsed[-1][0] == tick:
            collapsed[-1] = (tick, value)
        else:
            collapsed.append((tick, value))
    edges, current = [], initial_level(line)
    for tick, value in collapsed:
        if tick <= 0 or value == current:
            continue
        if tick >= window:
            break
        edges.append((tick, value))
        current = value
    return edges


def to_pattern(plan, name=""):
    """The plan as a TTL pattern; validation failures come back as DaqError."""
    plan.check()
    resolution = max(1e-9, float(plan.resolution_ns))
    window = max(1, int(round(plan.span_ns / resolution)))
    pattern = TTLPattern(timebase=Timebase(unit_ps=int(resolution * 1000)), window=window)
    for line in plan.lines:
        entry = PatternChannel(id=line.id,
                               kind=ANALOG if line.kind == AO else DIGITAL,
                               name=line.label, initial_value=initial_level(line))
        for tick, value in edges_of(line, plan):
            entry.edges.append(Edge(entry.new_edge_id(), value, at=tick))
        pattern.channels.append(entry)
    marks = set()
    for line in plan.lines:
        for interval in line.intervals:
            for edge in (interval.start_ns, interval.end_ns):
                tick = int(round(edge / resolution))
                if 0 < tick < window:
                    marks.add(tick)
    pattern.markers = sorted(marks)
    try:
        pattern.validate()
    except Exception as exc:
        raise DaqError(f"这份计划编译不成图案：{exc}", "plan") from exc
    return pattern


def level_at(line, plan, time_ns):
    """What the line is doing at one moment - used by previews and tests."""
    level = float(line.initial)
    for interval in line.sorted_intervals():
        if interval.start_ns <= time_ns < interval.end_ns:
            level = float(interval.value)
    return level
