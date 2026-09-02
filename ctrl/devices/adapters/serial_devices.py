"""
devices/adapters/serial_devices.py — 串口设备适配器

SerialPort 子类 ×2：
- ArduinoSyncAdapter   — Arduino 同步触发（COM3, 115200, 固定协议 'r'）
- FreezingPulseAdapter — KDT259420 冻结脉冲（COM5, 115200, :FREQ/:POW 命令）

两适配器通过 bridge.connection.ConnectionManager 的 serial 后端复用连接。
sim 模式下 pyserial 被 stubs_pyserial.DummySerial 替代，write_log 可断言。

黑盒纪律：不修改任何现有文件。独立可测。
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Union

# 确保项目根在 sys.path（供 bridge / stubs 导入）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.bridge.ports import DevicePort, DeviceStatus, SerialPort
from ctrl.bridge.connection import get_manager
from ctrl.devices.adapters.protocols import PROTOCOLS


# ---------------------------------------------------------------------------
# Arduino 同步触发适配器
# ---------------------------------------------------------------------------

class ArduinoSyncAdapter(SerialPort):
    """Arduino 同步触发板适配器。

    协议：固定发送 'r' 字符触发 Detektor 开始测量。
    参数：state='r'（唯一合法状态值）。

    设备名："Arduino"（对应 instrument_registry.json）
    串口：COM3 / 115200（config.json serial.arduino_port 可覆盖）

    使用示例：
        adapter = ArduinoSyncAdapter()
        adapter.open()
        adapter.send("r")           # 发送同步触发
        adapter.set("state", "r")   # 等价写法
    """

    # t66 P0b-1 设备说明书单表（state：最后写入的同步触发命令缓存，非时序设定值）
    _PARAMS: Dict[str, dict] = {
        "state": dict(type="str", unit=""),
    }
    # t69 P1a：登记名（SCPI 引擎名）——发现器据此装配
    DEVICE_NAMES = ("Arduino",)
    # t118 S2：连接说明书（单一事实源）——alias_for：spec/页面用 synchroArduino
    # （与旧 registry `_alias_for` 语义一致）；driver=DummySerial → 不进 sim 引擎；
    # COM3/115200 与构造默认一致（旧 registry "port":"COM3" 为字段怪癖，不入 spec.port）
    DEVICE_META = dict(
        alias_for="synchroArduino",
        connection=dict(driver="DummySerial", serial_port="COM3", baudrate=115200,
                        channel=None),
    )

    def __init__(
        self,
        port: str = "COM3",
        baudrate: int = 115200,
        serial_port: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """初始化 Arduino 适配器。

        Args:
            port:     串口设备名（COM3）
            baudrate: 波特率（115200）
            serial_port: spec 字段别名（t73：统一签名——serial_port 映射到 port）
        """
        self._port = port or serial_port or "COM3"
        self._baudrate = baudrate
        self._device_name = "Arduino"
        self._cm = get_manager()
        self._registered = False
        self._state = ""  # 当前状态（仅缓存最后一个 'r' 命令）

    # （t66：此处原有 _SUPPORTED_PARAMS 重复声明——类体两处同值，已合并至
    #   类首 _PARAMS 单表单处声明）

    @property
    def name(self) -> str:
        return self._device_name

    def _ensure_registered(self) -> None:
        """幂等注册到 ConnectionManager。"""
        if not self._registered:
            self._cm.register(
                name=self._device_name,
                backend_type="serial",
                config={"port": self._port, "baudrate": self._baudrate},
            )
            self._registered = True

    def open(self) -> None:
        """打开串口连接。幂等：已连接则 no-op。"""
        self._ensure_registered()
        self._cm.open(self._device_name)

    def close(self) -> None:
        """关闭串口连接。幂等。"""
        self._cm.close(self._device_name)

    def status(self) -> DeviceStatus:
        connected = self._cm.is_open(self._device_name)
        return DeviceStatus(connected=connected, extra={"state": self._state})

    # ----- SerialPort ABC -----

    def send(self, cmd: str, encoding: str = "ascii") -> None:
        """发送同步触发命令。

        Args:
            cmd:      命令字符串（仅接受 'r'）
            encoding: 编码（默认 ascii）

        Raises:
            ValueError: 命令不是 'r'
            ConnectionError: 设备未连接
        """
        if cmd not in ("r", "R"):
            raise ValueError(
                f"ArduinoSyncAdapter: unsupported command {cmd!r}; only 'r' is valid"
            )
        entry = self._cm.get(self._device_name)
        entry.write(cmd)
        self._state = cmd

    def query(
        self, cmd: str, encoding: str = "ascii", timeout: float = 2.0
    ) -> str:
        """Arduino 不支持查询。"""
        raise NotImplementedError(f"{self.name}: query not supported")

    # ----- 扩展 API（统一参数名映射） -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数。仅支持 state='r'。"""
        if param == "state":
            self.send(str(value))
        else:
            raise ValueError(
                f"ArduinoSyncAdapter: unknown param {param!r}; only 'state' is supported"
            )

    def get(self, param: str, unit: str = "") -> str:
        """读取当前缓存状态。"""
        if param == "state":
            return self._state
        raise KeyError(
            f"ArduinoSyncAdapter: unknown param {param!r}; only 'state' is supported"
        )

    def register_instance(self) -> None:
        """注册到全局 Port 注册表。"""
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return (
            f"ArduinoSyncAdapter(port={self._port!r}, baudrate={self._baudrate})"
        )


# ---------------------------------------------------------------------------
# Freezing Pulse KDT259420 适配器
# ---------------------------------------------------------------------------

class FreezingPulseAdapter(SerialPort):
    """KDT259420 冻结脉冲适配器。

    协议（参考 ThreadRunExperiment16.set_freezing_pulse_*）：
        频率：:FREQ <kHz>\r\n  （paramInstru 值为 MHz，*1000 → kHz）
        功率：:POW <val>\r\n    （paramInstru 值直接发送）

    统一参数名映射（bridge_param_names.md）：
        frequency → :FREQ <kHz>    （输入 Hz，内部 *1e-3 → kHz）
        power     → :POW <val>     （输入 dBm，直接发送）

    设备名："FreezingPulse"（对应 instrument_registry.json）
    串口：COM5 / 115200（config.json serial.freezing_pulse_port 可覆盖）

    使用示例：
        adapter = FreezingPulseAdapter()
        adapter.open()
        adapter.set("frequency", 1_000_000)   # 1 MHz → :FREQ 1000
        adapter.set("power", 10.5)             # → :POW 10.5
        adapter.send(":FREQ 2000\r\n")         # 原始命令透传
    """

    # 统一参数名 → (SCPI 模板, 单位转换函数)
    _PARAM_MAP: Dict[str, tuple[str, callable]] = {
        "frequency": (
            ":FREQ {val}\r\n",
            lambda v: float(v) * 1e-3,  # Hz → kHz
        ),
        "power": (
            ":POW {val}\r\n",
            lambda v: float(v),  # dBm，直接发送
        ),
    }

    # t66 P0b-1 设备说明书单表：旧 _SUPPORTED_PARAMS 声明位；
    # set 实现仍走 _PARAM_MAP（模板+单位换算 Python 逻辑，Hz→kHz）
    _PARAMS: Dict[str, dict] = {
        "frequency": dict(type="float", unit="Hz", timing=True),
        "power":     dict(type="float", unit="dBm", timing=True),
    }
    # t69 P1a：登记名（SCPI 引擎名）——发现器据此装配
    DEVICE_NAMES = ("FreezingPulse",)
    # t118 S1：协议声明（单一事实源）——KDT259420 串口协议
    CMD_TABLE: str = "kdt259420"
    COMMAND_PATTERNS: Any = PROTOCOLS["kdt259420"]
    # t118 S2：连接说明书（单一事实源，替代 registry 条目；Serial COM5）
    DEVICE_META = dict(
        connection=dict(driver="Serial", serial_port="COM5", baudrate=115200,
                        channel=None),
    )

    def __init__(
        self,
        port: str = "COM5",
        baudrate: int = 115200,
        serial_port: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """初始化 FreezingPulse 适配器。

        Args:
            port:     串口设备名（COM5）
            baudrate: 波特率（115200）
            serial_port: spec 字段别名（t73：统一签名——serial_port 映射到 port）
        """
        self._port = port or serial_port or "COM5"
        self._baudrate = baudrate
        self._device_name = "FreezingPulse"
        self._cm = get_manager()
        self._registered = False
        self._params: Dict[str, Any] = {"frequency": 0.0, "power": 0.0}

    @property
    def name(self) -> str:
        return self._device_name

    def _ensure_registered(self) -> None:
        if not self._registered:
            self._cm.register(
                name=self._device_name,
                backend_type="serial",
                config={"port": self._port, "baudrate": self._baudrate},
            )
            self._registered = True

    def open(self) -> None:
        self._ensure_registered()
        self._cm.open(self._device_name)

    def close(self) -> None:
        self._cm.close(self._device_name)

    def status(self) -> DeviceStatus:
        connected = self._cm.is_open(self._device_name)
        return DeviceStatus(
            connected=connected, extra=dict(self._params)
        )

    # ----- SerialPort ABC -----

    def send(self, cmd: str, encoding: str = "ascii") -> None:
        """发送原始串口命令。

        Args:
            cmd:      原始命令字符串（如 ":FREQ 1000\r\n"）
            encoding: 编码（默认 ascii）

        Raises:
            ConnectionError: 设备未连接
        """
        entry = self._cm.get(self._device_name)
        entry.write(cmd)

    def query(
        self, cmd: str, encoding: str = "ascii", timeout: float = 2.0
    ) -> str:
        """发送命令并读取响应。

        Args:
            cmd:      查询命令
            encoding: 编码
            timeout:  读超时（秒）
        Returns:
            设备返回字符串
        Raises:
            ConnectionError: 设备未连接
        """
        entry = self._cm.get(self._device_name)
        entry.write(cmd + "\r\n")
        return entry.read(timeout=timeout)

    # ----- Setpoint API（统一参数名映射） -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数。

        Args:
            param:  统一参数名（"frequency" 或 "power"）
            value:  参数值（frequency: Hz, power: dBm）
            unit:   单位（留空使用默认单位）

        单位转换：
            frequency: 输入 Hz → 设备命令 :FREQ <kHz>
            power:     输入 dBm → 设备命令 :POW <val>
        """
        if param not in self._PARAM_MAP:
            raise ValueError(
                f"FreezingPulseAdapter: unknown param {param!r}; "
                f"supported: {list(self._PARAM_MAP.keys())}"
            )
        template, convert = self._PARAM_MAP[param]
        converted = convert(value)
        cmd = template.format(val=converted)
        self._params[param] = value  # 缓存原始输入值
        self.send(cmd)

    def get(self, param: str, unit: str = "") -> float:
        """读取参数缓存值（本地缓存，非设备查询）。"""
        if param not in self._params:
            raise KeyError(
                f"FreezingPulseAdapter: unknown param {param!r}"
            )
        return self._params[param]

    def register_instance(self) -> None:
        """注册到全局 Port 注册表。"""
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return (
            f"FreezingPulseAdapter(port={self._port!r}, baudrate={self._baudrate})"
        )
