# -*- coding: utf-8 -*-
"""t64 诊断：按主程序实际启动路径复现 sim GUI 提交 WinError 10053。

模拟 main/ControlExp_v20.py 的启动顺序：
  1. enable_all(force=True)（t62 后 = enable_wiring_all 全量）
  2. import PyDAQmx（fake）
  3. get_bridge() → open()（装配 + 连接适配器）
  4. set('BlueEOM', ...) / set('RB2', ...) —— 用户报错设备
诊断 wiring 是否生效：_WIRING_DONE / get_wiring() / socket_routes / patch 状态。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["SIM_MODE"] = "1"

# ── ① 主程序启动：enable_all（含 wiring）──
from ctrl.sim.sim_bootstrap import enable_all, enable_wiring, _WIRING_DONE, _is_sim_mode
res = enable_all(force=True)
print("enable_all =", {k: v for k, v in res.items()})
print("  _WIRING_DONE =", _WIRING_DONE)

# ── ② 检查 wiring 实例与路由 ──
from ctrl.sim import wiring as wiring_mod
w = wiring_mod.get_wiring()
print("  wiring.get_wiring() =", "None" if w is None else "INSTALLED")
if w is not None:
    print("  socket_routes 条数 =", len(w.socket_routes))
    for target in [("192.168.1.19", 5025),   # BlueEOM
                   ("192.168.1.16", 2000),   # RamanEOM
                   ("192.168.1.24", 5025),   # RB2
                   ("192.168.1.11", 5025),   # CoolmotAOM
                   ("192.168.1.7", 5025),    # AddressingXY
                   ("192.168.1.31", 5025),   # OP
                   ("192.168.1.2", 5025),    # Repump
                   ("192.168.1.45", 5025),   # RedEOM
                   ]:
        name = w.name_from_socket_target(*target)
        print(f"  route {(target[0], target[1])} -> {name!r}")
    # patch 状态
    print("  _PATCH_DONE =", wiring_mod._PATCH_DONE)
    print("  socket.create_connection 已 patch =",
          wiring_mod.socket.create_connection.__name__ == "_patched_create_connection")

# ── ③ import PyDAQmx（fake）+ bridge ──
import PyDAQmx  # noqa: F401
from ctrl.bridge.core import get_bridge
bridge = get_bridge(sim_mode=True)
try:
    bridge.open()
except Exception as exc:
    print("  bridge.open() 异常（部分设备可接受）:", exc)

# ── ④ set 用户报错设备（raise_on_error=False 捕获）──
print("\n── set 尝试 ──")
for dev, param, val in [
    ("BlueEOM", "frequency", 1.42e9),
    ("RamanEOM", "frequency", 6.8e9),
    ("RB2", "frequency", 1.0e9),
    ("CoolmotAOM", "frequency", 1.0e9),
    ("CoolpushAOM", "frequency", 1.0e9),
    ("OpticalPumpingRF", "frequency", 1.0e9),
    ("Repump", "frequency", 1.0e9),
    ("RamanRepump", "frequency", 1.0e9),
    ("AddressingXY", "offset_x", 100.0),
]:
    try:
        ok, msg = bridge.set(dev, param, val, raise_on_error=False)
        print(f"  {dev}.{param} -> ok={ok!r} msg={msg!r}")
    except Exception as exc:
        print(f"  {dev}.{param} -> EXC {type(exc).__name__}: {exc}")

print("\n── 诊断完成 ──")
