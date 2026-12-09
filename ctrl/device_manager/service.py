"""Loopback-only JSON transport. GUI and future mecha adapters use this same client API."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import secrets
import threading

from .model import DeviceError, require

MAX_REQUEST_BYTES = 32_000_000


class DeviceService:
    def __init__(self, manager, port=0, shutdown_callback=None, *, run_snapshots=None):
        self.manager = manager
        self.tokens = {"human": secrets.token_urlsafe(32), "ai": secrets.token_urlsafe(32)}
        service = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.connection.settimeout(15)

            def log_message(self, *_):
                pass

            def do_POST(self):
                status, payload = 200, None
                try:
                    require(self.path == "/rpc", "not_found", "未知接口")
                    supplied = self.headers.get("Authorization", "").removeprefix("Bearer ")
                    actor = next((side for side, token in service.tokens.items() if hmac.compare_digest(supplied, token)), None)
                    require(actor is not None, "unauthorized", "需要服务端签发的调用令牌")
                    length = int(self.headers.get("Content-Length", "0"))
                    require(0 < length <= MAX_REQUEST_BYTES, "invalid_request",
                            f"请求大小应为 1–{MAX_REQUEST_BYTES} 字节")
                    self.connection.settimeout(15)
                    request = json.loads(self.rfile.read(length))
                    require(isinstance(request, dict) and set(request) <= {"op", "args"}, "invalid_request", "请求字段无效")
                    op, args = request.get("op"), request.get("args", {})
                    require(isinstance(args, dict) and "actor" not in args, "invalid_request", "调用者身份由服务端确定")
                    if op == "snapshot":
                        value = service.manager.snapshot(actor=actor, **args)
                    elif op == "sync":
                        value = service.manager.sync(actor=actor, **args)
                    elif op == "changes":
                        value = service.manager.changes(**args)
                    elif op == "operation":
                        value = service.manager.operation(actor=actor, **args)
                    elif op == "execute":
                        value = service.manager.execute(actor=actor, **args)
                    elif op in {"registry", "registry_preview", "candidates", "transports"}:
                        value = getattr(service.manager, op)(**args)
                    elif run_snapshots is not None and isinstance(op, str) and op.startswith(("snapshot.", "experiment.")):
                        value = run_snapshots.rpc(op, args, actor)
                    elif op == "shutdown":
                        require(actor == "human", "write_denied", "只有人工入口可以关闭设备服务")
                        require(shutdown_callback is not None, "unsupported", "当前服务由宿主管理生命周期")
                        require(not args, "invalid_arguments", "shutdown 不接受参数")
                        value = {"accepted": True, "note": "开始收尾；输出停止结果见持久设备记录"}
                        shutdown_callback()
                    else:
                        raise DeviceError("unknown_operation", "未知服务操作")
                    payload = {"ok": True, "value": value}
                except DeviceError as exc:
                    status = 401 if exc.code == "unauthorized" else 400
                    payload = {"ok": False, "error": exc.payload()}
                except (ValueError, TypeError, OSError) as exc:
                    status, payload = 400, {"ok": False, "error": {"code": "invalid_request", "message": str(exc)}}
                except Exception:
                    status, payload = 500, {"ok": False, "error": {"code": "internal_error", "message": "服务内部错误，请查询原请求结果"}}
                data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    # The accepted operation remains queryable; don't replay it.
                    pass

        self.http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.http.daemon_threads = False
        self.thread = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.http.server_port}/rpc"

    def start(self):
        self.thread = threading.Thread(target=self.http.serve_forever, name="device-http", daemon=True)
        self.thread.start()
        return self

    def close(self):
        if self.thread:
            self.http.shutdown()
            self.thread.join()
        self.http.server_close()  # Wait for accepted HTTP handlers before closing the kernel.

