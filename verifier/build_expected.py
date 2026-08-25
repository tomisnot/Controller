"""
verifier.build_expected
=======================

**1:1 复刻** ControlExp_v20.py 的三个核心 pure function：
  - complete_last_column      (line 2467-2498)
  - writeDigitalData          (line 154-179)
  - writeAnalogData           (line 181-217)

产出 ExpectedTimeline：1D buffer（GroupByChannel 布局）+ 末步 padding
后的 sample_per_step_table + 总样本数。

来源映射详见 verification_design.md §3.4.1。

设计原则：
- 1:1 复刻，不做任何"优化"或"修正"（如 R2：mod0 时仍 +2/+4）
- AO 斜坡末样本 k/N ≠ 1（R3）
- invertDOChart 取 [0][line]（R5）
- 函数全部为纯函数，无副作用，便于 unit test
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

from .load_params import Params, NB_CHANNELS_DO, NB_CHANNELS_AO


# ----------------------------------------------------------------------------
# 数据结构
# ----------------------------------------------------------------------------
@dataclass
class ExpectedTimeline:
    """期望的 NI 卡 1D buffer。"""
    # 末步 padding 后的 sample-per-step 表
    sample_per_step_table_do: List[int]   # len = nb_steps
    sample_per_step_table_ao: List[int]

    # 总样本数（已含末步 padding）
    samp_per_seq_do: int
    samp_per_seq_ao: int

    # 1D buffer（GroupByChannel 布局）
    # data_do: shape (NB_CHANNELS_DO * samp_per_seq_do,), uint8 0/1
    data_do: np.ndarray
    # data_ao: shape (NB_CHANNELS_AO * samp_per_seq_ao,), float64
    data_ao: np.ndarray

    # 时长（µs）= sampPerSeqDO * time_resolution
    duration_sequence_us: int

    # **首末对齐后** 的 timeInstructionDO/AO。
    # 断言必须用这份，不能用 params.time_instruction_do/ao 的原始值，
    # 否则与 complete_last_column 的隐式 mutation 不一致。
    time_instruction_do_aligned: np.ndarray  # (25, nb_steps) int
    time_instruction_ao_aligned: np.ndarray  # (8,  nb_steps) float


# ----------------------------------------------------------------------------
# 1:1 复刻
# ----------------------------------------------------------------------------
def complete_last_column(time_ins_do: np.ndarray,
                         time_ins_ao: np.ndarray,
                         nb_steps: int,
                         time_resolution_us: int
                         ) -> Tuple[np.ndarray, np.ndarray,
                                    List[int], List[int],
                                    int, int]:
    """复刻 ControlExp_v20.complete_last_column (L2467-2498)。

    返回：
        (time_ins_do_aligned, time_ins_ao_aligned,
         sample_per_step_table_do, sample_per_step_table_ao,
         sampPerSeqDO, sampPerSeqAO)
    """
    # 注意：传进来的应是 in-memory 副本，避免污染原 Params。
    t_do = time_ins_do.copy()
    t_ao = time_ins_ao.copy()

    # L2476-2478: DO 首末对齐
    for i in range(NB_CHANNELS_DO):
        if t_do[i + 1][nb_steps - 1] != t_do[i + 1][0]:
            t_do[i + 1][nb_steps - 1] = t_do[i + 1][0]

    # L2480-2482: AO 首末对齐
    for i in range(NB_CHANNELS_AO):
        if t_ao[i][nb_steps - 1] != t_ao[i][0]:
            t_ao[i][nb_steps - 1] = t_ao[i][0]

    # L2487-2491: sample-per-step 表
    sps_do = [int(d // time_resolution_us)
              for d in t_do[0]]
    sps_ao = [int(d // (2 * time_resolution_us))
              for d in t_do[0]]   # 关键：AO 也用 timeInstructionDO[0]

    samp_do = sum(sps_do)
    samp_ao = sum(sps_ao)

    # L2495-2498: 末步 padding
    # R2：不变量 — mod==0 仍 +4 / +2（不写 `if mod==0: 0`）
    sps_do[nb_steps - 1] += 4 - samp_do % 4
    sps_ao[nb_steps - 1] += 2 - samp_ao % 2

    return t_do, t_ao, sps_do, sps_ao, samp_do, samp_ao


def write_digital_data(nlines: int,
                       nsteps: int,
                       time_instruction: np.ndarray,
                       invertchart: np.ndarray,
                       samp_per_step_table: List[int]) -> List[int]:
    """复刻 ControlExp_v20.writeDigitalData (L154-179)。"""
    data: List[int] = []
    for line in range(nlines):
        invert_bool = invertchart[0][line]                 # L168 — R5
        for step in range(nsteps):
            digital_bool = time_instruction[line + 1][step]  # L171
            digital_bool = (digital_bool + invert_bool) % 2  # L174
            data += [digital_bool] * samp_per_step_table[step]  # L177
    return data


def write_analog_data(nb_channels_ao: int,
                      nb_steps: int,
                      time_instruction_ao: np.ndarray,
                      samp_per_step_table: List[int]) -> List[float]:
    """复刻 ControlExp_v20.writeAnalogData (L181-217)。"""
    data: List[float] = []
    for i in range(nb_channels_ao):
        for j in range(nb_steps):
            # L204: prev = (j-1) % nbSteps（首末对齐后 j=0 时回绕到末值）
            prev = time_instruction_ao[i][(j - 1) % nb_steps]
            curr = time_instruction_ao[i][j]
            if curr == prev:
                # L205: 保持
                data += [float(curr)] * samp_per_step_table[j]
            else:
                # L210-214: 线性斜坡
                # R3: k/N 不等于 1（k 不到 N）
                n = samp_per_step_table[j]
                if n == 0:
                    # 零样本 step：即使 curr != prev，也不写样本
                    # （writeDigitalData 同理；此分支对应 E4 / E11）
                    continue
                for k in range(n):
                    t = k / n
                    data.append(float(prev + (curr - prev) * t))
    return data


# ----------------------------------------------------------------------------
# 顶层 API
# ----------------------------------------------------------------------------
def build(params: Params) -> ExpectedTimeline:
    """根据 Params 生成 ExpectedTimeline。

    注意：complete_last_column 返回的 samp_do / samp_ao 是**末步 padding 之前**的
    总样本数；期望 timeline 的总样本数 = sum(已含 padding 的 sps_*)。
    """
    nb = params.nb_steps
    tr = params.time_resolution_us

    t_do, t_ao, sps_do, sps_ao, samp_do_pre, samp_ao_pre = complete_last_column(
        params.time_instruction_do,
        params.time_instruction_ao,
        nb, tr,
    )

    data_do = write_digital_data(
        NB_CHANNELS_DO, nb, t_do, params.invert_do, sps_do,
    )
    data_ao = write_analog_data(
        NB_CHANNELS_AO, nb, t_ao, sps_ao,
    )

    # 末步 padding 后的实际总样本数
    samp_do = sum(sps_do)
    samp_ao = sum(sps_ao)
    # 校验：buffer 长度必须 == 通道数 × samp_do
    assert len(data_do) == NB_CHANNELS_DO * samp_do, (
        f"data_do 长度 {len(data_do)} ≠ {NB_CHANNELS_DO}*{samp_do}")
    assert len(data_ao) == NB_CHANNELS_AO * samp_ao, (
        f"data_ao 长度 {len(data_ao)} ≠ {NB_CHANNELS_AO}*{samp_ao}")

    return ExpectedTimeline(
        sample_per_step_table_do=list(sps_do),
        sample_per_step_table_ao=list(sps_ao),
        samp_per_seq_do=samp_do,
        samp_per_seq_ao=samp_ao,
        data_do=np.asarray(data_do, dtype=np.uint8),
        data_ao=np.asarray(data_ao, dtype=np.float64),
        duration_sequence_us=samp_do * tr,
        time_instruction_do_aligned=t_do,
        time_instruction_ao_aligned=t_ao,
    )
