"""
bridge/ports.py — 设备能力接口 ABC

定义 6 种能力端口（Port），每个适配器实现其一或多个。
接口保守定稿；方法签名不约束驱动内部实现。

接口层次
--------
DevicePort (ABC)          — 基类，所有 Port 的公共行为
├── SetpointPort          — 参数设定型：激光/EOM/微波/延时/电极
├── WaveformPort          — 波形发生器：AWG/VSG
├── DigitalIOPort         — 数字线（NI DAQ DO）
├── AnalogOutputPort      — 模拟输出（NI DAQ AO）
├── PulseSequencePort     — 脉冲序列：PulseStreamer
└── SerialPort            — 串口设备：Arduino/快门

驱动层是黑盒：适配器内部调用任何现有驱动方法，Port 接口不感知。

参数值约定（适用于所有 Port 的 set/get）：
    value  — float 或 int 或 str，原始值（适配器负责单位转换）
    unit   — str，空字符串表示无单位（如 ON/OFF、通道编号等）
    param  — str，统一参数名（见 docs/bridge_param_names.md）

参考文献：
    docs/device_layer_design.md §3
    docs/device_inventory.md 附录 A–C
    docs/device_inventory_baseline.md §10
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple, Union


# ---------------------------------------------------------------------------
# 数据结构（跨 Port 共用）
# ---------------------------------------------------------------------------

class Waveform:
    """波形数据容器。

    由时序线程/实验配置构造，适配器负责转换为设备原生格式
    （.wv / bin / csv 等）。
    """
    __slots__ = ("name", "time_axis", "arrays", "params")

    def __init__(
        self,
        name: str,
        time_axis: Union[List[float], Tuple[float, ...], Any] = (),
        arrays: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.name = name
        self.time_axis = time_axis  # 秒，shape (N,)
        self.arrays = arrays if arrays is not None else {}  # channel_name → numpy array or list
        self.params = params if params is not None else {}    # 任意元数据

    def __repr__(self) -> str:
        chs = list(self.arrays.keys())
        return f"Waveform(name={self.name!r}, channels={chs}, samples={len(self.time_axis)})"


class PulseSequence:
    """脉冲序列容器（PulseStreamer 专用）。

    适配器负责序列→ JSON-RPC → base64 编码。
    """
    __slots__ = ("pulses", "n_runs", "final")

    def __init__(
        self,
        pulses: Union[List[Tuple[int, int, float, float]], Tuple[Tuple[int, int, float, float], ...]],
        n_runs: int = 1,
        final: Optional[Dict[str, float]] = None,
    ) -> None:
        # pulses: List[(time_ns, channel_mask, analog0_volts, analog1_volts)]
        self.pulses = pulses
        self.n_runs = n_runs
        self.final = final if final is not None else {"analog0": 0.0, "analog1": 0.0}

    def __repr__(self) -> str:
        return f"PulseSequence(pulses={len(self.pulses)}, n_runs={self.n_runs})"


class DeviceStatus:
    """设备状态快照。"""
    __slots__ = ("connected", "last_error", "extra")

    def __init__(
        self,
        connected: bool = False,
        last_error: str = "",
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.connected = connected
        self.last_error = last_error
        self.extra = extra if extra is not None else {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "connected": self.connected,
            "last_error": self.last_error,
            **self.extra,
        }

    def __repr__(self) -> str:
        return f"DeviceStatus(connected={self.connected!r}, last_error={self.last_error!r})"


# ---------------------------------------------------------------------------
# DevicePort — 基类
# ---------------------------------------------------------------------------

class DevicePort(ABC):
    """所有能力端口的基类。

    子类必须实现：open, close, status, name property。

    Port 实例与一个 DeviceSpec 一一对应（设备名即 identity），
    适配器持有 Port 实例并暴露给 DeviceBridge。
    """
    _instances: Dict[str, "DevicePort"] = {}  # class-level registry: name → instance

    # t73 F1 统一构造签名（方案 A）：接受 DeviceSpec 全字段并吞掉多余字段。
    # 适配器子类覆写 __init__ 时须带 **kwargs 兼容（签名统一 ≠ 逻辑相同）；
    # 不覆写的子类直接继承本签名（零参数构造也合法）。
    def __init__(self, name: Optional[str] = None, *,
                 ip: Optional[str] = None, port: Any = None,
                 address: Optional[str] = None, serial_port: Optional[str] = None,
                 baudrate: Any = None, channel: Any = None,
                 device_name: Optional[str] = None, **kwargs: Any) -> None:
        super().__init__()
        self._spec_identity: Optional[str] = name or device_name

    @property
    @abstractmethod
    def name(self) -> str:
        """设备逻辑名，对应 instrument_registry.json 中的 instrument name。"""
        ...

    @abstractmethod
    def open(self) -> None:
        """建立物理连接（VISA session / socket / serial 等）。

        幂等：已连接则 no-op。抛出异常表示连接失败。
        """
        ...

    @abstractmethod
    def close(self) -> None:
        """关闭物理连接。

        幂等：已关闭则 no-op。
        """
        ...

    @abstractmethod
    def status(self) -> DeviceStatus:
        """返回设备当前状态快照。

        框架每轮轮询或按需调用，用于设备总览/状态栏。
        """
        ...

    @classmethod
    def get_instance(cls, name: str) -> Optional["DevicePort"]:
        """按 name 查询已注册的 Port 实例（调试/CLI 用）。"""
        return cls._instances.get(name)

    @classmethod
    def register_instance(cls, instance: "DevicePort") -> None:
        """注册 Port 实例到全局注册表（由 ConnectionManager 调用）。"""
        cls._instances[instance.name] = instance

    # ======================================================================
    # 设备说明书单表（t65 P0a，docs/param_spec_sheet.md）
    #
    # 适配器子类声明（写 adapter.py 时一并写，属正常部分）：
    #   _PARAMS = {
    #       "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
    #       "power":     dict(aliases=("pow",), type="float", unit="Vpp", timing=True),
    #       "modulation":dict(aliases=("mod",), type="enum", options=("ON", "OFF")),
    #   }
    #   _COMMANDS = {"frequency": "{ch}:BSWV FRQ,{value}Hz", ...}   # setpoint 命令模板
    #   COMMAND_PATTERNS = ...                                       # 复杂设备命令模式（P0b）
    #
    # 兼容层：无 _PARAMS 的旧适配器（仅 _SUPPORTED_PARAMS/_BASE_PARAMS/_EXTRA_PARAMS/
    # _PARAM_ALIASES）仍可派生 supported/resolve——渐进迁移不破坏现有功能。
    # ======================================================================

    # 规范名 → {aliases, type, unit, options, timing}
    _PARAMS: Dict[str, dict] = {}
    # setpoint 命令模板：规范名 → 模板字符串或模板元组（P0b 迁移用，本步仅定义约定）
    _COMMANDS: Dict[str, Any] = {}
    # 复杂设备显式命令模式（P0b 迁移用，本步仅定义约定）
    COMMAND_PATTERNS: Any = None
    # 兼容旧别名表：别名 → 规范名（可选，_PARAMS 的 aliases 优先）
    _PARAM_ALIASES: Dict[str, str] = {}

    @classmethod
    def _declared_param_names(cls) -> list:
        """规范名有序列表（GUI 显示序）。

        有 _PARAMS → 按 dict 键序；否则按旧声明（_SUPPORTED_PARAMS → _BASE+_EXTRA）去重序。
        """
        if cls._PARAMS:
            return list(cls._PARAMS.keys())
        names: list = []
        for attr in ("_SUPPORTED_PARAMS", "_BASE_PARAMS", "_EXTRA_PARAMS"):
            val = getattr(cls, attr, None)
            if val:
                names.extend(n for n in val if n not in names)
        return names

    @classmethod
    def _supported_params(cls) -> set:
        """规范名集合（GUI 显示/校验用）。"""
        return set(cls._declared_param_names())

    @classmethod
    def _resolve_param(cls, name: str) -> Optional[str]:
        """别名→规范名（提交/校验用）。

        有 _PARAMS：规范名直接命中；aliases 命中 → canonical；都不在 → None（报"不支持"）。
        无 _PARAMS（兼容）：_PARAM_ALIASES 别名表 → canonical；否则声明内直接命中。
        """
        if cls._PARAMS:
            if name in cls._PARAMS:
                return name
            for canonical, meta in cls._PARAMS.items():
                if name in meta.get("aliases", ()):
                    return canonical
            return None
        if name in cls._PARAM_ALIASES:
            return cls._PARAM_ALIASES[name]
        # 用 _declared_param_names（本类 classmethod，不会被旧实例方法遮蔽）
        return name if name in cls._declared_param_names() else None

    @classmethod
    def _timing_params(cls) -> list:
        """可时序参数（timing=True，P4 时序自动接入用）。"""
        if not cls._PARAMS:
            return []
        return [p for p, m in cls._PARAMS.items() if m.get("timing")]

    @classmethod
    def _param_meta(cls, name: str) -> Optional[dict]:
        """规范名 → {type, unit, options, timing}（控件渲染/校验）。

        无 _PARAMS（旧适配器）→ None，GUI 回退本地 _PARAM_META。
        """
        # 显式走本基类 _resolve_param（旧适配器实例方法遮蔽时仍取声明级解析）
        canonical = DevicePort.__dict__["_resolve_param"].__func__(cls, name)
        if canonical is None:
            return None
        if cls._PARAMS and canonical in cls._PARAMS:
            return dict(cls._PARAMS[canonical])
        return None


# ---------------------------------------------------------------------------
# SetpointPort — 参数设定型
# ---------------------------------------------------------------------------

class SetpointPort(DevicePort):
    """参数设定型端口：激光/EOM/微波/延时/电极/地址偏移。

    适配器在内部维护 params → 驱动方法/命令 的映射表。
    统一参数名（param）见 docs/bridge_param_names.md。

    使用示例（适配器内部）：
        self.set("raman_freq", 6808.65, "MHz")
        val = self.get("red_power", "DBM")
    """

    @abstractmethod
    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数值。

        Args:
            param:  统一参数名（见 bridge/param_names.py CANONICAL_PARAMS）
            value:  参数值，适配器负责单位换算
            unit:   单位字符串（如 "MHz", "DBM", "mV", "ns"）；无单位则 ""
        Raises:
            ValueError:  参数名不合法或值越界
            ConnectionError: 设备未连接
        """
        ...

    @abstractmethod
    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取参数当前值。

        Args:
            param:  统一参数名
            unit:   查询时指定的单位（适配器负责转换到统一单位）
        Returns:
            参数当前值（统一单位，float/int/str）
        Raises:
            KeyError:   参数名不合法
            ConnectionError: 设备未连接
        """
        ...

    def set_multiple(self, params: Dict[str, Tuple[Union[float, int, str], str]]) -> None:
        """批量设定多个参数（适配器可 override 实现事务性写入）。

        Args:
            params: {param_name: (value, unit)}
        """
        for param, (value, unit) in params.items():
            self.set(param, value, unit)


# ---------------------------------------------------------------------------
# WaveformPort — 波形发生器
# ---------------------------------------------------------------------------

class WaveformPort(DevicePort):
    """波形发生器端口：AWG / VSG。

    适配器持有设备 VISA session，实现：
        upload_waveform：接收 Waveform，转为设备原生格式，写入设备/上传
        trigger：触发波形播放

    同一设备若有 set/get（设置载频/功率），也实现 SetpointPort，
    通过多继承或组合暴露。
    """

    @abstractmethod
    def upload_waveform(self, waveform: Waveform) -> None:
        """上传波形到设备。

        Args:
            waveform: Waveform 实例
                .name        — 波形名称（设备内唯一标识）
                .time_axis  — 秒，shape (N,)
                .arrays     — {"ch1": [...], "ch2": [...]} 或 {"IQ": (i_data, q_data)}
                .params     — 额外元数据（sample_rate, clock 等）
        Raises:
            ValueError:  波形数据格式错误
            ConnectionError: 设备未连接
        """
        ...

    @abstractmethod
    def trigger(self) -> None:
        """触发已上传波形播放。

        幂等：已触发则 no-op。
        Raises:
            ConnectionError: 设备未连接
        """
        ...

    def select_waveform(self, name: str) -> None:
        """在设备内选择已存在的波形（设备原生操作，非必须实现）。"""
        raise NotImplementedError(f"{self.name}: select_waveform not supported")


# ---------------------------------------------------------------------------
# DigitalIOPort — 数字线
# ---------------------------------------------------------------------------

class DigitalIOPort(DevicePort):
    """数字输出端口：NI DAQ DO / Arduino digital。

    对齐 ctrl/sim/PyDAQmx_fake.py 的 TimelineRecorder 接口。
    """

    @abstractmethod
    def write_lines(self, line_mask: int, value: int) -> None:
        """写一组数字线。

        Args:
            line_mask:  位掩码，表示本次操作影响哪些线（1=写入，0=忽略）
            value:      位掩码，对应 line_mask 中为 1 的线的值（0=低，1=高）
        Example:
            write_lines(0b00001100, 0b00001000)  # 只写 line2=1, line3=0
        Raises:
            ValueError:  线号越界
            ConnectionError: 设备未连接
        """
        ...

    @abstractmethod
    def read_lines(self, line_mask: int = 0xFFFFFFFF) -> int:
        """读数字线状态（仅 NI DAQ 支持；串口设备 raise NotImplementedError）。"""
        ...


# ---------------------------------------------------------------------------
# AnalogOutputPort — 模拟输出
# ---------------------------------------------------------------------------

class AnalogOutputPort(DevicePort):
    """模拟输出端口：NI DAQ AO。

    对齐 ctrl/sim/PyDAQmx_fake.py 的 AO 写接口。
    """

    @abstractmethod
    def write_voltages(self, voltages: Dict[str, float]) -> None:
        """按通道写多路模拟电压。

        Args:
            voltages: {channel_name: voltage}
                channel_name:  字符串通道名（"ao0".."ao7"，或 "ch0".."ch7"）
                voltage:       电压值（伏特），硬件范围 ±10V
        Example:
            write_voltages({"ao0": 2.5, "ao7": -1.0})
        Raises:
            ValueError:      通道名或电压越界
            ConnectionError: 设备未连接
        """
        ...

    @abstractmethod
    def read_voltages(self, channels: Optional[List[str]] = None) -> Dict[str, float]:
        """读模拟通道当前电压（仅 NI DAQ 支持）。"""
        ...


# ---------------------------------------------------------------------------
# PulseSequencePort — 脉冲序列
# ---------------------------------------------------------------------------

class PulseSequencePort(DevicePort):
    """脉冲序列端口：PulseStreamer。

    数据结构 PulseSequence 对齐 ctrl/devices/pulse/pulse_streamer_jrpc.py 的
    stream(seq, n_runs, final) 调用约定。
    """

    @abstractmethod
    def upload_sequence(self, sequence: PulseSequence) -> None:
        """上传脉冲序列到设备内存。

        Args:
            sequence: PulseSequence 实例
                .pulses: [(time_ns, channel_mask, analog0_volts, analog1_volts), ...]
                .n_runs: 重复次数（1 = 单次播放）
                .final:   播放结束后两路模拟通道的维持电压
        Raises:
            ValueError:   序列格式错误
            ConnectionError: 设备未连接
        """
        ...

    @abstractmethod
    def start(self) -> None:
        """触发已上传序列播放。

        幂等：已在播放则 no-op。
        """
        ...

    @abstractmethod
    def stop(self) -> None:
        """立即停止播放。

        幂等：已停止则 no-op。
        """
        ...

    def start_now(self) -> None:
        """等价于 start()，兼容 PulseStreamer 驱动的 startNow() 别名。"""
        self.start()

    def is_running(self) -> bool:
        """查询是否正在播放。"""
        raise NotImplementedError(f"{self.name}: is_running not implemented")


# ---------------------------------------------------------------------------
# SerialPort — 串口设备
# ---------------------------------------------------------------------------

class SerialPort(DevicePort):
    """串口设备端口：Arduino / 快门 / 冻结脉冲 KDT259420。

    对齐 stubs_pyserial.DummySerial 和 sim_bootstrap 的 serial stub 接口。
    """

    @abstractmethod
    def send(self, cmd: str, encoding: str = "ascii") -> None:
        """发送字符串命令（无响应）。

        Args:
            cmd:      命令字符串（如 'r', 'XADJUST,100'）
            encoding: 字符编码，默认 "ascii"
        Raises:
            ConnectionError:  设备未连接
            serial.SerialException: 发送失败
        """
        ...

    @abstractmethod
    def query(self, cmd: str, encoding: str = "ascii", timeout: float = 2.0) -> str:
        """发送并接收响应。

        Args:
            cmd:      查询命令
            encoding: 字符编码
            timeout:  读超时（秒）
        Returns:
            设备返回的原始字符串（不含终止符）
        Raises:
            ConnectionError: 设备未连接
            serial.SerialTimeoutException: 读超时
        """
        ...

    def write_bytes(self, data: bytes) -> None:
        """发送原始字节（二进制协议设备）。"""
        raise NotImplementedError(f"{self.name}: write_bytes not implemented")

    def read_bytes(self, size: int, timeout: float = 2.0) -> bytes:
        """读取原始字节（二进制协议设备）。"""
        raise NotImplementedError(f"{self.name}: read_bytes not implemented")
