# -*- coding: utf-8 -*-
"""
gui/widgets/awg_page_ui.py — AWG 独立页（t110：普通 QWidget 卡片容器）

t108 曾用 QMainWindow+QDockWidget——**嵌入 tab_AWG（QTabWidget+QVBoxLayout）后
dock 不可见（geometry 100x30）**：QMainWindow 不能作为子部件嵌进 layout。t110 改回
普通 QWidget，保持用户全部要求（不依赖 QMainWindow dock）：
  ① 卡片化突出（边框）→ QFrame 卡片（2px 描边 + 圆角）
  ② 双击弹出（Qt 风格）→ 卡片标题双击 → 自管理 detach/attach（独立窗口可回嵌）
  ③ 旧版 OneAWG 布局搬回 + 卡片**横向排列**（QScrollArea 水平滚动，非单行撑满）
  ④ 波形 py 驱动保留（waveforms/awg_waveforms/ 扫描+热更新+换 py reload）
  ⑤ bridge 三方法复用；默认 sine 兜底；黑盒零直连

t109 保留：awg_card_devices() 开头幂等 _prepopulate_factory()（装配顺序无关）。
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
from gui.widgets.awg_dock_card import AWGCard, AWGDockContent


def awg_card_devices() -> List[str]:
    """registry 中 AWG 系设备（自动列卡）。

    t109 修复：开头确保工厂 registry 已填充——main 装配顺序中 AWGPageUI 创建
    （L1305）早于 DevicePage 的 bridge.open（L1465），此时 _AdapterFactory._REGISTRY
    从未 prepopulate（空）→ 0 卡空白。幂等调 _prepopulate_factory()（bridge/core.py
    L916 已填充即返回）保证无论何时创建都拿到完整设备名。
    t115：AWG_Vx/Vy/Vz（电极偏置 AWG）+ RamanModAWG 转 AWG 页卡片（device 页不再
    暴露参数）；AWG_electrodes 是 8 电极矩阵（非波形 AWG）继续排除。
    """
    from bridge.core import _AdapterFactory, _prepopulate_factory
    _prepopulate_factory()   # t109：幂等确保 registry 非空（装配顺序无关）
    excluded = {"AWG_electrodes"}   # t115：仅电极矩阵排除
    names = []
    for n in _AdapterFactory._REGISTRY:
        if n.startswith("AWG") or n in ("AddressingAWG", "SPMW_AWG", "PDM_AWG",
                                        "RamanModAWG"):
            if n not in excluded:
                names.append(n)
    return sorted(names)


class AWGPageUI(QtWidgets.QWidget):
    """AWG 独立页 = 普通 QWidget 卡片容器（嵌入 tab 可见）。

    QScrollArea（水平滚动）+ QHBoxLayout 横排卡片；每台 AWG = AWGCard
    （QFrame 边框 + 标题双击弹出/回嵌）；卡片内容 = AWGDockContent
    （w1 稳态 + w2 波形下拉 + w3 动态参数 + 波形图）。
    """

    def __init__(self, device_name: str = "AWGGenerator",
                 spec: Any = None, bridge: Any = None,
                 parent_block: Optional[QtWidgets.QWidget] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._device_name = device_name
        self._bridge = bridge
        self._cards: Dict[str, AWGCard] = {}
        self._build_ui()

    # ------------------------------------------------------------------
    # 构建：QScrollArea 水平滚动 + 卡片横排
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        # 工具栏：重新扫描全部（热更新）
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel("<b>AWG 控制台（卡片）</b>"))
        self.btn_rescan_all = QtWidgets.QPushButton("重新扫描波形")
        self.btn_rescan_all.setToolTip(
            "重新扫描 waveforms/awg_waveforms/ 并刷新全部卡片（热更新）")
        self.btn_rescan_all.clicked.connect(self.rescan_all)
        bar.addStretch(1)
        bar.addWidget(self.btn_rescan_all)
        lay.addLayout(bar)

        # 横排容器 + 水平滚动
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.container = QtWidgets.QWidget()
        self.cards_lay = QtWidgets.QHBoxLayout(self.container)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.setSpacing(8)
        self.cards_lay.addStretch(1)   # 卡不足时左对齐
        self.scroll.setWidget(self.container)
        lay.addWidget(self.scroll, stretch=1)

        for name in awg_card_devices():
            content = AWGDockContent(name, bridge=self._bridge)
            card = AWGCard(name, content, self.container)
            self._cards[name] = card
            # 插到 stretch 之前（横排）
            self.cards_lay.insertWidget(self.cards_lay.count() - 1, card)

    # ------------------------------------------------------------------
    # 热更新
    # ------------------------------------------------------------------
    def rescan_all(self) -> None:
        found = scan_waveforms()
        for card in self._cards.values():
            content = card.findChild(AWGDockContent)
            if content is not None:
                content.rescan_waveforms()
        print(f"[AWGPageUI] 已重新扫描波形：{len(found)} 个 py")

    # 热更新协议
    def disconnect_signals(self):
        for card in self._cards.values():
            content = card.findChild(AWGDockContent)
            if content is not None:
                content.shutdown()

    def shutdown(self):
        self.disconnect_signals()
