"""
sim/adapter_smoke_eom.py — C4a 激光/EOM 适配器冒烟验证（SIM_MODE）

验证目标（devices/adapters/eom.py 的 3 个 SetpointPort 适配器）：
  1. enable_wiring_all() 后，适配器经 socket.create_connection → wiring 重定向
     连到本机 ScpiTCPServer，命令进入 sim.scpi_engine.Engine；
  2. set('freq', ...) / set('power', ...) 产生的命令与统一参数映射一致，
     且引擎日志 matched=True（Raman modulation 为已知命令表缺口，仅记录）；
  3. 引擎状态（freq_hz / pow_dbm）正确；get() 回读闭环正确；
  4. 连接复用：多次 set / 多个适配器实例共用同一持久后端，无重复建连。

跑法（项目根）：
    python sim/adapter_smoke_eom.py
    （或 D:\\python310\\python.exe sim/adapter_smoke_eom.py）

成功输出末行：C4A_SMOKE_RESULT=PASS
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
    """准备可供 wiring.install() 使用的 registry 路径。

    预存 bug（t35 引入）：instrument_registry.json v1.2 在 "instruments"
    内放了若干字符串注释键（_comment_*），而
    sim/scpi_devices.py:_resolve_table_and_state 对非 dict 条目崩溃，
    导致 wiring.install() / enable_wiring_all() 全线不可用。

    本脚本遵守黑盒纪律（零修改现有文件）：运行时生成一份剔除字符串条目
    的临时副本（纯新增文件，落在 sim_output/ 下），经公开参数
    registry_path 传给 enable_wiring。设备集合不受影响（被剔除的仅是
    注释键）。若上游修复后原文件即可直接用，此函数自动直接返回原路径。
    """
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


def find_entries(log, pred):
    return [e for e in log if pred(e)]


def last_write(log, prefix: str):
    hits = [e for e in log if e.get("kind") == "write"
            and str(e.get("cmd", "")).startswith(prefix)]
    return hits[-1] if hits else None


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 72)
    print("C4a EOM adapter smoke test (SIM_MODE)")
    print("=" * 72)

    # 1) 启用全部 sim 接线（PyDAQmx fake + visa/serial stub + SCPI wiring）
    import sim_bootstrap
    try:
        result = sim_bootstrap.enable_wiring_all(force=True)
        check(all(result.values()), "sim_bootstrap.enable_wiring_all", str(result))
    except Exception as exc:
        # 兜底：若上游未修复 "instruments 内字符串注释键" 导致
        # register_all_from_registry 崩溃的问题，改用净化临时 registry。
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
        print("C4A_SMOKE_RESULT=FAIL")
        return 1
    eng = w.get_engine()

    # 路由提示（信息性）
    for dev, (ip, port) in [("BlueEOM", ("192.168.1.19", 5025)),
                            ("RedEOM", ("192.168.1.45", 5025)),
                            ("RamanEOM", ("192.168.1.16", 2000))]:
        routed = w.name_from_socket_target(ip, port) == dev
        info(f"socket route {ip}:{port} -> {dev}", f"routed={routed}")

    from bridge.connection import get_manager
    from devices.adapters.eom import (
        BlueEOMAdapter, RedEOMAdapter, RamanEOMAdapter,
    )

    mgr = get_manager()

    # ------------------------------------------------------------------
    # 2) BlueEOM：freq + power（任务书指定的最小断言集）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("BlueEOM")
    blue = BlueEOMAdapter()
    check(blue.device_name == "BlueEOM", "BlueEOM.device_name")
    check(blue.address == ("192.168.1.19", 5025), "BlueEOM address",
          f"got {blue.address}")
    blue.open()
    check(blue.status().connected, "BlueEOM.open -> connected")

    blue.set("freq", 2e9)  # 规范单位 Hz
    log = eng.get_command_log("BlueEOM")
    e = last_write(log, ":FREQ")
    check(e is not None and e.get("cmd") == ":FREQ 2000MHz",
          "BlueEOM set('freq', 2e9) -> ':FREQ 2000MHz'",
          f"cmd={e.get('cmd') if e else None!r}")
    check(bool(e and e.get("matched") is True),
          "BlueEOM freq matched=True",
          f"matched={e.get('matched') if e else None}")
    st = eng.get_state("BlueEOM")
    check(close_enough(float(st.get("freq_hz", float("nan"))), 2e9, tol=1.0),
          "BlueEOM engine state freq_hz == 2e9", f"state={st.get('freq_hz')}")

    blue.set("power", -10)  # dBm
    log = eng.get_command_log("BlueEOM")
    e = last_write(log, ":POW")
    check(e is not None and e.get("cmd") == ":POW -10",
          "BlueEOM set('power', -10) -> ':POW -10'",
          f"cmd={e.get('cmd') if e else None!r}")
    check(bool(e and e.get("matched") is True),
          "BlueEOM power matched=True",
          f"matched={e.get('matched') if e else None}")
    st = eng.get_state("BlueEOM")
    check(close_enough(float(st.get("pow_dbm", float("nan"))), -10.0, tol=1e-9),
          "BlueEOM engine state pow_dbm == -10", f"state={st.get('pow_dbm')}")

    # get() 回读闭环（引擎 :FREQ? / :POW? 回包）
    f_rb = blue.get("freq")
    p_rb = blue.get("power")
    check(close_enough(float(f_rb), 2e9, tol=1.0),
          "BlueEOM get('freq') == 2e9 Hz", f"got {f_rb}")
    check(close_enough(float(p_rb), -10.0, tol=1e-9),
          "BlueEOM get('power') == -10 dBm", f"got {p_rb}")
    f_mhz = blue.get("freq", unit="MHz")
    check(close_enough(float(f_mhz), 2000.0, tol=1e-6),
          "BlueEOM get('freq', unit='MHz') == 2000", f"got {f_mhz}")

    # ------------------------------------------------------------------
    # 3) 连接复用：重复 set / 第二个适配器实例 共用同一持久后端
    # ------------------------------------------------------------------
    print("-" * 72)
    print("connection reuse")

    def backend_of(name):
        entries = getattr(mgr, "_entries", {})
        entry = entries.get(name)
        return entry.backend if entry is not None else None

    b1 = backend_of("BlueEOM")
    blue.set("frequency", 2.001e9, unit="")   # 规范名 + Hz
    blue.set("power", -9.5)
    b2 = backend_of("BlueEOM")
    check(b1 is b2 and b1 is not None and b1.is_open(),
          "BlueEOM backend stable across repeated set()",
          f"same={b1 is b2}")
    check(mgr.is_open("BlueEOM"), "ConnectionManager.is_open('BlueEOM')")

    blue2 = BlueEOMAdapter()          # 第二个实例 → 应复用池中连接
    blue2.open()
    b3 = backend_of("BlueEOM")
    check(b1 is b3, "second BlueEOMAdapter instance reuses same backend")

    # ------------------------------------------------------------------
    # 4) RedEOM
    # ------------------------------------------------------------------
    print("-" * 72)
    print("RedEOM")
    red = RedEOMAdapter()
    check(red.device_name == "RedEOM", "RedEOM.device_name")
    check(red.address == ("192.168.1.45", 5025), "RedEOM address",
          f"got {red.address}")
    red.open()
    red.set("freq", 331.1e6)
    red.set("power", -5)
    log = eng.get_command_log("RedEOM")
    ef = last_write(log, ":FREQ")
    ep = last_write(log, ":POW")
    check(ef is not None and ef.get("cmd") == ":FREQ 331.1MHz"
          and ef.get("matched") is True,
          "RedEOM set('freq', 331.1e6) -> ':FREQ 331.1MHz' matched=True",
          f"cmd={ef.get('cmd') if ef else None!r} matched={ef.get('matched') if ef else None}")
    check(ep is not None and ep.get("cmd") == ":POW -5"
          and ep.get("matched") is True,
          "RedEOM set('power', -5) -> ':POW -5' matched=True",
          f"cmd={ep.get('cmd') if ep else None!r} matched={ep.get('matched') if ep else None}")
    st = eng.get_state("RedEOM")
    check(close_enough(float(st.get("freq_hz", float("nan"))), 331.1e6, tol=2.0),
          "RedEOM engine state freq_hz ~= 331.1e6", f"state={st.get('freq_hz')}")
    check(close_enough(float(red.get("freq")), 331.1e6, tol=2.0),
          "RedEOM get('freq') roundtrip", f"got {red.get('freq')}")

    # ------------------------------------------------------------------
    # 5) RamanEOM（registry 端口 2000；含 modulation）
    # ------------------------------------------------------------------
    print("-" * 72)
    print("RamanEOM")
    raman = RamanEOMAdapter()
    check(raman.device_name == "RamanEOM", "RamanEOM.device_name")
    check(raman.address == ("192.168.1.16", 2000),
          "RamanEOM address == registry (192.168.1.16, 2000)",
          f"got {raman.address}")
    raman.open()
    raman.set("freq", 6808.65e6)
    raman.set("power", -12)
    log = eng.get_command_log("RamanEOM")
    ef = last_write(log, ":FREQ")
    ep = last_write(log, ":POW")
    check(ef is not None and ef.get("cmd") == ":FREQ 6808.65MHz"
          and ef.get("matched") is True,
          "RamanEOM set('freq', 6808.65e6) -> ':FREQ 6808.65MHz' matched=True",
          f"cmd={ef.get('cmd') if ef else None!r} matched={ef.get('matched') if ef else None}")
    check(ep is not None and ep.get("cmd") == ":POW -12"
          and ep.get("matched") is True,
          "RamanEOM set('power', -12) -> ':POW -12' matched=True",
          f"cmd={ep.get('cmd') if ep else None!r} matched={ep.get('matched') if ep else None}")
    st = eng.get_state("RamanEOM")
    check(close_enough(float(st.get("freq_hz", float("nan"))), 6808.65e6, tol=2.0),
          "RamanEOM engine state freq_hz ~= 6808.65e6",
          f"state={st.get('freq_hz')}")

    # modulation：命令表缺口（信息性）—— 命令应被引擎记录，但当前
    # keysight_eom_table 无 AM pattern，matched 预期为 False
    raman.set("modulation", "ON")
    log = eng.get_command_log("RamanEOM")
    em = [x for x in log if x.get("kind") == "write"
          and "AM:STATe" in str(x.get("cmd", ""))]
    check(len(em) >= 1 and em[-1].get("cmd") == ":SOUR:AM:STATe ON",
          "RamanEOM set('modulation', 'ON') -> ':SOUR:AM:STATe ON' logged",
          f"cmd={em[-1].get('cmd') if em else None!r}")
    if em:
        matched = em[-1].get("matched")
        if matched:
            info("RamanEOM modulation matched=True (AM pattern present)")
        else:
            info("RamanEOM modulation matched=False — keysight_eom_table 无 AM "
                 "pattern（已知命令表缺口，需表侧补充，不属适配器缺陷）")
    mod_rb = raman.get("modulation")
    check(mod_rb == "ON", "RamanEOM get('modulation') == 'ON'（回读空时缓存兜底）",
          f"got {mod_rb!r}")

    # ------------------------------------------------------------------
    # 6) 汇总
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
        print("C4A_SMOKE_RESULT=FAIL")
        return 1
    print("C4A_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
