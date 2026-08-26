# -*- coding: utf-8 -*-
"""
gui/device_ui_registry.py — 设备页统一块表（P2a，t49）

管理设备页内"内置设备块"（registry 32 台自动建块）与"用户热加载设备块"
（加号载入 py）的统一登记；每块记录 (key, block_widget, body_ui,
module_name, file_path, spec, builtin)。

- builtin=True  → 来自 instrument_registry.json（P1 自动装配）
- builtin=False → 用户加号热加载（module_name 供 loader.unload 清理）

设计依据：docs/gui_device_block_design.md v0.2 §1.3（LimbSpec）/ §3（热加载）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple


@dataclass
class LimbEntry:
    """设备页块登记项（统一块表的一行）。"""

    key: str                    # 设备逻辑名（registry 名或用户类 device_key）
    block: Any                  # BlockWidget 实例
    body: Any                   # DeviceUIBase / 自定义 UI 实例
    module_name: str = ""       # 动态模块名（"" = 内置）；供 loader.unload 清理
    file_path: str = ""         # 用户 py 文件路径（内置为空）
    spec: Any = None            # DeviceSpec（内置有，用户可能无）
    builtin: bool = True        # True=内置（registry 32 台）；False=用户热加载


class DeviceUIRegistry:
    """设备页统一块表（有序 dict 语义，保持插入顺序 = 显示顺序）。"""

    def __init__(self) -> None:
        self._entries: Dict[str, LimbEntry] = {}

    # ------------------------------------------------------------------
    # 增删改查
    # ------------------------------------------------------------------
    def add(self, entry: LimbEntry) -> LimbEntry:
        self._entries[entry.key] = entry
        return entry

    def get(self, key: str) -> Optional[LimbEntry]:
        return self._entries.get(key)

    def remove(self, key: str) -> Optional[LimbEntry]:
        return self._entries.pop(key, None)

    def keys(self) -> List[str]:
        return list(self._entries.keys())

    def items(self) -> List[Tuple[str, LimbEntry]]:
        return list(self._entries.items())

    def entries(self) -> List[LimbEntry]:
        return list(self._entries.values())

    def is_user(self, key: str) -> bool:
        entry = self._entries.get(key)
        return entry is not None and not entry.builtin

    def module_names(self) -> List[str]:
        """所有用户热加载模块名（供全局卸载/断言）。"""
        return [e.module_name for e in self._entries.values()
                if e.module_name and not e.builtin]

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: str) -> bool:
        return key in self._entries

    def __iter__(self) -> Iterator[Tuple[str, LimbEntry]]:
        return iter(self.items())
