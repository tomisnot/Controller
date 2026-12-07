"""Import the approved console demo registry into the formal device service.

The console registry is a presentation-friendly fixture.  The device service has
a stricter contract, so this module is the single explicit conversion boundary.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from ctrl.device_manager.catalog import REGISTRY_VERSION, editable_spec
from ctrl.device_manager.model import DeviceSpec, Parameter
from ctrl.device_manager.sim import demo_specs


TIMING_DEMO = {
    "daq": (32, 424_400_000.0, 1_000.0),
    "dg": (8, 10_000.0, 1.0),
    "ps": (8, 9_000.0, 1.0),
}


def _parameters(rows, *, independent):
    parameters, initial = {}, {}
    for row in rows or []:
        key = row["key"]
        value = row.get("initial")
        kind = "boolean" if type(value) is bool else "number"
        parameters[key] = Parameter(
            row.get("label", key), kind=kind, unit=row.get("unit", ""),
            minimum=row.get("minimum"), maximum=row.get("maximum"),
            readable=True, writable=not independent,
        )
        initial[key] = value
    if not parameters and not independent:
        parameters["enabled"] = Parameter("使能", kind="boolean")
        initial["enabled"] = False
    return parameters, initial


def _timing(uid, settings):
    count, span_ns, resolution_ns = TIMING_DEMO[uid]
    channels = {}
    for index in range(count):
        analog = uid == "daq" and index >= 24
        row = {"kind": "analog_output" if analog else "digital_output",
               "direction": "out", "number": index, "initial": 0}
        if analog:
            row.update(unit="V", minimum=-10, maximum=10)
        channels[f"out{index}"] = row
    settings.setdefault("timing", {
        "role": uid, "kind": "edges" if uid == "dg" else "grid",
        "span_ns": span_ns, "resolution_ns": resolution_ns, "channels": count,
    })
    return channels


def demo_document(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    categories = list(dict.fromkeys(raw.get("categories", [])))
    devices = []
    for row in raw.get("devices", []):
        uid = row["id"]
        kind = row.get("kind", "simple")
        category = row.get("category", "未分类")
        if category not in categories:
            categories.append(category)
        settings = deepcopy(row.get("settings") or {})
        settings["app_demo_source"] = "data/app/registry.json"
        if row.get("driver"):
            settings["driver_path"] = row["driver"]
        if row.get("summary"):
            settings["summary"] = row["summary"]
        parameters, initial = _parameters(row.get("parameters"), independent=kind == "independent")
        settings["initial"] = initial
        channels = _timing(uid, settings) if kind == "timing" else {}
        if uid.startswith(("do_", "ao_")):
            settings["timed_by"] = "daq"
            channels["gate"] = {"kind": "trigger_input", "direction": "in", "number": 0}
        spec = DeviceSpec(
            id=uid, label=row.get("name", uid), driver="" if kind == "independent" else "virtual",
            parameters=parameters, channels=channels, settings=settings,
            endpoint={"transport": "none"} if kind == "independent" else {"transport": "sim", "name": uid},
            identity={"kind": "manual"}, simulated=True, category=category, kind=kind,
        )
        devices.append(editable_spec(spec))
    return {"version": REGISTRY_VERSION, "registry_revision": 0,
            "categories": categories, "devices": devices}


def _without_legacy_presenter(row):
    row = deepcopy(row)
    settings = dict(row.get("settings") or {})
    settings.pop("legacy_presenter", None)
    row["settings"] = settings
    return row


def ensure_demo_devices(client, path):
    """Seed missing demo devices and upgrade only pristine legacy demos.

    Already-imported or manually edited formal devices are never overwritten.
    """
    demo = demo_document(path)
    current = client.call("registry")
    snapshot = client.snapshot()
    busy = set()
    for record in snapshot.get("devices", []):
        state = record["card"]["state"]
        if state.get("connection") != "disconnected" or state.get("lease") or state.get("busy") or state.get("quarantined"):
            busy.add(record["card"]["identity"]["id"])
    current_by_id = {row["id"]: row for row in current["devices"]}
    legacy = {spec.id: editable_spec(spec) for spec in demo_specs()}
    devices = []
    for row in demo["devices"]:
        existing = current_by_id.get(row["id"])
        if existing is None:
            devices.append(row)
        elif (existing.get("settings") or {}).get("app_demo_source") == "data/app/registry.json":
            devices.append(existing)
        elif (row["id"] in legacy and row["id"] not in busy
              and _without_legacy_presenter(existing) == _without_legacy_presenter(legacy[row["id"]])):
            devices.append(row)
        else:
            devices.append(existing)
    for row in current["devices"]:
        if row["id"] not in {item["id"] for item in demo["devices"]}:
            devices.append(row)
    categories = list(dict.fromkeys(demo["categories"] + current["categories"]))
    document = {"version": REGISTRY_VERSION,
                "registry_revision": current["registry_revision"],
                "categories": categories, "devices": devices}
    if document == current:
        return current
    while True:
        receipt = client.execute("registry_apply", {
            "document": document, "reason": "装载控制台认可的 44 台演示设备到正式服务",
        })
        if receipt.get("status") == "completed":
            return client.call("registry")
        error = receipt.get("error") or {}
        if error.get("code") == "retired_device_id":
            retired = (error.get("details") or {}).get("device")
            document["devices"] = [row for row in document["devices"] if row["id"] != retired]
            continue
        raise RuntimeError(error.get("message", "演示设备导入失败"))
