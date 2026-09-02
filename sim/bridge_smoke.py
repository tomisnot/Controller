"""
sim/bridge_smoke.py — C5a DeviceBridge 核心冒烟验证（SIM_MODE）

验证目标（bridge/core.py DeviceBridge）：
  1. get_bridge() 单例语义（多次调用返回同一实例）
  2. assemble() 自动装配适配器（预登记适配器类 → 实例化）
  3. set() 分发到 SetpointPort.set()（统一参数名）
  4. get() 回读闭环
  5. upload_waveform() 分发到 WaveformPort
  6. trigger() 分发到 WaveformPort
  7. command_log() 记录全部操作（NormalizedCommand 列表）
  8. status() 返回 DeviceState dict
  9. open() / close() 幂等

跑法（项目根）：
    python -m sim.bridge_smoke
    或
    python sim/bridge_smoke.py

成功输出末行：C5A_SMOKE_RESULT=PASS
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("SIM_MODE", "1")

# 控制台编码兜底
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ---------------------------------------------------------------------------
# Step 0: 激活 sim 环境（必须在导入适配器前）
# ---------------------------------------------------------------------------

import sim_bootstrap
sim_bootstrap.enable_wiring_all(force=True)

from bridge.connection import reset_manager
reset_manager()

# ---------------------------------------------------------------------------

_FAILURES: list[str] = []


def check(ok: bool, msg: str) -> None:
    if ok:
        print(f"  [OK] {msg}")
    else:
        print(f"  [FAIL] {msg}")
        _FAILURES.append(msg)


def info(msg: str) -> None:
    print(f"  [info] {msg}")


# ---------------------------------------------------------------------------
# Step 1: 清理 registry（去除 JSON 注释）
# ---------------------------------------------------------------------------

def _patch_registry() -> str:
    reg_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
    with open(reg_path, "r", encoding="utf-8") as f:
        raw = f.read()
    import re
    clean = re.sub(r"//.*$", "", raw, flags=re.MULTILINE)
    fd, tmp = tempfile.mkstemp(suffix=".json", prefix="bridge_smoke_reg_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(clean)
    return tmp


_REGISTRY_PATH = _patch_registry()


# ---------------------------------------------------------------------------
# Step 2: 获取 engine 并注册测试设备
# ---------------------------------------------------------------------------

from sim import wiring as _wiring_mod
_wiring = _wiring_mod.get_wiring()
_engine = _wiring.engine


def _ensure_engine_device(name: str, table_fn, state: dict = None) -> None:
    if not _engine.has(name):
        _engine.register(name, table_fn(), state=state or {})
        info(f"engine.register({name!r})")


# ---------------------------------------------------------------------------
# Step 3: 加载 specs（使用清理后的 registry）
# ---------------------------------------------------------------------------

from bridge.spec import load_specs

_known_devices = {
    "BlueEOM", "RedEOM",
    "MWCarrier", "MWGenerator_1", "MWGenerator_2",
    "V000", "V001", "V010", "V011",
    "V100", "V101", "V110", "V111",
    "AWGGenerator",
    "VSG_SinolinkSLVS44A",
    "Arduino",
    "PulseStreamer",
    "DelayGenerator_1",
    # AWG_electrodes is a metadata container; individual labels are inside it.
    # They are loaded by _load_specs() as top-level keys.
    # These must also be listed here so specs are loaded for them.
}


def _load_specs() -> dict:
    # t118 S2：load_specs 改从适配器说明书派生（不再读 registry JSON）
    specs = load_specs()
    return {k: v for k, v in specs.items() if k in _known_devices}


# ---------------------------------------------------------------------------
# Step 4: 重置 bridge 单例（确保每次测试干净）
# ---------------------------------------------------------------------------

def _reset_bridge() -> None:
    import bridge.core as _core
    with _core._BRIDGE_LOCK:
        _core._BRIDGE = None


_reset_bridge()


# ---------------------------------------------------------------------------
# 冒烟测试主流程
# ---------------------------------------------------------------------------

def run() -> bool:
    print("\n=== [C5a DeviceBridge Smoke Test] ===\n")

    # 0. 注册关键设备到 engine（wiring 路由需要）
    # MW adapters use VISA stubs → stubs_pyvisa → wiring → engine.
    from sim.device_tables import siglent_sdg_table, keysight_eom_table, keysight_awg_table, vsg_slvs44a_table

    _engine_registrations = {
        "BlueEOM":             (keysight_eom_table(), {}),
        "MWCarrier":           (keysight_awg_table(), {"freq_cw": 2e9}),
        "MWGenerator_1":       (keysight_awg_table(), {}),
        "V101":               (siglent_sdg_table(), {}),
        "AWGGenerator":       (siglent_sdg_table(), {}),
        "VSG_SinolinkSLVS44A": (vsg_slvs44a_table(), {"freq_cw_ch1": 0.0}),
    }
    for name, (table, state) in _engine_registrations.items():
        if not _engine.has(name):
            _engine.register(name, table, state=state)

    # 清除历史日志
    for name in _engine.names():
        _engine.clear_command_log(name)

    # 0b. 加载 specs
    print("[1/8] Load specs...")
    specs = _load_specs()
    check(len(specs) > 0, f"loaded {len(specs)} device specs")
    info(f"specs: {sorted(specs.keys())}")

    # 1. get_bridge() 单例
    print("\n[2/8] Single-instance semantics...")
    from bridge.core import get_bridge, DeviceBridge
    b1 = get_bridge(specs=specs, sim_mode=True)
    b2 = get_bridge()
    check(b1 is b2, "get_bridge() returns same instance")
    check(isinstance(b1, DeviceBridge), "instance is DeviceBridge")
    info(f"bridge id={id(b1)}")

    # 2. assemble() — 自动装配适配器
    print("\n[3/8] Auto-assembly...")
    b = b1
    b.assemble()
    adapters = b.adapters()
    check(len(adapters) > 0, f"assembled {len(adapters)} adapters")
    info(f"adapters: {sorted(adapters.keys())}")

    # 检查关键适配器已装配
    for dev in ("BlueEOM", "MWCarrier", "AWGGenerator"):
        check(dev in adapters, f"{dev} adapter assembled")

    # 3. open() / close() 幂等
    print("\n[4/8] open/close idempotency...")
    b.open()
    b.open()   # 幂等
    b.close()
    b.close()  # 幂等
    check(True, "open/close idempotent (no exception)")

    # 4. set() / get() 分发 + 命令日志
    print("\n[5/8] set/get dispatch + command log...")

    # 4a. SetpointPort — BlueEOM（bridge 分发）
    b.open("BlueEOM")
    b.set("BlueEOM", "frequency", 1420e6)
    b.set("BlueEOM", "power", -10.0)

    # 4b. ElectrodeAdapter 直接测试（V101 在 registry 中为 nested label，bridge 无法装配）
    from devices.adapters.electrode import ElectrodeAdapter
    ea = ElectrodeAdapter(device_name="V101")
    ea.open()
    ea.set("voltage", 0.163)
    ea.close()

    # 4c. MWCarrier/MWGenerator 直接测试（验证适配器层可独立工作）
    from devices.adapters.mw import MWCarrierAdapter
    mw = MWCarrierAdapter()
    mw.open()
    mw.set("frequency", 7.39e9)
    eng_log_mw = _engine.get_command_log("MWCarrier")
    mw_cmds = [e.get("cmd", "") for e in eng_log_mw]
    check(len(eng_log_mw) > 0, f"MWCarrier adapter wrote {len(eng_log_mw)} engine commands")
    check(any("FREQ" in c for c in mw_cmds), f"MWCarrier engine log contains FREQ: {mw_cmds[:2]}")
    mw.close()

    # 4d. get() 回读
    val_freq = b.get("BlueEOM", "frequency")
    check(val_freq > 0, f"get() returned frequency={val_freq}")

    # 检查 command_log
    log = b.command_log()
    check(len(log) >= 3, f"command_log has {len(log)} entries (>=3 expected)")

    log_by_dev = {c.device: c for c in log}
    for dev in ("BlueEOM",):
        check(dev in log_by_dev, f"{dev} in command_log")

    # 检查 BlueEOM engine 侧命令（MWCarrier 直接测试已在上面覆盖）
    eng_log = _engine.get_command_log("BlueEOM")
    check(len(eng_log) > 0, f"engine.get_command_log('BlueEOM') has {len(eng_log)} entries")
    check(all(e.get("matched", False) for e in eng_log), "all BlueEOM engine entries matched")

    # 5. upload_waveform() + trigger()
    print("\n[6/8] upload_waveform() + trigger() dispatch...")

    from bridge.ports import Waveform

    wf = Waveform(
        name="test_bridge_wf",
        time_axis=[0.0, 1e-6, 2e-6],
        arrays={"ch1": [0.0, 0.707, 0.0]},
        params={"frequency": 1e9, "power": 0.0, "clock": 1e9},
    )

    b.upload_waveform("AWGGenerator", wf)
    b.trigger("AWGGenerator")

    wf_log = b.command_log(device="AWGGenerator")
    check(len(wf_log) >= 2,
          f"upload_waveform+trigger logged {len(wf_log)} entries")
    wf_params = {c.param for c in wf_log}
    check("upload_waveform" in wf_params, "upload_waveform in command_log")
    check("trigger" in wf_params, "trigger in command_log")

    # 检查 engine 日志含 AWGGenerator
    eng_log_awg = _engine.get_command_log("AWGGenerator")
    check(len(eng_log_awg) >= 3,
          f"engine AWGGenerator log has {len(eng_log_awg)} entries (>=3 expected)")
    cmds = [e.get("cmd", "") for e in eng_log_awg]
    check(any("BSWV" in c for c in cmds), "engine log contains BSWV command")
    check(any("WVDT" in c for c in cmds), "engine log contains WVDT command")
    check(any("ARWV" in c for c in cmds), "engine log contains ARWV command")

    # VSG upload_waveform
    wf2 = Waveform(
        name="test_vsg_wf",
        time_axis=[0.0, 1e-6],
        arrays={"ch1": [0.5, 0.5]},
        params={"frequency": 1e9, "power": 0.0},
    )
    b.upload_waveform("VSG_SinolinkSLVS44A", wf2)
    b.trigger("VSG_SinolinkSLVS44A")

    eng_log_vsg = _engine.get_command_log("VSG_SinolinkSLVS44A")
    check(len(eng_log_vsg) > 0,
          f"engine VSG log has {len(eng_log_vsg)} entries")
    vsg_cmds = [e.get("cmd", "") for e in eng_log_vsg]
    check(any("WSEG" in c for c in vsg_cmds),
          "engine VSG log contains WSEGment command")

    # 6. status() 汇总
    print("\n[7/8] status() summary...")
    states = b.status()
    check(len(states) > 0, f"status() returned {len(states)} device states")
    for dev in ("BlueEOM", "AWGGenerator"):
        check(dev in states, f"{dev} in status() result")
        st = states[dev]
        check(hasattr(st, "name"), f"{dev} state is DeviceState-like")
        info(f"  {dev}: connected={getattr(st, 'connected', '?')}")

    # 7. clear_log()
    print("\n[8/8] clear_log()...")
    b.clear_log()
    log_after = b.command_log()
    check(len(log_after) == 0, f"log cleared ({len(log_after)} entries)")

    # ---------------------------------------------------------------------------
    # 结果
    # ---------------------------------------------------------------------------
    print("\n" + "=" * 60)
    if _FAILURES:
        print(f"  FAILED — {len(_FAILURES)} check(s) failed:")
        for f in _FAILURES:
            print(f"    [FAIL] {f}")
        print("\nC5A_SMOKE_RESULT=FAIL")
        return False
    else:
        print("  ALL CHECKS PASSED")
        print("\nC5A_SMOKE_RESULT=PASS")
        return True


if __name__ == "__main__":
    ok = run()
    sys.exit(0 if ok else 1)
