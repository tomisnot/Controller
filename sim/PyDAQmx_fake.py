"""
PyDAQmx_fake
============

纯 Python 实现的 NI-DAQmx 模拟器（Fake PyDAQmx），用于无硬件单机调试。

设计目标：
    1. **API 表面最小化**：只实现 `ControlExp_v20.py` 和
       `ThreadRunExperiment16_Le_withelectrode.py` 实际用到的 PyDAQmx 入口
       —— `Task()`、`bool32`、`byref`、`DAQmx_Val_*` 常量以及
       `CreateDOChan / CreateAOVoltageChan / CfgDigEdgeStartTrig /
        CfgSampClkTiming / CfgOutputBuffer / WriteDigitalLines /
        WriteAnalogF64 / StartTask / IsTaskDone / StopTask / ClearTask`。
    2. **软件虚拟时钟**：以 sample rate 步进，模拟 PFI 触发（默认 auto
       trigger，可被外部事件 `fire_trigger()` 触发），按 finite samples
       从 buffer 推进；所有 tick 都被记录到一条共享的 timeline 中。
    3. **可配置加速倍率**：`DAQ_FAKE_SPEEDUP` 环境变量
       （默认 1.0 = 实时；>1 = 快进；<=0 = 极快 / 仅作功能验证）。
    4. **确定性模式**：不引入随机种子、不读真实墙钟；timeline 完全
       由写入 buffer 决定，可复现。
    5. **零侵入加载**：`sim_bootstrap.py` 通过 `sys.modules` 把
       `import PyDAQmx` 重定向到此模块；不修改任何项目文件。

用法（典型）：

    # 在主程序入口最顶部：
    from PyDAQmx_fake.sim_bootstrap import enable
    enable()                # 之后所有 import PyDAQmx 都会落到这里
    import PyDAQmx
    t = PyDAQmx.Task()      # 这就是 fake Task

    # 单步（无 GUI）验证：
    python -m PyDAQmx_fake.self_test

环境变量：
    SIM_MODE=1            - 由 sim_bootstrap 识别并启用
    DAQ_FAKE_SPEEDUP=N    - 模拟时间加速倍率（float，默认 1.0）
    DAQ_FAKE_AUTOTRIG=0   - 设为 0 时禁用 StartTask() 内的自动触发，
                            必须调用 fire_trigger() 才会推进
    DAQ_FAKE_REALTIME=0   - 设为 0 时 StartTask() 不再 wall-sleep，
                            适合纯功能 / 性能测试
    DAQ_FAKE_TIMELINE    - 设为 0 可关闭 timeline 记录（默认开启）
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

# -----------------------------------------------------------------------------
# ctypes 兼容垫片
# -----------------------------------------------------------------------------
# 项目代码里写了 PyDAQmx.bool32() 与 PyDAQmx.byref(...)。我们用真正的 ctypes
# 实现这两个符号，确保下游 if doneFlag1 and doneFlag2 and doneFlag3: 之类的
# 隐式 bool 语义与原版一致（int32 非零即 True）。
bool32 = ctypes.c_int32
byref = ctypes.byref


# -----------------------------------------------------------------------------
# DAQmx 常量（仅实现本项目实际引用的）
# -----------------------------------------------------------------------------
# 来源：grep ControlExp_v20.py / ThreadRunExperiment16_Le_withelectrode.py
# 出现的常量集合：
DAQmx_Val_Rising          = 10280   # CfgSampClkTiming / CfgDigEdgeStartTrig
DAQmx_Val_Falling         = 10171
DAQmx_Val_FiniteSamps     = 10178
DAQmx_Val_ContSamps       = 10123
DAQmx_Val_ChanPerLine     = 10105   # CreateDOChan
DAQmx_Val_ChanForAllLines = 10106
DAQmx_Val_Volts           = 10348   # CreateAOVoltageChan
DAQmx_Val_GroupByChannel  = 10224   # WriteDigitalLines / WriteAnalogF64
DAQmx_Val_GroupByScanNumber = 10225

# 下面是为完整性而准备的扩展常量（暂未在调用面出现，但合理范围内可暴露）
DAQmx_Val_OnDemand = 10390
DAQmx_Val_AllowRegen = 10097


def _expand_line_spec(spec: str) -> List[str]:
    """把 '/Dev1/port0/line0:7' 展开为 ['/Dev1/port0/line0', ..., '/Dev1/port0/line7']。

    支持格式：
        /DevX/portY/lineN
        /DevX/portY/lineA:B
        /DevX/aoN         （AO 单通道）
        /DevX/aoA:B       （AO 范围）
        单个 'line0' 也能用。
    """
    import re
    out: List[str] = []
    # AO 范围：/Dev2/ao0:7
    m_ao = re.match(r"^(/[^/]+/ao)(\d+)(?::(\d+))?$", spec)
    if m_ao:
        prefix, a, b = m_ao.group(1), int(m_ao.group(2)), m_ao.group(3)
        end = int(b) if b is not None else a
        for i in range(a, end + 1):
            out.append(f"{prefix}{i}")
        return out
    # DO 范围：/Dev1/port0/line0:7
    m_do = re.match(r"^(/[^/]+/port\d+/line)(\d+)(?::(\d+))?$", spec)
    if m_do:
        prefix, a, b = m_do.group(1), int(m_do.group(2)), m_do.group(3)
        end = int(b) if b is not None else a
        for i in range(a, end + 1):
            out.append(f"{prefix}{i}")
        return out
    # 其它（单通道、port 级、未知）就当成一个 channel
    out.append(spec)
    return out


# -----------------------------------------------------------------------------
# 错误类
# -----------------------------------------------------------------------------
class DAQmxError(Exception):
    """Fake NI-DAQmx 通用错误。设计上保持与真实驱动相似的"可控失败"语义。"""


def _check_state(ok: bool, msg: str) -> None:
    if not ok:
        raise DAQmxError(msg)


# -----------------------------------------------------------------------------
# 时间线记录器（全局单例，线程安全）
# -----------------------------------------------------------------------------
@dataclass
class TimelineEntry:
    """一个虚拟时钟 tick 的完整快照。"""
    tick: int
    time_s: float                # 相对该 task 启始 t0 的虚拟时间
    kind: str                    # "DO" | "AO"
    channel_values: List[float]  # DO: 0/1；AO: 伏特
    tid: int = 0                 # 所属 Task._tid（verifier 用以区分同名 kind 多 task）


class TimelineRecorder:
    """所有 Task 共享的全局时间线。"""
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: List[TimelineEntry] = []
        self._enabled: bool = os.environ.get("DAQ_FAKE_TIMELINE", "1") != "0"
        self._csv_path: Optional[str] = None

    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, value: bool) -> None:
        with self._lock:
            self._enabled = bool(value)

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()
            self._csv_path = None

    def record(self, entry: TimelineEntry) -> None:
        if not self._enabled:
            return
        with self._lock:
            self._entries.append(entry)

    def get_timeline(self) -> List[TimelineEntry]:
        with self._lock:
            return list(self._entries)

    def dump_csv(self, path: str) -> None:
        import csv
        with self._lock:
            rows = [(e.tick, e.time_s, e.kind, *e.channel_values) for e in self._entries]
            self._csv_path = path
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["tick", "time_s", "kind", "ch0", "ch1", "ch2", "ch3",
                        "ch4", "ch5", "ch6", "ch7", "ch8", "ch9", "ch10",
                        "ch11", "ch12", "ch13", "ch14", "ch15", "ch16",
                        "ch17", "ch18", "ch19", "ch20", "ch21", "ch22",
                        "ch23"])
            for r in rows:
                # pad channel values to 24 columns
                vals = list(r[3:])
                vals += [None] * (24 - len(vals))
                w.writerow([r[0], r[1], r[2], *vals[:24]])


_TIMELINE = TimelineRecorder()


def get_timeline() -> List[TimelineEntry]:
    return _TIMELINE.get_timeline()


def dump_timeline_csv(path: str) -> None:
    _TIMELINE.dump_csv(path)


def reset_timeline() -> None:
    _TIMELINE.reset()


# -----------------------------------------------------------------------------
# 触发信号（软件模拟 PFI 边沿）
# -----------------------------------------------------------------------------
class TriggerBus:
    """软件 PFI 总线：用 fire_trigger() 模拟 PFI 上升沿。"""
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._rising_edge = False

    def fire_trigger(self) -> None:
        with self._cond:
            self._rising_edge = True
            self._cond.notify_all()

    def wait_for_rising_edge(self, timeout: Optional[float] = None) -> bool:
        with self._cond:
            if self._rising_edge:
                return True
            return self._cond.wait(timeout=timeout)

    def consume(self) -> None:
        with self._cond:
            self._rising_edge = False


_TRIGGER_BUS = TriggerBus()


def fire_trigger() -> None:
    """外部信号源：模拟 PFI 上升沿。StartTask 之后必须先调用本函数（或
    启用 autotrigger）才会开始 sample clock 推进。"""
    _TRIGGER_BUS.fire_trigger()


# -----------------------------------------------------------------------------
# 加速倍率 / 实时模式
# -----------------------------------------------------------------------------
def _speedup() -> float:
    try:
        v = float(os.environ.get("DAQ_FAKE_SPEEDUP", "1.0"))
    except (TypeError, ValueError):
        v = 1.0
    return v if v > 0 else 0.0  # <=0 视作"几乎瞬时"：_realtime_sleep 中直接跳过 sleep


def _realtime_sleep(per_tick_seconds: float) -> None:
    """StartTask 主循环里每次 tick 的睡眠时长。"""
    if os.environ.get("DAQ_FAKE_REALTIME", "1") == "0":
        return
    sp = _speedup()
    if sp <= 0:
        return  # speedup=0 或 <0：跳过 sleep，测试几乎瞬时完成
    sleep_for = per_tick_seconds / sp
    if sleep_for > 0:
        time.sleep(sleep_for)


# -----------------------------------------------------------------------------
# Task 类
# -----------------------------------------------------------------------------
@dataclass
class _ChannelConfig:
    """单个通道的配置（数字线或模拟输出）。"""
    name: str           # "/Dev1/port0/line0"
    kind: str           # "DO" | "AO"
    min_val: float = 0.0
    max_val: float = 0.0


class Task:
    """软件模拟的 NI-DAQmx Task。

    生命周期：
        Task() -> Create*Chan -> CfgDigEdgeStartTrig -> CfgSampClkTiming
        -> CfgOutputBuffer -> Write* -> StartTask -> (auto trigger /
        external fire_trigger) -> 每个 tick 推进 + 记录 timeline -> samples
        走完 IsTaskDone True -> StopTask -> ClearTask
    """

    _TASK_COUNTER = 0
    _COUNTER_LOCK = threading.Lock()

    def __init__(self) -> None:
        with Task._COUNTER_LOCK:
            Task._TASK_COUNTER += 1
            self._tid = Task._TASK_COUNTER

        self._channels: List[_ChannelConfig] = []
        self._trigger_source: Optional[str] = None
        self._trigger_edge: int = DAQmx_Val_Rising
        self._sample_rate: float = 0.0      # samples / second
        self._sample_mode: int = DAQmx_Val_FiniteSamps
        self._samps_per_chan: int = 0
        self._output_buffer_size: int = 0

        # 写入 buffer：
        #   DO：list of bytes，len = n_channels * samps_per_chan
        #       （与项目用 DAQmx_Val_GroupByChannel 的语义一致）
        #   AO：list of float64，len = n_channels * samps_per_chan
        self._data_buffer: List[float] = []
        self._buffer_written: bool = False
        self._data_layout: int = DAQmx_Val_GroupByChannel

        # 状态机
        self._state: str = "uncommitted"  # uncommitted -> committed -> running -> done -> stopped
        self._triggered: bool = False
        self._tick: int = 0
        self._t0_wall: float = 0.0
        self._task_thread: Optional[threading.Thread] = None
        self._done_event = threading.Event()

        _register_task(self)

    # ------------------------------------------------------------------ #
    # 通道 / 触发 / 时序 配置
    # ------------------------------------------------------------------ #
    def CreateDOChan(self, lines: str, name: str = "", lineGrouping: int = DAQmx_Val_ChanPerLine) -> None:
        """digital output 通道声明。

        lines 形如 '/Dev1/port0/line0:7'。fake 把 'line0:7' 展开为 8 个
        独立通道（0..7），与项目实际 16+8=24 路的物理端口语义一致。
        """
        for sub in _expand_line_spec(lines):
            self._channels.append(_ChannelConfig(name=sub, kind="DO"))

    def CreateAOVoltageChan(self, lines: str, name: str = "",
                            min_val: float = -10.0, max_val: float = 10.0,
                            units: int = DAQmx_Val_Volts,
                            custom_scale_name: Optional[str] = None) -> None:
        for sub in _expand_line_spec(lines):
            self._channels.append(_ChannelConfig(
                name=sub, kind="AO", min_val=float(min_val), max_val=float(max_val)
            ))

    def CfgDigEdgeStartTrig(self, source: str, edge: int = DAQmx_Val_Rising) -> None:
        self._trigger_source = source
        self._trigger_edge = int(edge)

    def CfgSampClkTiming(self, source: str, rate: float,
                          active_edge: int = DAQmx_Val_Rising,
                          sample_mode: int = DAQmx_Val_FiniteSamps,
                          samps_per_chan: float = 1000.0) -> None:
        self._sample_rate = float(rate)
        self._sample_mode = int(sample_mode)
        self._samps_per_chan = int(samps_per_chan)
        self._state = "committed"

    def CfgOutputBuffer(self, num_samps: int) -> None:
        self._output_buffer_size = int(num_samps)

    def SetWriteRegenerationMode(self, mode: int) -> None:
        # 真实驱动里 0=不允许 regen, 1=允许；fake 不区分，留空实现
        return

    # ------------------------------------------------------------------ #
    # 数据写入
    # ------------------------------------------------------------------ #
    def WriteDigitalLines(self, num_samps_per_chan: int, auto_start: bool,
                          timeout: float, data_layout: int,
                          write_data: Sequence[int], reserved1: Any, reserved2: Any) -> int:
        """real signature: (numSampsPerChan, autoStart, timeout, dataLayout,
        writeData, sampsPerChanWritten, numBytesPerChan).

        fake 中只关心前 5 个有意义的参数；后两个 out 参数写 None 也没事。"""
        flat = self._flatten(write_data, expected_len=num_samps_per_chan * len(self._channels))
        # uint8 mask; 真实驱动里每行是 8/16/32 位 packed mask；本项目用 uint8
        # 直接按 byte 序列写，这里保持原样。
        self._data_buffer = [int(v) for v in flat]
        self._buffer_written = True
        self._data_layout = int(data_layout)
        if auto_start:
            self.StartTask()
        return 0

    def WriteAnalogF64(self, num_samps_per_chan: int, auto_start: bool,
                       timeout: float, data_layout: int,
                       write_data: Sequence[float], reserved1: Any, reserved2: Any) -> int:
        flat = self._flatten(write_data, expected_len=num_samps_per_chan * len(self._channels))
        self._data_buffer = [float(v) for v in flat]
        self._buffer_written = True
        self._data_layout = int(data_layout)
        if auto_start:
            self.StartTask()
        return 0

    @staticmethod
    def _flatten(data: Sequence, expected_len: int) -> list:
        """扁平化输入数组。real 驱动要 numpy 或 list 都可；fake 直接
        走 list 化 + 截断/补零。"""
        try:
            # numpy.ndarray 兼容
            arr = list(data.tolist())  # type: ignore[attr-defined]
        except AttributeError:
            arr = list(data)
        if len(arr) < expected_len:
            arr = arr + [0] * (expected_len - len(arr))
        elif len(arr) > expected_len:
            arr = arr[:expected_len]
        return arr

    # ------------------------------------------------------------------ #
    # 任务控制
    # ------------------------------------------------------------------ #
    def StartTask(self) -> None:
        if self._state not in ("committed", "done", "stopped"):
            raise DAQmxError(
                f"Task #{self._tid}: StartTask called in invalid state {self._state!r}"
            )
        _check_state(self._buffer_written,
                     f"Task #{self._tid}: cannot StartTask before Write*")
        _check_state(self._sample_rate > 0,
                     f"Task #{self._tid}: CfgSampClkTiming not set")

        self._state = "running"
        self._tick = 0
        self._triggered = False
        self._t0_wall = time.monotonic()
        self._done_event.clear()

        # autotrigger 由环境变量控制；默认开
        if os.environ.get("DAQ_FAKE_AUTOTRIG", "1") == "1":
            _TRIGGER_BUS.fire_trigger()

        # 启动后台线程推进 sample clock
        self._task_thread = threading.Thread(
            target=self._run_clock, name=f"DAQFakeTask-{self._tid}", daemon=True
        )
        self._task_thread.start()

    def _run_clock(self) -> None:
        autotrig = os.environ.get("DAQ_FAKE_AUTOTRIG", "1") == "1"
        if not autotrig:
            # 等外部 fire_trigger()
            ok = _TRIGGER_BUS.wait_for_rising_edge(timeout=None)
            if not ok:
                return

        per_tick = 1.0 / self._sample_rate if self._sample_rate > 0 else 0.0
        for tick in range(self._samps_per_chan):
            if self._state != "running":
                break
            self._tick = tick
            self._emit_one_tick(tick, per_tick * tick)
            _realtime_sleep(per_tick)

        self._state = "done"
        self._done_event.set()

    def _emit_one_tick(self, tick: int, t_rel: float) -> None:
        n_ch = len(self._channels)
        if n_ch == 0:
            return
        # GroupByChannel：data_layout 把每通道的全部 samples 排在一起
        # data_buffer 形状 = [ch0_t0, ch0_t1, ..., ch0_tf, ch1_t0, ...]
        # 抽取 tick 时刻的快照
        snapshot: List[float] = []
        for ch_idx in range(n_ch):
            idx = ch_idx * self._samps_per_chan + tick
            if idx < len(self._data_buffer):
                snapshot.append(self._data_buffer[idx])
            else:
                snapshot.append(0.0)
        kind = self._channels[0].kind
        _TIMELINE.record(TimelineEntry(
            tick=tick, time_s=t_rel, kind=kind, channel_values=snapshot,
            tid=self._tid,
        ))

    def IsTaskDone(self, done_flag: Any) -> int:
        """real signature: IsTaskDone(taskHandle, isTaskDone).

        fake 语义：若任务结束/已 stop 或 done_event 已置位 -> 写 1；
        否则写 0。兼容 ctypes.byref(c_int32(0)) 用法。"""
        is_done = 1 if (self._state in ("done", "stopped")
                        or self._done_event.is_set()) else 0
        if done_flag is None:
            return is_done
        # Case 1: 传入的是 ctypes byref 包装（实际是个轻量 CArgObject，
        # 没有 .value 也没有 [0]，需要先拿到它指向的对象再写 .value）
        # Case 2: 传入的是 ctypes 实例本身（有 .value）
        # Case 3: 传入的是 ctypes 数组（有 [0]）
        target = getattr(done_flag, "_obj", done_flag)  # byref -> its target
        if target is done_flag:
            # 可能是普通 python 容器 (list) 或别的；尝试 byref-style 解包
            try:
                target = done_flag.contents  # type: ignore[attr-defined]
            except AttributeError:
                pass
        try:
            target.value = is_done  # ctypes instance
            return 0
        except AttributeError:
            pass
        try:
            target[0] = is_done  # ctypes array-like
            return 0
        except (TypeError, IndexError):
            pass
        return 0

    def StopTask(self) -> None:
        if self._state == "running":
            self._state = "stopped"
            # 不抢断 _task_thread 也不强制 join（join 会卡死 realtime sleep）
        self._done_event.set()

    def ClearTask(self) -> None:
        # R1 fix: 先等后台时钟线程退出，避免它在清空数据后仍访问
        if self._task_thread is not None and self._task_thread.is_alive():
            self._task_thread.join(timeout=2.0)
        # 释放资源
        self._state = "cleared"
        self._channels.clear()
        self._data_buffer.clear()
        self._buffer_written = False
        self._done_event.set()
        _unregister_task(self)

    # ------------------------------------------------------------------ #
    # 测试辅助
    # ------------------------------------------------------------------ #
    def wait_until_done(self, timeout: Optional[float] = None) -> bool:
        return self._done_event.wait(timeout=timeout)

    def get_tick(self) -> int:
        return self._tick

    def get_state(self) -> str:
        return self._state

    @property
    def tid(self) -> int:
        return self._tid

    def __repr__(self) -> str:
        return (f"<PyDAQmx_fake.Task id={self._tid} kind="
                f"{self._channels[0].kind if self._channels else '?'} "
                f"state={self._state} tick={self._tick}/"
                f"{self._samps_per_chan}>")


# -----------------------------------------------------------------------------
# 包级辅助（PyDAQmx 原始 API 没有，这里为 fake-only 用法留口子）
# -----------------------------------------------------------------------------
def reset_all() -> None:
    """清空 timeline + 触发总线；通常自测脚本开头调用。"""
    _TIMELINE.reset()
    with _TRIGGER_BUS._cond:
        _TRIGGER_BUS._rising_edge = False


def module_version() -> str:
    return "1.0.0-fake"


# -----------------------------------------------------------------------------
# 跨 Task 辅助（verifier 端常用）
# -----------------------------------------------------------------------------
_TASK_REGISTRY: List["Task"] = []


def _register_task(t: "Task") -> None:
    _TASK_REGISTRY.append(t)


def _unregister_task(t: "Task") -> None:
    try:
        _TASK_REGISTRY.remove(t)
    except ValueError:
        pass


def wait_all_done(timeout: float = 30.0) -> bool:
    """等待当前所有 alive Task 走完。verifier 在断言前常用。

    返回 True = 全部 done / cleared；False = timeout。
    多次调用安全（已 cleared 的 task 不参与等待）。
    **只**等待 state="running" 的 task；"committed" 等未启动态不算 alive
    （避免测试间遗留的 zombie 干扰）。
    """
    import time as _time
    deadline = _time.monotonic() + timeout
    while _time.monotonic() < deadline:
        alive = [t for t in _TASK_REGISTRY if t.get_state() == "running"]
        if not alive:
            return True
        left = max(0.0, deadline - _time.monotonic())
        for t in alive:
            t.wait_until_done(timeout=min(left, 0.5))
        alive = [t for t in _TASK_REGISTRY if t.get_state() == "running"]
        if not alive:
            return True
    return False


def registered_tasks() -> List["Task"]:
    """返回当前已注册的所有 Task 引用（verifier 端 debug 用）。"""
    return list(_TASK_REGISTRY)
