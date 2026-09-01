# -*- coding: utf-8 -*-
"""
gui/widgets/awg_page_ui.py — AWG 独立页（t88 S4 单页 → t107 多卡片重构）

t107 用户设计需求落地（简洁合理）：
  ① AWG 参数多 → 单独一页（保持）
  ② 保留自定义波形和参数设计（旧波形 py 机制：parameter_list/parameter_initial/
     计算函数——gui/waveform_register + waveforms/awg_waveforms/）
  ③ 多卡片，每卡对应一台 AWG（registry AWG 系自动列卡）
  ④ 双击卡片标题 → 独立窗口（AWGWaveformCard.openWindowRequested → 本页
     cardDetached(device) → 主程序弹 QDialog，可并发多开——旧习惯）
  ⑤ 波形 py 放指定文件夹（waveforms/awg_waveforms/），开机自动扫描建立卡片
  ⑥ 中途更换支持热更新（卡片「重新扫描」/页面「重新扫描全部」）
  ⑦ 每卡绑定一个 py，支持更换（下拉切换 → 卸载旧模块 reload 新模块）

红线：复用 bridge 波形三方法（upload_waveform/preview_waveform/trigger）+
稳态 set；两份键盘并存清晰（简单默认 sine 兜底 + 旧波形 py 自定义）。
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

from gui.base_device_ui import DeviceUIBase
from gui.waveform_register import scan_waveforms
from gui.widgets.awg_waveform_card import AWGWaveformCard


def awg_card_devices() -> List[str]:
    """registry 中 AWG 系设备（自动列卡）。

    规则：_AdapterFactory._REGISTRY 键中 AWG 系（AWGGenerator/AWG_*/AddressingAWG/
    SPMW_AWG/PDM_AWG），排除模板单参设备（AWG_Vx/Vy/Vz Keysight 33600 offset）与
    电极矩阵（AWG_electrodes）。
    """
    from bridge.core import _AdapterFactory
    excluded = {"AWG_Vx", "AWG_Vy", "AWG_Vz", "AWG_electrodes"}
    names = []
    for n in _AdapterFactory._REGISTRY:
        if n.startswith("AWG") or n in ("AddressingAWG", "SPMW_AWG", "PDM_AWG"):
            if n not in excluded:
                names.append(n)
    return sorted(names)


class AWGPageUI(DeviceUIBase):
    """AWG 独立页：多卡片容器（每卡一台 AWG + 波形 py 驱动）。

    信号：
      cardDetached(str) — 卡片双击/按钮请求独立窗口（主程序弹 QDialog，并发多开）
    """

    device_key = "AWGGenerator"
    skip_footer = True

    cardDetached = QtCore.pyqtSignal(str)

    # 类级默认：build_entire_widget（super().__init__ 内触发）在 __init__ 赋值前
    # 就需要 _cards——类级空 dict 兜底，build 时填充
    _cards: Dict[str, AWGWaveformCard] = {}

    def __init__(self, device_name: str = "AWGGenerator",
                 spec: Any = None, bridge: Any = None,
                 parent_block: Optional[QtWidgets.QWidget] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(device_name, spec=spec, bridge=bridge,
                         parent_block=parent_block, parent=parent)

    # ------------------------------------------------------------------
    # 完全自定义入口：卡片容器
    # ------------------------------------------------------------------
    def build_entire_widget(self) -> QtWidgets.QWidget:
        root = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(root)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        # ── 标题行 + 重新扫描全部（热更新）──
        head = QtWidgets.QHBoxLayout()
        head.addWidget(QtWidgets.QLabel("<b>AWG 控制台（多卡片）</b>"))
        self.btn_rescan_all = QtWidgets.QPushButton("重新扫描波形")
        self.btn_rescan_all.setToolTip(
            "重新扫描 waveforms/awg_waveforms/ 并刷新全部卡片（热更新）")
        self.btn_rescan_all.clicked.connect(self.rescan_all)
        head.addStretch(1)
        head.addWidget(self.btn_rescan_all)
        lay.addLayout(head)

        # ── 卡片滚动区 ──
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        container = QtWidgets.QWidget()
        self.cards_lay = QtWidgets.QVBoxLayout(container)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.setSpacing(6)
        scroll.setWidget(container)
        lay.addWidget(scroll, stretch=1)

        # ── 动作日志行 ──
        self.lbl_action = QtWidgets.QLabel("最近动作：—")
        self.lbl_action.setStyleSheet("color: #888; font-size: 11px;")
        lay.addWidget(self.lbl_action)

        self._build_cards()
        return root

    def _build_cards(self) -> None:
        """按 registry AWG 系自动建卡（开机即建立）。"""
        for name in awg_card_devices():
            card = AWGWaveformCard(name, bridge=self._bridge)
            card.openWindowRequested.connect(self._on_card_detach)
            self._cards[name] = card
            self.cards_lay.addWidget(card)

    def rescan_all(self) -> None:
        """重新扫描全部卡片（波形文件夹热更新）。"""
        found = scan_waveforms()
        for name, card in self._cards.items():
            card.rescan_waveforms()
        self.lbl_action.setText(f"已重新扫描波形：{len(found)} 个 py")

    def _on_card_detach(self, device: str) -> None:
        """卡片双击/按钮 → 独立窗口请求（主程序弹 QDialog，并发多开）。"""
        self.cardDetached.emit(device)

    def open_detached_window(self, device: str) -> Optional[QtWidgets.QDialog]:
        """独立窗口：QDialog 包一个新卡片实例（可并发多开——旧习惯）。"""
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            print(f"[AWGPageUI] offscreen：不弹独立窗口 {device}")
            return None
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(f"AWG 独立窗口 — {device}")
        lay = QtWidgets.QVBoxLayout(dialog)
        card = AWGWaveformCard(device, bridge=self._bridge)
        lay.addWidget(card)
        dialog.resize(520, 420)
        dialog.show()
        self.lbl_action.setText(f"已打开 {device} 独立窗口")
        return dialog

    def _refresh_conn_label(self):
        pass   # 卡片各自显示状态；页面级连接态并入卡片（t107）

    # 热更新协议（卡片自管理；页面无定时器/子线程）
    def disconnect_signals(self):
        for card in self._cards.values():
            card.disconnect_signals()

    def shutdown(self):
        for card in self._cards.values():
            card.shutdown()
