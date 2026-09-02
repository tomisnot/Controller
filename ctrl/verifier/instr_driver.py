"""
verifier.instr_driver
=====================

Phase 2 — t6 仪器链路端到端驱动（路径 A in-proc + 路径 B TCP）。

依据 t5 接线层（sim.wiring）暴露的能力：
    - wiring.get_wiring()  →  Engine + visa_routes + socket_routes
    - Engine.write(name, cmd)  /  Engine.query(name, cmd)  in-proc
    - ScpiTCPClient(host, port, device)  TCP 路径

本模块驱动一组"代表设备"发 SCPI 命令，**双轨**（in-proc + TCP）产出
两个 capture，便于断言 in-proc vs TCP 等价性。

代表设备选择原则（按 sim_bootstrap enable_wiring_all 装好的 engine）：
    - BlueEOM  (KEYSIGHT family, socket 路由 192.168.1.19:5025)
    - RedEOM   (KEYSIGHT family, socket 路由 192.168.1.45:5025)
    - DelayGenerator_1  (DG535 table, visa GPIB::2)
    - AWG_electrodes  (Siglent SDG table, socket 路由)
    - MWCarrier  (KEYSIGHT family via fallback, GPIB::19)

注意：MWCarrier 在 register_all_from_registry 中**fallback 到 eom table**，
但项目实际用 :SOURce1:FREQuency:CW 命令——这是 t4/t5 已知的 table-coverage
gap（详见 t6 报告）。本模块对 MWCarrier 只断 command_log（不断 state）。
"""
from __future__ import annotations

import os
import socket
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# 1) enable_wiring_all 必须在任何 import 之前
from ctrl.sim.sim_bootstrap import enable_wiring_all   # sim 包内
enable_wiring_all(force=True)

# 2) 拿到 wiring 入口
from ctrl.sim.wiring import get_wiring
_wiring = get_wiring()
assert _wiring is not None, "enable_wiring_all 之后 get_wiring() 必须非空"


@dataclass
class InstrDriverSpec:
    """单条驱动指令：(device_name, scpi_cmd)"""
    device: str
    cmd: str


@dataclass
class CapturePath:
    """路径 A + 路径 B 双轨 capture。"""
    # 路径 A：in-proc Engine.write/query 后从 Engine.get_command_log 拉取
    a_log: List[Dict[str, Any]]
    # 路径 B：经 ScpiTCPClient 走 TCP，再从 Engine.get_command_log 拉取
    b_log: List[Dict[str, Any]]

    # in-proc 状态快照（按 device）
    a_state: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # 波形路径
    captured_paths: Dict[str, List[str]] = field(default_factory=dict)

    # 路径 A/B 等价性：len 必相等；b 内每条 cmd 必在 a 内出现
    equivalence_ok: bool = False


# ----------------------------------------------------------------------------
# 代表设备 + 命令集
# ----------------------------------------------------------------------------
# 每组 (device, cmd) 在路径 A 和 B 都跑一次。命令格式按 t4 scpi_devices.py 的
# 实际 table 选择（详见模块 docstring）。
REPRESENTATIVE_OPS: List[InstrDriverSpec] = [
    # EOM（KEYSIGHT family）：state key = freq_hz, pow_dbm, outp_ch*
    InstrDriverSpec("BlueEOM", ":FREQ 1420e6"),
    InstrDriverSpec("BlueEOM", ":POW -10"),
    InstrDriverSpec("BlueEOM", "OUTP1 ON"),
    InstrDriverSpec("RedEOM", ":FREQ 331.1e6"),
    InstrDriverSpec("RedEOM", "OUTP1 OFF"),
    InstrDriverSpec("RamanEOM", ":FREQ 6808.65e6"),
    # DG535
    InstrDriverSpec("DelayGenerator_1", "tsrc 1"),
    InstrDriverSpec("DelayGenerator_1", "dlay 2,0,100e-9"),
    InstrDriverSpec("DelayGenerator_1", "dlay 3,0,250e-9"),
    # Siglent SDG2042X
    InstrDriverSpec("AWG_electrodes", "C1:BSWV AMP, 0.5"),
    InstrDriverSpec("AWG_electrodes", "C1:BSWV FRQ, 10MHz"),
    InstrDriverSpec("AWG_electrodes", "C1:OUTP ON"),
    # AWG_V* 电压型（t12 修复后 VOLTage pattern 已覆盖；用项目实际缩写 SOUR1）
    InstrDriverSpec("AWG_Vx", "SOUR1:FUNC DC"),
    InstrDriverSpec("AWG_Vx", "SOUR1:VOLTage:OFFSet -163 mV"),
    InstrDriverSpec("AWG_Vy", "SOUR1:VOLTage:OFFSet 105 mV"),
    InstrDriverSpec("AWG_Vz", "SOUR2:VOLTage:OFFSet -10 mV"),
    # MWCarrier（fallback to eom table，但项目实际用 :SOURce1:FREQuency:CW — 已知 gap）
    # 仍发命令，断 command_log；不断 state
    InstrDriverSpec("MWCarrier", ":SOURce1:FREQuency:CW 16486e6"),
]


# ----------------------------------------------------------------------------
# 路径 A：in-proc 直驱
# ----------------------------------------------------------------------------
def run_path_a(ops: List[InstrDriverSpec] = REPRESENTATIVE_OPS) -> List[Dict[str, Any]]:
    """in-proc：直接 eng.write → eng.get_command_log。"""
    eng = _wiring.get_engine()
    eng.clear_command_log()  # 清空所有 device 的 log（保证从 0 开始）
    for op in ops:
        try:
            eng.write(op.device, op.cmd)
        except Exception as e:
            print(f"[path A] write {op.device} {op.cmd!r} failed: {e}")
    # 拉所有涉及 device 的 log
    log: List[Dict[str, Any]] = []
    for op in ops:
        log.extend(eng.get_command_log(op.device))
    return log


# ----------------------------------------------------------------------------
# 路径 B：经 ScpiTCPClient 走 TCP
# ----------------------------------------------------------------------------
def _socket_route_for_device(device: str) -> Optional[Tuple[str, int]]:
    """根据 wiring.socket_routes 找到 device 的 (ip, port) 原地址。"""
    for (ip, port), name in _wiring.socket_routes.items():
        if name == device:
            return (ip, port)
    return None


def _local_port_for_device(device: str) -> Optional[int]:
    """device 对应到本机 ScpiTCPServer 实际端口。"""
    target = _socket_route_for_device(device)
    if target is None:
        return None
    return _wiring.port_map.get(target)


def run_path_b(ops: List[InstrDriverSpec] = REPRESENTATIVE_OPS
               ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """TCP 路径：ScpiTCPClient → ScpiTCPServer → Engine。
    返回 (log, warnings) — warnings 列出未路由 / TCP 失败的 device。
    """
    from ctrl.sim.scpi_engine import ScpiTCPClient
    eng = _wiring.get_engine()

    warnings: List[str] = []
    # 路径 A 已经写过 log 了；这里**不**清空——因为 TCP 路径追加到同一 engine
    # 的 log 上，最后断言等价时只看"路径 B 写的"那条。
    # 为简化等价性断言，**也**清空一次：路径 A vs 路径 B 各跑一次，互不污染。
    # 实际：路径 A 在 run_path_a 跑过了；这里**先**清空，路径 B 单独跑。
    # 但 verifier.run_path_a 之后才调 run_path_b 吗？为避免耦合，让 run_path_b
    # 自带清空；调用方按需使用。
    eng.clear_command_log()

    for op in ops:
        port = _local_port_for_device(op.device)
        if port is None:
            # visa 设备（GPIB）没有 TCP server；路径 B 跳过
            warnings.append(f"{op.device}: no socket route, path B skipped")
            continue
        try:
            with ScpiTCPClient("127.0.0.1", port, op.device, timeout=2.0) as cli:
                cli.write(op.cmd)
        except (socket.error, OSError, ConnectionRefusedError) as ExceptionType:
            warnings.append(f"{op.device}: TCP write failed: {ExceptionType}")
        except Exception as e:
            warnings.append(f"{op.device}: TCP write failed: {e}")

    log: List[Dict[str, Any]] = []
    for op in ops:
        log.extend(eng.get_command_log(op.device))
    return log, warnings


# ----------------------------------------------------------------------------
# 顶层：双轨 + 状态/波形快照
# ----------------------------------------------------------------------------
def _attach_device_to_log(log: List[Dict[str, Any]],
                          ops: List[InstrDriverSpec]) -> List[Dict[str, Any]]:
    """engine.get_command_log(name) 返回的 entries 不含 device 字段；
    这里是顺序展开的，我们根据 ops 顺序反向贴上 device。

    engine.get_command_log 内部是按"调用顺序 append"，多次 get 返回的是同一引用。
    不同 device 的 log 顺序由 engine 调用 write 的顺序决定——本模块按 ops 顺序调用。
    所以 `_wiring.get_engine().get_command_log(name)` 顺序必然是
    '每个 op 1 条 cmd'——只要 device 不重复就 ok。
    """
    if not log:
        return log
    # 计算每个 device 应有 N 条
    per_dev_count: Dict[str, int] = {op.device: 0 for op in ops}
    # log 顺序 = ops 顺序（driver 保证按 ops 顺序写）
    if len(log) == len(ops):
        for e, op in zip(log, ops):
            e["device"] = op.device
    else:
        # 兜底：按 cmd 匹配
        for e in log:
            for op in ops:
                if e.get("cmd") == op.cmd:
                    e["device"] = op.device
                    break
    return log


def run() -> CapturePath:
    """双轨驱动全流程，返回 CapturePath。"""
    a_log = run_path_a(REPRESENTATIVE_OPS)
    b_log, _ = run_path_b(REPRESENTATIVE_OPS)

    # 贴上 device 字段（engine.get_command_log 不返回 device）
    a_log = _attach_device_to_log(a_log, REPRESENTATIVE_OPS)
    # b_log 顺序是按 socket-route 的 ops 写——但 run_path_b 内部循环 REPRESENTATIVE_OPS，
    # 跳过的 device 不写；这里再做一次"贴 device"。
    b_ops = [op for op in REPRESENTATIVE_OPS
             if _local_port_for_device(op.device) is not None]
    b_log = _attach_device_to_log(b_log, b_ops)

    # 状态快照（路径 A 写完后的）
    a_state: Dict[str, Dict[str, Any]] = {}
    for op in REPRESENTATIVE_OPS:
        a_state[op.device] = _wiring.get_engine().get_state(op.device)

    # 波形路径
    captured: Dict[str, List[str]] = {}
    for op in REPRESENTATIVE_OPS:
        paths = _wiring.get_engine().get_captured_paths(op.device)
        if paths:
            captured[op.device] = paths

    # 等价性判定：把 b_log 的 cmd 集合与 a_log 比对。
    # 注意 b_log 跳过无 socket route 的 device；只看 b 实际写过的。
    b_devices_written = {op.device for op in REPRESENTATIVE_OPS
                         if _local_port_for_device(op.device) is not None}
    a_cmds = sorted([e["cmd"] for e in a_log if e.get("device") in b_devices_written])
    b_cmds = sorted([e["cmd"] for e in b_log])
    equivalence_ok = (a_cmds == b_cmds)

    return CapturePath(
        a_log=a_log, b_log=b_log,
        a_state=a_state,
        captured_paths=captured,
        equivalence_ok=equivalence_ok,
    )
