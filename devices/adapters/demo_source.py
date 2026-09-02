"""
devices/adapters/demo_source.py — DemoSource 演示信号源适配器（t117 设备从零接入实证）

这是**从零接入一台全新设备**的教学样例（docs/device_onboarding.md 配套实现）：
一台虚构的 "DemoSource" 信号源（192.168.9.99:5025, TCP socket），
参数 frequency（Hz）/ power（dBm）两个，kind=simple（Instruments 模板参数表），
frequency 与 power 均标 timing=True（时序声明驱动自动接入）。

接入链路（与现有 RF 族完全同构，见 docs/device_onboarding.md）：
  1. SetpointPort 子类 + 设备说明书单表（_PARAMS）+ 连接信息（DEVICE_META）
     + 登记名（DEVICE_NAMES）→ bridge/device_discovery.py 扫描即登记；
  2. sim/instrument_registry.json 加条目（cmd_table="demo_source"）
     → sim/scpi_devices.py demo_source_table 模拟命令协议；
  3. bridge/limb_map.py 加等价基线条目（validate_registry S5 发现==基线）；
  4. GUI 模板参数表（gui/base_device_ui.py）按 _PARAMS 自动生成两阶段提交表单；
  5. 时序接入（experiment/timing_config.py）经 timing=True 自动识别
     "DemoSource:frequency" 直接名（免 _PARAM_MAP / if-elif 手写）。

命令协议（sim/scpi_devices.py demo_source_table）：
    FREQ <Hz>   → 设定频率（state: freq_hz）
    POW <dBm>   → 设定功率（state: pow_dbm）
    *IDN?       → 身份查询

连接后端：自实现 _DemoSocketBackend（socket.create_connection + 行协议 + ack 排空），
与 rf.py 的 _RFSocketBackend 同构但独立精简——演示"新设备自带最小后端"的形态。
socket.create_connection 被 sim/wiring.py monkey-patch：sim 模式下 (ip, port) 命中
registry 路由 → 重定向到本机 ScpiTCPServer；hardware 模式原样连真机。

黑盒纪律：不修改任何现有文件；不 import 线程/GUI 模块；独立可测。
"""

from __future__ import annotations

import os
import socket
import sys
import threading
from typing import Any, Dict, Optional, Tuple, Union

# 确保项目根在 sys.path（供 bridge / sim 导入）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bridge.ports import DevicePort, DeviceStatus, SetpointPort
from devices.adapters.protocols import PROTOCOLS


# ---------------------------------------------------------------------------
# 单位/取值解析辅助
# ---------------------------------------------------------------------------

_FREQ_UNIT_FACTORS: Dict[str, float] = {
    "": 1.0,
    "HZ": 1.0,
    "KHZ": 1e3,
    "MHZ": 1e6,
    "GHZ": 1e9,
}


def _to_freq_hz(value: Union[float, int, str], unit: str = "") -> float:
    """把 (value, unit) 归一为 Hz（与 RF 族同语义）。"""
    if isinstance(value, str):
        value = value.strip()
    u = (unit or "").upper()
    if u not in _FREQ_UNIT_FACTORS:
        raise ValueError(
            f"DemoSource: 不支持的频率单位 {unit!r}（允许 Hz/kHz/MHz/GHz 或空=Hz）"
        )
    return float(value) * _FREQ_UNIT_FACTORS[u]


def _fmt_num(x: float) -> str:
    """紧凑数值格式（去无意义尾零；避免科学计数把引擎正则搞挂）。"""
    return f"{float(x):.10g}"


# ---------------------------------------------------------------------------
# _DemoSocketBackend — sim 感知 + 行协议 + ack 排空的 socket 后端
# ---------------------------------------------------------------------------

def _greeting_device(name: str) -> bool:
    """仅 sim wiring 已安装且引擎认识本设备时发 "DEVICE <name>" 首行问候。

    与 rf.py 同款：真机模式 wiring 从不安装 → 零额外字节；
    引擎无条目的设备不发问候（服务器对未知名 ERR+关连接）。
    """
    if not name:
        return False
    try:
        from sim import wiring as _mod
        w = _mod.get_wiring()
        if w is None:
            return False
        return bool(w.get_engine().has(name))
    except Exception:  # noqa: BLE001
        return False


class _DemoSocketBackend:
    """DemoSource 专用 TCP socket 后端（持久连接，单设备单地址）。

    满足 bridge.connection.ConnectionBackend Protocol 表面
    （is_open/open/close/write/read/query）。
    结构同 rf._RFSocketBackend（socket.create_connection + 行协议 + ack 排空），
    独立精简实现，避免跨模块耦合。
    """

    __slots__ = ("ip", "port", "timeout", "ack_timeout", "_device_name",
                 "_sock", "_buf", "_lock")

    def __init__(self, ip: str, port: int,
                 timeout: float = 5.0, ack_timeout: float = 0.1,
                 device_name: str = "") -> None:
        self.ip = str(ip)
        self.port = int(port)
        self.timeout = float(timeout)
        self.ack_timeout = float(ack_timeout)
        self._device_name = str(device_name)
        self._sock: Optional[socket.socket] = None
        self._buf = b""
        self._lock = threading.RLock()

    # ----- 生命周期 -----

    def is_open(self) -> bool:
        return self._sock is not None

    def open(self) -> None:
        with self._lock:
            if self.is_open():
                return
            self._sock = socket.create_connection(
                (self.ip, self.port), timeout=self.timeout
            )
            self._buf = b""
            # DEVICE 问候：sim 下让 TCP server 路由到正确引擎设备
            # （DemoSource 独占 192.168.9.99:5025，问候为通用性保留）
            if _greeting_device(self._device_name):
                self._sock.sendall(
                    f"DEVICE {self._device_name}\n".encode("ascii")
                )
                self._drain_ack()

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except Exception:  # noqa: BLE001
                    pass
                self._sock = None
                self._buf = b""

    # ----- I/O -----

    def write(self, data: str) -> None:
        """发一条写命令（自动补 \\n），随后短超时排空服务端 'OK' 应答。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"DemoSocketBackend[{self.ip}:{self.port}]: not open"
                )
            cmd = str(data).rstrip("\r\n")
            self._sock.sendall(cmd.encode("ascii") + b"\n")  # type: ignore[union-attr]
            self._drain_ack()

    def query(self, cmd: str, timeout: Optional[float] = None) -> str:
        """发一条查询命令，返回第一个非 'OK' 应答行。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"DemoSocketBackend[{self.ip}:{self.port}]: not open"
                )
            self._sock.sendall(  # type: ignore[union-attr]
                str(cmd).rstrip("\r\n").encode("ascii") + b"\n"
            )
            t = self.timeout if timeout is None else float(timeout)
            while True:
                line = self._readline(t)
                if line is None:
                    return ""
                if line.strip().upper() == "OK":
                    continue
                return line

    def read(self, size: int = -1, timeout: Optional[float] = None) -> str:
        """读一行。超时返空串。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"DemoSocketBackend[{self.ip}:{self.port}]: not open"
                )
            line = self._readline(self.timeout if timeout is None else float(timeout))
            return line if line is not None else ""

    # ----- 内部 -----

    def drain_once(self) -> None:
        """读一条响应或超时返回（用于清残留响应）。"""
        try:
            self._readline(self.ack_timeout)
        except Exception:  # noqa: BLE001
            pass

    def _drain_ack(self) -> None:
        """短超时读直到无数据；异常即 no-op（真机无 ack 时安全吞掉）。"""
        try:
            while True:
                line = self._readline(self.ack_timeout)
                if line is None:
                    return
        except Exception:  # noqa: BLE001
            pass

    def _readline(self, timeout: float) -> Optional[str]:
        assert self._sock is not None
        self._sock.settimeout(timeout)
        try:
            while True:
                idx = self._buf.find(b"\n")
                if idx >= 0:
                    line = self._buf[:idx]
                    self._buf = self._buf[idx + 1:]
                    return line.replace(b"\r", b"").decode("utf-8", errors="replace")
                chunk = self._sock.recv(4096)
                if not chunk:
                    raise ConnectionError(
                        f"DemoSocketBackend[{self.ip}:{self.port}]: peer closed"
                    )
                self._buf += chunk
        except socket.timeout:
            return None
        finally:
            try:
                self._sock.settimeout(self.timeout)
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
# DemoSourceAdapter — SetpointPort 适配器
# ---------------------------------------------------------------------------

class DemoSourceAdapter(SetpointPort):
    """DemoSource 信号源适配器（t117 从零接入实证）。

    设备名：DemoSource；地址：192.168.9.99:5025（registry 一致）。
    参数：frequency（Hz）、power（dBm），均为 timing=True。
    kind=simple → 统一路由进 Instruments 页模板参数表（device_page="instruments"）。

    与 RF 族一致：
      - 地址经 registry（instrument_registry.json）兜底，构造参数可覆盖；
      - set() 自动开连接；get() 读本地缓存（引擎未建模回读路径时通用做法）；
      - socket.create_connection 走 sim wiring 重定向（sim）或真机直连（hardware）。
    """

    DEVICE_NAME: str = "DemoSource"
    DEFAULT_IP: str = "192.168.9.99"
    DEFAULT_PORT: int = 5025

    # t67 P0b-2 设备说明书单表：规范名 → {别名/类型/单位/可时序}
    # 派生（bridge/ports.py DevicePort）：_declared_param_names/_supported_params/
    # _resolve_param/_timing_params/_param_meta；GUI 模板表/时序接入全部读这张表。
    _PARAMS: Dict[str, dict] = {
        "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
        "power":     dict(aliases=("pow",),  type="float", unit="dBm", timing=True),
    }
    # 设备说明书连接信息（t116 统一路由读 kind；connection 供 sim 路由/地址）
    DEVICE_META: Dict[str, Any] = dict(
        name="DemoSource",
        kind="simple",
        connection=dict(driver="socket", ip="192.168.9.99", port=5025, channel=None),
    )
    # 登记名（发现器解析顺序：DEVICE_NAMES → DEVICE_META.name → DEVICE_NAME）
    # 多台设备复用一类时在此元组加登记名即可（如 ("DemoSource", "DemoSource2")）。
    DEVICE_NAMES: Tuple[str, ...] = ("DemoSource",)
    # t118 S1：协议声明（单一事实源）——DemoSource registry cmd_table=demo_source
    CMD_TABLE: str = "demo_source"
    COMMAND_PATTERNS: Any = PROTOCOLS["demo_source"]

    def __init__(
        self,
        ip: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 5.0,
        **kwargs: Any,
    ) -> None:
        reg_ip, reg_port = self._lookup_registry_address()
        self._ip: str = str(ip or reg_ip or self.DEFAULT_IP)
        self._port: int = int(port if port is not None
                              else (reg_port or self.DEFAULT_PORT))
        self._timeout = float(timeout)
        self._backend: Optional[_DemoSocketBackend] = None
        self._params: Dict[str, float] = {}
        self._last_error: str = ""

    # ----- Port 身份 -----

    @property
    def device_name(self) -> str:
        return self.DEVICE_NAME

    @property
    def name(self) -> str:
        return self.DEVICE_NAME

    @property
    def address(self) -> Tuple[str, int]:
        return (self._ip, self._port)

    # ----- 生命周期（SetpointPort ABC） -----

    def open(self) -> None:
        """建立/复用持久连接。幂等。"""
        self._last_error = ""
        try:
            if self._backend is None or not self._backend.is_open():
                self._backend = _DemoSocketBackend(
                    self._ip, self._port, timeout=self._timeout,
                    device_name=self.DEVICE_NAME,
                )
                self._backend.open()
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise
        DevicePort.register_instance(self)

    def close(self) -> None:
        """关闭连接。幂等。"""
        if self._backend is not None:
            self._backend.close()
            self._backend = None

    def status(self) -> DeviceStatus:
        connected = bool(self._backend is not None and self._backend.is_open())
        return DeviceStatus(
            connected=connected,
            last_error=self._last_error,
            extra={
                "ip": self._ip,
                "port": self._port,
                "params": dict(self._params),
            },
        )

    # ----- SetpointPort ABC：set / get -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数值（自动开连接）。

        Args:
            param: 统一参数名（"frequency"/"freq"、"power"/"pow"）
            value: 参数值。frequency 规范单位 Hz；power 规范单位 dBm
            unit:  附加单位提示（frequency: Hz/kHz/MHz/GHz；power: 空/dBm）
        """
        key = self._resolve_param(param)
        self.open()
        try:
            if key == "frequency":
                hz = _to_freq_hz(value, unit)
                cmd = f"FREQ {_fmt_num(hz)}Hz"
                self._write(cmd)
                self._params["frequency"] = hz
            elif key == "power":
                dbm = float(value)
                cmd = f"POW {_fmt_num(dbm)}dBm"
                self._write(cmd)
                self._params["power"] = dbm
            else:
                raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取参数当前值（本地缓存；规范单位返回）。

        frequency → Hz；power → dBm。
        （DemoSource 未建模回读路径，与 RF 族一致退回本地缓存。）
        """
        key = self._resolve_param(param)
        if key == "frequency":
            return self._params.get("frequency", 0.0)
        if key == "power":
            return self._params.get("power", 0.0)
        raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")

    def __repr__(self) -> str:
        return (f"{type(self).__name__}(device_name={self.DEVICE_NAME!r}, "
                f"ip={self._ip!r}, port={self._port})")

    # ----- 内部 -----

    def _resolve_param(self, param: str) -> str:
        """参数名解析（t67：声明入 _PARAMS 单表，派生走 DevicePort 基类）。

        本实例包装保留族级行为契约（与 RF 族一致）：
          1. 入参容错：strip().lower() 归一后再解析（"FREQ"/" Pow " 仍接受）；
          2. 拒绝契约：解析不出 raise ValueError（对外契约是抛错）。
        """
        key = super()._resolve_param(str(param).strip().lower())
        if key is None:
            raise ValueError(
                f"{self.DEVICE_NAME}: 不支持的参数 {param!r}；"
                f"支持：{list(self._declared_param_names())}"
            )
        return key

    def _write(self, cmd: str) -> None:
        backend = self._backend
        if backend is None or not backend.is_open():
            raise ConnectionError(f"{self.DEVICE_NAME}: 设备未连接")
        backend.drain_once()      # 清残留
        backend.write(cmd)
        backend.drain_once()      # 消费本次响应的第一个 OK

    def _lookup_registry_address(self) -> Tuple[Optional[str], Optional[int]]:
        """从 sim/instrument_registry.json 读地址兜底（与 RF 族一致）。"""
        try:
            import json
            reg_path = os.path.join(_ROOT, "sim", "instrument_registry.json")
            with open(reg_path, "r", encoding="utf-8") as f:
                registry = json.load(f)
            info = registry.get("instruments", {}).get(self.DEVICE_NAME, {})
            if not isinstance(info, dict):
                return None, None
            ip = info.get("ip")
            port = info.get("port")
            if ip and port and str(ip).upper() != "TBD":
                return str(ip), int(port)
        except Exception:  # noqa: BLE001
            pass
        return None, None
