"""
verifier.load_params
====================

读 params/1expParams_test/ 下的纯文本参数文件，复刻 ControlExp_v20.loadSequence 的
读文件语义（loadfile1D / loadfile2D），产出统一的 Params dataclass。

为什么不直接 import ControlExp_v20.loadSequence？
- 本仓库当前工作区因 PyQt5 缺失无法 import ControlExp_v20；
- 即便能 import，loadSequence 还会触发布局更新、ThreadRunExperiment 启动等
  GUI 副作用，与本验证装置"无 GUI"的目标不符。
- 因此纯数据加载在本模块自实现；详见 verification_design.md §3.4.1。

参数文件格式详见 verification_design.md §1（与 ControlExp_v20 正式版同代）。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional, Sequence

import numpy as np


# ControlExp_v20 硬编码常量（来源：ExpControl.__init__ L704-707）
NB_CHANNELS_DO = 24
NB_CHANNELS_AO = 8
DEFAULT_TIME_RESOLUTION_US = 1  # params/1expParams_test 未存，CLI 可覆盖


@dataclass
class Params:
    """从 params/1expParams_test/ 读出的完整实验参数。"""
    nb_steps: int
    nb_iterations: int
    time_resolution_us: int

    # timeInstructionDO: shape (25, nb_steps)
    #   row 0: 步时长 (µs)
    #   row 1..24: DO 通道在该步的值 (0/1)
    time_instruction_do: np.ndarray  # int

    # timeInstructionAO: shape (8, nb_steps)
    time_instruction_ao: np.ndarray  # float

    # invertDOChart: shape (1, 24)
    invert_do: np.ndarray            # int 0/1

    # labels（仅用于报告，断言不依赖）
    label_action_do: List[str] = field(default_factory=list)
    label_action_ao: List[str] = field(default_factory=list)
    label_step_dao: List[str] = field(default_factory=list)

    # 辅助：paramDG / paramInstru / paramSL / schlagBox / waveforms 仅供
    # 报告使用；t3 当前不做"运行时改写"模拟，因此恒等映射。
    source_dir: str = ""


# ----------------------------------------------------------------------------
# 内部：与 ControlExp_v20.loadfile1D / loadfile2D 1:1 一致的文本读取
# ----------------------------------------------------------------------------
def _loadfile2D(path: str) -> List[List[str]]:
    """读 tab-separated 2D 文本；行 strip + split '\\t'。"""
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip().split("\t") for line in f]


def _loadfile1D(path: str) -> List[List[str]]:
    """读 1D 文本（只取首行 tab-split）。"""
    with open(path, "r", encoding="utf-8") as f:
        return [f.readline().split("\t")]


# ----------------------------------------------------------------------------
# 公开 API
# ----------------------------------------------------------------------------
def load(params_dir: str,
         time_resolution_us: int = DEFAULT_TIME_RESOLUTION_US) -> Params:
    """从 params_dir 读出所有参数并校验。

    校验：
        - timeInstructionDO 行数 = 25
        - timeInstructionAO 行数 = 8
        - 三者列数 = nbSteps
        - invertDOChart 列数 = 24
    任何校验失败 → 抛 ValueError（fail-fast）。
    """
    if not os.path.isdir(params_dir):
        raise FileNotFoundError(f"params_dir not found: {params_dir!r}")

    def _p(name: str) -> str:
        return os.path.join(params_dir, name)

    # nbSteps / nbIterations
    nb_steps = int(_loadfile2D(_p("nbSteps.txt"))[0][0])
    nb_iter  = int(_loadfile2D(_p("nbIterations.txt"))[0][0])

    # timeInstructionDO
    t_do_raw = _loadfile2D(_p("timeInstructionDO.txt"))
    if len(t_do_raw) != NB_CHANNELS_DO + 1:
        raise ValueError(
            f"timeInstructionDO.txt 行数 {len(t_do_raw)} ≠ {NB_CHANNELS_DO+1} "
            f"（row0=duration, row1..24=DO 通道）")
    for i, row in enumerate(t_do_raw):
        if len(row) != nb_steps:
            raise ValueError(
                f"timeInstructionDO.txt row {i} 列数 {len(row)} ≠ nbSteps={nb_steps}")
    t_do = np.asarray(t_do_raw, dtype=int)  # (25, nb_steps)

    # timeInstructionAO
    t_ao_raw = _loadfile2D(_p("timeInstructionAO.txt"))
    if len(t_ao_raw) != NB_CHANNELS_AO:
        raise ValueError(
            f"timeInstructionAO.txt 行数 {len(t_ao_raw)} ≠ {NB_CHANNELS_AO}")
    for i, row in enumerate(t_ao_raw):
        if len(row) != nb_steps:
            raise ValueError(
                f"timeInstructionAO.txt row {i} 列数 {len(row)} ≠ nbSteps={nb_steps}")
    t_ao = np.asarray(t_ao_raw, dtype=float)  # (8, nb_steps)

    # invertDOChart
    inv_raw = _loadfile1D(_p("invertDOChart.txt"))[0]
    if len(inv_raw) != NB_CHANNELS_DO:
        raise ValueError(
            f"invertDOChart.txt 列数 {len(inv_raw)} ≠ {NB_CHANNELS_DO}")
    inv = np.asarray([inv_raw], dtype=int)  # (1, 24)

    # labels（缺失也不致命，填空字符串）
    def _try_read_label(filename: str) -> List[str]:
        path = _p(filename)
        if not os.path.exists(path):
            return []
        # 1D 文件：首行 tab-split
        return _loadfile1D(path)[0]

    return Params(
        nb_steps=nb_steps,
        nb_iterations=nb_iter,
        time_resolution_us=time_resolution_us,
        time_instruction_do=t_do,
        time_instruction_ao=t_ao,
        invert_do=inv,
        label_action_do=_try_read_label("labelActionDOChart.txt"),
        label_action_ao=_try_read_label("labelActionAOChart.txt"),
        label_step_dao=_try_read_label("labelStepDAOChart.txt"),
        source_dir=params_dir,
    )
