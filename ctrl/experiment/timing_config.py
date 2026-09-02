# -*- coding: utf-8 -*-
"""
experiment/timing_config.py — configInstru 声明驱动路径（t80 P4b + t85 P4e）

从设备说明书自动配置时序设备——**新设备连入时序免手写 if-elif 分支**：
  - 普通参数：`_PARAMS[timing=True]` 声明 → bridge.set（t80）
  - 复合操作：`_COMPOSITE_OPS` 声明（旧 paramInstru 复合名 → 适配器专门方法）
    → getattr 分发（t85：RB1 FSK / 电极批量 / Raman 双参+归一化）
  - 电极批量：`aggregate` 项聚合 → `_COMPOSITE_BULK` 方法一次批量下发（t85）

兼容（输入层）：
  ① 旧 paramInstru 名（"Blue Frequency" 等）→ bridge/_migrate._PARAM_MAP 解析
     → (device, param, unit_hint)；参数经 `_timing_params()` 校验（timing=True）
     才走声明路径——与被处理项调用**与旧分支完全相同的 migrator.config** → 等价
  ② 复合名 → 适配器 `_COMPOSITE_OPS`（旧 paramInstru 复合项：RB1 FSK carrier/hop、
     Raman/Raman modulation、电极 Vx/Vy/Vz+V1-8offset）→ 专门方法直调
  ③ 直接名 "Device:param"（新设备约定）→ `_resolve_param` 别名解析 + timing 校验
     → bridge.set（SI 值直传）
  ④ P4a 缺口项（有 _PARAM_MAP 映射但参数未标 timing）→ 发 WARNING 不丢，走旧分支

红线：不动 scheduler/executor 主循环；不碰硬件触发链；旧 if-elif 分支代码零改动
（仅"已处理项跳过"一行插入；t85 后复合特殊分支已删，声明体系全量承载）。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Set, Tuple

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


# ---------------------------------------------------------------------------
# 复合操作（t85 P4e）
# ---------------------------------------------------------------------------

def _composite_index(bridge: Any) -> Dict[str, Tuple[str, dict]]:
    """{复合名: (device, op_spec)}——扫描 _REGISTRY 适配器**类**的 _COMPOSITE_OPS 声明。

    用类而非实例：电极 V000-V111 只在工厂登记、未必装配进 bridge（registry 无
    Vxxx spec）——类声明读取与静态方法分发不依赖实例。
    """
    from ctrl.bridge.core import _AdapterFactory
    idx: Dict[str, Tuple[str, dict]] = {}
    for device, (cls, _kwargs) in _AdapterFactory._REGISTRY.items():
        ops = getattr(cls, "_COMPOSITE_OPS", None) or {}
        for name, spec in ops.items():
            idx[str(name)] = (device, dict(spec))
    return idx


def _build_composite_args(op: dict, raw: Any) -> dict:
    """复合方法参数组装：value_arg(值→参数, 可选 convert) + fixed_args。"""
    args: dict = dict(op.get("fixed_args") or {})
    va = op.get("value_arg")
    if not va:
        return args
    convert = op.get("convert")
    from ctrl.bridge._migrate import _convert
    if isinstance(convert, list):
        # 复合值对（如 Raman [freq, amp]）→ 逐个转换
        if not isinstance(raw, (list, tuple)) or len(raw) < 2:
            return args
        args[va] = [_convert(raw[i], c) for i, c in enumerate(convert)]
    elif convert:
        args[va] = _convert(raw, convert)
    else:
        args[va] = raw
    return args


def _dispatch_composite(bridge: Any, device: str, op: dict, raw: Any,
                        warn: Callable[[str], None]) -> bool:
    """单发复合：getattr(adapter, method)(**args)；方法缺失 → WARNING 回退。"""
    from ctrl.bridge.core import _AdapterFactory
    cls = _AdapterFactory._REGISTRY.get(device, (None, None))[0]
    fn = None
    adapter = _adapter(bridge, device)
    if adapter is not None:
        fn = getattr(adapter, op.get("method"), None)
    elif cls is not None and op.get("method"):
        fn = getattr(cls, op.get("method"), None)   # 类级（静态方法/未装配兜底）
    if not callable(fn):
        warn(f"复合 {op!r}: 设备 {device} 缺方法 {op.get('method')}——回退旧分支")
        return False
    fn(**_build_composite_args(op, raw))
    return True


def _dispatch_composite_bulk(bridge: Any, device: str, bucket: dict,
                             warn: Callable[[str], None]) -> None:
    """聚合批量（电极）：_COMPOSITE_BULK.method(axes, offsets)。"""
    from ctrl.bridge.core import _AdapterFactory
    cls = _AdapterFactory._REGISTRY.get(device, (None, None))[0]
    fn = None
    adapter = _adapter(bridge, device)
    bulk = getattr(cls if cls is not None else (adapter or object),
                   "_COMPOSITE_BULK", None) or {}
    method = bulk.get("method")
    if not method or not any(v is not None for v in bucket["axes"]):
        return
    if adapter is not None:
        fn = getattr(adapter, method, None)
    elif cls is not None:
        fn = getattr(cls, method, None)
    if not callable(fn):
        warn(f"复合批量: 设备 {device} 缺方法 {method}——回退旧分支")
        return
    try:
        # 缺失轴补 0.0（旧 _V 默认值语义：Vx-only → Vy=Vz=0 参与 3D 合成）
        axes = [0.0 if v is None else float(v) for v in bucket["axes"]]
        fn(axes, bucket["offsets"])
    except Exception as exc:  # noqa: BLE001
        warn(f"复合批量 {device} 失败: {exc}")


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def resolve_timing_entry(key: str, bridge: Any
                         ) -> Optional[Tuple[str, str, str, bool]]:
    """解析 paramInstru 项 → (device, param, unit_hint, ramp) 或 None。

    返回 None = 不可声明驱动（复合项 / 未标 timing / 无映射 / 直连名不可解析）
    ——调用方走旧分支。
    """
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
    from ctrl.bridge._migrate import _PARAM_MAP
    entry = _PARAM_MAP.get(key)
    if entry is None or isinstance(entry, str):
        return None   # None=[MIGRATE-LATER] stub；str=旧 COMPOSITE/FSK（t85 起走 _COMPOSITE_OPS）
    device, param, unit_hint = entry
    adapter = _adapter(bridge, device)
    if adapter is None or not _is_timing_param(adapter, param):
        return None   # 未标 timing（P4a 缺口）→ 旧分支
    return (device, param, unit_hint, key in RAMP_NAMES)


def config_timing_declared(paramInstru: list, migrator: Any,
                           *, warn: Optional[Callable[[str], None]] = None
                           ) -> Set[str]:
    """声明驱动配置路径：遍历 paramInstru，对可声明项执行 bridge.set / 复合直调。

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

    from ctrl.bridge._migrate import _PARAM_MAP

    composite_idx = _composite_index(bridge)
    agg_buckets: Dict[str, dict] = {}   # device -> {"axes": [...], "offsets": {}}
    handled: Set[str] = set()

    for entry in paramInstru:
        try:
            key = str(entry[0])
            raw = entry[1]
        except (IndexError, TypeError):
            continue

        # ── ① 复合操作（t85：_COMPOSITE_OPS 声明承载）──
        comp = composite_idx.get(key)
        if comp is not None:
            device, op = comp
            agg = op.get("aggregate")
            if agg is not None:
                # 聚合项：收集到批量桶（电极 axes/offsets），不立即下发
                bucket = agg_buckets.setdefault(
                    device, {"axes": [None, None, None], "offsets": {}})
                if agg.get("slot") == "axes":
                    bucket["axes"][int(agg["index"])] = raw
                else:
                    bucket["offsets"][str(agg["label"])] = raw
                handled.add(key)
                continue
            if _dispatch_composite(bridge, device, op, raw, warn):
                handled.add(key)
            continue

        # ── ② 普通旧名：_PARAM_MAP + timing 校验（t80）──
        resolved = resolve_timing_entry(key, bridge)
        if resolved is None:
            # P4a 缺口提示：有 _PARAM_MAP 映射但参数未标 timing（不丢，走旧分支）
            mapped = _PARAM_MAP.get(key)
            if mapped is not None and not isinstance(mapped, str):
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

    # ── ③ 聚合批量（电极）：三轴 + offsets → 一次批量下发 ──
    for device, bucket in agg_buckets.items():
        _dispatch_composite_bulk(bridge, device, bucket, warn)

    return handled
