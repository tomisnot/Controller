"""
devices/adapters — 设备适配器

每个适配器实现 bridge.ports 中一个或多个 Port ABC，
内部通过 bridge.connection.ConnectionManager 复用底层连接。

模块
------
serial_devices  — ArduinoSyncAdapter + FreezingPulseAdapter（SerialPort）
pulse_streamer  — PulseStreamerAdapter（PulseSequencePort）
"""

from __future__ import annotations

__all__ = [
    "ArduinoSyncAdapter",
    "FreezingPulseAdapter",
    "PulseStreamerAdapter",
]
