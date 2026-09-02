# -*- coding: utf-8 -*-
"""
sim/device_discovery_smoke.py — 扫描发现 + 自动装配冒烟（t69 P1a / t118 S4）

事实断言（对照业务事实，不只"不崩"）：
  D1  扫描类数/发现登记数非空且全部 DevicePort 子类
      （t118 S4：装配基线 limb_map 已删——发现器即唯一登记源）
  D2  电极 8 名（V000-V111）经 labels 协调出现且类正确
  D3  AWG 额外登记（AWG_BlueAOM/AWG_RedAOM/AddressingAWG/SPMW_AWG/PDM_AWG）
      类正确（含 BlueAWGAdapter 双登记 AWGGenerator+AWG_BlueAOM）
  D4  RF channel 语义：TrapRF/RB2 等经 DEVICE_META.connection.channel 携带
  D5  运行时装配：_AdapterFactory._REGISTRY 键集 == 发现器登记；bridge 装配后
      status() 分布正常（与 block smoke 一致）
  D6  新设备目录识别：临时在 devices/adapters/ 放一个说明书齐备的适配器
      类（DEVICE_NAMES + _PARAMS + DEVICE_META）→ 扫描即出现 → 删除即消失

真实路径：SIM_MODE=1 + enable_all（主程序同款）→ get_bridge → 装配。
退出码：0 = 全 PASS；1 = 有 FAIL。成功标记：DISCOVERY_SMOKE_RESULT=PASS
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("SIM_MODE", "1")

from ctrl.sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)

from ctrl.bridge.device_discovery import (  # noqa: E402
    discover_adapter_classes, discover_device_registrations,
)

PASS: list = []


def check(name: str, ok: bool) -> None:
    PASS.append((name, ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")


def main() -> int:
    print("=" * 64)
    print("device_discovery_smoke — 扫描发现 + 自动装配（t69 P1a / t118 S4）")
    print("=" * 64)

    # ── D1 扫描自洽 ──
    classes = discover_adapter_classes()
    check("D1a 扫描到适配器类 ≥ 25", len(classes) >= 25)
    from ctrl.bridge.ports import DevicePort
    all_port = all(issubclass(c, DevicePort) for c in classes.values())
    check("D1b 全部为 DevicePort 子类", all_port)
    disc = discover_device_registrations()
    check(f"D1c 发现登记非空且类在扫描集（{len(disc)} 项）",
          len(disc) > 0 and all(cls in classes.values() for cls, _ in disc.values()))

    # ── D2 电极 labels 协调 ──
    import re
    from ctrl.devices.adapters.electrode import ElectrodeAdapter
    electrodes = {n: c for n, (c, _k) in disc.items() if re.match(r"V\d{3}$", n)}
    check("D2a 电极 8 名登记（V000-V111）", set(electrodes) == {
        "V000", "V001", "V010", "V011", "V100", "V101", "V110", "V111"})
    check("D2b 电极类正确（ElectrodeAdapter）",
          all(c is ElectrodeAdapter for c in electrodes.values()))

    # ── D3 AWG 额外登记 ──
    from ctrl.devices.adapters.awg import (BlueAWGAdapter, BlueAWGAdapter_CH2,
                                      AddressingAWGAdapter, SPMWAWGAdapter,
                                      PDMWAWGAdapter)
    check("D3a BlueAWGAdapter 双登记（AWGGenerator/AWG_BlueAOM）",
          disc.get("AWGGenerator", (None,))[0] is BlueAWGAdapter
          and disc.get("AWG_BlueAOM", (None,))[0] is BlueAWGAdapter)
    check("D3b CH2 登记 AWG_RedAOM",
          disc.get("AWG_RedAOM", (None,))[0] is BlueAWGAdapter_CH2)
    check("D3c AddressingAWG/SPMW_AWG/PDM_AWG 类正确",
          disc.get("AddressingAWG", (None,))[0] is AddressingAWGAdapter
          and disc.get("SPMW_AWG", (None,))[0] is SPMWAWGAdapter
          and disc.get("PDM_AWG", (None,))[0] is PDMWAWGAdapter)

    # ── D4 RF channel 语义（DEVICE_META.connection.channel）──
    tr = disc.get("TrapRF")
    rb2 = disc.get("RB2")
    check("D4a TrapRF channel 经 DEVICE_META 携带（C2）",
          tr is not None and tr[1].get("channel") == "C2")
    check("D4b RB2 channel（C2）",
          rb2 is not None and rb2[1].get("channel") == "C2")

    # ── D5 运行时装配（真实路径）──
    from ctrl.bridge.core import get_bridge, _AdapterFactory, _prepopulate_factory
    _prepopulate_factory()
    check("D5a _REGISTRY 键集 == 发现器登记（说明书单源）",
          set(_AdapterFactory._REGISTRY) == set(disc))
    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass
    st = bridge.status()
    # status 只含已实例化且有缓存的设备（open 失败/未装配变体不计入），
    # 故不断言总数，只断言非空 + 关键设备在位（防 status 整体失效）
    check("D5b 装配后 status 非空",
          len(st) > 0 and all(k in st for k in ("BlueEOM", "MWCarrier", "TrapRF")))
    connected = sum(1 for s in st.values() if getattr(s, "connected", False))
    print(f"      分布: connected={connected} / total={len(st)}")

    # ── D6 新设备目录自动识别（临时模块，清理兜底；P3: 适配器包在 ctrl/devices）──
    tmp_path = Path(_ROOT) / "ctrl" / "devices" / "adapters" / "zz_discovery_demo.py"
    demo_src = '''
# -*- coding: utf-8 -*-
"""t69 演示：新设备说明书齐备 → 扫描即登记（冒烟临时模块，运行后删除）。"""
from ctrl.bridge.ports import SetpointPort
class ZzDemoAdapter(SetpointPort):
    DEVICE_NAMES = ("ZzDemoDevice",)
    DEVICE_META = dict(kind="simple", connection=dict(
        driver="socket", ip="192.168.1.99", port=5025, channel=None))
    _PARAMS = {"frequency": dict(type="float", unit="Hz", timing=True)}
'''
    try:
        tmp_path.write_text(demo_src, encoding="utf-8")
        # 重新扫描（新模块进入发现范围）
        import importlib
        mod = importlib.import_module("ctrl.devices.adapters.zz_discovery_demo")
        classes2 = discover_adapter_classes()
        disc2 = discover_device_registrations()
        check("D6a 新设备目录加入即被识别",
              "ZzDemoAdapter" in classes2 and "ZzDemoDevice" in disc2
              and disc2["ZzDemoDevice"][0].__name__ == "ZzDemoAdapter")
        check("D6b 新设备参数/连接入清单",
              "frequency" in disc2["ZzDemoDevice"][0]._PARAMS)
    finally:
        # 清理：删文件 + sys.modules 摘除（无残留）
        tmp_path.unlink(missing_ok=True)
        sys.modules.pop("ctrl.devices.adapters.zz_discovery_demo", None)
        sys.modules.pop("ctrl.devices.adapters", None)  # 触发包重载（下次扫描重列）
    classes3 = discover_adapter_classes()
    check("D6c 删除后消失（无残留）",
          "ZzDemoAdapter" not in classes3 and "ZzDemoDevice" not in
          discover_device_registrations())

    # ── 汇总 ──
    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("DISCOVERY_SMOKE_RESULT=FAIL")
        return 1
    print("DISCOVERY_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
