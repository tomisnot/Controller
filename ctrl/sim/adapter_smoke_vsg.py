"""
sim/adapter_smoke_vsg.py — VSGAdapter sim 冒烟测试

验证：
1. upload_waveform() 产生正确的 VSG SCPI 命令（WSEGment / ARBitrary:STATe）
2. trigger() 产生 *TRG 命令
3. sim 路由通过 wiring patch → ScpiTCPServer → Engine 正确记录命令

依赖：
- sim_bootstrap.enable_wiring_all(force=True)   — 激活 sim 环境
- sim.wiring.get_wiring().engine       — 获取 SCPI 引擎
- bridge.connection.reset_manager()     — 重置连接管理器

输出：C4D_SMOKE_VSG=<PASS|FAIL>
"""

from __future__ import annotations

import json
import os
import sys

# 确保项目根在 sys.path
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# 必须在导入适配器前激活 sim 环境
import sim_bootstrap
sim_bootstrap.enable_wiring_all(force=True)  # 挂载 socket patch → ScpiTCPServer

from ctrl.bridge.connection import reset_manager
from ctrl.bridge.ports import Waveform

from ctrl.devices.adapters.vsg import VSGAdapter


def _main() -> int:
    print("\n=== [VSG Adapter Smoke Test] ===")

    # 重置连接管理器
    reset_manager()

    # 获取 SCPI 引擎
    from ctrl.sim.wiring import get_wiring
    wiring = get_wiring()
    if wiring is None:
        print("  [FAIL] wiring not installed")
        return 1
    engine = wiring.engine

    # -------------------------------------------------------------------------
    # VSG 在 instrument_registry.json v1.2 中已有条目（VSG_SinolinkSLVS44A）
    # 但需要确认 wiring 有对应的 socket route。若无则动态注册。
    # -------------------------------------------------------------------------
    VSG_NAME = "VSG_SinolinkSLVS44A"
    VSG_IP = "192.168.1.27"
    VSG_PORT = 5025

    # 确保 VSG 在 engine 中注册（instrument_registry.json v1.2 已有条目，
    # 但若未注册则动态添加）
    from ctrl.sim.device_tables import vsg_slvs44a_table
    if not engine.has(VSG_NAME):
        engine.register(VSG_NAME, vsg_slvs44a_table(), state={"freq_cw_ch1": 0.0})
        print(f"  VSG registered in engine: {VSG_NAME}")
    else:
        print(f"  VSG already in engine: {VSG_NAME}")

    # 清除历史命令日志
    engine.clear_command_log(VSG_NAME)

    # -------------------------------------------------------------------------
    # 构造简单 Waveform
    # -------------------------------------------------------------------------
    wf = Waveform(
        name="test_vsg_waveform",
        time_axis=[0.0, 1e-6, 2e-6],
        arrays={"ch1": [0.0, 0.707, 0.0]},
        params={
            "frequency": 1e9,   # 载波 1 GHz
            "power": 0.0,        # 0 dBm
            "clock": 1e9,        # 采样时钟 1 GHz
        },
    )
    print(f"  waveform: {wf}")

    # -------------------------------------------------------------------------
    # 创建 VSG 适配器（Sinolink SLVS44A）
    # -------------------------------------------------------------------------
    try:
        adapter = VSGAdapter(
            device_name=VSG_NAME,
            ip=VSG_IP,
            port=VSG_PORT,
            channel=1,
        )
        print(f"  adapter created: {adapter.name}")
    except Exception as e:
        print(f"  [FAIL] adapter creation: {e}")
        return 1

    # -------------------------------------------------------------------------
    # upload_waveform — 验证产生 BB:ARBitrary:STATe / WSEGment 命令
    # -------------------------------------------------------------------------
    try:
        adapter.upload_waveform(wf)
        print("  upload_waveform() OK")
    except Exception as e:
        print(f"  [FAIL] upload_waveform: {e}")
        return 1

    # 检查命令日志
    log = engine.get_command_log(VSG_NAME)
    log_text = "\n".join(
        f"  [{e.get('device', '?')}] cmd={e.get('cmd', '')!r}  matched={e.get('matched', False)}"
        for e in log
    )
    print(f"\n  Command log ({len(log)} entries):\n{log_text}\n")

    # 断言
    errors: list[str] = []

    # 1. 必须有 ARBitrary:STATe OFF（步骤 1）
    arb_off = any(
        "ARBitrary:STATe" in e.get("cmd", "") and "OFF" in e.get("cmd", "")
        for e in log
    )
    if not arb_off:
        errors.append("SOURce:BB:ARBitrary:STATe OFF not found")
    else:
        print("  [OK] ARBitrary:STATe OFF found")

    # 2. 必须有 WSEGment 命令
    wseg_found = any("WSEGment" in e.get("cmd", "") for e in log)
    if not wseg_found:
        errors.append("WSEGment commands not found in log")
    else:
        print("  [OK] WSEGment command found")

    # 3. 必须有 ARBitrary:STATe ON（步骤 7）
    arb_on = any(
        "ARBitrary:STATe" in e.get("cmd", "") and "ON" in e.get("cmd", "")
        for e in log
    )
    if not arb_on:
        errors.append("SOURce:BB:ARBitrary:STATe ON not found")
    else:
        print("  [OK] ARBitrary:STATe ON found")

    # 4. trigger() 产生 *TRG
    engine.clear_command_log(VSG_NAME)
    try:
        adapter.trigger()
        print("  trigger() OK")
    except Exception as e:
        print(f"  [FAIL] trigger: {e}")
        return 1

    trigger_log = engine.get_command_log(VSG_NAME)
    trg_found = any("*TRG" in e.get("cmd", "") for e in trigger_log)
    if not trg_found:
        errors.append("*TRG not found after trigger()")
    else:
        print("  [OK] *TRG found")

    # -------------------------------------------------------------------------
    # 结果
    # -------------------------------------------------------------------------
    if errors:
        print("\n  [FAIL] VSG smoke test FAILED:")
        for err in errors:
            print(f"    - {err}")
        return 1
    else:
        print("\n  [PASS] VSG adapter smoke test PASSED")
        print("  C4D_SMOKE_VSG=PASS")
        return 0


if __name__ == "__main__":
    try:
        rc = _main()
    except Exception as exc:
        print(f"\n  [FATAL] {exc}")
        import traceback
        traceback.print_exc()
        rc = 1

    # 清理
    try:
        from ctrl.sim.wiring import uninstall
        uninstall()
    except Exception:
        pass

    print(f"\nC4D_SMOKE_VSG={'PASS' if rc == 0 else 'FAIL'}")
    sys.exit(rc)
