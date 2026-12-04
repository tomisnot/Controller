"""Sample patterns for the demo and the checks.

They are *shapes*, not device data: a level grid (many digital channels, few
edges), an edge list (few channels, several pulses with references), a
single-transition pattern, and a mixed one with analog voltage steps.
"""
from __future__ import annotations

from .capabilities import Capability
from .model import TTLPattern

LEVEL_GRID_DURATIONS = [10, 10, 20, 5, 5, 30, 40, 40, 100, 50, 50,
                        20, 20, 10, 10, 200, 100, 100, 50, 50, 50]

LEVEL_GRID_NAMES = {
    0: "MOT", 2: "Rep_M", 4: "Raman", 6: "Trig_exp", 8: "AOM RB1",
    11: "AOM RB2", 13: "Champs_Bx", 15: "Camera", 18: "Pushout", 21: "Dummy",
}

LEVEL_GRID_INTERVALS = {
    0: ((0, 3),),
    2: ((3, 4),),
    4: ((4, 5),),
    6: ((5, 7),),
    8: ((7, 9),),
    11: ((8, 10),),
    13: ((10, 12),),
    15: ((12, 15),),
    18: ((15, 17),),
    21: ((0, 1), (19, 20)),
}


def _step_starts() -> list[int]:
    starts = [0]
    for duration in LEVEL_GRID_DURATIONS:
        starts.append(starts[-1] + duration)
    return starts


def level_grid_pattern(capability: Capability) -> TTLPattern:
    pattern = capability.make_pattern(window=sum(LEVEL_GRID_DURATIONS))
    starts = _step_starts()
    # keep every step boundary visible in the table, even where nothing changes
    pattern.markers = list(starts[1:-1])
    for channel, spans in LEVEL_GRID_INTERVALS.items():
        channel_id = pattern.channels[channel].id
        if channel in LEVEL_GRID_NAMES:
            pattern.channels[channel].name = LEVEL_GRID_NAMES[channel]
        for start_step, end_step in spans:
            start, end = starts[start_step], starts[end_step]
            if start == 0:
                pattern.set_initial_value(channel_id, 1)
            else:
                pattern.add_edge(channel_id, start, 1)
            if end < pattern.window:
                pattern.add_edge(channel_id, end, 0)
    return pattern


def edge_list_pattern(capability: Capability) -> TTLPattern:
    pattern = capability.make_pattern(window=600)
    names = ["EOM 420", "VSG", "AOM 1013", "AOM traps",
             "RS gate", "SP trig", "EOM addr", "Trig"]
    for index, name in enumerate(names[:len(pattern.channels)]):
        pattern.channels[index].name = name
    a = pattern.channels[0].id
    b = pattern.channels[1].id
    c = pattern.channels[2].id

    first = pattern.add_edge(a, 100, 1)
    second = pattern.add_edge(a, 160, 0)
    pattern.add_edge(a, 300, 1)
    pattern.add_edge(a, 360, 0)

    delay_in = pattern.add_edge(b, 110, 1)
    delay_out = pattern.add_edge(b, 150, 0)
    c_in = pattern.add_edge(c, 200, 1)
    pattern.add_edge(c, 260, 0)

    for index in range(3, len(pattern.channels)):
        channel_id = pattern.channels[index].id
        start = 60 + index * 24
        pattern.add_edge(channel_id, start, 1)
        pattern.add_edge(channel_id, start + 40, 0)

    pattern.add_link(first, delay_in)    # B starts 10 ns after A
    pattern.add_link(second, delay_out)  # B ends 10 ns before A falls
    pattern.add_note(first, c_in)        # measurement only: A rise -> C rise
    return pattern


def single_edge_pattern(capability: Capability) -> TTLPattern:
    pattern = capability.make_pattern(window=200_000)
    for index, channel in enumerate(pattern.channels):
        channel.name = f"trig {index}"
        pattern.add_edge(channel.id, (index + 1) * 15_000, 1)
    return pattern


def mixed_pattern(capability: Capability) -> TTLPattern:
    """Digital gates plus analog voltage steps, sharing one segment grid."""
    pattern = capability.make_pattern(window=sum(LEVEL_GRID_DURATIONS))
    starts = _step_starts()
    pattern.markers = list(starts[1:-1])

    digital = pattern.channels_of("digital")
    names = ["MOT", "Repump", "Raman", "Excite", "Camera", "Trig", "Pushout", "Spare"]
    for channel, name in zip(digital, names):
        channel.name = name
    for channel, spans in ((digital[0], ((0, 3),)), (digital[2], ((4, 5),)),
                           (digital[3], ((5, 7),)), (digital[4], ((15, 17),))):
        for start_step, end_step in spans:
            start, end = starts[start_step], starts[end_step]
            if start == 0:
                pattern.set_initial_value(channel.id, 1)
            else:
                pattern.add_edge(channel.id, start, 1)
            if end < pattern.window:
                pattern.add_edge(channel.id, end, 0)

    analog = pattern.channels_of("analog")
    # only actual changes: a repeated value would be a no-op transition
    profiles = {
        0: [(0, 0.0), (2, 3.4), (7, -1.5), (15, 2.2)],
        1: [(0, 0.0), (3, 0.4), (4, 2.1), (12, 0.0)],
        2: [(0, 0.0), (5, -0.7), (7, -2.5), (11, 0.0)],
        3: [(0, 1.0), (4, 0.43), (6, 1.0)],
    }
    for channel, points in zip(analog, [profiles[i] for i in sorted(profiles)]):
        first_value = points[0][1]
        pattern.set_initial_value(channel.id, first_value)
        for step, value in points[1:]:
            pattern.add_edge(channel.id, starts[step], value)

    # one analog step follows a digital edge in time (cross-kind relation)
    if len(analog) > 3 and digital[3].edges:
        target = analog[3].edges[0].id
        source = digital[3].edges[0].id
        pattern.add_link(source, target)
    return pattern


def sample_for(capability: Capability) -> TTLPattern:
    if capability.analog_count:
        return mixed_pattern(capability)
    if capability.max_edges_per_channel == 1:
        return single_edge_pattern(capability)
    if capability.channel_count >= 16:
        return level_grid_pattern(capability)
    return edge_list_pattern(capability)
