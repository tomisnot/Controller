"""
test_pydaqmx_fake_r1_r6.py — t11 自测：R1/ClearTask 竞态 + R6/speedup 反转
============================================================================
运行方式：python sim/test_pydaqmx_fake_r1_r6.py

覆盖：
  T1. R1 — StartTask 后立即 ClearTask（不等 done）不崩溃、无竞态
  T2. R1 — 连续 10 次急停急清，确认无崩溃/无数据竞争
  T3. R6 — speedup=0 时 _speedup() 返回 0.0
  T4. R6 — speedup=0 时 N tick 耗时 << speedup>0 的量级（验证 sleep 被跳过）
  T5. 回归：PyDAQmx_fake_self_test 8/8 PASS
"""

from __future__ import annotations

import os
import sys
import time

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# ── 环境准备 ────────────────────────────────────────────────────────────────

os.environ.setdefault("SIM_MODE", "1")
os.environ.setdefault("DAQ_FAKE_REALTIME", "1")   # R6 验证需要 realtime=1
os.environ.setdefault("DAQ_FAKE_AUTOTRIG", "1")
os.environ.setdefault("DAQ_FAKE_TIMELINE", "1")

# 强制重新加载 fake（避免 import cache 残留旧版本）
for _key in list(sys.modules.keys()):
    if "pydaqmx" in _key.lower() or "fake" in _key.lower():
        del sys.modules[_key]

from sim_bootstrap import enable, enable_visa_stub, enable_serial_stub
enable(force=True)
enable_visa_stub(force=True)
enable_serial_stub(force=True)
import PyDAQmx
_fake = sys.modules["_pydaqmx_fake_impl"]


def _reset():
    _fake.reset_all()
    for t in list(_fake._TASK_REGISTRY):
        try:
            t.ClearTask()
        except Exception:
            pass


# ── T1: R1 核心 — StartTask 后立即 ClearTask ──────────────────────────────

def test_r1_clear_without_wait():
    print("\n[T1] R1 — StartTask 后立即 ClearTask（不等 done），无崩溃/竞态 ...")
    SAMPS = 200
    for i in range(5):
        t = PyDAQmx.Task()
        t.CreateDOChan('/Dev1/port0/line0:3', "",
                       PyDAQmx.DAQmx_Val_ChanPerLine)
        t.CfgSampClkTiming("", 1_000_000,
                            PyDAQmx.DAQmx_Val_Rising,
                            PyDAQmx.DAQmx_Val_FiniteSamps,
                            SAMPS)
        buf = [int((ch + tick) & 1)
               for tick in range(SAMPS)
               for ch in range(4)]
        t.WriteDigitalLines(SAMPS, 0, 10.0,
                            PyDAQmx.DAQmx_Val_GroupByChannel,
                            buf, None, None)
        t.StartTask()
        # 模拟快速 teardown 场景：不等 wait_until_done，直接 ClearTask
        # R1 fix 前：_run_clock 可能仍在访问 _channels/_data_buffer 时被清空
        t.ClearTask()
        # 不崩溃即 PASS
        assert t.get_state() == "cleared"
    print("  PASS: 5 次急清无崩溃")


# ── T2: R1 压力 — 连续急停急清 ────────────────────────────────────────────

def test_r1_repeated_clears():
    print("\n[T2] R1 压力 — StartTask 后立即 ClearTask 连续 10 次 ...")
    SAMPS = 50
    for i in range(10):
        t = PyDAQmx.Task()
        t.CreateDOChan('/Dev1/port0/line0:1', "",
                       PyDAQmx.DAQmx_Val_ChanPerLine)
        t.CfgSampClkTiming("", 100_000,
                            PyDAQmx.DAQmx_Val_Rising,
                            PyDAQmx.DAQmx_Val_FiniteSamps,
                            SAMPS)
        buf = [int(i & 1) for _ in range(SAMPS)]
        t.WriteDigitalLines(SAMPS, 0, 10.0,
                            PyDAQmx.DAQmx_Val_GroupByChannel,
                            buf, None, None)
        t.StartTask()
        t.ClearTask()  # 无 wait
        assert t.get_state() == "cleared"
    print("  PASS: 10 次急清全部安全完成")


# ── T3: R6 — _speedup() speedup=0 返回 0.0 ────────────────────────────────

def test_r6_speedup_zero():
    print("\n[T3] R6 — speedup=0 时 _speedup() 返回 0.0 ...")
    os.environ["DAQ_FAKE_SPEEDUP"] = "0"
    # _speedup() 在每次调用时读 os.environ，不需要 reload
    val = _fake._speedup()
    os.environ["DAQ_FAKE_SPEEDUP"] = "1.0"   # restore
    assert val == 0.0, f"FAIL: speedup=0 应返 0.0，实际 {val}"
    print(f"  PASS: speedup=0 → _speedup()={val}")


# ── T4: R6 — speedup=0 时 tick 耗时 << speedup=1 的量级 ──────────────────

def test_r6_speedup_zero_elapsed_time():
    print("\n[T4] R6 — speedup=0 时 N tick 总耗时远小于 speedup=1 ...")
    SAMPS = 200
    buf = [0] * SAMPS

    # speedup=0 路径（修复后：sleep 被跳过；realtime=1 使 _realtime_sleep 走 speedup 分支）
    os.environ["DAQ_FAKE_SPEEDUP"] = "0"
    os.environ["DAQ_FAKE_REALTIME"] = "1"
    _reset()

    t0 = PyDAQmx.Task()
    t0.CreateDOChan('/Dev1/port0/line0:1', "",
                    PyDAQmx.DAQmx_Val_ChanPerLine)
    t0.CfgSampClkTiming("", 100_000,
                        PyDAQmx.DAQmx_Val_Rising,
                        PyDAQmx.DAQmx_Val_FiniteSamps,
                        SAMPS)
    t0.WriteDigitalLines(SAMPS, 0, 10.0,
                        PyDAQmx.DAQmx_Val_GroupByChannel,
                        buf, None, None)
    t0_wall = time.monotonic()
    t0.StartTask()
    ok0 = t0.wait_until_done(timeout=5.0)
    elapsed_zero = time.monotonic() - t0_wall
    t0.ClearTask()
    assert ok0, "speedup=0 路径超时"

    # speedup=1 路径（realtime=1，每 tick sleep per_tick 秒，per_tick=10μs，总 ~2ms）
    os.environ["DAQ_FAKE_SPEEDUP"] = "1.0"
    _reset()

    t1 = PyDAQmx.Task()
    t1.CreateDOChan('/Dev1/port0/line0:1', "",
                    PyDAQmx.DAQmx_Val_ChanPerLine)
    t1.CfgSampClkTiming("", 100_000,
                        PyDAQmx.DAQmx_Val_Rising,
                        PyDAQmx.DAQmx_Val_FiniteSamps,
                        SAMPS)
    t1.WriteDigitalLines(SAMPS, 0, 10.0,
                        PyDAQmx.DAQmx_Val_GroupByChannel,
                        buf, None, None)
    t1_wall = time.monotonic()
    t1.StartTask()
    ok1 = t1.wait_until_done(timeout=5.0)
    elapsed_one = time.monotonic() - t1_wall
    t1.ClearTask()

    # 恢复默认值
    os.environ["DAQ_FAKE_SPEEDUP"] = "1.0"

    print(f"  speedup=0: {elapsed_zero*1000:.3f} ms, speedup=1: {elapsed_one*1000:.3f} ms")
    # R6 修复前：speedup=0 会走 sleep(1.0) 每 tick，SAMPS=200 时 ~200 秒！
    # R6 修复后：sleep 被跳过，耗时应 <50ms
    assert elapsed_zero < 0.5, \
        f"FAIL: speedup=0 耗时 {elapsed_zero:.2f}s > 0.5s（sleep 未被跳过，可能是 R6 未修）"
    assert elapsed_zero < elapsed_one, \
        f"FAIL: speedup=0 应快于 speedup=1：{elapsed_zero:.4f}s >= {elapsed_one:.4f}s"
    print(f"  PASS: speedup=0 ({elapsed_zero*1000:.1f}ms) << speedup=1 ({elapsed_one*1000:.1f}ms)")


# ── T5: 回归 — 自测套件 ────────────────────────────────────────────────────

def test_regression_self_test():
    print("\n[T5] 回归 — PyDAQmx_fake_self_test 8/8 PASS ...")
    import subprocess
    result = subprocess.run(
        [sys.executable, os.path.join(_ROOT, "ctrl", "sim", "PyDAQmx_fake_self_test.py")],
        capture_output=True, text=True, timeout=60,
        cwd=_ROOT,
        env={**os.environ,
             "DAQ_FAKE_REALTIME": "0",   # 自测用 realtime=0 快进
             "DAQ_FAKE_SPEEDUP": "0",    # 自测用 speedup=0
             "SIM_MODE": "1",
             "DAQ_FAKE_AUTOTRIG": "1",
             "DAQ_FAKE_TIMELINE": "1"}
    )
    if result.returncode != 0:
        print(f"  FAIL stdout:\n{result.stdout[-500:]}")
        print(f"  FAIL stderr:\n{result.stderr[-500:]}")
        raise AssertionError(f"self_test 退出码 {result.returncode}")
    # 检查 "ALL TESTS PASSED"
    assert "ALL TESTS PASSED" in result.stdout, \
        f"self_test 输出不含 PASS: {result.stdout[-300:]}"
    print("  PASS: 8/8 自测全部通过")


# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("t11 自测：R1/ClearTask 竞态 + R6/speedup 反转")
    print("=" * 60)

    test_r1_clear_without_wait()
    test_r1_repeated_clears()
    test_r6_speedup_zero()
    test_r6_speedup_zero_elapsed_time()
    test_regression_self_test()

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)
