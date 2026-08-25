"""
bridge — 设备桥接层（方向 C）

本包是设备与时序/GUI 之间的薄协议层。
设计原则（docs/device_layer_design.md v0.2）：
1. 驱动代码独立，不受框架约束
2. 薄协议做桥梁：控制设备代码遵守轻协议，成为设备与时序之间的桥
3. 驱动是黑盒，小心修改，只在发现真 bug 时动，标注 [HW-ONLY]

子模块
-------
ports       — 能力接口 ABC（DevicePort + 6 能力子接口）
spec        — DeviceSpec/State 数据结构 + load_specs()
connection  — ConnectionManager 连接复用骨架
core        — DeviceBridge 单例 + NormalizedCommand + 适配器工厂
"""

from __future__ import annotations

__version__ = "0.2.0"
__all__ = [
    # ports
    "DevicePort",
    "SetpointPort",
    "WaveformPort",
    "DigitalIOPort",
    "AnalogOutputPort",
    "PulseSequencePort",
    "SerialPort",
    "Waveform",
    "PulseSequence",
    "DeviceStatus",
    # connection
    "ConnectionManager",
    # spec
    "DeviceSpec",
    "DeviceState",
    "load_specs",
    "get_spec",
    "list_by_driver",
    "list_by_mode",
    "print_summary",
    # core
    "DeviceBridge",
    "get_bridge",
    "NormalizedCommand",
]
