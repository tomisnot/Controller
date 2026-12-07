"""Bridge between the workspace document and ctrl.ttl_pattern.

The pattern model already knows how to describe "a channel = initial value + ordered
edges, cut into segments by markers"; the workspace document keeps the same thing as
steps. This module converts one way and back, so the timing page can use the real
TTLPatternEditor instead of a second table.

Two things the document can express and the pattern cannot: a level that changes at
t=0 (the pattern folds it into the initial value) and a zero-length step (two edges at
the same tick; the later one wins). Both are folded here, not silently dropped.
"""
from __future__ import annotations

from ctrl.ttl_pattern.model import ANALOG, DIGITAL, TTLPattern, Channel as PatternChannel
from ctrl.ttl_pattern.model import Edge, Timebase


def capability_for(block):
    """What this timing device can express, taken from its own channel declaration."""
    from ctrl.ttl_pattern.capabilities import Capability
    digital, analog = [], []
    low, high = 0.0, 0.0
    for channel in block.channels:
        if channel.unit:
            analog.append(channel.id)
            values = [channel.initial] + [float(step.get("value", channel.initial))
                                          for step in channel.steps]
            low, high = min([low] + values), max([high] + values)
        else:
            digital.append(channel.id)
    return Capability(
        name=block.name, unit_ps=int(max(1.0, float(block.resolution_ns)) * 1000),
        digital_channel_ids=tuple(digital), analog_channel_ids=tuple(analog),
        max_edges_per_channel=10000,
        analog_range_v=(min(low, -10.0), max(high, 10.0)),
        analog_resolution_v=0.01)

def block_to_pattern(block):
    """A timing block as a TTLPattern: same channels, same levels, same step cuts."""
    if not block.channels:
        return None
    resolution = max(1.0, float(block.resolution_ns))
    total_ns = sum(block.channels[0].durations_ns) or float(block.duration_ns)
    window = max(1, int(round(total_ns / resolution)))
    pattern = TTLPattern(window=window, timebase=Timebase(unit_ps=int(resolution * 1000)))
    for channel in block.channels:
        kind = ANALOG if channel.unit else DIGITAL
        at, points = 0.0, []
        for duration, step in zip(channel.durations_ns, channel.steps):
            points.append((int(round(at / resolution)),
                           float(step.get("value", channel.initial))))
            at += duration
        # A tick can hold several steps (zero-length ones); the last value wins.
        grouped = []
        for tick, value in points:
            if grouped and grouped[-1][0] == tick:
                grouped[-1] = (tick, value)
            else:
                grouped.append((tick, value))
        initial = grouped[0][1] if grouped else float(channel.initial)
        edges, current = [], initial
        for tick, value in grouped:
            if tick <= 0 or value == current:
                continue
            edges.append((tick, value))
            current = value
        entry = PatternChannel(id=channel.id, kind=kind, name=channel.name,
                               initial_value=initial)
        for tick, value in edges:
            if 0 < tick < window:
                entry.edges.append(Edge(entry.new_edge_id(), value, at=tick))
        pattern.channels.append(entry)
    at = 0.0
    for duration in block.channels[0].durations_ns:
        at += duration
        tick = int(round(at / resolution))
        if 0 < tick < window:
            pattern.markers.append(tick)
    try:
        pattern.validate()
    except Exception:
        return None
    return pattern


def steps_from_pattern(block, pattern):
    """Segments back to (durations, {channel: values}) for the whole timing block."""
    resolution = max(1.0, float(block.resolution_ns))
    segments = pattern.segments()
    if not segments:
        return None
    durations = [max(0.0, (item["end"] - item["start"]) * resolution) for item in segments]
    values = {}
    for channel in block.channels:
        values[channel.id] = [item["values"].get(channel.id, channel.initial)
                              for item in segments]
    return durations, values

