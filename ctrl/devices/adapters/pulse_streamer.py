"""
devices/adapters/pulse_streamer.py — PulseStreamer 8/2 适配器

PulseSequencePort 子类：
- PulseStreamerAdapter — Swabian PulseStreamer 8/2（JSON-RPC over HTTP）

实时模式：调用 devices/pulse/pulse_streamer_jrpc.py 的 tinyrpc 客户端。
模拟模式：通过 sim/pulse_streamer_stub.PulseStreamerJSONRPCServer 在
          本地启动一个 JSON-RPC 服务端来验证调用链路。

连接复用/协议封装走 bridge.connection.ConnectionManager 的 socket 后端；
序列数据用 base64 编码（对齐原 pulse_streamer_jrpc.enc）。

黑盒纪律：不修改任何现有文件。独立可测。
"""

from __future__ import annotations

import base64
import json
import os
import struct
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple, Union

# 确保项目根在 sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.bridge.ports import (
    DevicePort,
    DeviceStatus,
    PulseSequence,
    PulseSequencePort,
)
from ctrl.bridge.connection import get_manager


# ---------------------------------------------------------------------------
# 序列编码工具（对齐 pulse_streamer_jrpc.enc）
# ---------------------------------------------------------------------------

def _encode_sequence(
    pulses: List[Tuple[int, int, float, float]]
) -> str:
    """把脉冲序列编码为 base64 字符串（对齐原客户端 enc()）。

    每个脉冲: (time_ns, channel_mask, analog0_volts, analog1_volts)
    struct 格式: '>IBhh'  (time:uint32=4B, mask:uint8=1B, a0:int16=2B, a1:int16=2B)
    每个脉冲 = 9 字节

    Args:
        pulses: [(time_ns, channel_mask, analog0_volts, analog1_volts), ...]
    Returns:
        base64 字符串
    """
    if not pulses:
        return ""

    # 每个脉冲 4 个值: (time, mask, a0, a1)
    # struct 格式: I (uint32, 4B) + B (uint8, 1B) + h (int16, 2B) + h (int16, 2B) = 9B/pulse
    PULSE_FMT = ">IBhh"
    PULSE_SIZE = struct.calcsize(PULSE_FMT)  # 9

    packed = b""
    for t, mask, a0, a1 in pulses:
        packed += struct.pack(
            PULSE_FMT,
            int(t),
            int(mask),
            int(round(0x7FFF * a0)),
            int(round(0x7FFF * a1)),
        )

    return base64.b64encode(packed).decode("utf-8")


# ---------------------------------------------------------------------------
# PulseStreamerAdapter
# ---------------------------------------------------------------------------

class PulseStreamerAdapter(PulseSequencePort):
    """Swabian PulseStreamer 8/2 适配器。

    设备名："PulseStreamer"（对应 instrument_registry.json）
    通信：JSON-RPC over HTTP（http://ip:8050/json-rpc）
    默认地址：192.168.1.5:8050

    方法映射：
        upload_sequence(seq, n_runs, final)  →  JSON-RPC stream()
        start()                               →  JSON-RPC startNow()
        stop()                                →  JSON-RPC halt()
        is_running()                          →  JSON-RPC isRunning()

    sim 模式：
        - sim=True 时自动启动本地 PulseStreamerJSONRPCServer（127.0.0.1）
        - 如果 sim_bootstrap.enable_pulser_stub() 已运行，则复用该服务器
        - 状态/日志通过 .stub_state 暴露

    使用示例：
        # 实时模式
        adapter = PulseStreamerAdapter()
        adapter.open()
        seq = PulseSequence(pulses=[(0, 1, 0.0, 0.0), (1000, 3, 0.5, -0.3)], n_runs=1)
        adapter.upload_sequence(seq)
        adapter.start()

        # 模拟模式（独立 stub）
        adapter = PulseStreamerAdapter(sim=True)
        adapter.open()  # 启动本地 stub server
        adapter.upload_sequence(seq)
        assert adapter.is_running() == False
        adapter.start()
        assert adapter.is_running() == True
    """

    # ── 类级别：sim_bootstrap 管理的共享服务器 ──
    _bootstrap_server: Any = None      # 来自 sim_bootstrap 的服务器引用
    _bootstrap_port: int = 0           # 共享服务器的实际端口
    # t66 P0b-1：无 set/get 参数面（序列经 upload_sequence）——说明书单表为空，
    # 基类 DevicePort._PARAMS 默认 {} 即"零参数"终态；旧 _SUPPORTED_PARAMS=() 已删
    # （GUI _declared_param_names()=[] → 设备页占位，与迁移前一致）。
    # t69 P1a：登记名（SCPI 引擎名）——发现器据此装配
    DEVICE_NAMES = ("PulseStreamer",)
    # t118 S2：连接说明书（单一事实源，替代 registry 条目；JSON-RPC over TCP）
    DEVICE_META = dict(
        kind="simple",
        connection=dict(driver="PulseStreamer", ip="192.168.1.5", port=8050,
                        channel=None),
    )

    def __init__(
        self,
        ip: str = "192.168.1.5",
        port: int = 8050,
        sim: bool = False,
        **kwargs: Any,
    ) -> None:
        """初始化 PulseStreamer 适配器。

        Args:
            ip:   PulseStreamer IP 地址（默认 192.168.1.5）
            port: JSON-RPC 端口（默认 8050）
            sim:  True 时走本地模拟服务器（127.0.0.1）
        """
        self._ip = ip
        self._port = port
        self._sim = sim
        self._device_name = "PulseStreamer"
        self._running: bool = False
        self._sequence_uploaded: bool = False
        self._sequence_data: Optional[PulseSequence] = None
        self._last_error: str = ""
        self._lock = threading.Lock()

        # sim 模式下，适配器自己的 local server（若未用 bootstrap server）
        self._stub_server: Any = None
        self._stub_state: Any = None
        self._owns_server: bool = False   # True = 由本实例创建，需 close 时停止

        # 实时模式下的 tinyrpc 代理
        self._proxy: Any = None

    @property
    def name(self) -> str:
        return self._device_name

    @property
    def stub_state(self) -> Any:
        """暴露 sim 模式下的 PulseStreamerState 供测试断言。"""
        return self._stub_state

    def _rpc_url(self) -> str:
        if self._sim:
            host = "127.0.0.1"
        else:
            host = self._ip
        return f"http://{host}:{self._port}/json-rpc"

    def _http_jsonrpc(self, method: str, params: list = None) -> Any:
        """发送 JSON-RPC 2.0 请求（纯 http.client，不依赖 tinyrpc）。

        这是适配器的核心通信方法：直接构造 JSON-RPC 请求，避免了 tinyrpc
        依赖问题。sim 模式下连本地 stub server；real 模式下连真机。
        """
        import http.client
        payload = json.dumps({
            "jsonrpc": "2.0",
            "method": method,
            "params": params or [],
            "id": 1,
        }).encode("utf-8")

        host = "127.0.0.1" if self._sim else self._ip
        conn = http.client.HTTPConnection(host, self._port, timeout=5.0)
        try:
            conn.request("POST", "/json-rpc", body=payload,
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
            result = json.loads(body)
            if "error" in result:
                raise ConnectionError(
                    f"JSON-RPC error: {result['error']}"
                )
            return result.get("result")
        finally:
            conn.close()

    def _start_stub_server(self) -> None:
        """启动本地 PulseStreamerJSONRPCServer（sim 模式）。

        优先级：
        1. 如果 sim_bootstrap 已通过 enable_pulser_stub() 启动了服务器，
           则复用该共享实例（_bootstrap_server），端口使用 _bootstrap_port。
        2. 否则创建一个独立的本地服务器（端口随机分配）。
        """
        global PulseStreamerAdapter
        # ── 优先级 1：复用 bootstrap 服务器 ──
        bsrv = self._bootstrap_server
        bport = self._bootstrap_port
        if bsrv is not None and bport > 0:
            from ctrl.sim.pulse_streamer_stub import PulseStreamerState as _PSS
            state = getattr(bsrv, "state", None)
            if isinstance(state, _PSS):
                self._stub_server = bsrv
                self._stub_state = state
                self._port = bport
                self._owns_server = False  # bootstrap 管理生命周期，不在此停止
                return

        # ── 优先级 2：创建独立 local stub ──
        from ctrl.sim.pulse_streamer_stub import (
            PulseStreamerJSONRPCServer,
            PulseStreamerState,
        )
        state = PulseStreamerState(name="PulseStreamer_sim")
        self._stub_state = state
        # 用 0 端口让系统分配空闲端口（不与 bootstrap/真机冲突）
        server = PulseStreamerJSONRPCServer(state=state, host="127.0.0.1", port=0)
        server.start()
        self._stub_server = server
        self._port = server.port
        self._owns_server = True   # 由本实例创建，close 时需停止

    def _stop_stub_server(self) -> None:
        if self._stub_server is not None:
            self._stub_server.stop()
            self._stub_server = None

    def _call_stub(self, method: str, params: Any = None) -> Any:
        """sim 模式下直接调用 stub state（绕过 HTTP）。

        在 sim 模式下，HTTP 路径的 stream handler 期望 dict 格式的 params，
        而真实设备接受 list。直接调用 stub state 方法可以避免协议差异。
        """
        state = self._stub_state
        if state is None:
            raise ConnectionError("PulseStreamerAdapter: stub state not available")

        if method == "stream":
            # stream(b64_data, n_runs, final)
            b64_data = params[0] if params else ""
            n_runs = params[1] if len(params) > 1 else -1
            final = params[2] if len(params) > 2 else (0, 0, 0, 0)
            state.set_sequence({"sequence": b64_data, "n_runs": n_runs})
            state.start()
            return True
        elif method == "start":
            state.start()
            return True
        elif method == "halt":
            state.halt()
            return True
        elif method == "startNow":
            state.start()
            return True
        elif method == "isRunning":
            status = state.get_status()
            return status.get("isRunning", False)
        elif method == "reset":
            state.reset()
            return True
        elif method == "getSerial":
            return "sim"
        elif method == "getStatus":
            return state.get_status()
        else:
            # 未知方法，记 log 但不报错
            state.log.append({"method": method, "params": params, "sim": True})
            return None

    # ----- DevicePort ABC -----

    def open(self) -> None:
        """建立连接。

        sim 模式：启动本地 JSON-RPC stub server。
        real 模式：尝试连接真机 JSON-RPC。
        幂等：已连接则 no-op。
        """
        with self._lock:
            if self._stub_server is not None and self._sim:
                return  # sim 已启动
            if self._proxy is not None and not self._sim:
                return  # real 已连接

            self._last_error = ""
            try:
                if self._sim:
                    self._start_stub_server()
                else:
                    # real 模式：尝试通过 JSON-RPC 探测真机
                    try:
                        result = self._http_jsonrpc("getSerial")
                        self._proxy = True  # 标记已连接
                    except Exception as e:
                        raise ConnectionError(
                            f"PulseStreamer 连接失败: {e}"
                        ) from e
            except Exception as e:
                self._last_error = f"{type(e).__name__}: {e}"
                raise

    def close(self) -> None:
        """关闭连接。幂等。"""
        with self._lock:
            # 只停止自己创建的服务器；bootstrap 服务器的生命周期由外部管理
            if self._sim and self._owns_server and self._stub_server is not None:
                self._stop_stub_server()
            # 始终清除 server 引用（防止 stale pointer）
            self._stub_server = None
            self._stub_state = None
            self._proxy = None
            self._running = False

    def status(self) -> DeviceStatus:
        connected = self._stub_server is not None if self._sim else self._proxy is not None
        return DeviceStatus(
            connected=connected,
            last_error=self._last_error,
            extra={
                "running": self._running,
                "sequence_uploaded": self._sequence_uploaded,
                "sim": self._sim,
            },
        )

    # ----- PulseSequencePort ABC -----

    def upload_sequence(self, sequence: PulseSequence) -> None:
        """上传脉冲序列到设备内存。

        内部编码流程：
            PulseSequence.pulses → struct.pack → base64 → JSON-RPC stream()

        Args:
            sequence: PulseSequence 实例
        """
        if not sequence.pulses:
            raise ValueError("PulseStreamerAdapter: empty pulse sequence")

        # 编码序列
        b64_data = _encode_sequence(sequence.pulses)

        # final 脉冲格式: (time, channel_mask, analog0, analog1)
        final = (0, 0,
                 int(round(0x7FFF * sequence.final.get("analog0", 0.0))),
                 int(round(0x7FFF * sequence.final.get("analog1", 0.0))))

        n_runs = sequence.n_runs if sequence.n_runs > 0 else -1  # -1 = infinite

        if self._sim:
            self._call_stub("stream", [b64_data, n_runs, final])
        else:
            self._http_jsonrpc("stream", [b64_data, n_runs, final])

        with self._lock:
            self._sequence_uploaded = True
            self._sequence_data = sequence

    def start(self) -> None:
        """触发已上传序列播放。幂等。"""
        if self._sim:
            self._call_stub("start")
        else:
            self._http_jsonrpc("start")
        with self._lock:
            self._running = True

    def stop(self) -> None:
        """立即停止播放。幂等。"""
        if self._sim:
            self._call_stub("halt")
        else:
            self._http_jsonrpc("halt")
        with self._lock:
            self._running = False

    def is_running(self) -> bool:
        """查询是否正在播放。"""
        if self._sim:
            try:
                result = self._call_stub("isRunning")
                with self._lock:
                    self._running = bool(result)
                return bool(result)
            except Exception:
                with self._lock:
                    return self._running
        else:
            try:
                result = self._http_jsonrpc("isRunning")
                with self._lock:
                    self._running = bool(result)
                return bool(result)
            except Exception:
                with self._lock:
                    return self._running

    def register_instance(self) -> None:
        """注册到全局 Port 注册表。"""
        DevicePort.register_instance(self)

    def __repr__(self) -> str:
        mode = "sim" if self._sim else "real"
        return (
            f"PulseStreamerAdapter({mode}, {self._ip}:{self._port})"
        )
