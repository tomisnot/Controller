"""Demonstration plans for the non-DAQ timing devices (DG and PulseStreamer)."""
from __future__ import annotations

from ctrl.timing_ui.model import AO, DO, Device, Edge, Line, Param, Plan

US = 1_000.0


def dg_plan():
    """A delay generator: 8 edges, each a relative delay from T0 or from another edge."""
    span = 10_000.0
    plan = Plan(name="DG · 延时发生器", span_ns=span, resolution_ns=1.0)
    names = [("dg_a", "trig_VSG_IQ", 1_000.0), ("dg_b", "red_blue_AWG", 2_000.0),
             ("dg_c", "trig_schlag_box", 3_000.0), ("dg_d", "Switch_rf_AOM_420", 4_000.0),
             ("dg_e", "ADD_and_PD_MW_AWG", 5_000.0), ("dg_f", "SP_AWG_trigger", 6_000.0),
             ("dg_g", "gate_Rohde", 7_000.0), ("dg_h", "spare", 8_000.0)]
    for index, (line_id, label, delay) in enumerate(names):
        line = Line(line_id, label, index, DO, "", 0.0,
                    [Edge(f"{line_id}", 1.0, None, "t0", delay)])
        line.device = Device(line_id, label, params=[
            Param("delay", "延时", "ns", delay, -5000, 10_000)])
        plan.lines.append(line)
    for line in plan.lines:
        line._plan = plan
    return plan


def ps_plan():
    """A pulse streamer: eight digital lanes on one nanosecond axis."""
    span = 9_000.0
    plan = Plan(name="Schlag · PulseStreamer", span_ns=span, resolution_ns=1.0)
    names = [("ps_a", "EOM 420", 500), ("ps_b", "VSG", 800),
             ("ps_c", "SP_AWG_trigger", 1_200), ("ps_d", "AOM 1013", 1_600),
             ("ps_e", "AOM traps", 2_000), ("ps_f", "gate Rohde Schwarz", 2_400),
             ("ps_g", "single addressing", 2_800), ("ps_h", "EOM addressing", 3_200)]
    for index, (line_id, label, start) in enumerate(names):
        plan.lines.append(Line(line_id, label, index, DO, "", 0.0, []))
    edges = [
        ("ps_a", 500, 1.0), ("ps_a", 1_500, 0.0),
        ("ps_b", 800, 1.0), ("ps_b", 2_200, 0.0),
        ("ps_c", 1_200, 1.0), ("ps_c", 1_800, 0.0),
        ("ps_d", 1_600, 1.0), ("ps_d", 3_000, 0.0),
        ("ps_e", 2_000, 1.0), ("ps_e", 3_600, 0.0),
        ("ps_f", 2_400, 1.0), ("ps_f", 4_200, 0.0),
        ("ps_g", 2_800, 1.0), ("ps_g", 4_800, 0.0),
        ("ps_h", 3_200, 1.0), ("ps_h", 5_200, 0.0),
    ]
    counters = {line.id: 0 for line in plan.lines}
    for line_id, at, value in edges:
        counters[line_id] += 1
        plan.line(line_id).edges.append(
            Edge(f"{line_id}:{counters[line_id]}", value, float(at)))
    for line in plan.lines:
        line._plan = plan
    return plan
