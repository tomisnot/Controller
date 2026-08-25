"""
sim/adapter_smoke_electrode.py — C4b 3D 电极适配器 SIM_MODE 冒烟测试

测试目标（对应任务 t37 验证要求）：
1. enable_wiring_all() 语义等价启动（同 adapter_smoke_mw.py 的 registry 自愈说明）
2. ElectrodeAdapter('V101').set('voltage', 0.163)
   → 断言 eng.get_command_log('V101') 含 'C1:BSWV WVTP,DC,OFST,0.163'
3. offset 参数（mV → V 换算）与显式单位覆盖
4. 全部 8 个电极（V000..V111）逐设备名落各自引擎日志
5. 未知电极名 / 未知参数 / get 缓存 / status
6. 输出 C4B_SMOKE_RESULT=PASS

运行方式（同 C4a smoke）：
    python -m sim.adapter_smoke_electrode
    或
    python sim/adapter_smoke_electrode.py
"""

from __future__ import annotations

import atexit
import json
import os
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
    """启用 stub + wiring（registry 去注释临时副本，同 adapter_smoke_mw.py）。"""
    reg_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
    with open(reg_path, "r", encoding="utf-8") as f:
        registry = json.load(f)
    clean = dict(registry)
    clean["instruments"] = {
        k: v for k, v in registry["instruments"].items() if isinstance(v, dict)
    }
    fd, tmp_path = tempfile.mkstemp(suffix=".json", prefix="c4b_elec_registry_")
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
    print("C4b 3D 电极适配器冒烟测试（SIM_MODE）")
    print("=" * 70)

    _bootstrap_wiring()

    from sim import wiring
    from devices.adapters.electrode import ElectrodeAdapter

    w = wiring.get_wiring()
    eng = w.get_engine()
    print()

    # ---------- 1. V101 voltage 命令 ----------
    print("[V101] set('voltage', 0.163) → 'C1:BSWV WVTP,DC,OFST,0.163'")
    e101 = ElectrodeAdapter("V101")
    check(e101.name == "V101", "ElectrodeAdapter('V101').name == 'V101'")
    check(e101.device_name == "V101", "device_name 与 registry labels 一致")
    com_expected = "C1:BSWV WVTP,DC,OFST,0.163"
    e101.open()
    check(e101.status().connected, "open 后 status().connected == True")
    e101.set("voltage", 0.163)

    log101 = eng.get_command_log("V101")
    cmds101 = [e["cmd"] for e in log101]
    check(com_expected in cmds101, f"V101 日志含 {com_expected!r} (log={cmds101})")
    check(e101.get("voltage") == 0.163, "get('voltage') 缓存返回 0.163")
    e101.close()
    check(not e101.status().connected, "close 后 status().connected == False")
    print()

    # ---------- 2. offset 参数（mV → V 换算） ----------
    print("[V101] offset 参数映射")
    e101b = ElectrodeAdapter("V101")
    e101b.open()
    eng.clear_command_log("V101")
    e101b.set("offset", 163)  # 163 mV → 0.163 V
    cmds = [e["cmd"] for e in eng.get_command_log("V101")]
    check(com_expected in cmds, f"set('offset', 163)（mV）→ 同一命令 (log={cmds})")
    check(e101b.get("offset") == 163, "get('offset') 缓存返回原始 mV 值")

    eng.clear_command_log("V101")
    e101b.set("offset", 0.163, "V")  # 显式 V 单位
    cmds_v = [e["cmd"] for e in eng.get_command_log("V101")]
    check(com_expected in cmds_v, f"set('offset', 0.163, 'V') → 同一命令 (log={cmds_v})")

    eng.clear_command_log("V101")
    e101b.set("voltage", 163, "mV")  # voltage 显式 mV 单位
    cmds_mv = [e["cmd"] for e in eng.get_command_log("V101")]
    check(com_expected in cmds_mv, f"set('voltage', 163, 'mV') → 同一命令 (log={cmds_mv})")
    e101b.close()
    print()

    # ---------- 3. 全部 8 电极逐设备名落日志 ----------
    print("[8 电极全覆盖]")
    all_ok = True
    expected_map = {
        "V000": ("C1", "192.168.1.33"), "V001": ("C1", "192.168.1.32"),
        "V010": ("C2", "192.168.1.33"), "V011": ("C2", "192.168.1.32"),
        "V100": ("C1", "192.168.1.34"), "V101": ("C1", "192.168.1.35"),
        "V110": ("C2", "192.168.1.34"), "V111": ("C2", "192.168.1.35"),
    }
    for label, (ch, ip) in sorted(expected_map.items()):
        eng.clear_command_log(label)
        ad = ElectrodeAdapter(label)
        ad.open()
        ad.set("voltage", 0.163)
        cmds_l = [e["cmd"] for e in eng.get_command_log(label)]
        want = f"{ch}:BSWV WVTP,DC,OFST,0.163"
        if want in cmds_l and ad.status().connected:
            print(f"  ✅ {label} ({ip} {ch}) → {want}")
        else:
            print(f"  ❌ {label} ({ip} {ch}) log={cmds_l}")
            all_ok = False
            _FAILURES.append(f"{label}: no {want!r} in engine log")
        ad.close()
    check(all_ok, "8 电极全部按各自 device_name 落引擎日志")
    print()

    # ---------- 4. 钳位 + 错误分支 ----------
    print("[钳位 + 错误分支]")
    e_clamp = ElectrodeAdapter("V000")
    e_clamp.open()
    eng.clear_command_log("V000")
    e_clamp.set("voltage", 15.0)  # 超 ±10V → 钳位到 10.0
    cmds_c = [e["cmd"] for e in eng.get_command_log("V000")]
    check("C1:BSWV WVTP,DC,OFST,10.0" in cmds_c, f"电压超范围钳位到 ±10V (log={cmds_c})")
    e_clamp.close()

    try:
        ElectrodeAdapter("V999")
        check(False, "未知电极名应抛 ValueError")
    except ValueError:
        check(True, "ElectrodeAdapter('V999') → ValueError")

    e_err = ElectrodeAdapter("V101")
    e_err.open()
    try:
        e_err.set("frequency", 1e6)
        check(False, "未知参数应抛 ValueError")
    except ValueError:
        check(True, "set('frequency', …) → ValueError（仅 voltage/offset）")
    try:
        e_err.set("voltage", 1.0, "A")
        check(False, "非法单位应抛 ValueError")
    except ValueError:
        check(True, "set('voltage', 1.0, 'A') → ValueError")
    try:
        e_err.get("nope")
        check(False, "get 未知参数应抛 KeyError")
    except KeyError:
        check(True, "get('nope') → KeyError")
    e_err.close()
    print()

    # ---------- 汇总 ----------
    print("=" * 70)
    if _FAILURES:
        print("C4B_SMOKE_RESULT=FAIL")
        for msg in _FAILURES:
            print(f"  ❌ {msg}")
        return 1
    print("C4B_SMOKE_RESULT=PASS")
    print("✅ 电极适配器冒烟测试全部通过")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(run())