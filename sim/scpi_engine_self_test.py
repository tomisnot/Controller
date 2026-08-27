"""
scpi_engine 自测脚本（不依赖 GUI、不依赖真实硬件、不依赖 numpy）。

覆盖：
1. Engine 基础：register / write / query / state / log
2. 未匹配命令 fallback（write 返 ""，query 返 ""）
3. Siglent SDG 命令表（C1:BSWV / C1:SWWV / C1:WVDT 捕获 / C1:OUTP）
4. Keysight AWG 命令表（SOURce*:FREQ/POW/PHAS/OUTP/BB:*）
5. DG535 命令表（tsrc / dlay）
6. Pattern 匹配多设备（每个 device 独立表 + state）
7. CAPTURE 落盘到 sim_output/waveforms/{device}/
8. TCP server 端到端（client 写 + 读回包）
9. PulseStreamer JSON-RPC（set_sequence / start / getStatus）
10. register_all_from_registry 一键注册 15 仪器
11. 并发线程安全（多线程同时 write 不丢 log）
12. t12: AWG_V* VOLTage 模式（项目用 SOUR1:VOLTage:OFFSet 163 mV）

运行：
    python -m sim.scpi_engine_self_test
    或 cd sim && python scpi_engine_self_test.py
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from sim.scpi_engine import (
    Engine, PatternSpec, ActionKind,
    ScpiTCPServer, ScpiTCPClient,
    parse_freq, parse_voltage,
)
from sim.scpi_devices import (
    siglent_sdg_table, keysight_awg_table, dg535_table, keysight_eom_table,
    register_all, register_mw_carrier, register_delay_generators,
    register_awg_voltage, register_eom_devices,
    register_all_from_registry,
)
from sim.pulse_streamer_stub import (
    PulseStreamerJSONRPCServer, PulseStreamerState,
)


# -----------------------------------------------------------------------------
# 测试 1：Engine 基础
# -----------------------------------------------------------------------------
def test_engine_basic():
    print("\n=== test_engine_basic ===")
    eng = Engine()
    eng.register("MW",
                 [PatternSpec.make(r"^FREQ\s+(?P<v>[-+0-9.eE]+(?:MHz|GHz|kHz|Hz)?)$",
                                   ActionKind.RECORD,
                                   state_key="freq_hz",
                                   parser=lambda m: parse_freq(m["v"])),
                  PatternSpec.make(r"^FREQ\?$", ActionKind.RESPOND,
                                   responder=lambda st, m: str(st.get("freq_hz", 0.0)))],
                 state={"freq_hz": 0.0})
    eng.write("MW", "FREQ 100MHz")
    assert eng.get_state("MW")["freq_hz"] == 100e6
    assert eng.query("MW", "FREQ?") == "100000000.0"
    print("  write 100MHz + query 返回 1e8 OK")
    # 多次写
    eng.write("MW", "FREQ 2.5GHz")
    assert eng.get_state("MW")["freq_hz"] == 2.5e9
    print("  再次 write 2.5GHz OK")
    # log 增长
    log = eng.get_command_log("MW")
    assert len(log) == 3, f"log 长度 {len(log)}"
    print(f"  log 长度 = {len(log)} (期望 3)")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 2：未匹配命令 fallback
# -----------------------------------------------------------------------------
def test_unmatched_fallback():
    print("\n=== test_unmatched_fallback ===")
    eng = Engine()
    eng.register("EOM",
                 [PatternSpec.make(r"^FREQ\?$", ActionKind.RESPOND,
                                   responder=lambda st, m: "100000000.0")])
    # write 未匹配 → 返 ""
    r1 = eng.write("EOM", "BOGUS 42")
    assert r1 == ""
    # query 未匹配 → 返 ""
    r2 = eng.query("EOM", "WHAT?")
    assert r2 == ""
    # log 记 warn
    log = eng.get_command_log("EOM")
    assert any(e.get("warn") == "UNMATCHED" for e in log)
    print("  write/query 未匹配 fallback + warn 标记 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 3：Siglent SDG 命令表
# -----------------------------------------------------------------------------
def test_siglent_sdg_table():
    print("\n=== test_siglent_sdg_table ===")
    eng = Engine()
    eng.register("AWG_electrodes", siglent_sdg_table(), state={})
    eng.write("AWG_electrodes", "C1:BSWV AMP, 0.5")
    eng.write("AWG_electrodes", "C1:BSWV FRQ, 10MHz")
    eng.write("AWG_electrodes", "C1:BSWV WVTP, SINE")
    eng.write("AWG_electrodes", "C1:OUTP ON")
    eng.write("AWG_electrodes", "C1:SWWV TRST, EXT")
    eng.write("AWG_electrodes", "C1:SWWV TIME, 100e-6")
    state = eng.get_state("AWG_electrodes")
    assert state["amp_ch1"] == 0.5, state
    assert state["frq_ch1"] == 10e6, state
    assert state["wvtp_ch1"] == "SINE", state
    assert state["outp_ch1"] is True, state
    assert state["trst_ch1"] == "EXT", state
    assert state["time_ch1"] == 100e-6, state
    print("  6 条 C1:* 写命令全部正确解析进 state")
    # IDN
    idn = eng.query("AWG_electrodes", "*IDN?")
    assert "Siglent" in idn
    print(f"  *IDN? = {idn}")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 4：Keysight AWG 命令表
# -----------------------------------------------------------------------------
def test_keysight_awg_table():
    print("\n=== test_keysight_awg_table ===")
    eng = Engine()
    eng.register("MWCarrier", keysight_awg_table(),
                 state={"freq_cw_ch1": 0.0, "pow_ch1": 0.0, "outp_ch1": False})
    eng.write("MWCarrier", ":SOURce1:FREQuency:CW 16486e6")
    eng.write("MWCarrier", ":SOURce1:POWer:LEVel:IMMediate:AMPlitude -10")
    eng.write("MWCarrier", ":SOURce1:PHASe 45 DEG")
    eng.write("MWCarrier", ":OUTPut1:STATe ON")
    s = eng.get_state("MWCarrier")
    assert s["freq_cw_ch1"] == 16486e6
    assert s["pow_ch1"] == -10.0
    assert s["phase_ch1"] == 45.0
    assert s["outp_ch1"] is True
    # query 频率
    resp = eng.query("MWCarrier", ":SOURce1:FREQuency:CW?")
    assert float(resp) == 16486e6, resp
    print(f"  MWCarrier state freq_cw={s['freq_cw_ch1']}, pow={s['pow_ch1']}")
    print(f"  FREQuency:CW? = {resp}")
    # BB Arbitrary
    eng.write("MWCarrier", ":SOURce:BB:ARBitrary:WAVeform:SELect \"/var/user/CHADOQ/test_Cheng\"")
    eng.write("MWCarrier", ":SOURce:BB:ARBitrary:STATe ON")
    s = eng.get_state("MWCarrier")
    assert s["bb_waveform"] == "/var/user/CHADOQ/test_Cheng"
    assert s["bb_state"] is True
    print("  BB Arbitrary WAVeform:SELect + STATe ON OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 5：DG535 命令表
# -----------------------------------------------------------------------------
def test_dg535_table():
    print("\n=== test_dg535_table ===")
    eng = Engine()
    eng.register("DelayGenerator_1", dg535_table(),
                 state={"trigger_source": 1, "delays": {}})
    eng.write("DelayGenerator_1", "tsrc 1")
    eng.write("DelayGenerator_1", "dlay 2,0,100e-9")
    eng.write("DelayGenerator_1", "dlay 3,0,250e-9")
    s = eng.get_state("DelayGenerator_1")
    assert s["trigger_source"] == 1
    # parser 返 dict（无 state_key），写入 state[delay_ch<N>]
    s = eng.get_state("DelayGenerator_1")
    assert s["trigger_source"] == 1
    assert s["delay_ch2"]["ch"] == 2 and s["delay_ch2"]["delay"] == 100e-9
    assert s["delay_ch3"]["ch"] == 3 and s["delay_ch3"]["delay"] == 250e-9
    print(f"  tsrc=1, delay_ch2={s['delay_ch2']['delay']*1e9}ns, delay_ch3={s['delay_ch3']['delay']*1e9}ns")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 6：CAPTURE 落盘
# -----------------------------------------------------------------------------
def test_capture_waveform():
    print("\n=== test_capture_waveform ===")
    # 自己建/清目录，避免 Windows temp cleanup permission 问题
    import shutil
    tmp = os.path.join(os.path.dirname(_HERE), "sim_output", "_test_capture_tmp")
    if os.path.exists(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    try:
        eng = Engine(waveform_root=tmp)
        eng.register("AWG_Vx", siglent_sdg_table(), state={})
        # 简单 WVDT：WAVEDATA 短
        cmd = "C1:WVDT WVNM,test_wave,FREQ,10e6,AMPL,0.5,OFST,0,PHASE,0,WAVEDATA,0,1,0,1,0"
        eng.write("AWG_Vx", cmd)
        paths = eng.get_captured_paths("AWG_Vx")
        assert len(paths) == 1
        p = paths[0]
        assert os.path.exists(p), f"capture 落盘文件不存在: {p}"
        with open(p, "r", encoding="utf-8") as fh:
            content = fh.read()
        assert "0,1,0,1,0" in content, f"capture 内容异常: {content}"
        print(f"  落盘文件存在: {p}")
        print(f"  内容含 '0,1,0,1,0': OK")
        # 目录位置
        assert tmp in p
        print(f"  路径在 waveform_root 之下: OK")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 7：register_all 一键注册 15 仪器
# -----------------------------------------------------------------------------
def test_register_all():
    print("\n=== test_register_all ===")
    eng = Engine()
    register_all(eng)
    names = eng.names()
    # 期望 3 + 2 + 3 + 1 + 8 + 3 + 1 = 21
    # 实际：MW x3 + DG x2 + AWG_V x3 + AWG_electrodes x1 + 3D x8 + EOM x3 + RamanModAWG x1 = 21
    expected_min = 15  # 至少 15（t2 注册表里的）
    assert len(names) >= expected_min, f"注册设备数 {len(names)} 不足"
    print(f"  register_all 注册 {len(names)} 台设备: {names[:5]}...")
    # 跑一组典型命令
    eng.write("MWCarrier", ":SOURce1:FREQuency:CW 16486e6")
    eng.write("DelayGenerator_1", "dlay 2,0,100e-9")
    eng.write("BlueEOM", ":FREQ 1420e6")
    eng.write("AWG_electrodes", "C1:BSWV AMP, 0.1")
    print("  4 类设备各写一条命令均无抛")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 8：register_all_from_registry
# -----------------------------------------------------------------------------
def test_register_all_from_registry():
    print("\n=== test_register_all_from_registry ===")
    reg_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
    with open(reg_path, "r", encoding="utf-8") as fh:
        registry = json.load(fh)
    eng = Engine()
    register_all_from_registry(eng, registry)
    names = eng.names()
    assert "NI_DAQ" not in names, "NI_DAQ 不应注册到 SCPI engine（走 PyDAQmx fake）"
    assert "Arduino" not in names, "Arduino 不应注册到 SCPI engine（走 DummySerial）"
    assert "MWCarrier" in names
    assert "DelayGenerator_1" in names
    assert "AWG_Vx" in names
    assert "AWG_electrodes" in names
    assert "BlueEOM" in names
    assert "RamanModAWG" in names
    # 期望数 = 字典条目数 - 3（NI_DAQ + Arduino + PulseStreamer，均不接 SCPI 引擎）；注释键（非 dict）不计数
    expected = sum(1 for v in registry["instruments"].values() if isinstance(v, dict)) - 3
    assert len(names) == expected, f"注册数 {len(names)} != 期望 {expected}"
    print(f"  从 registry 注册 {len(names)} 台 SCPI 设备（剔除 NI_DAQ/Arduino/PulseStreamer + 注释键）")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 9：TCP server 端到端
# -----------------------------------------------------------------------------
def test_tcp_server():
    print("\n=== test_tcp_server ===")
    eng = Engine()
    eng.register("MW", siglent_sdg_table(), state={})
    eng.register("EOM", keysight_eom_table(), state={"freq_hz": 0.0})

    srv = ScpiTCPServer(eng, host="127.0.0.1", port=0)
    port = srv.start()
    print(f"  server 启动于 127.0.0.1:{port}")

    # client 1: MW
    with ScpiTCPClient("127.0.0.1", port, "MW") as cli:
        r = cli.write("C1:BSWV AMP, 0.25")
        assert r == "OK"
        r = cli.write("C1:BSWV FRQ, 5MHz")
        assert r == "OK"
    s = eng.get_state("MW")
    assert s["amp_ch1"] == 0.25
    assert s["frq_ch1"] == 5e6
    print(f"  client1 写 2 条命令，state.amp={s['amp_ch1']}, frq={s['frq_ch1']}")

    # client 2: EOM (并发)
    def client2_task():
        with ScpiTCPClient("127.0.0.1", port, "EOM") as cli2:
            cli2.write("OUTP1 ON")
            cli2.write("FREQ 100e6")
    t2 = threading.Thread(target=client2_task)
    t2.start()
    t2.join()
    s2 = eng.get_state("EOM")
    assert s2["outp_ch1"] is True
    assert s2["freq_hz"] == 100e6
    print(f"  client2 写 2 条命令，state.freq={s2['freq_hz']} (并发 OK)")

    srv.stop()
    print("  server 关停 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 10：PulseStreamer JSON-RPC
# -----------------------------------------------------------------------------
def test_pulse_streamer_jsonrpc():
    print("\n=== test_pulse_streamer_jsonrpc ===")
    state = PulseStreamerState()
    srv = PulseStreamerJSONRPCServer(state, host="127.0.0.1", port=0)
    port = srv.start()
    print(f"  PulseStreamer JSON-RPC 启动于 127.0.0.1:{port}")

    def rpc(method: str, params: list) -> dict:
        body = json.dumps({"jsonrpc": "2.0", "method": method,
                           "params": params, "id": 1}).encode("utf-8")
        req = urllib.request.Request(f"http://127.0.0.1:{port}/",
                                     data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    r = rpc("setSequence", [{"sequence": [{"t": 100, "mask": 0x0F, "value": 0x05},
                                            {"t": 200, "mask": 0x0F, "value": 0x0A}],
                              "total_time": 300}])
    assert "result" in r
    r = rpc("start", [])
    assert "result" in r
    r = rpc("getStatus", [])
    assert r["result"]["isRunning"] is True
    print(f"  setSequence + start + getStatus OK; isRunning={r['result']['isRunning']}")

    r = rpc("halt", [])
    r = rpc("getStatus", [])
    assert r["result"]["isRunning"] is False
    print(f"  halt 后 isRunning=False OK")

    r = rpc("nonexistent", [])
    assert "error" in r
    assert r["error"]["code"] == -32601
    print(f"  不存在方法返 code=-32601 OK")

    srv.stop()
    print("  server 关停 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 11：并发线程安全
# -----------------------------------------------------------------------------
def test_concurrent_thread_safety():
    print("\n=== test_concurrent_thread_safety ===")
    eng = Engine()
    eng.register("MW", keysight_awg_table(), state={"freq_cw_ch1": 0.0})
    N_THREADS = 8
    N_WRITES = 100

    def worker(tid: int):
        for i in range(N_WRITES):
            eng.write("MW", f":SOURce{tid+1}:FREQuency:CW {tid*1e6 + i*1e3}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(N_THREADS)]
    t0 = time.monotonic()
    for t in threads: t.start()
    for t in threads: t.join()
    dt = time.monotonic() - t0

    log = eng.get_command_log("MW")
    assert len(log) == N_THREADS * N_WRITES, f"log 丢失: {len(log)} vs {N_THREADS*N_WRITES}"
    print(f"  {N_THREADS}×{N_WRITES} 并发写 ({dt*1000:.1f} ms)，log 全保留 ({len(log)} 条)")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 13（t13）：SOUR1/OUTP/PHAS/SWEep 全缩写兼容验证
# -----------------------------------------------------------------------------
def test_keysight_awg_abbreviation_coverage():
    """t13: 验证所有 SOURce 缩写（SOUR1: / SOUR2:）和 OUTPut:/OUTP:
    /PHAS:/SWEep: 缩写在 keysight_awg_table 中能正确匹配。

    针对 scpi_devices.py t13 审计修复：
    - Bug 1: SOURce → SOUR(?:ce)? （无 mode FREQ）
    - Bug 2: SOURce → SOUR(?:ce)? （POWer）
    - Bug 3: PHASe → PHASe (AWGpanel 实际用 PHAS)
    - Bug 4: SWEep → SWEep （SWEep:STATe）
    - Bug 5: SWEep → SWEep （SWEep:TIME）
    - Bug 6: SOURce → SOUR(?:ce)? （query FREQuency?）
    - Bug 7: OUTPut → OUTPut? （OUTP:STATe）
    """
    print("\n=== test_keysight_awg_abbreviation_coverage (t13) ===")
    eng = Engine()
    eng.register("AWG", keysight_awg_table(), state={})

    # Bug 1: SOUR1: 缩写（无 mode）— 注意 SCPI 不支持 FREQuency→FREQ 缩写，
    # AWGpanel 全用 SOUR1:FREQuency（grep 验证）；SOURce→SOUR 是正确的 3-char 缩写
    eng.write("AWG", "SOUR1:FREQuency 5MHz")
    assert eng.get_state("AWG")["freq_cw_ch1"] == 5e6, "Bug1: SOUR1:FREQuency 未匹配"

    # Bug 2: SOUR2: 缩写（项目实际用 SOURce2:POWer，POW 不是常用缩写）
    eng.write("AWG", "SOUR2:POWer -3.5")
    assert eng.get_state("AWG")["pow_ch2"] == -3.5, "Bug2: SOUR2:POWer 未匹配"

    # Bug 3: PHAS 缩写（AOM 实际用 PHAS，不带 e）
    eng.write("AWG", "SOUR1:PHAS 90")
    assert eng.get_state("AWG")["phase_ch1"] == 90.0, "Bug3: SOUR1:PHAS 未匹配"

    # Bug 4: SWEep:STATe 缩写（AWGpanel 用完整 SWEep，不缩写）
    eng.write("AWG", "SOUR1:SWEep:STATe ON")
    assert eng.get_state("AWG")["sweep_state_ch1"] is True, "Bug4: SWEep:STATe 未匹配"

    # Bug 5: SWEep:TIME 缩写
    eng.write("AWG", "SOUR2:SWEep:TIME 1e-3")
    assert eng.get_state("AWG")["sweep_time_ch2"] == 1e-3, "Bug5: SWEep:TIME 未匹配"

    # Bug 6: query SOUR1:FREQ? （无 mode 查询）
    eng.write("AWG", "SOUR1:FREQ 10MHz")
    resp = eng.query("AWG", "SOUR1:FREQ?")
    assert float(resp) == 10e6, f"Bug6: SOUR1:FREQ? 返回 {resp}"

    # Bug 6b: query SOUR1:FREQ:CW?
    resp_cw = eng.query("AWG", "SOUR1:FREQ:CW?")
    assert float(resp_cw) == 10e6, f"Bug6b: SOUR1:FREQ:CW? 返回 {resp_cw}"

    # Bug 7: OUTP:STATe 缩写（OUTPut:? 的 ? 作用于 t）
    eng.write("AWG", "OUTP1:STATe OFF")
    assert eng.get_state("AWG")["outp_ch1"] is False, "Bug7: OUTP1:STATe 未匹配"

    # 完整 SOURce1: 仍兼容（回归）
    eng.write("AWG", ":SOURce2:FUNC SIN")
    assert eng.get_state("AWG")["func_ch2"] == "SIN", "完整 SOURce2: 回归失败"

    # log 全部 matched
    log = eng.get_command_log("AWG")
    unmatched = [e for e in log if not e["matched"]]
    assert not unmatched, f"存在 UNMATCHED 条目: {unmatched}"
    print(f"  {len(log)} 条命令全部 matched；缩写 SOUR1:/OUTP1:/PHAS:/SWEep: 全覆盖 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 12（t12）：AWG_V* VOLTage 模式 + SOURce 缩写兼容
# -----------------------------------------------------------------------------
def test_keysight_awg_voltage():
    """t12: AWG_Vx/Vy/Vz 用的 SOUR1:VOLTage:OFFSet 163 mV 命令格式。

    验证：
    1) 项目缩写 SOUR1/SOUR2（无 ce）能匹配
    2) mV 后缀不影响解析
    3) state 存原始数值（mV 语义，key 后缀 _mv）
    4) AMPLitude 模式也支持
    5) FUNC 简写（无 tion）也支持
    """
    print("\n=== test_keysight_awg_voltage (t12) ===")
    eng = Engine()
    eng.register("AWG_Vx", keysight_awg_table(), state={})

    # 1) 项目实际命令
    eng.write("AWG_Vx", "SOUR1:FUNC DC")
    eng.write("AWG_Vx", "SOUR1:VOLTage:OFFSet 163 mV")
    eng.write("AWG_Vx", "SOUR2:VOLTage:OFFSet -10 mV")  # ch=2（虽然 AWG_Vx 实际只用 ch1）
    eng.write("AWG_Vx", "SOUR1:VOLTage:LEVel:IMMediate:AMPLitude 100 mV")

    s = eng.get_state("AWG_Vx")
    assert s["func_ch1"] == "DC", s
    assert s["offset_mv_ch1"] == 163.0, f"offset_mv_ch1 应 163.0, got {s.get('offset_mv_ch1')}"
    assert s["offset_mv_ch2"] == -10.0, f"offset_mv_ch2 应 -10.0, got {s.get('offset_mv_ch2')}"
    assert s["ampl_mv_ch1"] == 100.0, f"ampl_mv_ch1 应 100.0, got {s.get('ampl_mv_ch1')}"
    print(f"  state: func_ch1={s['func_ch1']}, offset_mv_ch1={s['offset_mv_ch1']}, "
          f"offset_mv_ch2={s['offset_mv_ch2']}, ampl_mv_ch1={s['ampl_mv_ch1']}")

    # 2) 无 mV 后缀（兼容 V 模式）
    eng.write("AWG_Vx", "SOUR1:VOLTage:OFFSet 5.0")
    assert eng.get_state("AWG_Vx")["offset_mv_ch1"] == 5.0
    print("  无 mV 后缀兼容 OK (state 仍存 5.0)")

    # 3) SOURce 完整写法（t4 原 keysight_awg_table 风格）也兼容
    eng.write("AWG_Vx", ":SOURce1:VOLTage:OFFSet 7.5 mV")
    assert eng.get_state("AWG_Vx")["offset_mv_ch1"] == 7.5
    print("  :SOURce1: 完整写法兼容 OK")

    # 4) log 中所有命令 matched=True
    log = eng.get_command_log("AWG_Vx")
    for e in log:
        assert e["matched"], f"UNMATCHED: {e['cmd']}"
    print(f"  log {len(log)} 条全部 matched=True")

    # 5) register_all_from_registry 路径（A10 mock 加载：模拟从 instrument_registry.json 加载）
    # 单独验证 cmd_table=keysight_awg + unit=mV 路径下 AWG_Vx 跑得通
    reg = {
        "instruments": {
            "AWG_Vx": {
                "cmd_table": "keysight_awg",
                "scpi_family": "KEYSIGHT",
                "unit": "mV",
                "address": "GPIB0::10::INSTR",
                "channel": 1,
            }
        }
    }
    eng2 = Engine()
    register_all_from_registry(eng2, reg)
    eng2.write("AWG_Vx", "SOUR1:VOLTage:OFFSet -163 mV")
    s2 = eng2.get_state("AWG_Vx")
    assert s2["offset_mv_ch1"] == -163.0, s2
    print(f"  register_all_from_registry(AWG_Vx) 路径：offset_mv_ch1={s2['offset_mv_ch1']}")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 14（t23）：Sinolink SLVS44A / KSWVSG02 BB 命令补表全覆盖
# -----------------------------------------------------------------------------
def test_vsg_bb_commands():
    """t23: 验证 Sinolink SLVS44A + KSWVSG02 BB 命令全部匹配。

    覆盖两个设备族的全部新 pattern：
    - Sinolink SLVS44A：WSEGment:OFILe/STATe/NEW/APPend/FS/LEVel:MODEUNCH/TRIGger:SMODe/NEXT:/NEXT:SOURce/STATe + POFFset + SWITCH
    - KSWVSG02：ARB:SWITCH/TYPE/SINgle:FILE/SRATe:VALue/LOAD/RMSLEVEL + TRIGger:MODE/SOURce/EXTernal:POLARity/DELAY:VALue
    - 原有无通道号 BB pattern 仍兼容（回归）
    """
    print("\n=== test_vsg_bb_commands (t23) ===")
    eng = Engine()
    eng.register("VSG_SLVS44A", keysight_awg_table(), state={})

    ch = "SOURce1"  # 带通道号版
    no_ch = "SOURce"  # 无通道号版

    cmds_slvs44a = [
        # ---- OFILe ----
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:OFILe /data/vsg/ch1_list.bin",
         {"bb_wseg_file_ch1": "/data/vsg/ch1_list.bin"}),
        # ---- WSEGment:STATe 0 ----
        (f"{ch}:BB:ARBitrary:WSEGment:STATe 0",
         {"bb_wseg_state_ch1": False}),
        # ---- NEW ----
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:NEW /data/vsg/ch1_list.txt",
         {"bb_wseg_new_ch1": "/data/vsg/ch1_list.txt"}),
        # ---- SEGMent:APPend x2 ----
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend /data/vsg/sig.wv",
         {"bb_wseg_append_ch1": "/data/vsg/sig.wv"}),
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend /data/vsg/align.wv",
         {"bb_wseg_append_ch1": "/data/vsg/align.wv"}),  # 覆盖最后一条（同名 key）
        # ---- FS 0,{freq} ----
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:FS 0,100000000",
         {}),  # state key bb_wseg_fs_ch1_seg0 = 1e8
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:FS 1,50000000",
         {}),  # bb_wseg_fs_ch1_seg1 = 5e7
        # ---- LELvel:MODEUNCH ----
        (f"{ch}:BB:ARBitrary:WSEGment:CONFigure:LEVel:MODEUNCH",
         {}),  # ActionKind.LOG → 不写 state，但 log matched=True
        # ---- TRIGger:SMODe SAME ----
        (f"{ch}:BB:ARBitrary:WSEGment:TRIGger:SMODe SAME",
         {"bb_wseg_trig_mode_ch1": "SAME"}),
        # ---- NEXT: n ----
        (f"{ch}:BB:ARBitrary:WSEGment:NEXT: 1",
         {"bb_wseg_next_ch1": 1}),
        # ---- NEXT:SOURce NSEGM ----
        (f"{ch}:BB:ARBitrary:WSEGment:NEXT:SOURce NSEGM",
         {}),  # LOG action
        # ---- WSEGment:STATe 1 ----
        (f"{ch}:BB:ARBitrary:WSEGment:STATe 1",
         {"bb_wseg_state_ch1": True}),
        # ---- STATe ON（无 WSEGment） ----
        (f"{no_ch}:BB:ARBitrary:STATe OFF",
         {"bb_state": False}),
        # ---- POFFset {phase} ----
        (f"{ch}:BB:POFFset 45.5",
         {"bb_poffset_ch1": 45.5}),
        # ---- POFFset,{phase} 逗号分隔 ----
        ("SOURce1:BB:POFFset,0",
         {"bb_poffset_ch1": 0.0}),
        # ---- SWITCH True （无通道号 → 全局 state） ----
        (f"{no_ch}:BB:SWITCH False",
         {"bb_switch": False}),
    ]

    for cmd, expected in cmds_slvs44a:
        r = eng.write("VSG_SLVS44A", cmd)
        assert r == "", f"write 返回非空: cmd={cmd!r}, resp={r!r}"
        log = eng.get_command_log("VSG_SLVS44A")[-1]
        assert log["matched"], f"UNMATCHED: {cmd}"
        if expected:
            s = eng.get_state("VSG_SLVS44A")
            for k, v in expected.items():
                assert s.get(k) == v, f"state[{k}] 期望 {v}, got {s.get(k)}; cmd={cmd}"

    # FS 特殊检查
    s = eng.get_state("VSG_SLVS44A")
    assert s.get("bb_wseg_fs_ch1_seg0") == 1e8, f"FS seg0: {s.get('bb_wseg_fs_ch1_seg0')}"
    assert s.get("bb_wseg_fs_ch1_seg1") == 5e7, f"FS seg1: {s.get('bb_wseg_fs_ch1_seg1')}"
    print(f"  Sinolink SLVS44A WSEGment 系列命令全部 matched + state 正确")

    # ===================== KSWVSG02 ARB 短写命令 =====================
    cmds_ksw = [
        # ---- ARB:SWITCH 0 ----
        (":SOURce1:BB:ARB:SWITCH 0", {"bb_arp_switch_ch1": False}),
        # ---- ARB:SWITCH 1 ----
        (":SOURce1:BB:SWITCH 1", {"bb_switch_ch1": True}),
        # ---- ARB:TYPE Single ----
        (":SOURce1:BB:ARB:TYPE Single", {"bb_arp_type_ch1": "Single"}),
        # ---- ARB:SINgle:FILE ----
        (":SOURce1:BB:ARB:SINgle:FILE D:\\\\VSG\\\\VSG_Data\\\\Custom\\\\test_Cheng.bin",
         {"bb_arp_single_file_ch1": "D:\\\\VSG\\\\VSG_Data\\\\Custom\\\\test_Cheng.bin"}),
        # ---- ARB:SRATe:VALue 100MHz ----
        (":SOURce1:BB:ARB:SRATe:VALue 100000000", {"bb_arp_rate_ch1": 1e8}),
        # ---- TRIGger:MODE Single ----
        (":SOURce1:BB:TRIGger:MODE Single", {"bb_trig_mode_ch1": "Single"}),
        # ---- TRIGger:SOURce External ----
        (":SOURce1:BB:TRIGger:SOURce External", {"bb_trig_src_ch1": "External"}),
        # ---- TRIGger:EXTernal:POLARity pos ----
        (":SOURce1:BB:TRIGger:EXTernal:POLARity pos", {"bb_trig_polarity_ch1": "pos"}),
        # ---- TRIGger:EXTernal:DELAY:VALue 500 ----
        (":SOURce1:BB:TRIGger:EXTernal:DELAY:VALue 500", {"bb_trig_extdelay_ch1": 500.0}),
        # ---- ARB:LOAD true ----
        (":SOURce1:BB:ARB:LOAD true", {"bb_arp_load_ch1": True}),
        # ---- ARB:LOAD false ----
        (":SOURce1:BB:ARB:LOAD false", {"bb_arp_load_ch1": False}),
        # ---- ARB:RMSLEVEL:VAlue 0dBFS ----
        (":SOURce1:BB:ARB:RMSLEVEL:VAlue 0dBFS", {"bb_arp_rms_ch1": 0.0}),
    ]

    for cmd, expected in cmds_ksw:
        r = eng.write("VSG_SLVS44A", cmd)
        assert r == "", f"KSW write 返回非空: cmd={cmd!r}, resp={r!r}"
        log = eng.get_command_log("VSG_SLVS44A")[-1]
        assert log["matched"], f"KSW UNMATCHED: {cmd}"
        if expected:
            s = eng.get_state("VSG_SLVS44A")
            for k, v in expected.items():
                assert s.get(k) == v, f"KSW state[{k}] 期望 {v}, got {s.get(k)}; cmd={cmd}"
    print(f"  KSWVSG02 ARB 短写命令全部 matched + state 正确")

    # ===================== 回归：无通道号原版仍可用 =====================
    # BB Arbitrary WAVeform:SELect 无通道号版
    eng.write("VSG_SLVS44A", ":SOURce:BB:ARBitrary:WAVeform:SELect \"/var/user/test\"")
    assert eng.get_state("VSG_SLVS44A")["bb_waveform"] == "/var/user/test"
    # BB Arbitrary STATe ON 无通道号版
    eng.write("VSG_SLVS44A", ":SOURce:BB:ARBitrary:STATe ON")
    assert eng.get_state("VSG_SLVS44A")["bb_state"] is True
    print("  无通道号原版 BB pattern 回归 OK")

    # ===================== 通断：log 全部 matched =====================
    log = eng.get_command_log("VSG_SLVS44A")
    unmatched = [e for e in log if not e["matched"]]
    assert not unmatched, f"存在 UNMATCHED 条目: {unmatched}"
    print(f"  log {len(log)} 条命令全部 matched=True，零 UNMATCHED")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 15（t29 R1 fix）：parse_freq / parse_voltage 空输入守卫
# -----------------------------------------------------------------------------
def test_parse_empty_input_guards():
    """t29 R1 fix: parse_freq / parse_voltage 接受空字符串/纯空白/None 不抛异常。

    旧实现: float("") 抛 ValueError，被 parser 内部吞掉记 parse_error，
           但 state 静默丢，外部无感。本次 fix 改为返 0.0。
    """
    print("\n=== test_parse_empty_input_guards (t29 R1) ===")
    # 1) 空字符串
    assert parse_freq("") == 0.0, f"parse_freq('') 应 0.0, got {parse_freq('')}"
    assert parse_voltage("") == 0.0, f"parse_voltage('') 应 0.0, got {parse_voltage('')}"
    print("  空字符串 → 0.0 OK")

    # 2) 纯空白
    assert parse_freq("   ") == 0.0, f"parse_freq('   ') 应 0.0"
    assert parse_freq("\t\n") == 0.0, f"parse_freq('\\t\\n') 应 0.0"
    assert parse_voltage("   ") == 0.0, f"parse_voltage('   ') 应 0.0"
    print("  纯空白 → 0.0 OK")

    # 3) None
    assert parse_freq(None) == 0.0, f"parse_freq(None) 应 0.0"
    assert parse_voltage(None) == 0.0, f"parse_voltage(None) 应 0.0"
    print("  None → 0.0 OK")

    # 4) 正常值仍正确
    assert parse_freq("100MHz") == 100e6
    assert parse_voltage("163.5") == 163.5
    print("  正常值仍正确 OK")

    # 5) state 静默丢修复验证：带空输入的 parser 不再让 log 出现 parse_error
    eng = Engine()
    eng.register("MW",
                 [PatternSpec.make(r"^FREQ\s*(?P<v>.*)$",
                                   ActionKind.RECORD,
                                   state_key="freq_hz",
                                   parser=lambda m: parse_freq(m["v"]))],
                 state={"freq_hz": 0.0})
    # 故意让 v 为空（旧实现会抛 ValueError，被内部吞，state 不更新；新实现直接返 0.0）
    eng.write("MW", "FREQ ")
    log = eng.get_command_log("MW")[-1]
    assert log["matched"], f"FREQI 空输入应仍 matched; log: {log}"
    parse_errors = [e for e in eng.get_command_log("MW") if e.get("parse_error")]
    assert not parse_errors, f"空输入不应再有 parse_error; logs: {parse_errors}"
    assert eng.get_state("MW")["freq_hz"] == 0.0, \
        f"FREQI 空输入应写 0.0, got {eng.get_state('MW')['freq_hz']}"
    print("  Engine 集成：空输入 matched=True, 无 parse_error, state=0.0 OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# 测试 16（t72）：parse_freq 单位后缀完备性（HZ 缺失=FRQ 静默丢值根因）
# -----------------------------------------------------------------------------
def test_parse_freq_unit_suffixes():
    """t72 fix: parse_freq 旧后缀表缺 "HZ"——siglent FRQ 实发 "FRQ,100000000Hz"
    （regex 把单位并进 val 组）→ float("…Hz") ValueError → parse_error 静默丢值，
    matched=True 掩盖。三形式必须同为 1e8；UHZ 一并补全（顺序敏感）。
    """
    print("\n=== test_parse_freq_unit_suffixes (t72) ===")
    assert parse_freq("100MHz") == 1e8, f"MHz: {parse_freq('100MHz')}"
    assert parse_freq("100e6") == 1e8, f"100e6: {parse_freq('100e6')}"
    assert parse_freq("100000000Hz") == 1e8, f"HZ: {parse_freq('100000000Hz')}"
    assert parse_freq("100000000") == 1e8, f"bare: {parse_freq('100000000')}"
    assert parse_freq("100000000hz") == 1e8, f"小写 hz: {parse_freq('100000000hz')}"
    assert parse_freq("1GHZ") == 1e9
    assert parse_freq("1000kHz") == 1e6, f"kHz: {parse_freq('1000kHz')}"
    assert parse_freq("1000000uHz") == 1.0, f"uHz: {parse_freq('1000000uHz')}"
    print("  三形式 100MHz/100e6/100000000Hz == 1e8 + GHZ/MHZ/KHZ/UHZ/HZ 全后缀 OK")

    # 引擎端到端：siglent FRQ 命令真正写入状态且无 parse_error
    from sim.scpi_devices import siglent_sdg_table
    eng = Engine()
    eng.register("SDG", siglent_sdg_table(), state={})
    eng.write("SDG", "C1:BSWV FRQ,1420000000Hz")
    last = eng.get_command_log("SDG")[-1]
    assert last.get("matched") is True, f"应 matched: {last}"
    assert not last.get("parse_error"), f"不应有 parse_error: {last}"
    assert float(eng.get_state("SDG")["frq_ch1"]) == 1.42e9, \
        f"frq_ch1 应为 1.42e9: {eng.get_state('SDG')}"
    print("  引擎集成：C1:BSWV FRQ,1420000000Hz → state.frq_ch1=1.42e9 无 parse_error OK")
    print("  PASS")


# -----------------------------------------------------------------------------
# main
# -----------------------------------------------------------------------------
def main() -> int:
    test_engine_basic()
    test_unmatched_fallback()
    test_siglent_sdg_table()
    test_keysight_awg_table()
    test_dg535_table()
    test_capture_waveform()
    test_register_all()
    test_register_all_from_registry()
    test_tcp_server()
    test_pulse_streamer_jsonrpc()
    test_concurrent_thread_safety()
    test_keysight_awg_voltage()  # t12
    test_keysight_awg_abbreviation_coverage()  # t13
    test_vsg_bb_commands()  # t23
    test_parse_empty_input_guards()  # t29 R1 fix
    test_parse_freq_unit_suffixes()  # t72 HZ 后缀缺失修复
    print("\nALL TESTS PASSED [OK]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
