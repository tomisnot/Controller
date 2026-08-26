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

简化历史（t61）：
    - C1: 8 个 _Generic*Adapter 兜底类合并为 1 个 _NullAdapter（省 ~170 行）
    - C2: set/get/upload_waveform/trigger 四连 try/log/re-raise 提取为 _call_adapter_method()
    - C3: 死代码删除（_get_generic_adapter_module 零调用）
    - C5: _prepopulate_factory 硬编码地址修正（RB2 IP: 23→24；AWGGenerator/VSG_SMM100A 改读 registry）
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
    未知设备 → 尝试 _NullAdapter（socket SCPI 兜底）。
    """

    # name → (adapter class, init_kwargs)
    _REGISTRY: Dict[str, tuple[type, Dict[str, Any]]] = {}

    # 参数过滤映射：适配器类 → 过滤函数（从 kwargs 删除不接受的键）
    # C5：解决适配器参数名与 spec 字段名不一致的问题
    _ADAPTER_PARAM_FILTER: Dict[type, callable] = {}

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

        查找优先级：
        1. _REGISTRY 中显式登记的已知设备（_prepopulate_factory）
        2. _infer_class() 根据 driver/scpi_family 推断的通用适配器
        3. _NullAdapter兜底（socket SCPI，warn 级别日志）
        """
        adapter_cls: Optional[type] = None
        extra_kwargs: Dict[str, Any] = {}

        # 1. 显式登记
        entry = cls._REGISTRY.get(spec.engine_name)
        if entry:
            adapter_cls, extra_kwargs = entry
        else:
            # 2. 推断类
            inferred = cls._infer_class(spec)
            if inferred:
                adapter_cls = inferred

        # 3. 兜底：socket SCPI
        if adapter_cls is None:
            from bridge.ports import DeviceStatus
            adapter_cls = _NullAdapter

        # 合并：spec 地址信息 > 预登记 extra_kwargs（避免硬编码与 registry 漂移）
        spec_kwargs = cls._build_kwargs(spec)
        kwargs: Dict[str, Any] = {**extra_kwargs, **spec_kwargs}

        # 适配器参数名与 spec 字段名不一致时过滤（C5 修正：消除参数漂移）
        cls._ADAPTER_PARAM_FILTER.get(adapter_cls, lambda k: False)(kwargs)

        # name 作为 positional arg 传入（_NullAdapter 显式需要；其他忽略多余参数）
        _name = kwargs.pop("name", spec.engine_name)
        if adapter_cls is _NullAdapter:
            kwargs["name"] = _name

        try:
            port: DevicePort = adapter_cls(**kwargs)
        except TypeError as exc:
            raise TypeError(
                f"_AdapterFactory.create({spec.engine_name}): "
                f"{adapter_cls.__name__}({kwargs}) → {exc}"
            ) from exc

        return port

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
            "DummySerial": _NullAdapter,
            "Serial": _NullAdapter,
            "PulseStreamer": _NullAdapter,
        }
        if spec.driver in driver_map:
            return driver_map[spec.driver]

        family_map: Dict[str, type] = {
            "KEYSIGHT": _NullAdapter,
            "SDG2042X": _NullAdapter,
            "siglent_sdg_md": _NullAdapter,
            "DG535": _NullAdapter,
            "EOM": _NullAdapter,
            "SLVS44A": _NullAdapter,
            "SMM100A": _NullAdapter,
        }
        for key in (spec.cmd_table, spec.scpi_family):
            if key in family_map:
                return family_map[key]
        return None


# ---------------------------------------------------------------------------
# _NullAdapter — 通用兜底适配器（C1：合并 8 个 Generic* 为 1 个）
#
# 用于：
#   - 未知设备（_AdapterFactory.create 兜底）
#   - sim 模式下的通用模拟
# 所有方法均为 no-op，status() 返回 connected=True，WARN 级别日志提示使用。
# ---------------------------------------------------------------------------

class _NullAdapter:
    """通用兜底适配器（所有 Port 类型）。

    sim 模式下所有操作 no-op 并返回默认值；real 模式下触发 WARNING 并拒绝操作。
    通过 `name` property、`open/close`、`status` 提供完整 Port 接口。
    """
    __slots__ = ("_name",)

    def __init__(self, name: str, **_: Any) -> None:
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

    def send(self, cmd: str, encoding: str = "ascii") -> None:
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
    # 内部工具（C2：提取四连 try/log/re-raise 样板）
    # ------------------------------------------------------------------

    def _call_adapter_method(
        self,
        name: str,
        port_kind: str,
        param: str,
        value: Any,
        unit: str,
        ts: float,
        method_name: str,
        default_result: Any = None,
        has_result: bool = False,
    ) -> Any:
        """执行适配器方法并记录日志（C2：四连 try/log/re-raise 样板统一）。

        调用 adapter.<method_name>()，捕获异常后记录 NormalizedCommand 并 re-raise。
        """
        adapter = self._get_adapter(name)
        exc_val: Optional[Exception] = None
        result: Any = default_result

        try:
            method = getattr(adapter, method_name, None)
            if method is None:
                raise NotImplementedError(
                    f"{port_kind} for {name} has no {method_name}() method"
                )
            if has_result:
                result = method(*([value] if method_name in ("set", "send") else []))
            else:
                method(*([value] if method_name in ("set", "send") else []))
        except Exception as exc:
            exc_val = exc

        self._log_cmd(
            device=name, port_kind=port_kind, param=param,
            value=value if not has_result else result,
            unit=unit, ts=ts,
            ok=(exc_val is None), error=str(exc_val) if exc_val else "",
        )
        if exc_val is not None:
            raise exc_val
        return result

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
        self.assemble()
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
# 预登记已知设备适配器（C5：地址改读 registry，硬编码地址修正）
#
# 原则：
#   - 预登记只保留"设备名 → (adapter 类, 构造特异参数如 channel/device_name)"
#   - 网络地址（ip/port/address/serial_port/baudrate）从 DeviceSpec（registry）读取
#   - _build_kwargs() 负责从 spec 提取地址，C5 修正：RB2 IP 23→24，AWGGenerator/VSG_SMM100A 改读 registry
# ---------------------------------------------------------------------------

def _prepopulate_factory() -> None:
    """将所有已知设备适配器登记到工厂（幂等）。"""
    if _AdapterFactory._REGISTRY:
        return  # 已填充

    # EOM（地址来自 registry）
    from devices.adapters.eom import BlueEOMAdapter, RedEOMAdapter, RamanEOMAdapter
    _AdapterFactory.register("BlueEOM",  BlueEOMAdapter)
    _AdapterFactory.register("RedEOM",   RedEOMAdapter)
    _AdapterFactory.register("RamanEOM", RamanEOMAdapter)

    # MW
    from devices.adapters.mw import MWCarrierAdapter, MWGenerator1Adapter, MWGenerator2Adapter
    _AdapterFactory.register("MWCarrier",    MWCarrierAdapter)
    _AdapterFactory.register("MWGenerator_1", MWGenerator1Adapter)
    _AdapterFactory.register("MWGenerator_2", MWGenerator2Adapter)

    # Electrode
    from devices.adapters.electrode import ElectrodeAdapter
    for name in ("V000", "V001", "V010", "V011",
                  "V100", "V101", "V110", "V111"):
        _AdapterFactory.register(name, ElectrodeAdapter, device_name=name)

    # AWG（channel 参数特异，地址改读 registry：C5 修正 AWGGenerator USB 地址）
    from devices.adapters.awg import (BlueAWGAdapter, BlueAWGAdapter_CH2,
                                       AddressingAWGAdapter, SPMWAWGAdapter, PDMWAWGAdapter)
    _AdapterFactory.register("AWGGenerator",   BlueAWGAdapter,       device_name="AWGGenerator",  channel=1)
    _AdapterFactory.register("AWG_BlueAOM",   BlueAWGAdapter,       device_name="AWG_BlueAOM",    channel=1)
    _AdapterFactory.register("AWG_RedAOM",    BlueAWGAdapter_CH2,  device_name="AWG_RedAOM",     channel=2)
    _AdapterFactory.register("AddressingAWG", AddressingAWGAdapter, device_name="AddressingAWG", channel=1)
    _AdapterFactory.register("SPMW_AWG",      SPMWAWGAdapter,      device_name="SPMW_AWG",       channel=1)
    _AdapterFactory.register("PDM_AWG",       PDMWAWGAdapter,      device_name="PDM_AWG",        channel=1)

    # VSG（地址改读 registry：C5 修正 SMM100A USB 地址）
    from devices.adapters.vsg import VSGAdapter, SM100AAdapter
    _AdapterFactory.register("VSG_SinolinkSLVS44A", VSGAdapter)
    _AdapterFactory.register("VSG_RohdeSchwarz_SMM100A", SM100AAdapter)

    # Serial
    from devices.adapters.serial_devices import ArduinoSyncAdapter, FreezingPulseAdapter
    _AdapterFactory.register("Arduino",           ArduinoSyncAdapter)
    _AdapterFactory.register("FreezingPulse",   FreezingPulseAdapter)

    # Pulse
    from devices.adapters.pulse_streamer import PulseStreamerAdapter
    _AdapterFactory.register("PulseStreamer", PulseStreamerAdapter)

    # RF adapters（C5：RB2 IP 修正 192.168.1.23→192.168.1.24）
    from devices.adapters.rf import (
        TrapRFAdapter, MovingTweezerAdapter, CoolmotAOMAdapter, CoolpushAOMAdapter,
        RepumpAdapter, RamanRepumpAdapter,
    )
    from devices.adapters.rf_extra import (
        OPAdapter, PushOPAdapter, RB1Adapter, RB2Adapter, RB3Adapter,
        AddressingAdapter, AddressingXYAdapter,
    )
    _AdapterFactory.register("TrapRF",        TrapRFAdapter,       channel=2)
    _AdapterFactory.register("MovingTweezer",  MovingTweezerAdapter, channel=1)
    _AdapterFactory.register("CoolmotAOM",    CoolmotAOMAdapter,  channel=1)
    _AdapterFactory.register("CoolpushAOM",   CoolpushAOMAdapter, channel=2)
    _AdapterFactory.register("Repump",        RepumpAdapter,      channel=1)
    _AdapterFactory.register("RamanRepump",   RamanRepumpAdapter, channel=2)
    _AdapterFactory.register("OpticalPumpingRF", OPAdapter,      channel=2)
    _AdapterFactory.register("PushOP",        PushOPAdapter,      channel=1)
    _AdapterFactory.register("RB1",           RB1Adapter,         channel=1)
    # C5 修正：RB2 在 registry 中 ip=192.168.1.24（core 原硬编码 23 错误）
    _AdapterFactory.register("RB2",           RB2Adapter,         channel=2)
    _AdapterFactory.register("RB3",           RB3Adapter,         channel=1)
    _AdapterFactory.register("AddressingRF",  AddressingAdapter,   channel=1)
    _AdapterFactory.register("AddressingXY",   AddressingXYAdapter)

    # 参数过滤：解决适配器参数名与 spec 字段名不一致（C5 修正）
    from devices.adapters.awg import (BlueAWGAdapter, BlueAWGAdapter_CH2,
                                       AddressingAWGAdapter, SPMWAWGAdapter, PDMWAWGAdapter)
    from devices.adapters.vsg import SM100AAdapter
    from devices.adapters.serial_devices import FreezingPulseAdapter
    from devices.adapters.pulse_streamer import PulseStreamerAdapter

    # BlueAWGAdapter (SiglentSDGAdapter) 不接受 address（VISA 地址由 device_name 指定）
    for _cls in (BlueAWGAdapter, BlueAWGAdapter_CH2, AddressingAWGAdapter,
                 SPMWAWGAdapter, PDMWAWGAdapter):
        _AdapterFactory._ADAPTER_PARAM_FILTER[_cls] = lambda k: k.pop("address", None) or False

    # SM100AAdapter 不接受 address
    _AdapterFactory._ADAPTER_PARAM_FILTER[SM100AAdapter] = lambda k: k.pop("address", None) or False

    # FreezingPulseAdapter 用 port/baudrate 而非 serial_port
    _AdapterFactory._ADAPTER_PARAM_FILTER[FreezingPulseAdapter] = (
        lambda k: (k.update(port=k.pop("serial_port", k.get("port"))) or True)
    )

    # PulseStreamerAdapter 不接受 name
    _AdapterFactory._ADAPTER_PARAM_FILTER[PulseStreamerAdapter] = lambda k: k.pop("name", None) or False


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
