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
from ctrl.device_manager.sim import seed_demo, virtual_drivers
from ctrl.run_snapshot import RunSnapshots


def connection(endpoint):
    try:
        client = DeviceClient.from_endpoint(endpoint, timeout=1)
        client.snapshot()
        return client
    except Exception:
        return None


def ensure_service(data, registry=None, *, demo=True, timeout=12):
    data = Path(data).resolve()
    endpoint = data / "endpoint.json"
    client = connection(endpoint)
    if client is not None:
        client.timeout = 30
        return client
    data.mkdir(parents=True, exist_ok=True)
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    command = [str(python), str(ROOT / "ControllerService.py"), "--data", str(data)]
    if demo:
        command.append("--demo")
    if registry is not None:
        command += ["--registry", str(Path(registry).resolve())]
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
            return client
        time.sleep(0.15)
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=5)
    raise RuntimeError(f"设备服务启动失败，请查看 {log_path}")


def run_service(data, registry=None, *, demo=False, port=0):
    manager = DeviceManager(data / "devices.sqlite3", virtual_drivers(),
                            registry_file=registry or data / "registry.json")
    if demo:
        seed_demo(manager)
    stopped = threading.Event()
    snapshots = RunSnapshots(data / "runs", manager)
    service = DeviceService(manager, port, shutdown_callback=stopped.set,
                            run_snapshots=snapshots).start()
    endpoint = data / "endpoint.json"
    temporary = endpoint.with_suffix(".tmp")
    temporary.write_text(json.dumps({"url": service.url, "tokens": service.tokens,
                                     "pid": os.getpid()}, indent=2), encoding="utf-8")
    temporary.replace(endpoint)
    print(f"设备服务已启动：{service.url}；连接信息：{endpoint}", flush=True)
    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: stopped.set())
    try:
        while not stopped.wait(0.5):
            pass
    finally:
        service.close()
        snapshots.close()
        result = manager.close()
        endpoint.unlink(missing_ok=True)
        if result and result["failures"]:
            print(json.dumps(result, ensure_ascii=False), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Controller 正式设备服务")
    parser.add_argument("--data", type=Path, default=ROOT / "data/device_manager")
    parser.add_argument("--registry", type=Path, help="可编辑注册表；改动经命令显式提交")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--demo", action="store_true", help="空数据库登记四种虚拟设备")
    parser.add_argument("--no-demo", action="store_true", help="空数据库不登记演示设备")
    parser.add_argument("--stop-service", action="store_true")
    parser.add_argument("--service-only", action="store_true")
    args = parser.parse_args(argv)
    if args.stop_service:
        client = connection(args.data / "endpoint.json")
        if client:
            client.call("shutdown")
        return 0
    if args.service_only:
        ensure_service(args.data, args.registry, demo=not args.no_demo)
        print(f"设备服务已就绪，连接文件：{args.data / 'endpoint.json'}")
        return 0
    run_service(args.data, args.registry, demo=args.demo and not args.no_demo, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
