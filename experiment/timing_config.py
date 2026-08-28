# -*- coding: utf-8 -*-
"""
experiment/timing_config.py — configInstru 声明驱动路径（t80 · P4b）

从设备说明书 `_PARAMS[timing=True]` 自动配置时序设备——**新设备连入时序免手写
if-elif 分支**（声明 timing=True 即可被本路径发现并下发）。

兼容（输入层）：
  ① 旧 paramInstru 名（"Blue Frequency" 等）→ bridge/_migrate._PARAM_MAP 解析
     → (device, param, unit_hint)；参数经适配器 `_timing_params()` 校验（timing=True）
     才走声明路径——与被处理项调用**与旧分支完全相同的 migrator.config** → 等价
  ② 直接名 "Device:param"（新设备约定）→ 适配器 `_resolve_param` 别名解析 +
     timing 校验 → bridge.set（SI 值直传）
  ③ 特殊项（电极批量 Vx/Vy/Vz+V1-8offset、Raman modulation/composite、RB1 FSK）
     → 保留旧分支（非 1:1 设定语义）
  ④ P4a 缺口项（有 _PARAM_MAP 映射但参数未标 timing，如 Addressing offset_x/y）
     → 发 WARNING 不丢，走旧分支

红线：不动 scheduler/executor 主循环；不碰硬件触发链；旧 if-elif 分支代码零改动
（仅"已处理项跳过"一行插入）。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Set, Tuple

# ── 旧分支有特殊语义（非 1:1 设定）→ 声明驱动不处理，保留旧分支 ──
SPECIAL_NAMES: frozenset = frozenset({
    # 电极：Vx/Vy/Vz 是 3D 轴 → 全部 8 路重算批量下发；V1-8offset 是批量缓存
    "Vx", "Vy", "Vz",
    "V1offset(V001)", "V2offset(V011)", "V3offset(V000)", "V4offset(V010)",
    "V5offset(V100)", "V6offset(V110)", "V7offset(V101)", "V8offset(V111)",
    # Raman modulation：enum ON/OFF 走 configRamanEOMmodulation 特殊逻辑
    "Raman modulation",
    # Raman：COMPOSITE 双调用（frequency + power）
    "Raman",
    # RB1 FSK：复合命令序列（set_fsk_sequence / set_hop_freq）
    "RB1 FSK carrier", "RB1 FSK hop",
})

# ── EOM 频率 despacito 渐进（旧分支 ramp=True 的项，声明路径需保持）──
RAMP_NAMES: frozenset = frozenset({"Blue Frequency", "Red Frequency"})


def _adapter(bridge: Any, device: str) -> Optional[Any]:
    """取适配器实例（黑盒：经 bridge，不直接 import 设备模块）。"""
    try:
        return bridge._get_adapter(device)
    except Exception:  # noqa: BLE001
        return None


def _is_timing_param(adapter: Any, param: str) -> bool:
    """参数是否可时序（_PARAMS[timing=True] 派生）。"""
    timing = getattr(adapter, "_timing_params", None)
    if not callable(timing):
        return False
    try:
        return param in timing()
    except Exception:  # noqa: BLE001
        return False


def resolve_timing_entry(key: str, bridge: Any
                         ) -> Optional[Tuple[str, str, str, bool]]:
    """解析 paramInstru 项 → (device, param, unit_hint, ramp) 或 None。

    返回 None = 不可声明驱动（特殊项 / 未标 timing / 无映射 / 直连名不可解析）
    ——调用方走旧分支。
    """
    if key in SPECIAL_NAMES:
        return None

    # ① 直接名 "Device:param"（新设备约定：免 _PARAM_MAP / if-elif 手写）
    if ":" in key:
        device, param = key.split(":", 1)
        device, param = device.strip(), param.strip()
        adapter = _adapter(bridge, device)
        if adapter is None:
            return None
        resolve = getattr(adapter, "_resolve_param", None)
        canonical = resolve(param) if callable(resolve) else param
        if canonical is None or not _is_timing_param(adapter, canonical):
            return None
        return (device, canonical, "", False)   # SI 值直传，无旧单位转换

    # ② 旧 paramInstru 名 → _PARAM_MAP（bridge/_migrate）
    from bridge._migrate import _PARAM_MAP
    entry = _PARAM_MAP.get(key)
    if entry is None or isinstance(entry, str):
        return None   # None=[MIGRATE-LATER] stub；str=COMPOSITE/FSK
    device, param, unit_hint = entry
    adapter = _adapter(bridge, device)
    if adapter is None or not _is_timing_param(adapter, param):
        return None   # 未标 timing（P4a 缺口）→ 旧分支
    return (device, param, unit_hint, key in RAMP_NAMES)


def config_timing_declared(paramInstru: list, migrator: Any,
                           *, warn: Optional[Callable[[str], None]] = None
                           ) -> Set[str]:
    """声明驱动配置路径：遍历 paramInstru，对可声明项执行 bridge.set。

    Args:
        paramInstru: 旧格式 [参数名, 值] 列表（parent.paramInstru）
        migrator:    bridge/_migrate._Migrator 实例（与旧分支共用 → 等价）
        warn:        缺口/跳过提示回调（默认 print）

    Returns:
        已处理（声明驱动下发）的旧名集合——调用方对集合内项跳过旧 if-elif。
    """
    bridge = getattr(migrator, "_bridge", None)
    if bridge is None:
        return set()
    warn = warn or (lambda m: print(f"[timing_declared] WARNING: {m}"))

    from bridge._migrate import _PARAM_MAP

    handled: Set[str] = set()
    for entry in paramInstru:
        try:
            key = str(entry[0])
            raw = entry[1]
        except (IndexError, TypeError):
            continue
        resolved = resolve_timing_entry(key, bridge)
        if resolved is None:
            # P4a 缺口提示：有 _PARAM_MAP 映射但参数未标 timing（不丢，走旧分支）
            mapped = _PARAM_MAP.get(key)
            if (mapped is not None and not isinstance(mapped, str)
                    and key not in SPECIAL_NAMES):
                dev, p, _u = mapped
                warn(f"{key} → ({dev}, {p}) 未标 timing=True（P4a 缺口）——走旧分支")
            continue
        device, param, unit_hint, ramp = resolved
        if unit_hint == "" and ":" in key:
            # 直接名（新设备）：SI 值直传 bridge.set
            bridge.set(device, param, raw, raise_on_error=False)
        else:
            # 旧名：与旧分支同路径 migrator.config → 相同 bridge.set 序列（等价）
            migrator.config(key, raw, ramp=ramp)
        handled.add(key)
    return handled
