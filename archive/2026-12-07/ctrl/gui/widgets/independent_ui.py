# -*- coding: utf-8 -*-
"""
gui/widgets/independent_ui.py — independent 型设备入口块 UI（S3 · t89）

independent（Detector/trapCamera/SLM）= 运行在外部程序上的设备——Controller 只做
入口块：状态灯（由页面探测状态来源驱动）+「打开程序」按钮（subprocess 启动，
sim 下不真启动只记日志）+ 状态文本（运行中/未运行/未配置状态源——诚实灰占位）。

与 BlockWidget 的关系：IndependentUI 是 body（内容区），由 DevicePage 装配；
「打开程序」动作由页面统一接 devices.independent.launch_command（sim 不启动）。
"""

from __future__ import annotations

from typing import Optional

from PyQt5 import QtCore, QtWidgets


class IndependentUI(QtWidgets.QWidget):
    """independent 型设备入口块 body：状态文本 + 打开程序按钮。

    信号：
      openProgramRequested(str) — 点击「打开程序」（页面接 subprocess，sim 记日志）
    """

    openProgramRequested = QtCore.pyqtSignal(str)

    def __init__(self, device_name: str, spec=None, bridge=None, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.lbl_status = QtWidgets.QLabel("状态探测中…")
        self.lbl_status.setStyleSheet("color: #666;")
        layout.addWidget(self.lbl_status)

        self.btn_open_program = QtWidgets.QPushButton("🪟 打开程序")
        self.btn_open_program.setToolTip(
            "启动外部独立程序（Detector/trapCamera/SLM）；sim 下不真启动"
        )
        self.btn_open_program.clicked.connect(
            lambda: self.openProgramRequested.emit(self._device_name)
        )
        layout.addWidget(self.btn_open_program)

        layout.addStretch(1)

    def set_status_text(self, text: str) -> None:
        """页面刷新驱动：更新状态文本。"""
        self.lbl_status.setText(text)

    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass
