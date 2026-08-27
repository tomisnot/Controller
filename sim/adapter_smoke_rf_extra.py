"""
sim/adapter_smoke_rf_extra.py — C4e2 RF 射频家族适配器冒烟验证（SIM_MODE）

验证目标（devices/adapters/rf_extra.py 的 7 个 SetpointPort 适配器）：
  1. enable_wiring_all() 后，适配器经 socket.create_connection → wiring 重定向
     连到本机 ScpiTCPServer，命令进入 sim.scpi_engine.Engine；
  2. set('frequency', ...) / set('power', ...) 产生的命令与统一参数映射一致，
     且引擎日志记录（matched 取决于命令表覆盖范围）；
  3. RB1 modulation（MDWV FSK）命令正确记录；
  4. AddressingXY XADJUST/YADJUST 命令正确记录。

跑法（项目根）：
    python sim/adapter_smoke_rf_extra.py

成功输出末行：C4E2_SMOKE_RESULT=PASS
"""

from __future__ import annotations

import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# sim 模式（force=True 兜底；环境变量同步设置以贴近真实入口）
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
    """准备可供 wiring.install() 使用的 registry 路径（同 adapter_smoke_eom.py）。"""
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
    tmp = os.path.join(tmp_dir, "instrument_registry_sanitized.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)
    return tmp, bad


def last_write(log, prefix: str):
    hits = [e for e in log if e.get("kind") == "write"
            and str(e.get("cmd", "")).startswith(prefix)]
    return hits[-1] if hits else None


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 72)
    print("C4e2 RF extra adapter smoke test (SIM_MODE)")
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
        print("C4E2_SMOKE_RESULT=FAIL")
        return 1
    eng = w.get_engine()

    # 路由提示
    for dev, (ip, port) in [
        ("OpticalPumpingRF", ("192.168.1.31", 5025)),
        ("PushOP",           ("192.168.1.31", 5025)),
        ("RB1",              ("192.168.1.23", 5025)),
        ("RB2",              ("192.168.1.24", 5025)),
        ("RB3",              ("192.168.1.24", 5025)),
        ("AddressingRF",     ("192.168.1.24", 5025)),
        ("AddressingXY",     ("192.168.1.7",  5025)),
    ]:
        routed = w.name_from_socket_target(ip, port) == dev
        info(f"socket route {ip}:{port} -> {dev}", f"routed={routed}")

    from bridge.connection import get_manager
    from devices.adapters.rf_extra import (
        OPAdapter, PushOPAdapter,
        RB1Adapter, RB2Adapter, RB3Adapter,
        AddressingAdapter, AddressingXYAdapter,
    )

    mgr = get_manager()

    # ------------------------------------------------------------------
    # 2) OPAdapter（OpticalPumpingRF, C2 通道）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("OPAdapter (OpticalPumpingRF, C2)")
    op = OPAdapter()
    check(op.device_name == "OpticalPumpingRF", "OPAdapter.device_name")
    check(op.address == ("192.168.1.31", 5025), "OPAdapter address",
          f"got {op.address}")
    op.open()
    check(op.status().connected, "OPAdapter.open -> connected")

    # frequency: 100 MHz
    op.set("freq", 100e6)
    log = eng.get_command_log("OpticalPumpingRF")
    e = last_write(log, "C2:BSWV FRQ")
    check(e is not None, "OPAdapter set('freq', 100e6) -> C2:BSWV FRQ",
          f"cmd={e.get('cmd') if e else None!r}")
    if e:
        check(e.get("cmd") == "C2:BSWV FRQ,100000000Hz",
              "OPAdapter freq command exact",
              f"got {e.get('cmd')!r}")
        check(bool(e.get("matched") is True),
              "OPAdapter freq matched=True",
              f"matched={e.get('matched')}")

    # power: 3 Vpp
    op.set("power", 3.0)
    log = eng.get_command_log("OpticalPumpingRF")
    e_load = last_write(log, "C2:OUTPut LOAD")
    e_amp = last_write(log, "C2:BSWV AMP")
    check(e_load is not None and e_load.get("cmd") == "C2:OUTPut LOAD,50",
          "OPAdapter set('power', 3.0) -> C2:OUTPut LOAD,50",
          f"cmd={e_load.get('cmd') if e_load else None!r}")
    check(e_amp is not None, "OPAdapter power -> C2:BSWV AMP",
          f"cmd={e_amp.get('cmd') if e_amp else None!r}")

    # get() 回读（本地缓存）
    f_rb = op.get("freq")
    check(close_enough(float(f_rb), 100e6, tol=1.0),
          "OPAdapter get('freq') == 100e6 Hz", f"got {f_rb}")

    # ------------------------------------------------------------------
    # 3) PushOPAdapter（C1 通道，同物理设备）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("PushOPAdapter (C1, 192.168.1.31)")
    push = PushOPAdapter()
    check(push.device_name == "PushOP", "PushOPAdapter.device_name")
    check(push.address == ("192.168.1.31", 5025), "PushOPAdapter address",
          f"got {push.address}")
    push.open()
    check(push.status().connected, "PushOPAdapter.open -> connected")

    # PushOP 与 OpticalPumpingRF 同物理设备（192.168.1.31:5025），
    # 引擎命令日志在 "OpticalPumpingRF" 名下查询
    _PUSH_ENG = "OpticalPumpingRF"
    push.set("frequency", 50e6)
    log = eng.get_command_log(_PUSH_ENG)
    e = last_write(log, "C1:BSWV FRQ")
    check(e is not None and e.get("cmd") == "C1:BSWV FRQ,50000000Hz",
          "PushOPAdapter set('frequency', 50e6) -> C1:BSWV FRQ,50000000Hz",
          f"cmd={e.get('cmd') if e else None!r}")
    check(bool(e and e.get("matched") is True),
          "PushOPAdapter freq matched=True",
          f"matched={e.get('matched') if e else None}")

    push.set("power", 2.5)
    log = eng.get_command_log(_PUSH_ENG)
    e_load = last_write(log, "C1:OUTPut LOAD")
    e_amp = last_write(log, "C1:BSWV AMP")
    check(e_load is not None and e_load.get("cmd") == "C1:OUTPut LOAD,50",
          "PushOPAdapter power -> C1:OUTPut LOAD,50",
          f"cmd={e_load.get('cmd') if e_load else None!r}")
    check(e_amp is not None,
          "PushOPAdapter power -> C1:BSWV AMP recorded",
          f"cmd={e_amp.get('cmd') if e_amp else None!r}")

    # ------------------------------------------------------------------
    # 4) RB1Adapter（192.168.1.23, C1, siglent_sdg_md + modulation）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("RB1Adapter (192.168.1.23, C1, siglent_sdg_md)")
    rb1 = RB1Adapter()
    check(rb1.device_name == "RB1", "RB1Adapter.device_name")
    check(rb1.address == ("192.168.1.23", 5025), "RB1Adapter address",
          f"got {rb1.address}")
    rb1.open()
    check(rb1.status().connected, "RB1Adapter.open -> connected")

    rb1.set("freq", 200e6)
    log = eng.get_command_log("RB1")
    e = last_write(log, "C1:BSWV FRQ")
    check(e is not None and e.get("cmd") == "C1:BSWV FRQ,200000000Hz",
          "RB1Adapter set('freq', 200e6) -> C1:BSWV FRQ,200000000Hz",
          f"cmd={e.get('cmd') if e else None!r}")
    check(bool(e and e.get("matched") is True),
          "RB1Adapter freq matched=True",
          f"matched={e.get('matched') if e else None}")

    rb1.set("power", 1.5)
    log = eng.get_command_log("RB1")
    e_amp = last_write(log, "C1:BSWV AMP")
    check(e_amp is not None,
          "RB1Adapter power -> C1:BSWV AMP recorded",
          f"cmd={e_amp.get('cmd') if e_amp else None!r}")

    # RB1 modulation: MDWV FSK
    rb1.set("modulation", "ON")
    log = eng.get_command_log("RB1")
    mdwv_fsk = [x for x in log if x.get("kind") == "write"
                and "MDWV" in str(x.get("cmd", ""))]
    check(len(mdwv_fsk) >= 3,
          "RB1Adapter set('modulation', 'ON') -> MDWV FSK/FSK_SRC/STATE",
          f"found {len(mdwv_fsk)} MDWV commands")
    # Check specific commands
    has_fsk = any("MDWV FSK" in str(x.get("cmd", "")) and "HFRQ" not in str(x.get("cmd", ""))
                  for x in mdwv_fsk)
    has_src = any("MDWV FSK_SRC,EXT" in str(x.get("cmd", "")) for x in mdwv_fsk)
    has_state = any("MDWV STATE,ON" in str(x.get("cmd", "")) for x in mdwv_fsk)
    check(has_fsk, "RB1 modulation -> MDWV FSK command")
    check(has_src, "RB1 modulation -> MDWV FSK_SRC,EXT command")
    check(has_state, "RB1 modulation -> MDWV STATE,ON command")

    # ------------------------------------------------------------------
    # 5) RB2Adapter（192.168.1.24, C2）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("RB2Adapter (192.168.1.24, C2)")
    rb2 = RB2Adapter()
    check(rb2.device_name == "RB2", "RB2Adapter.device_name")
    check(rb2.address == ("192.168.1.24", 5025), "RB2Adapter address",
          f"got {rb2.address}")
    rb2.open()
    check(rb2.status().connected, "RB2Adapter.open -> connected")

    # t70 三元路由修复：RB2 连接带 "DEVICE RB2" 问候 → 命令进自己引擎设备
    #（旧行为"RB3 覆盖者优先、RB2 串档"是 t64 bug①，已由本修复消除）
    _RB2_ENG = "RB2"
    rb2.set("freq", 150e6)
    log = eng.get_command_log(_RB2_ENG)
    e = last_write(log, "C2:BSWV FRQ")
    check(e is not None and e.get("cmd") == "C2:BSWV FRQ,150000000Hz",
          "RB2Adapter set('freq', 150e6) -> C2:BSWV FRQ,150000000Hz",
          f"cmd={e.get('cmd') if e else None!r}")
    check(bool(e and e.get("matched") is True),
          "RB2Adapter freq matched=True",
          f"matched={e.get('matched') if e else None}")

    rb2.set("power", 2.0)
    log = eng.get_command_log(_RB2_ENG)
    e_amp = last_write(log, "C2:BSWV AMP")
    check(e_amp is not None,
          "RB2Adapter power -> C2:BSWV AMP recorded",
          f"cmd={e_amp.get('cmd') if e_amp else None!r}")

    # ------------------------------------------------------------------
    # 6) RB3Adapter（192.168.1.24, C1）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("RB3Adapter (192.168.1.24, C1)")
    rb3 = RB3Adapter()
    check(rb3.device_name == "RB3", "RB3Adapter.device_name")
    check(rb3.address == ("192.168.1.24", 5025), "RB3Adapter address",
          f"got {rb3.address}")
    rb3.open()
    check(rb3.status().connected, "RB3Adapter.open -> connected")

    rb3.set("freq", 180e6)
    log = eng.get_command_log("RB3")
    e = last_write(log, "C1:BSWV FRQ")
    check(e is not None and e.get("cmd") == "C1:BSWV FRQ,180000000Hz",
          "RB3Adapter set('freq', 180e6) -> C1:BSWV FRQ,180000000Hz",
          f"cmd={e.get('cmd') if e else None!r}")
    check(bool(e and e.get("matched") is True),
          "RB3Adapter freq matched=True",
          f"matched={e.get('matched') if e else None}")

    rb3.set("power", 1.0)
    log = eng.get_command_log("RB3")
    e_amp = last_write(log, "C1:BSWV AMP")
    check(e_amp is not None,
          "RB3Adapter power -> C1:BSWV AMP recorded",
          f"cmd={e_amp.get('cmd') if e_amp else None!r}")

    # ------------------------------------------------------------------
    # 7) AddressingAdapter（192.168.1.24, C1）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("AddressingAdapter (192.168.1.24, C1)")
    addr = AddressingAdapter()
    check(addr.device_name == "AddressingRF", "AddressingAdapter.device_name")
    check(addr.address == ("192.168.1.24", 5025), "AddressingAdapter address",
          f"got {addr.address}")
    addr.open()
    check(addr.status().connected, "AddressingAdapter.open -> connected")

    # t70：AddressingRF 未登记 registry/instruments → 引擎无条目 → 后端不发
    # DEVICE 问候（防服务器 ERR UNKNOWN_DEVICE 关连接）→ 走 primary 设备
    # 兜底路由。断言跟随实际 primary（数据驱动，不写死覆盖者）。
    _ADDR_ENG = w.name_from_socket_target("192.168.1.24", 5025) or "RB2"
    addr.set("freq", 120e6)
    log = eng.get_command_log(_ADDR_ENG)
    e = last_write(log, "C1:BSWV FRQ")
    check(e is not None and e.get("cmd") == "C1:BSWV FRQ,120000000Hz",
          "AddressingAdapter set('freq', 120e6) -> C1:BSWV FRQ,120000000Hz",
          f"cmd={e.get('cmd') if e else None!r}")

    addr.set("power", 0.5)
    log = eng.get_command_log(_ADDR_ENG)
    e_amp = last_write(log, "C1:BSWV AMP")
    check(e_amp is not None,
          "AddressingAdapter power -> C1:BSWV AMP recorded",
          f"cmd={e_amp.get('cmd') if e_amp else None!r}")

    # ------------------------------------------------------------------
    # 8) AddressingXYAdapter（192.168.1.7, XADJUST/YADJUST）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("AddressingXYAdapter (192.168.1.7, XADJUST/YADJUST)")
    xy = AddressingXYAdapter()
    check(xy.device_name == "AddressingXY", "AddressingXYAdapter.device_name")
    check(xy.address == ("192.168.1.7", 5025), "AddressingXYAdapter address",
          f"got {xy.address}")
    xy.open()
    check(xy.status().connected, "AddressingXYAdapter.open -> connected")

    xy.set("offset_x", 100.0)  # 原始值 100, 自动乘 1e-6 → XADJUST,0.0001
    log = eng.get_command_log("AddressingXY")
    e = last_write(log, "XADJUST")
    check(e is not None, "AddressingXYAdapter set('offset_x', 100.0) -> XADJUST",
          f"cmd={e.get('cmd') if e else None!r}")
    if e:
        check(e.get("cmd") == "XADJUST,0.0001",
              "AddressingXYAdapter offset_x -> XADJUST,0.0001",
              f"got {e.get('cmd')!r}")
        check(bool(e.get("matched") is True),
              "AddressingXYAdapter offset_x matched=True",
              f"matched={e.get('matched')}")

    xy.set("offset_y", 50.0)  # 原始值 50, 自动乘 1e-6 → YADJUST,0.00005
    log = eng.get_command_log("AddressingXY")
    e = last_write(log, "YADJUST")
    check(e is not None, "AddressingXYAdapter set('offset_y', 50.0) -> YADJUST",
          f"cmd={e.get('cmd') if e else None!r}")
    if e:
        check(e.get("cmd") == "YADJUST,0.00005",
              "AddressingXYAdapter offset_y -> YADJUST,0.00005",
              f"got {e.get('cmd')!r}")
        check(bool(e.get("matched") is True),
              "AddressingXYAdapter offset_y matched=True",
              f"matched={e.get('matched')}")

    # get() 回读（原始值，无 1e-6 乘）
    x_rb = float(xy.get("offset_x"))
    y_rb = float(xy.get("offset_y"))
    check(close_enough(x_rb, 100.0, tol=1e-9),
          "AddressingXYAdapter get('offset_x') == 100.0", f"got {x_rb}")
    check(close_enough(y_rb, 50.0, tol=1e-9),
          "AddressingXYAdapter get('offset_y') == 50.0", f"got {y_rb}")

    # ------------------------------------------------------------------
    # 9) 连接复用验证
    # ------------------------------------------------------------------
    print("-" * 72)
    print("connection reuse")

    def backend_of(name):
        entries = getattr(mgr, "_entries", {})
        entry = entries.get(name)
        return entry.backend if entry is not None else None

    b1 = backend_of("OpticalPumpingRF")
    op.set("freq", 101e6)
    op.set("power", 2.0)
    b2 = backend_of("OpticalPumpingRF")
    check(b1 is b2 and b1 is not None and b1.is_open(),
          "OPAdapter backend stable across repeated set()",
          f"same={b1 is b2}")
    check(mgr.is_open("OpticalPumpingRF"),
          "ConnectionManager.is_open('OpticalPumpingRF')")

    # 第二个 OPAdapter 实例 → 复用池中连接
    op2 = OPAdapter()
    op2.open()
    b3 = backend_of("OpticalPumpingRF")
    check(b1 is b3, "second OPAdapter instance reuses same backend")

    # ------------------------------------------------------------------
    # 10) 汇总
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
        print("C4E2_SMOKE_RESULT=FAIL")
        return 1
    print("C4E2_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())