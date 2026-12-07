"""Plan -> TTL pattern. The pattern model is the machine's language; edges resolve into it."""
from __future__ import annotations

from .pattern_model import (ANALOG, DIGITAL, TTLPattern, Channel as PatternChannel,
                            Edge as PatternEdge, Timebase)

from .model import AO, TimingError


def initial_level(line, plan):
    """The level at t=0: an edge there decides it, not the resting value."""
    times = plan.resolve()
    level = float(line.initial)
    for edge in line.edges:
        if abs(times[edge.id]) < 1e-9:
            level = float(edge.value)
    return level


def edges_of(line, plan):
    """Level changes of one line as (tick, value), deduped and ordered."""
    resolution = max(1e-9, float(plan.resolution_ns))
    window = max(1, int(round(plan.span_ns / resolution)))
    times = plan.resolve()
    current = initial_level(line, plan)
    collapsed = []
    for edge in sorted(line.edges, key=lambda item: times[item.id]):
        tick = int(round(times[edge.id] / resolution))
        value = float(edge.value)
        if collapsed and collapsed[-1][0] == tick:
            collapsed[-1] = (tick, value)
        else:
            collapsed.append((tick, value))
    points = []
    for tick, value in collapsed:
        if tick == 0:
            current = value
            continue
        if value == current:
            continue
        if tick >= window:
            break
        points.append((tick, value))
        current = value
    return points


def to_pattern(plan, name=""):
    """The plan as a TTL pattern; references resolve here, once."""
    plan.check()
    resolution = max(1e-9, float(plan.resolution_ns))
    window = max(1, int(round(plan.span_ns / resolution)))
    pattern = TTLPattern(timebase=Timebase(unit_ps=int(resolution * 1000)), window=window)
    for line in plan.lines:
        entry = PatternChannel(id=line.id,
                               kind=ANALOG if line.kind == AO else DIGITAL,
                               name=line.label, initial_value=initial_level(line, plan))
        for tick, value in edges_of(line, plan):
            entry.edges.append(PatternEdge(entry.new_edge_id(), value, at=tick))
        pattern.channels.append(entry)
    marks = set()
    for moment in plan.boundaries():
        tick = int(round(moment / resolution))
        if 0 < tick < window:
            marks.add(tick)
    pattern.markers = sorted(marks)
    try:
        pattern.validate()
    except Exception as exc:
        raise TimingError(f"这份计划编译不成图案：{exc}", "plan") from exc
    return pattern


def level_at(line, plan, time_ns):
    """What the line is doing at one moment - used by previews and tests."""
    level = float(line.initial)
    times = plan.resolve()
    for edge in sorted(line.edges, key=lambda item: times[item.id]):
        if times[edge.id] <= time_ns:
            level = float(edge.value)
    return level
