"""
scpi_engine
===========

通用 SCPI 模拟引擎。Phase 2 第一环（t4 daq-faker）。

设计：
- **命令表驱动**：每设备一张表（list[PatternSpec]），pattern 是正则，
  action 是 {record, respond, capture} 之一或组合。
- **设备状态**：每设备维护 {freq, amp, voltage, waveform_name, delay[...], ...}
  字典，query 从状态取值，write 更新状态。
- **双端点**：
    (a) 进程内 API `Engine.handle(name, cmd)` / `Engine.query(name, cmd)`
    (b) TCP server（socketserver 线程，多客户端）
- **未匹配命令** 记 warning + 返标准 OK（"OK" 或 ""），模拟真机宽容行为。
- **波形捕获**：capture 类 action 把波形数据（WVNM/WAVEDATA/seq/...）落
  盘到 sim_output/waveforms/{device}_{ts}.{ext}，由 t5 接线层使用。

与 t1 的关系：
- 本模块**不**直接绑 visa stub（t5 的活）。
- 仅暴露 Engine 类，让 t5 把 `StubInstrument.write` / `.query` 路由过来。

用法（最小）：
    from ctrl.sim.scpi_engine import Engine, PatternSpec, ActionKind
    eng = Engine()
    eng.register("MWCarrier", [
        PatternSpec.make(r"^FREQ\\s+(?P<freq>[-+0-9.eE]+)$", ActionKind.RECORD,
                    state_key="freq", parser=lambda m: float(m["freq"])),
        PatternSpec.make(r"^FREQ\\?$", ActionKind.RESPOND,
                    responder=lambda state, m: str(state.get("freq", 0.0))),
    ], state={"freq": 0.0})
    eng.write("MWCarrier", "FREQ 100e6")
    assert eng.query("MWCarrier", "FREQ?") == "100000000.0"
    eng.get_state("MWCarrier")  # {"freq": 100000000.0, ...}
"""

from __future__ import annotations

import json
import os
import re
import socket
import socketserver
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple, Union


# -----------------------------------------------------------------------------
# Action 类型
# -----------------------------------------------------------------------------
class ActionKind(str, Enum):
    RECORD = "record"     # 写命令：解析 → 写入状态
    RESPOND = "respond"   # 读命令：从状态取值并回包
    CAPTURE = "capture"   # 写命令：把数据落盘到 sim_output/waveforms/
    LOG = "log"           # 写命令：仅记日志（默认行为兜底）


# -----------------------------------------------------------------------------
# PatternSpec — 一条命令规则
# -----------------------------------------------------------------------------
@dataclass
class PatternSpec:
    """一条 SCPI 命令规则。

    pattern：re.Pattern（编译后），用 `^...$` 包裹。
    kind：动作类型。
    state_key：RECORD 时写入 state 的字段名（None 表示不写 state）。
    parser：把 re.Match 转成要写入 state 的 Python 值（默认取第一个 group）。
    responder：RESPOND 时根据 state + re.Match 返字符串回包。
    capture_ext：CAPTURE 时落盘文件扩展名（如 ".csv" / ".bin" / ".wv"）。
    capture_field：CAPTURE 时从 re.Match 哪个 group 取数据；或从 state 取
    说明：上述 4 个回调里任意一个为 None 时该动作 skip。
    """
    pattern: re.Pattern
    kind: ActionKind
    state_key: Optional[str] = None
    parser: Optional[Callable[[re.Match], Any]] = None
    responder: Optional[Callable[[Dict[str, Any], re.Match], str]] = None
    capture_ext: str = ".bin"
    capture_field: Optional[str] = None  # None 表示取整条 re.Match.group(0)
    # 写命令存 write_log 时是否用 match.group(0)（默认 True）；否则用 raw
    use_match_as_log: bool = True

    @classmethod
    def make(cls, pattern_str: str, kind: ActionKind,
             flags: int = re.IGNORECASE, **kwargs) -> "PatternSpec":
        return cls(pattern=re.compile(pattern_str, flags=flags), kind=kind, **kwargs)


# -----------------------------------------------------------------------------
# Device — 引擎内的"设备"
# -----------------------------------------------------------------------------
@dataclass
class Device:
    name: str
    table: List[PatternSpec] = field(default_factory=list)
    state: Dict[str, Any] = field(default_factory=dict)
    # 命令历史（每条 dict，含 ts / kind / cmd / matched / response / captured_path）
    log: List[Dict[str, Any]] = field(default_factory=list)
    # 波形捕获目录（CAPTURE 落盘用）
    waveform_dir: Optional[str] = None
    # 设备元数据（地址 / driver / scpi_family ...）
    meta: Dict[str, Any] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def match(self, cmd: str) -> Tuple[Optional[PatternSpec], Optional[re.Match]]:
        for spec in self.table:
            m = spec.pattern.match(cmd)
            if m:
                return spec, m
        return None, None


# -----------------------------------------------------------------------------
# Engine — 进程内 SCPI 模拟器主类
# -----------------------------------------------------------------------------
class Engine:
    """进程内 SCPI 模拟器入口。

    多线程安全（device 各自持锁）。
    默认提供 UNMATCHED fallback：写命令返 "OK"，读命令返 ""。
    """
    def __init__(self, waveform_root: Optional[str] = None) -> None:
        self._devices: Dict[str, Device] = {}
        self._global_lock = threading.RLock()
        self._unmatched_writes: int = 0
        self._unmatched_queries: int = 0
        self._waveform_root = waveform_root or os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "sim_output", "waveforms"
        )
        os.makedirs(self._waveform_root, exist_ok=True)

    # ------------------------------ 注册 ------------------------------ #
    def register(self, name: str, table: List[PatternSpec],
                 state: Optional[Dict[str, Any]] = None,
                 waveform_dir: Optional[str] = None,
                 meta: Optional[Dict[str, Any]] = None) -> Device:
        with self._global_lock:
            if name in self._devices:
                raise ValueError(f"Device {name!r} already registered")
            d = Device(
                name=name,
                table=list(table),
                state=dict(state or {}),
                waveform_dir=waveform_dir or os.path.join(self._waveform_root, name),
                meta=dict(meta or {}),
            )
            os.makedirs(d.waveform_dir, exist_ok=True)
            self._devices[name] = d
            return d

    def unregister(self, name: str) -> None:
        with self._global_lock:
            self._devices.pop(name, None)

    def has(self, name: str) -> bool:
        return name in self._devices

    def get(self, name: str) -> Device:
        if name not in self._devices:
            raise KeyError(f"Device {name!r} not registered")
        return self._devices[name]

    def names(self) -> List[str]:
        return list(self._devices.keys())

    # ------------------------------ 写命令 ------------------------------ #
    def write(self, name: str, cmd: str) -> str:
        """对某设备发写命令。返回 ""（模拟真机不回包）。"""
        d = self.get(name)
        with d._lock:
            spec, m = d.match(cmd)
            entry: Dict[str, Any] = {
                "ts": time.time(),
                "kind": "write",
                "cmd": cmd,
                "matched": spec is not None,
            }
            if spec is None or m is None:
                # 未匹配：fallback 行为
                self._unmatched_writes += 1
                entry["warn"] = "UNMATCHED"
                d.log.append(entry)
                return ""

            if spec.kind in (ActionKind.RECORD, ActionKind.LOG):
                if spec.parser is not None:
                    try:
                        val = spec.parser(m)
                    except Exception as e:
                        entry["parse_error"] = str(e)
                    else:
                        # 1) 显式 state_key（最高优先级）
                        if spec.state_key is not None:
                            d.state[spec.state_key] = val
                            entry["state_key"] = spec.state_key
                            entry["state_value"] = val
                        # 2) 自动派生 key：如果 parser 返 dict，按 key 写
                        elif isinstance(val, dict):
                            d.state.update(val)
                            entry["state_value"] = val
                        # 3) parser 返简单值 + 有 'ch' group → "<prefix>_ch<N>"
                        elif "ch" in m.groupdict():
                            # 用 pattern 里的命令 token（如 BSWV/SWWV/OUTP/BursTWaVe/ARWV）
                            # 派生前缀
                            prefix = _derive_prefix(cmd)
                            auto_key = f"{prefix}_ch{m['ch']}"
                            d.state[auto_key] = val
                            entry["state_key"] = auto_key
                            entry["state_value"] = val
                        # 4) 兜底：写 value
                        else:
                            d.state["value"] = val
                            entry["state_key"] = "value"
                            entry["state_value"] = val
            elif spec.kind == ActionKind.CAPTURE:
                # 落盘
                field_name = spec.capture_field
                data = m.group(field_name) if field_name else m.group(0)
                path = self._capture(d, cmd, data, spec.capture_ext)
                entry["captured_path"] = path

            d.log.append(entry)
            return ""

    def _capture(self, d: Device, cmd: str, data: Any, ext: str) -> str:
        ts = time.strftime("%Y%m%d_%H%M%S")
        uid = uuid.uuid4().hex[:8]
        fname = f"{d.name}_{ts}_{uid}{ext}"
        path = os.path.join(d.waveform_dir, fname)
        if isinstance(data, (bytes, bytearray)):
            with open(path, "wb") as fh:
                fh.write(data)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(str(data))
        return path

    # ------------------------------ 读命令 ------------------------------ #
    def query(self, name: str, cmd: str) -> str:
        """对某设备发读命令。返回字符串回包。"""
        d = self.get(name)
        with d._lock:
            spec, m = d.match(cmd)
            entry: Dict[str, Any] = {
                "ts": time.time(),
                "kind": "query",
                "cmd": cmd,
                "matched": spec is not None,
            }
            response = ""
            if spec is None or m is None:
                self._unmatched_queries += 1
                entry["warn"] = "UNMATCHED"
                response = ""
            else:
                if spec.kind == ActionKind.RESPOND and spec.responder is not None:
                    try:
                        response = spec.responder(d.state, m)
                    except Exception as e:
                        entry["responder_error"] = str(e)
                        response = ""
            entry["response"] = response
            d.log.append(entry)
            return response

    # ------------------------------ 观测 ------------------------------ #
    def get_state(self, name: str) -> Dict[str, Any]:
        d = self.get(name)
        with d._lock:
            return dict(d.state)

    def get_command_log(self, name: str) -> List[Dict[str, Any]]:
        d = self.get(name)
        with d._lock:
            return list(d.log)

    def get_captured_paths(self, name: str) -> List[str]:
        d = self.get(name)
        with d._lock:
            return [e.get("captured_path", "") for e in d.log if "captured_path" in e]

    def clear_command_log(self, name: Optional[str] = None) -> None:
        if name is None:
            for d in self._devices.values():
                with d._lock:
                    d.log.clear()
        else:
            d = self.get(name)
            with d._lock:
                d.log.clear()

    def clear_state(self, name: Optional[str] = None) -> None:
        if name is None:
            for d in self._devices.values():
                with d._lock:
                    d.state.clear()
        else:
            d = self.get(name)
            with d._lock:
                d.state.clear()

    def summary(self) -> Dict[str, Any]:
        return {
            "devices": list(self._devices.keys()),
            "unmatched_writes": self._unmatched_writes,
            "unmatched_queries": self._unmatched_queries,
            "waveform_root": self._waveform_root,
        }


# -----------------------------------------------------------------------------
# 解析辅助：常见 SCPI 数值
# -----------------------------------------------------------------------------
def parse_freq(s: str) -> float:
    """FREQ 100e6 / FREQ 100MHz / FREQ 100000000Hz / FREQ 100.0 都接受，返 Hz。

    t72 修复：补 HZ/UHZ 后缀——siglent FRQ 命令实发 "FRQ,1420000000Hz"（regex
    把单位并进 val 组），旧实现后缀表缺 HZ → float("…Hz") 抛 ValueError →
    engine 记 parse_error 静默丢值（matched=True 但状态从未写入）。
    顺序敏感：GHZ/MHZ/KHZ/UHZ 须先于 HZ 判定（"1000UHZ" 也 endswith HZ）。
    """
    s = s.strip() if isinstance(s, str) else ""
    if not s:
        return 0.0  # R1 fix: 空输入/None 不抛 ValueError
    mul = 1.0
    s_up = s.upper()
    for suffix, factor in [("GHZ", 1e9), ("MHZ", 1e6), ("KHZ", 1e3),
                           ("UHZ", 1e-6), ("HZ", 1.0)]:
        if s_up.endswith(suffix):
            s = s[:-len(suffix)]
            mul = factor
            break
    return float(s) * mul


def parse_voltage(s: str) -> float:
    s = s.strip() if isinstance(s, str) else ""
    if not s:
        return 0.0  # R1 fix: 空输入/None 不抛 ValueError
    return float(s)


def parse_int(s: str) -> int:
    return int(float(s.strip()))


def _derive_prefix(cmd: str) -> str:
    """从 SCPI 命令 token 派生 state key 前缀。"""
    # 截掉开头的冒号
    s = cmd.lstrip(":")
    # 取第一段（如 "SOURce1" / "C1" / "OUTPut1" / "SOURce"）
    head = s.split()[0] if s.split() else s
    # 取数字前的字母（去掉通道号）
    import re as _re
    m = _re.match(r"^([A-Za-z]+)", head)
    base = m.group(1).lower() if m else head.lower()
    # 对 SOURce / OUTPut / C 这种带通道的，截掉数字段
    if "bswv" in s.lower(): return "amp"  # Siglent 模式：BSWV 单独前缀
    # 简化处理：用命令里第一个大写 token（去掉 ch#）
    tokens = _re.findall(r"[A-Za-z]+", s)
    # Siglent 风格 C1:BSWV / C1:SWWV / C1:OUTP / C1:BursTWaVe / C1:ARWV
    for t in tokens:
        if t.upper() in ("BSWV", "SWWV", "OUTP", "BURSTWAVE", "ARWV", "WVDT"):
            return t.lower()
    # Keysight SOURce/OUTPut 风格：后跟 SOURce*:FUNC/POW/PHAS/FREQ/SWEep 等
    # 派生命令子项作为 key 前缀
    head_tokens = tokens[1:] if len(tokens) > 1 else tokens
    if head_tokens:
        # 取第一个非通用 token
        for t in head_tokens:
            if t.upper() in ("FUNCtion", "FREQuency", "POWer", "PHASe", "OUTPut",
                              "SWEep", "FUNC", "FREQ", "POW", "PHAS", "VOLTage",
                              "VOLT", "LEVel", "IMMediate", "AMPlitude", "OFFSet",
                              "BB", "ARBitrary", "WAVeform", "TRIGger", "STATe",
                              "STARt", "STOP", "CENTer", "SPAN", "CW", "TIME",
                              "SOURce", "OUTPut", "EDGE", "TRST", "SWMD", "DIR",
                              "WVTP", "STATE", "BSWV", "SWWV", "OUTP", "ARWV",
                              "WVDT"):
                continue
            return t.lower()
        # 兜底：用 head_tokens[0] 小写
        return head_tokens[0].lower()
    return "value"


# -----------------------------------------------------------------------------
# TCP server — 接受 (host, port) 上连接，逐行 SCPI 字符串（无 \n 结束也兼容）
# -----------------------------------------------------------------------------
class _ScpiTCPHandler(socketserver.BaseRequestHandler):
    """每个连接一个线程，循环 readline 直到对端关闭。

    协议：每行一条 SCPI 命令；以 `?` 结尾视为 query，回包 + 换行；
    否则视为 write，回空行。
    """
    engine: Engine = None  # 由 server 注入
    # t72：5.0 → 600.0。适配器按"持久连接"设计（ConnectionManager 复用），
    # 旧 5s 空闲即关连接 → 长会话里下一次 sendall 打在死 socket 上抛
    # WinError 10053（生产路径冒烟复现坐实；亦为用户"重启后仍偶发 10053"
    # 的残余风险面）。半开连接的线程回收由 daemon 线程兜底，600s 足够。
    timeout: float = 600.0  # 连接内空闲超时（秒）

    def handle(self) -> None:
        engine: Engine = self.engine
        self.request.settimeout(self.timeout)
        # 设备名由第一行声明（避免多设备共用端口时混淆）
        # 协议：首行 "DEVICE <name>"（必发）；其后每行是 SCPI 命令
        device_name: Optional[str] = None
        try:
            first = self._readline()
            if first is None:
                return
            if first.startswith("DEVICE "):
                device_name = first[len("DEVICE "):].strip()
                if not engine.has(device_name):
                    self.request.sendall(b"ERR UNKNOWN_DEVICE\n")
                    return
            else:
                # 兼容：首行直接是命令 → 默认设备（需 server 已设 default_device）
                device_name = getattr(self.server, "default_device", None)
                if device_name is None:
                    self.request.sendall(b"ERR NEED_DEVICE\n")
                    return
                # 把首行当命令
                self._dispatch(device_name, first)
            self.request.sendall(b"OK\n")
            while True:
                line = self._readline()
                if line is None:
                    break
                if not line.strip():
                    continue
                self._dispatch(device_name, line)
        except (ConnectionError, socket.timeout):
            pass
        except Exception as e:
            try:
                self.request.sendall(f"ERR {e}\n".encode("utf-8", errors="replace"))
            except Exception:
                pass

    def _readline(self) -> Optional[str]:
        buf = bytearray()
        try:
            while True:
                ch = self.request.recv(1)
                if not ch:
                    return None
                if ch == b"\n":
                    break
                if ch != b"\r":
                    buf.extend(ch)
                if len(buf) > 65536:
                    return buf.decode("utf-8", errors="replace")
        except socket.timeout:
            return None
        return buf.decode("utf-8", errors="replace")

    def _dispatch(self, device_name: str, line: str) -> None:
        line = line.strip()
        if not line:
            return
        try:
            if line.endswith("?"):
                resp = self.engine.query(device_name, line)
                if resp == "":
                    self.request.sendall(b"\n")
                else:
                    self.request.sendall(resp.encode("utf-8", errors="replace") + b"\n")
            else:
                self.engine.write(device_name, line)
                self.request.sendall(b"OK\n")
        except KeyError:
            self.request.sendall(b"ERR UNKNOWN_DEVICE\n")


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class ScpiTCPServer:
    """便捷封装：start() 后台跑 TCP server，stop() 关停。"""
    def __init__(self, engine: Engine, host: str = "127.0.0.1", port: int = 0,
                 default_device: Optional[str] = None,
                 request_handler_cls=_ScpiTCPHandler) -> None:
        self.engine = engine
        self.host = host
        self.port = port
        self.default_device = default_device
        self.request_handler_cls = request_handler_cls
        self._server: Optional[_ThreadingTCPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> int:
        # 注入 engine 到 handler 类
        self.request_handler_cls.engine = self.engine
        self._server = _ThreadingTCPServer(
            (self.host, self.port), self.request_handler_cls
        )
        if self.default_device is not None:
            self._server.default_device = self.default_device
        # 如果 port=0，让 OS 分配；用 server.server_address 拿
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever, name=f"ScpiTCPServer-{self.port}",
            daemon=True
        )
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "ScpiTCPServer":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


# -----------------------------------------------------------------------------
# 简易 TCP 客户端（自测用）
# -----------------------------------------------------------------------------
class ScpiTCPClient:
    def __init__(self, host: str, port: int, device: str, timeout: float = 5.0) -> None:
        self.host = host
        self.port = port
        self.device = device
        self.timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._buf = b""

    def __enter__(self) -> "ScpiTCPClient":
        self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self._sock.sendall(f"DEVICE {self.device}\n".encode("ascii"))
        # 读 OK
        self._readline()
        return self

    def __exit__(self, *exc) -> None:
        try:
            if self._sock is not None:
                self._sock.close()
        except Exception:
            pass

    def _readline(self) -> str:
        while b"\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise ConnectionError("server closed")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode("utf-8", errors="replace")

    def write(self, cmd: str) -> str:
        self._sock.sendall(cmd.encode("ascii") + b"\n")
        return self._readline()

    def query(self, cmd: str) -> str:
        self._sock.sendall(cmd.encode("ascii") + b"\n")
        return self._readline()
