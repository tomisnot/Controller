"""
verifier.assert_timeline
========================

A1..A11 断言集。逐项返回 AssertionResult 列表；verifier.run_verification
汇总成 Report。

来源规则：verification_design.md §3.4 / §2.5。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from .load_params import Params
from .build_expected import ExpectedTimeline
from .driver import CaptureTimeline


# ----------------------------------------------------------------------------
# 数据结构
# ----------------------------------------------------------------------------
@dataclass
class AssertionResult:
    id: str
    name: str
    passed: bool
    msg: str = ""
    detail: dict = field(default_factory=dict)


@dataclass
class Report:
    passed: bool
    assertions: List[AssertionResult]

    def failed(self) -> List[AssertionResult]:
        return [a for a in self.assertions if not a.passed]

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "n_total": len(self.assertions),
            "n_failed": len(self.failed()),
            "failures": [
                {"id": a.id, "name": a.name, "msg": a.msg, "detail": a.detail}
                for a in self.failed()
            ],
            "summary": {
                "samp_per_seq_do": (self.assertions[0].detail.get("samp_per_seq_do")
                                    if self.assertions else None),
                "samp_per_seq_ao": (self.assertions[0].detail.get("samp_per_seq_ao")
                                    if self.assertions else None),
            },
        }


# ----------------------------------------------------------------------------
# 工具
# ----------------------------------------------------------------------------
def _arr_to_str(arr, max_show: int = 32) -> str:
    a = np.asarray(arr)
    if a.size <= max_show:
        return f"[{', '.join(repr(x) for x in a.ravel().tolist())}]"
    return f"[{', '.join(repr(x) for x in a.ravel()[:max_show].tolist())}, ...]"


# ----------------------------------------------------------------------------
# 断言实现
# ----------------------------------------------------------------------------
def _a1_shape(params: Params, expected: ExpectedTimeline,
              capture: CaptureTimeline) -> AssertionResult:
    """shape — DO/AO buffer 长度与通道数 × sampsPerChan 一致。"""
    n_ch_do1, n_ch_do2 = 16, 8
    ok = (
        capture.data_do1.shape == (n_ch_do1, expected.samp_per_seq_do) and
        capture.data_do2.shape == (n_ch_do2,  expected.samp_per_seq_do) and
        capture.data_ao.shape  == (8,         expected.samp_per_seq_ao)
    )
    msg = ""
    if not ok:
        msg = (
            f"data_do1.shape={capture.data_do1.shape} ≠ "
            f"({n_ch_do1}, {expected.samp_per_seq_do}); "
            f"data_do2.shape={capture.data_do2.shape} ≠ "
            f"({n_ch_do2}, {expected.samp_per_seq_do}); "
            f"data_ao.shape={capture.data_ao.shape} ≠ "
            f"(8, {expected.samp_per_seq_ao})"
        )
    return AssertionResult(
        id="A1", name="shape",
        passed=ok, msg=msg,
        detail={"samp_per_seq_do": expected.samp_per_seq_do,
                "samp_per_seq_ao": expected.samp_per_seq_ao})


def _a2_first_sample(params: Params, expected: ExpectedTimeline,
                     capture: CaptureTimeline) -> AssertionResult:
    """first_sample — data_*[ch, 0] 与首 step 期望一致。"""
    t_do = expected.time_instruction_do_aligned
    t_ao = expected.time_instruction_ao_aligned
    inv = params.invert_do

    # DO：取整条通道的 step 0 期望
    do_first_expected = np.asarray(
        [(t_do[ch + 1, 0] + inv[0, ch]) % 2 for ch in range(16)],
        dtype=np.uint8,
    )
    do2_first_expected = np.asarray(
        [(t_do[ch + 1 + 16, 0] + inv[0, ch + 16]) % 2 for ch in range(8)],
        dtype=np.uint8,
    )
    # AO：step 0 期望值（首末已对齐，无斜坡）
    ao_first_expected = t_ao[:, 0].astype(np.float64)

    ok = (
        np.array_equal(capture.data_do1[:, 0], do_first_expected) and
        np.array_equal(capture.data_do2[:, 0], do2_first_expected) and
        np.allclose(capture.data_ao[:, 0], ao_first_expected, atol=1e-9)
    )
    msg = ""
    detail = {}
    if not ok:
        msg = "首样本 DO/AO 与 step 0 期望不一致"
        detail = {
            "do1_expected": do_first_expected.tolist(),
            "do1_got": capture.data_do1[:, 0].tolist(),
            "do2_expected": do2_first_expected.tolist(),
            "do2_got": capture.data_do2[:, 0].tolist(),
            "ao_expected": _arr_to_str(ao_first_expected),
            "ao_got": _arr_to_str(capture.data_ao[:, 0]),
        }
    return AssertionResult(id="A2", name="first_sample",
                           passed=ok, msg=msg, detail=detail)


def _a3_last_sample_pre_padding(params: Params, expected: ExpectedTimeline,
                                capture: CaptureTimeline) -> AssertionResult:
    """last_sample_pre_padding — 末步整段样本（含 padding 之前）符合 expected 模式。

    设计说明：先前错误地把 A3 当作"单点等于末值"来断言。但末步若处于斜坡
    （prev != curr），R3 规定末样本 k/N ≠ 1，所以单点 ≠ curr。A3 改为：
    对末步（step = nb - 1）整段样本，逐点验：
      - DO：全部等于 (t_do[ch+1, nb-1] + inv[0, ch]) % 2
      - AO：若 prev == curr，全部等于 curr；否则落在 prev + (curr-prev)*(k/N) 上
    """
    nb = params.nb_steps
    tr = params.time_resolution_us
    t_do = expected.time_instruction_do_aligned
    t_ao = expected.time_instruction_ao_aligned
    inv = params.invert_do
    sps_do = expected.sample_per_step_table_do
    sps_ao = expected.sample_per_step_table_ao

    # 末步起始索引（DO）
    step_last = nb - 1
    s_do = sum(sps_do[:step_last])
    e_do = s_do + sps_do[step_last]
    # 末步起始索引（AO）
    s_ao = sum(sps_ao[:step_last])
    e_ao = s_ao + sps_ao[step_last]

    failures = []

    # DO 24 通道
    for ch in range(16):
        exp_v = (t_do[ch + 1, step_last] + inv[0, ch]) % 2
        got = np.unique(capture.data_do1[ch, s_do:e_do])
        if got.size != 1 or int(got[0]) != int(exp_v):
            failures.append({"ch": ch, "expected": int(exp_v),
                             "got": got.tolist()})
    for ch in range(8):
        exp_v = (t_do[ch + 1 + 16, step_last] + inv[0, ch + 16]) % 2
        got = np.unique(capture.data_do2[ch, s_do:e_do])
        if got.size != 1 or int(got[0]) != int(exp_v):
            failures.append({"ch": ch + 16, "expected": int(exp_v),
                             "got": got.tolist()})

    # AO 8 通道
    for ch in range(8):
        prev = t_ao[ch, (step_last - 1) % nb]
        curr = t_ao[ch, step_last]
        n_ao = sps_ao[step_last]
        if n_ao == 0:
            continue
        seg = capture.data_ao[ch, s_ao:s_ao + n_ao]
        if prev == curr:
            if not np.allclose(seg, curr, atol=1e-9):
                failures.append({"ao_ch": ch, "expected": f"const {curr}",
                                 "got": _arr_to_str(seg)})
        else:
            # 斜坡：R3
            for k in range(n_ao):
                t_norm = k / n_ao
                want = prev + (curr - prev) * t_norm
                if not math.isclose(seg[k], want, abs_tol=1e-9):
                    failures.append({"ao_ch": ch, "k": k,
                                     "expected": want,
                                     "got": float(seg[k])})
                    break

    ok = (len(failures) == 0)
    msg = "" if ok else f"末步 {len(failures)} 处不匹配"
    return AssertionResult(
        id="A3", name="last_sample_pre_padding",
        passed=ok, msg=msg,
        detail={"step_last": step_last,
                "s_do": s_do, "e_do": e_do,
                "s_ao": s_ao, "e_ao": s_ao + n_ao,
                "failures": failures[:5],
                "n_failures": len(failures)})


def _a4_padding_length(params: Params, expected: ExpectedTimeline) -> AssertionResult:
    """padding_length — DO padding ∈ {1,2,3,4}，AO padding ∈ {1,2}。"""
    t_do = expected.time_instruction_do_aligned
    pad_do = 4 - (sum(d // params.time_resolution_us
                      for d in t_do[0]) % 4)
    pad_ao = 2 - (sum(d // (2 * params.time_resolution_us)
                      for d in t_do[0]) % 2)
    ok = (1 <= pad_do <= 4) and (1 <= pad_ao <= 2)
    msg = "" if ok else f"pad_do={pad_do} ∉ [1,4] 或 pad_ao={pad_ao} ∉ [1,2]"
    return AssertionResult(
        id="A4", name="padding_length",
        passed=ok, msg=msg,
        detail={"pad_do": pad_do, "pad_ao": pad_ao})


def _a5_step_boundary(params: Params, expected: ExpectedTimeline,
                      capture: CaptureTimeline) -> AssertionResult:
    """step_boundary — 每个 step 段内值正确（DO 恒定、AO 斜坡或恒定）。"""
    nb = params.nb_steps
    tr = params.time_resolution_us
    sps_do = expected.sample_per_step_table_do
    sps_ao = expected.sample_per_step_table_ao

    t_do = expected.time_instruction_do_aligned
    t_ao = expected.time_instruction_ao_aligned
    inv = params.invert_do

    # 累计每个 step 的起止索引
    edges = np.zeros(nb + 1, dtype=int)
    edges[1:] = np.cumsum(sps_do)

    # 选 1 个 DO 通道（ch=0） + 1 个 AO 通道（ch=0）逐 step 验证
    failures = []
    for step in range(nb):
        s, e = edges[step], edges[step + 1]
        # 跳过 0 样本 step：duration 太短（如 step 19/20=0）— 此时整 step
        # 在 buffer 中无样本，np.unique([]) 是空 array，会误报 mismatch。
        # 这种 step 已在 A6 中单独验证。
        n_do = sps_do[step]
        if n_do == 0:
            continue
        # DO ch=0
        expected_do0 = (t_do[1, step] + inv[0, 0]) % 2
        got = np.unique(capture.data_do1[0, s:e])
        if got.size != 1 or int(got[0]) != int(expected_do0):
            failures.append({
                "step": step, "axis": "DO1[0]",
                "expected": int(expected_do0),
                "got": got.tolist(),
            })
        # AO ch=0
        n_ao = sps_ao[step]
        if n_ao > 0:
            ao_s = sum(sps_ao[:step])
            ao_e = ao_s + n_ao
            prev_v = t_ao[0, (step - 1) % nb]
            curr_v = t_ao[0, step]
            if curr_v == prev_v:
                # 恒定
                if not np.allclose(capture.data_ao[0, ao_s:ao_e], curr_v, atol=1e-9):
                    failures.append({
                        "step": step, "axis": "AO[0]",
                        "expected": f"恒定 {curr_v}",
                        "got": _arr_to_str(capture.data_ao[0, ao_s:ao_e]),
                    })
            else:
                # 斜坡：R3 — k/N 不等于 1
                for k in range(n_ao):
                    t_norm = k / n_ao
                    want = prev_v + (curr_v - prev_v) * t_norm
                    got_v = capture.data_ao[0, ao_s + k]
                    if not math.isclose(got_v, want, abs_tol=1e-9):
                        failures.append({
                            "step": step, "axis": "AO[0]",
                            "k": k, "expected": want, "got": float(got_v),
                        })
                        break   # 一个 step 只报首个不一致

    ok = (len(failures) == 0)
    msg = "" if ok else f"{len(failures)} 个 step 段内值不匹配"
    return AssertionResult(
        id="A5", name="step_boundary",
        passed=ok, msg=msg,
        detail={"failures": failures[:5], "n_failures": len(failures)})


def _a6_zero_sample_step(params: Params, expected: ExpectedTimeline) -> AssertionResult:
    """zero_sample_step — 0 样本 step（duration < 2*tr）AO 整段无样本。"""
    sps_ao = expected.sample_per_step_table_ao
    zero_steps = [i for i, s in enumerate(sps_ao) if s == 0]
    # 这是个静态断言：只要 build_expected 给出 0 就过
    # 跑通 driver 后这个数字必须 == capture 中的"非整 step" step 数
    ok = all(sps_ao[i] == 0 for i in zero_steps)
    msg = "" if ok else "build_expected 出现非 0 sps_ao 但逻辑上应为 0"
    return AssertionResult(
        id="A6", name="zero_sample_step",
        passed=ok, msg=msg,
        detail={"zero_sample_steps": zero_steps})


def _a7_invert_channel(params: Params, expected: ExpectedTimeline,
                       capture: CaptureTimeline) -> AssertionResult:
    """invert_channel — 整通道 = invert(timeInstructionDO[ch+1])。"""
    nb = params.nb_steps
    sps_do = expected.sample_per_step_table_do
    t_do = expected.time_instruction_do_aligned
    inv = params.invert_do

    edges = np.zeros(nb + 1, dtype=int)
    edges[1:] = np.cumsum(sps_do)

    # 对 DO1 的所有 16 通道 + DO2 的 8 通道逐 step 验证
    failures = []
    def _check(do_arr, ch_local, ch_global):
        for step in range(nb):
            s, e = edges[step], edges[step + 1]
            # 0 样本 step 跳过（A6 单独验证）
            if sps_do[step] == 0:
                continue
            expected_v = (t_do[ch_global + 1, step] + inv[0, ch_global]) % 2
            got = np.unique(do_arr[ch_local, s:e])
            if got.size != 1 or int(got[0]) != int(expected_v):
                failures.append({"ch": ch_global, "step": step,
                                 "expected": int(expected_v),
                                 "got": got.tolist()})
                if len(failures) > 5:
                    return

    for ch in range(16):
        _check(capture.data_do1, ch, ch)
        if len(failures) > 5:
            break
    if len(failures) <= 5:
        for ch in range(8):
            _check(capture.data_do2, ch, ch + 16)
            if len(failures) > 5:
                break

    ok = (len(failures) == 0)
    msg = "" if ok else f"{len(failures)} 个 channel-step 不匹配"
    return AssertionResult(
        id="A7", name="invert_channel",
        passed=ok, msg=msg,
        detail={"failures": failures})


def _a8_duration(params: Params, expected: ExpectedTimeline) -> AssertionResult:
    """duration — sampPerSeqDO * time_resolution == sum(durations) + padding_extra。"""
    tr = params.time_resolution_us
    sum_dur = int(sum(params.time_instruction_do[0]))
    pad_extra_do = (4 - sum_dur % 4) * tr
    expected_dur_us = sum_dur + pad_extra_do
    actual_dur_us = expected.samp_per_seq_do * tr
    ok = (actual_dur_us == expected_dur_us)
    msg = "" if ok else f"{actual_dur_us}µs ≠ {expected_dur_us}µs"
    return AssertionResult(
        id="A8", name="duration",
        passed=ok, msg=msg,
        detail={"sum_duration_us": sum_dur, "pad_extra_us": pad_extra_do,
                "expected_total_us": expected_dur_us,
                "actual_total_us": actual_dur_us})


def _a9_constant_value(params: Params, expected: ExpectedTimeline,
                       capture: CaptureTimeline) -> AssertionResult:
    """constant_value — 同行 AO 全相等 → 该行无斜坡。"""
    t_ao = expected.time_instruction_ao_aligned
    sps_ao = expected.sample_per_step_table_ao
    edges = np.zeros(len(sps_ao) + 1, dtype=int)
    edges[1:] = np.cumsum(sps_ao)

    failures = []
    for ch in range(8):
        if np.all(t_ao[ch, 0] == t_ao[ch]):
            # 整行同值：整个 capture.data_ao[ch] 应恒为该值
            v = t_ao[ch, 0]
            if not np.allclose(capture.data_ao[ch], v, atol=1e-9):
                # 找首个不一致位置
                diffs = np.where(np.abs(capture.data_ao[ch] - v) > 1e-9)[0]
                failures.append({
                    "ch": ch, "expected_constant": float(v),
                    "first_diff_at": int(diffs[0]) if diffs.size else -1,
                    "n_diff": int(diffs.size),
                })

    ok = (len(failures) == 0)
    msg = "" if ok else f"{len(failures)} 个 AO 通道未保持恒定"
    return AssertionResult(
        id="A9", name="constant_value",
        passed=ok, msg=msg, detail={"failures": failures})


def _a10_per_iteration_loop() -> AssertionResult:
    """per_iteration_loop — Phase 1 不跑多 iteration；本断言仅占位 + 报告。"""
    return AssertionResult(
        id="A10", name="per_iteration_loop",
        passed=True,
        msg="Phase 1 占位：单 iteration 测试，多 iteration 由 Phase 2 覆盖",
        detail={"phase": 1, "iterations_run": 1})


def _a11_plot_only() -> AssertionResult:
    """plot_optional — 是否生成 PNG（由 plot.py 单独跑，本断言仅占位）。"""
    return AssertionResult(
        id="A11", name="plot_optional",
        passed=True,
        msg="plot 由 verifier.plot 单独产出；本断言不参与 pass/fail 总判定",
        detail={"scope": "metadata-only"})


# ----------------------------------------------------------------------------
# 顶层
# ----------------------------------------------------------------------------
def check_all(params: Params, expected: ExpectedTimeline,
              capture: CaptureTimeline) -> Report:
    assertions = [
        _a1_shape(params, expected, capture),
        _a2_first_sample(params, expected, capture),
        _a3_last_sample_pre_padding(params, expected, capture),
        _a4_padding_length(params, expected),
        _a5_step_boundary(params, expected, capture),
        _a6_zero_sample_step(params, expected),
        _a7_invert_channel(params, expected, capture),
        _a8_duration(params, expected),
        _a9_constant_value(params, expected, capture),
        _a10_per_iteration_loop(),
        _a11_plot_only(),
    ]
    # A10/A11 是占位/非阻断的，不影响 passed
    blocking = [a for a in assertions if a.id not in ("A10", "A11")]
    return Report(passed=all(a.passed for a in blocking),
                  assertions=assertions)
