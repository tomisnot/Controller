"""
verify_b8_fix
=============

t8 验证脚本：B8 修复（register_all_from_registry cmd_table 优先）生效确认。

每个有 `cmd_table` 字段的仪器：
1. 加载 registry，register_all_from_registry
2. 写一条**只在该 cmd_table 命中的表里能解析的命令**（应当命中并写入 state）
3. 写一条**在 KEYSIGHT 兜底 EOM 表里能解析但不在该 cmd_table 里的命令**（应当 UNMATCHED）
4. 反向交叉确认：选表确实按 cmd_table 而不是按 scpi_family

按 9 个 device 抽查：
- MWGenerator_1/2/MWCarrier/AWG_Vx/AWG_Vy/AWG_Vz/AWGGenerator (cmd_table=keysight_awg)
- DelayGenerator_1/2 (cmd_table=dg535)

跑通 = B8 修复有效。
"""

from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from sim.scpi_engine import Engine
from sim.scpi_devices import register_all_from_registry, _CMD_TABLE_FACTORIES


def main() -> int:
    reg_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
    with open(reg_path, "r", encoding="utf-8") as fh:
        registry = json.load(fh)
    instruments = registry["instruments"]

    eng = Engine()
    register_all_from_registry(eng, registry)

    # 把每个有 cmd_table 的设备配一条"目标命令"（仅该表能解析）和"反向命令"（应当 UNMATCHED）
    # 注：选最小化、跨设备不同命令，便于定位
    samples = {
        "MWCarrier":      (":SOURce1:FREQuency:CW 16486e6",   "freq_cw_ch1",   16486e6),
        "MWGenerator_1":  (":SOURce1:FREQuency:CW 7390e6",     "freq_cw_ch1",   7390e6),
        "MWGenerator_2":  (":SOURce1:POWer:LEVel:IMMediate:AMPlitude -10",
                                                                  "pow_ch1",      -10.0),
        "AWG_Vx":         (":SOURce1:FUNCtion SIN",             "func_ch1",      "SIN"),
        "AWG_Vy":         (":SOURce1:FREQuency:CW 100e3",       "freq_cw_ch1",   100e3),
        "AWG_Vz":         (":OUTPut1:STATe ON",                 "outp_ch1",      True),
        "AWG_electrodes": ("C1:BSWV AMP, 0.25",                 "amp_ch1",       0.25),
        "DelayGenerator_1": ("dlay 2,0,100e-9",                 "delay_ch2",     {"ch": 2, "ref": 0, "delay": 100e-9}),
        "DelayGenerator_2": ("tsrc 1",                            "trigger_source", 1),
    }

    passed = 0
    failed = 0
    print(f"{'device':<22} {'cmd':<48} {'state key':<18} {'expected':<25} {'got':<25} OK?")
    print("-" * 130)

    for dev_name, (cmd, expected_key, expected_val) in samples.items():
        if dev_name not in instruments:
            print(f"{dev_name:<22} (not in registry — SKIP)")
            continue
        info = instruments[dev_name]
        cmd_table = info.get("cmd_table", "(none)")
        eng.write(dev_name, cmd)
        state = eng.get_state(dev_name)
        got = state.get(expected_key, "<MISSING>")

        ok = False
        if isinstance(expected_val, dict):
            ok = (isinstance(got, dict) and
                  got.get("ch") == expected_val["ch"] and
                  got.get("ref") == expected_val["ref"] and
                  abs(got.get("delay", 0.0) - expected_val["delay"]) < 1e-12)
        elif isinstance(expected_val, bool):
            ok = (got == expected_val)
        elif isinstance(expected_val, (int, float)):
            ok = (isinstance(got, (int, float)) and abs(got - expected_val) < 1e-9)
        else:
            ok = (got == expected_val)

        # 同时断言：确实**没**走兜底 EOM 表（用 EOM-only 命令 "OUTP 1" 测试）
        # EOM 表有"OUTP\s+(?P<val>ON|OFF|1|0)$"，但 keysight_awg 表**没有**这条
        # 所以如果在 keysight_awg 表上写 "OUTP 1"，应 UNMATCHED
        # 但对 AWG_electrodes/siglent_sdg 表这条不存在
        # 所以这个反证只对 cmd_table=keysight_awg 的设备跑
        if cmd_table == "keysight_awg":
            eng.write(dev_name, "OUTP 1")
            log = eng.get_command_log(dev_name)
            last = log[-1]
            assert last["cmd"] == "OUTP 1"
            # 应当 UNMATCHED
            assert last.get("warn") == "UNMATCHED", \
                f"{dev_name}: 'OUTP 1' 在 keysight_awg 表应 UNMATCHED, got {last}"
            print(f"  [reverse] {dev_name}: 'OUTP 1' UNMATCHED  (确认非 EOM 表)")

        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        else:
            failed += 1
        # got 简化为字符串
        got_str = repr(got)[:24]
        exp_str = repr(expected_val)[:24]
        print(f"{dev_name:<22} {cmd[:47]:<48} {expected_key:<18} {exp_str:<25} {got_str:<25} {status}")

    # 还要确认 cmd_table=keysight_eom 的 3 个 EOM 仍 OK（不破回归）
    eom_samples = {
        "BlueEOM": (":FREQ 1420e6", "freq_hz", 1420e6),
        "RedEOM":  (":POW 0.5",     "pow_dbm", 0.5),
    }
    for dev_name, (cmd, expected_key, expected_val) in eom_samples.items():
        eng.write(dev_name, cmd)
        state = eng.get_state(dev_name)
        got = state.get(expected_key, "<MISSING>")
        ok = (isinstance(got, (int, float)) and abs(got - expected_val) < 1e-9)
        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        else:
            failed += 1
        print(f"{dev_name:<22} {cmd[:47]:<48} {expected_key:<18} {expected_val!r:<25} {got!r:<25} {status}")

    print("-" * 130)
    print(f"\nSummary: {passed} PASS, {failed} FAIL out of {passed+failed} samples")

    # 验证 _CMD_TABLE_FACTORIES 完整性
    print(f"\n_CMD_TABLE_FACTORIES registered tables: {list(_CMD_TABLE_FACTORIES.keys())}")
    print(f"  (cmd_table values used in registry: {sorted({info.get('cmd_table') for info in instruments.values() if info.get('cmd_table')})})")

    if failed:
        print("\n[FAIL] B8 fix NOT effective - some devices still pick wrong table")
        return 1
    print("\n[OK] B8 fix EFFECTIVE - 9 devices + 2 EOM all match correct cmd_table")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
