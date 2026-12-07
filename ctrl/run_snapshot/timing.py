"""Resolve fixed clocks, output intervals and trigger dependencies."""
from __future__ import annotations

from fractions import Fraction
from graphlib import CycleError, TopologicalSorter

from .canonical import (array, check, decimal, decimal_text, fields, identifier, integer,
                        nanoseconds, quantity, string, unit_info)

SIGNALS = {"digital_output": "digital", "analog_output": "analog", "edge_output": "edge"}


def on_grid(value, interval, path):
    check(value % interval == 0, "off_grid", path, f"必须落在 {interval} ns 的时钟格点上")
    return value


def index_ref(raw, entries, path):
    """Slash separates stable IDs. A dotted spelling works when unambiguous."""
    key = string(raw, path)
    if key in entries:
        return key
    matches = [name for name in entries if name.replace("/", ".", 1) == key]
    check(len(matches) == 1, "dangling_reference", path, f"找不到唯一引用 {key}")
    return matches[0]


def _level(value, spec, quantum, origin, path, unit):
    if spec["kind"] in {"digital_output", "edge_output"}:
        value = integer(value, path)
        allowed = value in (0, 1) if spec["kind"] == "digital_output" else True
    else:
        value, _ = quantity(value, unit, path, expected=spec["unit"])
        allowed = ((Fraction(value) - Fraction(origin)) / Fraction(quantum)).denominator == 1
    low, high = spec["range"]
    check((low is None or value >= decimal(low, path)) and (high is None or value <= decimal(high, path)),
          "out_of_range", path, "通道输出超出登记量程")
    check(allowed, "off_grid", path, "输出值不符合通道量化声明")
    return value if type(value) is int else decimal_text(value)


def _channel(entry, spec, resolution, path):
    fields(entry, path, ("id",), ("kind", "unit", "initial", "intervals", "edges",
                                 "analog_resolution", "quantization_origin", "binding"))
    kind = SIGNALS.get(spec["kind"])
    check(kind is not None and spec["direction"] in {"out", "inout"},
          "dangling_reference", path, "通道没有时序输出能力")
    check(entry.get("kind", kind) == kind, "invalid_timing", f"{path}.kind", "通道类型与注册声明冲突")
    unit = entry.get("unit", spec["native_unit"])
    check(unit_info(unit, f"{path}.unit")[0] == spec["unit"], "invalid_unit", f"{path}.unit", "单位与通道声明不符")
    quantum = origin = None
    if kind == "analog":
        raw = entry.get("analog_resolution", {"value": spec["resolution"], "unit": spec["unit"]})
        check(raw is not None and (not isinstance(raw, dict) or raw.get("value") is not None),
              "invalid_timing", f"{path}.analog_resolution", "需要声明模拟输出的分辨率")
        quantum, _ = quantity(raw, unit, f"{path}.analog_resolution", expected=spec["unit"])
        check(quantum > 0, "invalid_timing", f"{path}.analog_resolution", "模拟分辨率必须为正")
        if spec["resolution"] is not None:
            check(decimal(spec["resolution"], path) == quantum, "invalid_timing",
                  f"{path}.analog_resolution", "分辨率与通道能力声明不一致")
        origin, _ = quantity(entry.get("quantization_origin", 0), unit,
                             f"{path}.quantization_origin", expected=spec["unit"])
    default = {"value": spec["initial"], "unit": spec["unit"]} if kind == "analog" else spec["initial"]
    initial = _level(entry.get("initial", default), spec, quantum, origin, f"{path}.initial", unit)
    check(not ({"intervals", "edges"} <= entry.keys()), "invalid_timing", path, "区间与边沿需选择一种")
    channel = {"id": entry["id"], "kind": kind, "unit": spec["unit"], "initial": initial}
    if kind == "analog":
        channel.update(analog_resolution=decimal_text(quantum), quantization_origin=decimal_text(origin))
    intervals = []
    previous_end = 0
    for i, interval in enumerate(array(entry.get("intervals", []), f"{path}.intervals")):
        item_path = f"{path}.intervals[{i}]"
        fields(interval, item_path, ("start_ns", "end_ns"), ("value", "mode"))
        start = on_grid(nanoseconds(interval["start_ns"], f"{item_path}.start_ns"), resolution, f"{item_path}.start_ns")
        end = on_grid(nanoseconds(interval["end_ns"], f"{item_path}.end_ns"), resolution, f"{item_path}.end_ns")
        check(end > start, "out_of_range", item_path, "区间右端必须晚于左端")
        check(start >= previous_end, "resource_conflict", item_path, "同一输出上的区间重叠或时刻逆序")
        mode = interval.get("mode", "step")
        check(mode in ("hold", "step", "ramp"), "invalid_timing", f"{item_path}.mode", "未知区间模式")
        value = _level(interval.get("value", 1 if kind == "digital" else default),
                       spec, quantum, origin, f"{item_path}.value", unit)
        if mode == "ramp":
            check(kind == "analog" and spec["ramp"], "invalid_timing", item_path, "通道未声明模拟斜坡能力")
            preceding = intervals[-1]["value"] if start == previous_end and intervals else initial
            ticks = (end - start) // resolution
            step = (Fraction(value) - Fraction(preceding)) / (ticks * Fraction(quantum))
            check(step.denominator == 1, "off_grid", item_path, "斜坡中间采样不能落在模拟格点上")
        intervals.append({"start_ns": start, "end_ns": end, "value": value, "mode": mode})
        previous_end = end
    edges = []
    last = -1
    for i, edge in enumerate(array(entry.get("edges", []), f"{path}.edges")):
        item_path = f"{path}.edges[{i}]"
        edge = array(edge, item_path)
        check(len(edge) == 2, "invalid_timing", item_path, "边沿需要 [纳秒, 值]")
        at = on_grid(nanoseconds(edge[0], f"{item_path}[0]"), resolution, f"{item_path}[0]")
        check(at > last, "resource_conflict", item_path, "同一输出上的边沿同时到达或时刻逆序")
        edges.append([at, _level(edge[1], spec, quantum, origin, f"{item_path}[1]", unit)])
        last = at
    channel.update(intervals=intervals, edges=edges)
    return channel, max(previous_end, last, 0)


def _program(channel, device, clock, resolution, span):
    """Freeze exact edge times and ramp segments in a device-neutral program."""
    edges, ramps = [], []
    level = channel["initial"]

    def transition(at, value):
        nonlocal level
        if value != level:
            edges.append([at, value])
            level = value

    cursor = 0
    for interval in channel["intervals"]:
        start, end, value = interval["start_ns"], interval["end_ns"], interval["value"]
        if start > cursor:
            transition(cursor, channel["initial"])
        if interval["mode"] == "ramp":
            ramps.append({"start_ns": start, "end_ns": end, "from": level, "to": value})
            level = value
        else:
            transition(start, value)
        cursor = end
    if channel["intervals"] and cursor < span:
        transition(cursor, channel["initial"])
    for at, value in channel["edges"]:
        transition(at, value)
    return {"kind": "timing", "device": device, "channel": channel["id"], "clock": clock,
            "resolution_ns": resolution, "span_ns": span, "unit": channel["unit"],
            "initial": channel["initial"], "edges": edges, "ramps": ramps, "error_budget_ns": 0}


def _targets(devices, timing_ids):
    targets = {}
    for uid, definition in devices.items():
        if uid in timing_ids:
            targets[f"{uid}/start"] = uid
        for cid, port in definition["channels"].items():
            if port["direction"] in ("in", "inout"):
                targets[f"{uid}/{cid}"] = uid
    return targets


def compile_timing(rows, devices, externals):
    timing, programs, pending_triggers, claimed = [], [], [], {}
    rows = array(rows, "timing")
    targets = _targets(devices, {row["device"] for row in rows
                                if isinstance(row, dict) and isinstance(row.get("device"), str)})
    bindings = {}
    for i, row in enumerate(rows):
        path = f"timing[{i}]"
        fields(row, path, ("device", "clock", "resolution_ns", "channels"), ("span_ns", "triggers"))
        uid = identifier(row["device"], f"{path}.device")
        check(uid in devices, "missing_device", f"{path}.device", f"设备 {uid} 未冻结")
        check(devices[uid]["endpoint"]["transport"] != "none",
              "invalid_timing", f"{path}.device", "时序设备没有程序装载端点")
        check(uid not in claimed, "resource_conflict", f"{path}.device", "同一设备有多份时序程序")
        claimed[uid] = path
        clock = string(row["clock"], f"{path}.clock")
        resolution = nanoseconds(row["resolution_ns"], f"{path}.resolution_ns", minimum=1)
        declared = devices[uid]["timing_resolution_ns"]
        check(declared is None or resolution == declared, "off_grid", f"{path}.resolution_ns",
              "时钟分辨率与设备声明不一致")
        channels, ends = {}, []
        for j, entry in enumerate(array(row["channels"], f"{path}.channels")):
            channel_path = f"{path}.channels[{j}]"
            channel_id = identifier(entry.get("id") if isinstance(entry, dict) else None, f"{channel_path}.id")
            declared_ports = devices[uid]["channels"]
            check(channel_id in declared_ports, "dangling_reference", f"{channel_path}.id", "通道未登记")
            check(channel_id not in channels, "resource_conflict", channel_path, "同一通道有两份程序")
            channel, end = _channel(entry, declared_ports[channel_id], resolution, channel_path)
            if "binding" in entry:
                wire = string(entry["binding"], f"{channel_path}.binding")
                if wire in devices:
                    inputs = [port for port, owner in targets.items() if owner == wire]
                    wire = f"{wire}/start" if f"{wire}/start" in targets else inputs[0] if len(inputs) == 1 else wire
                target = index_ref(wire, targets, f"{channel_path}.binding")
                check(target not in bindings, "resource_conflict", f"{channel_path}.binding",
                      "触发输入已由另一通道驱动")
                bindings[target] = (uid, f"{uid}/{channel_id}", f"{channel_path}.binding")
                channel["binding"] = target
            channels[channel_id] = channel
            ends.append(end)
        check(channels, "invalid_timing", f"{path}.channels", "时序程序需要声明输出通道")
        end = max(ends)
        span = nanoseconds(row.get("span_ns", max(resolution, end)), f"{path}.span_ns", minimum=1)
        on_grid(span, resolution, f"{path}.span_ns")
        check(end <= span, "out_of_range", f"{path}.channels", "通道事件超出时序窗口")
        entry = {"device": uid, "clock": clock, "resolution_ns": resolution, "span_ns": span,
                 "channels": list(channels.values()), "triggers": []}
        timing.append(entry)
        programs.extend(_program(channel, uid, clock, resolution, span) for channel in channels.values())
        pending_triggers.append((entry, array(row.get("triggers", []), f"{path}.triggers"), path))
    sources = {"operator/start": (None, True)}
    for uid, entry in externals.items():
        sources.update((f"{uid}/{port}", (None, True)) for port in entry["declares"])
    for uid, definition in devices.items():
        for port, profile in definition["channels"].items():
            if profile["direction"] in ("out", "inout") and profile["kind"] in {"digital_output", "edge_output", "trigger_output"}:
                sources.setdefault(f"{uid}/{port}", (uid, False))
    for program in programs:
        source = f"{program['device']}/{program['channel']}"
        if source in sources and program["edges"]:
            sources[source] = (program["device"], True)
    inputs, graph = {}, {}
    for target, (owner, source, path) in bindings.items():
        graph.setdefault(targets[target], {})[owner] = path
        inputs[target] = source
    uncontrolled = []
    resolution_by_device = {row["device"]: row["resolution_ns"] for row in timing}
    explicit_targets, starts = set(), {}
    for entry, links, path in pending_triggers:
        for j, raw in enumerate(links):
            link_path = f"{path}.triggers[{j}]"
            fields(raw, link_path, ("source", "target"), ("delay_ns",))
            source = index_ref(raw["source"], sources, f"{link_path}.source")
            owner, emits = sources[source]
            check(emits, "unreachable_trigger", f"{link_path}.source", "源通道的程序没有可发出的边沿")
            target = index_ref(raw["target"], targets, f"{link_path}.target")
            check(target not in explicit_targets and inputs.get(target, source) == source,
                  "resource_conflict", f"{link_path}.target", "同一触发输入有多个驱动定义")
            explicit_targets.add(target)
            inputs[target] = source
            if owner is not None:
                graph.setdefault(targets[target], {})[owner] = f"{link_path}.source"
            if source == "operator/start":
                uncontrolled.append({"what": source, "why": "时序由人工触发"})
            delay = on_grid(nanoseconds(raw.get("delay_ns", 0), f"{link_path}.delay_ns"),
                            resolution_by_device.get(targets[target], entry["resolution_ns"]), f"{link_path}.delay_ns")
            trigger = {"source": source, "target": target, "delay_ns": delay}
            entry["triggers"].append(trigger)
            if targets[target] in resolution_by_device:
                check(targets[target] not in starts, "resource_conflict", f"{link_path}.target",
                      "同一时钟域需要一个启动源")
                starts[targets[target]] = {"kind": "trigger", **trigger}
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        source, target = exc.args[1][:2]
        check(False, "unreachable_trigger", graph[target][source], "触发链成环")
    for entry in timing:
        entry["start"] = starts.get(entry["device"], {"kind": "software"})
    return timing, programs, uncontrolled
