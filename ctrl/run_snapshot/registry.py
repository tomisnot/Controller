"""Resolve selected stable IDs using the active device registry."""
from __future__ import annotations

from ctrl.device_manager.catalog import channel_table, timing_table
from ctrl.device_manager.model import DeviceSpec

from .canonical import check


def registry_devices(registry, ids, versions):
    raw = {row["id"]: row for row in registry["devices"]}
    result = []
    for uid in ids:
        path = f"devices[{uid}]"
        check(uid in raw, "missing_device", path, "设备不在生效注册表")
        spec = DeviceSpec.from_dict(raw[uid])
        driver = None
        if spec.endpoint["transport"] != "none":
            version = versions.get(spec.driver)
            check(version, "missing_driver_version", f"{path}.driver.version", "已装配驱动没有固定版本")
            driver = {"entry": spec.driver, "version": version}
        settings = {key: value for key, value in spec.settings.items()
                    if key not in {"driver_path", "waveform_tasks", "timing", "timed_by"}}
        channels = channel_table(spec)
        for cid, channel in channels.items():
            channel.update({key: spec.channels[cid][key] for key in ("resolution", "ramp") if key in spec.channels[cid]})
        spec_doc = spec.to_dict()
        timing = timing_table(spec)
        capabilities = {"version": spec.capability_version, "actions": spec_doc["actions"],
                        "timing": timing, "timed_by": spec.settings.get("timed_by", "")}
        result.append({"id": uid, "label": spec.label, "category": spec.category,
                       "driver": driver, "endpoint": spec.endpoint, "simulated": spec.simulated,
                       "capabilities": capabilities, "parameters": spec_doc["parameters"],
                       "channels": channels, "settings": settings, "identity": spec.identity,
                       "status_source": spec.status_source,
                       "resources": [{"kind": "device_group", "id": spec.resource_id}] if spec.resource_id else [],
                       "timing_resolution_ns": timing["resolution_ns"] if timing else None})
    return result
