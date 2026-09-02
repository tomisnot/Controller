# -*- coding: utf-8 -*-
"""
tools/gui_device_hotload_smoke.py — t87 S2 设备整包热加载 GUI 级验证

⚠️ 本脚本会临时修改 devices/adapters/eom.py（finally 必还原并校验 git clean）
   ——属"改树型"冒烟，**不注册进 G1b 并行门禁**（防与其他成员/gates 竞写），
   手动串行执行。设计依据 docs/device_hotload.md。

断言（GUI 侧事实）：
  G1 基线：BlueEOM 模板参数行=2（frequency/power）
  G2 菜单接线：context_button.packageReloadRequested 已连页面 hot_reload_package
  G3 热重载：改 _PARAMS 加 t87_probe → page.hot_reload_package → body 参数行=3
     且含 t87_probe；bridge.set frequency 走新代 ok；引擎日志隔离不破坏
  G4 实验锁：set_experiment_running(True) → 重载被 UI 层拒绝（不触 manager）
  G5 回滚呈现：语法坏文件 → 返回 False + 参数行保持原状 + 页面仍可用
  G6 复原：恢复源 → 重载 → 行数回 2

输出：DEVICE_HOTLOAD_GUI=PASS / FAIL
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from ctrl.sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)   # 主程序同款启动链

from PyQt5 import QtWidgets  # noqa: E402
from ctrl.sim import wiring as wiring_mod  # noqa: E402
from ctrl.bridge.core import get_bridge  # noqa: E402
from ctrl.bridge.spec import load_specs  # noqa: E402
from ctrl.gui.device_page import DevicePage  # noqa: E402

EOM = os.path.join(_ROOT, "ctrl", "devices", "adapters", "eom.py")
BAK = EOM + ".t87guibak"
PASS = []


def check(name, cond, detail=""):
    PASS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name, ("-- " + detail) if detail else "")


def rows_of(body):
    return [r[0] for r in (getattr(body, "_param_rows", []) or [])]


def main() -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    bridge = get_bridge(sim_mode=True)
    bridge.open()
    page = DevicePage(bridge=bridge, specs=load_specs())
    page.show()

    check("G1 基线 BlueEOM 参数行=2",
          rows_of(page.body("BlueEOM")) == ["frequency", "power"],
          str(rows_of(page.body("BlueEOM"))))
    check("G2 加号菜单 packageReloadRequested 已接线",
          page.context_button.receivers(
              page.context_button.packageReloadRequested) > 0)
    check("G2 页面 packageReloaded 信号存在",
          hasattr(page, "packageReloaded"))

    orig = open(EOM, encoding="utf-8").read()
    shutil.copy2(EOM, BAK)
    try:
        # G3 正常重载（说明书加参数）
        new_src = orig.replace(
            '"power":     dict(aliases=("pow",), type="float", unit="dBm", timing=True),',
            '"power":     dict(aliases=("pow",), type="float", unit="dBm", timing=True),\n        "t87_probe": dict(type="float", unit="V", timing=False),')
        assert new_src != orig, "模板文本漂移，注入点未命中"
        with open(EOM, "w", encoding="utf-8") as f:
            f.write(new_src)
        ok = page.hot_reload_package(EOM)
        check("G3 热重载成功", ok)
        r3 = rows_of(page.body("BlueEOM"))
        check("G3 UI 参数行即时=3 含 t87_probe（说明书驱动重派生）",
              "t87_probe" in r3, str(r3))
        okset = bridge.set("BlueEOM", "frequency", 6.81e9, raise_on_error=False)
        check("G3 新代提交 ok", okset[0] is True, str(okset))
        w = wiring_mod.get_wiring()
        eng = [e.get("cmd", "") for e in w.get_command_log("BlueEOM")]
        check("G3 引擎隔离不破坏（命令仍进 BlueEOM）",
              any("FREQ" in c for c in eng), f"n={len(eng)}")

        # G4 实验锁拒绝（UI 层守卫，不触 manager）
        page.set_experiment_running(True)
        ok4 = page.hot_reload_package(EOM)
        page.set_experiment_running(False)
        check("G4 实验运行中重载被拒", ok4 is False)

        # G5 回滚呈现（语法坏）
        with open(EOM, "w", encoding="utf-8") as f:
            f.write(new_src + "\nbroken(:\n")
        ok5 = page.hot_reload_package(EOM)
        r5 = rows_of(page.body("BlueEOM"))
        check("G5 坏包拒绝且保持当前代（3 行）",
              ok5 is False and "t87_probe" in r5, str(r5))
        ok5b = bridge.set("BlueEOM", "power", 3.0, raise_on_error=False)
        check("G5 拒绝后页面/桥仍可用", ok5b[0] is True, str(ok5b))

        # G6 恢复源 → 重载 → 复原 2 行
        with open(EOM, "w", encoding="utf-8") as f:
            f.write(orig)
        ok6 = page.hot_reload_package(EOM)
        check("G6 复原重载 ok 且参数行回 2",
              ok6 and rows_of(page.body("BlueEOM")) == ["frequency", "power"],
              str(rows_of(page.body("BlueEOM"))))
    finally:
        if os.path.isfile(BAK):
            shutil.copy2(BAK, EOM)
            os.remove(BAK)
        diff = subprocess.run(["git", "diff", "--", "ctrl/devices/adapters/eom.py"],
                              capture_output=True, text=True, cwd=_ROOT)
        check("树还原：git diff eom.py 为空", diff.stdout.strip() == "")

    # 收尾断链
    bridge.close()

    fails = [n for n, okk in PASS if not okk]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("DEVICE_HOTLOAD_GUI=FAIL")
        return 1
    print("DEVICE_HOTLOAD_GUI=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
