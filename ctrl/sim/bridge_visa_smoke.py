"""
sim/bridge_visa_smoke.py — VisaBackend 与 StubInstrument 兼容验证（SIM_MODE）

验证目标（bridge/connection.py VisaBackend t52 修复）：
  1. VisaBackend.is_open() 对 StubInstrument 返回 True（无 .session 属性时
     退回 .closed 判断）；
  2. VisaBackend.write() / query() 在 sim 下不抛 'not open'；
  3. 命令经 StubInstrument → wiring → SCPI Engine 路由正确记录；
  4. VisaBackend.read() / query() 对缺失 .timeout 属性的 stub 安全；
  5. 真机路径逻辑不受影响（代码审阅：hasattr 守卫仅影响 stub 路径）。

跑法（项目根）：
    python sim/bridge_visa_smoke.py

成功输出末行：VISA_BACKEND_SIM_RESULT=PASS
"""

from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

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


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 72)
    print("VisaBackend + StubInstrument compat smoke test (SIM_MODE)")
    print("=" * 72)

    # 1) 启用全部 sim 接线
    import sim_bootstrap
    try:
        result = sim_bootstrap.enable_wiring_all(force=True)
        check(all(result.values()), "sim_bootstrap.enable_wiring_all", str(result))
    except Exception as exc:
        info("enable_wiring_all failed -> fallback", repr(exc))
        stubs = {
            "pydaqmx": sim_bootstrap.enable(force=True),
            "pyvisa": sim_bootstrap.enable_visa_stub(force=True),
            "serial": sim_bootstrap.enable_serial_stub(force=True),
        }
        check(all(stubs.values()), "sim_bootstrap stubs enabled", str(stubs))
        ok = sim_bootstrap.enable_wiring(force=True)
        check(bool(ok), "sim_bootstrap.enable_wiring (fallback)")

    from ctrl.sim import wiring
    w = wiring.get_wiring()
    check(w is not None, "wiring installed")
    if w is None:
        print("VISA_BACKEND_SIM_RESULT=FAIL")
        return 1
    eng = w.get_engine()

    # ------------------------------------------------------------------
    # 2) 直接测试 VisaBackend + StubInstrument
    # ------------------------------------------------------------------
    print("-" * 72)
    print("VisaBackend direct test (StubInstrument)")

    from ctrl.bridge.connection import VisaBackend

    # 用 MWGenerator_1 的 GPIB::23 地址（registry 中有路由）
    # 注意：MWGenerator_1 注册为 keysight_awg 命令表，但裸 FREQ {val}e6
    # 格式不在任何 pattern 中（需 SOUR 前缀或单位后缀）。本测试用 SOUR1:FREQ
    # 格式验证 VisaBackend 传输链路正确；裸 FREQ 格式匹配是已知前置问题
    # （MW 适配器自行处理格式，不依赖 VisaBackend）。
    visa = VisaBackend("GPIB::23")

    # open 前 is_open 应为 False
    check(visa.is_open() is False, "VisaBackend.is_open() before open == False")

    # open — sim 下 pyvisa 被 stub 注入，应创建 StubInstrument
    visa.open()
    check(visa.is_open() is True,
          "VisaBackend.is_open() after open == True (StubInstrument compat)",
          f"resource type={type(visa._resource).__name__}")

    # 确认是 StubInstrument
    is_stub = type(visa._resource).__name__ == "StubInstrument"
    check(is_stub, "resource is StubInstrument (sim mode)",
          f"type={type(visa._resource).__name__}")

    # 验证 StubInstrument 无 .session 属性（根因确认）
    has_session = hasattr(visa._resource, "session")
    check(has_session is False,
          "StubInstrument has no .session (root cause confirmed)")

    # ------------------------------------------------------------------
    # 3) write — 不应抛 'not open'
    # ------------------------------------------------------------------
    print("-" * 72)
    print("VisaBackend.write() test")

    try:
        # 用 SOUR1:FREQ 格式（keysight_awg_table 可匹配）验证传输链路
        visa.write("SOUR1:FREQ 7390MHz")
        check(True, "VisaBackend.write() did not raise 'not open'")
    except ConnectionError as e:
        check(False, "VisaBackend.write() raised ConnectionError", str(e))
    except Exception as e:
        check(False, "VisaBackend.write() raised unexpected error", str(e))

    # 验证命令进入 SCPI Engine
    routed_name = w.name_from_visa_address("GPIB::23")
    info(f"visa address GPIB::23 routed to engine name", f"name={routed_name}")

    if routed_name:
        log = eng.get_command_log(routed_name)
        freq_writes = [e for e in log
                       if e.get("kind") == "write"
                       and "FREQ" in str(e.get("cmd", ""))]
        check(len(freq_writes) >= 1,
              f"Engine received FREQ command for {routed_name}",
              f"log entries={len(freq_writes)}")
        if freq_writes:
            last = freq_writes[-1]
            check(last.get("matched") is True,
                  f"FREQ command matched=True",
                  f"cmd={last.get('cmd')} matched={last.get('matched')}")

    # ------------------------------------------------------------------
    # 4) query — 不应抛 'not open' 或 AttributeError(timeout)
    # ------------------------------------------------------------------
    print("-" * 72)
    print("VisaBackend.query() test")

    try:
        resp = visa.query("FREQ?")
        check(True, "VisaBackend.query() did not raise", f"response={resp!r}")
    except ConnectionError as e:
        check(False, "VisaBackend.query() raised ConnectionError", str(e))
    except AttributeError as e:
        check(False, "VisaBackend.query() raised AttributeError (timeout)", str(e))
    except Exception as e:
        check(False, "VisaBackend.query() raised unexpected error", str(e))

    # ------------------------------------------------------------------
    # 5) read — 不应抛 AttributeError(timeout)
    # ------------------------------------------------------------------
    print("-" * 72)
    print("VisaBackend.read() test")

    try:
        resp = visa.read(timeout=0.5)
        check(True, "VisaBackend.read() did not raise", f"response={resp!r}")
    except AttributeError as e:
        check(False, "VisaBackend.read() raised AttributeError (timeout)", str(e))
    except Exception as e:
        # read on stub may return empty string; other errors are OK to note
        info("VisaBackend.read() raised", f"{type(e).__name__}: {e}")
        check(True, "VisaBackend.read() no AttributeError")

    # ------------------------------------------------------------------
    # 6) ConnectionManager 集成路径
    # ------------------------------------------------------------------
    print("-" * 72)
    print("ConnectionManager visa backend integration")

    from ctrl.bridge.connection import get_manager
    mgr = get_manager()

    # 注册 MWGenerator_1 为 visa 后端
    mgr.register("MWGenerator_1", "visa", {"address": "GPIB::23"})
    mgr.open("MWGenerator_1")
    check(mgr.is_open("MWGenerator_1"),
          "ConnectionManager.is_open('MWGenerator_1') via VisaBackend")

    # 通过 ConnectionManager 写入（用 keysight_awg_table 可匹配的格式）
    entry = mgr.get("MWGenerator_1")
    try:
        entry.write("SOUR1:FREQ 255MHz")
        check(True, "ConnectionManager entry.write() succeeded")
    except Exception as e:
        check(False, "ConnectionManager entry.write() failed", str(e))

    # 验证引擎收到命令
    if routed_name:
        log = eng.get_command_log(routed_name)
        freq_writes2 = [e for e in log
                        if e.get("kind") == "write"
                        and "255" in str(e.get("cmd", ""))]
        check(len(freq_writes2) >= 1,
              f"Engine received SOUR1:FREQ 255MHz for {routed_name}",
              f"log entries={len(freq_writes2)}")

    # ------------------------------------------------------------------
    # 7) close 幂等
    # ------------------------------------------------------------------
    visa.close()
    check(visa.is_open() is False, "VisaBackend.is_open() after close == False")
    visa.close()  # 幂等
    check(True, "VisaBackend.close() idempotent")

    # ------------------------------------------------------------------
    # 8) 汇总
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
        print("VISA_BACKEND_SIM_RESULT=FAIL")
        return 1
    print("VISA_BACKEND_SIM_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
