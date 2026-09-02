# -*- coding: utf-8 -*-
"""
ctrl/tools/gates.py — 统一验证门禁（调试范式 G0-G3）
================================================
按 G0 → G1 → G1b → G2 → G3 顺序执行，任一失败即停。
P3（t13）：文件随 tools/ 迁至 ctrl/tools/；_ROOT 修正为 3 级 dirname（回到项目根）。
用法（项目根）：
    python ctrl/tools/gates.py            # 全部门禁
    python ctrl/tools/gates.py --gate G0  # 只跑某一门
    python ctrl/tools/gates.py --gate G1b # 只跑设备层回归门
    python ctrl/tools/gates.py --no-g3    # 跳过 G3（无 PyQt5 环境）

门禁：
    G0  语法门：全仓库 py_compile
    G1  单元门：模拟引擎自测 + 假 NI 卡自测
    G1b 设备层回归门：设备适配器/桥/等价性冒烟脚本全集（t55 收编，
        含 registry 结构校验 ctrl/tools/validate_registry.py）
    G2  时序门：真实参数端到端 + 时间线断言
    G3  GUI 冒烟：py310 起主窗口，调用易崩方法零异常

退出码：0 = 全绿；1 = G0 失败；2 = G1/G1b 失败（同属单元门族）；
        3 = G2 失败；4 = G3 失败。
"""
import argparse
import os
import subprocess
import sys

# P3: 文件在 ctrl/tools/gates.py → 3 级 dirname 回项目根
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY310 = r"D:\python310\python.exe"  # 装有 PyQt5 的解释器（GUI 冒烟用）
DEFAULT_PY = sys.executable

GATES = ["G0", "G1", "G1b", "G2", "G3"]
# 退出码映射：G1b 与 G1 同属单元门族，失败都返回 2（保持既有 G2=3 / G3=4 不变）
EXIT_CODES = {"G0": 1, "G1": 2, "G1b": 2, "G2": 3, "G3": 4}

# 设备层冒烟清单（t55 收编 G1b）：(相对路径, 成功标记)。
# - 全部脚本自带"项目根注入 sys.path + __main__ 守卫"，统一按脚本路径直跑
#   （无需 -m 回退）；cwd=项目根。
# - marker 为成功时 stdout 必现的关键字；None = 仅以退出码判据。
# - 顺序：桥核心 → 等价性 → 各设备族适配器（依赖由浅入深）。
# P3: 路径前缀改为 ctrl/sim/ 与 ctrl/tools/（文件迁入 ctrl 后）。
DEVICE_SMOKES = [
    ("ctrl/sim/bridge_smoke.py",             "C5A_SMOKE_RESULT=PASS"),       # t40 C5a DeviceBridge 核心
    ("ctrl/sim/bridge_visa_smoke.py",        "VISA_BACKEND_SIM_RESULT=PASS"),  # t52 VisaBackend 兼容
    ("ctrl/sim/config_bridge_equivalence.py", "C5B_EQUIVALENCE_RESULT=PASS"),  # C5b configInstru 迁移等价
    ("ctrl/sim/engine_split_equivalence.py", "D1_EQUIVALENCE_RESULT=PASS"),   # D1 时序引擎拆分等价
    ("ctrl/sim/feedback_smoke.py",           "D3_FEEDBACK_SMOKE_RESULT=PASS"),  # D3 photoDiode 反馈闭环
    ("ctrl/tools/validate_registry.py",      None),                          # t53 发现自洽校验（exit code 即判据）
    ("ctrl/sim/gui_device_smoke.py",         "C6_SMOKE_RESULT=PASS"),        # t44 C6 设备 GUI（需 PyQt5 → py310）
    ("ctrl/tools/gui_vsg_page_smoke.py",     "VSG_PAGE_SMOKE_RESULT=PASS"),  # t76 W2 VSG 独立页（需 PyQt5/pyqtgraph → py310）
    ("ctrl/tools/gui_awg_page_smoke.py",     "AWG_PAGE_SMOKE_RESULT=PASS"),  # t88 S4 AWG 独立页同构 VSG（需 PyQt5/pyqtgraph → py310）
    ("ctrl/sim/socket_retry_smoke.py",       "SOCKET_RETRY_RESULT=PASS"),    # t82 R2 socket 重连+单次重试（10053 根治）
    ("ctrl/sim/adapter_smoke_eom.py",        "C4A_SMOKE_RESULT=PASS"),       # t36 激光/EOM 适配器
    ("ctrl/sim/adapter_smoke_eom_ramp.py",   "EOM_RAMP_SMOKE_RESULT=PASS"),  # t50 EOM despacito 渐进调频
    ("ctrl/sim/adapter_smoke_mw.py",         "C4B_SMOKE_RESULT=PASS"),       # t37 微波适配器 ×3
    ("ctrl/sim/adapter_smoke_electrode.py",  "C4B_SMOKE_RESULT=PASS"),       # t37 电极适配器 ×8
    ("ctrl/sim/adapter_smoke_serial.py",     "C4C_SMOKE_RESULT=PASS"),       # t38 Arduino/FreezingPulse 串口
    ("ctrl/sim/adapter_smoke_ps.py",         "PS_SIM_RESULT=PASS"),          # t49 PulseStreamer JSON-RPC
    ("ctrl/sim/adapter_smoke_awg.py",        "C4D_SMOKE_AWG=PASS"),          # t39 AWG 波形适配器
    ("ctrl/sim/adapter_smoke_vsg.py",        "C4D_SMOKE_VSG=PASS"),          # t39 VSG 波形适配器
    ("ctrl/sim/adapter_smoke_rf.py",         "C4E1_SMOKE_RESULT=PASS"),      # t41 RF 前批 ×6
    ("ctrl/sim/adapter_smoke_rb_fsk.py",     "RB_FSK_EQUIVALENCE=PASS"),     # t51 RB1 FSK 桥迁移等价
    ("ctrl/sim/adapter_smoke_rf_extra.py",   "C4E2_SMOKE_RESULT=PASS"),      # t42 RF 后批 ×7
    ("ctrl/sim/timing_equiv_check.py",       "TIMING_EQUIV_RESULT=PASS"),   # P4 时序接入等价（声明驱动 vs 旧分支）
    ("ctrl/sim/independent_devices_smoke.py", "INDEPENDENT_DEVICES_SMOKE_RESULT=PASS"),  # t89 S3 independent 入口
    ("ctrl/sim/adapter_smoke_demo_source.py", "DEMO_SOURCE_SMOKE_RESULT=PASS"),  # t117 新设备从零接入实证（DemoSource）
]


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
    ok = _run([sys.executable, "-m", "ctrl.sim.scpi_engine_self_test"])
    ok = _run([sys.executable, "ctrl/sim/PyDAQmx_fake_self_test.py"]) and ok
    print(f"[G1] -> {'PASS' if ok else 'FAIL'}")
    return ok


def g1b():
    """设备层回归门：顺序执行全部设备冒烟脚本，任一失败即停。

    设计说明（t55）：
    - 解释器：优先 PY310（gui_device_smoke 需要 PyQt5；其余脚本在 py310 下
      同样验证过），PY310 不存在时回退当前解释器。
    - SIM_MODE=1 注入（各脚本自身也 setdefault，双保险）；PYTHONIOENCODING=utf-8
      防止 Windows 控制台 GBK 编码崩溃。
    - 判据：exit 0 **且** stdout 出现该脚本的成功标记（如 C4A_SMOKE_RESULT=PASS），
      双重校验更稳；无标记脚本仅看 exit code。
    - 失败策略：fail-fast（与整体门禁"任一失败即停"一致，反馈最快）；
      失败时回显该脚本输出尾部 8 行辅助定位。
    """
    py = PY310 if os.path.isfile(PY310) else DEFAULT_PY
    env = dict(os.environ)
    env["SIM_MODE"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    total = len(DEVICE_SMOKES)
    n_ok = 0
    for rel, marker in DEVICE_SMOKES:
        path = os.path.join(_ROOT, rel)
        if not os.path.isfile(path):
            print(f"[G1b] FAIL: 缺少脚本 {rel}（被改名/删除？）")
            print(f"[G1b] -> FAIL ({n_ok}/{total} 通过)")
            return False
        cmd = [py, rel.replace("/", os.sep)]
        print(f"\n>>> {' '.join(cmd)}")
        try:
            r = subprocess.run(cmd, cwd=_ROOT, timeout=600, env=env,
                               capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            print(f"[G1b] FAIL: {rel} 超时（>600s）")
            print(f"[G1b] -> FAIL ({n_ok}/{total} 通过)")
            return False
        out = (r.stdout or "") + (r.stderr or "")
        tail = "\n".join(out.strip().splitlines()[-8:])
        if tail:
            print(tail)
        if r.returncode != 0:
            why = f"exit={r.returncode}"
            if marker and marker in (r.stdout or ""):
                why += "（注意：stdout 有成功标记但退出码非 0）"
            print(f"[G1b] FAIL: {rel} — {why}")
            print(f"[G1b] -> FAIL ({n_ok}/{total} 通过)")
            return False
        if marker and marker not in (r.stdout or ""):
            print(f"[G1b] FAIL: {rel} — exit=0 但 stdout 未见到 '{marker}'")
            print(f"[G1b] -> FAIL ({n_ok}/{total} 通过)")
            return False
        print(f"[G1b] PASS {rel}")
        n_ok += 1
    print(f"[G1b] -> PASS ({n_ok}/{total})")
    return True


def g2():
    """时序门：真实参数端到端 + 时间线断言。"""
    ok = _run([sys.executable, "-m", "ctrl.verifier.run_verification",
               os.path.join("params", "1expParams_test"), "--tag", "gate"])
    print(f"[G2] -> {'PASS' if ok else 'FAIL'}")
    return ok


def g3():
    """GUI 冒烟：py310 起主窗口，调用易崩方法零异常。"""
    smoke = os.path.join(_ROOT, "ctrl", "sim", "gui_smoke.py")
    if not os.path.isfile(smoke):
        print("[G3] 缺少 ctrl/sim/gui_smoke.py（t30 产出），跳过但记为 FAIL")
        return False
    env = dict(os.environ)
    env["SIM_MODE"] = "1"
    # 300s：PyQt5 初始化较慢，多任务并行跑门禁时 180s 余量偏紧（t55 收尾经验）
    ok = _run([PY310, smoke], timeout=300)
    print(f"[G3] -> {'PASS' if ok else 'FAIL'}")
    return ok


def main():
    # Windows 控制台中文输出保护（GBK 控制台下防 UnicodeEncodeError/乱码）
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--gate", choices=GATES, help="只跑指定门禁")
    ap.add_argument("--no-g3", action="store_true", help="跳过 G3")
    args = ap.parse_args()

    gates = [args.gate] if args.gate else GATES
    if args.no_g3 and "G3" in gates:
        gates.remove("G3")
        print("[gates] 跳过 G3")

    for g in gates:
        fn = {"G0": g0, "G1": g1, "G1b": g1b, "G2": g2, "G3": g3}[g]
        if not fn():
            print(f"\n[gates] 门禁 {g} 失败，终止。")
            sys.exit(EXIT_CODES[g])
    print("\n[gates] ALL GREEN ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
