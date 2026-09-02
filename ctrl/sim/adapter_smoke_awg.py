"""
sim/adapter_smoke_awg.py — AWGAdapter sim 冒烟测试

验证：
1. upload_waveform() 产生正确的 Siglent SDG SCPI 命令（C1:BSWV / WVDT / ARWV）
2. trigger() 产生 *TRG 命令
3. sim 路由通过 wiring patch → ScpiTCPServer → Engine 正确记录命令

依赖：
- sim_bootstrap.enable_wiring_all()   — 激活 sim 环境
- sim.wiring.get_wiring().engine       — 获取 SCPI 引擎
- bridge.connection.reset_manager()     — 重置连接管理器

输出：C4D_SMOKE_AWG=<PASS|FAIL>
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

from ctrl.devices.adapters.awg import SiglentSDGAdapter


def _main() -> int:
    print("\n=== [AWG Adapter Smoke Test] ===")

    # 重置连接管理器
    reset_manager()

    # 获取 SCPI 引擎
    from ctrl.sim.wiring import get_wiring
    wiring = get_wiring()
    if wiring is None:
        print("  [FAIL] wiring not installed — enable_wiring_all(force=True) may have failed")
        return 1
    engine = wiring.engine

    # -------------------------------------------------------------------------
    # 把 Blue AWG 注册到 engine（确保 engine 认识这个设备名）
    # instrument_registry.json v1.2 没有 Blue AWG 的 socket 条目，
    # 因此需要手动注册到 engine。
    # 注意：siglent_sdg_table() 每次调用返回新表（无共享状态问题）。
    # -------------------------------------------------------------------------
    from ctrl.sim.device_tables import siglent_sdg_table

    BLUE_AWG_NAME = "BlueAWG"
    BLUE_AWG_IP = "192.168.1.22"
    BLUE_AWG_PORT = 5025

    if not engine.has(BLUE_AWG_NAME):
        engine.register(BLUE_AWG_NAME, siglent_sdg_table(), state={})
        print(f"  Blue AWG registered in engine: {BLUE_AWG_NAME}")
    else:
        print(f"  Blue AWG already in engine: {BLUE_AWG_NAME}")

    # 清除历史命令日志
    engine.clear_command_log(BLUE_AWG_NAME)

    # -------------------------------------------------------------------------
    # 构造简单 Waveform（3 个样本）
    # -------------------------------------------------------------------------
    wf = Waveform(
        name="test_waveform",
        time_axis=[0.0, 1e-6, 2e-6],
        arrays={"ch1": [0.0, 0.707, 0.0]},   # 任意波形数据
        params={
            "frequency": 1e6,   # 载波 1 MHz
            "amplitude": 1.0,   # 1 Vpp
            "offset": 0.0,
            "phase": 0.0,
        },
    )
    print(f"  waveform: {wf}")

    # -------------------------------------------------------------------------
    # 创建 AWG 适配器（BlueAWGAdapter）
    # -------------------------------------------------------------------------
    try:
        adapter = SiglentSDGAdapter(
            device_name=BLUE_AWG_NAME,
            ip=BLUE_AWG_IP,
            port=BLUE_AWG_PORT,
            channel=1,
        )
        print(f"  adapter created: {adapter.name}")
    except Exception as e:
        print(f"  [FAIL] adapter creation: {e}")
        return 1

    # -------------------------------------------------------------------------
    # upload_waveform — 验证产生 C1:BSWV WVTP,ARB + C1:WVDT + C1:ARWV 命令
    # -------------------------------------------------------------------------
    try:
        adapter.upload_waveform(wf)
        print("  upload_waveform() OK")
    except Exception as e:
        print(f"  [FAIL] upload_waveform: {e}")
        return 1

    # 检查命令日志
    log = engine.get_command_log(BLUE_AWG_NAME)
    # 安全打印 latin-1 字节：用 hex 避免 GBK 终端无法打印 latin-1 控制字符
    def _latin1_repr(s: str) -> str:
        """将含 latin-1 字节的字符串转换为 GBK 安全表示。"""
        latin1_bytes = s.encode('latin-1', errors='replace')
        # WAVEDATA,... 之后是二进制 → 用 hex 代替原始 latin-1
        if 'WAVEDATA,' in s:
            head, _, tail = s.partition('WAVEDATA,')
            hex_tail = tail.encode('latin-1').hex()
            return f"{head}WAVEDATA,<hex:{hex_tail[:60]}...>" if len(hex_tail) > 60 else f"{head}WAVEDATA,<hex:{hex_tail}>"
        return repr(s)  # 普通 SCPI 命令直接 repr（GBK-safe）

    log_text = "\n".join(
        f"  cmd={_latin1_repr(e.get('cmd', ''))}  matched={e.get('matched', False)}"
        for e in log
    )
    print(f"\n  Command log ({len(log)} entries):\n{log_text}\n")

    # 断言
    errors: list[str] = []

    # 1. 必须有 BSWV WVTP,ARB 命令
    bswv_found = any(
        "BSWV" in e.get("cmd", "") and "WVTP,ARB" in e.get("cmd", "")
        for e in log
    )
    if not bswv_found:
        errors.append("C1:BSWV WVTP,ARB not found in command log")
    else:
        print("  [OK] C1:BSWV WVTP,ARB found")

    # 2. 必须有 WVDT 命令（含 waveform name）
    wvdt_found = any(
        "WVDT" in e.get("cmd", "") and "test_waveform" in e.get("cmd", "")
        for e in log
    )
    if not wvdt_found:
        errors.append("C1:WVDT ... test_waveform not found in command log")
    else:
        print("  [OK] C1:WVDT with waveform name found")

    # 3. 必须有 ARWV NAME 命令
    arwv_found = any(
        "ARWV" in e.get("cmd", "") and "NAME" in e.get("cmd", "")
        for e in log
    )
    if not arwv_found:
        errors.append("C1:ARWV NAME not found in command log")
    else:
        print("  [OK] C1:ARWV NAME found")

    # 4. trigger() 产生 *TRG
    engine.clear_command_log(BLUE_AWG_NAME)
    try:
        adapter.trigger()
        print("  trigger() OK")
    except Exception as e:
        print(f"  [FAIL] trigger: {e}")
        return 1

    trigger_log = engine.get_command_log(BLUE_AWG_NAME)
    trg_found = any("*TRG" in e.get("cmd", "") for e in trigger_log)
    if not trg_found:
        errors.append("*TRG not found in command log after trigger()")
    else:
        print("  [OK] *TRG found")

    # -------------------------------------------------------------------------
    # 结果
    # -------------------------------------------------------------------------
    if errors:
        print("\n  [FAIL] AWG smoke test FAILED:")
        for err in errors:
            print(f"    - {err}")
        return 1
    else:
        print("\n  [PASS] AWG adapter smoke test PASSED")
        print("  C4D_SMOKE_AWG=PASS")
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

    print(f"\nC4D_SMOKE_AWG={'PASS' if rc == 0 else 'FAIL'}")
    sys.exit(rc)
