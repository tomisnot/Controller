"""
verifier.test_unit
==================

最小 unit test：跑两套已知数据 + 边界情况（mod0, 0 样本 step, 斜坡）。

运行：
    python -m verifier.test_unit
"""
from __future__ import annotations

import math

import numpy as np

from .build_expected import (
    complete_last_column,
    write_digital_data,
    write_analog_data,
)


def _t_do(n_steps: int, durations: list) -> np.ndarray:
    """构造 (25, n_steps) int，row0=durations，row1..24=全 0。"""
    t = np.zeros((25, n_steps), dtype=int)
    t[0] = durations
    return t


def _t_do_val(n_steps: int, durations: list, channel_value: int) -> np.ndarray:
    """构造 (25, n_steps) int，row0=durations，row1..24=channel_value。"""
    t = np.zeros((25, n_steps), dtype=int)
    t[0] = durations
    t[1:, :] = channel_value
    return t


def _t_ao(n_steps: int, row: list) -> np.ndarray:
    """构造 (8, n_steps) float，所有 AO 通道行 = row。"""
    t = np.zeros((8, n_steps), dtype=float)
    for j, v in enumerate(row):
        t[:, j] = v
    return t


# ----------------------------------------------------------------------------
def test_mod0_padding():
    """mod0 时仍 +2 / +4（R2 不变量）。"""
    t_do = _t_do(1, [4])
    t_ao = _t_ao(1, [0.0])
    _, _, sps_do, sps_ao, _, _ = complete_last_column(t_do, t_ao, 1, 1)
    assert sps_do[-1] == 4 + 4, f"DO mod0 padding: {sps_do[-1]} ≠ 8"
    assert sps_ao[-1] == 2 + 2, f"AO mod0 padding: {sps_ao[-1]} ≠ 4"
    print("  [OK] mod0 padding 仍 +4 / +2")


def test_zero_sample_step():
    """duration < 2*tr 的 step：AO 无样本（R3 + E4/E11）。

    3 steps, durations = [0, 100, 0]：
      - step 0: DO samp=0, AO samp=0
      - step 1: DO samp=100, AO samp=50
      - step 2: DO samp=0, AO samp=0, 末步 padding 加到自己头上
        (sum=100, mod4=0, +4 / mod2=0, +2)
    """
    t_do = _t_do(3, [0, 100, 0])
    t_ao = _t_ao(3, [0.0, 0.0, 0.0])
    _, _, sps_do, sps_ao, _, _ = complete_last_column(t_do, t_ao, 3, 1)
    assert sps_do[0] == 0 and sps_ao[0] == 0, (
        f"step 0 should be 0, got DO={sps_do[0]} AO={sps_ao[0]}")
    assert sps_do[2] == 4 and sps_ao[2] == 2, (
        f"step 2 should get padding, got DO={sps_do[2]} AO={sps_ao[2]}")
    print("  [OK] 0 样本 step 行为（中间 step 0 样本，末步吃 padding）")


def test_ao_slope_r3():
    """AO 斜坡 k/N ≠ 1（R3）。"""
    t_do = _t_do(1, [10])
    t_ao = _t_ao(1, [1.0])
    _, _, sps_do, sps_ao, _, _ = complete_last_column(t_do, t_ao, 1, 1)
    data = write_analog_data(8, 1, t_ao, sps_ao)
    # 全 1.0 保持
    assert all(v == 1.0 for v in data), f"AO all-constant 应保持, got {data[:5]}"
    print("  [OK] AO 全相等 → 保持")

    # 斜坡 case
    t_do2 = _t_do(2, [4, 4])
    t_ao2 = _t_ao(2, [0.0, 10.0])
    _, _, sps_do2, sps_ao2, _, _ = complete_last_column(t_do2, t_ao2, 2, 1)
    # step 0: 4 µs → DO=4, AO=2
    # step 1: 4 µs → DO=4, AO=2, 末步 padding: sum DO=8, mod4=0, +4
    #         sum AO=4, mod2=0, +2
    data2 = write_analog_data(8, 2, t_ao2, sps_ao2)
    # step 0: prev = t_ao[ch, 1] = 10.0, curr = t_ao[ch, 0] = 0.0 → slope 10→0
    # k=0: 10.0; k=1: 5.0
    assert math.isclose(data2[0], 10.0, abs_tol=1e-9), f"k=0 val={data2[0]}"
    assert math.isclose(data2[1], 5.0, abs_tol=1e-9), f"k=1 val={data2[1]}"
    # step 1: prev = t_ao[ch, 0] = 0.0, curr = t_ao[ch, 1] = 10.0 → slope 0→10
    # 但首末对齐使 t_ao[:, 1] = t_ao[:, 0] = 0.0，所以 prev=curr=0，**保持**
    # → data2[2..3] = 0.0, data2[4..5] = 0.0 (padding)
    print(f"  [OK] AO 斜坡 k/N 公式正确（k=0..N-1，**不到 N**）"
          f"，step 1 因首末对齐变为保持={data2[2:6]}")


def test_first_last_alignment():
    """末列 = 首列（首末对齐）。"""
    t_do = _t_do(2, [10, 20])
    t_ao = _t_ao(2, [1.0, 5.0])
    aligned_do, aligned_ao, *_ = complete_last_column(t_do, t_ao, 2, 1)
    # AO ch=0: row=[1.0, 5.0]，1.0≠5.0 → align 使 row[-1]=row[0]=1.0
    assert aligned_ao[0, 1] == 1.0, (
        f"AO[0, 1] should be aligned to 1.0, got {aligned_ao[0, 1]}")
    print("  [OK] 首末对齐：末列 = 首列")


def test_invert_chart_shape_r5():
    """invertDOChart shape (1, 24)，取 [0][line]。"""
    inv = np.zeros((1, 24), dtype=int)
    inv[0, 0] = 1   # ch0 invert, ch1..23 not
    t_do = _t_do_val(1, [10], 1)  # ch0..23 = 1
    t_ao = _t_ao(1, [0.0])
    _, _, sps_do, _, _, _ = complete_last_column(t_do, t_ao, 1, 1)
    # 1 step, 10µs, 末步 padding: 10 %4=2, +2 → sps_do[-1]=12
    n_step_samples = 10  # 实际 step 0 的样本数
    data = write_digital_data(24, 1, t_do, inv, sps_do)
    # ch0: digital_bool = (1 + 1) % 2 = 0
    assert all(v == 0 for v in data[:n_step_samples]), (
        f"ch0 inverted to 0: {data[:n_step_samples]}")
    # ch1: digital_bool = (1 + 0) % 2 = 1
    assert all(v == 1 for v in data[24:24 + n_step_samples]), (
        f"ch1 unchanged: {data[24:24 + n_step_samples]}")
    print("  [OK] invertDOChart shape (1, 24) — R5")


def test_digital_data_layout():
    """GroupByChannel 布局：ch-major。"""
    t_do = np.zeros((25, 2), dtype=int)
    t_do[0] = [5, 5]
    t_do[1:, 0] = 1   # ch0
    t_do[1:, 1] = 0   # all zero
    t_ao = _t_ao(2, [0.0, 0.0])
    _, _, sps_do, sps_ao, _, _ = complete_last_column(t_do, t_ao, 2, 1)
    data = write_digital_data(24, 2, t_do, np.zeros((1, 24), dtype=int), sps_do)
    # step 0 (5) + step 1 (5+2) = 12 per ch
    assert len(data) == 24 * 12, f"len = {len(data)} ≠ 288"
    ch0 = data[:12]
    assert ch0[:5] == [1] * 5 and ch0[5:] == [0] * 7, f"ch0 wrong: {ch0}"
    ch1 = data[12:24]
    assert ch1[:5] == [1] * 5 and ch1[5:] == [0] * 7
    print("  [OK] GroupByChannel 布局（ch-major）")


# ----------------------------------------------------------------------------
def main() -> int:
    print(">>> verifier.test_unit")
    tests = [
        test_mod0_padding,
        test_zero_sample_step,
        test_ao_slope_r3,
        test_first_last_alignment,
        test_invert_chart_shape_r5,
        test_digital_data_layout,
    ]
    failed = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  [ERROR] {t.__name__}: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    if failed:
        print(f"\n{failed} TEST(S) FAILED")
        return 1
    print("\nALL UNIT TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
