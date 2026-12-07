"""Headless device service. python -m ctrl.device_manager --help"""
import argparse
import json
import os
from pathlib import Path
import signal
import threading

from ctrl.run_snapshot import RunSnapshots

from .kernel import DeviceManager
from .service import DeviceService
from .sim import seed_demo, virtual_drivers


def main():
    parser = argparse.ArgumentParser(description="独立设备管理服务（当前发行版只装配虚拟驱动）")
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[2] / "data" / "device_manager")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--registry", type=Path, help="可编辑注册表。改动经命令显式提交")
    parser.add_argument("--demo", action="store_true", help="空数据库中登记四种虚拟设备")
    args = parser.parse_args()
    manager = DeviceManager(args.data / "devices.sqlite3", virtual_drivers(),
                            registry_file=args.registry or args.data / "registry.json")
    if args.demo:
        seed_demo(manager)
    stopped = threading.Event()
    snapshots = RunSnapshots(args.data / "runs", manager)
    service = DeviceService(manager, args.port, shutdown_callback=stopped.set, run_snapshots=snapshots).start()
    endpoint = args.data / "endpoint.json"
    temporary = endpoint.with_suffix(".tmp")
    temporary.write_text(json.dumps({"url": service.url, "tokens": service.tokens, "pid": os.getpid()}, indent=2), encoding="utf-8")
    temporary.replace(endpoint)
    print(f"设备服务已启动：{service.url}（虚拟驱动）；连接信息：{endpoint}", flush=True)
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


if __name__ == "__main__":
    main()
