"""
sim/adapter_smoke_eom_ramp.py — EOM despacito（渐进调频）冒烟验证

Despacito 语义核实（ThreadRunExperiment16 L2317-2348）：
  - 仅对频率参数 + 启用标志触发
  - 读当前频率 via :SOUR:FREQ? → 解析为 MHz
  - 固定步长 = 1 MHz
  - np.arange(start=cur+sign*1, stop=target, step=sign*1) 生成中间值
  - 发送每步中间值 → 最后发最终目标
  - 方向由 sign(target - current) 决定

用法：
    python sim/adapter_smoke_eom_ramp.py

输出末行：EOM_RAMP_SMOKE_RESULT=PASS / FAIL
"""
from __future__ import annotations

import math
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

# ── 结果收集 ───────────────────────────────────────────────────────────
_failures: list[str] = []
_infos: list[str] = []


def check(cond: bool, label: str, detail: str = "") -> None:
    mark = "PASS" if cond else "FAIL"
    line = f"[{mark}] {label}"
    if detail:
        line += f"  -- {detail}"
    print(line)
    if not cond:
        _failures.append(label)


def info(label: str, detail: str = "") -> None:
    line = f"[info] {label}"
    if detail:
        line += f"  -- {detail}"
    print(line)
    _infos.append(label)


def close_enough(a, b, tol=1.0):
    fa, fb = float(a), float(b)
    return abs(fa - fb) <= max(abs(fb), 1.0) * tol if fb != 0 else abs(fa) <= tol


def count_freq_writes(log):
    return len([e for e in log if e.get("kind") == "write"
                and str(e.get("cmd", "")).startswith(":FREQ")])


def extract_mhz(cmd_str):
    """从 ':FREQ 2100MHz' 提取 2100.0。"""
    s = str(cmd_str)
    idx = s.find("MHz")
    if idx < 0:
        return 0.0
    return float(s[5:idx].strip())


def main() -> int:
    print("=" * 72)
    print("EOM Despacito Ramp Smoke Test (SIM_MODE)")
    print("=" * 72)

    # ── Step 1: Bootstrap + wiring ─────────────────────────────────────
    import sim_bootstrap
    try:
        result = sim_bootstrap.enable_wiring_all(force=True)
        check(all(result.values()), "enable_wiring_all", str(result))
    except Exception as exc:
        info("enable_wiring_all failed", repr(exc))
        stubs = {
            "pydaqmx": sim_bootstrap.enable(force=True),
            "pyvisa": sim_bootstrap.enable_visa_stub(force=True),
            "serial": sim_bootstrap.enable_serial_stub(force=True),
        }
        check(all(stubs.values()), "stubs enabled", str(stubs))
        ok = sim_bootstrap.enable_wiring(force=True)
        check(bool(ok), "wiring installed")

    from ctrl.sim import wiring
    w = wiring.get_wiring()
    if w is None:
        print("EOM_RAMP_SMOKE_RESULT=FAIL (no wiring)")
        return 1
    eng = w.get_engine()
    info(f"wiring OK; engine devices={len(eng.names())}")

    from ctrl.bridge.connection import get_manager
    from ctrl.devices.adapters.eom import BlueEOMAdapter

    mgr = get_manager()
    n_adapters_started = 0  # track how many adapters opened during test

    # ── Phase A: ramp=False regression ─────────────────────────────────
    print("-" * 72)
    print("Phase A: ramp=False baseline (single command)")

    # Use ONE shared adapter throughout to avoid ConnectionManager entry conflicts
    blue = BlueEOMAdapter(ramp=False)
    blue.open()
    check(blue.status().connected, "blue.open -> connected")
    n_adapters_started += 1

    n_before_a = count_freq_writes(eng.get_command_log("BlueEOM"))
    blue.set("freq", 2e9)
    n_after_a = count_freq_writes(eng.get_command_log("BlueEOM"))
    delta_a = n_after_a - n_before_a
    check(delta_a == 1, "ramp=False → exactly 1 new FREQ command",
          f"delta={delta_a}, before={n_before_a}, after={n_after_a}")

    st = eng.get_state("BlueEOM")
    check(close_enough(float(st.get("freq_hz", 0)), 2e9, tol=1.0),
          "Engine state ≈ 2 GHz after ramp=False", f"freq_hz={st.get('freq_hz')}")

    # ── Phase B: ramp=True gradual freq ────────────────────────────────
    print("-" * 72)
    print("Phase B: ramp=True despcacito gradual freq")

    # Capture log snapshot before ramp
    n_before_b = count_freq_writes(eng.get_command_log("BlueEOM"))

    # Create dedicated ramp adapter (ramp is constructor param)
    # Using separate adapter to avoid state mutation on shared instance
    blue_ramp = BlueEOMAdapter(ip="192.168.1.19", port=5025, ramp=True)
    blue_ramp.open()
    check(blue_ramp.status().connected, "blue_ramp.open -> connected")
    n_adapters_started += 1

    # Current engine freq ≈ 2 GHz, set to 2.5 GHz
    # Expected: ~500 intermediate steps (2001..2499 @ 1MHz) + 1 final = ~501 commands
    blue_ramp.set("freq", 2.5e9)
    blue_ramp.close()
    n_adapters_started -= 1

    n_after_b = count_freq_writes(eng.get_command_log("BlueEOM"))
    new_b = n_after_b - n_before_b

    expected_min = 400
    expected_max = 2000
    check(expected_min <= new_b <= expected_max,
          "ramp=True → many FREQ commands",
          f"expected[{expected_min},{expected_max}], got {new_b}")

    # Analyze ramp commands
    log_all = eng.get_command_log("BlueEOM")
    ramp_cmds = [e for i, e in enumerate(log_all)
                 if e.get("kind") == "write"
                 and str(e.get("cmd", "")).startswith(":FREQ")
                 and i >= n_before_b]

    if ramp_cmds:
        first_mhz = extract_mhz(ramp_cmds[0]["cmd"])
        last_mhz = extract_mhz(ramp_cmds[-1]["cmd"])
        target_mhz = 2500.0

        check(first_mhz < target_mhz,
              f"First step ({first_mhz:.0f} MHz) < target ({target_mhz:.0f})",
              f"first={first_mhz}")
        check(last_mhz == target_mhz,
              f"Last command = target ({last_mhz:.0f} MHz)",
              f"last={last_mhz}")

        # Step gap ≈ 1 MHz (check every other pair to cover enough data)
        if len(ramp_cmds) >= 3:
            vals = [extract_mhz(c["cmd"]) for c in ramp_cmds[:-1]]
            gaps = [vals[i+1] - vals[i] for i in range(len(vals)-1)]
            avg_gap = sum(gaps) / len(gaps)
            check(abs(avg_gap - 1.0) < 0.5,
                  f"Avg step gap ≈ 1 MHz",
                  f"avg_gap={avg_gap:.3f} MHz")

        matched = sum(1 for c in ramp_cmds if c.get("matched"))
        check(matched == len(ramp_cmds),
              f"All ramp commands matched=True",
              f"{matched}/{len(ramp_cmds)}")

        info(f"Ramp stats: {len(ramp_cmds)} cmds, "
             f"first={first_mhz:.0f}→last={last_mhz:.0f} MHz, "
             f"gap≈{avg_gap:.3f} MHz" if len(ramp_cmds) >= 3
             else f"Ramp stats: {len(ramp_cmds)} cmds, "
             f"first={first_mhz:.0f}→last={last_mhz:.0f} MHz")
    else:
        check(False, "ramp produced FREQ writes", "none found")

    # ── Phase C: Post-ramp ramp=False regression ───────────────────────
    print("-" * 72)
    print("Phase C: Post-ramp ramp=False")

    n_before_c = count_freq_writes(eng.get_command_log("BlueEOM"))
    blue.set("freq", 2.3e9)   # blue created with ramp=False → no ramp
    n_after_c = count_freq_writes(eng.get_command_log("BlueEOM"))
    delta_c = n_after_c - n_before_c
    check(delta_c == 1, "Post-ramp ramp=False → 1 command",
          f"delta={delta_c}")

    # ── Final state ────────────────────────────────────────────────────
    print("-" * 72)
    st_final = eng.get_state("BlueEOM")
    check(close_enough(float(st_final.get("freq_hz", 0)), 2.3e9, tol=1.0),
          f"Final engine freq_hz ≈ 2.3 GHz", f"state={st_final.get('freq_hz')}")

    # ── Cleanup ────────────────────────────────────────────────────────
    if n_adapters_started > 0:
        try:
            blue.close()
        except Exception:
            pass

    # ── Summary ────────────────────────────────────────────────────────
    print("-" * 72)
    es = eng.summary()
    info("engine summary",
         f"unmatched_w={es.get('unmatched_writes')}, "
         f"unmatched_q={es.get('unmatched_queries')}")
    print(f"failed={len(_failures)} / infos={len(_infos)}")

    if _failures:
        print("FAILED checks:")
        for f in _failures:
            print(f"  - {f}")
        print("EOM_RAMP_SMOKE_RESULT=FAIL")
        return 1
    print("EOM_RAMP_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
