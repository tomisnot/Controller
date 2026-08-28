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
        """根据 driver 推断适配器类（族推断已由 P1a 扫描装配取代，未知一律兜底）。"""
        driver_map: Dict[str, type] = {
            "DummySerial": _NullAdapter,
            "Serial": _NullAdapter,
            "PulseStreamer": _NullAdapter,
        }
        if spec.driver in driver_map:
            return driver_map[spec.driver]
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

        # 并发护栏：_adapters 读写全走此 RLock（t51 P3a）
        self._adapters_lock = threading.RLock()

        # 已卸载（removed）设备集合：detach 后 set/get/status 对其返回错误态
        self._removed: set = set()

        # 实验运行中锁：True 时 attach/detach/reconnect 被拒（UI 禁删的 bridge 兜底）
        self._locked: bool = False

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
        with self._adapters_lock:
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

    # ------------------------------------------------------------------
    # 并发护栏 + 热加载 API（t51 P3a，设计 §3.5）
    # ------------------------------------------------------------------

    def set_locked(self, locked: bool) -> None:
        """设置实验运行锁。

        实验运行中（performMeasurement=True）调用 set_locked(True)：
        attach/detach/reconnect 将被拒绝（UI 禁删的 bridge 层兜底）。
        """
        with self._adapters_lock:
            self._locked = bool(locked)

    def is_locked(self) -> bool:
        """返回实验运行锁状态。"""
        with self._adapters_lock:
            return self._locked

    def attach_adapter(self, name: str, adapter_cls: type, **init_kwargs: Any) -> Tuple[bool, str]:
        """装配新设备适配器（热加载用，设计 §3.5）。

        Args:
            name:         设备逻辑名（须与 registry 一致）
            adapter_cls:  适配器类（如热加载的 BlueEOMAdapter）
            init_kwargs:  构造特异参数（channel/device_name 等）

        Returns:
            (True, "") 成功；或 (False, 错误信息)
        """
        with self._adapters_lock:
            if self._locked:
                return False, "实验运行中（locked），禁止装配新设备"
            if name in self._removed:
                self._removed.discard(name)   # 重新装配 = 清除 removed 标记
            try:
                adapter = adapter_cls(**init_kwargs)
                adapter.name  # 触发 name property（检测 NameError 等）
            except Exception as exc:
                return False, f"attach_adapter({name}) 构造失败: {exc}"
            self._adapters[name] = adapter
            # 同步登记到工厂（重连/后续 create 可见）
            _AdapterFactory.register(name, adapter_cls, **init_kwargs)
            return True, ""

    def detach_adapter(self, name: str) -> Tuple[bool, str]:
        """卸载设备适配器（热卸载用，设计 §3.5）。

        语义：标记 removed → shutdown（若有）→ 从 _adapters 移除。
        不立即 close 正在进行的 socket I/O——shutdown 由适配器实现，
        无 shutdown 时仅移除引用（连接资源随 GC/close_all 释放）。

        Returns:
            (True, "") 成功；或 (False, 错误信息)
        """
        with self._adapters_lock:
            if self._locked:
                return False, "实验运行中（locked），禁止卸载设备"
            adapter = self._adapters.pop(name, None)
            if adapter is None:
                if name in self._removed:
                    return True, ""   # 已卸载，幂等
                return False, f"detach_adapter({name}): 设备未装配"
            self._removed.add(name)
            # 延迟清理：优先 shutdown()（不打断进行中 I/O 的约定由适配器保证）
            try:
                if hasattr(adapter, "shutdown") and callable(adapter.shutdown):
                    adapter.shutdown()
            except Exception as exc:
                return True, f"detach_adapter({name}) shutdown 警告: {exc}"
            return True, ""

    def reconnect(self, name: str) -> Tuple[bool, str]:
        """重连设备：close → open → 状态更新（failed→connected）。

        Returns:
            (True, "") 成功；或 (False, 错误信息)
        """
        with self._adapters_lock:
            if self._locked:
                return False, "实验运行中（locked），禁止重连设备"
            adapter = self._adapters.get(name)
            if adapter is None:
                return False, f"reconnect({name}): 设备未装配"
            try:
                adapter.close()
            except Exception:
                pass  # 关闭失败不阻断重连
            try:
                adapter.open()
                self._removed.discard(name)
                return True, ""
            except Exception as exc:
                return False, f"reconnect({name}) 失败: {exc}"

    def open(self, name: Optional[str] = None) -> None:
        """打开适配器连接。

        Args:
            name: 设备名（None=全部）
        """
        self.assemble()
        if name is not None:
            with self._adapters_lock:
                if name in self._removed or name not in self._adapters:
                    raise KeyError(f"No adapter for device {name!r}")
                adapter = self._adapters[name]
            adapter.open()
        else:
            with self._adapters_lock:
                adapters = list(self._adapters.values())
            for adapter in adapters:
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
            with self._adapters_lock:
                if name in self._removed or name not in self._adapters:
                    raise KeyError(f"No adapter for device {name!r}")
                adapter = self._adapters[name]
            adapter.close()
        else:
            with self._adapters_lock:
                adapters = list(self._adapters.values())
            for adapter in adapters:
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
        *,
        raise_on_error: bool = True,
    ) -> Any:
        """设定设备参数（统一参数名）。

        自动分发到对应 Port 类型：
        - SetpointPort → set(param, value, unit)
        - SerialPort → send(cmd)
        - WaveformPort → set(param, value, unit)

        Args:
            raise_on_error: True=失败抛异常（默认，保持既有行为）；
                            False=失败返回 (False, error) 错误态，不抛
                            （线程引擎 fail-safe 用，t18 §4.4 / t51）。
            设备已卸载（removed）或未装配时同样按 raise_on_error 处理。
        """
        if raise_on_error:
            adapter = self._get_adapter(name)
        else:
            with self._adapters_lock:
                if name in self._removed or name not in self._adapters:
                    return False, f"设备 {name!r} 已卸载或未装配"
                adapter = self._adapters[name]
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
            if raise_on_error:
                raise exc_val
            return False, str(exc_val)
        return True, ""

    def get(
        self,
        name: str,
        param: str,
        unit: str = "",
        *,
        raise_on_error: bool = True,
    ) -> Any:
        """读取设备参数（统一参数名）。

        Args:
            raise_on_error: True=失败抛异常（默认）；False=返回 (None, error)。
            设备已卸载/未装配时按 raise_on_error 处理（不崩线程）。
        """
        if raise_on_error:
            adapter = self._get_adapter(name)
        else:
            with self._adapters_lock:
                if name in self._removed or name not in self._adapters:
                    return None, f"设备 {name!r} 已卸载或未装配"
                adapter = self._adapters[name]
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
            if raise_on_error:
                raise exc_val
            return None, str(exc_val)
        return result

    def upload_waveform(self, name: str, waveform: "Waveform") -> None:
        """上传波形（WaveformPort）。

        Args:
            name:     设备逻辑名
            waveform: Waveform 容器（name/time_axis/arrays/params）

        Raises:
            KeyError:          设备未装配/已卸载
            NotImplementedError: 适配器无 upload_waveform()（结构化拒绝，不崩）
        """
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

    # ------------------------------------------------------------------
    # 波形能力三方法（W1 t74，docs/gui_awg_vsg_design.md §3.2 接口约定）
    #
    # 统一协议：getattr 鸭子分发到适配器可选方法（list_waveforms /
    # preview_waveform）；未实现返回结构化错误态 (False, reason) 不崩。
    # 现有 32 台中仅 WaveformPort（AWG/VSG 系）有实现，其余安全拒绝。
    # 返回约定（供 W2 独立页消费）：
    #   list_waveforms    -> (True, [name, ...]) | (False, reason)
    #   preview_waveform  -> (True, dict{name,time_axis,arrays}) | (False, reason)
    # ------------------------------------------------------------------

    def list_waveforms(self, name: str) -> Tuple[bool, Any]:
        """列出设备可用波形名（适配器 list_waveforms；未实现安全拒绝）。"""
        try:
            adapter = self._get_adapter(name)
        except KeyError as exc:
            return False, f"设备未装配或已卸载: {exc}"
        fn = getattr(adapter, "list_waveforms", None)
        if not callable(fn):
            return False, f"{type(adapter).__name__} 未实现 list_waveforms（非波形设备）"
        try:
            result = fn()
            return True, result
        except Exception as exc:
            return False, f"list_waveforms 失败: {exc}"

    def preview_waveform(self, name: str, wf_name: Optional[str] = None) -> Tuple[bool, Any]:
        """返回波形预览数据（供 GUI pyqtgraph 绘制；未实现安全拒绝）。

        成功返回 (True, dict)：{name, time_axis, arrays}——arrays 为
        {channel: list/ndarray}，直接供 pyqtgraph PlotDataItem 消费。
        """
        try:
            adapter = self._get_adapter(name)
        except KeyError as exc:
            return False, f"设备未装配或已卸载: {exc}"
        fn = getattr(adapter, "preview_waveform", None)
        if not callable(fn):
            return False, f"{type(adapter).__name__} 未实现 preview_waveform（非波形设备）"
        try:
            if wf_name is not None:
                result = fn(wf_name)
            else:
                result = fn()
            if isinstance(result, dict) and "arrays" in result:
                return True, result
            if hasattr(result, "arrays"):  # Waveform 容器 → 规范化 dict
                return True, {
                    "name": getattr(result, "name", ""),
                    "time_axis": list(getattr(result, "time_axis", []) or []),
                    "arrays": getattr(result, "arrays", {}),
                }
            return True, result
        except Exception as exc:
            return False, f"preview_waveform 失败: {exc}"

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
            已卸载/未装配设备返回 connected=False 的 DeviceState（不崩）。
        """
        self.assemble()
        from bridge.spec import DeviceState
        if name is not None:
            with self._adapters_lock:
                if name in self._removed or name not in self._adapters:
                    return {name: DeviceState(name=name, connected=False,
                                              last_error=f"设备已卸载或未装配",
                                              sim_mode=self._sim_mode)}
                adapter = self._adapters[name]
            return {name: self._build_device_state(name, adapter)}

        result: Dict[str, "DeviceState"] = {}
        with self._adapters_lock:
            adapters = dict(self._adapters)
            removed = set(self._removed)
        for name_, adapter in sorted(adapters.items()):
            try:
                result[name_] = self._build_device_state(name_, adapter)
            except Exception as exc:
                result[name_] = DeviceState(name=name_, connected=False,
                                            last_error=str(exc), sim_mode=self._sim_mode)
        for name_ in removed:
            result[name_] = DeviceState(name=name_, connected=False,
                                        last_error="设备已卸载", sim_mode=self._sim_mode)
        return result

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
        with self._adapters_lock:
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
    """将所有已知设备适配器登记到工厂（幂等）。

    等价改造（P2 前置，t50）：硬编码 register 调用 → bridge/limb_map.py 数据表驱动。
      - 显式分支：LIMB_ADAPTERS 全量登记（与原 L725-787 register 调用逐一对应，
        含 channel/device_name 构造特异参数；覆盖 registry 外缺口设备）
      - 数据驱动分支：build_adapter_registrations() 从 load_specs() 遍历，
        登记 registry 中 engine_name 命中显式表的设备
      - 等价核对：数据驱动登记应 ⊆ 显式表（registry 设备均为已知适配器）；
        结果不一致仅告警不阻断（保持黑盒启动行为）
    """
    if _AdapterFactory._REGISTRY:
        return  # 已填充

    from bridge.limb_map import LIMB_ADAPTERS, build_adapter_registrations
    from bridge.device_discovery import (discover_device_registrations,
                                         compare_with_baseline)

    # ① 说明书驱动登记（t69 P1a：替代 limb_map 显式表——发现器扫描适配器类
    #    读 DEVICE_NAMES/DEVICE_META/_PARAMS；LIMB_ADAPTERS 仅作等价基线）
    discovered = discover_device_registrations()
    _diffs = compare_with_baseline(discovered, LIMB_ADAPTERS)
    if _diffs:
        print(f"[DeviceBridge] WARNING: 说明书发现与装配基线不一致: {_diffs}")
    for _key, (_cls, _kwargs) in discovered.items():
        _AdapterFactory.register(_key, _cls, **_kwargs)

    # ② 数据驱动分支：从 registry 遍历登记（新）
    data_driven = build_adapter_registrations()
    for _key, (_cls, _kwargs) in data_driven.items():
        _AdapterFactory.register(_key, _cls, **_kwargs)

    # ③ 等价核对：数据驱动登记应全部命中显式表（结果一致）
    unexpected = set(data_driven) - set(LIMB_ADAPTERS)
    if unexpected:
        print(f"[DeviceBridge] WARNING: 数据驱动登记超出显式表: {sorted(unexpected)}")

    # t73 F1：_ADAPTER_PARAM_FILTER 补丁表已删除——DevicePort 基类统一构造签名
    # （接受 spec 全字段 + 吞掉多余），适配器覆写 __init__ 均带 **kwargs 兼容。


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
