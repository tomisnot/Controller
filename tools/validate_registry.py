#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_registry.py — sim/instrument_registry.json 结构校验工具（t53）
======================================================================

背景
----
历史上 `instruments` 段曾混入字符串注释键（t35 引入），导致
`sim.scpi_devices.register_all_from_registry` 消费注册表时崩溃。
本工具用于在手工/自动改动 registry 后快速把关结构，防止回归。

校验内容
--------
1. **类型**：`instruments` 段每个值必须是 dict；非 dict 即 FAIL
   （`_comment*` 等下划线元数据键默认记 INFO 跳过，`--strict` 下算错）。
2. **必填字段**：mode / driver / 地址（按 driver 分派）——
   - pyvisa      → `address` 或 `visa_address`（VISA 资源名格式）
   - socket      → `ip`(IPv4) + `port`(1-65535)，或 `labels` 复合子表
   - Serial/DummySerial → `serial_port` 或 `port`（COMx 格式）
   - PyDAQmx_fake → `device`（/DevN 格式）
   - PulseStreamer → `ip` + `port`
   SCPI 驱动（pyvisa/socket）还必须有非空 `engine_name`（wiring 路由用）。
3. **cmd_table**：若存在必须是非空字符串，且必须命中
   `sim/scpi_devices.py` 的 `_CMD_TABLE_FACTORIES` 的 key
   （优先 import 读取；环境不允许时回退为正则解析源文件）。
4. **跨设备**：engine_name 不得重名（Engine 注册键冲突）；
   共享 ip:port 端点（同机双通道）记 INFO；`_t5_socket_routes` /
   `_t5_visa_routes` 与 instruments 交叉核对（名字不存在 / 地址不一致 → WARN）。
5. **说明书一致性（S4，t65 P0a）**：适配器 `_PARAMS`/旧 `_SUPPORTED_PARAMS` 声明名
   均可被 `_resolve_param` 解析、别名唯一无碰撞（防 RB1 别名缺失类）。

输出
----
逐条 `[设备.检查项] [级别] 说明` + 汇总 + 结果行。
级别：PASS / FAIL / WARN / INFO（内部级别 META/PLACE 在普通模式显示为
INFO，`--strict` 下升级为 FAIL）。

用法
----
    python tools/validate_registry.py                  # 默认 registry
    python tools/validate_registry.py --registry 路径   # 自定义路径
    python tools/validate_registry.py --strict         # 元数据键/占位/WARN 全算错

退出码：0 = 通过；1 = 存在错误（含 --strict 升级项）。

依赖：仅 Python 标准库（argparse / json / re / sys / pathlib / typing）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# 路径与常量
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent          # tools/ 的上级 = 项目根
DEFAULT_REGISTRY = PROJECT_ROOT / "sim" / "instrument_registry.json"

# 走 SCPI 引擎的驱动（需要 engine_name；其余驱动不进引擎）
SCPI_DRIVERS = {"pyvisa", "socket"}
# register_all_from_registry 明确跳过的设备（不走 SCPI 引擎）
SKIP_NAMES = {"NI_DAQ", "Arduino", "PulseStreamer"}

# 占位符集合：视为"待定"，默认 INFO（--strict 下算错）
PLACEHOLDERS = {"TBD", "", "-", "TODO", "N/A", "NULL", "NONE"}

# --- 地址格式正则 -----------------------------------------------------------
_RE_IPV4 = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")
_RE_VISA_GPIB = re.compile(r"^GPIB\d*(?:::\d+){1,2}(?:::INSTR)?$")                 # GPIB::23 / GPIB0::10::INSTR
_RE_VISA_USB = re.compile(r"^USB\d*::0x[0-9A-Fa-f]+::0x[0-9A-Fa-f]+::.+::\d+::INSTR$")   # USB0::厂商::型号::序列号::接口::INSTR
_RE_VISA_TCPIP = re.compile(r"^TCPIP\d*::[^:\s]+::(?:inst0|HISLIP\d*)(?:::INSTR)?$")  # TCPIP0::h::inst0 / TCPIP::h::HISLIP0::INSTR
_RE_COM = re.compile(r"^COM\d+$")
_RE_DEV = re.compile(r"^/Dev\d+(/\S*)?$")

# 内部严重级：FAIL / WARN / META（元数据键）/ PLACE（占位值）/ INFO
_FAIL, _WARN, _META, _PLACE, _INFO = "FAIL", "WARN", "META", "PLACE", "INFO"


def _display(level: str, strict: bool) -> str:
    """内部级别 → 显示级别（--strict 把 META/PLACE/WARN 升级为 FAIL）。"""
    if strict and level in (_WARN, _META, _PLACE):
        return _FAIL
    if level == _META or level == _PLACE:
        return _INFO
    return level


def _is_ipv4(s: str) -> bool:
    m = _RE_IPV4.match(s.strip())
    if not m:
        return False
    return all(0 <= int(g) <= 255 for g in m.groups())


def _is_placeholder(v: Any) -> bool:
    return isinstance(v, str) and v.strip().upper() in PLACEHOLDERS


# ---------------------------------------------------------------------------
# _CMD_TABLE_FACTORIES 读取：优先 import，失败回退正则解析源文件
# ---------------------------------------------------------------------------
def load_cmd_table_keys(registry_path: Path) -> Tuple[Optional[Set[str]], str]:
    """返回 (命令表 key 集合 或 None, 来源说明)。"""
    roots = []
    for cand in (registry_path.resolve().parent.parent, PROJECT_ROOT):  # <root>/sim/x.json → 项目根
        if cand not in roots:
            roots.append(cand)

    # 1) import sim.scpi_devices（与消费方 register_all_from_registry 同源，最可靠）
    last_err: Optional[str] = None
    for base in roots:
        s = str(base)
        if s not in sys.path:
            sys.path.insert(0, s)
        try:
            mod = __import__("sim.scpi_devices", fromlist=["_CMD_TABLE_FACTORIES"])
            keys = set(getattr(mod, "_CMD_TABLE_FACTORIES", {}).keys())
            if keys:
                return keys, f"import sim.scpi_devices (@ {s})"
        except Exception as e:  # noqa: BLE001 — 任何导入失败都降级到正则回退
            last_err = f"{type(e).__name__}: {e}"

    # 2) 回退：正则解析 scpi_devices.py 源码中 _CMD_TABLE_FACTORIES 字面量的 key
    for base in roots:
        src = base / "sim" / "scpi_devices.py"
        if not src.is_file():
            continue
        try:
            text = src.read_text(encoding="utf-8")
            m = re.search(r"_CMD_TABLE_FACTORIES[^=]*=\s*\{(.*?)\n\}", text, re.S)
            if m:
                keys = set(re.findall(r'''"([A-Za-z0-9_]+)"\s*:''', m.group(1)))
                if keys:
                    note = f"regex fallback ({src.name})"
                    if last_err:
                        note += f"；import 失败原因：{last_err}"
                    return keys, note
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"

    return None, f"不可用（{last_err or '未找到 scpi_devices.py'}）"


# ---------------------------------------------------------------------------
# 报告器
# ---------------------------------------------------------------------------
class Report:
    """收集并即时打印逐条结果，最后给汇总。"""

    def __init__(self, strict: bool) -> None:
        self.strict = strict
        self.count: Dict[str, int] = {"PASS": 0, "FAIL": 0, "WARN": 0, "INFO": 0}

    def emit(self, tag: str, level: str, msg: str) -> str:
        shown = _display(level, self.strict)
        self.count[shown] += 1
        mark = {"PASS": "[PASS]", "FAIL": "[FAIL]", "WARN": "[WARN]", "INFO": "[INFO]"}[shown]
        print(f"{mark} [{tag}] {msg}")
        return shown

    @property
    def n_fail(self) -> int:
        return self.count["FAIL"]

    def summary(self, n_devices: int, n_meta: int) -> None:
        total = sum(self.count.values())
        print("=" * 64)
        print(f"汇总: 设备条目 {n_devices} + 元数据键 {n_meta} | "
              f"检查共 {total} 条 → "
              f"PASS {self.count['PASS']} | FAIL {self.count['FAIL']} | "
              f"WARN {self.count['WARN']} | INFO {self.count['INFO']}")
        if self.strict:
            print("(--strict 模式：WARN / 元数据键 / 占位值均已升级为 FAIL)")
        verdict = "PASS ✅" if self.n_fail == 0 else "FAIL ❌"
        print(f"结果: {verdict}  (exit {1 if self.n_fail else 0})")


# ---------------------------------------------------------------------------
# 单设备校验
# ---------------------------------------------------------------------------
def _chk_str_nonempty(out: List[Tuple[str, str, str]], tag: str, name: str,
                      value: Any, what: str) -> bool:
    if isinstance(value, str) and value.strip():
        out.append(("PASS", f"{name}.{tag}", f"{what} = '{value}'"))
        return True
    out.append((_FAIL, f"{name}.{tag}", f"{what} 缺失或不是非空字符串（实际: {value!r}）"))
    return False


def _addr_findings(tag: str, name: str, kind: str, value: Any,
                   what: str) -> List[Tuple[str, str, str]]:
    """单值地址校验。kind: visa | ipv4 | port | com | dev。"""
    if value is None:
        return [(_FAIL, f"{name}.{tag}", f"{what} 缺失")]
    if _is_placeholder(value):
        return [(_PLACE, f"{name}.{tag}", f"{what} = '{value}' 为占位值（待补全）")]
    ok = False
    if kind == "visa":
        ok = any(rx.match(str(value)) for rx in (_RE_VISA_GPIB, _RE_VISA_USB, _RE_VISA_TCPIP))
    elif kind == "ipv4":
        ok = _is_ipv4(str(value))
    elif kind == "port":
        ok = isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 65535
    elif kind == "com":
        ok = bool(_RE_COM.match(str(value)))
    elif kind == "dev":
        ok = bool(_RE_DEV.match(str(value)))
    if ok:
        return [("PASS", f"{name}.{tag}", f"{what} = '{value}' 格式合法")]
    hint = {
        "visa": "应为 GPIB::n / GPIBb::n::INSTR / USB0::0x..::0x..::SN::0::INSTR / TCPIP[b]::host::inst0|HISLIPn",
        "ipv4": "应为点分十进制 IPv4（每段 0-255）",
        "port": "应为 1-65535 的整数",
        "com": "应为 COM<数字>（如 COM5）",
        "dev": "应为 /Dev<N>[...]（如 /Dev1）",
    }[kind]
    return [(_FAIL, f"{name}.{tag}", f"{what} = '{value}' 格式非法：{hint}")]


def check_device(name: str, info: Dict[str, Any],
                 cmd_keys: Set[str]) -> List[Tuple[str, str, str]]:
    """对单个设备条目做全部结构检查，返回 (level, tag, msg) 列表。"""
    out: List[Tuple[str, str, str]] = []

    # ---- 设备内下划线元数据键（_comment/_note/_alias_for/...）--------------
    meta_keys = sorted(k for k in info if isinstance(k, str) and k.startswith("_"))
    if meta_keys:
        out.append((_META, f"{name}.M", f"元数据键 {meta_keys}（消费方忽略，--strict 下算错）"))

    # ---- F1/F2: mode / driver -------------------------------------------
    if not _chk_str_nonempty(out, "F1", name, info.get("mode"), "mode"):
        pass  # 后续检查仍继续，尽量一次报全
    driver = info.get("driver")
    has_driver = _chk_str_nonempty(out, "F2", name, driver, "driver")

    # ---- F3: engine_name（SCPI 驱动必需）---------------------------------
    en = info.get("engine_name")
    drv = driver if isinstance(driver, str) else ""
    if drv in SCPI_DRIVERS:
        _chk_str_nonempty(out, "F3", name, en,
                          "engine_name（SCPI 驱动必需，wiring 路由用）")
    elif en is None:
        out.append((_INFO, f"{name}.F3", "engine_name=null（非 SCPI 设备，正常）"))
    else:
        _chk_str_nonempty(out, "F3", name, en, "engine_name")

    # ---- A*: 地址（按 driver 分派）---------------------------------------
    if has_driver:
        if drv == "pyvisa":
            addr = info.get("address", info.get("visa_address"))
            out.extend(_addr_findings("A1", name, "visa", addr,
                                      "address/visa_address"))
        elif drv == "socket":
            if isinstance(info.get("labels"), dict):
                out.append(("PASS", f"{name}.A1",
                            f"复合设备：labels 子表 {len(info['labels'])} 台（详见 L* 检查）"))
            else:
                out.extend(_addr_findings("A1", name, "ipv4", info.get("ip"), "ip"))
                out.extend(_addr_findings("A2", name, "port", info.get("port"), "port"))
        elif drv in ("Serial", "DummySerial"):
            sp = info.get("serial_port")
            if sp is None:
                sp = info.get("port") if _RE_COM.match(str(info.get("port", ""))) else None
            out.extend(_addr_findings("A1", name, "com", sp, "serial_port/port"))
        elif drv == "PyDAQmx_fake":
            out.extend(_addr_findings("A1", name, "dev", info.get("device"), "device"))
        elif drv == "PulseStreamer":
            out.extend(_addr_findings("A1", name, "ipv4", info.get("ip"), "ip"))
            out.extend(_addr_findings("A2", name, "port", info.get("port"), "port"))
        else:
            out.append((_WARN, f"{name}.A1",
                        f"未知 driver '{drv}'，跳过地址强校验"))

    # ---- C1: cmd_table ---------------------------------------------------
    ct = info.get("cmd_table")
    if ct is None:
        out.append((_INFO, f"{name}.C1",
                    "无 cmd_table（选表走 scpi_family 兜底）" if drv in SCPI_DRIVERS
                    else "无 cmd_table（非 SCPI 设备，正常）"))
    elif not isinstance(ct, str) or not ct.strip():
        out.append((_FAIL, f"{name}.C1", f"cmd_table 必须是非空字符串（实际: {ct!r}）"))
    elif ct not in cmd_keys:
        out.append((_FAIL, f"{name}.C1",
                    f"cmd_table='{ct}' 不在 _CMD_TABLE_FACTORIES（可选: {sorted(cmd_keys)}）"))
    else:
        out.append(("PASS", f"{name}.C1", f"cmd_table='{ct}' ∈ _CMD_TABLE_FACTORIES"))

    # ---- C2: scpi_family（若存在须非空字符串）------------------------------
    fam = info.get("scpi_family")
    if fam is not None:
        _chk_str_nonempty(out, "C2", name, fam, "scpi_family")

    # ---- P1: sim_port 轻量类型检查 ----------------------------------------
    simp = info.get("sim_port")
    if simp is not None and (not isinstance(simp, int) or isinstance(simp, bool) or simp < 0):
        out.append((_WARN, f"{name}.P1",
                    f"sim_port={simp!r} 非法（应为 >=0 整数，0=自动分配）"))

    # ---- L*: labels 复合子表（如 AWG_electrodes 的 8 台 3D 电极）-----------
    labels = info.get("labels")
    if labels is not None:
        if not isinstance(labels, dict):
            out.append((_FAIL, f"{name}.L0", f"labels 必须是 dict（实际: {type(labels).__name__}）"))
        else:
            seen_engines: Dict[str, str] = {}
            for lbl, linfo in labels.items():
                if not isinstance(linfo, dict):
                    out.append((_FAIL, f"{name}.L.{lbl}",
                                f"label 值必须是 dict（实际: {type(linfo).__name__}）"))
                    continue
                out.extend(_addr_findings(f"L.{lbl}.ip", name, "ipv4",
                                          linfo.get("ip"), f"labels[{lbl}].ip"))
                ch = linfo.get("channel")
                if ch in ("C1", "C2"):
                    out.append(("PASS", f"{name}.L.{lbl}.ch", f"channel='{ch}' 合法"))
                else:
                    out.append((_FAIL, f"{name}.L.{lbl}.ch",
                                f"channel 应为 'C1'/'C2'（实际: {ch!r}）"))
                eng = linfo.get("engine_name")
                if isinstance(eng, str) and eng.strip():
                    if eng in seen_engines:
                        out.append((_FAIL, f"{name}.L.{lbl}.eng",
                                    f"engine_name='{eng}' 与 labels[{seen_engines[eng]}] 重复"))
                    else:
                        seen_engines[eng] = lbl
                        out.append(("PASS", f"{name}.L.{lbl}.eng", f"engine_name='{eng}'"))
                else:
                    out.append((_FAIL, f"{name}.L.{lbl}.eng",
                                f"labels[{lbl}].engine_name 缺失或非法（实际: {eng!r}）"))
            # 与 _3d_electrode_engine_names 清单交叉核对（若提供）
            declared = info.get("_3d_electrode_engine_names")
            if isinstance(declared, list):
                if set(declared) == set(seen_engines):
                    out.append(("PASS", f"{name}.L.xref",
                                f"_3d_electrode_engine_names 与 labels 一致（{len(declared)} 台）"))
                else:
                    out.append((_WARN, f"{name}.L.xref",
                                f"_3d_electrode_engine_names {sorted(map(str, declared))} "
                                f"与 labels 实际 {sorted(seen_engines)} 不一致"))
    return out


# ---------------------------------------------------------------------------
# 跨设备 / 顶层段校验
# ---------------------------------------------------------------------------
def check_cross(registry: Dict[str, Any],
                instruments: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    out: List[Tuple[str, str, str]] = []

    # ---- X1: engine_name 全局唯一（Engine 注册键不得冲突）-------------------
    owners: Dict[str, str] = {}
    for name, info in instruments.items():
        if not isinstance(info, dict):
            continue
        eng = info.get("engine_name")
        if isinstance(eng, str) and eng.strip():
            if eng in owners:
                out.append((_FAIL, "X1.engine_dup",
                            f"engine_name='{eng}' 被 {owners[eng]} 与 {name} 重复占用"))
            else:
                owners[eng] = name
    if not any(l == _FAIL for l, t, _ in out if t == "X1.engine_dup"):
        out.append(("PASS", "X1.engine_dup", f"全部 engine_name 唯一（{len(owners)} 个）"))

    # ---- X2: 共享 ip:port 端点（同机双通道，设计如此 → INFO）---------------
    eps: Dict[str, List[str]] = {}
    for name, info in instruments.items():
        if not isinstance(info, dict) or info.get("driver") != "socket":
            continue
        ip, port = info.get("ip"), info.get("port")
        if isinstance(ip, str) and _is_ipv4(ip) and isinstance(port, int):
            eps.setdefault(f"{ip}:{port}", []).append(name)
    shared = {k: v for k, v in eps.items() if len(v) > 1}
    if shared:
        detail = "; ".join(f"{k} ← {','.join(v)}" for k, v in sorted(shared.items()))
        out.append((_INFO, "X2.shared_ep", f"共享端点（同机双通道，正常）: {detail}"))
    else:
        out.append(("PASS", "X2.shared_ep", "无共享 socket 端点（或均为单设备独占）"))

    # ---- X3: _t5_socket_routes 交叉核对 ------------------------------------
    routes = registry.get("_t5_socket_routes")
    if isinstance(routes, dict):
        checked = 0
        for rname, rval in routes.items():
            if isinstance(rname, str) and rname.startswith("_"):
                continue
            if not isinstance(rval, dict) or ("ip" not in rval and "port" not in rval):
                continue  # 纯注释型条目（如 AWG_electrodes 的说明项）
            checked += 1
            dev = instruments.get(rname)
            if not isinstance(dev, dict):
                out.append((_WARN, "X3.socket_routes",
                            f"路由 '{rname}' 在 instruments 中不存在"))
                continue
            for fld in ("ip", "port"):
                if fld in rval and rval.get(fld) != dev.get(fld):
                    if _is_placeholder(str(rval.get(fld))) or _is_placeholder(str(dev.get(fld))):
                        out.append((_INFO, "X3.socket_routes",
                                    f"{rname}.{fld} 含占位值（route={rval.get(fld)!r}, "
                                    f"instruments={dev.get(fld)!r}）"))
                    else:
                        out.append((_WARN, "X3.socket_routes",
                                    f"{rname}.{fld} 不一致: route={rval.get(fld)!r} vs "
                                    f"instruments={dev.get(fld)!r}"))
        out.append(("PASS", "X3.socket_routes", f"_t5_socket_routes 核对完成（{checked} 条有效路由）"))

    # ---- X4: _t5_visa_routes 交叉核对 --------------------------------------
    vroutes = registry.get("_t5_visa_routes")
    if isinstance(vroutes, dict):
        checked = 0
        for rname, rval in vroutes.items():
            if isinstance(rname, str) and rname.startswith("_"):
                continue
            checked += 1
            dev = instruments.get(rname)
            if not isinstance(dev, dict):
                out.append((_WARN, "X4.visa_routes",
                            f"visa 路由 '{rname}' 在 instruments 中不存在"))
                continue
            cur = dev.get("address", dev.get("visa_address"))
            if cur != rval:
                out.append((_WARN, "X4.visa_routes",
                            f"{rname} 地址不一致: route={rval!r} vs instruments={cur!r}"))
        out.append(("PASS", "X4.visa_routes", f"_t5_visa_routes 核对完成（{checked} 条）"))

    return out


# ---------------------------------------------------------------------------
# S4 说明书一致性（t65 P0a）：_PARAMS/_SUPPORTED_PARAMS 声明 ↔ _resolve_param
# ---------------------------------------------------------------------------

def check_param_specs(rep: "Report") -> List[Tuple[str, str, str]]:
    """适配器说明书一致性校验（防 RB1 别名缺失类 bug，设计六.3）。

    逐适配器类（经 _AdapterFactory 真实装配路径）：
      S4.1  每个声明名（_PARAMS 键 / 旧 _SUPPORTED/_BASE/_EXTRA 名）可被
            _resolve_param 解析回自身（canonical 可解析）
      S4.2  _PARAMS 的 aliases 均解析到其规范名（无别名漂移）
      S4.3  同一别名不映射到两个不同规范名（无碰撞）

    依赖项目模块（bridge/adapter），惰性导入；不可导入时 WARN 跳过（保持
    stdlib-only 的纯 JSON 校验路径不受影响）。
    """
    out: List[Tuple[str, str, str]] = []
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from bridge.core import _AdapterFactory, _prepopulate_factory
        from bridge.ports import DevicePort as _BasePort
        _prepopulate_factory()
    except Exception as exc:  # noqa: BLE001
        out.append((_WARN, "S4.adapter_import",
                    f"适配器类不可导入，说明书校验跳过: {type(exc).__name__}: {exc}"))
        return out

    # 显式走基类实现（classmethod.__func__ 取底层函数，显式传 cls）：
    # eom/rf/rf_extra 有旧"实例方法" _resolve_param/_supported_params 遮蔽新类方法
    # （P0b 迁移时删除）；S4 校验的是说明书声明级契约（基类逻辑）
    base_declared = _BasePort.__dict__["_declared_param_names"].__func__
    base_resolve = _BasePort.__dict__["_resolve_param"].__func__

    classes: Dict[type, list] = {}
    for key, (cls, _kwargs) in _AdapterFactory._REGISTRY.items():
        classes.setdefault(cls, []).append(key)

    n_cls = 0
    for cls, keys in classes.items():
        n_cls += 1
        tag = f"S4.{cls.__name__}"
        try:
            names = list(base_declared(cls))
        except Exception as exc:  # noqa: BLE001
            out.append((_FAIL, tag, f"{cls.__name__} _declared_param_names 异常: {exc}"))
            continue

        # S4.1：声明名均可 resolve 回自身
        bad = [n for n in names
               if base_resolve(cls, n) != n]
        if bad:
            out.append((_FAIL, tag, f"声明名不可解析: {sorted(bad)}（防 RB1 别名缺失类）"))
        # S4.2/S4.3：_PARAMS 别名唯一且映射正确
        alias_map: Dict[str, str] = {}
        for canonical, meta in getattr(cls, "_PARAMS", {}).items():
            for alias in meta.get("aliases", ()):
                resolved = base_resolve(cls, alias)
                if resolved != canonical:
                    out.append((_FAIL, tag,
                                f"别名 {alias!r} 应解析到 {canonical!r}，实际 {resolved!r}"))
                prev = alias_map.get(alias)
                if prev is not None and prev != canonical:
                    out.append((_FAIL, tag,
                                f"别名 {alias!r} 碰撞: {prev!r} 与 {canonical!r}"))
                alias_map[alias] = canonical
        # 兼容旧别名表
        for alias, canonical in getattr(cls, "_PARAM_ALIASES", {}).items():
            if base_resolve(cls, alias) != canonical:
                out.append((_FAIL, tag, f"旧别名表 {alias!r}→{canonical!r} 解析不一致"))
        if not any(lvl == _FAIL for lvl, t, _m in out if t == tag):
            out.append(("PASS", tag,
                        f"{cls.__name__} 说明书一致（{len(names)} 参数，"
                        f"keys={sorted(keys)[:4]}{'…' if len(keys) > 4 else ''}）"))

    out.append(("PASS", "S4.summary", f"说明书一致性校验完成（{n_cls} 个适配器类）"))
    return out


# ---------------------------------------------------------------------------
# S5 扫描发现等价（t69 P1a）：说明书发现 vs 装配基线（limb_map）
# ---------------------------------------------------------------------------

def check_discovery_equivalence(rep: "Report") -> List[Tuple[str, str, str]]:
    """S5: 发现结果 ⊇ 装配基线（limb_map）+ 新增均为声明型 registry 设备。

    t118 S2 起：registry 顶层无适配器的设备（NI_DAQ/DG535×2/AWG_electrodes/
    VSG_KSWVSG02）以"声明型适配器"（devices/adapters/declarations.py）补齐——
    发现器结果 = 装配基线 + 声明迁入设备（超集合法）。校验语义：
      1. limb 基线每个名字仍在 discovery 且类映射一致（无漂移/漏登记）；
      2. discovery − limb 的每个名字都必须带连接声明（DEVICE_META.connection /
         connections 解析非 None）——否则是"说明书缺失却多出来"的意外登记；
      3. kwargs 的行为等价由 G1b 适配器冒烟运行时把关。
    （S4 将删除 limb_map，本检查改为"发现自洽"。）
    """
    out: List[Tuple[str, str, str]] = []
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from bridge.device_discovery import (connection_of,
                                             discover_device_registrations)
        from bridge.limb_map import LIMB_ADAPTERS
    except Exception as exc:  # noqa: BLE001
        out.append((_WARN, "S5.discovery_import",
                    f"发现器不可导入，扫描等价校验跳过: {type(exc).__name__}: {exc}"))
        return out
    try:
        disc = discover_device_registrations()
    except Exception as exc:  # noqa: BLE001
        out.append((_FAIL, "S5.discovery", f"发现器异常: {type(exc).__name__}: {exc}"))
        return out
    # 1) limb 基线 ⊆ discovery 且类一致
    n_fail = 0
    for n in sorted(LIMB_ADAPTERS):
        entry = disc.get(n)
        if entry is None:
            out.append((_FAIL, "S5.discovery",
                        f"基线设备 {n} 不在发现结果（说明书缺失/名字漂移）"))
            n_fail += 1
        elif entry[0] is not LIMB_ADAPTERS[n][0]:
            out.append((_FAIL, "S5.discovery",
                        f"类不一致: {n}: discovery={entry[0].__name__} "
                        f"vs baseline={LIMB_ADAPTERS[n][0].__name__}"))
            n_fail += 1
    if n_fail == 0:
        out.append(("PASS", "S5.baseline",
                    f"装配基线 {len(LIMB_ADAPTERS)} 项全部在发现结果且类映射一致"))
    # 2) 多余登记必须是声明型 registry 设备（带连接说明书）
    extra = sorted(set(disc) - set(LIMB_ADAPTERS))
    bad_extra = [n for n in extra if connection_of(disc[n][0], n) is None]
    if bad_extra:
        for n in bad_extra:
            out.append((_FAIL, "S5.extra",
                        f"多余登记 {n} 无连接声明（既不在基线又非 registry 声明设备）"))
    else:
        out.append(("PASS", "S5.extra",
                    f"多余登记 {len(extra)} 项均为声明型 registry 设备"
                    f"（{sorted(extra)}）" if extra else "无多余登记"))
        out.append(("PASS", "S5.summary",
                    f"说明书发现 {len(disc)} 项（基线 {len(LIMB_ADAPTERS)} + "
                    f"声明迁入 {len(extra)}）——扫描自动装配等价"))
    return out


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    # Windows 控制台中文输出保护
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    ap = argparse.ArgumentParser(
        prog="validate_registry",
        description="sim/instrument_registry.json 结构校验工具（标准库实现，t53）",
        epilog="示例: python tools/validate_registry.py --strict\n"
               "退出码: 0=通过, 1=存在错误",
    )
    ap.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                    help=f"registry JSON 路径（默认: {DEFAULT_REGISTRY.name}）")
    ap.add_argument("--strict", action="store_true",
                    help="严格模式：元数据键(_comment*)/占位值(TBD)/WARN 一律计为 FAIL")
    args = ap.parse_args(argv)

    reg_path = Path(args.registry)
    rep = Report(strict=args.strict)

    print("=" * 64)
    print("instrument_registry.json 结构校验（t53）")
    print(f"  registry : {reg_path}")
    print(f"  模式     : {'STRICT' if args.strict else 'normal'}")

    # ---- J1: JSON 可解析 ----------------------------------------------------
    if not reg_path.is_file():
        print(f"[FAIL] [J1] 文件不存在: {reg_path}")
        return 1
    try:
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"[FAIL] [J1] JSON 解析失败: {e}")
        return 1
    print(f"[PASS] [J1] JSON 解析成功")

    # ---- J2: 顶层结构 -------------------------------------------------------
    if not isinstance(registry, dict) or not isinstance(registry.get("instruments"), dict):
        print("[FAIL] [J2] 顶层必须是 dict 且包含 dict 类型的 'instruments' 段")
        return 1
    instruments = registry["instruments"]
    dev_items = {k: v for k, v in instruments.items()
                 if not (isinstance(k, str) and k.startswith("_"))}
    meta_items = {k: v for k, v in instruments.items()
                  if isinstance(k, str) and k.startswith("_")}
    print(f"[PASS] [J2] instruments 段为 dict（{len(dev_items)} 个设备条目"
          f" + {len(meta_items)} 个 '_' 元数据键）")
    for mk, mv in meta_items.items():
        rep.emit(mk, _META, f"注释/元数据键（值类型 {type(mv).__name__}，消费方应跳过）")
    dm = registry.get("default_mode")
    if dm is None:
        rep.emit("J3.default_mode", _WARN, "顶层缺少 default_mode（建议显式写 'fake'/'hardware'）")
    elif dm in ("fake", "hardware"):
        rep.emit("J3.default_mode", "PASS", f"default_mode='{dm}'")

    # ---- cmd_table 合法值域 -------------------------------------------------
    cmd_keys, src_note = load_cmd_table_keys(reg_path)
    if cmd_keys:
        print(f"[PASS] [J4] _CMD_TABLE_FACTORIES 读取成功（{src_note}）：{sorted(cmd_keys)}")
    else:
        print(f"[FAIL] [J4] 无法确定 _CMD_TABLE_FACTORIES（{src_note}）——cmd_table 引用检查跳过")
        cmd_keys = set()

    # ---- 逐设备 -------------------------------------------------------------
    print("-" * 64)
    print("逐设备校验:")
    findings: List[Tuple[str, str, str]] = []
    for name, info in instruments.items():
        if not isinstance(name, str) or name.startswith("_"):
            continue  # 元数据键已在 J2/M* 处理
        if not isinstance(info, dict):
            # 历史事故场景（t35）：instruments 里混入字符串注释 —— 必须 FAIL
            rep.emit(f"{name}.T", _FAIL,
                     f"值必须是 dict（实际: {type(info).__name__} = {str(info)[:60]!r}）"
                     f"—— 这正是 register_all_from_registry 曾崩溃的原因")
            continue
        findings.extend(check_device(name, info, cmd_keys))

    findings.extend(check_cross(registry, instruments))
    findings.extend(check_param_specs(rep))
    findings.extend(check_discovery_equivalence(rep))

    # 统一输出逐条结果（保持插入顺序）
    for level, tag, msg in findings:
        rep.emit(tag, level, msg)

    rep.summary(len(dev_items), len(meta_items))
    return 1 if rep.n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
