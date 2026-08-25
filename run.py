#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run.py — 项目统一启动入口
=========================
在项目根目录（本文件所在目录）直接运行：

    python run.py                 # 硬件模式（需真机 + pyvisa / NI-DAQmx 驱动）
    SIM_MODE=1 python run.py      # 模拟模式（无硬件，NI卡/仪器全为本地模拟器）

说明：
    - 本入口把项目根加入 sys.path，并调用 path_setup 注册所有分类目录
      （main/ experiment/ gui/ devices/ lib/ tools/ ...），使裸名 import
      继续生效；随后以 __main__ 方式执行 main/ControlExp_v20.py。
    - 与 `python main/ControlExp_v20.py` 完全等价，只是入口更直观。

依赖提示（GUI 必需，模拟模式同样需要）：
    pip install PyQt5 pandas scipy pywin32
硬件模式另需：pyvisa（+ NI-DAQmx 驱动 / 仪器 VISA 驱动）
"""
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import path_setup  # noqa: E402  注册所有分类目录（幂等，重复调用无副作用）

_MAIN_ENTRY = os.path.join(_ROOT, "main", "ControlExp_v20.py")

if __name__ == "__main__":
    import runpy
    sys.argv[0] = _MAIN_ENTRY
    try:
        runpy.run_path(_MAIN_ENTRY, run_name="__main__")
    except NotImplementedError as e:
        # 常见情形：未开 SIM_MODE 时 import PyDAQmx 加载了真实版
        # （vendored PyDAQmx/ 包装器），而本机未装 NI-DAQmx 驱动。
        if "niDAQmx" in str(e):
            print("\n[run.py] 未检测到 NI-DAQmx 驱动。")
            print("        若是在无硬件电脑上调试，请用模拟模式启动：")
            print("            PowerShell : $env:SIM_MODE='1'; python run.py")
            print("            cmd        : set SIM_MODE=1 & python run.py")
            print("        真机模式需要先安装 NI-DAQmx 驱动与 pyvisa。")
            sys.exit(2)
        raise
