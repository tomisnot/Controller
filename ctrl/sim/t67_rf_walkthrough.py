# -*- coding: utf-8 -*-
"""t67 走查：RF 族别名 resolve + 声明→提交闭环（用户视角三段式之③）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["SIM_MODE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ctrl.sim import sim_bootstrap
sim_bootstrap.enable_wiring_all(force=True)

from PyQt5 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

from ctrl.bridge.core import get_bridge
from ctrl.bridge.spec import load_specs
from ctrl.gui.device_page import DevicePage

bridge = get_bridge(sim_mode=True)
try:
    bridge.open()
except Exception:
    pass
page = DevicePage(bridge=bridge, specs=load_specs(), refresh_ms=2000)

print("== ① 参数显示（设备页模板） ==")
rb1 = page.body("RB1")
rb1_rows = [p for p, *_ in getattr(rb1, "_param_rows", [])]
print("RB1 参数行:", rb1_rows)
assert sorted(rb1_rows) == sorted(
    ["frequency", "power", "modulation", "hop_freq", "fsk_carrier", "fsk_hop"]
), rb1_rows
print("  [PASS] RB1 6 参显示（含 FSK 三参）")

tr = page.body("TrapRF")
tr_rows = [p for p, *_ in getattr(tr, "_param_rows", [])]
print("TrapRF 参数行:", tr_rows)
assert sorted(tr_rows) == sorted(["frequency", "amplitude"]), tr_rows
print("  [PASS] TrapRF 2 参显示（amplitude）")

print("\n== ② 连接三元信息（同 IP 双通道） ==")
from ctrl.devices.adapters.rf_extra import RB2Adapter, RB3Adapter, OPAdapter, PushOPAdapter
for cls in (RB2Adapter, RB3Adapter, OPAdapter, PushOPAdapter):
    c = cls.DEVICE_META["connection"]
    print(f"  {cls.__name__}: {c}")
assert RB2Adapter.DEVICE_META["connection"]["channel"] == "C2"
assert RB3Adapter.DEVICE_META["connection"]["channel"] == "C1"
assert RB2Adapter.DEVICE_META["connection"]["ip"] == RB3Adapter.DEVICE_META["connection"]["ip"]
assert OPAdapter.DEVICE_META["connection"]["channel"] == "C2"
assert PushOPAdapter.DEVICE_META["connection"]["channel"] == "C1"
print("  [PASS] 同 IP 双通道 connection 三元（channel 区分）")

print("\n== ③ 别名 resolve（实例路径=真实提交语义） ==")
from ctrl.devices.adapters.rf import TrapRFAdapter, CoolmotAOMAdapter
from ctrl.devices.adapters.rf_extra import RB1Adapter, AddressingXYAdapter, OPAdapter as OPA
tr_inst, rb1_inst = TrapRFAdapter(), RB1Adapter()
xy_inst, op_inst, cm_inst = AddressingXYAdapter(), OPA(), CoolmotAOMAdapter()
checks = [
    ("TrapRF freq", tr_inst._resolve_param("freq"), "frequency"),
    ("TrapRF amp", tr_inst._resolve_param("amp"), "amplitude"),
    ("TrapRF FREQ大写", tr_inst._resolve_param("FREQ"), "frequency"),
    ("RB1 mod", rb1_inst._resolve_param("mod"), "modulation"),
    ("RB1 hop", rb1_inst._resolve_param("hop"), "hop_freq"),
    ("RB1 fsk_hop", rb1_inst._resolve_param("fsk_hop"), "fsk_hop"),
    ("RB1 carrier", rb1_inst._resolve_param("carrier"), "fsk_carrier"),
    ("RB1 fskhop", rb1_inst._resolve_param("fskhop"), "fsk_hop"),
    ("RB1 pow", rb1_inst._resolve_param("pow"), "power"),
    ("AddressingXY x", xy_inst._resolve_param("x"), "offset_x"),
    ("AddressingXY offset_y", xy_inst._resolve_param("offset_y"), "offset_y"),
    ("CoolmotAOM amp", cm_inst._resolve_param("amp"), "amplitude"),
    ("OP pow", op_inst._resolve_param("pow"), "power"),
]
for label, got, want in checks:
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'} {label} -> {got!r} (want {want!r})")
    assert ok, f"{label}: got {got!r} want {want!r}"
print("  [PASS] 别名 resolve 13 项")

print("\n== ④ 声明→提交闭环（真实 bridge.set，registry 内设备） ==")
# PushOP/AddressingRF 是 registry 外缺口设备（t14 已知：适配器存在但 registry
# 无条目，不参与 bridge 自动装配）——提交闭环只对 registry 内设备验证；
# 缺口设备的声明/别名解析已在 ③ 覆盖。
devs = [
    ("TrapRF", "frequency", 1e9), ("MovingTweezer", "amplitude", 0.5),
    ("CoolmotAOM", "frequency", 1e9), ("CoolpushAOM", "amplitude", 0.5),
    ("Repump", "frequency", 1e9), ("RamanRepump", "amplitude", 0.5),
    ("OpticalPumpingRF", "frequency", 1e9),
    ("RB1", "frequency", 6.8e9), ("RB1", "fsk_carrier", 6.8e9),
    ("RB1", "hop_freq", 110e6), ("RB1", "fsk_hop", 100e6),
    ("RB2", "frequency", 1e9), ("RB3", "power", 0.1),
    ("AddressingXY", "offset_x", 100.0),
]
fails = []
for d, p, v in devs:
    try:
        ok, msg = bridge.set(d, p, v, raise_on_error=False)
        if not ok:
            fails.append((d, p, msg))
    except Exception as e:
        fails.append((d, p, f"{type(e).__name__}: {e}"))
print("  提交失败:", fails if fails else "无（14 项全成功）")
assert not fails, fails
print("  [PASS] 声明→提交闭环 14 项（含 RB1 FSK 四参；registry 内设备）")

print("\n== ⑤ 缺口设备声明可用性（PushOP/AddressingRF 不装配但可解析） ==")
from ctrl.devices.adapters.rf_extra import PushOPAdapter, AddressingAdapter as AddrRF
pu, ar = PushOPAdapter(), AddrRF()
assert pu._resolve_param("pow") == "power"
assert ar._resolve_param("freq") == "frequency"
print("  [PASS] PushOP pow / AddressingRF freq 可 resolve（缺口设备声明齐全）")

print("\n== t67 走查全部通过 ==")
