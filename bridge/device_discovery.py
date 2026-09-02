# -*- coding: utf-8 -*-
"""
bridge/device_discovery.py — 设备说明书驱动发现与装配清单（t69 P1a）

替代 limb_map.py 人工登记：扫描 devices/adapters/*.py 的适配器类，
读类内说明书（DEVICE_META.name / DEVICE_NAME / DEVICE_NAMES / device_name
类属性 + DEVICE_META.connection + _PARAMS）→ 生成装配清单
{登记名: (AdapterClass, 构造特异 kwargs)}，交由 _AdapterFactory 注册。

名字来源解析顺序（类级）：
  1. DEVICE_NAMES（多实例类，如 BlueAWGAdapter → AWGGenerator/AWG_BlueAOM）
  2. DEVICE_META["name"]（awg/vsg 复杂族）
  3. DEVICE_NAME（eom/rf/rf_extra 类属性）
  4. device_name（mw 类属性，小写约定）
  5. 电极 labels 协调：类构造接受 device_name 且无声明名（ElectrodeAdapter）
     → registry AWG_electrodes.labels / _DEFAULT_LABELS 的 8 名 V000-V111

kwargs 语义（与 limb_map 等价）：
  - device_name：构造接受时传（electrode/awg/mw）
  - channel：DEVICE_META.connection.channel 非空时传（rf/rf_extra）
    对 registry 设备 _build_kwargs 会用 spec.channel 覆盖（现状即如此）；
    对 registry 外设备由类 DEFAULT_CHANNEL 兜底（与 limb_map 显式值一致）。

等价门禁：validate_registry S5 断言 发现结果键集/类映射 == LIMB_ADAPTERS；
kwargs 的行为等价由 G1b 适配器冒烟（C4A-C4E2）运行时把关。

新增设备自动识别（docs/device_discovery.md）：
  在 devices/adapters/<family>.py 定义 DevicePort 子类 + DEVICE_META/
  DEVICE_NAMES + _PARAMS → 扫描即登记，无需改 limb_map/registry。
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from typing import Any, Dict, List, Optional, Tuple

_ADAPTER_PKG = "devices.adapters"


def discover_adapter_classes() -> Dict[str, type]:
    """扫描 devices/adapters/*.py → {类名: 适配器类}。

    收集条件：DevicePort 子类、非基类本身、类名不以 '_' 开头
    （_EOMAdapterBase/_RFAdapterBase/_MWBase 等抽象基类被排除）。
    """
    from bridge.ports import DevicePort
    import devices.adapters as pkg

    classes: Dict[str, type] = {}
    for modinfo in pkgutil.iter_modules(pkg.__path__):
        if modinfo.name.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"{_ADAPTER_PKG}.{modinfo.name}")
        except Exception as exc:  # noqa: BLE001
            print(f"[device_discovery] 跳过模块 {modinfo.name}: {type(exc).__name__}: {exc}")
            continue
        for obj in vars(mod).values():
            # 只收集本模块定义的类（排除 from bridge.ports import 进来的 SetpointPort 等）
            if (isinstance(obj, type) and getattr(obj, "__module__", "") == mod.__name__
                    and issubclass(obj, DevicePort)
                    and obj is not DevicePort
                    and not obj.__name__.startswith("_")):
                classes[obj.__name__] = obj

    # 基类过滤：被本集合内其他类继承的类——仅当它**没有自身的真实设备名**
    # （DEVICE_NAME/device_name/DEVICE_NAMES 类属性）时才视为族基类剔除：
    #   - SiglentSDGAdapter（仅 DEVICE_META.name="AWG" 占位）→ 剔除
    #   - VSGAdapter（DEVICE_NAME="VSG_SinolinkSLVS44A" 真设备）→ 保留
    inner_bases = set()
    class_set = set(classes.values())
    for cls in classes.values():
        inner_bases.update(b for b in cls.__bases__ if b in class_set)
    for name in [n for n, c in classes.items()
                 if c in inner_bases and not (_class_attr(c, "DEVICE_NAMES",
                                                          "DEVICE_NAME", "device_name") or None)]:
        del classes[name]
    return classes


def _class_attr(cls: type, *names: str) -> Optional[Any]:
    """取类自身 dict 属性（不沿 MRO 继承，避免基类占位值干扰）。"""
    for n in names:
        if n in cls.__dict__:
            return cls.__dict__[n]
    return None


def declared_names(cls: type) -> List[str]:
    """类声明名列表（解析顺序见模块 docstring）。"""
    v = _class_attr(cls, "DEVICE_NAMES")
    if v:
        return [str(n) for n in v]
    meta = cls.__dict__.get("DEVICE_META") or {}
    n = meta.get("name")
    if n:
        return [str(n)]
    v = _class_attr(cls, "DEVICE_NAME", "device_name")
    if v:
        return [str(v)]
    return []


def _accepts_param(cls: type, param: str) -> bool:
    """类的 __init__ 是否接受指定参数（用于构造特异 kwargs 判定）。"""
    try:
        sig = inspect.signature(cls.__init__)
    except (TypeError, ValueError):
        return False
    return param in sig.parameters


def _electrode_label_names() -> List[str]:
    """电极 labels 协调：ElectrodeAdapter 服务的 V000-V111（registry/默认表）。"""
    try:
        from devices.adapters.electrode import _registry_labels
        return list(_registry_labels().keys())
    except Exception:  # noqa: BLE001
        return []


def _class_meta(cls: type) -> Dict[str, Any]:
    """类自身声明的 DEVICE_META（不沿 MRO——子类未覆写即视为无声明）。"""
    return cls.__dict__.get("DEVICE_META") or {}


def connection_of(cls: type, name: str) -> Optional[Dict[str, Any]]:
    """解析某登记名的连接说明书（t118 单一事实源）。

    解析规则（只读类自身 DEVICE_META，不沿 MRO）：
      1. DEVICE_META["connections"] 存在 → 返回 connections[name]（未列名 = 无连接）
      2. DEVICE_META["connection"] 键存在 → 返回其值（显式 None = 无连接声明）
      3. 均无 → None（registry 外设备：不进 spec/engine/wiring 派生，如
         AWG_BlueAOM/AWG_RedAOM/AddressingAWG/SPMW_AWG/PDM_AWG/PushOP/AddressingRF
         与电极 labels V000-V111）

    有连接声明的登记名 = "registry 等价设备"（旧 instrument_registry.json 顶层
    instruments）：DeviceSpec / sim 引擎注册 / wiring 路由全部据此派生。
    """
    meta = _class_meta(cls)
    conns = meta.get("connections")
    if isinstance(conns, dict):
        return conns.get(name)
    if "connection" in meta:
        return meta.get("connection")
    return None


def resolved_spec_name(cls: type, name: str) -> str:
    """登记名 → DeviceSpec 逻辑名（t118：DEVICE_META.alias_for 别名展开）。

    与旧 JSON `_alias_for` 语义一致：Arduino → synchroArduino（发现器仍报
    "Arduino"，spec/页面用别名 synchroArduino——旧 load_specs 行为）。
    """
    meta = _class_meta(cls)
    alias = meta.get("alias_for")
    if alias and isinstance(alias, str):
        return alias
    return name


def discover_device_registrations(
    specs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Tuple[type, Dict[str, Any]]]:
    """说明书驱动装配清单 {登记名: (AdapterClass, 构造特异 kwargs)}。

    specs 参数保留签名兼容（未来可从 specs 协调额外信息；当前仅类声明 +
    电极 labels 已覆盖全部登记）。
    """
    regs: Dict[str, Tuple[type, Dict[str, Any]]] = {}
    for cls in discover_adapter_classes().values():
        names = declared_names(cls)
        if not names and _accepts_param(cls, "device_name"):
            names = _electrode_label_names()  # ElectrodeAdapter → V000-V111
        for name in names:
            kwargs: Dict[str, Any] = {}
            if _accepts_param(cls, "device_name"):
                kwargs["device_name"] = name
            conn = connection_of(cls, name) or {}
            ch = conn.get("channel")
            if ch is not None and _accepts_param(cls, "channel"):
                kwargs["channel"] = ch
            regs[name] = (cls, kwargs)
    return regs


def compare_with_baseline(
    discovery: Dict[str, Tuple[type, Dict[str, Any]]],
    baseline: Dict[str, Tuple[type, Dict[str, Any]]],
) -> List[str]:
    """发现结果 vs 装配基线（limb_map）差异清单（空列表 = 等价）。

    比较键集 + 类映射（kwargs 的行为等价由 G1b 适配器冒烟运行时把关）。
    """
    diffs: List[str] = []
    d_names, b_names = set(discovery), set(baseline)
    for n in sorted(b_names - d_names):
        diffs.append(f"缺失登记: {n}")
    for n in sorted(d_names - b_names):
        diffs.append(f"多余登记: {n}")
    for n in sorted(b_names & d_names):
        if discovery[n][0] is not baseline[n][0]:
            diffs.append(
                f"类不一致: {n}: discovery={discovery[n][0].__name__} "
                f"vs baseline={baseline[n][0].__name__}")
    return diffs

# ---------------------------------------------------------------------------
# 统一设备路由（t116：简单/复杂/独立三级定档——单一路由源，替代散落的
# 名字前缀判断 is_launcher_device / awg_card_devices / main 硬编码）
# ---------------------------------------------------------------------------

def device_kind(name):
    """设备形态定档（单一事实源）：simple / complex / independent。

    读适配器 DEVICE_META.kind；未登记/未声明 → "simple"（默认模板参数表）。
    """
    try:
        from bridge.core import _AdapterFactory, _prepopulate_factory
        _prepopulate_factory()      # 幂等：装配顺序无关
        entry = _AdapterFactory._REGISTRY.get(name)
        if entry is not None:
            meta = getattr(entry[0], "DEVICE_META", None) or {}
            return meta.get("kind", "simple")
    except Exception:
        pass
    try:
        from devices.independent import is_independent
        if is_independent(name):
            return "independent"
    except Exception:
        pass
    return "simple"


def device_page(name):
    """复杂设备归属页：complex → "awg"/"vsg"（VSG_ 前缀判页）；
    simple → "instruments"（模板）；independent → "independent"。"""
    kind = device_kind(name)
    if kind == "independent":
        return "independent"
    if kind == "complex":
        return "vsg" if str(name).startswith("VSG_") else "awg"
    return "instruments"


def complex_devices(page):
    """某独立页应装配的 complex 设备清单（如 page="awg" → 全部 AWG）。"""
    try:
        from bridge.core import _AdapterFactory, _prepopulate_factory
        _prepopulate_factory()
        out = []
        for n in _AdapterFactory._REGISTRY:
            if device_page(n) == page:
                out.append(n)
        return sorted(out)
    except Exception:
        return []
