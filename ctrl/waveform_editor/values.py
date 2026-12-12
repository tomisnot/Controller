"""Address resolution for waveform values. No Qt, no widgets.

A task parameter lives once per task, inside the schema-3 definition, and every
channel the task outputs carries the same copy. Writing one parameter therefore
updates every channel of that task and drops their cached waveforms.
"""
from __future__ import annotations


def _definition(config, channel):
    entry = (config.get("parameters") or {}).get(channel)
    target = entry.get("target") if isinstance(entry, dict) else None
    definition = target.get("definition") if isinstance(target, dict) else None
    return definition if isinstance(definition, dict) else None


def apply(devices, path, value):
    """Write one {device}/waveform[channel].parameter override into the document."""
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict):
        raise ValueError(f"设备不存在：{uid}")
    if not key.startswith("waveform[") or "]." not in key:
        raise ValueError(f"不是波形地址：{path}")
    channel, _, name = key[len("waveform["):].partition("].")
    definition = _definition(config, channel)
    if definition is None:
        raise ValueError(f"波形通道没有定义：{path}")
    if not name:
        raise ValueError(f"波形任务参数名缺失：{path}")
    group = (definition.get("task") or {}).get("group")
    targets = [definition]
    if group:
        targets = []
        for cid in (config.get("parameters") or {}):
            other = _definition(config, cid)
            if other is not None and (other.get("task") or {}).get("group") == group:
                targets.append(other)
    for target in targets:
        target.setdefault("parameters", {})[name] = value
        target.pop("resolved", None)
    return uid
