# -*- coding: utf-8 -*-
"""P3a 附加断言：detach 后 set 错误态 / reconnect 流程 / locked 拒绝。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["SIM_MODE"] = "1"

from ctrl.sim import sim_bootstrap
sim_bootstrap.enable_wiring_all(force=True)

from ctrl.bridge.core import get_bridge

b = get_bridge(sim_mode=True)
b.open()

print("== P3a 附加断言 ==")
n_pass = 0

def check(cond, label):
    global n_pass
    if cond:
        n_pass += 1
        print(f"  [PASS] {label}")
    else:
        print(f"  [FAIL] {label}")
        raise AssertionError(label)

# 1) set 默认 raise（等价保留）
try:
    b.set("BlueEOM", "frequency", 1e9)
    check(True, "set 默认 raise 路径正常")
except Exception as e:
    check(False, f"set 默认路径异常: {e}")

# 2) raise_on_error=False 成功返回 (True, '')
r = b.set("BlueEOM", "frequency", 2e9, raise_on_error=False)
check(r == (True, ""), f"set raise_on_error=False 成功 -> {r}")

# 3) detach 后 set False 返回错误态
ok, msg = b.detach_adapter("BlueEOM")
check(ok, f"detach 应成功: {msg}")
r2 = b.set("BlueEOM", "frequency", 3e9, raise_on_error=False)
check(r2[0] is False, f"detach 后 set False 返回错误态 -> {r2}")

# 4) detach 后 set 默认抛 KeyError
try:
    b.set("BlueEOM", "frequency", 3e9)
    check(False, "detach 后 set 默认应抛")
except KeyError:
    check(True, "detach 后 set 默认抛 KeyError")

# 5) status(removed) 返回错误态
st = b.status("BlueEOM")
check(st["BlueEOM"].connected is False and "卸载" in st["BlueEOM"].last_error,
      f"status(removed) 返回错误态 -> {st['BlueEOM']}")

# 6) reconnect 未装配失败
ok2, msg2 = b.reconnect("BlueEOM")
check(ok2 is False, f"reconnect(未装配) 返回错误态 -> {(ok2, msg2)}")

# 7) attach + reconnect 成功
from ctrl.devices.adapters.eom import BlueEOMAdapter
ok3, msg3 = b.attach_adapter("BlueEOM", BlueEOMAdapter)
check(ok3, f"attach 应成功: {msg3}")
ok4, msg4 = b.reconnect("BlueEOM")
print(f"  [INFO] attach+reconnect -> {ok4} {msg4}")
check(ok4, f"reconnect 应成功: {msg4}")

# 8) locked 拒绝 attach/detach/reconnect
b.set_locked(True)
ok5, _ = b.attach_adapter("RedEOM", BlueEOMAdapter)
check(ok5 is False, "locked 拒绝 attach")
ok6, _ = b.detach_adapter("BlueEOM")
check(ok6 is False, "locked 拒绝 detach")
ok7, _ = b.reconnect("BlueEOM")
check(ok7 is False, "locked 拒绝 reconnect")
b.set_locked(False)
check(not b.is_locked(), "set_locked(False) 解锁")

# 9) detach 幂等
ok8, _ = b.detach_adapter("BlueEOM")
ok9, _ = b.detach_adapter("BlueEOM")
check(ok8 and ok9, f"detach 幂等 -> {ok8} {ok9}")

print(f"== P3A_ASSERTIONS_PASS ({n_pass}/9) ==")
