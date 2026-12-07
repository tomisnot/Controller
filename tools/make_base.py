"""Build the one fixed base state: a unified registry and a frozen base snapshot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _entry_from_device(device, category="时序负载"):
    return {"id": device.id, "name": device.label, "category": category,
            "driver": "ctrl/timing_ui/sim.py", "address": f"sim://{device.id}",
            "kind": "simple",
            "parameters": [{"key": param.key, "label": param.label,
                            "initial": param.value, "unit": param.unit,
                            "minimum": param.minimum, "maximum": param.maximum}
                           for param in device.params],
            "summary": ""}


def build_registry(base_registry_path):
    """The device page and the timing pages must talk about the same devices."""
    from examples.timing_demo import demo_plan
    data = json.loads(Path(base_registry_path).read_text(encoding="utf-8"))
    categories = list(data.get("categories", []))
    for extra in ("时序", "时序负载"):
        if extra not in categories:
            categories.append(extra)
    devices = [row for row in data["devices"]]
    known = {row["id"] for row in devices}
    if "dg" not in known:
        devices.append({"id": "dg", "name": "DG · 延时发生器", "category": "时序",
                        "driver": "ctrl/timing_ui/sim.py", "address": "sim://dg",
                        "kind": "timing", "parameters": [], "summary": "",
                        "settings": {"size": [8, 3]}})
        known.add("dg")
    if "ps" not in known:
        devices.append({"id": "ps", "name": "Schlag · PulseStreamer", "category": "时序",
                        "driver": "ctrl/timing_ui/sim.py", "address": "sim://ps",
                        "kind": "timing", "parameters": [], "summary": "",
                        "settings": {"size": [8, 3]}})
        known.add("ps")
    if "daq" not in known:
        devices.append({"id": "daq", "name": "DAQ · 步骤序列", "category": "时序",
                        "driver": "ctrl/timing_ui/sim.py", "address": "sim://daq",
                        "kind": "timing", "parameters": [], "summary": "",
                        "settings": {"size": [8, 3]}})
        known.add("daq")
    for row in devices:
        if row.get("kind") == "complex":
            row.setdefault("settings", {}).setdefault(
                "block", "ctrl.app.waveform_blocks:build_block")
            row["settings"].setdefault("size", [2, 2])
    plan = demo_plan()
    for line in plan.lines:
        if line.device is None or line.device.id in known:
            continue
        devices.append(_entry_from_device(line.device))
        known.add(line.device.id)
    return {"version": 1, "categories": categories, "devices": devices}


def bind_plan(plan, devices):
    """Give every line the registry copy of its device, so both pages agree."""
    by_id = {device.id: device for device in devices}
    for line in plan.lines:
        if line.device is not None and line.device.id in by_id:
            line.device = by_id[line.device.id].copy()
    return plan


def build(data_root, base_registry_path):
    from ctrl.app.workspace_data import open_store
    from examples.timing_demo import demo_plan
    from ctrl.timing_ui.picker import devices_from_registry
    from ctrl.timing_ui.snapshot import to_spec
    root = Path(data_root)
    root.mkdir(parents=True, exist_ok=True)
    registry = build_registry(base_registry_path)
    registry_path = root / "registry.json"
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=1),
                             encoding="utf-8")
    devices = devices_from_registry(registry_path)
    plan = bind_plan(demo_plan(), devices)
    service = open_store(root)
    result = service.commit(to_spec(plan), "基础起始配置", actor="human")
    body = service.get(result["snapshot_id"])
    if isinstance(body, dict) and "snapshot" in body:
        body = body["snapshot"]
    (root / "base_snapshot.json").write_text(
        json.dumps(body, ensure_ascii=False), encoding="utf-8")
    service.close()
    return {"registry": registry_path, "devices": len(devices),
            "snapshot": result["snapshot_id"], "base": root / "base_snapshot.json"}


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1]
    info = build(here / "data/app", here / "data/device_panel_demo/registry.json")
    print(f"设备 {info['devices']} 台 → {info['registry']}")
    print(f"基础快照 {info['snapshot'][:20]}… → {info['base']}")
