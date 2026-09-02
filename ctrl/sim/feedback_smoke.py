"""
sim/feedback_smoke.py — D3 photoDiode 反馈闭环冒烟测试

验证：
1. sim 模式（sim_mode=True）：check_and_apply() 不触发任何信号（no-op）
2. HW 模式（sim_mode=False）：bool=True → 信号触发一次 → bool 复位

用法：python sim/feedback_smoke.py
结果：D3_FEEDBACK_SMOKE_RESULT=PASS（0 失败）
"""

import sys, os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.experiment.feedback import FeedbackLoop

# Mock parent（ExpControl 替代）
class _MockParent:
    def __init__(self):
        self.coeff_feedback_amplitude_addressing_PhotoDiode = 1.0
        self.bool_feedback_amplitude_addressing_PhotoDiode = False
        self.coeff_feedback_amplitude_singleaddressing_PhotoDiode = 1.0
        self.bool_feedback_amplitude_singleaddressing_PhotoDiode = False

# Mock signal callbacks
_amp_calls = []
_single_calls = []

def emit_amp():
    _amp_calls.append(1)

def emit_single():
    _single_calls.append(1)

def reset():
    global _amp_calls, _single_calls
    _amp_calls = []
    _single_calls = []

def test_sim_mode():
    """[SIM-VERIFIED] sim 模式：coeff=1.0, bool=False → no-op"""
    reset()
    parent = _MockParent()
    fb = FeedbackLoop(parent, emit_amp, emit_single, sim_mode=True)

    fb.check_and_apply()

    assert _amp_calls == [], f"sim mode: amp should not fire, got {_amp_calls}"
    assert _single_calls == [], f"sim mode: single should not fire, got {_single_calls}"
    print("  [PASS] sim mode: no signals emitted (stub)")


def test_hw_mode_addressing():
    """[HW-ONLY] HW 模式：bool=True → 信号触发一次 → bool 复位"""
    reset()
    parent = _MockParent()
    parent.bool_feedback_amplitude_addressing_PhotoDiode = True
    parent.coeff_feedback_amplitude_addressing_PhotoDiode = 0.85
    fb = FeedbackLoop(parent, emit_amp, emit_single, sim_mode=False)

    fb.check_and_apply()

    assert _amp_calls == [1], f"addressing: should emit once, got {_amp_calls}"
    assert _single_calls == [], f"single: should not fire, got {_single_calls}"
    assert not parent.bool_feedback_amplitude_addressing_PhotoDiode, \
        "bool should be reset to False"
    print("  [PASS] HW mode addressing: emitted once, bool reset")


def test_hw_mode_single():
    """[HW-ONLY] HW 模式 singleaddressing"""
    reset()
    parent = _MockParent()
    parent.bool_feedback_amplitude_singleaddressing_PhotoDiode = True
    parent.coeff_feedback_amplitude_singleaddressing_PhotoDiode = 0.72
    fb = FeedbackLoop(parent, emit_amp, emit_single, sim_mode=False)

    fb.check_and_apply()

    assert _single_calls == [1], f"single: should emit once, got {_single_calls}"
    assert _amp_calls == [], f"addressing: should not fire, got {_amp_calls}"
    assert not parent.bool_feedback_amplitude_singleaddressing_PhotoDiode
    print("  [PASS] HW mode single: emitted once, bool reset")


def test_hw_mode_both():
    """[HW-ONLY] HW 模式：两路同时触发"""
    reset()
    parent = _MockParent()
    parent.bool_feedback_amplitude_addressing_PhotoDiode = True
    parent.bool_feedback_amplitude_singleaddressing_PhotoDiode = True
    fb = FeedbackLoop(parent, emit_amp, emit_single, sim_mode=False)

    fb.check_and_apply()

    assert _amp_calls == [1], f"addressing: should emit once, got {_amp_calls}"
    assert _single_calls == [1], f"single: should emit once, got {_single_calls}"
    assert not parent.bool_feedback_amplitude_addressing_PhotoDiode
    assert not parent.bool_feedback_amplitude_singleaddressing_PhotoDiode
    print("  [PASS] HW mode both: both emitted once, both reset")


def test_hw_mode_no_signal():
    """[HW-ONLY] HW 模式：bool=False → no-op"""
    reset()
    parent = _MockParent()
    parent.bool_feedback_amplitude_addressing_PhotoDiode = False
    parent.bool_feedback_amplitude_singleaddressing_PhotoDiode = False
    fb = FeedbackLoop(parent, emit_amp, emit_single, sim_mode=False)

    fb.check_and_apply()

    assert _amp_calls == [], f"should not fire, got {_amp_calls}"
    assert _single_calls == [], f"should not fire, got {_single_calls}"
    print("  [PASS] HW mode no-signal: no signals emitted")


def main():
    print("=" * 60)
    print("D3 Feedback Smoke Test")
    print("=" * 60)

    tests = [
        ("[SIM] sim mode stub", test_sim_mode),
        ("[HW] addressing", test_hw_mode_addressing),
        ("[HW] single", test_hw_mode_single),
        ("[HW] both", test_hw_mode_both),
        ("[HW] no-signal", test_hw_mode_no_signal),
    ]

    failed = 0
    for name, fn in tests:
        try:
            fn()
        except AssertionError as e:
            print(f"  [FAIL] {name}: {e}")
            failed += 1
        except Exception as e:
            print(f"  [ERR] {name}: {e}")
            failed += 1

    print()
    print("=" * 60)
    if failed == 0:
        print("D3_FEEDBACK_SMOKE_RESULT=PASS (0 failures)")
    else:
        print(f"D3_FEEDBACK_SMOKE_RESULT=FAIL ({failed} failures)")
    print("=" * 60)

    return failed


if __name__ == "__main__":
    sys.exit(main())
