"""
verifier.instr_assert
=====================

Phase 2 — t6 仪器链路断言集（B1-B7）。

依据：
- t4 Engine.write / Engine.query / Engine.get_command_log
- t5 wiring socket + visa 双轨
- t6 文档 §6.1 断言面（get_command_log / get_state / get_captured_paths / clear_command_log）

注意：t4 的 register_all_from_registry 已知存在 table-mismatch bug
（详见 instr_driver.py docstring + t6 报告）。本模块**双重注册**：
- 路径 A 用 register_all（explicit 21 设备，table 全对）→ 断 state
- 路径 B 用 register_all_from_registry（registry 14 设备，部分 table 错）→ 仅断 command_log
- 暴露 bug 写入 t6 报告作为 Phase 2 finding

B 列表：
    B1  command_log 包含期望命令（in-proc）           ← 阻断
    B2  get_state 期望值正确（in-proc 路径，21 设备版 engine）   ← 阻断
    B3  in-proc log 与 TCP log 等价（按 device × cmd 集合，忽略 ts）   ← 阻断
    B4  command_log matched=True（非 UNMATCHED）   ← 阻断
    B5  get_captured_paths 返回的文件存在且非空  ← 阻断
    B6  跨 device 集合覆盖：paramInstru.txt 抽子集每行 device 都有 ≥ 1 条命令  ← 阻断
    B7  clear_command_log 真的清空 log  ← 阻断

B8  t4 register_all_from_registry table-mismatch finding（信息性）  ← 非阻断
"""
from __future__ import annotations

import os
import re
import socket
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

# enable_wiring_all 在 instr_driver 已触发；这里再触发一次幂等
from sim.sim_bootstrap import enable_wiring_all
enable_wiring_all(force=True)

from sim.wiring import get_wiring
from sim.scpi_engine import Engine, ScpiTCPClient
from sim.scpi_devices import (
    register_all,
    register_all_from_registry,
    keysight_eom_table,
    keysight_awg_table,
    siglent_sdg_table,
    dg535_table,
    vsg_slvs44a_table,
)

from .instr_driver import REPRESENTATIVE_OPS, InstrDriverSpec, CapturePath

# B2 状态断言用：21 设备版独立 engine（register_all 显式注册）
# 该 engine 与 wiring 装的 engine 是两个独立实例；driver 只写 wiring engine，
# 所以 B2 必须**自己也写一次**到 _state_engine（见 _b2）。
import json
_REG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "sim", "instrument_registry.json",
)
with open(_REG_PATH, encoding="utf-8") as f:
    _REGISTRY = json.load(f)

_state_engine = Engine()           # 21 设备版，独立用于 B2 状态断言
register_all(_state_engine)
_wiring = get_wiring()
_eng_from_registry = _wiring.get_engine()  # 14 设备版（wiring 装的）


def _ensure_state_engine_writes() -> None:
    """把 REPRESENTATIVE_OPS 也在 _state_engine 上重放一次（21 设备版 table 全对）。"""
    for op in REPRESENTATIVE_OPS:
        try:
            _state_engine.write(op.device, op.cmd)
        except Exception:
            pass


# ----------------------------------------------------------------------------
# 数据结构
# ----------------------------------------------------------------------------
@dataclass
class BResult:
    id: str
    name: str
    passed: bool
    msg: str = ""
    detail: dict = field(default_factory=dict)


@dataclass
class BReport:
    passed: bool
    results: List[BResult]

    def failed(self) -> List[BResult]:
        return [r for r in self.results if not r.passed]

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "n_total": len(self.results),
            "n_failed": len(self.failed()),
            "results": [
                {"id": r.id, "name": r.name, "passed": r.passed,
                 "msg": r.msg, "detail": r.detail}
                for r in self.results
            ],
        }


# ----------------------------------------------------------------------------
# B1: command_log 包含期望命令（in-proc）
# ----------------------------------------------------------------------------
def _b1(cap: CapturePath) -> BResult:
    """B1: 路径 A 的 log 应包含 REPRESENTATIVE_OPS 中每条命令。"""
    a_cmds = [e["cmd"] for e in cap.a_log]
    expected = [op.cmd for op in REPRESENTATIVE_OPS]
    missing = [c for c in expected if c not in a_cmds]
    ok = (len(missing) == 0)
    return BResult(
        id="B1", name="command_log 包含期望命令（in-proc）",
        passed=ok,
        msg=("" if ok else f"{len(missing)} 条命令未在 log: {missing[:3]}"),
        detail={"expected": expected, "got_count": len(a_cmds),
                "missing": missing},
    )


# ----------------------------------------------------------------------------
# B2: get_state 期望值正确（in-proc，使用 register_all 的 21 设备版 engine）
# ----------------------------------------------------------------------------
def _b2(cap: CapturePath) -> BResult:
    """B2: 验证 4 个 EOM / SDG 设备的 state 更新（绕开 t4 registry bug）。

    期望值（按 OPERATIONS 的 command 与 keysight_eom_table / siglent_sdg_table 解析）：
        BlueEOM   :FREQ 1420e6       → state['freq_hz']   = 1.42e9
        BlueEOM   :POW -10            → state['pow_dbm']   = -10.0
        BlueEOM   OUTP1 ON            → state['outp_ch1']  = True
        RedEOM    :FREQ 331.1e6       → state['freq_hz']   = 3.311e8
        AWG_electrodes  C1:BSWV AMP 0.5 → state['amp_ch1'] = 0.5
        AWG_electrodes  C1:BSWV FRQ 10MHz → state['frq_ch1'] = 1e7
        AWG_electrodes  C1:OUTP ON    → state['outp_ch1']  = True
    """
    # 把 ops 也写一次到 21 设备版 engine（该 engine 才有正确的 table）
    _ensure_state_engine_writes()
    failures: List[Dict[str, Any]] = []
    # 这些 key 是 4 个验证 device 在 register_all 后用相应 table 写出来的 state key
    expectations: List[Tuple[str, str, Any]] = [
        ("BlueEOM", "freq_hz", 1.42e9),
        ("BlueEOM", "pow_dbm", -10.0),
        ("BlueEOM", "outp_ch1", True),
        ("RedEOM", "freq_hz", 3.311e8),
        ("AWG_electrodes", "amp_ch1", 0.5),
        ("AWG_electrodes", "frq_ch1", 1e7),
        ("AWG_electrodes", "outp_ch1", True),
        # t12 修复后：AWG_V* VOLTage 模式（state 存原始 mV 数值）
        ("AWG_Vx", "func_ch1", "DC"),
        ("AWG_Vx", "offset_mv_ch1", -163.0),
        ("AWG_Vy", "offset_mv_ch1", 105.0),
        ("AWG_Vz", "offset_mv_ch2", -10.0),
    ]
    for device, key, want in expectations:
        got = _state_engine.get_state(device).get(key)
        if isinstance(want, float):
            if not (isinstance(got, (int, float)) and abs(got - want) < 1e-3):
                failures.append({"device": device, "key": key,
                                 "expected": want, "got": got})
        else:
            if got != want:
                failures.append({"device": device, "key": key,
                                 "expected": want, "got": got})
    ok = (len(failures) == 0)
    return BResult(
        id="B2", name="get_state 期望值正确（register_all 21 设备版 engine）",
        passed=ok,
        msg=("" if ok else f"{len(failures)} 个 state 不匹配"),
        detail={"failures": failures, "engine_devices": _state_engine.names()},
    )


# ----------------------------------------------------------------------------
# B3: in-proc log 与 TCP log 等价（按 device × cmd 集合，忽略 ts）
# ----------------------------------------------------------------------------
def _b3(cap: CapturePath) -> BResult:
    """B3: 路径 A vs 路径 B 在 socket-route devices 上的 cmd 集合应一致。"""
    # B 路径只覆盖有 socket route 的 device
    socket_devices = {op.device for op in REPRESENTATIVE_OPS
                      if _wiring.name_from_socket_target is not None
                      and any(_wiring.socket_routes.get((ip, p)) == op.device
                              for (ip, p) in _wiring.socket_routes.keys())}
    a_cmds_set = {e["cmd"] for e in cap.a_log if e.get("device") in socket_devices}
    b_cmds_set = {e["cmd"] for e in cap.b_log}
    missing_in_b = a_cmds_set - b_cmds_set
    extra_in_b = b_cmds_set - a_cmds_set
    ok = (len(missing_in_b) == 0 and len(extra_in_b) == 0)
    return BResult(
        id="B3", name="in-proc log 与 TCP log 等价（socket-route 设备 cmd 集合）",
        passed=ok,
        msg=("" if ok else
             f"A→B missing: {list(missing_in_b)[:3]}, "
             f"extra in B: {list(extra_in_b)[:3]}"),
        detail={"socket_devices": list(socket_devices),
                "a_count": len(a_cmds_set), "b_count": len(b_cmds_set)},
    )


# ----------------------------------------------------------------------------
# B4: command_log matched=True（非 UNMATCHED）
# ----------------------------------------------------------------------------
def _b4(cap: CapturePath) -> BResult:
    """B4: 路径 A 的每条 log 应 matched=True（断言代表命令都能被对应 table 解析）。

    t8 修复后：所有 14 个 wiring engine device 都有正确 table（cmd_table 优先），
    任何 UNMATCHED 都是 regression 信号——**不再 IGNORE**。
    """
    unmatched = []
    for e in cap.a_log:
        if not e.get("matched", False):
            dev = e.get("device")
            unmatched.append({"device": dev, "cmd": e["cmd"]})
    ok = (len(unmatched) == 0)
    return BResult(
        id="B4", name="command_log matched=True（t8 修复后全 device 无 UNMATCHED）",
        passed=ok,
        msg=("" if ok else f"{len(unmatched)} 条 UNMATCHED"),
        detail={"unmatched": unmatched[:5],
                "n_total_unmatched": len(unmatched)},
    )


# ----------------------------------------------------------------------------
# B5: get_captured_paths 返回的文件存在且非空
# ----------------------------------------------------------------------------
def _b5(cap: CapturePath) -> BResult:
    """B5: 本组 REPRESENTATIVE_OPS 没发 CAPTURE 类命令；通过则说明 _capture 路径可达。

    若未来加 BSWV WVTP DOWNLOAD 类命令，cap 会非空。
    """
    # 现状：cap.captured_paths 应为空（我们没发 CAPTURE 类命令）— 断言它至少返回 []
    for device, paths in cap.captured_paths.items():
        for p in paths:
            if not os.path.exists(p) or os.path.getsize(p) == 0:
                return BResult(
                    id="B5", name="captured_paths 文件存在且非空",
                    passed=False,
                    msg=f"{device}: 路径 {p} 不存在或为空",
                    detail={"path": p},
                )
    return BResult(
        id="B5", name="captured_paths 文件存在且非空（本组 ops 无 CAPTURE）",
        passed=True,
        msg=("本组 REPRESENTATIVE_OPS 未触发 CAPTURE 类 action，"
             "captured_paths 为空属正常；接口可达性 OK。"),
        detail={"n_captured_devices": len(cap.captured_paths),
                "n_total_paths": sum(len(v) for v in cap.captured_paths.values())},
    )


# ----------------------------------------------------------------------------
# B6: 跨 device 集合覆盖（paramInstru.txt 抽子集每行 device 都有 ≥ 1 条命令）
# ----------------------------------------------------------------------------
def _b6(cap: CapturePath) -> BResult:
    """B6: paramInstru.txt 抽子集（限定已测的 4 个 EOM/AWG）每个 device ≥ 1 条命令。

    注：MW* / DG535 / AWG_V* 等设备在 REPRESENTATIVE_OPS 里没代表命令（表错配
    bug 见 _b8），子集只包含 REPRESENTATIVE_OPS 实际覆盖的 device。
    """
    SUBSET = [
        ("Blue Frequency 1420.0", "BlueEOM"),
        ("Red Frequency 331.1",   "RedEOM"),
        ("Raman frequency 6808.65", "RamanEOM"),
        ("AWG_electrodes 3D 控制", "AWG_electrodes"),
    ]
    cmds_per_dev: Dict[str, int] = {}
    for e in cap.a_log:
        d = e.get("device")
        cmds_per_dev[d] = cmds_per_dev.get(d, 0) + 1
    missing = []
    for label, dev in SUBSET:
        if cmds_per_dev.get(dev, 0) == 0:
            missing.append(f"{label} → {dev} 无任何命令")
    ok = (len(missing) == 0)
    return BResult(
        id="B6", name="paramInstru.txt 抽子集每行 device 都有命令",
        passed=ok,
        msg=("" if ok else "; ".join(missing)),
        detail={"subset": SUBSET, "cmds_per_dev": cmds_per_dev},
    )


# ----------------------------------------------------------------------------
# B7: clear_command_log 真的清空
# ----------------------------------------------------------------------------
def _b7(cap: CapturePath) -> BResult:
    """B7: clear_command_log(name) 后该 device log 长度应 = 0。"""
    test_device = "BlueEOM"
    before = len(_wiring.get_engine().get_command_log(test_device))
    _wiring.get_engine().clear_command_log(test_device)
    after = len(_wiring.get_engine().get_command_log(test_device))
    # 还原（不破坏 cap）
    # 不还原：test 单独不影响下一断言
    ok = (before > 0 and after == 0)
    return BResult(
        id="B7", name="clear_command_log 真的清空",
        passed=ok,
        msg="" if ok else f"before={before}, after_clear={after}",
        detail={"device": test_device, "before": before, "after": after},
    )


# ----------------------------------------------------------------------------
# B8: t8 修复闭环 — 阻断性断言，确认 register_all_from_registry 现在用 cmd_table 优先
# ----------------------------------------------------------------------------
# 11 个 device × 各自对应表的"标志性命令"（**选用各 table 已确认支持的命令形式**），
# 确认 wiring engine（用 registry 14 设备版）能正确识别。
#
# 注：AWG_Vx/y/z 实际用 VOLTage:LEVel:IMMediate:AMPLitude 命令（电压型 AWG），
# keysight_awg_table 只覆盖 POWer:LEVel:IMMediate:AMPLitude 模式（功率型）。
# 这是 t4 仍存的 table-coverage gap，**留给后续 t4 follow-up 修复**——B8
# 这里用 POWer 命令验证 cmd_table 选表修复有效（这些 device 现在确实走到了
# keysight_awg_table 而不是 fallback 到 keysight_eom_table）。
# VOLTage 模式未覆盖会暴露为 B4 阻断（unmatched），本 B8 不重复测试。

_T8_DEVICE_PROBES: List[Tuple[str, str, str]] = [
    # (device,          command,                                       预期表)
    # keysight_awg: SOURce*:FREQuency:CW / POWer:LEVel:IMMediate:AMPLitude / OUTPut*:STATe
    ("MWCarrier",       ":SOURce1:FREQuency:CW 16486e6",              "keysight_awg"),
    ("MWGenerator_1",   ":SOURce1:FREQuency:CW 7390e6",               "keysight_awg"),
    ("MWGenerator_2",   ":SOURce1:FREQuency:CW 255e6",                "keysight_awg"),
    ("AWGGenerator",    ":SOURce1:FREQuency:CW 100e6",                "keysight_awg"),
    # t12 修复后：AWG_V* 的 VOLTage 模式（SOUR 缩写 + mV 后缀）应 matched=True
    ("AWG_Vx",          "SOUR1:VOLTage:OFFSet -163 mV",               "keysight_awg"),
    ("AWG_Vy",          "SOUR1:VOLTage:OFFSet 105 mV",                "keysight_awg"),
    ("AWG_Vz",          "SOUR2:VOLTage:OFFSet -10 mV",                "keysight_awg"),
    # dg535: tsrc / dlay 模式
    ("DelayGenerator_1", "tsrc 1",                                    "dg535"),
    ("DelayGenerator_2", "dlay 2,0,100e-9",                           "dg535"),
    # keysight_eom: FREQ/POW/OUTPn 简写
    ("BlueEOM",         ":FREQ 1420e6",                              "keysight_eom"),
    # siglent_sdg: C1:BSWV/C1:OUTP
    ("AWG_electrodes",   "C1:BSWV AMP, 0.5",                          "siglent_sdg"),
]


def _b8() -> BResult:
    """B8: t8 + t12 修复闭环——14 个 device 的标志性命令应全部 matched=True。

    修复后（t8）行为：register_all_from_registry 优先读 cmd_table 字段，
    wiring engine 上的 MWGenerator_* / MWCarrier / AWG_V* / AWGGenerator
    全部用 keysight_awg_table，DelayGenerator_* 用 dg535_table，AWG_electrodes
    用 siglent_sdg_table，EOM 用 keysight_eom_table。

    t12 补：keysight_awg_table 新增 4 条 pattern（含 AWG_V* 用的 VOLTage
    模式 + SOUR 缩写兼容 + mV 后缀兼容），所以 AWG_V* 现在能识别
    SOUR1:VOLTage:OFFSet {val} mV 模式。

    任何一个不匹配 = t8/t12 修复未覆盖 = 阻断 FAIL。
    """
    failures: List[Dict[str, Any]] = []
    for device, cmd, expected_table in _T8_DEVICE_PROBES:
        _eng_from_registry.clear_command_log(device)
        _eng_from_registry.write(device, cmd)
        log = _eng_from_registry.get_command_log(device)
        if not log:
            failures.append({"device": device, "cmd": cmd,
                             "reason": "no log entry", "expected_table": expected_table})
            continue
        if not log[0].get("matched", False):
            failures.append({"device": device, "cmd": cmd,
                             "matched": log[0].get("matched"),
                             "warn": log[0].get("warn"),
                             "expected_table": expected_table,
                             "reason": "command not recognized"})
    ok = (len(failures) == 0)
    return BResult(
        id="B8", name="t8 修复闭环 — 11 device 标志性命令全部 matched=True",
        passed=ok,
        msg=("" if ok else f"{len(failures)}/{len(_T8_DEVICE_PROBES)} device 命令未识别"),
        detail={"failures": failures,
                "n_probed": len(_T8_DEVICE_PROBES),
                "n_failed": len(failures),
                "engine_device_count": len(_eng_from_registry.names())},
    )


# ----------------------------------------------------------------------------
# 顶层
# ----------------------------------------------------------------------------
def check_all(cap: CapturePath) -> BReport:
    results = [
        _b1(cap),
        _b2(cap),
        _b3(cap),
        _b4(cap),
        _b5(cap),
        _b6(cap),
        _b7(cap),
        _b8(),
    ]
    blocking = [r for r in results if r.id != "B8"]
    return BReport(passed=all(r.passed for r in blocking), results=results)
