"""
pulse_streamer_stub
===================

PulseStreamer 8/2 (Swabian Instruments) 的 JSON-RPC over HTTP 模拟器。
完整协议见 pulsestreamer/sequence.py + grpc 子模块（项目自带 vendored）。

**Phase 2 骨架版**：仅实现 set_constant / set_sequence / start / getStatus
/ reset / stream 等常用方法的 JSON-RPC handler，返回值结构对齐真机。

非真机事项（待 Phase 3 细化）：
- 序列对象（PulseSequence）只记日志（log），**不**实际触发任何 DO/AO。
- "stream" 模式简化为单次 set_sequence + start。
- 时序对齐（start() 与 fake PyDAQmx 的 PFI 触发）留给 t5/t6。

与 t1 关系：
- 本模块**不**替换项目 vendored pulsestreamer/（那是 import 用）。
- t5 接线层可以注册本 stub 到 pulsestreamer.findPulseStreamers()，
  让 GUI 启动时"发现"一台 sim 设备；或用 socket 重定向。
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple


# -----------------------------------------------------------------------------
# PulseStreamer 状态
# -----------------------------------------------------------------------------
class PulseStreamerState:
    def __init__(self, name: str = "PulseStreamer_sim") -> None:
        self.name = name
        self.constant: Dict[int, Tuple[int, int, int, int]] = {}  # ch -> (t, v, t, v)
        self.sequence: List[Dict[str, Any]] = []   # [{"t": ns, "mask": 0xFF, "value": 0x00}, ...]
        self.running: bool = False
        self.last_status: Dict[str, Any] = {
            "isRunning": False,
            "n_pulses_sent": 0,
        }
        self.log: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self.constant.clear()
            self.sequence.clear()
            self.running = False
            self.last_status = {"isRunning": False, "n_pulses_sent": 0}

    def set_constant(self, mask: int, value: int) -> None:
        with self._lock:
            self.constant = {"mask": mask, "value": value, "n_pulses": -1}
            self.log.append({"method": "setConstant", "mask": mask, "value": value})

    def set_sequence(self, sequence_dict: Dict[str, Any]) -> None:
        with self._lock:
            self.sequence = list(sequence_dict.get("sequence", []))
            self.log.append({
                "method": "setSequence",
                "n_steps": len(self.sequence),
                "total_t_ns": sequence_dict.get("total_time", 0),
            })

    def start(self) -> None:
        with self._lock:
            self.running = True
            self.last_status = {"isRunning": True, "n_pulses_sent": 0}
            self.log.append({"method": "start"})

    def halt(self) -> None:
        with self._lock:
            self.running = False
            self.last_status["isRunning"] = False
            self.log.append({"method": "halt"})

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self.last_status)

    def get_log(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.log)


# -----------------------------------------------------------------------------
# JSON-RPC 2.0 handler
# -----------------------------------------------------------------------------
_PULSE_STREAMER_METHODS = {
    "setConstant": lambda state, params: state.set_constant(int(params[0]), int(params[1])),
    "setSequence": lambda state, params: state.set_sequence(params[0] if params else {}),
    "start":       lambda state, params: state.start(),
    "halt":        lambda state, params: state.halt(),
    "reset":       lambda state, params: state.reset(),
    "getStatus":   lambda state, params: state.get_status(),
    "stream":      lambda state, params: (
        state.set_sequence(params[0] if params else {}), state.start()
    ),
}


def _make_handler_class(state: PulseStreamerState) -> type:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return  # 静默

        def do_POST(self) -> None:  # noqa: N802
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length) if length else b""
                req = json.loads(body.decode("utf-8"))
                method = req.get("method", "")
                params = req.get("params", [])
                req_id = req.get("id")
                fn = _PULSE_STREAMER_METHODS.get(method)
                if fn is None:
                    resp = {"jsonrpc": "2.0", "error":
                            {"code": -32601, "message": f"Method {method!r} not found"},
                            "id": req_id}
                else:
                    try:
                        result = fn(state, params)
                        resp = {"jsonrpc": "2.0", "result": result, "id": req_id}
                    except Exception as e:
                        resp = {"jsonrpc": "2.0", "error":
                                {"code": -32000, "message": str(e)}, "id": req_id}
            except Exception as e:
                resp = {"jsonrpc": "2.0", "error":
                        {"code": -32700, "message": f"Parse error: {e}"}, "id": None}
            data = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            # 简单状态查询
            payload = json.dumps(state.get_status()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return _Handler


class PulseStreamerJSONRPCServer:
    """PulseStreamer JSON-RPC 简易 server。绑定 host:port。"""
    def __init__(self, state: Optional[PulseStreamerState] = None,
                 host: str = "127.0.0.1", port: int = 8050) -> None:
        self.state = state or PulseStreamerState()
        self.host = host
        self.port = port
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> int:
        handler_cls = _make_handler_class(self.state)
        self._server = ThreadingHTTPServer((self.host, self.port), handler_cls)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="PulseStreamerJSONRPC",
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

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
