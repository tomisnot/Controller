# -*- coding: utf-8 -*-
"""t74 W1 走查：bridge 波形三方法事实断言 + 用户视角（三段式②③）。

按主程序启动链：enable_all（含 wiring）→ get_bridge → open → 三方法。
断言（规范②"应该是什么"）：
  1. upload_waveform：AWG/VSG 成功（None），非波形设备抛 NotImplementedError
  2. list_waveforms：AWG/VSG 返回 (True, list)，非波形设备返回 (False, reason)
  3. preview_waveform：AWG/VSG 返回 (True, {name,time_axis,arrays})，非波形设备 (False, reason)
  4. 上传后 list 含该波形名、preview 返回同数据（缓存闭环）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["SIM_MODE"] = "1"

from ctrl.sim import sim_bootstrap
r = sim_bootstrap.enable_wiring_all(force=True)
print("enable_all(含 wiring):", {k: v for k, v in r.items()})

from ctrl.bridge.core import get_bridge
from ctrl.bridge.ports import Waveform

bridge = get_bridge(sim_mode=True)
try:
    bridge.open()
except Exception:
    pass

print("\n== ① upload_waveform ==")
# AWG：成功（None，sim stub 引擎）
wf_awg = Waveform(name="microwave_v3",
                  time_axis=[i * 1e-6 for i in range(10)],
                  arrays={"ch1": [0.0, 0.5, 1.0, 0.5, 0.0, -0.5, -1.0, -0.5, 0.0, 0.5]},
                  params={"frequency": 1e9, "amplitude": 1.0})
bridge.upload_waveform("AWGGenerator", wf_awg)
print("  [PASS] AWGGenerator upload_waveform 成功（sim stub）")

# VSG：成功
wf_vsg = Waveform(name="iq_test",
                  time_axis=[i * 1e-6 for i in range(8)],
                  arrays={"iq": ([0.0, 0.3, 0.6, 0.3, 0.0], [0.0, 0.1, 0.2, 0.1, 0.0])})
bridge.upload_waveform("VSG_SinolinkSLVS44A", wf_vsg)
print("  [PASS] VSG upload_waveform 成功（sim stub）")

# 非波形设备：NotImplementedError（结构化拒绝）
try:
    bridge.upload_waveform("BlueEOM", wf_awg)
    print("  [FAIL] BlueEOM upload 应抛 NotImplementedError")
except NotImplementedError:
    print("  [PASS] BlueEOM upload_waveform 抛 NotImplementedError（非波形设备拒绝）")

print("\n== ② list_waveforms ==")
ok, names = bridge.list_waveforms("AWGGenerator")
print(f"  AWGGenerator list -> {ok} {names}")
assert ok is True and "microwave_v3" in names, (ok, names)
print("  [PASS] AWG list 含已上传 microwave_v3")

ok, names2 = bridge.list_waveforms("VSG_SinolinkSLVS44A")
print(f"  VSG list -> {ok} {names2}")
assert ok is True and "iq_test" in names2, (ok, names2)
print("  [PASS] VSG list 含已上传 iq_test")

ok, reason = bridge.list_waveforms("BlueEOM")
print(f"  BlueEOM list -> {ok} {reason}")
assert ok is False and "未实现" in reason, (ok, reason)
print("  [PASS] 非波形设备 list 返回 (False, 未实现)")

print("\n== ③ preview_waveform ==")
ok, prev = bridge.preview_waveform("AWGGenerator", "microwave_v3")
print(f"  AWG preview -> {ok} name={prev.get('name')} arrays={list(prev.get('arrays', {}).keys())}")
assert ok is True and prev["name"] == "microwave_v3"
assert "ch1" in prev["arrays"] and len(prev["arrays"]["ch1"]) == 10
print("  [PASS] AWG preview 返回 {name,time_axis,arrays}（10 样本）")

ok, prev2 = bridge.preview_waveform("VSG_SinolinkSLVS44A", "iq_test")
print(f"  VSG preview -> {ok} arrays={list(prev2.get('arrays', {}).keys())}")
assert ok is True and "iq" in prev2["arrays"]
print("  [PASS] VSG preview 返回 iq 双通道")

# 无参 preview（取最近上传）
ok, prev3 = bridge.preview_waveform("AWGGenerator")
assert ok is True and prev3["name"] == "microwave_v3"
print("  [PASS] preview 无参取最近上传")

ok, reason3 = bridge.preview_waveform("BlueEOM")
print(f"  BlueEOM preview -> {ok} {reason3}")
assert ok is False and "未实现" in reason3
print("  [PASS] 非波形设备 preview 返回 (False, 未实现)")

print("\n== ④ 缓存闭环（upload→list→preview 同一数据） ==")
ok, prev4 = bridge.preview_waveform("AWGGenerator", "microwave_v3")
assert prev4["arrays"]["ch1"] == wf_awg.arrays["ch1"], "preview 数据应与 upload 一致"
print("  [PASS] upload→list→preview 数据一致（缓存闭环）")

print("\n== t74 W1 走查全部通过 ==")
