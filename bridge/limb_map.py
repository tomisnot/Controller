"""
bridge/limb_map.py — 适配器肢体映射表（数据驱动，P2 前置）

将 bridge/core.py 中 _prepopulate_factory 的硬编码 register 调用（原 L720+）
改为数据表驱动：LIMB_ADAPTERS 显式映射 + build_adapter_registrations() 从
registry（load_specs）遍历生成登记表。

等价原则（黑盒纪律）：
  - 显式映射表保留全部 channel/device_name 语义（与原 register 调用逐一对应）
  - 数据驱动分支只登记"registry 中 engine_name 命中显式表"的设备
    （create() 用 spec.engine_name 查 _REGISTRY，core.py L182）
  - engine_name=None 的设备（NI_DAQ / synchroArduino）create 查不到 → 走
    _NullAdapter 兜底（现有行为，等价保留，不登记）
  - registry 外缺口设备（V000-V111 电极展开 / AWG 缺口 / PushOP / AddressingRF）
    只存在于显式表，数据驱动不产生——由 core 的显式登记分支覆盖

参考：docs/gui_device_block_design.md §1.3（LimbSpec 设计意图）
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

# ── 适配器类（与 core.py _prepopulate_factory 原 import 一一对应）──
from devices.adapters.eom import BlueEOMAdapter, RedEOMAdapter, RamanEOMAdapter
from devices.adapters.mw import (
    MWCarrierAdapter, MWGenerator1Adapter, MWGenerator2Adapter,
)
from devices.adapters.electrode import ElectrodeAdapter
from devices.adapters.awg import (
    BlueAWGAdapter, BlueAWGAdapter_CH2,
    AddressingAWGAdapter, SPMWAWGAdapter, PDMWAWGAdapter,
    AWGVxAdapter, AWGVyAdapter, AWGVzAdapter, RamanModAWGAdapter,  # t115
)
from devices.adapters.vsg import VSGAdapter, SM100AAdapter
from devices.adapters.serial_devices import ArduinoSyncAdapter, FreezingPulseAdapter
from devices.adapters.pulse_streamer import PulseStreamerAdapter
from devices.adapters.rf import (
    TrapRFAdapter, MovingTweezerAdapter, CoolmotAOMAdapter, CoolpushAOMAdapter,
    RepumpAdapter, RamanRepumpAdapter,
)
from devices.adapters.rf_extra import (
    OPAdapter, PushOPAdapter, RB1Adapter, RB2Adapter, RB3Adapter,
    AddressingAdapter, AddressingXYAdapter,
)
from devices.adapters.demo_source import DemoSourceAdapter  # t117 演示新设备


# ---------------------------------------------------------------------------
# LIMB_ADAPTERS — 显式映射表 {设备名: (AdapterClass, {构造特异参数})}
# ---------------------------------------------------------------------------
# 与原 core.py L725-787 register() 调用逐条对应（含 channel/device_name 语义）。
# 网络地址（ip/port/address/serial_port/baudrate）一律从 DeviceSpec 读取
# （_build_kwargs），本表只保留构造特异参数。
LIMB_ADAPTERS: Dict[str, Tuple[type, Dict[str, Any]]] = {
    # ── EOM（地址来自 registry）──
    "BlueEOM":  (BlueEOMAdapter, {}),
    "RedEOM":   (RedEOMAdapter, {}),
    "RamanEOM": (RamanEOMAdapter, {}),

    # ── MW ──
    "MWCarrier":     (MWCarrierAdapter, {}),
    "MWGenerator_1": (MWGenerator1Adapter, {}),
    "MWGenerator_2": (MWGenerator2Adapter, {}),

    # ── Electrode（8 控制点，device_name 指定）──
    "V000": (ElectrodeAdapter, {"device_name": "V000"}),
    "V001": (ElectrodeAdapter, {"device_name": "V001"}),
    "V010": (ElectrodeAdapter, {"device_name": "V010"}),
    "V011": (ElectrodeAdapter, {"device_name": "V011"}),
    "V100": (ElectrodeAdapter, {"device_name": "V100"}),
    "V101": (ElectrodeAdapter, {"device_name": "V101"}),
    "V110": (ElectrodeAdapter, {"device_name": "V110"}),
    "V111": (ElectrodeAdapter, {"device_name": "V111"}),

    # ── AWG（channel 参数特异，地址改读 registry：C5 修正）──
    "AWGGenerator":   (BlueAWGAdapter,       {"device_name": "AWGGenerator",   "channel": 1}),
    "AWG_BlueAOM":    (BlueAWGAdapter,       {"device_name": "AWG_BlueAOM",    "channel": 1}),
    "AWG_RedAOM":     (BlueAWGAdapter_CH2,  {"device_name": "AWG_RedAOM",     "channel": 2}),
    "AddressingAWG":  (AddressingAWGAdapter, {"device_name": "AddressingAWG",  "channel": 1}),
    "SPMW_AWG":       (SPMWAWGAdapter,      {"device_name": "SPMW_AWG",       "channel": 1}),
    "PDM_AWG":        (PDMWAWGAdapter,      {"device_name": "PDM_AWG",        "channel": 1}),
    # t115：电极偏置 AWG（Vx/Vy/Vz）+ Raman 调制 AWG——device 页转 launcher、进 AWG 页卡片
    "AWG_Vx":         (AWGVxAdapter,        {"device_name": "AWG_Vx",         "channel": 1}),
    "AWG_Vy":         (AWGVyAdapter,        {"device_name": "AWG_Vy",         "channel": 1}),
    "AWG_Vz":         (AWGVzAdapter,        {"device_name": "AWG_Vz",         "channel": 2}),
    "RamanModAWG":    (RamanModAWGAdapter,  {"device_name": "RamanModAWG",    "channel": 1}),

    # ── VSG（地址改读 registry：C5 修正 SMM100A USB 地址）──
    "VSG_SinolinkSLVS44A":     (VSGAdapter, {}),
    "VSG_RohdeSchwarz_SMM100A": (SM100AAdapter, {}),

    # ── Serial ──
    "Arduino":        (ArduinoSyncAdapter, {}),
    "FreezingPulse":  (FreezingPulseAdapter, {}),

    # ── Pulse ──
    "PulseStreamer":  (PulseStreamerAdapter, {}),

    # ── RF（channel 语义；C5：RB2 IP 修正 192.168.1.23→24 由 registry 提供）──
    "TrapRF":        (TrapRFAdapter,        {"channel": 2}),
    "MovingTweezer": (MovingTweezerAdapter, {"channel": 1}),
    "CoolmotAOM":    (CoolmotAOMAdapter,    {"channel": 1}),
    "CoolpushAOM":   (CoolpushAOMAdapter,   {"channel": 2}),
    "Repump":        (RepumpAdapter,        {"channel": 1}),
    "RamanRepump":   (RamanRepumpAdapter,   {"channel": 2}),
    "OpticalPumpingRF": (OPAdapter,         {"channel": 2}),
    "PushOP":        (PushOPAdapter,        {"channel": 1}),
    "RB1":           (RB1Adapter,           {"channel": 1}),
    "RB2":           (RB2Adapter,           {"channel": 2}),
    "RB3":           (RB3Adapter,           {"channel": 1}),
    "AddressingRF":  (AddressingAdapter,    {"channel": 1}),
    "AddressingXY":  (AddressingXYAdapter,  {}),

    # ── t117 演示新设备（从零接入实证，docs/device_onboarding.md）──
    # DemoSource：简单信号源（frequency/power，kind=simple，socket 192.168.9.99:5025）
    # 无 channel/device_name 特异参数——发现器（DEVICE_META/DEVICE_NAMES/_PARAMS）
    # 扫描即登记，本条目为 S5 等价基线（validate_registry 发现==基线）。
    "DemoSource":    (DemoSourceAdapter,    {}),
}


# ---------------------------------------------------------------------------
# build_adapter_registrations — 数据驱动生成登记表
# ---------------------------------------------------------------------------

def build_adapter_registrations(
    specs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Tuple[type, Dict[str, Any]]]:
    """从 load_specs() 遍历生成"registry 设备 → 适配器"登记表（数据驱动）。

    Args:
        specs: load_specs() 结果（None 时自动加载）

    Returns:
        {engine_name: (AdapterClass, init_kwargs)}——仅含 registry 中
        engine_name 命中 LIMB_ADAPTERS 的设备（与 core.create() 的查询键一致）。

    等价性：
        - 数据驱动登记 ⊆ LIMB_ADAPTERS（registry 设备都是已知适配器）
        - engine_name=None（NI_DAQ / synchroArduino）不登记——create() 用
          None 查 _REGISTRY 永不命中，走 _NullAdapter 兜底（原行为）
        - registry 有但 LIMB_ADAPTERS 无的设备（DG535×2、AWG_electrodes、
          VSG_KSWVSG02）不登记——原行为同样是 _infer_class 失败后
          _NullAdapter 兜底
        - t115：AWG_Vx/Vy/Vz（电极偏置 AWG）+ RamanModAWG 已登记（device 页
          转 launcher、进 AWG 页卡片）；AWG_electrodes 仍是电极矩阵保持模板
    """
    if specs is None:
        from bridge.spec import load_specs
        specs = load_specs()

    result: Dict[str, Tuple[type, Dict[str, Any]]] = {}
    for spec in specs.values():
        key = spec.engine_name          # create() 的查询键（core.py L182）
        if not key:
            continue                    # engine_name=None → create 查不到，跳过
        entry = LIMB_ADAPTERS.get(key)
        if entry is not None:
            result[key] = entry
    return result
