"""
sim/adapter_smoke_mw.py — C4b 微波适配器 SIM_MODE 冒烟测试

测试目标（对应任务 t37 验证要求）：
1. enable_wiring_all() 语义等价启动（见下『接线说明』）
2. MWCarrierAdapter.set('freq', 7.39e9)
   → 断言 eng.get_command_log('MWCarrier') 出现 'FREQ 7390.0 MHz'
3. MWGenerator1Adapter.set('frequency', 7.39e9)
   → 'FREQ 7390.0e6' 入 MWGenerator_1 日志
4. MWGenerator2Adapter.set('freq', 255e6)
   → 'FREQ 255.0e6' 入 MWGenerator_2 日志
5. 统一参数名别名/单位换算/错误分支/status/get 缓存
6. 输出 C4B_SMOKE_RESULT=PASS

运行方式（同 C4a smoke）：
    python -m sim.adapter_smoke_mw
    或
    python sim/adapter_smoke_mw.py

接线说明（t35 遗留问题自愈）：
    instrument_registry.json 的 instruments 段含有 str 类型注释条目
    （_comment_t35_C2_*，t35 引入），wiring.install→register_all_from_registry
    对 str 调 .get('cmd_table') 会 AttributeError（t37 探针复现）。本 smoke
    在内存中剔除非 dict 条目后写临时副本再 enable_wiring(registry_path=…)。
    该副本仅少了注释条目，与生产 registry 的设备内容完全一致；不修改任何现有文件。
"""

from __future__ import annotations

import atexit
import json
import os
import re
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ["SIM_MODE"] = "1"

# 控制台编码兜底（GBK 终端无法输出 ✅/❌ 时改 UTF-8，避免 UnicodeEncodeError）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_FAILURES: list[str] = []


def check(ok: bool, msg: str) -> None:
    if ok:
        print(f"  ✅ {msg}")
    else:
        print(f"  ❌ {msg}")
        _FAILURES.append(msg)


def _bootstrap_wiring() -> None:
    """启用 stub + wiring（registry 去注释临时副本）。"""
    reg_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
    with open(reg_path, "r", encoding="utf-8") as f:
        registry = json.load(f)
    clean = dict(registry)
    clean["instruments"] = {
        k: v for k, v in registry["instruments"].items() if isinstance(v, dict)
    }
    fd, tmp_path = tempfile.mkstemp(suffix=".json", prefix="c4b_mw_registry_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    atexit.register(lambda: os.path.exists(tmp_path) and os.unlink(tmp_path))

    import sim_bootstrap
    sim_bootstrap.enable(force=True)
    sim_bootstrap.enable_visa_stub(force=True)
    sim_bootstrap.enable_serial_stub(force=True)
    ok = sim_bootstrap.enable_wiring(force=True, registry_path=tmp_path)
    if not ok:
        raise RuntimeError("enable_wiring failed")
    print(f"  wiring installed (registry sanitized: {len(clean['instruments'])} devices)")


def run() -> int:
    print("=" * 70)
    print("C4b 微波适配器冒烟测试（SIM_MODE）")
    print("=" * 70)

    _bootstrap_wiring()

    from sim import wiring
    from devices.adapters.mw import (
        MWCarrierAdapter,
        MWGenerator1Adapter,
        MWGenerator2Adapter,
    )

    w = wiring.get_wiring()
    eng = w.get_engine()
    print()

    # ---------- 1. MWCarrier ----------
    print("[MWCarrier] set('freq', 7.39e9) → 'FREQ 7390.0 MHz'")
    carrier = MWCarrierAdapter()
    check(carrier.name == "MWCarrier", "MWCarrierAdapter.name == 'MWCarrier'")
    check(carrier.device_name == "MWCarrier", "device_name 与 registry 一致")
    carrier.open()
    check(carrier.status().connected, "open 后 status().connected == True")
    carrier.set("freq", 7.39e9)

    mw_log = eng.get_command_log("MWCarrier")
    cmds = [e["cmd"] for e in mw_log]
    check("FREQ 7390.0 MHz" in cmds, f"MWCarrier 日志含 'FREQ 7390.0 MHz' (log={cmds})")
    for e in mw_log:
        m = re.match(r"^FREQ\s+([-+0-9.eE]+)\s*MHz$", e["cmd"])
        if m:
            hz = float(m.group(1)) * 1e6
            check(abs(hz - 7.39e9) < 1.0, f"命令语义正确：{e['cmd']!r} → {hz:.1f} Hz")
            break
    else:
        check(False, "MWCarrier 日志未发现可解析的 FREQ MHz 命令")

    # 别名 + 显式单位：同一命令
    eng.clear_command_log("MWCarrier")
    carrier.set("frequency", 7390.0, "MHz")
    cmds2 = [e["cmd"] for e in eng.get_command_log("MWCarrier")]
    check(cmds2 == ["FREQ 7390.0 MHz"], f"set('frequency', 7390.0, 'MHz') 同命令 (log={cmds2})")
    check(abs(carrier.get("frequency") - 7.39e9) < 1.0, "get('frequency') 缓存返回 SI Hz")
    check(abs(float(carrier.get("frequency", "MHz")) - 7390.0) < 1e-6, "get(unit='MHz') 换算正确")
    carrier.close()
    check(not carrier.status().connected, "close 后 status().connected == False")
    print()

    # ---------- 2. MWGenerator_1 ----------
    print("[MWGenerator_1] set('frequency', 7.39e9) → 'FREQ 7390.0e6'")
    gen1 = MWGenerator1Adapter()
    check(gen1.name == "MWGenerator_1", "MWGenerator1Adapter.name == 'MWGenerator_1'")
    gen1.open()
    gen1.set("frequency", 7.39e9)
    cmds1 = [e["cmd"] for e in eng.get_command_log("MWGenerator_1")]
    check("FREQ 7390.0e6" in cmds1, f"MWGenerator_1 日志含 'FREQ 7390.0e6' (log={cmds1})")
    gen1.close()
    print()

    # ---------- 3. MWGenerator_2 ----------
    print("[MWGenerator_2] set('freq', 255e6) → 'FREQ 255.0e6'")
    gen2 = MWGenerator2Adapter()
    check(gen2.name == "MWGenerator_2", "MWGenerator2Adapter.name == 'MWGenerator_2'")
    gen2.open()
    gen2.set("freq", 255e6)
    cmds2g = [e["cmd"] for e in eng.get_command_log("MWGenerator_2")]
    check("FREQ 255.0e6" in cmds2g, f"MWGenerator_2 日志含 'FREQ 255.0e6' (log={cmds2g})")
    gen2.close()
    print()

    # ---------- 4. 错误分支 ----------
    print("[错误分支]")
    try:
        carrier.set("power", 10.0)
        check(False, "未知参数应抛 ValueError")
    except ValueError:
        check(True, "set('power', …) → ValueError（仅 frequency/freq 合法）")
    try:
        carrier.set("frequency", 1.0, "dBm")
        check(False, "非法单位应抛 ValueError")
    except ValueError:
        check(True, "set('frequency', 1.0, 'dBm') → ValueError")
    try:
        carrier.get("nope")
        check(False, "get 未知参数应抛 KeyError")
    except KeyError:
        check(True, "get('nope') → KeyError")
    carrier.close()  # 幂等
    print()

    # ---------- 汇总 ----------
    print("=" * 70)
    if _FAILURES:
        print("C4B_SMOKE_RESULT=FAIL")
        for msg in _FAILURES:
            print(f"  ❌ {msg}")
        return 1
    print("C4B_SMOKE_RESULT=PASS")
    print("✅ 微波适配器冒烟测试全部通过")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(run())