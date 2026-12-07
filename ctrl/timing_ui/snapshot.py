"""DAQ plan <-> run snapshot: the front end compiles a spec, and reads one back."""
from __future__ import annotations

from decimal import Decimal

from ctrl.run_snapshot.canonical import unit_info

from .blocks import device_kind
from .model import AO, DO, Device, Edge, Interval, Line, Param, Plan

ANALOG_QUANTUM_V = 0.01


def _param_profile(parameter):
    profile = {"kind": "number", "label": parameter.label, "unit": parameter.unit or ""}
    if parameter.choices:
        profile = {"kind": "string", "label": parameter.label,
                   "choices": list(parameter.choices)}
        return profile
    low, high = parameter.minimum, parameter.maximum
    if low is not None and high is not None:
        profile["range"] = [low, high]
    return profile


def _line_profile(line):
    if line.kind == AO:
        return {"kind": "analog_output", "direction": "out",
                "unit": line.unit or "V", "native_unit": line.unit or "V",
                "resolution": ANALOG_QUANTUM_V, "number": line.number,
                "initial": float(line.initial), "label": line.label}
    return {"kind": "digital_output", "direction": "out", "number": line.number,
            "initial": int(round(float(line.initial))), "label": line.label}


def _load(device):
    """The thing a line switches: parameters and one trigger input."""
    return {"id": device.id, "label": device.label, "category": "简单设备",
            "kind": device_kind(device),
            "driver": {"entry": "ctrl.timing_ui.loads", "version": "1"},
            "endpoint": {"transport": "sim", "name": device.id},
            "simulated": True,
            "parameters": {item.key: _param_profile(item) for item in device.params},
            "settings": {"parameter_order": [item.key for item in device.params]},
            "channels": {"gate": {"kind": "trigger_input", "direction": "in",
                                   "number": 0}}}


def to_spec(plan, *, name="DAQ", machine="daq-editor", artifacts=("summary.csv",)):
    """A snapshot spec for the compiler: what this plan asks the system to do."""
    plan.check()
    devices = [{"id": "daq", "label": plan.name, "category": "时序",
                "driver": {"entry": "ctrl.timing_ui.device", "version": "1"},
                "endpoint": {"transport": "sim", "name": "daq"},
                "simulated": True, "timing_resolution_ns": plan.resolution_ns,
                "channels": {line.id: _line_profile(line) for line in plan.lines}}]
    parameters, channels, loads = [], [], []
    for line in plan.lines:
        load = line.device
        binding = None
        if load is not None:
            loads.append(_load(load))
            binding = f"{load.id}/gate"
            for item in load.params:
                parameters.append({"path": f"{load.id}/{item.key}", "device": load.id,
                                   "target": item.value,
                                   "unit": item.unit or plan_unit(item)})
        intervals = [{"start_ns": window.start_ns, "end_ns": window.end_ns,
                      "value": window.value} for window in line.sorted_intervals()]
        channel = {"id": line.id, "intervals": intervals,
                   "initial": float(line.initial)}
        if binding:
            channel["binding"] = binding
        channels.append(channel)
    spec_devices = devices + loads
    spec = {
        "schema_version": 1,
        "devices": spec_devices,
        "parameters": parameters,
        "timing": [{"device": "daq", "clock": "internal",
                     "resolution_ns": plan.resolution_ns,
                     "span_ns": plan.span_ns, "channels": channels}],
        "stop": {"intent": "sink", "on_abort": "sink"},
        "environment": {"core": "0.1", "modules": {}, "machine": machine},
        "expect": {"artifacts": list(artifacts), "terminal_state": "completed"},
        "uncontrolled": [],
    }
    return spec


def plan_unit(parameter):
    return parameter.unit or ""


def from_body(body):
    """Rebuild the editor from a frozen batch snapshot: intervals, formats, knobs."""
    devices = {row["id"]: row for row in body["devices"]}
    objects = body.get("objects", {})
    definitions = {}
    for uid, row in devices.items():
        definition = objects.get(row["revision"], {}).get("data", {})
        definitions[uid] = definition
    values = {}
    for row in body.get("parameters", []):
        values[row["path"]] = row["target"]
    timing = body["timing"][0]
    resolution = float(timing["resolution_ns"])
    span = float(timing.get("span_ns") or 1.0)
    plan = Plan(name=definitions.get("daq", {}).get("label", "DAQ"),
                span_ns=span, resolution_ns=resolution)
    for index, channel in enumerate(timing["channels"]):
        profile = definitions["daq"]["channels"][channel["id"]]
        kind = AO if profile["kind"] == "analog_output" else DO
        line = Line(channel["id"], profile.get("label", channel["id"]),
                    profile.get("number") or index, kind,
                    profile.get("unit", "") if kind == AO else "",
                    float(channel.get("initial", 0.0)))
        for order, window in enumerate(channel.get("intervals", [])):
            start = float(window["start_ns"])
            end = float(window["end_ns"])
            level = float(window.get("value", 1.0))
            line.edges.append(Edge(f"{line.id}:{order * 2 + 1}", level, start))
            line.edges.append(Edge(f"{line.id}:{order * 2 + 2}", float(channel.get("initial", 0.0)), end))
        binding = channel.get("binding")
        if binding:
            load_id = binding.split("/", 1)[0]
            definition = definitions.get(load_id, {})
            params = []
            profiles = definition.get("parameters", {})
            order = (definition.get("settings") or {}).get("parameter_order") \
                or list(profiles)
            for key in [name for name in order if name in profiles]:
                item = profiles[key]
                base = values.get(f"{load_id}/{key}", 0.0)
                native = item.get("native_unit", item.get("unit", ""))
                exponent = unit_info(native, key)[1]
                value = float(Decimal(str(base)) / (Decimal(10) ** exponent))
                range_values = item.get("range") or [None, None]
                low = None if range_values[0] is None else float(
                    Decimal(str(range_values[0])) / (Decimal(10) ** exponent))
                high = None if range_values[1] is None else float(
                    Decimal(str(range_values[1])) / (Decimal(10) ** exponent))
                params.append(Param(key, item.get("label", key), native,
                                    value, low, high))
            line.device = Device(load_id, definition.get("label", load_id),
                                 definition.get("kind", "simple"), params=params)
        plan.lines.append(line)
    for line in plan.lines:
        line._plan = plan
    return plan.merged()

def dump_spec(plan, path, **kwargs):
    """Write the spec the compiler eats, so another process (or AI) can commit it."""
    import json
    from pathlib import Path
    spec = to_spec(plan, **kwargs)
    Path(path).write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return spec


def load_plan(path):
    """Open either a spec or a frozen batch snapshot and rebuild the editor."""
    import json
    from pathlib import Path
    from ctrl.run_snapshot.compiler import prepare
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    body = data if data.get("kind") == "batch" else json.loads(prepare(data).snapshot.payload)
    return from_body(body)
