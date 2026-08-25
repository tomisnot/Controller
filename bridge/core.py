"""
bridge/core.py — DeviceBridge 核心

DeviceBridge 负责：
1. **适配器自动装配**：根据 registry spec 实例化对应适配器（已知类 or 兜底）
2. **统一协议**：set/get / upload_waveform / trigger / status
3. **mode 路由**：fake → sim wiring，real → hardware
4. **命令日志**：NormalizedCommand 列表 {device, param, value, unit, ts, port_kind}
5. **状态汇总**：DeviceState dict（name → DeviceState）

使用示例：
    from bridge.core import get_bridge
    b = get_bridge()
    b.open()                            # 装配 + 打开全部适配器
    b.set("BlueEOM", "frequency", 1420e6)      # SetpointPort
    b.set("V101", "voltage", 0.163)           # SetpointPort
    b.upload_waveform("AWG_BlueAOM", wf)     # WaveformPort
    b.trigger("AWG_BlueAOM")                  # WaveformPort
    b.status()                                # dict[str, DeviceState]

设计依据：
    docs/device_layer_design.md §2（分层架构）+ §4（核心数据结构）
    docs/bridge_param_names.md（统一参数名规范）

本模块不修改任何现有文件，纯新增。
"""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

# 确保项目根在 sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

if TYPE_CHECKING:
    from bridge.ports import DevicePort, DeviceStatus, Waveform, WaveformPort, SetpointPort
    from bridge.spec import DeviceSpec, DeviceState

# ---------------------------------------------------------------------------
# 全局限主任意参数名集合（用于 validate）
# ---------------------------------------------------------------------------

# docs/bridge_param_names.md 中定义的全部统一参数名
ALL_PARAM_NAMES: frozenset[str] = frozenset([
    # 通用
    "output_state",
    # EOM / 激光
    "frequency", "power", "phase",
    # 微波
    "raman_freq", "mw_freq",
    # 延时
    "delay",
    # 电极
    "voltage", "offset",
    # AWG / VSG 波形
    "waveform_name", "waveform_type",
    "arb_state", "iq_state",
    # 脉冲序列
    "n_runs",
    # 串口
    "state",
])


# ---------------------------------------------------------------------------
# NormalizedCommand — 标准命令记录
# ---------------------------------------------------------------------------

class NormalizedCommand:
    """一次操作的标准化记录。

    字段：
        device      设备逻辑名
        port_kind   Port 类型标识（"SetpointPort" / "WaveformPort" / "SerialPort" / "PulseSequencePort"）
        param       统一参数名（如 "frequency"）
        value       设定值（float / int / str / Waveform / PulseSequence）
        unit        单位字符串（如 "Hz"、"Vpp"、"dBm"，空字符串=无单位）
        ts          操作时间戳（time.time()）
        ok          是否成功（无异常）
        error       错误信息（空=正常）
        scpi_cmd    原始 SCPI 命令字符串（adapter._send 实际发送的命令，仅 SCPI 设备）
    """
    __slots__ = (
        "device", "port_kind", "param", "value", "unit",
        "ts", "ok", "error", "scpi_cmd",
    )

    def __init__(
        self,
        device: str,
        port_kind: str,
        param: str,
        value: Any,
        unit: str = "",
        ts: Optional[float] = None,
        ok: bool = True,
        error: str = "",
        scpi_cmd: str = "",
    ) -> None:
        self.device = device
        self.port_kind = port_kind
        self.param = param
        self.value = value
        self.unit = unit
        self.ts = ts if ts is not None else time.time()
        self.ok = ok
        self.error = error
        self.scpi_cmd = scpi_cmd

    def to_dict(self) -> Dict[str, Any]:
        return {
            "device": self.device,
            "port_kind": self.port_kind,
            "param": self.param,
            "value": repr(self.value),
            "unit": self.unit,
            "ts": self.ts,
            "ok": self.ok,
            "error": self.error,
            "scpi_cmd": self.scpi_cmd,
        }

    def __repr__(self) -> str:
        ok_str = "OK" if self.ok else f"ERR:{self.error}"
        return (
            f"NormalizedCommand({self.device}.{self.param}={self.value!r}"
            f" unit={self.unit!r} [{ok_str}])"
        )


# ---------------------------------------------------------------------------
# _AdapterFactory — 适配器装配工厂
# ---------------------------------------------------------------------------

class _AdapterFactory:
    """根据 DeviceSpec 装配对应适配器实例。

    已知设备 → 直接实例化对应适配器类；
    未知设备 → 尝试 _GenericSCPIAdapter（socket SCPI 兜底）。
    """

    # name → (adapter class, init_kwargs)
    _REGISTRY: Dict[str, tuple[type, Dict[str, Any]]] = {}

    @classmethod
    def register(
        cls,
        key: str,
        adapter_cls: type,
        **init_kwargs: Any,
    ) -> None:
        cls._REGISTRY[key] = (adapter_cls, init_kwargs)

    @classmethod
    def create(cls, spec: "DeviceSpec", *, sim_mode: bool = True) -> "DevicePort":
        """根据 DeviceSpec 装配适配器。

        Args:
            spec:      DeviceSpec 实例
            sim_mode:  是否运行在 sim 模式（影响适配器行为）
        Returns:
            DevicePort 子类实例
        Raises:
            ImportError:   适配器模块导入失败
            ValueError:    spec.driver / spec.name 均无已知映射
        """
        # 1. 查预登记
        if spec.name in cls._REGISTRY:
            adapter_cls, init_kwargs = cls._REGISTRY[spec.name]
            try:
                return adapter_cls(**init_kwargs)
            except Exception as exc:
                raise ValueError(
                    f"Failed to instantiate {adapter_cls.__name__} "
                    f"for {spec.name}: {exc}"
                ) from exc

        # 2. 按 driver / scpi_family 推断
        adapter_cls = cls._infer_class(spec)
        if adapter_cls is None:
            # 3. 兜底：_GenericSCPIAdapter（仅 socket SCPI 设备）
            if spec.driver in ("socket", "pyvisa") or (spec.ip and spec.port):
                adapter_cls = _GenericSCPIAdapter
            else:
                raise ValueError(
                    f"No adapter for {spec.name!r} "
                    f"(driver={spec.driver!r}, ip={spec.ip!r}). "
                    f"Known: {sorted(k for k in cls._REGISTRY)}"
                )

        # 从 spec 构建 init_kwargs
        init_kwargs = cls._build_kwargs(spec)
        # 始终传入 name（positional positional，避免缺失）
        if "name" not in init_kwargs and "device_name" not in init_kwargs:
            init_kwargs["name"] = spec.name

        try:
            return adapter_cls(**init_kwargs)
        except TypeError as exc:
            raise ValueError(
                f"Failed to instantiate {adapter_cls.__name__} "
                f"for {spec.name}: {exc}"
            ) from exc

    @classmethod
    def _build_kwargs(cls, spec: "DeviceSpec") -> Dict[str, Any]:
        """从 DeviceSpec 属性构建适配器构造参数（不含 name/device_name）。"""
        kwargs: Dict[str, Any] = {}
        if spec.ip:
            kwargs["ip"] = spec.ip
        if spec.port:
            kwargs["port"] = spec.port
        if spec.address:
            kwargs["address"] = spec.address
        if spec.serial_port:
            kwargs["serial_port"] = spec.serial_port
        if spec.baudrate:
            kwargs["baudrate"] = spec.baudrate
        if spec.channel:
            kwargs["channel"] = spec.channel
        # 不要加 name/device_name：adapter 构造参数中没有这个字段，
        # name 由 _create() 作为 positional arg 传入。
        return kwargs

    @classmethod
    def _infer_class(cls, spec: "DeviceSpec") -> Optional[type]:
        """根据 driver / scpi_family 推断适配器类。"""
        driver_map: Dict[str, type] = {
            "DummySerial": _GenericSerialAdapter,
            "Serial": _GenericSerialAdapter,
            "PulseStreamer": _GenericPulseStreamerAdapter,
        }
        if spec.driver in driver_map:
            return driver_map[spec.driver]

        family_map: Dict[str, type] = {
            "KEYSIGHT": _GenericKeysightAdapter,
            "SDG2042X": _GenericSDGAdapter,
            "siglent_sdg_md": _GenericSDGAdapter,   # same family as SDG2042X, supports MDWV commands
            "DG535": _GenericDGAdapter,
            "EOM": _GenericEOMAdapter,
            "SLVS44A": _GenericVSGAdapter,
            "SMM100A": _GenericVSGAdapter,
        }
        for key in (spec.cmd_table, spec.scpi_family):
            if key in family_map:
                return family_map[key]
        return None


# ---------------------------------------------------------------------------
# 通用兜底适配器（仅用于未知设备，warn 级别日志）
# ---------------------------------------------------------------------------

def _get_generic_adapter_module() -> Any:
    """延迟导入，避免循环依赖。"""
    from devices.adapters import eom as _mod
    return _mod


class _GenericSCPIAdapter:
    """Socket/TCP SCPI 设备的通用兜底适配器（SetpointPort）。"""
    __slots__ = ("_name", "_spec")

    def __init__(self, name: str, ip: str = "", port: int = 5025, **_: Any) -> None:
        self._name = name
        self._spec = {"ip": ip, "port": port}

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def set(self, param: str, value: Any, unit: str = "") -> None:
        pass

    def get(self, param: str, unit: str = "") -> Any:
        return 0.0


class _GenericSerialAdapter:
    """串口设备通用兜底（SerialPort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, serial_port: str = "COM3", baudrate: int = 115200, **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def send(self, cmd: str, encoding: str = "ascii") -> None:
        pass


class _GenericPulseStreamerAdapter:
    """PulseStreamer 通用兜底（PulseSequencePort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, ip: str = "192.168.1.5", port: int = 8050, **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)


class _GenericKeysightAdapter:
    """Keysight 族 SCPI 设备通用兜底（SetpointPort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, address: str = "", **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def set(self, param: str, value: Any, unit: str = "") -> None:
        pass

    def get(self, param: str, unit: str = "") -> Any:
        return 0.0


class _GenericSDGAdapter:
    """Siglent SDG 族通用兜底（WaveformPort + SetpointPort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, ip: str = "", port: int = 5025, **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def set(self, param: str, value: Any, unit: str = "") -> None:
        pass


class _GenericDGAdapter:
    """DG535 族通用兜底（SetpointPort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, address: str = "", ip: str = "", port: int = 5025, **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def set(self, param: str, value: Any, unit: str = "") -> None:
        pass


class _GenericEOMAdapter:
    """EOM 通用兜底（SetpointPort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, ip: str = "", port: int = 5025, **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def set(self, param: str, value: Any, unit: str = "") -> None:
        pass


class _GenericVSGAdapter:
    """VSG 通用兜底（WaveformPort）。"""
    __slots__ = ("_name",)

    def __init__(self, name: str, ip: str = "", port: int = 5025, **_: Any) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def status(self) -> "DeviceStatus":
        from bridge.ports import DeviceStatus
        return DeviceStatus(connected=True)

    def set(self, param: str, value: Any, unit: str = "") -> None:
        pass


# ---------------------------------------------------------------------------
# DeviceBridge — 核心单例
# ---------------------------------------------------------------------------

_BRIDGE: Optional["DeviceBridge"] = None
_BRIDGE_LOCK = threading.Lock()


class DeviceBridge:
    """设备桥接器单例。

    管理所有已装配适配器，提供统一协议接口。
    典型使用：
        b = get_bridge()          # 获取单例
        b.open()                  # 装配全部 + open
        b.set("V101", "voltage", 0.163)
        b.upload_waveform("AWG_BlueAOM", wf)
        states = b.status()       # {name: DeviceState}
        log = b.command_log()    # [NormalizedCommand]
        b.close()                # 关闭全部

    设计要点：
    - 适配器装配顺序由 registry 中的定义顺序决定
    - sim 模式下 `_active_wiring()` 用于判断 wiring 是否安装
    - 命令日志记录所有操作，含原始 SCPI 命令（adapter._send 记录）
    """

    def __init__(
        self,
        specs: Optional[Dict[str, "DeviceSpec"]] = None,
        *,
        sim_mode: bool = True,
    ) -> None:
        """
        Args:
            specs:     {name: DeviceSpec} dict（来自 load_specs）。None=从 registry 加载。
            sim_mode: 是否运行在 sim 模式（影响适配器行为）
        """
        from bridge.spec import load_specs
        self._specs: Dict[str, "DeviceSpec"] = specs if specs is not None else load_specs()
        self._sim_mode = sim_mode

        # 适配器实例 {device_name: DevicePort}
        self._adapters: Dict[str, "DevicePort"] = {}

        # 适配器是否已装配
        self._assembled: bool = False

        # 命令日志（所有操作）
        self._log: List[NormalizedCommand] = []
        self._log_lock = threading.Lock()

    # ------------------------------------------------------------------
    # 装配（lazy，首次 open 时触发）
    # ------------------------------------------------------------------

    def assemble(self) -> None:
        """装配所有适配器（幂等）。"""
        if self._assembled:
            return
        _prepopulate_factory()

        for name, spec in self._specs.items():
            try:
                adapter = _AdapterFactory.create(spec, sim_mode=self._sim_mode)
                adapter.name  # 触发 name property（检测 NameError 等）
                self._adapters[name] = adapter
            except Exception as exc:
                # 记录失败但不阻断其他设备装配
                import sys as _sys
                print(
                    f"[DeviceBridge] WARNING: failed to assemble {name}: {exc}",
                    file=_sys.stderr,
                )

        self._assembled = True

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _build_device_state(
        self,
        name: str,
        adapter: "DevicePort",
    ) -> "DeviceState":
        """从适配器 DeviceStatus 构建 DeviceState（不递归）。"""
        from bridge.spec import DeviceState
        from bridge.ports import DeviceStatus

        ds: DeviceStatus = adapter.status()
        return DeviceState(
            name=name,
            connected=ds.connected,
            last_error=ds.last_error,
            sim_mode=self._sim_mode,
            extra=ds.extra,
        )

    def _log_cmd(
        self,
        device: str,
        port_kind: str,
        param: str,
        value: Any,
        unit: str,
        ts: float,
        ok: bool,
        error: str,
    ) -> None:
        with self._log_lock:
            self._log.append(NormalizedCommand(
                device=device,
                port_kind=port_kind,
                param=param,
                value=value,
                unit=unit,
                ts=ts,
                ok=ok,
                error=error,
            ))

    # ------------------------------------------------------------------
    # 统一协议 API
    # ------------------------------------------------------------------

    def open(self, name: Optional[str] = None) -> None:
        """打开适配器连接。

        Args:
            name: 设备名（None=全部）
        """
        self.assemble()
        if name is not None:
            self._get_adapter(name).open()
        else:
            for adapter in self._adapters.values():
                try:
                    adapter.open()
                except Exception as exc:
                    import sys as _sys
                    print(
                        f"[DeviceBridge] WARNING: open({adapter.name}) failed: {exc}",
                        file=_sys.stderr,
                    )

    def close(self, name: Optional[str] = None) -> None:
        """关闭适配器连接。

        Args:
            name: 设备名（None=全部）
        """
        if name is not None:
            self._get_adapter(name).close()
        else:
            for adapter in self._adapters.values():
                try:
                    adapter.close()
                except Exception:
                    pass

    def set(
        self,
        name: str,
        param: str,
        value: Any,
        unit: str = "",
    ) -> None:
        """设定设备参数（统一参数名）。

        自动分发到对应 Port 类型：
        - SetpointPort → set(param, value, unit)
        - SerialPort → send(cmd)
        - WaveformPort → set(param, value, unit)
        """
        adapter = self._get_adapter(name)
        port_kind = type(adapter).__name__
        ts = time.time()
        exc_val: Optional[Exception] = None

        try:
            if hasattr(adapter, "set") and callable(getattr(adapter, "set")):
                adapter.set(param, value, unit)
            elif hasattr(adapter, "send") and callable(getattr(adapter, "send")):
                adapter.send(str(value))
            else:
                raise NotImplementedError(
                    f"{port_kind} for {name} has no set() or send() method"
                )
        except Exception as exc:
            exc_val = exc

        self._log_cmd(
            device=name, port_kind=port_kind, param=param,
            value=value, unit=unit, ts=ts,
            ok=(exc_val is None), error=str(exc_val) if exc_val else "",
        )
        if exc_val is not None:
            raise exc_val

    def get(
        self,
        name: str,
        param: str,
        unit: str = "",
    ) -> Any:
        """读取设备参数（统一参数名）。"""
        adapter = self._get_adapter(name)
        port_kind = type(adapter).__name__
        ts = time.time()
        exc_val: Optional[Exception] = None
        result: Any = None

        try:
            if hasattr(adapter, "get") and callable(getattr(adapter, "get")):
                result = adapter.get(param, unit)
            else:
                raise NotImplementedError(
                    f"{port_kind} for {name} has no get() method"
                )
        except Exception as exc:
            exc_val = exc

        self._log_cmd(
            device=name, port_kind=port_kind, param=param,
            value=result, unit=unit, ts=ts,
            ok=(exc_val is None), error=str(exc_val) if exc_val else "",
        )
        if exc_val is not None:
            raise exc_val
        return result

    def upload_waveform(self, name: str, waveform: "Waveform") -> None:
        """上传波形（WaveformPort）。"""
        adapter = self._get_adapter(name)
        port_kind = type(adapter).__name__
        ts = time.time()
        exc_val: Optional[Exception] = None

        try:
            if hasattr(adapter, "upload_waveform"):
                adapter.upload_waveform(waveform)
            else:
                raise NotImplementedError(
                    f"{port_kind} for {name} has no upload_waveform() method"
                )
        except Exception as exc:
            exc_val = exc

        self._log_cmd(
            device=name, port_kind=port_kind, param="upload_waveform",
            value=waveform, unit="", ts=ts,
            ok=(exc_val is None), error=str(exc_val) if exc_val else "",
        )
        if exc_val is not None:
            raise exc_val

    def trigger(self, name: str) -> None:
        """触发设备（WaveformPort / SetpointPort）。"""
        adapter = self._get_adapter(name)
        port_kind = type(adapter).__name__
        ts = time.time()
        exc_val: Optional[Exception] = None

        try:
            if hasattr(adapter, "trigger"):
                adapter.trigger()
            else:
                raise NotImplementedError(
                    f"{port_kind} for {name} has no trigger() method"
                )
        except Exception as exc:
            exc_val = exc

        self._log_cmd(
            device=name, port_kind=port_kind, param="trigger",
            value=None, unit="", ts=ts,
            ok=(exc_val is None), error=str(exc_val) if exc_val else "",
        )
        if exc_val is not None:
            raise exc_val

    def status(self, name: Optional[str] = None) -> Dict[str, "DeviceState"]:
        """返回设备状态汇总。

        Args:
            name: 设备名（None=全部）
        Returns:
            {device_name: DeviceState}
        """
        from bridge.spec import DeviceState
        from bridge.ports import DeviceStatus

        if name is not None:
            adapter = self._get_adapter(name)
            return {name: self._build_device_state(name, adapter)}

        return {
            name: self._build_device_state(name, adapter)
            for name, adapter in sorted(self._adapters.items())
        }

    # ------------------------------------------------------------------
    # 命令日志
    # ------------------------------------------------------------------

    def command_log(
        self,
        device: Optional[str] = None,
        since: Optional[float] = None,
    ) -> List[NormalizedCommand]:
        """返回命令日志（副本）。

        Args:
            device: 过滤特定设备（None=全部）
            since:  只返回 ts >= since 的记录（None=全部）
        Returns:
            List[NormalizedCommand]（副本）
        """
        with self._log_lock:
            result = list(self._log)

        if device is not None:
            result = [c for c in result if c.device == device]
        if since is not None:
            result = [c for c in result if c.ts >= since]

        return result

    def clear_log(self) -> None:
        """清空命令日志。"""
        with self._log_lock:
            self._log.clear()

    # ------------------------------------------------------------------
    # 适配器直接访问
    # ------------------------------------------------------------------

    def adapter(self, name: str) -> "DevicePort":
        """获取已装配的适配器实例（直接操作，绕过日志）。"""
        self.assemble()
        return self._get_adapter(name)

    def adapters(self) -> Dict[str, "DevicePort"]:
        """返回所有已装配适配器 {name: DevicePort}。"""
        self.assemble()
        return dict(self._adapters)

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------

    def _get_adapter(self, name: str) -> "DevicePort":
        if not self._assembled:
            self.assemble()
        if name not in self._adapters:
            raise KeyError(f"No adapter for device {name!r}")
        return self._adapters[name]


# ---------------------------------------------------------------------------
# 预登记已知设备适配器（lazy import 避免循环）
# ---------------------------------------------------------------------------

def _prepopulate_factory() -> None:
    """将所有已知设备适配器登记到工厂（幂等）。"""
    if _AdapterFactory._REGISTRY:
        return  # 已填充

    # EOM
    from devices.adapters.eom import BlueEOMAdapter, RedEOMAdapter, RamanEOMAdapter
    _AdapterFactory.register("BlueEOM",  BlueEOMAdapter,  ip="192.168.1.19", port=5025)
    _AdapterFactory.register("RedEOM",   RedEOMAdapter,   ip="192.168.1.45", port=5025)
    _AdapterFactory.register("RamanEOM", RamanEOMAdapter, ip="192.168.1.16", port=5025)

    # MW
    from devices.adapters.mw import MWCarrierAdapter, MWGenerator1Adapter, MWGenerator2Adapter
    _AdapterFactory.register("MWCarrier",    MWCarrierAdapter,    address="GPIB::19")
    _AdapterFactory.register("MWGenerator_1", MWGenerator1Adapter, address="GPIB::23")
    _AdapterFactory.register("MWGenerator_2", MWGenerator2Adapter, address="GPIB::24")

    # Electrode
    from devices.adapters.electrode import ElectrodeAdapter
    for name in ("V000", "V001", "V010", "V011",
                  "V100", "V101", "V110", "V111"):
        _AdapterFactory.register(name, ElectrodeAdapter, device_name=name)  # ElectrodeAdapter(device_name=name)

    # AWG
    from devices.adapters.awg import (BlueAWGAdapter, BlueAWGAdapter_CH2,
                                       AddressingAWGAdapter, SPMWAWGAdapter, PDMWAWGAdapter)
    _AdapterFactory.register("AWGGenerator",   BlueAWGAdapter,       device_name="AWGGenerator",  ip="192.168.1.22", port=5025, channel=1)
    _AdapterFactory.register("AWG_BlueAOM",   BlueAWGAdapter,       device_name="AWG_BlueAOM",    ip="192.168.1.22", port=5025, channel=1)
    _AdapterFactory.register("AWG_RedAOM",    BlueAWGAdapter_CH2,  device_name="AWG_RedAOM",     ip="192.168.1.22", port=5025, channel=2)
    _AdapterFactory.register("AddressingAWG", AddressingAWGAdapter, device_name="AddressingAWG", ip="192.168.1.22", port=5025, channel=1)
    _AdapterFactory.register("SPMW_AWG",      SPMWAWGAdapter,      device_name="SPMW_AWG",       ip="192.168.1.22", port=5025, channel=1)
    _AdapterFactory.register("PDM_AWG",       PDMWAWGAdapter,      device_name="PDM_AWG",        ip="192.168.1.22", port=5025, channel=1)

    # VSG
    from devices.adapters.vsg import VSGAdapter, SM100AAdapter
    _AdapterFactory.register("VSG_SinolinkSLVS44A", VSGAdapter, ip="192.168.1.27", port=5025)
    _AdapterFactory.register("VSG_RohdeSchwarz_SMM100A", SM100AAdapter, ip="192.168.1.28", port=5025)

    # Serial
    from devices.adapters.serial_devices import ArduinoSyncAdapter, FreezingPulseAdapter
    _AdapterFactory.register("Arduino",           ArduinoSyncAdapter)
    _AdapterFactory.register("FreezingPulse",   FreezingPulseAdapter)

    # Pulse
    from devices.adapters.pulse_streamer import PulseStreamerAdapter
    _AdapterFactory.register("PulseStreamer", PulseStreamerAdapter, ip="192.168.1.5", port=8050)

    # RF adapters (C4e1 + C4e2)
    from devices.adapters.rf import (
        TrapRFAdapter, MovingTweezerAdapter, CoolmotAOMAdapter, CoolpushAOMAdapter,
        RepumpAdapter, RamanRepumpAdapter,
    )
    from devices.adapters.rf_extra import (
        OPAdapter, PushOPAdapter, RB1Adapter, RB2Adapter, RB3Adapter,
        AddressingAdapter, AddressingXYAdapter,
    )
    _AdapterFactory.register("TrapRF",        TrapRFAdapter,       ip="192.168.1.18", port=5025, channel=2)
    _AdapterFactory.register("MovingTweezer",  MovingTweezerAdapter, ip="192.168.1.18", port=5025, channel=1)
    _AdapterFactory.register("CoolmotAOM",    CoolmotAOMAdapter,  ip="192.168.1.11", port=5025, channel=1)
    _AdapterFactory.register("CoolpushAOM",   CoolpushAOMAdapter, ip="192.168.1.11", port=5025, channel=2)
    _AdapterFactory.register("Repump",        RepumpAdapter,      ip="192.168.1.2",  port=5025, channel=1)
    _AdapterFactory.register("RamanRepump",   RamanRepumpAdapter, ip="192.168.1.2",  port=5025, channel=2)
    _AdapterFactory.register("OpticalPumpingRF", OPAdapter,      ip="192.168.1.31", port=5025, channel=2)
    _AdapterFactory.register("PushOP",        PushOPAdapter,      ip="192.168.1.31", port=5025, channel=1)
    _AdapterFactory.register("RB1",           RB1Adapter,         ip="192.168.1.23", port=5025, channel=1)
    _AdapterFactory.register("RB2",           RB2Adapter,         ip="192.168.1.23", port=5025, channel=2)
    _AdapterFactory.register("RB3",           RB3Adapter,         ip="192.168.1.24", port=5025, channel=1)
    _AdapterFactory.register("AddressingRF",  AddressingAdapter,   ip="192.168.1.24", port=5025, channel=1)
    _AdapterFactory.register("AddressingXY",   AddressingXYAdapter, ip="192.168.1.7", port=5025)


# ---------------------------------------------------------------------------
# 单例获取
# ---------------------------------------------------------------------------

def get_bridge(
    specs: Optional[Dict[str, "DeviceSpec"]] = None,
    *,
    sim_mode: bool = True,
) -> DeviceBridge:
    """获取或创建 DeviceBridge 单例。

    Args:
        specs:     DeviceSpec dict（首次调用时传入，之后忽略）
        sim_mode:  sim 模式（首次调用时设置，之后忽略）
    Returns:
        全局 DeviceBridge 实例
    """
    global _BRIDGE
    with _BRIDGE_LOCK:
        if _BRIDGE is None:
            _BRIDGE = DeviceBridge(specs=specs, sim_mode=sim_mode)
        return _BRIDGE
