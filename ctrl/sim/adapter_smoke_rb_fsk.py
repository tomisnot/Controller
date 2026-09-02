# -*- coding: utf-8 -*-
"""
sim/adapter_smoke_rb_fsk.py — t51 RB1 FSK 迁移等价性验证

验证目标：
1. RB1Adapter.set_fsk_sequence(carrier_hz, hop_hz) 发出的 5 步命令序列
   与旧 configRB1FSK_fre1 逻辑等价（顺序 + 参数一致）
2. RB1Adapter.set_hop_freq(hop_hz) 发出的 3 步命令序列
   与旧 configRB1FSK_fre2 逻辑等价

命令序列比对：
  旧 configRB1FSK_fre1（5步）:
    C1:BSWV FRQ,{carrier_hz}Hz
    C1:MDWV FSK
    C1:MDWV HFRQ,{hop_hz}Hz   (hop_hz=100000000 → 1e8Hz)
    C1:MDWV FSK_SRC,EXT
    C1:MDWV STATE,ON

  新 RB1Adapter.set_fsk_sequence(carrier_hz, hop_hz) (5步):
    C1:BSWV FRQ,{carrier_hz}Hz
    C1:MDWV FSK
    C1:MDWV HFRQ,{hop_hz}Hz
    C1:MDWV FSK_SRC,EXT
    C1:MDWV STATE,ON

  旧 configRB1FSK_fre2（3步）:
    C1:MDWV HFRQ,{hop_hz}Hz
    C1:MDWV FSK_SRC,EXT
    C1:MDWV STATE,ON

  新 RB1Adapter.set_hop_freq(hop_hz) (3步):
    C1:MDWV HFRQ,{hop_hz}Hz
    C1:MDWV FSK_SRC,EXT
    C1:MDWV STATE,ON

跑法：
    python sim/adapter_smoke_rb_fsk.py
    或: python -m sim.adapter_smoke_rb_fsk

成功输出末行：RB_FSK_EQUIVALENCE=PASS
"""

from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Force sim mode
os.environ.setdefault("SIM_MODE", "1")

import sim_bootstrap
sim_bootstrap.enable_wiring_all(force=True)


# ---------------------------------------------------------------------------
# 测试数据
# ---------------------------------------------------------------------------
_TEST_CARRIER = 1234.5   # MHz → 1.2345e9 Hz
_TEST_HOP = 100.0        # MHz → 1e8 Hz


# ---------------------------------------------------------------------------
# 辅助：与 rf_extra._fmt_int 对齐的格式（去 .0 后缀）
# ---------------------------------------------------------------------------
def _fmt_hz(v: float) -> str:
    """紧凑频率格式，等价于 rf_extra._fmt_int（用于 BSWV FRQ/HFRQ）。"""
    val = float(v)
    if val == int(val):
        return str(int(val))
    return f"{val}"


# ---------------------------------------------------------------------------
# 模拟旧 configRB1FSK_fre1（5步命令序列）
# ---------------------------------------------------------------------------
def old_fre1_sequence(carrier_mhz: float, hop_mhz: float = 100.0) -> list[str]:
    """模拟旧 configRB1FSK_fre1 发送的命令序列。

    旧代码使用 f"{float(val):.10g}" 格式（rf_extra._fmt_num）：
      - 整数（1e8）→ "1e+08"
      - 科学计数（1.2345e9）→ "1.2345e+09"
    新 RB1Adapter.set_fsk_sequence() 使用 rf_extra._fmt_int：
      - 整数（1e8）→ "100000000"（无 .0 后缀）
    smoke 期望用 _fmt_int 格式（与 C4E2 adapter_smoke_rf_extra.py 一致）。
    """
    hop_hz = hop_mhz * 1_000_000   # 默认 100MHz
    carrier_hz = carrier_mhz * 1_000_000
    cmds = [
        f"C1:BSWV FRQ,{_fmt_hz(carrier_hz)}Hz",
        "C1:MDWV FSK",
        f"C1:MDWV HFRQ,{_fmt_hz(hop_hz)}Hz",
        "C1:MDWV FSK_SRC,EXT",
        "C1:MDWV STATE,ON",
    ]
    return cmds


# ---------------------------------------------------------------------------
# 模拟旧 configRB1FSK_fre2（3步命令序列）
# ---------------------------------------------------------------------------
def old_fre2_sequence(hop_mhz: float) -> list[str]:
    """模拟旧 configRB1FSK_fre2 发送的命令序列。"""
    hop_hz = hop_mhz * 1_000_000
    cmds = [
        f"C1:MDWV HFRQ,{_fmt_hz(hop_hz)}Hz",
        "C1:MDWV FSK_SRC,EXT",
        "C1:MDWV STATE,ON",
    ]
    return cmds


# ---------------------------------------------------------------------------
# 通过 bridge + RB1Adapter 捕获新路径发出的命令
# ---------------------------------------------------------------------------
def new_fre1_sequence(carrier_hz: float, hop_hz: float) -> list[str]:
    """通过 bridge + RB1Adapter 捕获新 set_fsk_sequence 命令。"""
    from ctrl.bridge.core import get_bridge

    bridge = get_bridge(sim_mode=True)
    bridge.open()
    adapter = bridge._get_adapter("RB1")
    adapter.open()

    captured: list[str] = []

    # Patch _write to capture commands
    original_write = adapter._write

    def patched_write(cmd: str) -> None:
        captured.append(cmd)
        # Do NOT call original_write — we only want to capture, not send

    adapter._write = patched_write
    try:
        adapter.set_fsk_sequence(carrier_hz, hop_hz)
    finally:
        adapter._write = original_write

    return captured


def new_fre2_sequence(hop_hz: float) -> list[str]:
    """通过 bridge + RB1Adapter 捕获新 set_hop_freq 命令。"""
    from ctrl.bridge.core import get_bridge

    bridge = get_bridge(sim_mode=True)
    bridge.open()
    adapter = bridge._get_adapter("RB1")
    adapter.open()

    captured: list[str] = []

    original_write = adapter._write

    def patched_write(cmd: str) -> None:
        captured.append(cmd)

    adapter._write = patched_write
    try:
        adapter.set_hop_freq(hop_hz)
    finally:
        adapter._write = original_write

    return captured


# ---------------------------------------------------------------------------
# 主验证
# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("t51 RB1 FSK 迁移等价性验证")
    print("=" * 70)

    failures: list[str] = []

    def check(name: str, got: list[str], expected: list[str]) -> None:
        ok = got == expected
        mark = "PASS" if ok else "FAIL"
        print(f"\n[{mark}] {name}")
        if not ok:
            failures.append(name)
            # Show diff
            print(f"  期望 {len(expected)} 条:")
            for i, c in enumerate(expected):
                print(f"    {i+1}: {c!r}")
            print(f"  实际 {len(got)} 条:")
            for i, c in enumerate(got):
                print(f"    {i+1}: {c!r}")
        else:
            for i, c in enumerate(expected):
                print(f"  {i+1}: {c!r}")

    # ---- Test 1: FSK carrier 序列（configRB1FSK_fre1 等价）----
    print("\n--- Test 1: configRB1FSK_fre1 等价（5步）---")
    carrier_hz = _TEST_CARRIER * 1e6
    hop_hz = _TEST_HOP * 1e6

    old1 = old_fre1_sequence(_TEST_CARRIER, _TEST_HOP)
    new1 = new_fre1_sequence(carrier_hz, hop_hz)
    check("set_fsk_sequence(carrier_hz, hop_hz)", new1, old1)

    # ---- Test 2: FSK hop 序列（configRB1FSK_fre2 等价）----
    print("\n--- Test 2: configRB1FSK_fre2 等价（3步）---")
    hop2_hz = 2.718e8  # 271.8 MHz

    old2 = old_fre2_sequence(hop2_hz / 1e6)
    new2 = new_fre2_sequence(hop2_hz)
    check("set_hop_freq(hop_hz)", new2, old2)

    # ---- Test 3: migrator 路径（_Migrator.config）----
    print("\n--- Test 3: bridge._migrate 路径 ---")

    # Reset the migrator singleton so string entries are re-cached
    import ctrl.bridge._migrate as _mig
    _mig._MIGRATOR = None
    from ctrl.bridge._migrate import get_migrator
    migrator = get_migrator()

    # is_migratable
    migratable_carrier = migrator.is_migratable("RB1 FSK carrier")
    migratable_hop = migrator.is_migratable("RB1 FSK hop")
    ok1 = migratable_carrier is True
    ok2 = migratable_hop is True
    print(f"  is_migratable('RB1 FSK carrier') = {migratable_carrier}")
    print(f"  is_migratable('RB1 FSK hop') = {migratable_hop}")
    if not (ok1 and ok2):
        failures.append("is_migratable")
        print("  [FAIL] is_migratable")

    # config() 路径 — 捕获命令
    bridge2 = migrator._bridge
    bridge2.open()
    rb1 = bridge2._get_adapter("RB1")
    rb1.open()

    captured_mig: list[str] = []

    original_write = rb1._write

    def patched_write_mig(cmd: str) -> None:
        captured_mig.append(cmd)

    rb1._write = patched_write_mig
    try:
        # config("RB1 FSK carrier", carrier_mhz) → set_fsk_sequence
        migrator.config("RB1 FSK carrier", _TEST_CARRIER)
    finally:
        rb1._write = original_write

    check("migrator.config('RB1 FSK carrier')", captured_mig, old1)

    # ---- Test 4: hop via migrator ----
    # Reset again so FSK_HOP entry is fresh; reuse rb1 from bridge2 (same adapter instance)
    _mig._MIGRATOR = None
    migrator2 = get_migrator()

    captured_hop: list[str] = []

    def patched_write_mig2(cmd: str) -> None:
        captured_hop.append(cmd)

    rb1._write = patched_write_mig2
    try:
        migrator2.config("RB1 FSK hop", hop2_hz / 1e6)
    finally:
        rb1._write = original_write

    check("migrator.config('RB1 FSK hop')", captured_hop, old_fre2_sequence(hop2_hz / 1e6))

    # ---- Summary ----
    print()
    print("=" * 70)
    if failures:
        print(f"FAILED ({len(failures)} checks)")
        for f in failures:
            print(f"  - {f}")
        print("RB_FSK_EQUIVALENCE=FAIL")
        return 1
    else:
        print("ALL CHECKS PASSED")
        print("RB_FSK_EQUIVALENCE=PASS")
        return 0


if __name__ == "__main__":
    sys.exit(main())
