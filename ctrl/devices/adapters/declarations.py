# -*- coding: utf-8 -*-
"""
devices/adapters/declarations.py — 说明书声明型设备（t118 单一事实源）

旧 instrument_registry.json 顶层里没有独立驱动适配器的设备，其登记信息只剩
"说明书"价值（连接/协议/引擎语义）。本模块以**声明型 DevicePort**落地说明书：

  - NI_DAQ              PyDAQmx_fake（卡 I/O 走 PyDAQmx fake/真驱动；不进 SCPI 引擎）
  - DelayGenerator_1/2  SRS DG535（GPIB 延迟发生器；pyvisa + dg535 协议，sim 引擎模拟）
  - AWG_electrodes      3D 电极聚合名（labels 子表 = electrode 说明书；sim 引擎模拟
                        siglent_sdg；单电极 I/O 由 ElectrodeAdapter 承担）
  - VSG_KSWVSG02        K&S VSG（legacy 备选；pyvisa TCPIP + vsg_slvs44a 协议）

声明型约定：
  - 只带说明书（DEVICE_META.connection / CMD_TABLE / COMMAND_PATTERNS），
    本地 open/close/set/get 均 no-op——与旧 _NullAdapter 兜底行为等价
    （I/O 由既有路径承担：PyDAQmx / SCPI 引擎 / legacy GUI）。
  - 无 _PARAMS → GUI 模板"未声明参数能力"占位（与旧行为一致）。
  - 发现器（bridge/device_discovery）扫描即登记：spec/引擎/wiring 全部
    从说明书派生，无需任何人工登记。
"""

from __future__ import annotations

import sys
from typing import Any, Dict, Optional

_HERE = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
_ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.bridge.ports import DevicePort, DeviceStatus
from ctrl.devices.adapters.protocols import PROTOCOLS


class _DeclarationPort(DevicePort):
    """声明型基类：说明书 + no-op 生命周期（与 _NullAdapter 兜底等价）。

    子类只声明 DEVICE_NAMES/DEVICE_META(connection, 可含 labels)/
    CMD_TABLE/COMMAND_PATTERNS。
    """

    # 无参数声明 → GUI 模板显示"未声明参数能力"占位
    _PARAMS: Dict[str, dict] = {}

    @property
    def name(self) -> str:
        return self._spec_identity or str(self.DEVICE_NAMES[0])

    def open(self) -> None:
        """声明型设备无本地连接（I/O 由既有路径承担）。"""
        DevicePort.register_instance(self)

    def close(self) -> None:
        pass

    def status(self) -> DeviceStatus:
        return DeviceStatus(connected=True, extra={"declaration_only": True})

    def set(self, param: str, value: Any, unit: str = "") -> None:
        raise NotImplementedError(
            f"{self.name}: 声明型设备不支持本地 set({param!r})"
        )

    def get(self, param: str, unit: str = "") -> Any:
        return 0.0

    def send(self, cmd: str, encoding: str = "ascii") -> None:
        raise NotImplementedError(f"{self.name}: 声明型设备不支持本地 send")


# ---------------------------------------------------------------------------
# NI_DAQ — PyDAQmx 卡（registry 顶层，engine_name=None）
# ---------------------------------------------------------------------------

class NIDAQDeclaration(_DeclarationPort):
    """NI DAQ 卡声明（PyDAQmx_fake 驱动；卡 I/O 走 PyDAQmx fake/真驱动）。

    无 SCPI 命令表（不进 sim 引擎）；channel/trigger 拓扑由 PyDAQmx fake
    与主程序任务代码承担（本类只补全 DeviceSpec 说明书的 driver 位）。
    """
    DEVICE_NAMES = ("NI_DAQ",)
    DEVICE_META = dict(
        kind="simple",
        connection=dict(driver="PyDAQmx_fake", device="/Dev1", channel=None),
    )


# ---------------------------------------------------------------------------
# DelayGenerator_1/2 — SRS DG535（GPIB 延迟发生器）
# ---------------------------------------------------------------------------

class DG535Declaration(_DeclarationPort):
    """SRS DG535 延迟发生器声明（pyvisa GPIB；dg535 协议由 sim 引擎模拟）。

    真机 I/O 由 ThreadRunExperiment16 的 visa 路径承担（本类只补说明书位）。
    """
    DEVICE_NAMES = ("DelayGenerator_1", "DelayGenerator_2")
    CMD_TABLE: str = "dg535"
    COMMAND_PATTERNS: Any = PROTOCOLS["dg535"]
    # connections 按名声明：GPIB::2 / GPIB::5（与旧 registry 一致）
    DEVICE_META = dict(
        kind="simple",
        connections={
            "DelayGenerator_1": dict(driver="pyvisa", address="GPIB::2",
                                     channels=8, channel=None),
            "DelayGenerator_2": dict(driver="pyvisa", address="GPIB::5",
                                     channels=8, channel=None),
        },
    )


# ---------------------------------------------------------------------------
# AWG_electrodes — 3D 电极聚合（labels 子表派生自 electrode 说明书）
# ---------------------------------------------------------------------------

def _electrode_labels() -> Dict[str, Dict[str, Any]]:
    """电极 labels 子表（单一事实源：devices/adapters/electrode.py 说明书）。

    与旧 registry AWG_electrodes.labels 等价（label → ip/channel/engine_name；
    port 恒 5025）。
    """
    from ctrl.devices.adapters.electrode import _DEFAULT_LABELS
    out: Dict[str, Dict[str, Any]] = {}
    for label, info in _DEFAULT_LABELS.items():
        out[label] = {
            "ip": info.get("ip", ""),
            "channel": info.get("channel", ""),
            "engine_name": label,
            "port": 5025,
        }
    return out


class AWGElectrodesDeclaration(_DeclarationPort):
    """3D 电极聚合名（SDG2042X ×8；labels 子表驱动引擎/wiring 派生）。

    单电极的电压写入由 ElectrodeAdapter/electrode 模块承担；本类只补
    spec 的聚合说明书位（cmd_table=siglent_sdg + labels）。
    """
    DEVICE_NAMES = ("AWG_electrodes",)
    CMD_TABLE: str = "siglent_sdg"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg"]
    DEVICE_META = dict(
        kind="simple",
        connection=dict(driver="socket", ip="", port=5025, channel=None,
                        labels=_electrode_labels()),
    )


# ---------------------------------------------------------------------------
# VSG_KSWVSG02 — K&S VSG（legacy 备选）
# ---------------------------------------------------------------------------

class VSGKSWVSG02Declaration(_DeclarationPort):
    """K&S KSWVSG02 VSG 声明（legacy 备选；pyvisa TCPIP + vsg_slvs44a 协议）。

    GUI 走 devices.vsg.legacy 老 tab（gui/registry.py）；本类只补说明书位。
    """
    DEVICE_NAMES = ("VSG_KSWVSG02",)
    CMD_TABLE: str = "vsg_slvs44a"
    COMMAND_PATTERNS: Any = PROTOCOLS["vsg_slvs44a"]
    DEVICE_META = dict(
        kind="simple",
        connection=dict(driver="pyvisa", address="TCPIP0::192.168.1.27::inst0",
                        channel=None),
    )
