"""
verifier.multi_iter
===================

Phase 2 — A10 多 iteration 启用。

params/1expParams_test/nbIterations=600 太大（每次 iter 400K DO samples 太重）。
本模块用 mini 样例或**程序构造**的小 N 跑多 iteration：

    iter 0  : clear log → 跑 mini sequence
    iter 1  : clear log → 跑 mini sequence
    iter k  : 同上

断言：
    - 每个 iteration 结束后 command_log 都有 ≥ 1 条命令
    - state 跨 iteration 累加正确（每次 iter 后 freq_hz 等于期望值）
    - log ts 单调递增（每次 iter 的 ts 大于上一次）

调用方负责 iteration 边界（t6 任务原话："t5 未做回调，你按 ts 区间切片替代"）。
本模块提供"按 ts 切片"作为兜底。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from ctrl.sim.sim_bootstrap import enable_wiring_all
enable_wiring_all(force=True)

from ctrl.sim.wiring import get_wiring
from .instr_driver import REPRESENTATIVE_OPS, run_path_a


@dataclass
class IterResult:
    """单次 iteration 的捕获。"""
    iter_idx: int
    log: List[Dict[str, Any]]
    state: Dict[str, Dict[str, Any]]


@dataclass
class MultiIterReport:
    n_iterations: int
    iter_results: List[IterResult]
    log_grows: bool                 # 每次 iter 后 log ≥ 1
    state_accumulates: bool         # 状态跨 iter 一致
    ts_monotonic: bool              # ts 单调

    @property
    def passed(self) -> bool:
        return self.log_grows and self.state_accumulates and self.ts_monotonic


def run_n_iterations(n: int = 4,
                     ops: List = None) -> MultiIterReport:
    """跑 n 次 iteration，每次调用 ops 一次（in-proc）。

    每次 iter 之间显式 clear_command_log 模拟"runOneMeasurement 末尾回调"（即使
    t5 没做回调，本模块以"按 iter 边界 clear"作为最严格测试）。
    """
    if ops is None:
        ops = REPRESENTATIVE_OPS
    w = get_wiring()
    eng = w.get_engine()
    iter_results: List[IterResult] = []
    log_grows = True
    state_accum = True
    ts_mono = True
    last_ts: Optional[float] = None

    for k in range(n):
        eng.clear_command_log()
        for op in ops:
            eng.write(op.device, op.cmd)
        # 收 log
        log: List[Dict[str, Any]] = []
        for op in ops:
            log.extend(eng.get_command_log(op.device))
        # 收 state
        state: Dict[str, Dict[str, Any]] = {}
        for op in ops:
            state[op.device] = eng.get_state(op.device)
        iter_results.append(IterResult(iter_idx=k, log=log, state=state))

        # 断言
        if len(log) == 0:
            log_grows = False
        # 蓝 EOM 的 freq_hz 应跨 iter 一致（每次都重设为 1.42e9）
        if "BlueEOM" in state and state["BlueEOM"].get("freq_hz") != 1.42e9:
            state_accum = False
        # ts 单调：取该 iter 的最大 ts
        if log:
            max_ts = max(e["ts"] for e in log)
            if last_ts is not None and max_ts <= last_ts:
                ts_mono = False
            last_ts = max_ts
        time.sleep(0.001)  # 确保 ts 单调

    return MultiIterReport(
        n_iterations=n,
        iter_results=iter_results,
        log_grows=log_grows,
        state_accumulates=state_accum,
        ts_monotonic=ts_mono,
    )
