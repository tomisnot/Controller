"""
devices/adapters/rf.py — RF 射频 Setpoint 适配器（C4e1 前批）

SetpointPort 子类 ×6：
- TrapRFAdapter        — Trap AOM RF（192.168.1.18:5025, C2 通道）frequency / amplitude
- MovingTweezerAdapter — Moving Tweezer（192.168.1.18:5025, C1 通道）frequency / amplitude
                         与 TrapRF 共享同一物理设备（SDG2042X 双通道），不同通道号
- CoolmotAOMAdapter    — Cooling MOT AOM（192.168.1.11:5025, C1 通道）frequency / amplitude
- CoolpushAOMAdapter   — Cooling Push AOM（192.168.1.11:5025, C2 通道）frequency / amplitude
- RepumpAdapter        — Repump AOM（192.168.1.2:5025, C1 通道）frequency / amplitude
- RamanRepumpAdapter   — Raman Repump AOM（192.168.1.2:5025, C2 通道）frequency / amplitude

统一参数名（docs/bridge_param_names.md §3 + 盘点附录 B Siglent SDG 族）：
    frequency（别名 freq）  SI=Hz   → `C{n}:BSWV FRQ,{Hz}Hz`     回读（本地缓存）
    amplitude（别名 amp）   SI=Vpp  → `C{n}:BSWV AMP,{Vpp}Vpp`   回读（本地缓存）

命令格式来源（grep ThreadRunExperiment16_Le_withelectrode.py 确认）：
    configtrapfre2   L1152:  C2:BSWV FRQ,{freq}Hz     (freq = paramValue * 1e6)
    configtrapamp2   L1181:  C2:BSWV AMP,{amp}Vpp      (amp = paramValue / 1000)
    configtrapamp2   L1175:  C2:OUTPut LOAD,50
    configcoolmotfre1 L1974: C1:BSWV FRQ,{freq}Hz
    configcoolmotamp1 L1949: C1:BSWV AMP,{amp}Vpp + C1:OUTPut LOAD,50
    configcoolpushfre2 L2113: C2:BSWV FRQ,{freq}Hz
    configcoolpushamp2 L2088: C2:BSWV AMP,{amp}Vpp + C2:OUTPut LOAD,50
    configrepumpfre1  L2142: C1:BSWV FRQ,{freq}Hz
    configrepumpamp1  L2169: C1:BSWV AMP,{amp}Vpp + C1:OUTPut LOAD,50
    configramanrepumpfre2 L2194: C2:BSWV FRQ,{freq}Hz
    configramanrepumpamp2 L2221: C2:BSWV AMP,{amp}Vpp + C2:OUTPut LOAD,50
    configmov_twefre1 L1920: C1:BSWV FRQ,{freq}Hz      (IP 192.168.1.18 = TrapRF 同机 C1)

sim 命令表兼容（sim/scpi_devices.py siglent_sdg_table，t41 扩充）：
    - C{n}:BSWV FRQ,{val}Hz          ✅ 已有
    - C{n}:BSWV AMP,{val}Vpp         ✅ t41 新增（Vpp/Vrms/dBm 后缀）
    - C{n}:OUTPut LOAD,{ohm}         ✅ t41 新增

连接复用（对应盘点附录 C2"临时 socket 泛滥"）：
    所有 socket 通信经 _RFSocketBackend 持久连接池复用；
    不再每次配置 connect→sendall→recv→close。
    底层用 socket.create_connection() 建连——sim/wiring.py 对该函数做了
    monkey-patch：(ip, port) 命中 instrument_registry 路由时重定向到
    本机 ScpiTCPServer（SCPI 引擎）；hardware 模式下原样连真机。

黑盒纪律：不修改任何现有文件（命令表扩充除外）；不 import 线程/GUI 模块；独立可测。
"""

from __future__ import annotations

import json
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
from bridge.connection import get_manager
# t82 R2：socket 后端连接失效自动重连+单次重试
from devices.adapters._conn_retry import run_with_reconnect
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

_AMP_UNIT_FACTORS: Dict[str, float] = {
    "": 1.0,       # 规范单位：Vpp
    "VPP": 1.0,
    "VRMS": 1.0,   # 简化：不换算，原值记录
    "DBM": 1.0,    # 简化：不换算，原值记录
}


def _to_freq_hz(value: Union[float, int, str], unit: str = "") -> float:
    """把 (value, unit) 归一为 Hz。"""
    if isinstance(value, str):
        value = value.strip()
    u = (unit or "").upper()
    if u not in _FREQ_UNIT_FACTORS:
        raise ValueError(
            f"RF adapter: 不支持的频率单位 {unit!r}（允许 Hz/kHz/MHz/GHz 或空=Hz）"
        )
    return float(value) * _FREQ_UNIT_FACTORS[u]


def _from_hz(hz: float, unit: str = "") -> float:
    """Hz → 目标单位（空 = 保持 Hz）。"""
    u = (unit or "").upper()
    if u not in _FREQ_UNIT_FACTORS:
        raise ValueError(
            f"RF adapter: 不支持的频率单位 {unit!r}（允许 Hz/kHz/MHz/GHz 或空=Hz）"
        )
    factor = _FREQ_UNIT_FACTORS[u]
    return hz / factor if factor else hz


def _to_amp_vpp(value: Union[float, int, str], unit: str = "") -> float:
    """把 (value, unit) 归一为 Vpp。"""
    if isinstance(value, str):
        value = value.strip()
    u = (unit or "").upper()
    if u not in _AMP_UNIT_FACTORS:
        raise ValueError(
            f"RF adapter: 不支持的幅度单位 {unit!r}（允许 Vpp/Vrms/dBm 或空=Vpp）"
        )
    return float(value) * _AMP_UNIT_FACTORS[u]


def _fmt_num(x: float) -> str:
    """紧凑数值格式（去无意义尾零；避免科学计数把引擎正则搞挂）。"""
    return f"{float(x):.10g}"


# ---------------------------------------------------------------------------
# _RFSocketBackend — sim 感知 + 行协议 + ack 排空的 socket 后端
# ---------------------------------------------------------------------------

# t70：sim 感知——仅当 sim wiring 已安装且引擎认识本设备时后端才发
# "DEVICE <name>" 首行问候（同 awg/vsg 惰性导入模式；真机模式 wiring 从不
# 安装 → 零额外字节；引擎无条目的设备不发问候——服务器对未知名 ERR+关连接）。
def _greeting_device(name: str) -> bool:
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


class _RFSocketBackend:
    """RF 专用 TCP socket 后端（持久连接）。

    满足 bridge.connection.ConnectionBackend Protocol 表面
    （is_open/open/close/write/read/query）。

    与 eom._EOMSocketBackend 结构一致（socket.create_connection + 行协议 + ack 排空），
    独立实现以避免跨模块耦合。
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
            # Send DEVICE greeting so the TCP server routes to the correct engine
            # device (multiple RF devices may share one IP:port → one TCP server).
            # t70：仅 sim 在位且引擎认识本设备时发送——真机零影响。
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
        """发一条写命令（自动补 \\n），随后短超时排空服务端 'OK' 应答。

        t82 R2：连接失效（10053/10054/peer closed）→ 自动重连一次+重试一次
        （重开走 open()，DEVICE 问候/ack 状态自然复位）。
        """
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"RFSocketBackend[{self.ip}:{self.port}]: not open"
                )
            run_with_reconnect(self, self._write_once, data,
                               log_tag=f" RF[{self.ip}:{self.port}]")

    def _write_once(self, data: str) -> None:
        cmd = str(data).rstrip("\r\n")
        self._sock.sendall(cmd.encode("ascii") + b"\n")  # type: ignore[union-attr]
        self._drain_ack()

    def query(self, cmd: str, timeout: Optional[float] = None) -> str:
        """发一条查询命令，返回第一个非 'OK' 应答行。

        t82 R2：连接失效自动重连一次+重试一次（同 write）。
        """
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"RFSocketBackend[{self.ip}:{self.port}]: not open"
                )
            return run_with_reconnect(self, self._query_once, cmd, timeout,
                                      log_tag=f" RF[{self.ip}:{self.port}]")

    def _query_once(self, cmd: str, timeout: Optional[float] = None) -> str:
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
                    f"RFSocketBackend[{self.ip}:{self.port}]: not open"
                )
            line = self._readline(self.timeout if timeout is None else float(timeout))
            return line if line is not None else ""

    # ----- 内部 -----

    def _drain_ack(self) -> None:
        """短超时读直到无数据；异常即 no-op（真机无 ack 时安全吞掉）。"""
        try:
            while True:
                line = self._readline(self.ack_timeout)
                if line is None:
                    return
        except Exception:
            pass

    def drain_once(self) -> None:
        """读一条响应或超时返回（用于清残留响应）。"""
        try:
            self._readline(self.ack_timeout)
        except Exception:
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
                        f"RFSocketBackend[{self.ip}:{self.port}]: peer closed"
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
# _RFAdapterBase — SetpointPort 公共实现
# ---------------------------------------------------------------------------

# t67 P0b-2：模块级 _PARAM_ALIASES 别名表已并入 _PARAMS 单表 aliases 字段
# （docs/param_spec_sheet.md：无独立别名表可漂移）


class _RFAdapterBase(SetpointPort):
    """Siglent SDG2042X RF 适配器基类（频率/幅度设定 + 持久连接复用）。

    子类只需声明 DEVICE_NAME / DEFAULT_IP / DEFAULT_PORT / CHANNEL。
    """

    DEVICE_NAME: str = ""
    DEFAULT_IP: str = ""
    DEFAULT_PORT: int = 5025
    CHANNEL: str = "1"  # "1" or "2"
    # t67 P0b-2 设备说明书单表：规范名 → {别名/类型/单位/可时序}
    # 派生（bridge/ports.py DevicePort）：_declared_param_names/_supported_params/
    # _resolve_param/_timing_params/_param_meta；子类仅声明 DEVICE_NAME/DEFAULT_*/CHANNEL。
    # 旧 _SUPPORTED_PARAMS/模块级 _PARAM_ALIASES 已删（并入 _PARAMS）。
    _PARAMS: Dict[str, dict] = {
        "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
        "amplitude": dict(aliases=("amp",), type="float", unit="Vpp", timing=True),
    }
    # 设备说明书连接信息（含 channel 三元，P1 sim 路由用；子类覆写）
    DEVICE_META: Dict[str, Any] = dict(
        connection=dict(driver="socket", ip="", port=5025, channel=None),
    )
    # t118 S1：协议声明（单一事实源）——RF 族默认 siglent_sdg（registry cmd_table）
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
        # t72 修复（双 C 前缀）：channel 来源有两种形态——limb_map 传 int/裸数字
        # （"2"），DEVICE_META.connection.channel / registry 传 "C2" 形。本族命令
        # 模板自带 "C" 前缀（f"C{ch}:BSWV..."），"C2" 形再拼即成非法 "CC2:"
        #（sim 表 ^C[12]: 永不命中=频率从未进引擎；对真机同为错误命令——
        # ground truth=legacy C1:BSWV，见模块头行号对照）。统一归一为裸数字。
        _ch_raw = str(channel).strip().upper() if channel is not None \
            else str(self.CHANNEL).strip().upper()
        if _ch_raw.startswith("C"):
            _ch_raw = _ch_raw[1:]
        self._ch: str = _ch_raw
        self._timeout = float(timeout)
        self._cm = manager if manager is not None else get_manager()
        self._registered = False
        self._fallback_backend: Optional[_RFSocketBackend] = None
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

    @property
    def channel(self) -> str:
        return self._ch

    # ----- 生命周期（SetpointPort ABC） -----

    def open(self) -> None:
        """建立/复用持久连接。幂等。"""
        self._last_error = ""
        self._ensure_registered()
        entry = self._get_entry()
        try:
            if entry is not None:
                backend = entry.backend
                if isinstance(backend, _RFSocketBackend):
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
        """关闭连接。幂等。"""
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
                "channel": self._ch,
                "params": dict(self._params),
            },
        )

    # ----- SetpointPort ABC：set / get -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数值（自动开连接）。

        Args:
            param: 统一参数名（"frequency"/"freq"、"amplitude"/"amp"）
            value: 参数值。frequency 规范单位 Hz；amplitude 规范单位 Vpp
            unit:  附加单位提示（frequency: Hz/kHz/MHz/GHz；amplitude: Vpp/Vrms/dBm）
        """
        key = self._resolve_param(param)
        self.open()
        try:
            if key == "frequency":
                hz = _to_freq_hz(value, unit)
                cmd = f"C{self._ch}:BSWV FRQ,{_fmt_num(hz)}Hz"
                self._write(cmd)
                self._params["frequency"] = hz
            elif key == "amplitude":
                vpp = _to_amp_vpp(value, unit)
                cmd = f"C{self._ch}:BSWV AMP,{_fmt_num(vpp)}Vpp"
                self._write(cmd)
                self._params["amplitude"] = vpp
            else:
                raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取参数当前值（本地缓存；规范单位返回）。

        frequency → Hz（unit="MHz" 等可换算）；amplitude → Vpp。
        注：Siglent SDG 回读需 WVDT? 查询，当前 sim 引擎未建模回读路径，
        故退回本地缓存。
        """
        key = self._resolve_param(param)
        if key == "frequency":
            hz = self._params.get("frequency", 0.0)
            return _from_hz(hz, unit) if unit else hz
        if key == "amplitude":
            return self._params.get("amplitude", 0.0)
        raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")

    # ----- 扩展 -----

    def set_load(self, ohms: int = 50) -> None:
        """设置输出负载（C{n}:OUTPut LOAD,{ohm}）。

        原始代码中 configtrapamp2 / configcoolmotamp1 等均先设 LOAD,50 再设幅度。
        适配器提供此方法供调用方按需使用（非 set() 路径，不缓存状态）。
        """
        self.open()
        cmd = f"C{self._ch}:OUTPut LOAD,{ohms}"
        self._write_only(cmd)

    def register_instance(self) -> None:
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return (f"{type(self).__name__}(device_name={self.DEVICE_NAME!r}, "
                f"ip={self._ip!r}, port={self._port}, ch={self._ch})")

    # ----- 内部 -----

    def _resolve_param(self, param: str) -> str:
        """参数名解析（t67：声明入 _PARAMS 单表，派生走 DevicePort 基类）。

        本实例包装保留两个族级行为契约（基类类方法不含，故非冗余覆写）：
          1. 入参容错：strip().lower() 归一后再解析（真机调用方传
             "FREQ"/" Amp " 等仍接受——与迁移前行为完全一致）；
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

    def _make_backend(self) -> _RFSocketBackend:
        return _RFSocketBackend(
            self._ip, self._port, timeout=self._timeout,
            device_name=self.DEVICE_NAME,
        )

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

    def _active_backend(self) -> Optional[_RFSocketBackend]:
        entry = self._get_entry()
        if entry is not None and isinstance(entry.backend, _RFSocketBackend):
            return entry.backend
        return self._fallback_backend

    def _is_connected(self) -> bool:
        backend = self._active_backend()
        return bool(backend is not None and backend.is_open())

    def _write(self, cmd: str) -> None:
        backend = self._active_backend()
        if backend is None or not backend.is_open():
            raise ConnectionError(f"{self.DEVICE_NAME}: 设备未连接")
        # 确保阻抗匹配（50Ω），走 backend.write → socket → wiring → engine
        # 注意：每个 backend.write() 后不主动 drain，下一次 write() 的 drain 会消费
        # 上一次的响应；如果连接上已有残留响应，drain_once 会先清空。
        backend.drain_once()      # 清残留
        backend.write(f"{self._ch}:OUTP LOAD,50")
        backend.write(cmd)
        backend.drain_once()      # 消费本次响应的第一个 OK（避免残留污染下次 drain）

    def _write_only(self, cmd: str) -> None:
        """直接写到底层 socket，不发 LOAD 前缀（供 set_load 专用）。"""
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
# 六个具体适配器
# ---------------------------------------------------------------------------

class TrapRFAdapter(_RFAdapterBase):
    """Trap AOM RF 适配器（对应 configtrapfre2 / configtrapamp2）。

    设备名：TrapRF；地址：192.168.1.18:5025（registry 一致）。
    通道：C2；参数：frequency（Hz）、amplitude（Vpp）。
    """
    DEVICE_NAME = "TrapRF"
    DEFAULT_IP = "192.168.1.18"
    DEFAULT_PORT = 5025
    CHANNEL = "2"
    # t67：连接三元信息（含 channel，sim 路由/同 IP 双通道区分用）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.18", port=5025, channel="C2"),
    )


class MovingTweezerAdapter(_RFAdapterBase):
    """Moving Tweezer 适配器（对应 configmov_twefre1）。

    设备名：MovingTweezer；地址：192.168.1.18:5025（与 TrapRF 同机）。
    通道：C1；参数：frequency（Hz）、amplitude（Vpp）。

    注意：MovingTweezer 与 TrapRF 共享同一物理 SDG2042X 设备（双通道），
    但作为独立逻辑设备注册进 SCPI 引擎（独立 engine_name / 命令日志）。
    """
    DEVICE_NAME = "MovingTweezer"
    DEFAULT_IP = "192.168.1.18"
    DEFAULT_PORT = 5025
    CHANNEL = "1"
    # t67：连接三元信息（与 TrapRF 同 IP 不同通道）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.18", port=5025, channel="C1"),
    )


class CoolmotAOMAdapter(_RFAdapterBase):
    """Cooling MOT AOM 适配器（对应 configcoolmotfre1 / configcoolmotamp1）。

    设备名：CoolmotAOM；地址：192.168.1.11:5025（registry 一致）。
    通道：C1；参数：frequency（Hz）、amplitude（Vpp）。
    """
    DEVICE_NAME = "CoolmotAOM"
    DEFAULT_IP = "192.168.1.11"
    DEFAULT_PORT = 5025
    CHANNEL = "1"
    # t67：连接三元信息
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.11", port=5025, channel="C1"),
    )
    # t118：registry cmd_table=siglent_sdg_md（MDWV 调制命令）
    CMD_TABLE: str = "siglent_sdg_md"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg_md"]


class CoolpushAOMAdapter(_RFAdapterBase):
    """Cooling Push AOM 适配器（对应 configcoolpushfre2 / configcoolpushamp2）。

    设备名：CoolpushAOM；地址：192.168.1.11:5025（registry 一致）。
    通道：C2；参数：frequency（Hz）、amplitude（Vpp）。
    """
    DEVICE_NAME = "CoolpushAOM"
    DEFAULT_IP = "192.168.1.11"
    DEFAULT_PORT = 5025
    CHANNEL = "2"
    # t67：连接三元信息（与 CoolmotAOM 同 IP 不同通道）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.11", port=5025, channel="C2"),
    )
    # t118：registry cmd_table=siglent_sdg_md（MDWV 调制命令）
    CMD_TABLE: str = "siglent_sdg_md"
    COMMAND_PATTERNS: Any = PROTOCOLS["siglent_sdg_md"]


class RepumpAdapter(_RFAdapterBase):
    """Repump AOM 适配器（对应 configrepumpfre1 / configrepumpamp1）。

    设备名：Repump；地址：192.168.1.2:5025（registry 一致）。
    通道：C1；参数：frequency（Hz）、amplitude（Vpp）。
    """
    DEVICE_NAME = "Repump"
    DEFAULT_IP = "192.168.1.2"
    DEFAULT_PORT = 5025
    CHANNEL = "1"
    # t67：连接三元信息
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.2", port=5025, channel="C1"),
    )


class RamanRepumpAdapter(_RFAdapterBase):
    """Raman Repump AOM 适配器（对应 configramanrepumpfre2 / configramanrepumpamp2）。

    设备名：RamanRepump；地址：192.168.1.2:5025（registry 一致）。
    通道：C2；参数：frequency（Hz）、amplitude（Vpp）。
    """
    DEVICE_NAME = "RamanRepump"
    DEFAULT_IP = "192.168.1.2"
    DEFAULT_PORT = 5025
    CHANNEL = "2"
    # t67：连接三元信息（与 Repump 同 IP 不同通道）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.2", port=5025, channel="C2"),
    )
