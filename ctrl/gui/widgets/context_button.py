# -*- coding: utf-8 -*-
"""
gui.widgets.context_button — 底部加号按钮（P1 t45；t87 扩展为双入口菜单）

设备页底部"＋"入口。点击弹出菜单（t87 S2）：
  ① ＋ 加载设备 UI…      → addRequested（P2 热加载 UI 类，行为不变）
  ② ↻ 重新加载设备包…    → 文件选择(devices/adapters/*.py) → packageReloadRequested(path)
                                                   （t87 设备整包热加载：adapter+说明书）

信号：
  addRequested()            — ①（兼容保留：无菜单环境直接点击也发）
  packageReloadRequested(str) — ②（携带选定的设备包 py 文件路径）
"""

from __future__ import annotations

import os

from PyQt5 import QtCore, QtWidgets


class ContextButton(QtWidgets.QPushButton):
    """底部加号按钮（＋ 添加设备 / ↻ 重新加载设备包）。"""

    addRequested = QtCore.pyqtSignal()
    packageReloadRequested = QtCore.pyqtSignal(str)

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

    # ------------------------------------------------------------------
    # 点击 → 双入口菜单（t87）
    # ------------------------------------------------------------------
    def _on_clicked(self) -> None:
        menu = QtWidgets.QMenu(self)
        act_ui = menu.addAction("＋ 加载设备 UI…")
        act_pkg = menu.addAction("↻ 重新加载设备包…")
        act_ui.triggered.connect(self.addRequested.emit)
        act_pkg.triggered.connect(self._pick_package_file)
        menu.exec_(self.mapToGlobal(self.rect().bottomLeft()))

    def _pick_package_file(self) -> None:
        """选择 devices/adapters/*.py 设备包文件 → 发 packageReloadRequested。"""
        default_dir = ""
        try:
            root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))))
            default_dir = os.path.join(root, "devices", "adapters")
        except Exception:
            pass
        path, _flt = QtWidgets.QFileDialog.getOpenFileName(
            self, "重新加载设备包（adapter + 说明书）",
            default_dir, "Python 模块 (*.py)")
        if path:
            self.packageReloadRequested.emit(path)
