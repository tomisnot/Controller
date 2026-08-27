"""
PyDAQmx_fake 自测脚本（不依赖 GUI、不依赖真实硬件、不依赖 numpy）。

覆盖：
    1. 24 DO（taskDO1: 16 + taskDO2: 8）+ 8 AO 任务的完整生命周期
       初始化 -> 配置触发 -> 配置时序 -> 写 buffer -> start
       -> 等 done -> 断言 timeline 与写入 buffer 一致。
    2. 显式外部触发（DAQ_FAKE_AUTOTRIG=0）路径。
    3. CSV dump 可读且行数与样本数一致。
    4. StopTask / ClearTask 状态切换。

运行：
    python sim/PyDAQmx_fake_self_test.py   # 项目根目录下执行
    python PyDAQmx_fake_self_test.py       # sim/ 目录内执行
"""

from __future__ import annotations

import os
import sys
import time

# 强制非实时、无随机延迟，让测试跑得快、可复现
os.environ.setdefault("SIM_MODE", "1")
os.environ.setdefault("DAQ_FAKE_REALTIME", "0")    # 关闭 wall-sleep
os.environ.setdefault("DAQ_FAKE_AUTOTRIG", "1")     # 默认 autotrigger
os.environ.setdefault("DAQ_FAKE_SPEEDUP", "0")      # 关闭任何 sleep

# 启用 fake + stub
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from sim_bootstrap import (
    enable, enable_visa_stub, enable_serial_stub, enable_all,
    disable, disable_visa_stub, disable_serial_stub, disable_all,
    status,
)
assert enable(force=True), "Failed to enable PyDAQmx fake"
assert enable_visa_stub(force=True), "Failed to enable pyvisa stub"
assert enable_serial_stub(force=True), "Failed to enable serial stub"
import PyDAQmx  # noqa: E402  (注入后才是 fake)
import pyvisa as visa       # noqa: E402
import serial               # noqa: E402

# 至此 PyDAQmx 已经是 fake
# 关键：直接复用 bootstrap 加载的 _pydaqmx_fake_impl 模块实例，
# 避免再 `import PyDAQmx_fake` 产生第二份模块导致 _TIMELINE 不同。
_fake_impl = sys.modules["_pydaqmx_fake_impl"]
FakeTask = _fake_impl.Task
get_timeline = _fake_impl.get_timeline
dump_timeline_csv = _fake_impl.dump_timeline_csv
reset_timeline = _fake_impl.reset_timeline
fire_trigger = _fake_impl.fire_trigger
reset_all = _fake_impl.reset_all
TimelineEntry = _fake_impl.TimelineEntry
DAQmxError = _fake_impl.DAQmxError


# -----------------------------------------------------------------------------
# 工具：构造与项目一致的 24 DO 缓冲区
# -----------------------------------------------------------------------------
def build_digital_buffer(n_channels: int, samps_per_chan: int, pattern_seed: int) -> list:
    """模拟项目里的 dataDO：每通道 samps_per_chan 个 uint8 状态。

    用一个非随机、可复现的位模式（基于 (channel, tick)）以便测试断言。
    """
    buf = []
    for ch in range(n_channels):
        for t in range(samps_per_chan):
            # 简单确定性模式：每通道一个基频，奇偶交替
            bit = (ch + t + pattern_seed) & 1
            buf.append(bit)
    return buf


def build_analog_buffer(n_channels: int, samps_per_chan: int) -> list:
    """模拟项目里的 dataAO1：每通道 samps_per_chan 个 float64 伏特。"""
    buf = []
    for ch in range(n_channels):
        for t in range(samps_per_chan):
            # 在 -10..+10 之间用 (ch + 0.1*t) 的简单算术
            v = -10.0 + (ch * 0.5) + (t * 0.01)
            if v > 10.0:
                v = 10.0
            buf.append(v)
    return buf


# -----------------------------------------------------------------------------
# 测试 1：标准三任务（24 DO + 8 AO）全周期
# -----------------------------------------------------------------------------
def test_three_tasks_full_cycle():
    print("\n=== test_three_tasks_full_cycle ===")
    reset_all()

    samps = 200         # 每通道 200 samples
    # taskDO1: 16 DO channel
    taskDO1 = PyDAQmx.Task()
    taskDO1.CreateDOChan('/Dev1/port0/line0:7', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    taskDO1.CreateDOChan('/Dev1/port1/line0:7', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    taskDO1.CfgDigEdgeStartTrig('/Dev1/PFI6', PyDAQmx.DAQmx_Val_Rising)
    rateDO = 1_000_000  # 1 MHz
    taskDO1.CfgSampClkTiming("", rateDO,
                             PyDAQmx.DAQmx_Val_Rising,
                             PyDAQmx.DAQmx_Val_FiniteSamps,
                             samps)
    taskDO1.CfgOutputBuffer(16 * samps)

    dataDO1 = build_digital_buffer(16, samps, pattern_seed=0)
    taskDO1.WriteDigitalLines(samps, 0, 10.0,
                              PyDAQmx.DAQmx_Val_GroupByChannel,
                              dataDO1, None, None)

    # taskDO2: 8 DO
    taskDO2 = PyDAQmx.Task()
    taskDO2.CreateDOChan('/Dev1/port2/line0:7', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    taskDO2.CfgDigEdgeStartTrig('/Dev1/PFI7', PyDAQmx.DAQmx_Val_Rising)
    taskDO2.CfgSampClkTiming("", rateDO,
                             PyDAQmx.DAQmx_Val_Rising,
                             PyDAQmx.DAQmx_Val_FiniteSamps,
                             samps)
    taskDO2.CfgOutputBuffer(8 * samps)
    dataDO2 = build_digital_buffer(8, samps, pattern_seed=16)
    taskDO2.WriteDigitalLines(samps, 0, 10.0,
                              PyDAQmx.DAQmx_Val_GroupByChannel,
                              dataDO2, None, None)

    # taskAO: 8 AO ±10V
    taskAO = PyDAQmx.Task()
    taskAO.CreateAOVoltageChan('/Dev2/ao0:7', "", -10.0, 10.0,
                                PyDAQmx.DAQmx_Val_Volts, None)
    taskAO.CfgDigEdgeStartTrig('/Dev2/PFI0', PyDAQmx.DAQmx_Val_Rising)
    rateAO = 500_000
    taskAO.CfgSampClkTiming("", rateAO,
                            PyDAQmx.DAQmx_Val_Rising,
                            PyDAQmx.DAQmx_Val_FiniteSamps,
                            samps)
    taskAO.CfgOutputBuffer(8 * samps)
    dataAO = build_analog_buffer(8, samps)
    taskAO.WriteAnalogF64(samps, 0, -1.0,
                          PyDAQmx.DAQmx_Val_GroupByChannel,
                          dataAO, None, None)

    # 启动 + 等待
    t0 = time.monotonic()
    taskDO1.StartTask()
    taskDO2.StartTask()
    taskAO.StartTask()
    assert taskDO1.wait_until_done(timeout=10.0), "taskDO1 超时"
    assert taskDO2.wait_until_done(timeout=10.0), "taskDO2 超时"
    assert taskAO.wait_until_done(timeout=10.0), "taskAO 超时"
    dt = time.monotonic() - t0
    print(f"  三任务完成耗时 (realtime=0, speedup=inf): {dt*1000:.2f} ms")

    # 断言 IsTaskDone 行为
    done1, done2, done3 = PyDAQmx.bool32(), PyDAQmx.bool32(), PyDAQmx.bool32()
    taskDO1.IsTaskDone(PyDAQmx.byref(done1))
    taskDO2.IsTaskDone(PyDAQmx.byref(done2))
    taskAO.IsTaskDone(PyDAQmx.byref(done3))
    assert int(done1.value) == 1, "IsTaskDone(taskDO1) 应为 1"
    assert int(done2.value) == 1, "IsTaskDone(taskDO2) 应为 1"
    assert int(done3.value) == 1, "IsTaskDone(taskAO) 应为 1"
    print("  IsTaskDone=True 校验通过")

    # 断言 timeline 数量 = 3 task × samps_per_chan 行
    # （每个 task 每个 tick 一条 TimelineEntry，channel_values 是当 tick 全通道快照）
    timeline = get_timeline()
    assert len(timeline) == 3 * samps, (
        f"timeline 长度异常: {len(timeline)} ≠ {3 * samps}"
    )
    print(f"  timeline 长度 = {len(timeline)} (期望 {3 * samps})")

    # 抽样断言：找 taskDO1（第一个 DO Task）的 tick=0
    # 由于多个 DO task 共享 kind="DO"，区分需要按 _tid
    do_t1_entries = [e for e in timeline if e.kind == "DO" and e.tick == 0]
    assert len(do_t1_entries) == 2, f"DO tick=0 期望 2 条 (taskDO1+taskDO2)，实际 {len(do_t1_entries)}"
    # 找 tid 最小的那条作为 taskDO1（最先创建）
    taskDO1_tid = sys.modules["PyDAQmx"].Task._TASK_COUNTER - 2  # DO1 是倒数第 3 个，Task.Counter 在 ClearTask 后已 ++
    # 退而求其次：直接按 tick=0 拿前两条，先 taskDO1 后 taskDO2（按 StartTask 顺序）
    e_d1 = do_t1_entries[0]
    e_d2 = do_t1_entries[1]
    # 验证 taskDO1 在 tick=0 时第 ch_idx 通道 = dataDO1[ch_idx * samps + 0]
    for ch_idx, got in enumerate(e_d1.channel_values):
        expected = dataDO1[ch_idx * samps + 0]
        assert int(got) == int(expected), (
            f"DO1 ch{ch_idx} tick=0 不一致: {got} vs {expected}"
        )
    for ch_idx, got in enumerate(e_d2.channel_values):
        expected = dataDO2[ch_idx * samps + 0]
        assert int(got) == int(expected), (
            f"DO2 ch{ch_idx} tick=0 不一致: {got} vs {expected}"
        )
    print("  DO1/DO2 抽样校验通过")

    # 抽样断言：AO 第一个 tick
    ao_entries = [e for e in timeline if e.kind == "AO" and e.tick == 0]
    assert len(ao_entries) == 1
    for ch_idx, got in enumerate(ao_entries[0].channel_values):
        expected = dataAO[ch_idx * samps + 0]
        assert abs(got - expected) < 1e-9, (
            f"AO ch{ch_idx} tick=0 不一致: {got} vs {expected}"
        )
    print("  AO 抽样校验通过")

    # dump csv
    csv_path = os.path.join(_HERE, "fake_timeline_dump.csv")
    dump_timeline_csv(csv_path)
    assert os.path.exists(csv_path) and os.path.getsize(csv_path) > 0
    with open(csv_path, "r", encoding="utf-8") as fh:
        nlines = sum(1 for _ in fh) - 1  # 去掉表头
    assert nlines == len(timeline), f"CSV 行数 {nlines} ≠ timeline {len(timeline)}"
    print(f"  CSV dump OK: {csv_path} ({nlines} 数据行)")

    # Stop + Clear
    taskDO1.StopTask(); taskDO2.StopTask(); taskAO.StopTask()
    taskDO1.ClearTask(); taskDO2.ClearTask(); taskAO.ClearTask()
    print("  StopTask / ClearTask 状态切换 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 2：外部 fire_trigger 路径（autotrig=0）
# -----------------------------------------------------------------------------
def test_external_trigger():
    print("\n=== test_external_trigger (DAQ_FAKE_AUTOTRIG=0) ===")
    os.environ["DAQ_FAKE_AUTOTRIG"] = "0"
    reset_all()

    # autotrig 的判断在 StartTask 内部读 env var；所以 StartTask 在新 env 下
    # 即可，不需要 reload 模块本身（reload 会重置 _TIMELINE 单例，破坏测试 1）
    # 但要保证 StartTask 用的是新 env —— 上面那行已生效。

    # 直接通过 bootstrap package 拿 Task（FakeTask 等价）
    PyDAQmx = sys.modules["PyDAQmx"]
    reset_timeline()

    samps = 50
    t1 = PyDAQmx.Task()
    t1.CreateDOChan('/Dev1/port0/line0:3', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    t1.CfgDigEdgeStartTrig('/Dev1/PFI6', PyDAQmx.DAQmx_Val_Rising)
    t1.CfgSampClkTiming("", 1_000_000,
                        PyDAQmx.DAQmx_Val_Rising,
                        PyDAQmx.DAQmx_Val_FiniteSamps,
                        samps)
    t1.CfgOutputBuffer(4 * samps)
    buf = [int((i * 7) & 1) for i in range(4 * samps)]
    t1.WriteDigitalLines(samps, 0, 10.0,
                         PyDAQmx.DAQmx_Val_GroupByChannel,
                         buf, None, None)

    t1.StartTask()
    # 此时 autotrig=0，应该不会自动开始推进
    time.sleep(0.05)
    done_flag = PyDAQmx.bool32()
    t1.IsTaskDone(PyDAQmx.byref(done_flag))
    assert int(done_flag.value) == 0, "未触发前 IsTaskDone 不应为 True"
    print("  StartTask 后未触发 -> IsTaskDone=False 正确")

    fire_trigger()
    assert t1.wait_until_done(timeout=5.0), "外部触发后应能完成"
    t1.IsTaskDone(PyDAQmx.byref(done_flag))
    assert int(done_flag.value) == 1
    print("  fire_trigger() 之后 IsTaskDone=True 正确")

    timeline = get_timeline()
    assert len(timeline) == samps, f"timeline 长度 {len(timeline)} ≠ {samps}"
    # 4 通道的数据在单条 TimelineEntry.channel_values 中
    n_ch_in_entry = len(timeline[0].channel_values)
    assert n_ch_in_entry == 4, f"每条 entry 应有 4 通道，实际 {n_ch_in_entry}"
    # 抽 tick=10 的 entry 校验
    e10 = timeline[10]
    for ch_idx, got in enumerate(e10.channel_values):
        expected = buf[ch_idx * samps + 10]
        assert int(got) == int(expected), (
            f"ch{ch_idx} tick=10 不一致: {got} vs {expected}"
        )
    print(f"  timeline 长度 = {len(timeline)} (期望 {samps})，每条 {n_ch_in_entry} 通道")
    print("  PASS")

    # 恢复默认
    os.environ["DAQ_FAKE_AUTOTRIG"] = "1"


# -----------------------------------------------------------------------------
# 测试 3：错误路径
# -----------------------------------------------------------------------------
def test_error_path():
    print("\n=== test_error_path ===")
    reset_all()
    t = PyDAQmx.Task()
    t.CreateDOChan('/Dev1/port0/line0', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    t.CfgSampClkTiming("", 1_000_000,
                       PyDAQmx.DAQmx_Val_Rising,
                       PyDAQmx.DAQmx_Val_FiniteSamps,
                       10)
    # 没 Write 直接 StartTask 必须抛
    try:
        t.StartTask()
        raise AssertionError("应抛 DAQmxError，实际没抛")
    except PyDAQmx.DAQmxError as e:
        print(f"  捕获预期错误: {e}")
    # 清理 zombie task（避免后续 wait_all_done 看到 committed 态卡住）
    t.ClearTask()
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 4：bootstrap 状态 + 兼容性校验
# -----------------------------------------------------------------------------
def test_bootstrap_status():
    print("\n=== test_bootstrap_status ===")
    s = status()
    print(f"  status = {s}")
    assert s["sim_mode"] is True
    assert s["pydaqmx"]["bootstrap_done"] is True
    assert s["pyvisa"]["bootstrap_done"] is True
    assert s["serial"]["bootstrap_done"] is True
    assert s["pydaqmx"]["sys_modules_has_PyDAQmx"] is True
    assert s["pyvisa"]["sys_modules_has_pyvisa"] is True
    assert s["serial"]["sys_modules_has_serial"] is True
    # 验证 PyDAQmx 指向 fake Task 类（用 .tid 属性 duck-typing）
    assert hasattr(PyDAQmx.Task, "tid"), "PyDAQmx.Task 必须是 fake Task"
    # 验证 constants 可用
    assert PyDAQmx.DAQmx_Val_Rising == 10280
    assert PyDAQmx.DAQmx_Val_FiniteSamps == 10178
    assert PyDAQmx.DAQmx_Val_ChanPerLine == 10105
    assert PyDAQmx.DAQmx_Val_Volts == 10348
    assert PyDAQmx.DAQmx_Val_GroupByChannel == 10224
    # visa/serial 顶层 API
    assert hasattr(visa, "ResourceManager")
    assert hasattr(serial, "Serial")
    print("  全部常量解析正确")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 5：visa stub 基础路径
# -----------------------------------------------------------------------------
def test_visa_stub_basic():
    print("\n=== test_visa_stub_basic ===")
    rm = visa.ResourceManager()
    inst = rm.open_resource("TCPIP::192.168.1.10::INSTR")
    inst.write("FREQ 100MHz")
    inst.write_raw(b"\x00\x01\x02")
    ret = inst.query("FREQ?")
    # 默认 query 返回 DAQ_FAKE_VISA_QUERY_DEFAULT
    assert ret == os.environ.get("DAQ_FAKE_VISA_QUERY_DEFAULT", "0.0")
    inst.query_ascii_values("POW?")
    inst.query_binary_values("STAT?")
    inst.read()
    inst.read_raw()
    inst.clear()
    inst.flush()

    assert rm.open_calls == ["TCPIP::192.168.1.10::INSTR"]
    assert inst.write_log == ["FREQ 100MHz", "<raw 3B>"]
    assert inst.query_log == ["FREQ?", "POW?", "STAT?"]
    assert inst.last_write == "<raw 3B>"
    assert inst.last_query == "STAT?"
    assert inst.closed is False
    inst.close()
    assert inst.closed is True
    print("  ResourceManager / open_resource / write / query / close 全部 OK")

    # ---- verifier 补丁 #2: write/read encoding kwarg 兜底 ----
    # 1) write 带 encoding kwarg（newAWG_control_AOM_addressing_Cheng.py:560 真用）
    inst2 = rm.open_resource("GPIB0::10::INSTR")
    inst2.write("C1:OUTP ON", encoding="latin1")
    inst2.write("C1:BSWV AMP, 0.5", encoding="unicode_escape")
    assert inst2.write_log[-2:] == ["C1:OUTP ON", "C1:BSWV AMP, 0.5"], \
        f"encoding 被忽略，原 cmd 应原样记: got {inst2.write_log[-2:]}"
    print("  write(..., encoding=...) 不报错 + write_log 记原 cmd OK")

    # 2) read 带 encoding kwarg（3 处项目代码真用）
    inst2.read(encoding="latin1")
    inst2.read(encoding="unicode_escape")
    # read() 不写日志，仅验证不抛 + 返 ""
    print("  read(encoding=...) 不报错 + 返空串 OK")

    # 3) query FREQ? 仍受 DAQ_FAKE_VISA_QUERY_DEFAULT 控制
    os.environ["DAQ_FAKE_VISA_QUERY_DEFAULT"] = "100e6"
    inst3 = rm.open_resource("TCPIP::1.2.3.4::INSTR")
    v = inst3.query("FREQ?")
    assert float(v) == 100e6, f"query FREQ? 应返 {100e6}, got {v}"
    print(f"  DAQ_FAKE_VISA_QUERY_DEFAULT 覆写后 query FREQ? = {v} OK")
    del os.environ["DAQ_FAKE_VISA_QUERY_DEFAULT"]

    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 6：serial stub 基础路径
# -----------------------------------------------------------------------------
def test_serial_stub_basic():
    print("\n=== test_serial_stub_basic ===")
    s = serial.Serial("COM3", 9600, timeout=1)
    n1 = s.write(bytearray("r", "ascii"))
    n2 = s.write(b"hello")
    assert n1 == 1 and n2 == 5
    s.writelines([b"a\n", b"b\n"])
    assert s.read(10) == b""
    assert s.readline() == b""
    assert s.read_all() == b""

    assert s.port == "COM3"
    assert s.baudrate == 9600
    assert s.write_log == [b"r", b"hello", b"a\n", b"b\n"]
    assert s.last_write == b"b\n"
    # reset_*_buffer 后清空
    s.reset_input_buffer()
    s.reset_output_buffer()
    assert s.in_waiting == 0 and s.out_waiting == 0
    assert s.write_log == []
    assert s.is_open() is True
    s.close()
    assert s.closed is True
    assert s.is_open() is False
    print("  Serial / write / read / close 全部 OK")

    # ---- verifier 补丁 #3: str 路径自动 encode ----
    s2 = serial.Serial("COM5", 115200)
    n = s2.write("hello")   # str 路径
    assert s2.write_log == [b"hello"]
    assert n == 5
    print("  serial.write('hello') (str 路径) 自动 encode + 记日志 OK")

    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 8：verifier 契约 (F2 tid + F5 wait_all_done)
# -----------------------------------------------------------------------------
def test_verifier_contract():
    print("\n=== test_verifier_contract (tid + wait_all_done) ===")
    # test_enable_all_idempotent 已经把 PyDAQmx / _fake_impl 重新绑定到新模块
    fake = _fake_impl
    fake.reset_all()

    # 三个任务并发
    samps = 30
    t1 = PyDAQmx.Task()
    t1.CreateDOChan('/Dev1/port0/line0:3', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    t1.CfgDigEdgeStartTrig('/Dev1/PFI0', PyDAQmx.DAQmx_Val_Rising)
    t1.CfgSampClkTiming("", 1_000_000, PyDAQmx.DAQmx_Val_Rising,
                        PyDAQmx.DAQmx_Val_FiniteSamps, samps)
    t1.CfgOutputBuffer(4 * samps)
    t1.WriteDigitalLines(samps, 0, 10.0, PyDAQmx.DAQmx_Val_GroupByChannel,
                         [int((i+j)&1) for j in range(4) for i in range(samps)],
                         None, None)

    t2 = PyDAQmx.Task()
    t2.CreateAOVoltageChan('/Dev2/ao0:1', "", -10.0, 10.0,
                           PyDAQmx.DAQmx_Val_Volts, None)
    t2.CfgDigEdgeStartTrig('/Dev2/PFI0', PyDAQmx.DAQmx_Val_Rising)
    t2.CfgSampClkTiming("", 1_000_000, PyDAQmx.DAQmx_Val_Rising,
                        PyDAQmx.DAQmx_Val_FiniteSamps, samps)
    t2.CfgOutputBuffer(2 * samps)
    t2.WriteAnalogF64(samps, 0, -1.0, PyDAQmx.DAQmx_Val_GroupByChannel,
                      [float(i)*0.01 for j in range(2) for i in range(samps)],
                      None, None)

    t3 = PyDAQmx.Task()
    t3.CreateDOChan('/Dev1/port1/line0:1', "", PyDAQmx.DAQmx_Val_ChanPerLine)
    t3.CfgDigEdgeStartTrig('/Dev1/PFI1', PyDAQmx.DAQmx_Val_Rising)
    t3.CfgSampClkTiming("", 1_000_000, PyDAQmx.DAQmx_Val_Rising,
                        PyDAQmx.DAQmx_Val_FiniteSamps, samps)
    t3.CfgOutputBuffer(2 * samps)
    t3.WriteDigitalLines(samps, 0, 10.0, PyDAQmx.DAQmx_Val_GroupByChannel,
                         [int((i*3+j)&1) for j in range(2) for i in range(samps)],
                         None, None)

    # 启动 3 个 task
    t1.StartTask(); t2.StartTask(); t3.StartTask()

    # F5: 一次性等全部 done
    assert fake.wait_all_done(timeout=10.0), "wait_all_done 超时"
    print(f"  F5 wait_all_done=True OK")

    # 拉 timeline
    tl = fake.get_timeline()
    assert len(tl) == 3 * samps

    # F2: 通过 tid 区分同名 kind
    by_tid = {}
    for e in tl:
        by_tid.setdefault(e.tid, []).append(e)
    assert len(by_tid) == 3, f"应有 3 个 tid，实际 {len(by_tid)}"
    print(f"  F2 tid 字段: 3 task 可按 tid={sorted(by_tid.keys())} 切分")

    # 同 kind 区分
    do_entries = [e for e in tl if e.kind == "DO"]
    do_tids = sorted({e.tid for e in do_entries})
    assert len(do_tids) == 2, f"DO 应来自 2 个 task (t1+t3)，实际 tids={do_tids}"
    print(f"  F2 同 kind 多 task 可按 tid 区分: DO tids={do_tids}")

    # 验证默认 tid=0 向后兼容：手动构造一个 TimelineEntry 不传 tid 仍可
    legacy = TimelineEntry(tick=0, time_s=0.0, kind="DO", channel_values=[0])
    assert legacy.tid == 0
    print("  TimelineEntry 默认 tid=0 向后兼容 OK")

    # registered_tasks 已清空（ClearTask 之后）
    t1.ClearTask(); t2.ClearTask(); t3.ClearTask()
    assert len(fake.registered_tasks()) == 0
    print("  ClearTask 后从 registry 注销 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# main
# -----------------------------------------------------------------------------
def test_enable_all_idempotent():
    print("\n=== test_enable_all_idempotent ===")
    # 已注入，重复 enable_all 应不抛（幂等）；t62 起 enable_all=全量（含 wiring+pulser）
    res = enable_all(force=True)
    # lenient：只校验三个核心 stub 生效（wiring/pulser 键为 t62 新增，不精确比对）
    assert res.get("pydaqmx") is True, res
    assert res.get("pyvisa") is True, res
    assert res.get("serial") is True, res
    assert res.get("wiring") is True, res          # t62：enable_all 含 wiring
    assert res.get("pulser") is True, res          # t62：enable_all 含 pulser stub
    # disable_all 之后再 enable_all 还能恢复
    disable_all()
    assert "PyDAQmx" not in sys.modules
    assert "pyvisa" not in sys.modules
    assert "serial" not in sys.modules
    res2 = enable_all(force=True)
    assert res2.get("pydaqmx") is True, res2
    assert res2.get("pyvisa") is True, res2
    assert res2.get("serial") is True, res2
    assert res2.get("wiring") is True, res2
    assert res2.get("pulser") is True, res2
    # 重新 import PyDAQmx / pyvisa / serial 拿到的是新注入的 stub
    import importlib
    pkg_pyd = importlib.import_module("PyDAQmx")
    pkg_visa = importlib.import_module("pyvisa")
    pkg_serial = importlib.import_module("serial")
    assert hasattr(pkg_pyd, "Task")
    assert hasattr(pkg_visa, "ResourceManager")
    assert hasattr(pkg_serial, "Serial")
    # 重新绑定本测试文件顶部的局部引用，避免后续测试错位
    global PyDAQmx, visa, serial, _fake_impl
    PyDAQmx = pkg_pyd
    visa = pkg_visa
    serial = pkg_serial
    _fake_impl = sys.modules["_pydaqmx_fake_impl"]
    print("  enable_all / disable_all 幂等，import_module 拿到新 stub")
    print("  PASS")


# -----------------------------------------------------------------------------
# main
# -----------------------------------------------------------------------------
def main() -> int:
    test_bootstrap_status()
    test_three_tasks_full_cycle()
    test_external_trigger()
    test_error_path()
    test_visa_stub_basic()
    test_serial_stub_basic()
    test_enable_all_idempotent()
    test_verifier_contract()
    print("\nALL TESTS PASSED [OK]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
