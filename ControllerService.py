"""Controller formal device-service entry point and lifecycle helpers."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ctrl.device_manager.client import DeviceClient
from ctrl.device_manager.kernel import DeviceManager
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import virtual_driver_loader
from ctrl.run_snapshot import RunSnapshots

REGISTRY_PATH = ROOT / "data/registry.json"
SERVICE_DATA = ROOT / "data/runtime/service"


def connection(endpoint):
    try:
        client = DeviceClient.from_endpoint(endpoint, timeout=1)
        client.snapshot()
        return client
    except Exception:
        return None


def refresh_registry(client):
    preview = client.call("registry_preview")
    changed = any(preview.get(key) for key in
                  ("added", "removed", "changed", "order_changed", "categories_changed"))
    if not changed:
        return
    if preview.get("blockers"):
        raise RuntimeError(f"注册表已变更，但设备正被占用：{preview['blockers']}")
    receipt = client.execute("registry_apply_file", {
        "reason": "启动时同步官方注册表", "expected_digest": preview["file_digest"],
    })
    if receipt.get("status") != "completed":
        error = receipt.get("error") or {}
        raise RuntimeError(error.get("message", "注册表同步失败"))


def ensure_service(data=SERVICE_DATA, registry=REGISTRY_PATH, *, timeout=12):
    data = Path(data).resolve()
    registry = Path(registry).resolve()
    endpoint = data / "endpoint.json"
    client = connection(endpoint)
    if client is not None:
        active_path = client.snapshot()["registry_file"]["path"]
        if active_path is None or Path(active_path).resolve() != registry:
            raise RuntimeError(f"设备服务正在使用另一份注册表：{active_path}")
        client.timeout = 30
        refresh_registry(client)
        return client
    data.mkdir(parents=True, exist_ok=True)
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    command = [str(python), str(ROOT / "ControllerService.py"), "--data", str(data),
               "--registry", str(registry)]
    log_path = data / "service.log"
    with log_path.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=log,
                                   stdin=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and process.poll() is None:
        client = connection(endpoint)
        if client is not None:
            client.timeout = 30
            client._service_process = process
            client._service_exited = threading.Event()

            def reap():
                process.wait()
                client._service_exited.set()

            threading.Thread(target=reap, name="device-service-reaper", daemon=True).start()
            refresh_registry(client)
            return client
        time.sleep(0.15)
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=5)
    raise RuntimeError(f"设备服务启动失败，请查看 {log_path}")


def run_service(data, registry=REGISTRY_PATH, *, port=0):
    if not registry.is_file():
        raise FileNotFoundError(f"设备注册表不存在：{registry}")
    stopped = threading.Event()
    endpoint = data / "endpoint.json"
    with DeviceManager(data / "devices.sqlite3", virtual_driver_loader(), registry_file=registry) as manager:
        with RunSnapshots(data / "runs", manager) as snapshots:
            service = DeviceService(manager, port, shutdown_callback=stopped.set,
                                    run_snapshots=snapshots).start()
            try:
                temporary = endpoint.with_suffix(".tmp")
                temporary.write_text(json.dumps({"url": service.url, "tokens": service.tokens,
                                                 "pid": os.getpid()}, indent=2), encoding="utf-8")
                temporary.replace(endpoint)
                print(f"设备服务已启动：{service.url}；连接信息：{endpoint}", flush=True)
                for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
                    if hasattr(signal, name):
                        signal.signal(getattr(signal, name), lambda *_: stopped.set())
                while not stopped.wait(0.5):
                    pass
            finally:
                service.close()
                result = manager.close()
                endpoint.unlink(missing_ok=True)
                if result and result["failures"]:
                    print(json.dumps(result, ensure_ascii=False), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Controller 正式设备服务")
    parser.add_argument("--data", type=Path, default=SERVICE_DATA)
    parser.add_argument("--registry", type=Path, default=REGISTRY_PATH, help="设备注册表文件")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--stop-service", action="store_true")
    parser.add_argument("--service-only", action="store_true")
    args = parser.parse_args(argv)
    if args.stop_service:
        client = connection(args.data / "endpoint.json")
        if client:
            client.call("shutdown")
        return 0
    if args.service_only:
        ensure_service(args.data, args.registry)
        print(f"设备服务已就绪，连接文件：{args.data / 'endpoint.json'}")
        return 0
    run_service(args.data, args.registry, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
