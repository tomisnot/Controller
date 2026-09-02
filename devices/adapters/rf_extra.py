"""
devices/adapters/rf_extra.py — RF 射频家族适配器后批（C4e2）

SetpointPort 子类 ×7：
- OPAdapter          — Optical Pumping 射频 C2 通道（192.168.1.31:5025）
- PushOPAdapter      — Push OP 射频 C1 通道（192.168.1.31:5025）
- RB1Adapter         — Rydberg Barrier 1（192.168.1.23:5025, C1, siglent_sdg_md）
- RB2Adapter         — Rydberg Barrier 2（192.168.1.24:5025, C2, siglent_sdg）
- RB3Adapter         — Rydberg Barrier 3（192.168.1.24:5025, C1, siglent_sdg）
- AddressingAdapter  — Addressing RF（192.168.1.24:5025, C1）
- AddressingXYAdapter— Addressing 电脑（192.168.1.7:5025, XADJUST/YADJUST）

统一参数名映射（docs/bridge_param_names.md §3.4）：
    frequency（别名 freq）  SI=Hz → `C{n}:BSWV FRQ,{hz}Hz`
    power                   SI=Vpp → `C{n}:OUTPut LOAD,50` + `C{n}:BSWV AMP,{vpp}Vpp`
    modulation（仅 RB1）    ON/OFF → MDWV FSK / HFRQ / FSK_SRC,EXT / STATE,ON
    offset_x（AddressingXY） → `XADJUST,{val*1e-6}`
    offset_y（AddressingXY） → `YADJUST,{val*1e-6}`

设备命令格式（grep ThreadRunExperiment16_Le_withelectrode.py 只读确认）：
    configOPfre2       L1206:  'C2:BSWV FRQ,{fre*1e6}Hz'
    configOPamp2       L1283:  'C2:BSWV AMP,{amp/1000}Vpp'
    configPushOPfre1   L1309:  'C1:BSWV FRQ,{fre*1e6}Hz'
    configPushOPamp1   L1337:  'C1:BSWV AMP,{amp/1000}Vpp'
    configRB1fre       L1364:  'C1:BSWV FRQ,{fre*1e6}Hz'
    configRB1amp       L1456:  'C1:BSWV AMP,{amp/1000}Vpp'
    configRB1FSK_fre1  L1391:  'C1:BSWV FRQ,{fre*1e6}Hz' + 'C1:MDWV FSK' + ...
    configRB2fre       L1482:  'C2:BSWV FRQ,{fre*1e6}Hz'
    configRB2amp       L1510:  'C2:BSWV AMP,{amp/1000}Vpp'
    configRB3fre       L1535:  'C2:BSWV FRQ,{fre*1e6}Hz'
    configRB3amp       L1563:  'C2:BSWV AMP,{amp/1000}Vpp'
    configAddressingfre  L1588: 'C1:BSWV FRQ,{fre*1e6}Hz'
    configAddressingamp  L1616: 'C1:BSWV AMP,{amp/1000}Vpp'
    set_trap_x_offset  L1231:  'XADJUST,{val*1e-6}'
    set_trap_y_offset  L1256:  'YADJUST,{val*1e-6}'

连接策略（同 eom.py _EOMSocketBackend）：
- 所有 socket 通信经 bridge.connection.ConnectionManager 持久连接池复用
- 底层用 _EOMSocketBackend（通过 socket.create_connection() 建连，
  sim/wiring.py 对该函数 monkey-patch → sim 下自动重定向到 ScpiTCPServer）
- 行协议 + ack 排空：sim ScpiTCPServer 每条写命令回 "OK\\n"

黑盒纪律：不修改任何现有文件；不 import 线程/GUI 模块；独立可测。
"""

from __future__ import annotations

import json
import os
import re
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
from bridge.connection import get_manager
from devices.adapters.protocols import PROTOCOLS
# t82 R2：socket 后端连接失效自动重连+单次重试
from devices.adapters._conn_retry import run_with_reconnect


# ---------------------------------------------------------------------------
# _EOMSocketBackend 重用（同 eom.py 的 sim 感知 + 行协议 + ack 排空后端）
# ---------------------------------------------------------------------------

# t70：sim 感知——仅当 sim wiring 已安装且引擎认识本设备时才发
# "DEVICE <name>" 首行问候（同 awg/vsg 的惰性导入模式）。
# 真机模式 wiring 从不安装 → 零额外字节；未登记 registry 的设备（如 PushOP，
# 引擎无条目）不发问候，维持 default_device 旧路径（服务器对未知名会
# ERR+关连接，问候它们反而致命）。
def _greeting_device(name: str) -> bool:
    """sim 在位且引擎认识该设备 → True（才允许发 DEVICE 问候）。"""
    if not name:
        return False
    try:
        from sim import wiring as _mod
        w = _mod.get_wiring()
        if w is None:
            return False
        return bool(w.get_engine().has(name))
    except Exception:
        return False


class _RFBackend:
    """RF 适配器专用 TCP socket 后端（持久连接，同 _EOMSocketBackend 模式）。

    满足 bridge.connection.ConnectionBackend Protocol 表面
    （is_open/open/close/write/read/query）。

    t70：sim 下建连后发首行 "DEVICE <device_name>" 问候——同 IP 双通道设备
    （RB2/RB3 等）共享同一 ScpiTCPServer，靠问候把本连接绑定到各自引擎设备，
    消除 default_device 覆盖错位（rf.py._RFSocketBackend 同款协议）。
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
            # t70：DEVICE 首行问候（仅 sim 在位且引擎认识本设备——真机零影响）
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
                except Exception:
                    pass
                self._sock = None
                self._buf = b""

    # ----- I/O -----

    def write(self, data: str) -> None:
        """t82 R2：连接失效（10053/10054/peer closed）→ 重连一次+重试一次。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"RFBackend[{self.ip}:{self.port}]: not open"
                )
            run_with_reconnect(self, self._write_once, data,
                               log_tag=f" RFextra[{self.ip}:{self.port}]")

    def _write_once(self, data: str) -> None:
        cmd = str(data).rstrip("\r\n")
        self._sock.sendall(cmd.encode("ascii") + b"\n")
        self._drain_ack()

    def query(self, cmd: str, timeout: Optional[float] = None) -> str:
        """t82 R2：连接失效自动重连一次+重试一次（同 write）。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"RFBackend[{self.ip}:{self.port}]: not open"
                )
            return run_with_reconnect(self, self._query_once, cmd, timeout,
                                      log_tag=f" RFextra[{self.ip}:{self.port}]")

    def _query_once(self, cmd: str, timeout: Optional[float] = None) -> str:
        self._sock.sendall(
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
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"RFBackend[{self.ip}:{self.port}]: not open"
                )
            line = self._readline(self.timeout if timeout is None else float(timeout))
            return line if line is not None else ""

    # ----- 内部 -----

    def _drain_ack(self) -> None:
        while True:
            line = self._readline(self.ack_timeout)
            if line is None:
                return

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
                        f"RFBackend[{self.ip}:{self.port}]: peer closed"
                    )
                self._buf += chunk
        except socket.timeout:
            return None
        finally:
            try:
                self._sock.settimeout(self.timeout)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 数值/单位解析辅助
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(r"^([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*([A-Za-z]*)$")


def _fmt_num(x: float) -> str:
    """紧凑数值格式（去无意义尾零）。

    原始版本（t42/t51前）：f"{float(x):.10g}"
    - 整数（100000000.0）→ "100000000"（无 .0 后缀）
    - 科学计数（1e8）→ "1e+08"
    - 小数（2.718e8）→ "2.718e+08"
    """
    return f"{float(x):.10g}"


def _fmt_int(x: float) -> str:
    """整数格式：去掉 .0 后缀，用于 BSWV FRQ/AMP 整数字段。

    100e6 → "100000000"（非 "100000000.0"）
    3.0   → "3"
    3.5   → "3.5"
    """
    v = float(x)
    if v == int(v):
        return str(int(v))
    return f"{v}"


def _fmt_float(x: float) -> str:
    """紧凑小数格式（固定小数，去尾零），用于 XADJUST/YADJUST。

    0.0001   → "0.0001"
    0.00005  → "0.00005"
    0.000001 → "0.000001"
    0.1      → "0.1"
    1.0      → "1"
    10.0     → "10"
    """
    s = f"{float(x):.10f}"   # 固定10位小数
    s = s.rstrip('0').rstrip('.')  # 去除尾零和多余的点
    return s


def _to_on_off(value: Union[str, int, bool]) -> str:
    """ON/OFF/1/0/True/False → 'ON'/'OFF'。"""
    if isinstance(value, bool):
        return "ON" if value else "OFF"
    if isinstance(value, (int, float)):
        return "ON" if value else "OFF"
    s = str(value).strip().upper()
    if s in ("ON", "1", "TRUE", "YES"):
        return "ON"
    if s in ("OFF", "0", "FALSE", "NO"):
        return "OFF"
    raise ValueError(f"RF adapter: modulation 值 {value!r} 无法解析为 ON/OFF")


# ---------------------------------------------------------------------------
# _RFAdapterBase — SetpointPort 公共实现（Siglent SDG BSWV 协议族）
# ---------------------------------------------------------------------------

# t67 P0b-2：模块级 _PARAM_ALIASES 别名表已并入 _PARAMS 单表 aliases 字段
# （docs/param_spec_sheet.md：无独立别名表可漂移）


class _RFAdapterBase(SetpointPort):
    """Siglent SDG 族 RF 适配器基类（BSWV freq/amp + 持久连接复用）。

    子类只需声明 DEVICE_NAME / DEFAULT_IP / DEFAULT_PORT / CHANNEL
    （+ 可选扩展参数）。
    """

    DEVICE_NAME: str = ""
    DEFAULT_IP: str = ""
    DEFAULT_PORT: int = 5025
    CHANNEL: str = "C1"
    # t67 P0b-2 设备说明书单表：规范名 → {别名/类型/单位/可时序}
    # 派生（bridge/ports.py DevicePort）：_declared_param_names/_supported_params/
    # _resolve_param/_timing_params/_param_meta；RB1 子类扩展 FSK 参数。
    # 旧 _BASE_PARAMS/_EXTRA_PARAMS/_SUPPORTED_PARAMS/模块级 _PARAM_ALIASES 已删。
    _PARAMS: Dict[str, dict] = {
        "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
        "power":     dict(aliases=("pow",), type="float", unit="Vpp", timing=True),
    }
    # 设备说明书连接信息（含 channel 三元，P1 sim 路由用；子类覆写）
    DEVICE_META: Dict[str, Any] = dict(
        connection=dict(driver="socket", ip="", port=5025, channel=None),
    )
    # t118 S1：协议声明（单一事实源）——RF extra 族默认 siglent_sdg
    CMD_TABLE: str = "siglent_sdg"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg"]

    def __init__(
        self,
        ip: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 5.0,
        manager: Optional[Any] = None,
        channel: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        if not self.DEVICE_NAME:
            raise TypeError("_RFAdapterBase 不可直接实例化")
        reg_ip, reg_port = self._lookup_registry_address()
        self._ip: str = str(ip or reg_ip or self.DEFAULT_IP)
        self._port: int = int(port if port is not None
                              else (reg_port or self.DEFAULT_PORT))
        # channel override: allows _AdapterFactory to pass channel=N from registry
        self._channel: str = str(channel) if channel is not None else self.CHANNEL
        self._timeout = float(timeout)
        self._cm = manager if manager is not None else get_manager()
        self._registered = False
        self._fallback_backend: Optional[_RFBackend] = None
        self._params: Dict[str, Any] = {}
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
        self._last_error = ""
        self._ensure_registered()
        entry = self._get_entry()
        try:
            if entry is not None:
                backend = entry.backend
                if isinstance(backend, _RFBackend):
                    if not backend.is_open():
                        backend.open()
                else:
                    if backend is not None:
                        try:
                            backend.close()
                        except Exception:
                            pass
                    new_backend = self._make_backend()
                    new_backend.open()
                    with entry._lock:
                        entry.backend = new_backend
            else:
                fb = self._fallback_backend
                if fb is None or not fb.is_open():
                    fb = self._make_backend()
                    fb.open()
                    self._fallback_backend = fb
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise
        DevicePort.register_instance(self)

    def close(self) -> None:
        self._cm.close(self.DEVICE_NAME)
        if self._fallback_backend is not None:
            self._fallback_backend.close()
            self._fallback_backend = None

    def status(self) -> DeviceStatus:
        connected = self._is_connected()
        return DeviceStatus(
            connected=connected,
            last_error=self._last_error,
            extra={
                "ip": self._ip,
                "port": self._port,
                "channel": self._channel,
                "params": dict(self._params),
            },
        )

    # ----- SetpointPort ABC：set / get -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数值（自动开连接）。

        Args:
            param: 统一参数名（"frequency"/"freq"、"power"/"pow"；
                   RB1 另有 "modulation"/"mod"；
                   AddressingXY 另有 "offset_x"/"offset_y"）
            value: 参数值。frequency 规范单位 Hz；power 规范单位 Vpp；
                   modulation 取 ON/OFF（或 1/0、True/False）
            unit:  附加单位提示（当前仅用于 power 的 "Vpp"/"mV"）
        """
        key = self._resolve_param(param)
        self.open()
        ch = self._get_channel_prefix()
        try:
            if key == "frequency":
                hz = float(value)
                cmd = f"{ch}:BSWV FRQ,{_fmt_int(hz)}Hz"
                self._write(cmd)
                self._params["frequency"] = hz
            elif key == "power":
                u = (unit or "").upper()
                if u in ("VPP", ""):
                    vpp = float(value)
                elif u == "MV":
                    vpp = float(value) / 1000.0
                else:
                    raise ValueError(
                        f"{self.DEVICE_NAME}: power 仅支持 Vpp/mV（收到 {unit!r}）"
                    )
                # 先设负载 50Ω
                load_cmd = f"{ch}:OUTPut LOAD,50"
                self._write(load_cmd)
                amp_cmd = f"{ch}:BSWV AMP,{_fmt_int(vpp)}Vpp"
                self._write(amp_cmd)
                self._params["power"] = vpp
            elif key == "modulation":
                state = _to_on_off(value)
                self._write(f"{ch}:MDWV FSK")
                self._write(f"{ch}:MDWV FSK_SRC,EXT")
                self._write(f"{ch}:MDWV STATE,{state}")
                self._params["modulation"] = state
            elif key == "hop_freq":
                # set_hop_freq(value)：单独更新 hop，不改变 carrier
                hop_hz = float(value)
                self._write(f"{ch}:MDWV HFRQ,{_fmt_int(hop_hz)}Hz")
                self._write(f"{ch}:MDWV FSK_SRC,EXT")
                self._write(f"{ch}:MDWV STATE,ON")
                self._params["fsk_hop"] = hop_hz
                self._params["modulation"] = "ON"
            elif key == "fsk_carrier":
                # fsk_carrier 触发完整序列（含 hop，使用已缓存的 hop 值）
                carrier_hz = float(value)
                hop_hz = self._params.get("fsk_hop", 100e6)
                self._write(f"{ch}:BSWV FRQ,{_fmt_int(carrier_hz)}Hz")
                self._write(f"{ch}:MDWV FSK")
                self._write(f"{ch}:MDWV HFRQ,{_fmt_int(hop_hz)}Hz")
                self._write(f"{ch}:MDWV FSK_SRC,EXT")
                self._write(f"{ch}:MDWV STATE,ON")
                self._params["fsk_carrier"] = carrier_hz
                self._params["modulation"] = "ON"
            elif key == "fsk_hop":
                # fsk_hop：与 hop_freq 相同行为
                hop_hz = float(value)
                self._write(f"{ch}:MDWV HFRQ,{_fmt_int(hop_hz)}Hz")
                self._write(f"{ch}:MDWV FSK_SRC,EXT")
                self._write(f"{ch}:MDWV STATE,ON")
                self._params["fsk_hop"] = hop_hz
                self._params["modulation"] = "ON"
            else:  # pragma: no cover
                raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取参数当前值（本地缓存返回；sim 引擎可回读）。"""
        key = self._resolve_param(param)
        self.open()
        try:
            if key == "frequency":
                return self._params.get("frequency", 0.0)
            if key == "power":
                vpp = self._params.get("power", 0.0)
                u = (unit or "").upper()
                if u == "MV":
                    return vpp * 1000.0
                return vpp
            if key == "modulation":
                return self._params.get("modulation", "")
            if key in ("hop_freq", "fsk_hop"):
                return self._params.get("fsk_hop", 0.0)
            if key == "fsk_carrier":
                return self._params.get("fsk_carrier", 0.0)
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise
        return ""

    def _get_channel_prefix(self) -> str:
        """返回 SCPI 通道前缀。

        registry 中 channel 字段不含 "C" 前缀时自动加上。
        旧代码发送 `C1:...`，adapter 的 `self._channel` 来自 registry 可能为 "1"。

        Returns:
            "C1" / "C2" / ...（一定带 C 前缀）
        """
        ch = self._channel.strip()
        if ch.upper().startswith("C"):
            return ch.upper()
        return f"C{ch}"

    # ----- 扩展 -----

    def set_fsk_sequence(self, carrier_hz: float, hop_hz: float) -> None:
        """发送完整 FSK 序列（5步，等价于 configRB1FSK_fre1）。

        步骤：
            C1:BSWV FRQ,{carrier_hz}Hz
            C1:MDWV FSK
            C1:MDWV HFRQ,{hop_hz}Hz
            C1:MDWV FSK_SRC,EXT
            C1:MDWV STATE,ON
        """
        self.open()
        ch = self._get_channel_prefix()
        self._write(f"{ch}:BSWV FRQ,{_fmt_int(float(carrier_hz))}Hz")
        self._write(f"{ch}:MDWV FSK")
        self._write(f"{ch}:MDWV HFRQ,{_fmt_int(float(hop_hz))}Hz")
        self._write(f"{ch}:MDWV FSK_SRC,EXT")
        self._write(f"{ch}:MDWV STATE,ON")
        self._params["fsk_carrier"] = float(carrier_hz)
        self._params["fsk_hop"] = float(hop_hz)
        self._params["modulation"] = "ON"

    def set_hop_freq(self, hop_hz: float) -> None:
        """单独设置 FSK hop 频率（Hz）。不触发 STATE ON。

        用于：configRB1FSK_fre2（仅更新 hop，保留 carrier）。
        """
        self.open()
        ch = self._get_channel_prefix()
        self._write(f"{ch}:MDWV HFRQ,{_fmt_int(float(hop_hz))}Hz")
        self._write(f"{ch}:MDWV FSK_SRC,EXT")
        self._write(f"{ch}:MDWV STATE,ON")
        self._params["fsk_hop"] = float(hop_hz)
        self._params["modulation"] = "ON"
    def register_instance(self) -> None:
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return (f"{type(self).__name__}(device_name={self.DEVICE_NAME!r}, "
                f"ip={self._ip!r}, port={self._port}, channel={self._channel!r})")

    # ----- 内部 -----

    def _resolve_param(self, param: str) -> str:
        """参数名解析（t67：声明入 _PARAMS 单表，派生走 DevicePort 基类）。

        本实例包装保留两个族级行为契约（基类类方法不含，故非冗余覆写）：
          1. 入参容错：strip().lower() 归一后再解析（真机调用方传
             "FREQ"/" Pow " 等仍接受——与迁移前行为完全一致）；
          2. 拒绝契约：解析不出 raise ValueError（基类返回 None，本族
             对外契约是抛错）。
        """
        key = super()._resolve_param(str(param).strip().lower())
        if key is None:
            raise ValueError(
                f"{self.DEVICE_NAME}: 不支持的参数 {param!r}；"
                f"支持：{list(self._declared_param_names())}"
            )
        return key

    def _make_backend(self) -> _RFBackend:
        # t70：带上设备身份——sim 下 _RFBackend.open() 用它发 DEVICE 问候
        return _RFBackend(self._ip, self._port, timeout=self._timeout,
                          device_name=self.DEVICE_NAME)

    def _ensure_registered(self) -> None:
        if not self._registered:
            self._cm.register(
                name=self.DEVICE_NAME,
                backend_type="socket",
                config={"ip": self._ip, "port": self._port},
            )
            self._registered = True

    def _get_entry(self) -> Optional[Any]:
        entries = getattr(self._cm, "_entries", None)
        if isinstance(entries, dict):
            return entries.get(self.DEVICE_NAME)
        return None

    def _active_backend(self) -> Optional[_RFBackend]:
        entry = self._get_entry()
        if entry is not None and isinstance(entry.backend, _RFBackend):
            return entry.backend
        return self._fallback_backend

    def _is_connected(self) -> bool:
        backend = self._active_backend()
        return bool(backend is not None and backend.is_open())

    def _write(self, cmd: str) -> None:
        backend = self._active_backend()
        if backend is None or not backend.is_open():
            raise ConnectionError(f"{self.DEVICE_NAME}: 设备未连接")
        backend.write(cmd)

    def _query(self, cmd: str, timeout: Optional[float] = None) -> str:
        backend = self._active_backend()
        if backend is None or not backend.is_open():
            raise ConnectionError(f"{self.DEVICE_NAME}: 设备未连接")
        return backend.query(cmd, timeout=timeout)

    def _lookup_registry_address(self) -> Tuple[Optional[str], Optional[int]]:
        try:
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
        except Exception:
            pass
        return None, None


# ---------------------------------------------------------------------------
# 具体适配器
# ---------------------------------------------------------------------------

class OPAdapter(_RFAdapterBase):
    """Optical Pumping RF 适配器（C2 通道，configOPfre2 / configOPamp2）。

    设备名：OpticalPumpingRF；地址：192.168.1.31:5025（registry 一致）。
    参数：frequency（Hz）、power（Vpp）。
    """
    DEVICE_NAME = "OpticalPumpingRF"
    DEFAULT_IP = "192.168.1.31"
    DEFAULT_PORT = 5025
    CHANNEL = "C2"
    # t67：连接三元信息
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.31", port=5025, channel="C2"),
    )


class PushOPAdapter(_RFAdapterBase):
    """Push OP RF 适配器（C1 通道，configPushOPfre1 / configPushOPamp1）。

    与 OPAdapter 同物理设备（192.168.1.31:5025）但不同通道。
    参数：frequency（Hz）、power（Vpp）。
    """
    DEVICE_NAME = "PushOP"
    DEFAULT_IP = "192.168.1.31"
    DEFAULT_PORT = 5025
    CHANNEL = "C1"
    # t67：连接三元信息（与 OPAdapter 同 IP 不同通道）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.31", port=5025, channel="C1"),
    )


class RB1Adapter(_RFAdapterBase):
    """Rydberg Barrier 1 适配器（C1 通道，192.168.1.23:5025）。

    设备名：RB1；registry 一致。
    参数：frequency（Hz）、power（Vpp）、modulation（ON/OFF）。
    modulation 命令走 siglent_sdg_md 命令表（MDWV FSK/FSK_SRC/STATE）。

    FSK 序列支持（t51）：
        set_hop_freq(hz)  — 设置 FSK hop 频率（Hz），不触发 STATE ON
        modulation_on()     — 触发完整 FSK 序列（含 STATE ON）
        set_fsk_sequence(carrier_hz, hop_hz)
                             — 发送完整 5 步序列：
                               C1:BSWV FRQ,{carrier}Hz
                               C1:MDWV FSK
                               C1:MDWV HFRQ,{hop}Hz
                               C1:MDWV FSK_SRC,EXT
                               C1:MDWV STATE,ON
    """
    # t85 P4e：复合操作声明——旧 paramInstru 复合名 → 适配器专门方法（逻辑不重写）
    _COMPOSITE_OPS: Dict[str, dict] = {
        "RB1 FSK carrier": dict(method="set_fsk_sequence",
                                value_arg="carrier_hz", convert="MHz_Hz",
                                fixed_args=dict(hop_hz=100e6)),
        "RB1 FSK hop": dict(method="set_hop_freq",
                            value_arg="hop_hz", convert="MHz_Hz"),
    }
    DEVICE_NAME = "RB1"
    DEFAULT_IP = "192.168.1.23"
    DEFAULT_PORT = 5025
    CHANNEL = "C1"
    # t67 P0b-2：RB1 扩展 FSK 参数（frequency/power 继承基类 + modulation + FSK 三参）
    # fsk_hop/hop_freq/fsk_carrier 必须可 resolve（消除 t64 发现的"声明但提交不支持"bug）
    _PARAMS: Dict[str, dict] = {
        "frequency":  dict(aliases=("freq",), type="float", unit="Hz", timing=True),
        "power":      dict(aliases=("pow",), type="float", unit="Vpp", timing=True),
        "modulation": dict(aliases=("mod",), type="enum", options=("ON", "OFF")),
        "hop_freq":   dict(aliases=("hop",), type="float", unit="Hz"),
        "fsk_carrier":dict(aliases=("carrier",), type="float", unit="Hz"),
        "fsk_hop":    dict(aliases=("fskhop",), type="float", unit="Hz"),
    }
    # t67：连接三元信息
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.23", port=5025, channel="C1"),
    )
    # t118：registry cmd_table=siglent_sdg_md（MDWV 调制命令）
    CMD_TABLE: str = "siglent_sdg_md"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg_md"]


class RB2Adapter(_RFAdapterBase):
    """Rydberg Barrier 2 适配器（C2 通道，192.168.1.24:5025）。

    设备名：RB2；registry 一致。
    参数：frequency（Hz）、power（Vpp）。
    """
    DEVICE_NAME = "RB2"
    DEFAULT_IP = "192.168.1.24"
    DEFAULT_PORT = 5025
    CHANNEL = "C2"
    # t67：连接三元信息（与 RB3 同 IP 不同通道，sim 路由区分用）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.24", port=5025, channel="C2"),
    )


class RB3Adapter(_RFAdapterBase):
    """Rydberg Barrier 3 适配器（C1 通道，192.168.1.24:5025）。

    设备名：RB3；registry 一致。
    参数：frequency（Hz）、power（Vpp）。
    """
    DEVICE_NAME = "RB3"
    DEFAULT_IP = "192.168.1.24"
    DEFAULT_PORT = 5025
    CHANNEL = "C1"
    # t67：连接三元信息
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.24", port=5025, channel="C1"),
    )


class AddressingAdapter(_RFAdapterBase):
    """Addressing RF 适配器（C1 通道，192.168.1.24:5025）。

    设备名：AddressingRF；与 RB3 同物理设备但不同逻辑功能。
    参数：frequency（Hz）、power（Vpp）。
    """
    DEVICE_NAME = "AddressingRF"
    DEFAULT_IP = "192.168.1.24"
    DEFAULT_PORT = 5025
    CHANNEL = "C1"
    # t67：连接三元信息
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.24", port=5025, channel="C1"),
    )


class AddressingXYAdapter(SetpointPort):
    """Addressing 电脑适配器（192.168.1.7:5025，非 SCPI 协议）。

    设备名：AddressingXY（registry 一致）。
    参数：offset_x / offset_y → XADJUST / YADJUST 自定义命令。
    值自动乘 1e-6（对齐 ThreadRunExperiment16 的 set_trap_x/y_offset）。
    """

    DEVICE_NAME = "AddressingXY"
    DEFAULT_IP = "192.168.1.7"
    DEFAULT_PORT = 5025
    # t67 P0b-2 设备说明书单表（旧 _BASE_PARAMS/_SUPPORTED_PARAMS 已删）
    # t80 P4b：offset_x/y 旧 configInstru 活跃使用（L858-860）→ 补 timing=True（时序可调）
    _PARAMS: Dict[str, dict] = {
        "offset_x": dict(aliases=("x",), type="float", unit="", timing=True),
        "offset_y": dict(aliases=("y",), type="float", unit="", timing=True),
    }
    # t67：连接三元信息（非 SCPI，channel=None）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.7", port=5025, channel=None),
    )
    # t118：registry cmd_table=addressing_xy（XADJUST/YADJUST 自定义协议）
    CMD_TABLE: str = "addressing_xy"
    COMMAND_PATTERNS: Any = PROTOCOLS["addressing_xy"]

    def __init__(
        self,
        ip: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 5.0,
        manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> None:
        reg_ip, reg_port = self._lookup_registry_address()
        self._ip: str = str(ip or reg_ip or self.DEFAULT_IP)
        self._port: int = int(port if port is not None
                              else (reg_port or self.DEFAULT_PORT))
        self._timeout = float(timeout)
        self._cm = manager if manager is not None else get_manager()
        self._registered = False
        self._fallback_backend: Optional[_RFBackend] = None
        self._params: Dict[str, Any] = {}
        self._last_error: str = ""

    @property
    def device_name(self) -> str:
        return self.DEVICE_NAME

    @property
    def name(self) -> str:
        return self.DEVICE_NAME

    @property
    def address(self) -> Tuple[str, int]:
        return (self._ip, self._port)

    def open(self) -> None:
        self._last_error = ""
        self._ensure_registered()
        entry = self._get_entry()
        try:
            if entry is not None:
                backend = entry.backend
                if isinstance(backend, _RFBackend):
                    if not backend.is_open():
                        backend.open()
                else:
                    if backend is not None:
                        try:
                            backend.close()
                        except Exception:
                            pass
                    new_backend = self._make_backend()
                    new_backend.open()
                    with entry._lock:
                        entry.backend = new_backend
            else:
                fb = self._fallback_backend
                if fb is None or not fb.is_open():
                    fb = self._make_backend()
                    fb.open()
                    self._fallback_backend = fb
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise
        DevicePort.register_instance(self)

    def close(self) -> None:
        self._cm.close(self.DEVICE_NAME)
        if self._fallback_backend is not None:
            self._fallback_backend.close()
            self._fallback_backend = None

    def status(self) -> DeviceStatus:
        connected = self._is_connected()
        return DeviceStatus(
            connected=connected,
            last_error=self._last_error,
            extra={
                "ip": self._ip,
                "port": self._port,
                "params": dict(self._params),
            },
        )

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定 offset_x/offset_y 值。

        XADJUST/YADJUST 协议：值自动乘 1e-6（对齐旧代码行为）。
        """
        key = self._resolve_param(param)
        self.open()
        try:
            val = float(value) * 1e-6
            if key == "offset_x":
                cmd = f"XADJUST,{_fmt_float(val)}"
                self._write(cmd)
                self._params["offset_x"] = float(value)  # 存原始值
            elif key == "offset_y":
                cmd = f"YADJUST,{_fmt_float(val)}"
                self._write(cmd)
                self._params["offset_y"] = float(value)  # 存原始值
            else:
                raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        key = self._resolve_param(param)
        return self._params.get(key, 0.0)

    def register_instance(self) -> None:
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return (f"{type(self).__name__}(device_name={self.DEVICE_NAME!r}, "
                f"ip={self._ip!r}, port={self._port})")

    def _resolve_param(self, param: str) -> str:
        """参数名解析（t67：声明入 _PARAMS 单表，派生走 DevicePort 基类）。

        实例包装保留族级契约：入参容错（strip().lower() 归一）+ 拒绝抛 ValueError。
        """
        key = super()._resolve_param(str(param).strip().lower())
        if key is None:
            raise ValueError(
                f"{self.DEVICE_NAME}: 不支持的参数 {param!r}；"
                f"支持：{list(self._declared_param_names())}"
            )
        return key

    def _make_backend(self) -> _RFBackend:
        # t70：带上设备身份——sim 下 _RFBackend.open() 用它发 DEVICE 问候
        return _RFBackend(self._ip, self._port, timeout=self._timeout,
                          device_name=self.DEVICE_NAME)

    def _ensure_registered(self) -> None:
        if not self._registered:
            self._cm.register(
                name=self.DEVICE_NAME,
                backend_type="socket",
                config={"ip": self._ip, "port": self._port},
            )
            self._registered = True

    def _get_entry(self) -> Optional[Any]:
        entries = getattr(self._cm, "_entries", None)
        if isinstance(entries, dict):
            return entries.get(self.DEVICE_NAME)
        return None

    def _active_backend(self) -> Optional[_RFBackend]:
        entry = self._get_entry()
        if entry is not None and isinstance(entry.backend, _RFBackend):
            return entry.backend
        return self._fallback_backend

    def _is_connected(self) -> bool:
        backend = self._active_backend()
        return bool(backend is not None and backend.is_open())

    def _write(self, cmd: str) -> None:
        backend = self._active_backend()
        if backend is None or not backend.is_open():
            raise ConnectionError(f"{self.DEVICE_NAME}: 设备未连接")
        backend.write(cmd)

    def _lookup_registry_address(self) -> Tuple[Optional[str], Optional[int]]:
        try:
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
        except Exception:
            pass
        return None, None