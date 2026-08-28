# -*- coding: utf-8 -*-
"""
gui/widgets/launcher_ui.py — AWG/VSG 特殊启动器块 UI（W3 · t75 简化）

设计 docs/gui_device_block_design.md v0.2 §6（用户蓝图 #7 AWG/VSG 例外）：
  - AWG 系（AWGGenerator / AWG_* 缺口）+ VSG 系设备 = launcher 块
  - **W3（t75）简化：去掉快捷参数行，纯"状态灯 + 设备名 + 打开按钮"**
    （复杂设备在设备页不暴露任何参数，所有编辑在独立窗口进行；
     P3 保留旧习惯——多窗口并发操作不能动）
  - 真正编辑仍在独立窗口（sim 模式跳过窗口实例化，Null 兜底）

与 BlockWidget 的关系：LauncherUI 是 body（内容区），由 DevicePage 装配；
「打开窗口」动作由页面统一接 gui.registry.get_window（sim 下不实例化）。
"""

from __future__ import annotations

from PyQt5 import QtCore, QtWidgets


class LauncherUI(QtWidgets.QWidget):
    """AWG/VSG 启动器块 body：纯入口按钮（零参数）。

    信号：
      openWindowRequested(str) — 点击「打开窗口」（页面接 get_window，sim 跳过）
    """

    openWindowRequested = QtCore.pyqtSignal(str)

    def __init__(self, device_name: str, spec=None, bridge=None, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        # W3 简化：不再需要 spec/bridge（无参数回读/设置逻辑）
        self._build_ui()

    # ------------------------------------------------------------------
    # UI 构建（纯入口按钮）
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # ── 打开窗口按钮（唯一主动作） ──
        self.btn_open_window = QtWidgets.QPushButton("🪟 打开独立窗口")
        self.btn_open_window.setToolTip(
            "打开旧版独立控制窗口（AWG/VSG 完整编辑仍在此窗口，多窗口并发习惯保留）"
        )
        self.btn_open_window.clicked.connect(
            lambda: self.openWindowRequested.emit(self._device_name)
        )
        layout.addWidget(self.btn_open_window)

        layout.addStretch(1)

    # ------------------------------------------------------------------
    # 热更新协议（可空实现；launcher 无定时器/子线程）
    # ------------------------------------------------------------------
    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass
