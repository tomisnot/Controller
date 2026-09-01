# -*- coding: utf-8 -*-
"""
gui/widgets/awg_page_ui.py — AWG 独立页（t108 v2：QDockWidget 卡片坞）

t107 多卡片方案 → v2 整合（用户不满 t107 的"独立窗口按钮 + 极宽单行布局"）：
  ① 卡片化突出（要边框）→ QDockWidget 自带标题栏+边框 + QSS 描边强化
  ② 不要"独立窗口"按钮 → Qt 原生双击标题栏 → 浮动/停靠切换（FloatableDock，
     可拖回停靠；删除 t107 的「⧉ 独立窗口」按钮）
  ③ 布局合理（页面极宽问题）→ 旧版 OneAWG 布局搬回（w1 稳态/w2 波形选项/
     w3 波形参数 + 波形图），卡片**横向排列**（splitDockWidget 横排，非单行撑满）
  保留：多卡片每台 AWG、波形 py 驱动（waveforms/awg_waveforms/ 自动扫描+热更新
  +换 py 重建）、bridge 波形三方法。

红线：bridge 三方法复用；黑盒零直连；默认 sine 兜底。
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PyQt5 import QtCore, QtWidgets

from gui.waveform_register import scan_waveforms
from gui.widgets.awg_dock_card import FloatableDock, AWGDockContent


def awg_card_devices() -> List[str]:
    """registry 中 AWG 系设备（自动列卡）。

    t109 修复：开头确保工厂 registry 已填充——main 装配顺序中 AWGPageUI 创建
    （L1305）早于 DevicePage 的 bridge.open（L1465），此时 _AdapterFactory._REGISTRY
    从未 prepopulate（空）→ 0 dock 页面空白。幂等调 _prepopulate_factory()
    （bridge/core.py L916 已填充即返回）保证无论何时创建都拿到完整设备名。
    """
    from bridge.core import _AdapterFactory, _prepopulate_factory
    _prepopulate_factory()   # t109：幂等确保 registry 非空（装配顺序无关）
    excluded = {"AWG_Vx", "AWG_Vy", "AWG_Vz", "AWG_electrodes"}
    names = []
    for n in _AdapterFactory._REGISTRY:
        if n.startswith("AWG") or n in ("AddressingAWG", "SPMW_AWG", "PDM_AWG"):
            if n not in excluded:
                names.append(n)
    return sorted(names)


class AWGPageUI(QtWidgets.QMainWindow):
    """AWG 独立页 = 卡片坞（QMainWindow + QDockWidget 横排）。

    每台 AWG = FloatableDock（标题=设备名，双击标题 → 浮动/停靠切换）；
    卡片内容 = AWGDockContent（w1 稳态 + w2 波形下拉 + w3 动态参数 + 波形图）。
    """

    def __init__(self, device_name: str = "AWGGenerator",
                 spec: Any = None, bridge: Any = None,
                 parent_block: Optional[QtWidgets.QWidget] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._device_name = device_name
        self._bridge = bridge
        self._docks: Dict[str, FloatableDock] = {}
        self.setWindowTitle("AWG 控制台（卡片坞）")
        self._build_docks()

    # ------------------------------------------------------------------
    # 卡片坞构建（横向排列 + 边框 QSS）
    # ------------------------------------------------------------------
    def _build_docks(self) -> None:
        # 边框强化（卡片视觉）
        self.setStyleSheet(
            "QDockWidget { border: 2px solid #90a4ae; border-radius: 4px; }"
            "QDockWidget::title { background: #eceff1; padding: 2px 6px; "
            "font-weight: bold; }"
        )
        # 中央占位（dock 依附于主窗口）
        self.setCentralWidget(QtWidgets.QWidget())

        prev: Optional[QtWidgets.QDockWidget] = None
        for name in awg_card_devices():
            content = AWGDockContent(name, bridge=self._bridge)
            dock = FloatableDock(name, content, self)
            self._docks[name] = dock
            if prev is None:
                self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
            else:
                self.splitDockWidget(prev, dock, QtCore.Qt.Horizontal)
            prev = dock

        # 工具栏：重新扫描全部（热更新）
        bar = self.addToolBar("波形")
        bar.setMovable(False)
        self.btn_rescan_all = QtWidgets.QPushButton("重新扫描波形")
        self.btn_rescan_all.clicked.connect(self.rescan_all)
        bar.addWidget(self.btn_rescan_all)

    # ------------------------------------------------------------------
    # 热更新
    # ------------------------------------------------------------------
    def rescan_all(self) -> None:
        found = scan_waveforms()
        for dock in self._docks.values():
            content = dock.widget()
            rescan = getattr(content, "rescan_waveforms", None)
            if callable(rescan):
                rescan()
        self.setWindowTitle(f"AWG 控制台（卡片坞）— {len(found)} 个波形 py")

    # 热更新协议
    def disconnect_signals(self):
        for dock in self._docks.values():
            content = dock.widget()
            shutdown = getattr(content, "shutdown", None)
            if callable(shutdown):
                shutdown()

    def shutdown(self):
        self.disconnect_signals()
