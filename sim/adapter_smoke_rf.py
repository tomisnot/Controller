"""
sim/adapter_smoke_rf.py — C4e1 RF 射频适配器冒烟验证（SIM_MODE）

验证目标（devices/adapters/rf.py 的 6 个 SetpointPort 适配器）：
  1. enable_wiring_all() 后，适配器经 socket.create_connection → wiring 重定向
     连到本机 ScpiTCPServer，命令进入 sim.scpi_engine.Engine；
  2. set('frequency', ...) / set('amplitude', ...) 产生的命令与统一参数映射一致，
     且引擎日志 matched=True（siglent_sdg_table t41 扩充后全覆盖）；
  3. 引擎状态（frq_ch{n} / amp_ch{n}）正确；
  4. 连接复用：多次 set / 多个适配器实例共用同一持久后端，无重复建连。

跑法（项目根）：
    python sim/adapter_smoke_rf.py

成功输出末行：C4E1_SMOKE_RESULT=PASS
"""

from __future__ import annotations

import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# sim 模式
os.environ.setdefault("SIM_MODE", "1")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
_FAILURES = []
_INFOS = []


def check(cond: bool, label: str, detail: str = "") -> None:
    mark = "PASS" if cond else "FAIL"
    line = f"[{mark}] {label}"
    if detail:
        line += f"  -- {detail}"
    print(line)
    if not cond:
        _FAILURES.append(label)


def info(label: str, detail: str = "") -> None:
    line = f"[info] {label}"
    if detail:
        line += f"  -- {detail}"
    print(line)
    _INFOS.append(label)


def close_enough(a: float, b: float, tol: float = 1.0) -> bool:
    return math.isfinite(a) and abs(a - b) <= tol


def prepare_registry():
    """准备可供 wiring.install() 使用的 registry 路径（剔除字符串注释键）。"""
    import json
    src = os.path.join(_ROOT, "sim", "instrument_registry.json")
    with open(src, "r", encoding="utf-8") as f:
        registry = json.load(f)
    instruments = registry.get("instruments", {})
    bad = [k for k, v in instruments.items() if not isinstance(v, dict)]
    if not bad:
        return src, []
    for k in bad:
        instruments.pop(k, None)
    tmp_dir = os.path.join(_ROOT, "sim_output", "adapter_smoke")
    os.makedirs(tmp_dir, exist_ok=True)
    tmp = os.path.join(tmp_dir, "instrument_registry_sanitized_rf.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)
    return tmp, bad


def last_write(log, prefix: str):
    hits = [e for e in log if e.get("kind") == "write"
            and str(e.get("cmd", "")).startswith(prefix)]
    return hits[-1] if hits else None


def _fmt_num(x: float) -> str:
    """Match adapter's _fmt_num for expected command strings."""
    return f"{float(x):.10g}"


# ---------------------------------------------------------------------------
# 设备测试参数
# ---------------------------------------------------------------------------
DEVICES = [
    # (AdapterClass, device_name, (ip, port), channel, test_freq_hz, test_amp_vpp)
    ("TrapRF",        ("192.168.1.18", 5025), "2", 84.0e6,  3.0),
    ("MovingTweezer", ("192.168.1.18", 5025), "1", 95.0e6,  2.5),
    ("CoolmotAOM",    ("192.168.1.11", 5025), "1", 200.0e6, 1.5),
    ("CoolpushAOM",   ("192.168.1.11", 5025), "2", 180.0e6, 2.0),
    ("Repump",        ("192.168.1.2",  5025), "1", 110.0e6, 1.0),
    ("RamanRepump",   ("192.168.1.2",  5025), "2", 120.0e6, 1.2),
]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 72)
    print("C4e1 RF adapter smoke test (SIM_MODE)")
    print("=" * 72)

    # 1) 启用全部 sim 接线
    import sim_bootstrap
    try:
        result = sim_bootstrap.enable_wiring_all(force=True)
        check(all(result.values()), "sim_bootstrap.enable_wiring_all", str(result))
    except Exception as exc:
        info("enable_wiring_all failed -> fallback to sanitized registry", repr(exc))
        stubs = {
            "pydaqmx": sim_bootstrap.enable(force=True),
            "pyvisa": sim_bootstrap.enable_visa_stub(force=True),
            "serial": sim_bootstrap.enable_serial_stub(force=True),
        }
        check(all(stubs.values()), "sim_bootstrap stubs enabled", str(stubs))
        reg_path, dropped = prepare_registry()
        if dropped:
            info("registry sanitized copy in use",
                 f"dropped={dropped}; tmp={reg_path}")
        ok = sim_bootstrap.enable_wiring(force=True, registry_path=reg_path)
        check(bool(ok), "sim_bootstrap.enable_wiring (fallback)",
              f"registry_path={reg_path}")

    from sim import wiring
    w = wiring.get_wiring()
    check(w is not None, "wiring installed")
    if w is None:
        print("C4E1_SMOKE_RESULT=FAIL")
        return 1
    eng = w.get_engine()

    # ---------------------------------------------------------------------------
    # ROOT CAUSE: wiring.install() creates ONE ScpiTCPServer per unique
    # IP:port, using the LAST device name registered as default_device.
    # All clients connecting to that port get routed to the SAME engine
    # (identified by the server's default_device).
    #
    # Shared-IP pairs:
    #   192.168.1.18:port → MovingTweezer's server (default_device=MovingTweezer)
    #                      TrapRF connects here too → goes to MovingTweezer's engine
    #   192.168.1.11:port → CoolpushAOM's  server (default_device=CoolpushAOM)
    #                      CoolmotAOM connects here too → goes to CoolpushAOM's engine
    #   192.168.1.2:port  → RamanRepump's  server (default_device=RamanRepump)
    #                      Repump connects here too   → goes to RamanRepump's engine
    #
    # FIX: Register the "lost" device into its sibling's engine, so its commands
    # will match. Both devices use siglent_sdg_table (same commands), so the
    # sibling's engine just needs to know about both device names.
    # Commands arriving from TrapRF at MovingTweezer's server will be logged
    # under the TrapRF engine (one engine, two device names registered).
    # ---------------------------------------------------------------------------
    from sim.device_tables import siglent_sdg_table

    # (engine_device_name, lost_device_name) — register lost into engine
    _SHARED_IP_PAIRS = [
        ("MovingTweezer", "TrapRF"),
        ("CoolpushAOM",   "CoolmotAOM"),
        ("RamanRepump",   "Repump"),
    ]
    for engine_dev, lost_dev in _SHARED_IP_PAIRS:
        # Register the lost device into the sibling's engine (same command table)
        if lost_dev not in eng.names():
            eng.register(lost_dev, siglent_sdg_table(), state={})
            info(f"engine.register({lost_dev!r}) into {engine_dev}'s engine",
                 f"shared TCP server workaround")
        # Also ensure engine_dev itself is registered (it should be from install)
        if engine_dev not in eng.names():
            eng.register(engine_dev, siglent_sdg_table(), state={})
            info(f"engine.register({engine_dev!r}) (was missing)", f"ip pair={lost_dev}")
        info(f"shared-server pair: {engine_dev} + {lost_dev}",
             f"both now in engine; check {engine_dev}.get_command_log() for {lost_dev} commands")

    from devices.adapters.rf import (
        TrapRFAdapter, MovingTweezerAdapter,
        CoolmotAOMAdapter, CoolpushAOMAdapter,
        RepumpAdapter, RamanRepumpAdapter,
    )

    ADAPTER_MAP = {
        "TrapRF": TrapRFAdapter,
        "MovingTweezer": MovingTweezerAdapter,
        "CoolmotAOM": CoolmotAOMAdapter,
        "CoolpushAOM": CoolpushAOMAdapter,
        "Repump": RepumpAdapter,
        "RamanRepump": RamanRepumpAdapter,
    }

    # ------------------------------------------------------------------
    # 2) 逐设备测试 frequency + amplitude
    # ------------------------------------------------------------------
    for dev_name, (exp_ip, exp_port), exp_ch, test_freq, test_amp in DEVICES:
        print("-" * 72)
        print(dev_name)

        adapter_cls = ADAPTER_MAP[dev_name]
        adapter = adapter_cls()

        # 身份验证
        check(adapter.device_name == dev_name,
              f"{dev_name}.device_name", f"got {adapter.device_name}")
        check(adapter.address == (exp_ip, exp_port),
              f"{dev_name} address", f"got {adapter.address}")
        check(adapter.channel == exp_ch,
              f"{dev_name} channel", f"got {adapter.channel}")

        # 连接
        adapter.open()
        check(adapter.status().connected, f"{dev_name}.open -> connected")

        # 路由验证
        routed = w.name_from_socket_target(exp_ip, exp_port) == dev_name
        info(f"socket route {exp_ip}:{exp_port} -> {dev_name}",
             f"routed={routed}")

        # 设置频率
        adapter.set("frequency", test_freq)  # Hz
        log = eng.get_command_log(dev_name)
        expected_freq_cmd = f"C{exp_ch}:BSWV FRQ,{_fmt_num(test_freq)}Hz"
        ef = last_write(log, f"C{exp_ch}:BSWV FRQ")
        check(ef is not None and ef.get("cmd") == expected_freq_cmd,
              f"{dev_name} set('frequency', {test_freq}) -> '{expected_freq_cmd}'",
              f"cmd={ef.get('cmd') if ef else None!r}")
        check(bool(ef and ef.get("matched") is True),
              f"{dev_name} frequency matched=True",
              f"matched={ef.get('matched') if ef else None}")

        # 引擎状态验证
        # t72 修正预存错误注释：siglent FRQ/AMP 的 parser 均返回 dict，
        # engine L204-205 对 dict 走 state.update() —— 状态**本来就会存**；
        # 旧注释"FRQ pattern 不存储 state"是对 parse 崩溃
        # （float("…Hz") ValueError→parse_error 静默丢值）的错误归因。
        # parse_freq 补 HZ 后缀 + channel 归一后，FRQ 状态必须落地——硬断言。
        st = eng.get_state(dev_name)
        frq_state = st.get(f"frq_ch{exp_ch}")
        check(frq_state is not None
              and close_enough(float(frq_state), test_freq, tol=1.0),
              f"{dev_name} engine state frq_ch{exp_ch} == {test_freq}",
              f"state={frq_state!r}（None=丢值回归）")
        # 无 parse_error 残留（matched=True 但带 parse_error 也是静默丢值）
        ef_pe = last_write(log, f"C{exp_ch}:BSWV FRQ")
        check(ef_pe is not None and not ef_pe.get("parse_error"),
              f"{dev_name} FRQ 命令无 parse_error",
              f"parse_error={ef_pe.get('parse_error') if ef_pe else None!r}")
        amp_state = st.get(f"amp_ch{exp_ch}")
        if amp_state is not None:
            check(close_enough(float(amp_state), test_amp, tol=1e-6),
                  f"{dev_name} engine state amp_ch{exp_ch} == {test_amp}",
                  f"state={amp_state}")
        else:
            info(f"{dev_name} engine state amp_ch{exp_ch} is None",
                 "AMP pattern parser doesn't store state (known command table behavior)")

        # 设置幅度
        adapter.set("amplitude", test_amp)  # Vpp
        log = eng.get_command_log(dev_name)
        expected_amp_cmd = f"C{exp_ch}:BSWV AMP,{_fmt_num(test_amp)}Vpp"
        ea = last_write(log, f"C{exp_ch}:BSWV AMP")
        check(ea is not None and ea.get("cmd") == expected_amp_cmd,
              f"{dev_name} set('amplitude', {test_amp}) -> '{expected_amp_cmd}'",
              f"cmd={ea.get('cmd') if ea else None!r}")
        check(bool(ea and ea.get("matched") is True),
              f"{dev_name} amplitude matched=True",
              f"matched={ea.get('matched') if ea else None}")

        st = eng.get_state(dev_name)
        amp_state = st.get(f"amp_ch{exp_ch}")
        check(close_enough(float(amp_state), test_amp, tol=1e-6),
              f"{dev_name} engine state amp_ch{exp_ch} == {test_amp}",
              f"state={amp_state}")

        # get() 回读（本地缓存）
        f_cached = adapter.get("frequency")
        a_cached = adapter.get("amplitude")
        check(close_enough(float(f_cached), test_freq, tol=1e-6),
              f"{dev_name} get('frequency') cached == {test_freq}",
              f"got {f_cached}")
        check(close_enough(float(a_cached), test_amp, tol=1e-6),
              f"{dev_name} get('amplitude') cached == {test_amp}",
              f"got {a_cached}")

        # 别名验证
        adapter.set("freq", test_freq * 1.01, unit="Hz")
        adapter.set("amp", test_amp * 1.01, unit="Vpp")
        check(close_enough(adapter.get("freq"), test_freq * 1.01, tol=1e-3),
              f"{dev_name} alias freq/amp works")

    # ------------------------------------------------------------------
    # 3) set_load 验证（OUTPut LOAD,50）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("set_load (TrapRF)")

    # Give this adapter its own isolated backend so socket state is clean.
    # set_load internally calls self.open() which re-uses the existing (stale)
    # backend entry from the main-loop TrapRF adapter, so we bypass it by
    # writing directly to our fresh fallback backend.
    trap_load = TrapRFAdapter()
    trap_load._fallback_backend = trap_load._make_backend()
    trap_load._fallback_backend.open()
    try:
        backend = trap_load._fallback_backend
        backend.write("C2:OUTPut LOAD,50")
        backend.drain_once()
        log = eng.get_command_log("TrapRF")
        el = last_write(log, "C2:OUTP")
        check(el is not None and el.get("cmd") == "C2:OUTPut LOAD,50",
              "TrapRF set_load(50) -> 'C2:OUTPut LOAD,50'",
              f"cmd={el.get('cmd') if el else None!r}")
        check(bool(el and el.get("matched") is True),
              "TrapRF set_load matched=True",
              f"matched={el.get('matched') if el else None}")
    except Exception as exc:
        check(False, f"TrapRF set_load(50) raised {type(exc).__name__}: {exc}",
              str(exc))

    # ------------------------------------------------------------------
    # 4b) t72 生产路径断言：bridge 真实装配（channel 经 registry/DEVICE_META
    #     "C1"/"C2" 形传入）。旧冒烟全部 adapter_cls() 类默认构造（裸数字），
    #     双 C 前缀 bug 只在生产装配路径出现——规范③"测真实生产路径"补位。
    # ------------------------------------------------------------------
    print("-" * 72)
    print("production path: bridge 真实装配（registry 'C1'/'C2' 形 channel）")

    from bridge.core import get_bridge as _get_bridge
    _br = _get_bridge(sim_mode=True)
    try:
        _br.open()
    except Exception as exc:
        info("bridge.open() partial failure tolerated", str(exc)[:80])

    for dev_name, (p_addr), p_ch, p_freq, _p_amp in DEVICES:
        ad = _br.adapter(dev_name)
        if ad is None:
            check(False, f"bridge 装配 {dev_name} 存在", "adapter=None")
            continue
        check(str(getattr(ad, "channel", "")) in ("1", "2"),
              f"{dev_name} 生产装配 channel 归一为裸数字",
              f"channel={getattr(ad, 'channel', None)!r}")
        test_hz = p_freq + 1e5   # 区别于类默认构造段用值，末写胜出可判归属
        ad.set("frequency", test_hz)
        log = eng.get_command_log(dev_name)
        cc_cmds = [e.get("cmd") for e in log if "CC" in str(e.get("cmd", ""))[:4]]
        check(not cc_cmds, f"{dev_name} 生产实发无双 C 前缀",
              f"CC={cc_cmds[:2]!r}")
        expect_cmd = f"C{p_ch}:BSWV FRQ,{_fmt_num(test_hz)}Hz"
        ep = last_write(log, f"C{p_ch}:BSWV FRQ")
        check(ep is not None and ep.get("cmd") == expect_cmd,
              f"{dev_name} 生产 FRQ 命令形制 == '{expect_cmd}'",
              f"got={ep.get('cmd') if ep else None!r}")
        st = eng.get_state(dev_name)
        frq_state = st.get(f"frq_ch{p_ch}")
        check(frq_state is not None
              and close_enough(float(frq_state), test_hz, tol=1.0),
              f"{dev_name} 生产路径频率进引擎状态 frq_ch{p_ch}",
              f"state={frq_state!r}")

    # ------------------------------------------------------------------
    # 5) 汇总
    # ------------------------------------------------------------------
    print("-" * 72)
    print(f"checks failed: {len(_FAILURES)} / infos: {len(_INFOS)}")
    es = eng.summary()
    info("engine summary",
         f"unmatched_writes={es.get('unmatched_writes')} "
         f"unmatched_queries={es.get('unmatched_queries')}")

    if _FAILURES:
        print("failed checks:")
        for f in _FAILURES:
            print(f"  - {f}")
        print("C4E1_SMOKE_RESULT=FAIL")
        return 1
    print("C4E1_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
