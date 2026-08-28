# -*- coding: utf-8 -*-
"""
devices/independent.py — independent 型设备清单（t89 · S3）

independent = 运行在外部程序上的设备（Detector 原子相机 / trapCamera 光强相机 /
SLM 空间光调制器）——Controller **只做入口块**（状态灯 + 打开外部程序），
不接管其逻辑（原则六；docs/timing_device_trigger_chain.md：Detector 是独立
系统，TCP 10025/10013 + InfoExchange 双机协议）。

- 不进 bridge socket 装配（无适配器、无 set/get）
- status_source：Detector = TCP 端口探测（Controller→Det 10013 连接）；
  无状态通道的设备（trapCamera/SLM）→ "未配置状态源"灰占位（诚实）
- launch：subprocess 启动外部程序；sim 下不真启动（页面记日志）
"""

from __future__ import annotations

import socket
from typing import Any, Dict, List, Optional

INDEPENDENT_DEVICES: Dict[str, Dict[str, Any]] = {
    "Detector": dict(
        kind="independent",
        program="Detektor",
        launch=["Detektor"],                      # 启动命令占位（真机路径配置后使用）
        status_source=dict(type="tcp", host="127.0.0.1", port=10013),
        note="原子相机（Andor iXon）独立程序；Controller→Det TCP 10013 探测",
    ),
    "trapCamera": dict(
        kind="independent",
        program="trapCamera",
        launch=["trapCamera_v14_Test"],
        status_source=None,
        note="光强/陷阱相机独立 GUI；状态通道未配置",
    ),
    "SLM": dict(
        kind="independent",
        program="SLM",
        launch=["SLM1.0"],
        status_source=None,
        note="空间光调制器独立程序；状态通道未配置",
    ),
}


def is_independent(name: str) -> bool:
    """设备是否为 independent 型（外部程序入口）。"""
    return name in INDEPENDENT_DEVICES


def status_probe(name: str, timeout: float = 0.4) -> str:
    """外部程序状态探测（只读，不启动）：
      "running"      — TCP 端口可达（Detector 监听 10013）
      "stopped"      — 端口不可达（超时）
      "unconfigured" — 无状态来源（trapCamera/SLM——诚实灰占位）
    """
    meta = INDEPENDENT_DEVICES.get(name)
    if meta is None:
        return "unconfigured"
    src = meta.get("status_source")
    if not src or src.get("type") != "tcp":
        return "unconfigured"
    host = str(src.get("host", "127.0.0.1"))
    port = int(src.get("port", 10013))
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return "running"
    except Exception:  # noqa: BLE001
        return "stopped"


def launch_command(name: str) -> Optional[List[str]]:
    """外部程序启动命令（页面 subprocess 用；None=未配置）。"""
    meta = INDEPENDENT_DEVICES.get(name)
    if meta is None:
        return None
    return list(meta.get("launch") or [])


def status_text(name: str, state: str) -> str:
    """状态文本（入口块状态展示）。"""
    meta = INDEPENDENT_DEVICES.get(name) or {}
    if state == "running":
        return f"外部程序运行中（{meta.get('program', name)}）"
    if state == "stopped":
        return f"外部程序未运行（{meta.get('program', name)}）"
    return "未配置状态源"
