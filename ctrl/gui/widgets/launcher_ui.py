# -*- coding: utf-8 -*-
"""
gui/widgets/launcher_ui.py — AWG/VSG 启动器块 UI（W3 · t75 简化 + U-FIX · t90 导向化）

设计 docs/gui_device_block_design.md v0.2 §6（用户蓝图 #7 AWG/VSG 例外）：
  - AWG 系（AWGGenerator / AWG_* 缺口）+ VSG 系设备 = launcher 块
  - **W3（t75）简化：纯"状态灯 + 设备名 + 打开按钮"（零参数）**
  - **U-FIX（t90）导向化：按钮 = 请求切换到本设备对应的独立页 tab（AWG/VSG），
    不再打开旧版独立窗口——新页即完整页（sim 下 tab 已装配，切换真实生效）**

与 BlockWidget 的关系：LauncherUI 是 body（内容区），由 DevicePage 装配；
「前往独立页」由页面接 openTabRequested → 发页面级 tabSwitchRequested → 主程序
切 tab_AWG/tab_VSG。
"""

from __future__ import annotations

from PyQt5 import QtCore, QtWidgets


class LauncherUI(QtWidgets.QWidget):
    """AWG/VSG 启动器块 body：纯入口按钮（零参数）。

    信号：
      openTabRequested(str) — 点击「前往独立页」（页面接 → tabSwitchRequested → 主程序切 tab）
    """

    openTabRequested = QtCore.pyqtSignal(str)

    def __init__(self, device_name: str, spec=None, bridge=None, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._build_ui()

    # ------------------------------------------------------------------
    # UI 构建（纯入口按钮）
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # ── 前往独立页按钮（唯一主动作；t90 导向化） ──
        self.btn_open_tab = QtWidgets.QPushButton("🪟 前往独立页")
        self.btn_open_tab.setToolTip(
            "切换到本设备对应的完整独立页（AWG/VSG tab）；新页即完整页"
        )
        self.btn_open_tab.clicked.connect(
            lambda: self.openTabRequested.emit(self._device_name)
        )
        layout.addWidget(self.btn_open_tab)

        layout.addStretch(1)

    # ------------------------------------------------------------------
    # 热更新协议（可空实现；launcher 无定时器/子线程）
    # ------------------------------------------------------------------
    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass
