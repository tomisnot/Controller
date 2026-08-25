#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run.py — 项目统一启动入口
=================================================
默认以「模拟模式」启动（无硬件，NI卡/仪器全部使用本地模拟器）。

正式上线（接真机）时再切正式模式：
    PowerShell : $env:SIM_MODE='0'; python run.py
    cmd        : set SIM_MODE=0 & python run.py

说明：
    - 本入口把项目根加入 sys.path 并注册所有分类目录（path_setup），
      然后以 __main__ 方式执行 main/ControlExp_v20.py。
    - 模拟模式 = SIM_MODE=1；正式模式 = SIM_MODE=0。
"""
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import path_setup  # noqa: E402  注册所有分类目录（幂等，重复调用无副作用）

_MAIN_ENTRY = os.path.join(_ROOT, "main", "ControlExp_v20.py")


def _launch() -> None:
    """以 __main__ 方式执行主程序（当前进程）。"""
    import runpy
    sys.argv[0] = _MAIN_ENTRY
    try:
        runpy.run_path(_MAIN_ENTRY, run_name="__main__")
    except NotImplementedError as e:
        # 正式模式且本机未装 NI-DAQmx 驱动时，真实 PyDAQmx 包装器会抛此异常
        if "niDAQmx" in str(e):
            print("\n[run.py] 当前为正式模式但未检测到 NI-DAQmx 驱动。")
            print("        默认应使用模拟模式；若误设了 SIM_MODE=0，请去掉后重跑：")
            print("            PowerShell : Remove-Item Env:SIM_MODE; python run.py")
            sys.exit(2)
        raise


if __name__ == "__main__":
    # 依赖预检：GUI 必需 PyQt5（模拟模式同样需要）
    try:
        import PyQt5  # noqa: F401
    except ModuleNotFoundError:
        print("\n[run.py] 当前 Python 环境缺少 PyQt5。")
        print("        请用装有 PyQt5 的解释器运行，如：D:\\python310\\python.exe run.py")
        sys.exit(3)

    # 运行模式：默认模拟（"1"）；仅当显式设置 SIM_MODE=0 时为正式模式
    mode = os.environ.get("SIM_MODE", "1")
    os.environ["SIM_MODE"] = "1" if mode != "0" else "0"

    _launch()
