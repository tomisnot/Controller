"""四区温控台的地址词汇与解析。无 Qt：写点位文件的人不需要窗口。"""
from __future__ import annotations

ZONES = ("t1", "t2", "t3", "t4")
FIELDS = ("setpoint", "ramp")
PREFIX = "stages."


def apply(devices, path, value):
    """Write one {device}/stages.zone.field override into the document."""
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict):
        raise ValueError(f"设备不存在：{uid}")
    if not key.startswith(PREFIX):
        raise ValueError(f"不是温控地址：{path}")
    zone, _, field = key[len(PREFIX):].partition(".")
    if zone not in ZONES:
        raise ValueError(f"没有这个区：{zone}")
    if field not in FIELDS:
        raise ValueError(f"{zone} 没有这个字段：{field}")
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"温控值需要数值：{path}") from exc
    config.setdefault("stages", {}).setdefault(zone, {})[field] = amount
    return uid
