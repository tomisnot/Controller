# -*- coding: utf-8 -*-
"""
gui.config — GUI 模块统一配置（R8 P1.2 提取）

原则：
- 提供模块级常量（默认值与历史硬编码一致）。
- 全部支持环境变量覆盖（便于模拟调试、跨环境部署、真机/无网络环境切换）。
- 不要在常量中写需要 Python 表达式计算的值（如 `time.strftime(...)`）—
  时间相关字符串由调用方在拼接时计算，常量只提供路径前缀。

典型用法：
    from gui.config import WINDOWSCHLAG_IP, DIR_INFO_EXCHANGE, NETWORK_STORAGE_ROOT
    sock = socket.socket(...); sock.connect((WINDOWSCHLAG_IP, ...))

环境变量（缺省即用默认值）：
- WINDOWSCHLAG_IP                仪器 IP（默认 192.168.1.5；模拟调试可设 127.0.0.1）
- GUI_DIR_INFO_EXCHANGE          Detektor ↔ CondeTrol 通信目录
- GUI_DIR_CALIBRATIONS           标定数据目录
- GUI_NETWORK_STORAGE_ROOT       网络盘根（S 盘）
"""

from __future__ import annotations

import os as _os

# ---------------------------------------------------------------------------
# 仪器网络配置（P1.4 / P3.3）
# ---------------------------------------------------------------------------
WINDOWSCHLAG_IP: str = _os.environ.get("WINDOWSCHLAG_IP", "192.168.1.5")
"""Pulse Streamer 8/2 IP（WindowSchlag_Cheng.py L35）。模拟调试可设 127.0.0.1。"""

# ---------------------------------------------------------------------------
# 标定相关路径（P3.1，WindowCalibrations_v2_Cheng.py L17-18）
# ---------------------------------------------------------------------------
DIR_INFO_EXCHANGE: str = _os.environ.get(
    "GUI_DIR_INFO_EXCHANGE", "D:/Controller_Share/InfoExchange"
)
"""Detektor ↔ CondeTrol 通信目录。"""

DIR_CALIBRATIONS: str = _os.environ.get(
    "GUI_DIR_CALIBRATIONS", "D:/Controller/Calibrations"
)
"""标定数据目录。"""

# ---------------------------------------------------------------------------
# 实验数据网络存储根（P3.2，DialogExpName_Cheng.py L61/L118）
# 调用方需自行拼 'S:\\YYYY\\MM\\DD' 或平台无关的 os.path.join。
# ---------------------------------------------------------------------------
NETWORK_STORAGE_ROOT: str = _os.environ.get("GUI_NETWORK_STORAGE_ROOT", "S:/")
"""实验数据网络盘根目录（默认 S:/，对应 S:\\YYYY\\MM\\DD 历史硬编码）。"""
