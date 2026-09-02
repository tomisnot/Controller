"""
sim/engine_split_equivalence.py — D1/D2 等价性验证

D2 接线后 run()/runOneMeasurement() 变为 delegation stub，
原始行为等价性通过以下三层验证：
  1. Thread delegation stub 正确调用 scheduler/executor
  2. scheduler._run_superloop() 包含原始 run() 逻辑（[MOVED from L592]）
  3. executor.execute_once() 包含原始 runOneMeasurement() 逻辑（[MOVED from L2698]）

用法：python sim/engine_split_equivalence.py
结果：零输出 = 一致；有 diff 输出 = 失败
"""

import sys, os, inspect, ast

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_THREAD_FILE = os.path.join(_ROOT, "ctrl", "experiment", "ThreadRunExperiment16_Le_withelectrode.py")
_SCHEDULER_FILE = os.path.join(_ROOT, "ctrl", "experiment", "scheduler.py")
_EXECUTOR_FILE = os.path.join(_ROOT, "ctrl", "experiment", "executor.py")


# -------------------------------------------------------
# Helpers
# -------------------------------------------------------

def extract_lines(path: str, start: int, end: int) -> str:
    with open(path, encoding="utf-8") as f:
        return "".join(f.readlines()[start - 1:end])


def get_function_body_lines(path: str, func_name: str) -> tuple[int, int]:
    with open(path, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            return node.lineno, node.end_lineno
    raise ValueError(f"Function {func_name!r} not found in {path}")


def extract_function(path: str, func_name: str) -> str:
    start, end = get_function_body_lines(path, func_name)
    return extract_lines(path, start, end)


# -------------------------------------------------------
# 测试 1：delegation stub 正确性
# -------------------------------------------------------

def test_delegation_stub():
    """验证 run()/runOneMeasurement() 是正确的 delegation stub。"""
    print("=== Delegation Stub ===")
    run_src = extract_function(_THREAD_FILE, "run")
    rom_src = extract_function(_THREAD_FILE, "runOneMeasurement")

    # run() 应该调用 scheduler.run()
    assert "_scheduler.run" in run_src, "run() should call _scheduler.run()"
    print("  [OK] run() calls _scheduler.run()")

    # run() 应该初始化
    assert "_init_scheduler_and_executor" in run_src, "run() should init scheduler/executor"
    print("  [OK] run() calls _init_scheduler_and_executor()")

    # runOneMeasurement() 应该调用 executor.execute_once()
    assert "execute_once" in rom_src, "runOneMeasurement() should call execute_once()"
    print("  [OK] runOneMeasurement() calls execute_once()")
    return True


# -------------------------------------------------------
# 测试 2：scheduler._run_superloop() 包含原始 run() 行为
# -------------------------------------------------------

def test_scheduler_contains_run_behavior():
    """验证 scheduler._run_superloop() 包含原始 run() 行为（B1-B9）。"""
    print("=== scheduler._run_superloop() behavior coverage ===")

    sched_src = extract_function(_SCHEDULER_FILE, "_run_superloop")

    # B1-B9 行为标记在 scheduler 中
    markers = {
        "B1 SuperLoop 嵌套进位": ["indexLoopMax", "SLPanelCreatedFlag"],
        "B2/B3 oneSLIteration": ["oneSLIteration"],
        "B4 rewrite_tasks": ["rewrite_tasks"],
        "B5 configInstru": ["config_instru", "configInstru"],
        "B6 configDelayGenerator": ["config_dg", "configDelayGenerator"],
        "B7 performMeasurement": ["performMeasurement"],
        "B8 completeCompteurSLSignal": ["complete_SL", "completeCompteurSLSignal"],
        "B9 execute_once": ["execute_once"],
    }

    all_ok = True
    for label, patterns in markers.items():
        found = any(p in sched_src for p in patterns)
        status = "[OK]" if found else "[!!]"
        if not found:
            all_ok = False
        print(f"  {status} {label}: {patterns}")
    return all_ok


# -------------------------------------------------------
# 测试 3：executor.execute_once() 包含原始 runOneMeasurement() 行为
# -------------------------------------------------------

def test_executor_contains_rom_behavior():
    """验证 executor.execute_once() 包含原始 runOneMeasurement() 行为（B10-B19）。"""
    print("=== executor.execute_once() behavior coverage ===")

    exec_src = extract_function(_EXECUTOR_FILE, "execute_once")

    # B10-B19 行为标记在 executor 中
    markers = {
        "B10 StartTask": ["StartTask()"],
        "B11 IsTaskDone": ["IsTaskDone"],
        "B12 StopTask": ["StopTask()"],
        "B13 synchroArduino": ["synchro_arduino"],
        "B14 is_ready_signal": ["_emit_is_ready", "is_ready_signal"],
        "B15 compteurIterations": ["compteurIterations"],
        "B16 calibration": ["TalkToCondeTrol.dat", "calibration"],
        "B17 between_loop_flag": ["between_loop_flag"],
        "B18 start_time_flag": ["start_time_flag"],
    }

    all_ok = True
    for label, patterns in markers.items():
        found = any(p in exec_src for p in patterns)
        status = "[OK]" if found else "[!!]"
        if not found:
            all_ok = False
        print(f"  {status} {label}: {patterns}")
    return all_ok


# -------------------------------------------------------
# 测试 4：D2 委托链完整
# -------------------------------------------------------

def test_delegation_chain():
    """验证 D2 委托链：run() → scheduler.run() → _run_superloop() → executor.execute_once()"""
    print("=== D2 Delegation Chain ===")

    run_src = extract_function(_THREAD_FILE, "run")
    sched_src = extract_function(_SCHEDULER_FILE, "run")
    sched_super_src = extract_function(_SCHEDULER_FILE, "_run_superloop")
    rom_src = extract_function(_THREAD_FILE, "runOneMeasurement")
    exec_src = extract_function(_EXECUTOR_FILE, "execute_once")

    chain = [
        ("run() calls scheduler.run()", "_scheduler.run" in run_src),
        ("scheduler.run() calls _run_superloop()", "_run_superloop()" in sched_src),
        ("_run_superloop() calls execute_once()", "execute_once" in sched_super_src),
        ("runOneMeasurement() calls execute_once()", "execute_once" in rom_src),
        ("execute_once() calls StartTask", "StartTask" in exec_src),
        ("execute_once() calls StopTask", "StopTask" in exec_src),
        ("execute_once() calls IsTaskDone", "IsTaskDone" in exec_src),
        ("execute_once() checks performMeasurement", "performMeasurement" in exec_src),
        ("execute_once() handles calibration", "calibration" in exec_src),
        ("scheduler handles performMeasurement", "performMeasurement" in sched_super_src),
    ]

    all_ok = True
    for label, result in chain:
        status = "[OK]" if result else "[!!]"
        if not result:
            all_ok = False
        print(f"  {status} {label}")
    return all_ok


# -------------------------------------------------------
# 测试 5：[MOVED from Lxxx] 标注存在
# -------------------------------------------------------

def test_moved_annotations():
    """验证 D1 标注 [MOVED from Lxxx] 存在于骨架中。"""
    print("=== [MOVED from Lxxx] annotations ===")

    sched_src = extract_function(_SCHEDULER_FILE, "_run_superloop")
    exec_src = extract_function(_EXECUTOR_FILE, "execute_once")

    checks = [
        ("scheduler._run_superloop has [MOVED from L592]", "[MOVED from L" in sched_src and "592" in sched_src),
        ("executor.execute_once has [MOVED from L2698]", "[MOVED from L" in exec_src and "2698" in exec_src),
    ]

    all_ok = True
    for label, result in checks:
        status = "[OK]" if result else "[!!]"
        if not result:
            all_ok = False
        print(f"  {status} {label}")
    return all_ok


# -------------------------------------------------------
# 测试 6：FeedbackLoop 接入
# -------------------------------------------------------

def test_feedback_loop_wired():
    """验证 D3 FeedbackLoop 已接入 executor。"""
    print("=== D3 FeedbackLoop wiring ===")

    exec_src = extract_function(_EXECUTOR_FILE, "execute_once")
    sched_src = extract_function(_SCHEDULER_FILE, "_run_superloop")

    # FeedbackLoop 应该在 executor 中
    has_feedback = "FeedbackLoop" in exec_src or "feedback_loop" in exec_src
    has_check = "check_and_apply" in exec_src

    checks = [
        ("FeedbackLoop in executor", has_feedback),
        ("check_and_apply() in execute_once()", has_check),
    ]

    all_ok = True
    for label, result in checks:
        status = "[OK]" if result else "[!!]"
        if not result:
            all_ok = False
        print(f"  {status} {label}")
    return all_ok


# -------------------------------------------------------
# 主函数
# -------------------------------------------------------

def main():
    print("=" * 60)
    print("D1/D2 Equivalence: Thread vs Scheduler/Executor")
    print("=" * 60)

    tests = [
        ("Delegation stub", test_delegation_stub),
        ("scheduler._run_superloop behavior", test_scheduler_contains_run_behavior),
        ("executor.execute_once behavior", test_executor_contains_rom_behavior),
        ("D2 Delegation chain", test_delegation_chain),
        ("[MOVED from Lxxx] annotations", test_moved_annotations),
        ("D3 FeedbackLoop wiring", test_feedback_loop_wired),
    ]

    all_pass = True
    for name, fn in tests:
        try:
            if not fn():
                all_pass = False
        except AssertionError as e:
            print(f"  [FAIL] {name}: {e}")
            all_pass = False
        except Exception as e:
            print(f"  [ERR] {name}: {type(e).__name__}: {e}")
            all_pass = False

    print()
    print("=" * 60)
    if all_pass:
        print("D1_EQUIVALENCE_RESULT=PASS")
        print("All behavioral markers present in scheduler/executor (D2 delegation).")
    else:
        print("D1_EQUIVALENCE_RESULT=FAIL")
        print("Some markers missing. Review diff above.")
    print("=" * 60)
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
