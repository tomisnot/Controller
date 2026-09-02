# -*- coding: utf-8 -*-
"""
gui/param_persistence.py — 设备参数快照 保存/加载（t86 · S1）

"怎么创建 UI 就怎么保存"：快照 = 每设备 {param: value}（参数来自 `_PARAMS` 声明），
经 DeviceUIBase.registry.collect()/load()（display 通道，不触发 bridge.set）。

协议（docs/param_persistence_design.md）：
  schema_version=2 JSON：
    {"schema_version": 2, "devices": {"BlueEOM": {"frequency": 1e8, "power": -3.0}, ...}}

旧文件兼容（加载器自动识别）：
  ① paramInstru 2D 数组（savefile2D 输出：[name, value] 行）→ 经 bridge/_migrate
     _PARAM_MAP → (device, param, unit_hint) → _convert 到声明单位 → v2
  ② save_dict tab 文件（key<TAB>value 行，旧 AWG/VSG parameters.dat）→ 同上解析
  ③ 解析不了的旧名 → "未识别"列表返回（不丢）
  保存一律写 v2（默认目录 params/device_snapshots/，与旧 params/ 不冲突）。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA_VERSION = 2
_DEFAULT_SUBDIR = Path("params") / "device_snapshots"


def default_snapshot_dir() -> Path:
    """默认快照目录（项目根 params/device_snapshots/——与旧 params/ 独立子目录）。"""
    root = Path(__file__).resolve().parent.parent
    d = root / _DEFAULT_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_snapshot(devices: Dict[str, Dict[str, Any]],
                  path: Optional[Path] = None) -> Path:
    """设备参数快照 → JSON v2。devices = {device: {param: value}}。

    文件位置默认 default_snapshot_dir()/device_snapshots.json；可传显式 path。
    """
    if path is None:
        path = default_snapshot_dir() / "device_snapshots.json"
    data = {"schema_version": SCHEMA_VERSION, "devices": devices}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def load_snapshot(path: Path
                  ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """加载快照：自动识别 v2 JSON / 旧格式（paramInstru 数组 / save_dict tab）。

    Returns:
        (devices, unrecognized) — devices={device:{param:value}}；
        unrecognized=旧名列表（转不了，未丢）。
    """
    path = Path(path)
    raw = path.read_text(encoding="utf-8", errors="replace")
    stripped = raw.strip()
    if not stripped:
        return {}, []
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and data.get("schema_version") == SCHEMA_VERSION:
            return dict(data.get("devices") or {}), []
        if isinstance(data, dict) and isinstance(data.get("devices"), dict):
            # v1 JSON：devices 直存（无版本字段）→ 直接收编
            return dict(data["devices"]), []
        if isinstance(data, dict) and "devices" not in data:
            # 无版本 JSON dict：{param: value} 单设备形式 → 单设备快照
            return {"_legacy_single": dict(data)}, []
    # 旧格式：paramInstru 2D 数组（[name, value] 行）或 save_dict tab（name\tvalue）
    return _convert_legacy_text(stripped)


def _convert_legacy_text(text: str) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """旧格式文本 → v2。逐行解析：支持 "name<TAB>value"（save_dict）与
    "name, value" / JSON 行（paramInstru 2D 数组）。经 _PARAM_MAP 转 (device,param)。"""
    from ctrl.bridge._migrate import _PARAM_MAP, _convert

    rows: List[Tuple[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "\t" in line:
            parts = line.split("\t")
        elif line.startswith("["):
            try:
                arr = json.loads(line)
                if isinstance(arr, list) and len(arr) >= 2:
                    rows.append((str(arr[0]), arr[1]))
                continue
            except json.JSONDecodeError:
                parts = line.split(",")
        else:
            parts = line.split(",")
        if len(parts) >= 2:
            rows.append((parts[0].strip(), parts[1].strip()))

    devices: Dict[str, Dict[str, Any]] = {}
    unrecognized: List[str] = []
    for name, value in rows:
        entry = _PARAM_MAP.get(name)
        if entry is None or isinstance(entry, str):
            unrecognized.append(name)   # 复合/未迁移：标未识别不丢
            continue
        device, param, unit_hint = entry
        try:
            converted = _convert(value, unit_hint) if unit_hint else float(value)
        except (ValueError, TypeError):
            converted = value   # 转不了保持原值（如字符串枚举）
        devices.setdefault(device, {})[param] = converted
    return devices, unrecognized


def save_legacy_paraminstru_to_v2(legacy_rows: List[Tuple[str, Any]],
                                  path: Optional[Path] = None
                                  ) -> Tuple[Path, List[str]]:
    """一次性迁移工具：旧 paramInstru 行列表 → v2 快照文件。"""
    devices, unrecognized = convert_legacy_rows(legacy_rows)
    out = save_snapshot(devices, path)
    return out, unrecognized


def convert_legacy_rows(rows: List[Tuple[str, Any]]
                        ) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """旧 paramInstru 行 → v2 devices（供程序化迁移/测试）。"""
    from ctrl.bridge._migrate import _PARAM_MAP, _convert

    devices: Dict[str, Dict[str, Any]] = {}
    unrecognized: List[str] = []
    for name, value in rows:
        entry = _PARAM_MAP.get(name)
        if entry is None or isinstance(entry, str):
            unrecognized.append(name)
            continue
        device, param, unit_hint = entry
        try:
            converted = _convert(value, unit_hint) if unit_hint else float(value)
        except (ValueError, TypeError):
            converted = value
        devices.setdefault(device, {})[param] = converted
    return devices, unrecognized
