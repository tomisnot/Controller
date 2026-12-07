"""Start or reconnect the independent device service.

    D:\\python310\\python.exe Controller\\ctrl\\device_manager\\launch.py
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ctrl.device_manager.client import DeviceClient  # noqa: E402


def connection(endpoint):
    try:
        config = json.loads(endpoint.read_text(encoding="utf-8"))
        client = DeviceClient(config["url"], config["tokens"]["human"], timeout=1)
        client.snapshot()
        return client
    except Exception:
        return None


def main():
    root = ROOT
    parser = argparse.ArgumentParser(description="启动独立设备服务与紧凑 GUI")
    parser.add_argument("--data", type=Path, default=root / "data" / "device_manager")
    parser.add_argument("--stop-service", action="store_true")
    parser.add_argument("--service-only", action="store_true")
    parser.add_argument("--registry", type=Path, help="启动服务时指定可编辑的注册文件")
    args = parser.parse_args()
    endpoint = args.data / "endpoint.json"
    client = connection(endpoint)
    if args.stop_service:
        if client:
            client.call("shutdown")
        return 0
    if client is None:
        args.data.mkdir(parents=True, exist_ok=True)
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        command = [str(python), "-m", "ctrl.device_manager", "--data", str(args.data.resolve()), "--demo"]
        if args.registry:
            command += ["--registry", str(args.registry.resolve())]
        with (args.data / "service.log").open("a", encoding="utf-8") as log:
            process = subprocess.Popen(command,
                                       cwd=root, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline and process.poll() is None:
            client = connection(endpoint)
            if client:
                break
            time.sleep(0.15)
        if client is None:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            raise RuntimeError(f"设备服务启动失败，请查看 {args.data / 'service.log'}")
    if args.service_only:
        print(f"设备服务已就绪，连接文件：{endpoint}")
        return 0
    print(f"设备服务已就绪，连接文件：{endpoint}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        if Path(sys.executable).name.lower() == "pythonw.exe":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, str(exc), "设备管理启动失败", 0x10)
        raise