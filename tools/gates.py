#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
tools/gates.py — 统一验证门禁（调试范式 G0-G3）
================================================
按 G0 → G1 → G2 → G3 顺序执行，任一失败即停。
用法（项目根）：
    python tools/gates.py            # 全部门禁
    python tools/gates.py --gate G0  # 只跑某一门
    python tools/gates.py --no-g3    # 跳过 G3（无 PyQt5 环境）

退出码：0 = 全绿；1 = G0 失败；2 = G1 失败；3 = G2 失败；4 = G3 失败。
"""
import argparse
import os
import subprocess
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY310 = r"D:\python310\python.exe"  # 装有 PyQt5 的解释器（GUI 冒烟用）
DEFAULT_PY = sys.executable

GATES = ["G0", "G1", "G2", "G3"]


def _run(cmd, cwd=_ROOT, timeout=600):
    print(f"\n>>> {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=cwd, timeout=timeout)
    return r.returncode == 0


def g0():
    """语法门：全仓库 py_compile（排除 vendored/缓存/agent-teams/波形草稿目录）。

    排除说明：
    - waveforms/：实验波形草稿目录，含历史遗留的破损 .py（动态 import 加载、
      未被活动代码引用），属于数据而非代码；
    - PyDAQmx/pulsestreamer/serial/TheImagingSourceCamera/barbutils：vendored 三方库；
    - __pycache__/.agent-teams/.git：缓存与协作状态。
    """
    skip_dirs = {"__pycache__", ".agent-teams", "PyDAQmx", "pulsestreamer",
                 "serial", "TheImagingSourceCamera", "barbutils", "waveforms"}
    files = []
    for dirpath, dirnames, filenames in os.walk(_ROOT):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.endswith("pycache")]
        if ".git" in dirnames:
            dirnames.remove(".git")
        for fn in filenames:
            if fn.endswith(".py"):
                files.append(os.path.join(dirpath, fn))
    if not files:
        print("[G0] 未找到待编译文件")
        return False
    import py_compile
    ok = True
    for f in files:
        try:
            py_compile.compile(f, doraise=True)
        except py_compile.PyCompileError as e:
            print(f"[G0] FAIL: {f}")
            print(f"     {e}")
            ok = False
    print(f"[G0] py_compile {len(files)} 文件 -> {'PASS' if ok else 'FAIL'}")
    return ok


def g1():
    """单元门：模拟引擎自测 + 假 NI 卡自测。"""
    ok = _run([sys.executable, "-m", "sim.scpi_engine_self_test"])
    ok = _run([sys.executable, "PyDAQmx_fake_self_test.py"]) and ok
    print(f"[G1] -> {'PASS' if ok else 'FAIL'}")
    return ok


def g2():
    """时序门：真实参数端到端 + 时间线断言。"""
    ok = _run([sys.executable, "-m", "verifier.run_verification",
               os.path.join("params", "1expParams_test"), "--tag", "gate"])
    print(f"[G2] -> {'PASS' if ok else 'FAIL'}")
    return ok


def g3():
    """GUI 冒烟：py310 起主窗口，调用易崩方法零异常。"""
    smoke = os.path.join(_ROOT, "sim", "gui_smoke.py")
    if not os.path.isfile(smoke):
        print("[G3] 缺少 sim/gui_smoke.py（t30 产出），跳过但记为 FAIL")
        return False
    env = dict(os.environ)
    env["SIM_MODE"] = "1"
    ok = _run([PY310, smoke], timeout=180)
    print(f"[G3] -> {'PASS' if ok else 'FAIL'}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gate", choices=GATES, help="只跑指定门禁")
    ap.add_argument("--no-g3", action="store_true", help="跳过 G3")
    args = ap.parse_args()

    gates = [args.gate] if args.gate else GATES
    if args.no_g3 and "G3" in gates:
        gates.remove("G3")
        print("[gates] 跳过 G3")

    for g in gates:
        fn = {"G0": g0, "G1": g1, "G2": g2, "G3": g3}[g]
        if not fn():
            print(f"\n[gates] 门禁 {g} 失败，终止。")
            sys.exit(GATES.index(g) + 1)
    print("\n[gates] ALL GREEN ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
