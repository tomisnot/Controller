"""Address resolution for waveform values. No Qt, no widgets.

A task parameter lives inside the adopted definition, not at the parameter's
target, so the trunk cannot write it by itself. Waveform devices point at this
module through the values field in the registry.
"""
from __future__ import annotations


def apply(devices, path, value):
    """Write one {device}/waveform[channel].parameter override into the document."""
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict):
        raise ValueError(f"设备不存在：{uid}")
    if not key.startswith("waveform[") or "]." not in key:
        raise ValueError(f"不是波形地址：{path}")
    channel, _, name = key[len("waveform["):].partition("].")
    entry = (config.get("parameters") or {}).get(channel)
    target = entry.get("target") if isinstance(entry, dict) else None
    definition = target.get("definition") if isinstance(target, dict) else None
    if not isinstance(definition, dict):
        raise ValueError(f"波形通道没有定义：{path}")
    if not name:
        raise ValueError(f"波形任务参数名缺失：{path}")
    definition.setdefault("parameters", {})[name] = value
    return uid
