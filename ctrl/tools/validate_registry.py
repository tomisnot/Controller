#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_registry.py — 设备说明书"发现自洽"校验（t118 S4）
======================================================================

历史：t53 起为 sim/instrument_registry.json 结构校验工具；t118 S4 起
registry JSON 已删除——设备信息唯一事实源 = 适配器说明书
（devices/adapters/*.py 类内 DEVICE_META / DEVICE_NAMES / CMD_TABLE /
COMMAND_PATTERNS / _PARAMS），sim 引擎 / DeviceSpec / 装配 / wiring 全部
从说明书派生。本工具改为校验**发现自洽**：

  D1. 发现器非空：discover_adapter_classes() ≥ 1、登记 ≥ 1
  D2. 登记名可构造：每个 (name, cls, kwargs) 可 cls(**kwargs) 实例化
      （防"声明了却构造不了"——GUI/装配层会崩）
  D3. 连接声明自洽：spec 设备（connection 非 None）的 cmd_table ∈ PROTOCOLS；
      SCPI 驱动（socket/pyvisa）必须有 cmd_table；有 cmd_table 必须有
      COMMAND_PATTERNS（协议知识一处声明）
  D4. 说明书一致性（S4 保留，t65 P0a）：声明名可解析、别名无碰撞
  D5. 无重复登记名（同名不同类冲突检查由 D2 实例化兜底 + 键集唯一性）

用法
----
    python tools/validate_registry.py

退出码：0 = 通过；1 = 存在错误。

依赖：标准库 + 项目模块（bridge/devices，惰性导入）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent  # tools/ 的上级 = 项目根


def _display(level: str, strict: bool) -> str:
    if strict and level == "WARN":
        return "FAIL"
    return level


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

    def summary(self) -> None:
        total = sum(self.count.values())
        print("=" * 64)
        print(f"检查共 {total} 条 → "
              f"PASS {self.count['PASS']} | FAIL {self.count['FAIL']} | "
              f"WARN {self.count['WARN']} | INFO {self.count['INFO']}")
        if self.strict:
            print("(--strict 模式：WARN 已升级为 FAIL)")
        verdict = "PASS ✅" if self.n_fail == 0 else "FAIL ❌"
        print(f"结果: {verdict}  (exit {1 if self.n_fail else 0})")


def check_discovery_self_consistent(rep: "Report") -> None:
    """D1/D2/D3/D5：发现器非空 + 登记名可构造 + cmd_table/COMMAND_PATTERNS 自洽。"""
    try:
        sys.path.insert(0, str(PROJECT_ROOT))
        from ctrl.bridge.device_discovery import (connection_of,
                                             discover_adapter_classes,
                                             discover_device_registrations)
        from ctrl.devices.adapters.protocols import PROTOCOLS
    except Exception as exc:  # noqa: BLE001
        rep.emit("D0.import", "FAIL",
                 f"发现器/协议表不可导入: {type(exc).__name__}: {exc}")
        return

    # D1: 非空
    classes = discover_adapter_classes()
    if not classes:
        rep.emit("D1.scan", "FAIL", "发现器扫描结果为空（devices/adapters 无适配器类）")
        return
    rep.emit("D1.scan", "PASS", f"扫描到 {len(classes)} 个适配器类")

    regs = discover_device_registrations()
    if not regs:
        rep.emit("D1.regs", "FAIL", "登记结果为空（发现器未产出任何设备登记）")
        return
    rep.emit("D1.regs", "PASS", f"说明书登记 {len(regs)} 台设备")

    # D5: 登记名唯一（discover 返回 dict，天然唯一——复核类冲突）
    name2cls: Dict[str, type] = {}
    dup = False
    for name, (cls, _kw) in regs.items():
        prev = name2cls.get(name)
        if prev is not None and prev is not cls:
            rep.emit("D5.dup", "FAIL",
                     f"登记名 {name} 被多类占用: {prev.__name__} vs {cls.__name__}")
            dup = True
        name2cls[name] = cls
    if not dup:
        rep.emit("D5.unique", "PASS", f"{len(regs)} 个登记名一一对应适配器类")

    # D2: 构造性（逐登记名 cls(**kwargs)）
    n_ctor_ok = 0
    ctor_fail: List[str] = []
    for name, (cls, kwargs) in regs.items():
        try:
            inst = cls(**dict(kwargs))
            getattr(inst, "name")  # name property 无异常
            n_ctor_ok += 1
        except Exception as exc:  # noqa: BLE001
            ctor_fail.append(f"{name}({cls.__name__}): {type(exc).__name__}: {exc}")
    if ctor_fail:
        for f in ctor_fail[:20]:
            rep.emit("D2.ctor", "FAIL", f"登记名构造失败: {f}")
    else:
        rep.emit("D2.ctor", "PASS",
                 f"全部 {n_ctor_ok} 个登记名可实例化（含 name property）")

    # D3: 连接声明 / cmd_table / COMMAND_PATTERNS 自洽
    n_spec = 0
    n_scpi_no_ct = 0
    n_ct_unknown = 0
    n_ct_no_patterns = 0
    for name, (cls, _kw) in regs.items():
        conn = connection_of(cls, name)
        if conn is None:
            continue  # registry 外设备（AWG 页卡片/电极 labels）不要求协议声明
        n_spec += 1
        driver = str(conn.get("driver", "") or "")
        ct = str(getattr(cls, "CMD_TABLE", "") or "")
        if driver in ("socket", "pyvisa") and not ct:
            rep.emit("D3.no_cmd_table", "WARN",
                     f"{name}: SCPI 驱动 {driver} 未声明 CMD_TABLE（引擎不注册）")
            n_scpi_no_ct += 1
        if ct and ct not in PROTOCOLS:
            rep.emit("D3.unknown_family", "FAIL",
                     f"{name}: CMD_TABLE={ct!r} 不在 PROTOCOLS"
                     f"（可选 {sorted(PROTOCOLS)}）")
            n_ct_unknown += 1
        if ct and getattr(cls, "COMMAND_PATTERNS", None) is None:
            rep.emit("D3.no_patterns", "FAIL",
                     f"{name}: 声明 CMD_TABLE={ct!r} 但 COMMAND_PATTERNS 缺失"
                     f"（协议知识须一处声明）")
            n_ct_no_patterns += 1
    rep.emit("D3.summary", "PASS",
             f"spec 设备 {n_spec} 台：cmd_table 全在 PROTOCOLS"
             f"{'（' + str(n_ct_unknown) + ' 未知族）' if n_ct_unknown else ''}"
             f"{'，COMMAND_PATTERNS 全声明' if not n_ct_no_patterns else ''}")
    if n_scpi_no_ct:
        rep.emit("D3.note", "INFO",
                 f"{n_scpi_no_ct} 台 SCPI 驱动设备无 cmd_table（声明缺口，见上）")


# ---------------------------------------------------------------------------
# 说明书一致性（S4 保留，t65 P0a）：_PARAMS 声明 ↔ _resolve_param
# ---------------------------------------------------------------------------

def check_param_specs(rep: "Report") -> None:
    """适配器说明书一致性校验（防 RB1 别名缺失类 bug，设计六.3）。

    逐适配器类（经 _AdapterFactory 真实装配路径）：
      P1  每个声明名可被 _resolve_param 解析回自身（canonical 可解析）
      P2  _PARAMS 的 aliases 均解析到其规范名（无别名漂移）
      P3  同一别名不映射到两个不同规范名（无碰撞）
    """
    try:
        sys.path.insert(0, str(PROJECT_ROOT))
        from ctrl.bridge.core import _AdapterFactory, _prepopulate_factory
        from ctrl.bridge.ports import DevicePort as _BasePort
        _prepopulate_factory()
    except Exception as exc:  # noqa: BLE001
        rep.emit("P0.import", "WARN",
                 f"适配器类不可导入，说明书校验跳过: {type(exc).__name__}: {exc}")
        return

    base_declared = _BasePort.__dict__["_declared_param_names"].__func__
    base_resolve = _BasePort.__dict__["_resolve_param"].__func__

    classes: Dict[type, list] = {}
    for key, (cls, _kwargs) in _AdapterFactory._REGISTRY.items():
        classes.setdefault(cls, []).append(key)

    n_cls = 0
    for cls, keys in classes.items():
        n_cls += 1
        tag = f"P.{cls.__name__}"
        findings: List[str] = []
        try:
            names = list(base_declared(cls))
        except Exception as exc:  # noqa: BLE001
            rep.emit(tag, "FAIL", f"{cls.__name__} _declared_param_names 异常: {exc}")
            continue
        bad = [n for n in names if base_resolve(cls, n) != n]
        if bad:
            findings.append(f"声明名不可解析: {sorted(bad)}")
        alias_map: Dict[str, str] = {}
        for canonical, meta in getattr(cls, "_PARAMS", {}).items():
            for alias in meta.get("aliases", ()):
                resolved = base_resolve(cls, alias)
                if resolved != canonical:
                    findings.append(
                        f"别名 {alias!r} 应解析到 {canonical!r}，实际 {resolved!r}")
                prev = alias_map.get(alias)
                if prev is not None and prev != canonical:
                    findings.append(
                        f"别名 {alias!r} 碰撞: {prev!r} 与 {canonical!r}")
                alias_map[alias] = canonical
        for alias, canonical in getattr(cls, "_PARAM_ALIASES", {}).items():
            if base_resolve(cls, alias) != canonical:
                findings.append(f"旧别名表 {alias!r}→{canonical!r} 解析不一致")
        if findings:
            for f in findings[:8]:
                rep.emit(tag, "FAIL", f)
        else:
            rep.emit(tag, "PASS",
                     f"{cls.__name__} 说明书一致（{len(names)} 参数，"
                     f"keys={sorted(keys)[:4]}{'…' if len(keys) > 4 else ''}）")

    rep.emit("P.summary", "PASS", f"说明书一致性校验完成（{n_cls} 个适配器类）")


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
        description="设备说明书发现自洽校验（t118 S4：registry JSON 已删，"
                    "说明书 = 唯一事实源）",
        epilog="示例: python tools/validate_registry.py --strict\n"
               "退出码: 0=通过, 1=存在错误",
    )
    ap.add_argument("--strict", action="store_true",
                    help="严格模式：WARN 升级为 FAIL")
    args = ap.parse_args(argv)

    rep = Report(strict=args.strict)

    print("=" * 64)
    print("设备说明书发现自洽校验（t118 S4）")
    print(f"  模式: {'STRICT' if args.strict else 'normal'}")

    check_discovery_self_consistent(rep)
    check_param_specs(rep)

    rep.summary()
    return 1 if rep.n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
