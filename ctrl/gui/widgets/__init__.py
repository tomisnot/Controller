# -*- coding: utf-8 -*-
"""
gui.widgets — 设备页肢体块基础组件包（P1 实施，t45）

新增组件（纯新增，不改旧代码）：
- BlockWidget      折叠设备块（header 36px + 内容容器 + footer）
- StatusLight      paintEvent 自绘圆灯（绿/红/灰/黄 四态）
- IndicatorButton  可点击状态灯按钮（点击弹 QMenu：断连/重连/删除/重试加载）
- ContextButton    底部加号按钮（P2 接热加载，P1 占位 + 点击信号）

设计依据：docs/gui_device_block_design.md v0.2（§1-§2，含 N1/N2/N3 评审增量）
+ docs/gui_qt_block_tech.md（gdb2 Qt 技术调研）
"""

from __future__ import annotations

from ctrl.gui.widgets.block_widget import BlockWidget
from ctrl.gui.widgets.context_button import ContextButton
from ctrl.gui.widgets.status_light import IndicatorButton, StatusLight

__all__ = [
    "BlockWidget",
    "ContextButton",
    "IndicatorButton",
    "StatusLight",
]
