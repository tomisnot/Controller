# -*- coding: utf-8 -*-
"""
tools/hotload_cli.py — 设备整包热加载命令行入口（t87 S2）

用法（项目根）：
    py -3.10 tools/hotload_cli.py devices/adapters/eom.py
    py -3.10 tools/hotload_cli.py --module devices.adapters.eom

说明（诚实边界）：热加载是**同进程**动作——本 CLI 在自身进程内装配 bridge 并
演示完整链路（校验/装载/替换/回滚），用于开发自检与脚本验证；运行中的 GUI
请走设备页"＋ → 重新加载设备包…"菜单（同一 API，进程内）。

退出码：0=热重载成功；1=失败（拒绝或已回滚旧代）。
"""
from __future__ import annotations

import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("SIM_MODE", "1")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="hotload_cli",
                                 description="设备整包热加载（CLI 演示/自检）")
    ap.add_argument("file", nargs="?", help="ctrl/devices/adapters/<stem>.py 路径")
    ap.add_argument("--module", help="模块全名（如 ctrl.devices.adapters.eom）")
    ap.add_argument("--list-changed", action="store_true",
                    help="按 mtime/大小快照列出相对上次快照变更过的设备包")
    args = ap.parse_args()

    from ctrl.sim import sim_bootstrap
    sim_bootstrap.enable_all(force=True)
    from ctrl.bridge.core import get_bridge
    from ctrl.bridge.device_hotload import reload_adapter_package, scan_changed_packages

    if args.list_changed:
        changed = scan_changed_packages()
        print("changed =", changed or "(无/首次建基线)")
        return 0

    if not args.file and not args.module:
        ap.error("需给 file 或 --module 或 --list-changed")

    bridge = get_bridge(sim_mode=True)
    bridge.open()
    res = reload_adapter_package(args.file, module_name=args.module,
                                 bridge=bridge)
    print(res)
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main())
