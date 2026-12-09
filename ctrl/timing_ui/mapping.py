"""Registry-driven timing frontend mapping."""
from __future__ import annotations

from ctrl.device_manager.catalog import TIMING_SIGNALS, channel_table
from ctrl.device_manager.model import DeviceSpec
from ctrl.timing import document as timing_document

from .model import AO, DO, Device, Edge, Line, Plan, TimingError


def plan_from_device(device):
    """Build a timing plan solely from a registered timing device's channels."""
    if device.get("kind") != "timing":
        raise TimingError("只有 kind=timing 的注册设备才能映射时序编辑器")
    settings = device.get("settings") or {}
    timing = settings.get("timing") or {}
    channels = {cid: profile for cid, profile in channel_table(DeviceSpec.from_dict(device)).items()
                if profile.get("kind") in TIMING_SIGNALS and profile.get("direction", "out") in ("out", "inout")}
    if not channels:
        raise TimingError("时序设备必须声明通道")
    if not timing.get("span_ns") or not timing.get("resolution_ns"):
        raise TimingError("时序设备必须声明 span_ns 与 resolution_ns")

    plan = Plan(name=device.get("label") or device.get("name") or device["id"],
                span_ns=float(timing["span_ns"]),
                resolution_ns=float(timing["resolution_ns"]), form="table")
    ordered = sorted(channels.items(), key=lambda item: (item[1].get("number") is None,
                                                        item[1].get("number") or 0, item[0]))
    for index, (channel_id, profile) in enumerate(ordered):
        kind = AO if profile.get("kind") == "analog_output" else DO
        number = profile.get("number")
        line = Line(channel_id, profile["name"],
                    index if number is None else number, kind,
                    profile.get("unit", "V") if kind == AO else "",
                    float(profile.get("initial", 0.0)))
        plan.lines.append(line)
    for line in plan.lines:
        line._plan = plan
    return plan


def trigger_inputs(definitions, source):
    return [Device(uid, spec["label"] + (f" · {cid}" if len(spec["channels"]) > 1 else ""),
                   spec["kind"], trigger_channel=cid)
            for uid, spec in definitions.items()
            if uid != source["id"]
            for cid, channel in spec["channels"].items()
            if channel["kind"] in {"trigger_input", "digital_input"}
            and channel.get("direction", "in") in {"in", "inout"}]


def timing_configuration(plan):
    """The editable plan as one of the two timing documents."""
    plan.check()
    channels = []
    for line in plan.lines:
        edges = [{"id": edge.id, "value": edge.value,
                  **({"ref": edge.ref, "delay_ns": edge.delay} if edge.is_relative else {"at_ns": edge.at})}
                 for edge in line.edges]
        row = {"id": line.id, "initial": line.initial, "edges": edges}
        if line.device:
            row["binding"] = line.device.binding
        channels.append(row)
    base = {"clock": "internal", "span_ns": plan.span_ns, "resolution_ns": plan.resolution_ns}
    if plan.form == "table":
        table = timing_document.table_from_edges(channels, plan.span_ns)
        return {"form": "table", **base,
                "boundaries_ns": table["boundaries_ns"], "channels": table["channels"]}
    return {"form": "edges", **base, "channels": channels}


def restore_timing(plan, configuration, inputs):
    """Overlay a stored timing document on the current registered output lanes."""
    plan = plan.copy()
    form = configuration.get("form", "edges")
    if form == "table":
        channels = timing_document.edges_from_table(configuration["boundaries_ns"],
                                                    configuration["channels"])
    else:
        channels = configuration["channels"]
    plan.form = "table" if form == "table" else "edges"
    rows = {row["id"]: row for row in channels}
    unknown = set(rows) - {line.id for line in plan.lines}
    if unknown:
        raise TimingError(f"草稿包含已移除的通道 {', '.join(sorted(unknown))}")
    plan.span_ns = configuration["span_ns"]
    available = {device.binding: device for device in inputs}
    for line in plan.lines:
        row = rows.get(line.id)
        if row is None:
            continue
        line.initial = row["initial"]
        line.edges = [Edge(edge["id"], edge["value"], edge.get("at_ns"),
                           edge.get("ref", ""), edge.get("delay_ns", 0))
                      for edge in row["edges"]]
        binding = row.get("binding")
        if binding is not None:
            if binding not in available:
                raise TimingError(f"草稿引用了已变更的触发输入 {binding}")
            line.device = available[binding].copy()
    plan.check()
    return plan
