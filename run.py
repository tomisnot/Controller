#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
run.py — 项目统一启动入口（带运行模式选择弹窗）
=================================================
    python run.py
        → 弹出小窗选择「模拟模式」或「正式模式」，自动以对应模式启动
        → 点「取消」直接退出

    PowerShell : $env:SIM_MODE='1'; python run.py   （跳过弹窗，直接模拟模式）
    cmd        : set SIM_MODE=1 & python run.py     （同上）

    模拟模式 = 无硬件，NI卡/仪器全部使用本地模拟器（开发/调试推荐）
    正式模式 = 连接实验室真实设备（需 NI-DAQmx 驱动 + pyvisa + 仪器就绪）

说明：
    - 本入口把项目根加入 sys.path 并注册所有分类目录（path_setup），
      然后以 __main__ 方式执行 main/ControlExp_v20.py。
    - 弹窗选择后通过"重启自身"传递模式（独立进程，避免 QApplication 冲突）。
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
        # 常见情形：正式模式下 import PyDAQmx 加载了真实版
        # （vendored PyDAQmx/ 包装器），而本机未装 NI-DAQmx 驱动。
        if "niDAQmx" in str(e):
            print("\n[run.py] 未检测到 NI-DAQmx 驱动。")
            print("        若是在无硬件电脑上调试，请用模拟模式启动：")
            print("            PowerShell : $env:SIM_MODE='1'; python run.py")
            print("            cmd        : set SIM_MODE=1 & python run.py")
            print("        真机模式需要先安装 NI-DAQmx 驱动与 pyvisa。")
            sys.exit(2)
        raise


def _ask_mode() -> str:
    """Qt 小弹窗：选择模拟/正式模式。返回 '1'（模拟）或 '0'（正式）。"""
    try:
        from PyQt5 import QtWidgets
    except ModuleNotFoundError:
        print("\n[run.py] 当前 Python 环境没有 PyQt5，无法弹出模式选择窗。")
        print("        请用装有 PyQt5 的解释器运行（如本机 python310）：")
        print("            D:\\python310\\python.exe run.py")
        print("        或先设置 SIM_MODE 环境变量跳过弹窗：")
        print("            PowerShell : $env:SIM_MODE='1'; python run.py")
        sys.exit(3)

    app = QtWidgets.QApplication(sys.argv[:1])
    box = QtWidgets.QMessageBox()
    box.setWindowTitle("启动模式")
    box.setText("请选择运行模式：\n\n"
                "· 模拟模式 —— 无硬件，NI卡/仪器全部使用本地模拟器（推荐调试）\n"
                "· 正式模式 —— 连接实验室真实设备")
    btn_sim = box.addButton("模拟模式", QtWidgets.QMessageBox.AcceptRole)
    btn_hw = box.addButton("正式模式", QtWidgets.QMessageBox.AcceptRole)
    box.addButton(QtWidgets.QMessageBox.Cancel)  # 取消
    box.exec_()
    clicked = box.clickedButton()
    if clicked is btn_sim:
        return "1"
    if clicked is btn_hw:
        return "0"
    sys.exit(0)  # 用户取消


if __name__ == "__main__":
    # 已显式设置 SIM_MODE（1=模拟 / 0=正式）→ 跳过弹窗直接启动（脚本/命令行直通）
    if os.environ.get("SIM_MODE", "") not in ("1", "0"):
        mode = _ask_mode()
        os.environ["SIM_MODE"] = mode
        # 重启自身：让模式选择与主程序运行处于不同进程，避免两个 QApplication 冲突
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])
    _launch()
