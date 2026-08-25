"""
verifier.driver
===============

无 GUI 端到端驱动器：

    1. enable_all sim-bootstrap（PyDAQmx fake + visa + serial stub）
    2. reset_timeline / reset_all
    3. 复刻 ControlExp_v20.configure_digital_value (L2186-2217) +
                configure_analog_value  (L2226-2228)：
         - 切分 dataDO 为 taskDO1 (16 ch) + taskDO2 (8 ch) （L2196-2197）
         - 创建 3 个 Task（taskDO1, taskDO2, taskAO）
         - Configure：CreateDOChan / CreateAOVoltageChan / CfgDigEdgeStartTrig
                    CfgSampClkTiming / CfgOutputBuffer
         - WriteDigitalLines / WriteAnalogF64
         - StartTask×3
    4. wait_all_done(timeout=30.0)
    5. 拉 timeline，按 tid 分桶 → CaptureTimeline

返回的 CaptureTimeline 与 ExpectedTimeline 形状对齐：
    - CaptureTimeline.data_do1 (16, samp_per_seq_do)  uint8
    - CaptureTimeline.data_do2 (8,  samp_per_seq_do)  uint8
    - CaptureTimeline.data_ao  (8,  samp_per_seq_ao)  float64
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np

# 必须在 import PyDAQmx 之前 enable_all
from sim_bootstrap import enable_all   # 仓库根的 sim_bootstrap.py
enable_all(force=True)

# 之后 import 才是 fake
import PyDAQmx
# 关键：sim_bootstrap 通过 importlib 把 fake 注入到 sys.modules['_pydaqmx_fake_impl']，
# 同时把 Task / wait_all_done 等符号 re-export 到 sys.modules['PyDAQmx']。
# 但 `import PyDAQmx_fake` 会从文件路径再加载一份**全新的**模块实例
# （__module__ 名字是 PyDAQmx_fake 而不是 _pydaqmx_fake_impl），那一份的
# _TASK_REGISTRY / _TIMELINE 与 sim_bootstrap 注入的 fake 是两份独立单例。
# 因此必须从 sys.modules['_pydaqmx_fake_impl'] 拿 fake，避免双实例。
_fake_impl = sys.modules["_pydaqmx_fake_impl"]


from .load_params import Params, NB_CHANNELS_DO, NB_CHANNELS_AO
from .build_expected import ExpectedTimeline


# ----------------------------------------------------------------------------
# 数据结构
# ----------------------------------------------------------------------------
@dataclass
class CaptureTimeline:
    """Fake DAQ 一次完整回放后捕获的时间线（按 tid 分桶后重组为 buffer）。"""
    data_do1: np.ndarray    # (16, samp_per_seq_do)  uint8
    data_do2: np.ndarray    # (8,  samp_per_seq_do)  uint8
    data_ao:  np.ndarray    # (8,  samp_per_seq_ao)  float64

    nb_ticks_do1: int
    nb_ticks_do2: int
    nb_ticks_ao:  int

    # 用于报告
    tid_do1: int
    tid_do2: int
    tid_ao:  int


# ----------------------------------------------------------------------------
# 驱动：复刻 ControlExp_v20.configure_digital_value + configure_analog_value
# ----------------------------------------------------------------------------
def _build_task_do1(samp_per_seq: int, data: np.ndarray) -> PyDAQmx.Task:
    """复刻 L2103-2114 + L2160-2161 + L2216 的 taskDO1（16 DO channels）。"""
    t = PyDAQmx.Task()
    # L2109-2110: port0+port1 各 8 line，ChanPerLine（line-by-line 展开）
    t.CreateDOChan('/Dev1/port0/line0:7', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    t.CreateDOChan('/Dev1/port1/line0:7', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    # L2114: PFI6 rising-edge trigger
    t.CfgDigEdgeStartTrig('/Dev1/PFI6', PyDAQmx.DAQmx_Val_Rising)
    # L2144 + L2160: rateDO = 1MHz（time_resolution=1）
    rateDO = int(np.rint(1_000_000 / 1))   # 与 L2144 一致
    t.CfgSampClkTiming("", rateDO,
                       PyDAQmx.DAQmx_Val_Rising,
                       PyDAQmx.DAQmx_Val_FiniteSamps,
                       samp_per_seq)
    # L2161: 16 ch × sampsPerChan
    t.CfgOutputBuffer(16 * samp_per_seq)
    # L2196 + L2216: 16 通道 buffer
    t.WriteDigitalLines(samp_per_seq, 0, 10.0,
                        PyDAQmx.DAQmx_Val_GroupByChannel,
                        data[:16 * samp_per_seq].tolist(), None, None)
    return t


def _build_task_do2(samp_per_seq: int, data: np.ndarray) -> PyDAQmx.Task:
    """复刻 L2117-2119 + L2162-2163 + L2217 的 taskDO2（8 DO channels）。"""
    t = PyDAQmx.Task()
    t.CreateDOChan('/Dev1/port2/line0:7', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    t.CfgDigEdgeStartTrig('/Dev1/PFI7', PyDAQmx.DAQmx_Val_Rising)
    rateDO = int(np.rint(1_000_000 / 1))
    t.CfgSampClkTiming("", rateDO,
                       PyDAQmx.DAQmx_Val_Rising,
                       PyDAQmx.DAQmx_Val_FiniteSamps,
                       samp_per_seq)
    t.CfgOutputBuffer(8 * samp_per_seq)
    t.WriteDigitalLines(samp_per_seq, 0, 10.0,
                        PyDAQmx.DAQmx_Val_GroupByChannel,
                        data[16 * samp_per_seq:].tolist(), None, None)
    return t


def _build_task_ao(samp_per_seq: int, data: np.ndarray) -> PyDAQmx.Task:
    """复刻 L2122-2130 + L2165-2175 + L2228 的 taskAO（8 AO ±10V）。"""
    t = PyDAQmx.Task()
    t.CreateAOVoltageChan('/Dev2/ao0:7', "", -10., 10.,
                          PyDAQmx.DAQmx_Val_Volts, None)
    t.CfgDigEdgeStartTrig('/Dev2/PFI0', PyDAQmx.DAQmx_Val_Rising)
    # L2165: rateAO = 500 kHz
    rateAO = int(np.rint(500_000 / 1))
    t.CfgSampClkTiming("", rateAO,
                       PyDAQmx.DAQmx_Val_Rising,
                       PyDAQmx.DAQmx_Val_FiniteSamps,
                       samp_per_seq)
    t.CfgOutputBuffer(8 * samp_per_seq)
    t.WriteAnalogF64(samp_per_seq, 0, -1.0,
                     PyDAQmx.DAQmx_Val_GroupByChannel,
                     data.tolist(), None, None)
    return t


# ----------------------------------------------------------------------------
# 顶层 API
# ----------------------------------------------------------------------------
def run(params: Params, expected: ExpectedTimeline) -> CaptureTimeline:
    """驱动一次完整的 Write→Start→Wait→Capture 闭环。"""
    # 0) 关闭 wall-sleep，让测试快进
    os.environ.setdefault("DAQ_FAKE_REALTIME", "0")
    os.environ.setdefault("DAQ_FAKE_SPEEDUP", "0")  # 极快
    os.environ.setdefault("DAQ_FAKE_AUTOTRIG", "1")

    # 1) reset 全局
    _fake_impl.reset_all()

    # 2) 构建 3 个 task（顺序：DO1 → DO2 → AO，与 ControlExp_v20.initialize_NIcards 顺序一致）
    t_do1 = _build_task_do1(expected.samp_per_seq_do, expected.data_do)
    t_do2 = _build_task_do2(expected.samp_per_seq_do, expected.data_do)
    t_ao  = _build_task_ao(expected.samp_per_seq_ao, expected.data_ao)

    # 3) 顺序 StartTask（与项目实际调用一致：taskDO1/2/AO 一起 start；fake autotrig=1）
    t_do1.StartTask()
    t_do2.StartTask()
    t_ao.StartTask()

    # 4) 等所有 task done（超时放宽：本机常有后台 agent 进程抢 CPU，
    #    纯 Python 40 万 tick 模拟在满载下可能 >30s）
    assert _fake_impl.wait_all_done(timeout=120.0), \
        "wait_all_done 超时（>120s）— 任务未跑完"

    # 5) 按 tid 分桶 + 重组 buffer
    # 任务创建顺序是 t_do1 → t_do2 → t_ao，Task._TASK_COUNTER 单调递增
    # 所以 tids = [n-3+1, n-3+2, n-3+3]（n = current counter）
    # 实际获取：用 registered_tasks() 顺序
    regs = _fake_impl.registered_tasks()
    if len(regs) < 3:
        raise RuntimeError(
            f"registered_tasks() 应≥3（DO1+DO2+AO），实际 {len(regs)}: "
            f"{[t.tid for t in regs]}")
    # 我们的创建顺序：regs[0]=DO1, regs[1]=DO2, regs[2]=AO
    tid_do1, tid_do2, tid_ao = regs[0].tid, regs[1].tid, regs[2].tid

    timeline = _fake_impl.get_timeline()
    by_tid: Dict[int, List] = {tid_do1: [], tid_do2: [], tid_ao: []}
    for e in timeline:
        if e.tid in by_tid:
            by_tid[e.tid].append(e)

    # 6) 重组：每个 entry 是 1 个 tick 的全通道快照，shape=(n_ch,)，堆叠成 (n_ch, n_ticks)
    def _stack(entries, n_ch):
        if not entries:
            return np.zeros((n_ch, 0), dtype=np.float64)
        # entries 应有 len == samps_per_chan
        # 但 fake 在 buffer 不够时会填 0.0 兜底（L462）— 防御
        n_ticks = max(len(entries), max((e.tick for e in entries), default=-1) + 1)
        arr = np.zeros((n_ch, n_ticks), dtype=np.float64)
        for e in entries:
            for ch in range(min(n_ch, len(e.channel_values))):
                arr[ch, e.tick] = e.channel_values[ch]
        return arr

    do1 = _stack(by_tid[tid_do1], 16)
    do2 = _stack(by_tid[tid_do2], 8)
    ao  = _stack(by_tid[tid_ao], 8)

    # 7) 类型规整
    do1 = do1.astype(np.uint8)
    do2 = do2.astype(np.uint8)
    # ao 保持 float64

    # 8) 收尾：清空 _TIMELINE 节省内存（60万 entry × 24ch ≈ 100MB）
    # 断言已拿到重组后的 numpy 数组，不再需要原始 entry
    _fake_impl.reset_timeline()

    return CaptureTimeline(
        data_do1=do1, data_do2=do2, data_ao=ao,
        nb_ticks_do1=do1.shape[1],
        nb_ticks_do2=do2.shape[1],
        nb_ticks_ao=ao.shape[1],
        tid_do1=tid_do1, tid_do2=tid_do2, tid_ao=tid_ao,
    )
