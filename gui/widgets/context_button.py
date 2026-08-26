# -*- coding: utf-8 -*-
"""
gui.widgets.context_button — 底部加号按钮（P1，t45）

设备页底部"＋ 添加设备"入口。P1 阶段为占位按钮（仅发 click 信号）；
P2 阶段由页面接线到热加载流程（QFileDialog → 校验 → importlib → 建块）。

信号：
  addRequested() — 点击发出（P2 接线热加载）
"""

from __future__ import annotations

from PyQt5 import QtCore, QtWidgets


class ContextButton(QtWidgets.QPushButton):
    """底部加号按钮（+ 添加设备）。"""

    addRequested = QtCore.pyqtSignal()

    def __init__(self, text: str = "＋ 添加设备", parent=None):
        super().__init__(text, parent)
        self.setObjectName("ContextButton")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setStyleSheet(
            """
            QPushButton#ContextButton {
                border: 1px dashed #aaaaaa;
                border-radius: 5px;
                padding: 6px 16px;
                background: transparent;
                color: #555555;
                font-size: 13px;
            }
            QPushButton#ContextButton:hover {
                background: rgba(76, 175, 80, 0.15);
                color: #2e7d32;
            }
            """
        )
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        # P1：仅发信号占位；P2 在此接线热加载流程（设计 §3.1）
        self.addRequested.emit()
