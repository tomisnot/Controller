"""
devices/adapters/eom.py — 激光/EOM Setpoint 适配器（Blue / Red / Raman）

SetpointPort 子类 ×3：
- BlueEOMAdapter   — 蓝光 EOM（192.168.1.19:5025）frequency / power
- RedEOMAdapter    — 红光 EOM（192.168.1.45:5025）frequency / power
- RamanEOMAdapter  — Raman EOM（registry 默认 192.168.1.16:2000）
                     frequency / power / modulation

统一参数名映射（docs/bridge_param_names.md §3.3 + 附录 B Keysight EOM 族）：
    frequency（别名 freq）  SI=Hz   → `:FREQ {MHz}MHz`      回读 `:FREQ?`（返 Hz）
    power                   SI=dBm  → `:POW {dBm}`          回读 `:POW?`（返 dBm）
    modulation（仅 Raman）  ON/OFF  → `:SOUR:AM:STATe ON|OFF`（回读 `:SOUR:AM:STATe?`）

命令形式选择说明：
- 盘点附录 B 给出设备原生形式 `:SOUR:FREQ {val} MHz` / `:SOUR:POW {val} DBM`；
  但 sim 命令表（sim/scpi_devices.py keysight_eom_table）的正则只接受
  无空格单位后缀的短形式（`:FREQ 1420e6` / `:FREQ 1420MHz` / `:POW -10`）。
  短形式 `:FREQ`/`:POW` 同时是标准 SCPI 缩写（旧版驱动注释代码即用裸 `FREQ {val} MHz`，
  ThreadRunExperiment16 L947/L950），故适配器统一发短形式，真机与 sim 双兼容。
- `:SOUR:FREQ?` / `:SOUR:POW?` 同理用短形式 `:FREQ?` / `:POW?`（引擎有回包器）。

RamanEOM 端口说明：
- 旧代码 configRamanEOM 把频率发到 :2000、configRamanamp 把幅度发到 :5025；
- instrument_registry.json（v1.2）与 t5 socket 路由均把 RamanEOM 整体注册在 :2000；
- 本适配器以 registry 为准（单一持久端点 :2000），可用构造参数覆盖。

连接复用（对应盘点附录 C2"临时 socket 泛滥"）：
- 所有 socket 通信经 bridge.connection.ConnectionManager 持久连接池复用；
  不再每次配置 connect→sendall→recv→close。
- 底层用本文件的 _EOMSocketBackend（而非 connection.SocketBackend），原因：
  ① 它通过 socket.create_connection() 建连——这正是 sim/wiring.py monkey-patch
     的挂点，sim 模式下自动重定向到本机 ScpiTCPServer（SCPI 引擎）；
     hardware 模式下 create_connection 原样连真机。
  ② 逐行协议带 ack 吸收：sim ScpiTCPServer 每条写命令回 "OK\\n"，
     write() 后主动短暂排空，避免残留字节污染后续 query 读取；
     真机无 ack 时排空超时即 no-op。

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
# t82 R2：socket 后端连接失效自动重连+单次重试
from devices.adapters._conn_retry import run_with_reconnect
from devices.adapters.protocols import PROTOCOLS


# ---------------------------------------------------------------------------
# 单位/取值解析辅助
# ---------------------------------------------------------------------------

# 单位 → 乘到 Hz 的因子（空单位 = 规范单位 Hz）
_FREQ_UNIT_FACTORS: Dict[str, float] = {
    "": 1.0,          # 规范单位：Hz
    "HZ": 1.0,
    "KHZ": 1e3,
    "MHZ": 1e6,
    "GHZ": 1e9,
}

_NUM_RE = re.compile(r"^([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*([A-Za-z]*)$")


def _to_hz(value: Union[float, int, str], unit: str = "") -> float:
    """把 (value, unit) 归一为 Hz。

    value 为字符串时允许内嵌单位（如 "1420 MHz"）；unit 非空时优先于内嵌单位。
    空单位按规范单位 Hz 处理（bridge_param_names.md §2）。
    """
    embedded_unit = ""
    if isinstance(value, str):
        m = _NUM_RE.match(value.strip())
        if m is None:
            raise ValueError(f"EOM adapter: 无法解析频率值 {value!r}")
        num = float(m.group(1))
        embedded_unit = m.group(2).upper()
    else:
        num = float(value)
    u = (unit or "").upper() or embedded_unit
    if u not in _FREQ_UNIT_FACTORS:
        raise ValueError(
            f"EOM adapter: 不支持的频率单位 {unit!r}（允许 Hz/kHz/MHz/GHz 或空=Hz）"
        )
    return num * _FREQ_UNIT_FACTORS[u]


def _from_hz(hz: float, unit: str = "") -> float:
    """Hz → 目标单位（空 = 保持 Hz）。"""
    u = (unit or "").upper()
    if u not in _FREQ_UNIT_FACTORS:
        raise ValueError(
            f"EOM adapter: 不支持的频率单位 {unit!r}（允许 Hz/kHz/MHz/GHz 或空=Hz）"
        )
    factor = _FREQ_UNIT_FACTORS[u]
    return hz / factor if factor else hz


def _fmt_num(x: float) -> str:
    """紧凑数值格式（去无意义尾零；避免科学计数把引擎正则搞挂）。"""
    return f"{float(x):.10g}"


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
    raise ValueError(f"EOM adapter: modulation 值 {value!r} 无法解析为 ON/OFF")


def _despacito_step(
    start: float, stop: float, step: float
) -> list:
    """Replicate np.arange(start, stop, step) with pure Python.

    Used for despacito gradual frequency ramping (1 MHz steps).
    Follows ThreadRunExperiment16 semantics exactly:
        ``np.arange(cur + sign * 1, target, sign * 1)``
    Returns a list of intermediate frequencies in MHz that
    progressively approach *stop* but do not include it
    (np.arange excludes the endpoint).
    """
    result = []
    t = start
    if step > 0:
        while t < stop:
            result.append(t)
            t += step
    elif step < 0:
        while t > stop:
            result.append(t)
            t += step
    return result


def _parse_resp_freq(resp: str) -> float:
    """解析频率回读（纯数字 = Hz；带单位后缀如 '6.8 MHz' 亦兼容）。"""
    s = (resp or "").strip()
    if not s:
        return 0.0
    m = _NUM_RE.match(s)
    if m is None:
        raise ValueError(f"EOM adapter: 无法解析频率回读 {resp!r}")
    num = float(m.group(1))
    u = m.group(2).upper()
    return num * _FREQ_UNIT_FACTORS.get(u, 1.0)


def _parse_resp_float(resp: str) -> float:
    s = (resp or "").strip()
    if not s:
        return 0.0
    m = _NUM_RE.match(s)
    if m is None:
        raise ValueError(f"EOM adapter: 无法解析数值回读 {resp!r}")
    return float(m.group(1))


# ---------------------------------------------------------------------------
# _EOMSocketBackend — sim 感知 + 行协议 + ack 排空的 socket 后端
# ---------------------------------------------------------------------------

class _EOMSocketBackend:
    """EOM 专用 TCP socket 后端（持久连接）。

    满足 bridge.connection.ConnectionBackend Protocol 表面
    （is_open/open/close/write/read/query）。

    与 bridge.connection.SocketBackend 的两点差异（本文件自带、不改现有代码）：
    1. 用 socket.create_connection() 建连——sim/wiring.py 对该函数做了
       monkey-patch：(ip, port) 命中 instrument_registry 路由时重定向到
       本机 ScpiTCPServer；未接线（hardware）时原样连真机。
    2. 行协议：每条命令以 \\n 结尾；write() 后以短超时排空 sim 服务端的
       "OK" 应答行（真机无应答则超时即过），保证后续 query 读到的第一行
       就是真正的回包。
    """

    __slots__ = ("ip", "port", "timeout", "ack_timeout",
                 "_sock", "_buf", "_lock")

    def __init__(self, ip: str, port: int,
                 timeout: float = 5.0, ack_timeout: float = 0.1) -> None:
        self.ip = str(ip)
        self.port = int(port)
        self.timeout = float(timeout)
        self.ack_timeout = float(ack_timeout)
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
            # create_connection = sim wiring 的 monkey-patch 挂点
            self._sock = socket.create_connection(
                (self.ip, self.port), timeout=self.timeout
            )
            self._buf = b""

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

        t82 R2：连接失效（10053/10054/peer closed）→ 自动重连一次+重试一次。
        """
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"EOMSocketBackend[{self.ip}:{self.port}]: not open"
                )
            run_with_reconnect(self, self._write_once, data,
                               log_tag=f" EOM[{self.ip}:{self.port}]")

    def _write_once(self, data: str) -> None:
        cmd = str(data).rstrip("\r\n")
        self._sock.sendall(cmd.encode("ascii") + b"\n")  # type: ignore[union-attr]
        # 排空 ack（sim ScpiTCPServer 每写回 'OK'；首条命令会回两个 'OK'）。
        # 真机通常无 ack：ack_timeout 超时即过，仅增加少量固定时延。
        self._drain_ack()

    def query(self, cmd: str, timeout: Optional[float] = None) -> str:
        """发一条查询命令，返回第一个非 'OK' 应答行（可能是空串=设备无回包）。

        t82 R2：连接失效自动重连一次+重试一次（同 write）。
        """
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"EOMSocketBackend[{self.ip}:{self.port}]: not open"
                )
            return run_with_reconnect(self, self._query_once, cmd, timeout,
                                      log_tag=f" EOM[{self.ip}:{self.port}]")

    def _query_once(self, cmd: str, timeout: Optional[float] = None) -> str:
        self._sock.sendall(  # type: ignore[union-attr]
            str(cmd).rstrip("\r\n").encode("ascii") + b"\n"
        )
        t = self.timeout if timeout is None else float(timeout)
        while True:
            line = self._readline(t)
            if line is None:
                return ""  # 超时：无回包
            if line.strip().upper() == "OK":
                continue  # 跳过 ack / 首行命令的额外 OK
            return line

    def read(self, size: int = -1, timeout: Optional[float] = None) -> str:
        """读一行（行协议下的自然读取单位）。超时返空串。"""
        with self._lock:
            if not self.is_open():
                raise ConnectionError(
                    f"EOMSocketBackend[{self.ip}:{self.port}]: not open"
                )
            line = self._readline(self.timeout if timeout is None else float(timeout))
            return line if line is not None else ""

    # ----- 内部 -----

    def _drain_ack(self) -> None:
        """以 ack_timeout 连续读行，直到超时（把 'OK'/空行全部吃掉）。"""
        while True:
            line = self._readline(self.ack_timeout)
            if line is None:
                return

    def _readline(self, timeout: float) -> Optional[str]:
        """带缓冲读一行（\\n 终止，\\r 剥掉）。超时返 None；对端关闭抛异常。

        调用方必须已持锁。
        """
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
                        f"EOMSocketBackend[{self.ip}:{self.port}]: peer closed"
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
# _EOMAdapterBase — SetpointPort 公共实现
# ---------------------------------------------------------------------------

# t66 P0b-1：模块级 _PARAM_ALIASES 别名表已并入 _PARAMS 单表 aliases 字段
# （docs/param_spec_sheet.md：无独立别名表可漂移）


class _EOMAdapterBase(SetpointPort):
    """Keysight EOM 族适配器基类（频率/功率设定 + 持久连接复用）。

    子类只需声明 DEVICE_NAME / DEFAULT_IP / DEFAULT_PORT（+ 可选扩展参数）。
    """

    DEVICE_NAME: str = ""        # = instrument_registry.json 的 instrument name
    DEFAULT_IP: str = ""         # registry 缺失时的兜底地址
    DEFAULT_PORT: int = 5025
    # t66 P0b-1 设备说明书单表：规范名 → {别名/类型/单位/可时序}
    # 派生（bridge/ports.py DevicePort）：_declared_param_names/_supported_params/
    # _resolve_param/_timing_params/_param_meta；RamanEOM 子类扩展 modulation。
    # 旧 _BASE_PARAMS/_EXTRA_PARAMS/_SUPPORTED_PARAMS/模块级 _PARAM_ALIASES 已删。
    _PARAMS: Dict[str, dict] = {
        "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
        "power":     dict(aliases=("pow",), type="float", unit="dBm", timing=True),
    }
    # t118 S1：协议声明（单一事实源）——引擎按此重建 keysight_eom 命令表
    CMD_TABLE: str = "keysight_eom"
    COMMAND_PATTERNS: Any = PROTOCOLS["keysight_eom"]

    def __init__(
        self,
        ip: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 5.0,
        manager: Optional[Any] = None,
        ramp: bool = False,
        **kwargs: Any,
    ) -> None:
        """初始化 EOM 适配器。

        Args:
            ip:      覆盖设备 IP（缺省按 instrument_registry → 类默认）
            port:    覆盖设备端口（同上）
            timeout: socket 超时（秒）
            manager: ConnectionManager 实例（缺省用全局单例 get_manager()）
            ramp:    True 时频率设定走 despacito 渐进调频（每步 1 MHz）。
                     仅对 frequency 参数生效；power/modulation 仍直接设定。
                     默认 False，保持现有调用方行为不变。
        """
        if not self.DEVICE_NAME:
            raise TypeError("_EOMAdapterBase 不可直接实例化")
        reg_ip, reg_port = self._lookup_registry_address()
        self._ip: str = str(ip or reg_ip or self.DEFAULT_IP)
        self._port: int = int(port if port is not None
                              else (reg_port or self.DEFAULT_PORT))
        self._timeout = float(timeout)
        self._cm = manager if manager is not None else get_manager()
        self._ramp = bool(ramp)
        self._registered = False
        self._fallback_backend: Optional[_EOMSocketBackend] = None
        self._params: Dict[str, Any] = {}
        self._last_error: str = ""

    # ----- Port 身份 -----

    @property
    def device_name(self) -> str:
        """设备逻辑名（与 instrument_registry.json 一致）。"""
        return self.DEVICE_NAME

    @property
    def name(self) -> str:
        return self.DEVICE_NAME

    @property
    def address(self) -> Tuple[str, int]:
        return (self._ip, self._port)

    # ----- 生命周期（SetpointPort ABC） -----

    def open(self) -> None:
        """建立/复用持久连接。幂等：已连接则 no-op。

        通过 ConnectionManager 注册并持有 _EOMSocketBackend：
        - 连接建立后挂到 manager 的连接条目上，后续一切 get()/open()/
          status_all()/close()/close_all() 都复用这条连接；
        - ConnectionManager 内部结构不可用时退化为适配器自持后端
          （仍然持久复用，仅不进全局池）。
        """
        self._last_error = ""
        self._ensure_registered()
        entry = self._get_entry()
        try:
            if entry is not None:
                backend = entry.backend
                if isinstance(backend, _EOMSocketBackend):
                    if not backend.is_open():
                        backend.open()
                else:
                    # 条目里是别的后端（如默认 SocketBackend 或失败残留）→
                    # 换成本适配器的 sim 感知后端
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
                "params": dict(self._params),
            },
        )

    # ----- SetpointPort ABC：set / get -----

    def set(self, param: str, value: Union[float, int, str], unit: str = "") -> None:
        """设定参数值（自动开连接）。

        Args:
            param: 统一参数名（"frequency"/"freq"、"power"；Raman 另有
                   "modulation"/"mod"）
            value: 参数值。frequency 规范单位 Hz；power 规范单位 dBm；
                   modulation 取 ON/OFF（或 1/0、True/False）
            unit:  附加单位提示（"Hz"/"kHz"/"MHz"/"GHz"；power 仅接受
                   ""/"dBm"）。缺省时按规范单位解释。
        Raises:
            ValueError: 参数名/值/单位非法
            ConnectionError: 连接失败
        """
        key = self._resolve_param(param)
        self.open()
        try:
            if key == "frequency":
                hz = _to_hz(value, unit)
                mhz_target = hz / 1e6
                if self._ramp:
                    # Despacito 渐进调频：读当前频率，按 1 MHz 步进到目标
                    try:
                        resp_freq = self._query(":FREQ?")
                        cur_hz = _parse_resp_freq(resp_freq)
                    except Exception:
                        # 回读失败 → 无起始值，退化为直接设定
                        cur_hz = 0.0
                    cur_mhz = cur_hz / 1e6
                    diff = mhz_target - cur_mhz
                    if abs(diff) > 1.0 and diff != 0.0:
                        sign = 1 if diff > 0 else -1
                        step = 1.0  # 固定 1 MHz 步长（与 ThreadRunExperiment16 一致）
                        start = cur_mhz + sign * step
                        stop = mhz_target
                        for mid in _despacito_step(start, stop, sign * step):
                            cmd = f":FREQ {_fmt_num(mid)}MHz"
                            self._write(cmd)
                    # 发送最终目标（含 despacito 中间步骤后，总是要发终值的）
                    cmd = f":FREQ {_fmt_num(mhz_target)}MHz"
                    self._write(cmd)
                    self._params["frequency"] = hz
                else:
                    cmd = f":FREQ {_fmt_num(mhz_target)}MHz"
                    self._write(cmd)
                    self._params["frequency"] = hz
            elif key == "power":
                u = (unit or "").upper()
                if u not in ("", "DBM"):
                    raise ValueError(
                        f"{self.DEVICE_NAME}: power 仅支持 dBm（收到 {unit!r}）"
                    )
                dbm = float(value)
                cmd = f":POW {_fmt_num(dbm)}"
                self._write(cmd)
                self._params["power"] = dbm
            elif key == "modulation":
                state = _to_on_off(value)
                cmd = f":SOUR:AM:STATe {state}"
                self._write(cmd)
                self._params["modulation"] = state
            else:  # pragma: no cover — _resolve_param 已拦截
                raise ValueError(f"{self.DEVICE_NAME}: unknown param {param!r}")
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise

    def get(self, param: str, unit: str = "") -> Union[float, int, str]:
        """读取参数当前值（设备回读；规范单位返回）。

        frequency → Hz（unit="MHz" 等可换算）；power → dBm；
        modulation → 设备回读，空回包（sim 引擎未建模 AM）时退回本地缓存。
        """
        key = self._resolve_param(param)
        self.open()
        try:
            if key == "frequency":
                resp = self._query(":FREQ?")
                return _from_hz(_parse_resp_freq(resp), unit)
            if key == "power":
                resp = self._query(":POW?")
                return _parse_resp_float(resp)
            # modulation
            resp = self._query(":SOUR:AM:STATe?")
            s = (resp or "").strip().upper()
            if s in ("ON", "OFF", "1", "0"):
                return "ON" if s in ("ON", "1") else "OFF"
            # sim 引擎 keysight_eom_table 未建模 AM → 回读为空，退回缓存
            return self._params.get("modulation", "")
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            raise

    # ----- 扩展 -----

    def register_instance(self) -> None:
        """注册到全局 Port 注册表（open() 成功时也会自动注册）。"""
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        return (f"{type(self).__name__}(device_name={self.DEVICE_NAME!r}, "
                f"ip={self._ip!r}, port={self._port})")

    # ----- 内部 -----

    def _resolve_param(self, param: str) -> str:
        """参数名解析（t66：声明入 _PARAMS 单表，派生走 DevicePort 基类）。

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

    def _make_backend(self) -> _EOMSocketBackend:
        return _EOMSocketBackend(self._ip, self._port, timeout=self._timeout)

    def _ensure_registered(self) -> None:
        """幂等注册到 ConnectionManager（公开 API）。"""
        if not self._registered:
            self._cm.register(
                name=self.DEVICE_NAME,
                backend_type="socket",
                config={"ip": self._ip, "port": self._port},
            )
            self._registered = True

    def _get_entry(self) -> Optional[Any]:
        """取 ConnectionManager 中本设备的连接条目。

        ConnectionManager 未暴露按名取条目的公开方法（get() 会触发默认后端
        的 open），这里只读访问其内部字典；结构变化时返回 None，适配器退回
        自持后端模式。这是本模块与 ConnectionManager 之间唯一的内部耦合点。
        """
        entries = getattr(self._cm, "_entries", None)
        if isinstance(entries, dict):
            return entries.get(self.DEVICE_NAME)
        return None

    def _active_backend(self) -> Optional[_EOMSocketBackend]:
        entry = self._get_entry()
        if entry is not None and isinstance(entry.backend, _EOMSocketBackend):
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
        """从 sim/instrument_registry.json 读本设备的 ip/port（只读）。

        失败（文件缺失/无条目）时返回 (None, None)，由类默认兜底。
        """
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
# 三个具体适配器
# ---------------------------------------------------------------------------

class BlueEOMAdapter(_EOMAdapterBase):
    """蓝光 EOM 适配器（对应 configBlueEOM / configBlueamp）。

    设备名：BlueEOM；地址：192.168.1.19:5025（registry 一致）。
    参数：frequency（Hz）、power（dBm）。
    """
    DEVICE_NAME = "BlueEOM"
    DEFAULT_IP = "192.168.1.19"
    DEFAULT_PORT = 5025
    # t118 S2：连接说明书（单一事实源，替代 registry 条目；spec/引擎/wiring 派生）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.19", port=5025, channel=None),
    )


class RedEOMAdapter(_EOMAdapterBase):
    """红光 EOM 适配器（对应 configRedEOM / configRedamp）。

    设备名：RedEOM；地址：192.168.1.45:5025（registry 一致）。
    参数：frequency（Hz）、power（dBm）。
    """
    DEVICE_NAME = "RedEOM"
    DEFAULT_IP = "192.168.1.45"
    DEFAULT_PORT = 5025
    # t118 S2：连接说明书（单一事实源，替代 registry 条目）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.45", port=5025, channel=None),
    )


class RamanEOMAdapter(_EOMAdapterBase):
    """Raman EOM 适配器（对应 configRamanEOM / configRamanamp）。

    设备名：RamanEOM；地址：192.168.1.16:2000
    （以 instrument_registry.json 为准；旧代码幅度路径 :5025 合并入 :2000）。
    参数：frequency（Hz）、power（dBm）、modulation（ON/OFF）。

    注意：modulation 命令 `:SOUR:AM:STATe` 目前不在 sim 命令表
    keysight_eom_table 内 → sim 下记录为 UNMATCHED（已知命令表缺口，
    需命令表侧补充，不在本适配器职责内）。
    """
    DEVICE_NAME = "RamanEOM"
    DEFAULT_IP = "192.168.1.16"
    DEFAULT_PORT = 2000
    # t118 S2：连接说明书（单一事实源；RamanEOM 走 :2000——与旧 registry 一致）
    DEVICE_META = dict(
        connection=dict(driver="socket", ip="192.168.1.16", port=2000, channel=None),
    )
    # t66：基类 frequency/power + modulation（旧版 paramInstru "Raman modulation"
    # 即 SL 时序键——timing=True；ON/OFF 枚举，GUI 渲染 combobox）
    _PARAMS: Dict[str, dict] = {
        **_EOMAdapterBase._PARAMS,
        "modulation": dict(aliases=("mod",), type="enum",
                           options=("ON", "OFF"), timing=True),
    }
    # t85 P4e：复合操作声明——旧 "Raman" 行（[freq_MHz, amp_dBm] 双参复合）
    # 与 "Raman modulation"（值归一化 1/0/on/off → ON/OFF）收编进声明体系。
    _COMPOSITE_OPS: Dict[str, dict] = {
        "Raman": dict(method="set_frequency_power",
                      value_arg="freq_power_pair",
                      convert=["MHz_Hz", "dBm"]),
        "Raman modulation": dict(method="set_modulation", value_arg="value"),
    }

    def set_frequency_power(self, freq_power_pair) -> None:
        """[t85 复合] 旧 "Raman" 行：pair=[freq_MHz, amp_dBm] → bridge 双参。"""
        if not freq_power_pair or len(freq_power_pair) < 2:
            return
        self.set("frequency", float(freq_power_pair[0]))
        self.set("power", float(freq_power_pair[1]))

    def set_modulation(self, value) -> None:
        """[t85 复合] 旧 "Raman modulation"：归一化 1/0/on/off → ON/OFF。"""
        s = str(value).strip().lower()
        if s in {"on", "1", "true", "yes"}:
            self.set("modulation", "ON")
        elif s in {"off", "0", "false", "no"}:
            self.set("modulation", "OFF")
