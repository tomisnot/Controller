"""
bridge/connection.py — ConnectionManager 连接复用骨架

解决盘点发现的核心问题（device_inventory.md 附录 C2）：
  "EOM/RF/电极：每次配置都新建 socket 连接并立即关闭，效率低且易超时"

ConnectionManager 是连接生命周期管理器：
- 连接池：设备名 → 持久连接（visa/socket/serial）
- 自动复用：get() 返回已有连接，避免反复创建/销毁
- 隔离异常：单设备连接失败不影响其他设备
- sim-mode 透明：读 instrument_registry 的 driver 字段，走 sim 路由

使用方式：
    from ctrl.bridge.connection import ConnectionManager, get_manager

    mgr = get_manager()
    mgr.register("BlueEOM", driver="socket", ip="192.168.1.19", port=5025)
    conn = mgr.get("BlueEOM")       # 复用已有连接
    conn.write("SOUR:FREQ 1420 MHz")
    # ...
    mgr.close("BlueEOM")            # 显式关闭单设备
    mgr.close_all()                 # 退出时全部关闭

参考文献：
    docs/device_layer_design.md §2, §4
    docs/device_inventory.md 附录 C2（临时 socket 泛滥）
    ctrl/sim/wiring.py（sim-mode 路由）
"""

from __future__ import annotations

import atexit
import json
import os
import socket
import sys
import threading
from typing import Any, Dict, Optional, Protocol, Tuple, TYPE_CHECKING

# sim-mode 透明路由
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

if TYPE_CHECKING:
    from ctrl.bridge.ports import DevicePort

# ---------------------------------------------------------------------------
# 连接后端接口（Protocol，不导入 ports 以避免循环依赖）
# ---------------------------------------------------------------------------

class ConnectionBackend(Protocol):
    """连接后端协议。适配器通过它获得/创建底层连接对象。"""
    def is_open(self) -> bool: ...
    def open(self) -> None: ...
    def close(self) -> None: ...
    def write(self, data: str) -> None: ...
    def read(self, size: int = -1, timeout: Optional[float] = None) -> str: ...
    def query(self, cmd: str, timeout: float = 2.0) -> str: ...


# ---------------------------------------------------------------------------
# 后端实现（支持 visa / socket / serial）
# ---------------------------------------------------------------------------

class VisaBackend:
    """VISA 连接后端（pyvisa / stubs_pyvisa）。"""
    __slots__ = ("address", "_resource")

    def __init__(self, address: str, read_termination: str = "\\n") -> None:
        self.address = address
        self._resource: Optional[Any] = None  # pyvisa resource

    def is_open(self) -> bool:
        if self._resource is None:
            return False
        # t52 fix: StubInstrument (stubs_pyvisa) has no .session attribute.
        # Real pyvisa resources expose .session; stubs expose .closed.
        # Strategy: if .session exists, use it; otherwise treat as open
        # unless .closed is True (stub was explicitly closed).
        if hasattr(self._resource, "session"):
            try:
                return bool(self._resource.session)
            except Exception:
                return False
        # StubInstrument path: open unless explicitly closed
        return not getattr(self._resource, "closed", False)

    def open(self) -> None:
        if self.is_open():
            return
        try:
            import visa  # real pyvisa
            rm = visa.ResourceManager()
        except ImportError:
            from ctrl.sim.stubs_pyvisa import StubInstrument, StubResourceManager
            rm = StubResourceManager()
        self._resource = rm.open_resource(self.address)
        if hasattr(self._resource, "read_termination"):
            self._resource.read_termination = "\n"

    def close(self) -> None:
        if self._resource is not None:
            try:
                self._resource.close()
            except Exception:
                pass
            self._resource = None

    def write(self, data: str) -> None:
        if not self.is_open():
            raise ConnectionError(f"VisaBackend[{self.address}]: not open")
        self._resource.write(data)

    def read(self, size: int = -1, timeout: Optional[float] = None) -> str:
        if not self.is_open():
            raise ConnectionError(f"VisaBackend[{self.address}]: not open")
        if timeout is not None and hasattr(self._resource, "timeout"):
            old = self._resource.timeout
            self._resource.timeout = timeout * 1000
            try:
                return self._resource.read()
            finally:
                self._resource.timeout = old
        return self._resource.read()

    def query(self, cmd: str, timeout: float = 2.0) -> str:
        if not self.is_open():
            raise ConnectionError(f"VisaBackend[{self.address}]: not open")
        if hasattr(self._resource, "timeout"):
            old = self._resource.timeout
            self._resource.timeout = timeout * 1000
            try:
                return self._resource.query(cmd)
            finally:
                self._resource.timeout = old
        return self._resource.query(cmd)


class SocketBackend:
    """TCP socket 连接后端（raw socket / stubs_scpi）。"""
    __slots__ = ("ip", "port", "_sock", "_lock")

    def __init__(self, ip: str, port: int) -> None:
        self.ip = ip
        self.port = port
        self._sock: Optional[socket.socket] = None
        self._lock = threading.RLock()  # t83 R3：RLock（重连时 close/open 同线程重入安全）

    def is_open(self) -> bool:
        if self._sock is None:
            return False
        try:
            return not self._sock._closed  # type: ignore[attr-defined]
        except Exception:
            return False

    def open(self) -> None:
        with self._lock:
            if self.is_open():
                return
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.settimeout(5.0)
            self._sock.connect((self.ip, self.port))

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    self._sock.close()
                except Exception:
                    pass
                self._sock = None

    def write(self, data: str) -> None:
        """发数据；连接失效 → 自动重连一次并重试（t83 R3，10053 根治通用后端）。"""
        with self._lock:
            from ctrl.devices.adapters._conn_retry import run_with_reconnect
            run_with_reconnect(self, self._write_once, data,
                               log_tag=f"[SocketBackend:{self.ip}:{self.port}]")

    def _write_once(self, data: str) -> None:
        if not self.is_open():
            raise ConnectionError(f"SocketBackend[{self.ip}:{self.port}]: not open")
        if isinstance(data, str):
            data = data.encode("ascii")
        self._sock.sendall(data)  # type: ignore[union-attr]

    def read(self, size: int = -1, timeout: Optional[float] = None) -> str:
        # 阻塞读，size=-1 时读至 socket timeout
        with self._lock:
            if not self.is_open():
                raise ConnectionError(f"SocketBackend[{self.ip}:{self.port}]: not open")
            if timeout is not None:
                self._sock.settimeout(timeout)  # type: ignore[union-attr]
            try:
                if size < 0:
                    # 读至超时
                    chunks: list[bytes] = []
                    while True:
                        try:
                            chunk = self._sock.recv(4096)  # type: ignore[union-attr]
                            if not chunk:
                                break
                            chunks.append(chunk)
                        except socket.timeout:
                            break
                    return b"".join(chunks).decode("ascii")
                else:
                    data = self._sock.recv(size)  # type: ignore[union-attr]
                    return data.decode("ascii")
            finally:
                self._sock.settimeout(None)  # type: ignore[union-attr]

    def query(self, cmd: str, timeout: float = 2.0) -> str:
        """发送查询并读应答；连接失效（含 read 阶段）→ 自动重连一次重试（t83b）。"""
        with self._lock:
            from ctrl.devices.adapters._conn_retry import run_with_reconnect
            return run_with_reconnect(self, self._query_once, cmd, timeout,
                                      log_tag=f"[SocketBackend:{self.ip}:{self.port}]")

    def _query_once(self, cmd: str, timeout: float = 2.0) -> str:
        self.write(cmd)
        return self.read(timeout=timeout)


class SerialBackend:
    """串口连接后端（pyserial / stubs_pyserial）。"""
    __slots__ = ("port", "baudrate", "timeout", "_ser")

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 2.0) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self._ser: Optional[Any] = None  # serial.Serial

    def is_open(self) -> bool:
        if self._ser is None:
            return False
        try:
            return self._ser.is_open  # type: ignore[union-attr]
        except Exception:
            return False

    def open(self) -> None:
        if self.is_open():
            return
        try:
            import serial
        except ImportError:
            from ctrl.sim.stubs_pyserial import DummySerial
            self._ser = DummySerial(port=self.port, baudrate=self.baudrate, timeout=self.timeout)
            return
        self._ser = serial.Serial(self.port, self.baudrate, timeout=self.timeout)

    def close(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None

    def write(self, data: str) -> None:
        if not self.is_open():
            raise ConnectionError(f"SerialBackend[{self.port}]: not open")
        self._ser.write(bytearray(data, "ascii"))  # type: ignore[union-attr]

    def read(self, size: int = -1, timeout: Optional[float] = None) -> str:
        if not self.is_open():
            raise ConnectionError(f"SerialBackend[{self.port}]: not open")
        if timeout is not None:
            old = self._ser.timeout  # type: ignore[union-attr]
            self._ser.timeout = timeout  # type: ignore[union-attr]
            try:
                data = self._ser.read(size if size > 0 else 1)
            finally:
                self._ser.timeout = old  # type: ignore[union-attr]
        else:
            data = self._ser.read(size if size > 0 else 1)  # type: ignore[union-attr]
        return bytes(data).decode("ascii", errors="replace")

    def query(self, cmd: str, timeout: float = 2.0) -> str:
        self.write(cmd + "\n")
        return self.read(timeout=timeout)


# ---------------------------------------------------------------------------
# ConnectionManager — 连接复用核心
# ---------------------------------------------------------------------------

class ConnectionManager:
    """设备连接生命周期管理器（连接池）。

    解决 device_inventory.md 附录 C2 问题：
    - EOM/RF/电极每次 config 都新建 socket → 连接复用
    - sim-mode 透明路由（读 instrument_registry 的 driver 字段）

    设计原则：
    - 设备名唯一：同一设备名映射唯一持久连接
    - 线程安全：所有公共方法 GIL 保护
    - 异常隔离：单设备故障不影响连接池其余设备
    - 退出清理：atexit 自动 close_all()
    - 幂等：open/close/get 均可重复调用无副作用
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # device_name → ConnectionEntry
        self._entries: Dict[str, "_ConnectionEntry"] = {}
        self._registry_path: Optional[str] = None
        self._registry: Dict[str, Any] = {}

    # ------------------------------------------------------------------
    # 注册表
    # ------------------------------------------------------------------

    def load_registry(self, registry_path: str) -> None:
        """从 instrument_registry.json 加载设备元数据。

        sim-mode 下 registry 中的 driver 字段决定后端类型。
        """
        with self._lock:
            self._registry_path = registry_path
            with open(registry_path, "r", encoding="utf-8") as f:
                self._registry = json.load(f)

    def _resolve_backend(
        self, name: str
    ) -> Tuple[str, Dict[str, Any]]:
        """从设备说明书（DeviceSpec，t118）解析 backend 类型和配置。

        t63: 未知驱动**不再静默兜底为 socket**——此前 FreezingPulse
        (driver="Serial", COM5) 会落进默认分支被错路由成 socket 设备。
        已知驱动显式映射；未知驱动 raise，让错误在解析期暴露。

        t118：legacy load_registry 的 JSON 优先（无调用方后移除）；未加载时
        回退 load_specs()（说明书派生的 DeviceSpec——driver/ip/port 同语义）。
        """
        # 优先从已加载 registry 查（legacy 兼容；新代码不 load_registry）
        info = {}
        if self._registry:
            instruments = self._registry.get("instruments", {})
            info = instruments.get(name, {})
        driver = str(info.get("driver", ""))
        if not driver:
            # t118：说明书单一事实源 —— spec.driver/ip/port/serial_port
            try:
                from ctrl.bridge.spec import get_spec
                spec = get_spec(name)
            except Exception:  # noqa: BLE001
                spec = None
            if spec is not None:
                driver = spec.driver
                info = {
                    "driver": driver,
                    "address": spec.address,
                    "ip": spec.ip,
                    "port": spec.port,
                    "serial_port": spec.serial_port,
                    "baudrate": spec.baudrate,
                }

        if driver == "pyvisa":
            return "visa", {"address": info.get("address", "")}
        if driver == "socket":
            return "socket", {"ip": info.get("ip", ""), "port": info.get("port", 5025)}
        if driver in ("Serial", "DummySerial") or name in ("Arduino", "synchroArduino"):
            # FreezingPulse 用 serial_port 字段；Arduino 旧条目用 port=COMx
            port = info.get("serial_port") or info.get("port", "COM3")
            return "serial", {"port": port, "baudrate": info.get("baudrate", 115200)}
        if driver == "PulseStreamer":
            # JSON-RPC 走 TCP（8050）——socket 后端语义正确，显式声明而非兜底
            return "socket", {"ip": info.get("ip", ""), "port": info.get("port", 8050)}
        raise ConnectionError(
            f"[ConnectionManager] cannot resolve backend for device {name!r} "
            f"(driver={driver!r}, no registry info loaded) — refusing to guess; "
            f"register() it explicitly or load_registry() first"
        )

    # ------------------------------------------------------------------
    # 设备注册（手动注册，优先于 registry 加载）
    # ------------------------------------------------------------------

    def register(
        self,
        name: str,
        backend_type: str,
        config: Optional[Dict[str, Any]] = None,
        auto_open: bool = False,
    ) -> None:
        """注册一个设备的连接配置。

        Args:
            name:          设备逻辑名（与 instrument_registry.json 一致）
            backend_type:  "visa" | "socket" | "serial"
            config:        后端配置（见各 Backend.__init__ 参数）
            auto_open:     是否在 register 时自动 open（默认 False，按需开连接）
        """
        if config is None:
            config = {}
        with self._lock:
            if name in self._entries:
                # 幂等：已有则更新配置
                entry = self._entries[name]
                entry.backend_type = backend_type
                entry.config = config
                return
            entry = _ConnectionEntry(name=name, backend_type=backend_type, config=config)
            self._entries[name] = entry
            if auto_open:
                entry.open()

    def unregister(self, name: str) -> None:
        """注销设备，关闭并移除连接记录。幂等。"""
        with self._lock:
            entry = self._entries.pop(name, None)
            if entry is not None:
                entry.close()

    # ------------------------------------------------------------------
    # 连接获取（核心 API）
    # ------------------------------------------------------------------

    def get(self, name: str) -> "_ConnectionEntry":
        """获取设备的持久连接。

        若尚未建立连接 → 按 backend_type 创建 + open。
        若已连接 → 直接返回（复用已有连接）。

        Returns:
            _ConnectionEntry：包含 backend 对象和元数据
        Raises:
            KeyError: 设备未注册
            ConnectionError: 后端 open 失败
        """
        with self._lock:
            if name not in self._entries:
                # 尝试从 registry 推断
                backend_type, config = self._resolve_backend(name)
                self.register(name, backend_type, config, auto_open=False)

            entry = self._entries[name]
            entry.open()  # 幂等：已 open 则 no-op
            return entry

    def is_open(self, name: str) -> bool:
        """查询设备连接是否已建立。"""
        with self._lock:
            entry = self._entries.get(name)
            if entry is None:
                return False
            return entry.is_open()

    def backend(self, name: str) -> Optional[ConnectionBackend]:
        """获取设备的后端对象（供适配器内部使用）。"""
        entry = self.get(name)
        return entry.backend

    # ------------------------------------------------------------------
    # 连接生命周期管理
    # ------------------------------------------------------------------

    def open(self, name: str) -> None:
        """显式打开设备连接（幂等）。"""
        entry = self.get(name)
        entry.open()

    def close(self, name: str) -> None:
        """关闭设备连接（幂等）。"""
        with self._lock:
            entry = self._entries.get(name)
            if entry is not None:
                entry.close()

    def close_all(self) -> None:
        """关闭所有设备连接（进程退出时调用）。"""
        with self._lock:
            for entry in list(self._entries.values()):
                try:
                    entry.close()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # 批量操作
    # ------------------------------------------------------------------

    def open_all(self) -> Dict[str, bool]:
        """打开所有已注册设备的连接。

        Returns:
            {device_name: success}
            异常隔离：单设备失败不影响其他设备。
        """
        with self._lock:
            names = list(self._entries.keys())
        results: Dict[str, bool] = {}
        for name in names:
            try:
                self.open(name)
                results[name] = True
            except Exception as e:
                results[name] = False
        return results

    def status_all(self) -> Dict[str, Dict[str, Any]]:
        """返回所有设备的连接状态快照（供 GUI 总览）。"""
        with self._lock:
            names = list(self._entries.keys())
        result = {}
        for name in names:
            with self._lock:
                entry = self._entries.get(name)
                if entry is None:
                    continue
            result[name] = {
                "backend_type": entry.backend_type,
                "config": entry.config,
                "is_open": entry.is_open(),
                "last_error": entry.last_error,
            }
        return result


# ---------------------------------------------------------------------------
# _ConnectionEntry — 内部持有者
# ---------------------------------------------------------------------------

class _ConnectionEntry:
    """设备连接的内部持有者。

    封装后端对象的创建/打开/关闭/异常追踪。
    适配器通过 ConnectionManager.get() 获得此对象。
    """
    __slots__ = ("name", "backend_type", "config", "backend", "last_error", "_lock")

    def __init__(self, name: str, backend_type: str, config: Dict[str, Any]) -> None:
        self.name = name
        self.backend_type = backend_type
        self.config: Dict[str, Any] = dict(config)
        self.backend: Optional[ConnectionBackend] = None
        self.last_error: str = ""
        self._lock = threading.RLock()

    def is_open(self) -> bool:
        if self.backend is None:
            return False
        return self.backend.is_open()

    def _create_backend(self) -> ConnectionBackend:
        """按 backend_type 工厂方法创建后端。"""
        if self.backend_type == "visa":
            addr = self.config.get("address", "")
            return VisaBackend(addr)
        elif self.backend_type == "socket":
            ip = self.config.get("ip", "")
            port = self.config.get("port", 5025)
            return SocketBackend(ip, port)
        elif self.backend_type == "serial":
            port = self.config.get("port", "COM3")
            baud = self.config.get("baudrate", 115200)
            return SerialBackend(port, baud)
        else:
            raise ValueError(f"Unknown backend_type: {self.backend_type!r}")

    def open(self) -> None:
        """建立/复用连接（幂等）。"""
        with self._lock:
            if self.backend is not None and self.backend.is_open():
                return
            self.backend = self._create_backend()
            try:
                self.backend.open()
                self.last_error = ""
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                raise ConnectionError(f"[{self.name}] open failed: {self.last_error}") from exc

    def close(self) -> None:
        """关闭连接（幂等）。"""
        with self._lock:
            if self.backend is not None:
                try:
                    self.backend.close()
                except Exception:
                    pass
                self.backend = None

    def write(self, data: str) -> None:
        if not self.is_open():
            raise ConnectionError(f"[{self.name}] not open")
        self.backend.write(data)  # type: ignore[union-attr]

    def read(self, size: int = -1, timeout: Optional[float] = None) -> str:
        if not self.is_open():
            raise ConnectionError(f"[{self.name}] not open")
        return self.backend.read(size, timeout)  # type: ignore[union-attr]

    def query(self, cmd: str, timeout: float = 2.0) -> str:
        if not self.is_open():
            raise ConnectionError(f"[{self.name}] not open")
        return self.backend.query(cmd, timeout)  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# 模块级单例
# ---------------------------------------------------------------------------

_manager: Optional[ConnectionManager] = None
_manager_lock = threading.Lock()


def get_manager() -> ConnectionManager:
    """获取全局 ConnectionManager 单例（进程内唯一）。"""
    global _manager
    if _manager is None:
        with _manager_lock:
            if _manager is None:
                _manager = ConnectionManager()
                atexit.register(_manager.close_all)
    return _manager


def reset_manager() -> None:
    """重置单例（仅测试用）。"""
    global _manager
    with _manager_lock:
        if _manager is not None:
            _manager.close_all()
        _manager = None
