# -*- coding: utf-8 -*-
"""
gui.widgets.status_light — 状态指示灯组件（P1，t45）

两类组件：
- StatusLight：paintEvent 自绘圆形指示灯，四态颜色（绿/红/灰/黄），只读展示。
- IndicatorButton：可点击状态灯按钮（QToolButton），点击弹出 QMenu：
    connected   → 「断连」「删除」
    failed      → 「重连」「删除」
    disconnected→ 「重连」「删除」
    unknown     → 「重试加载」
    connecting  → 无菜单（禁用）
  颜色严格由外部传入的桥接状态驱动（P1-1 红线：本组件不做任何 I/O，
  不调用 bridge，只消费调用方从 bridge.status() 缓存读出的 DeviceState）。

设计依据：docs/gui_device_block_design.md v0.2 §2（指示灯状态机，
含 N2 错误 tooltip / N3 禁用态三分）+ docs/gui_qt_block_tech.md §4.1。
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets


class StatusLight(QtWidgets.QWidget):
    """圆形状态指示灯（paintEvent 自绘，零依赖）。"""

    # 四态颜色（与 gdb2 调研一致）
    COLOR_MAP = {
        "green":  QtGui.QColor("#4CAF50"),   # 已连接
        "red":    QtGui.QColor("#F44336"),   # 失败
        "gray":   QtGui.QColor("#9E9E9E"),   # 未装配/离线
        "yellow": QtGui.QColor("#FFC107"),   # 连接中/告警
    }

    def __init__(self, color: str = "gray", size: int = 12, parent=None):
        super().__init__(parent)
        self._size = int(size)
        self._color = self.COLOR_MAP.get(color, self.COLOR_MAP["gray"])
        self.setFixedSize(self._size + 4, self._size + 4)

    def set_color(self, color: str) -> None:
        """按状态名设置颜色（未知状态回退灰色）。"""
        self._color = self.COLOR_MAP.get(color, self.COLOR_MAP["gray"])
        self.update()

    def color(self) -> QtGui.QColor:
        return self._color

    def paintEvent(self, event):  # noqa: N802（Qt 命名约定）
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(self._color)
        offset = 2
        painter.drawEllipse(
            QtCore.QRectF(offset, offset, self._size, self._size)
        )
        painter.end()

    def sizeHint(self):
        return QtCore.QSize(self._size + 4, self._size + 4)


class IndicatorButton(QtWidgets.QToolButton):
    """可点击状态灯按钮：灯 + 点击弹 QMenu。

    状态语义（v0.2 N3 三分 + N2 错误 tooltip）：
      unknown      → 灰 + 文字「未装配」
      connecting   → 黄 + 文字「连接中…」（菜单禁用）
      connected    → 绿 + 文字「已连接」
      failed       → 红 + 文字「错误」（tooltip 显示完整 last_error）
      disconnected → 灰红 + 文字「已断连」

    信号：
      actionRequested(str) — 用户选择菜单项后发出，
        'disconnect' / 'reconnect' / 'delete' / 'retry'；
        由页面（P3）接线到 bridge 操作。
    """

    actionRequested = QtCore.pyqtSignal(str)

    # 状态 → (颜色名, 状态文字, 菜单项)
    _STATE_META = {
        "unknown":      ("gray",   "未装配", ["重试加载"]),
        "connecting":   ("yellow", "连接中…", []),
        "connected":    ("green",  "已连接", ["断连", "删除"]),
        "failed":       ("red",    "错误",   ["重连", "删除"]),
        "disconnected": ("gray",   "已断连", ["重连", "删除"]),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = "unknown"
        self._last_error = ""
        self._actions_locked = False   # P3b：实验运行中菜单置灰（页面经 set_actions_locked 注入）
        self.setFixedSize(22, 22)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip("设备状态：未装配")
        self.clicked.connect(self._on_clicked)
        # 内嵌自绘圆灯（不可交互，仅展示）
        self._light = StatusLight(color="gray", size=12, parent=self)
        self._light.setEnabled(False)
        self._light.raise_()

    # ------------------------------------------------------------------
    # 菜单动作锁（P3b：实验运行中禁止断连/重连/删除——页面注入）
    # ------------------------------------------------------------------
    def set_actions_locked(self, locked: bool) -> None:
        """实验运行中置 True → 菜单项置灰（仍可查看，动作由页面守卫拒绝）。"""
        self._actions_locked = bool(locked)

    def actions_locked(self) -> bool:
        return self._actions_locked

    # ------------------------------------------------------------------
    # 状态设置（P1-1：由调用方从 bridge.status() 缓存读取后传入，本类零 I/O）
    # ------------------------------------------------------------------
    def set_device_state(self, state: str, last_error: str = "") -> None:
        """设置设备状态（unknown/connecting/connected/failed/disconnected）。

        last_error 仅在 failed 态用于 tooltip（N2：悬停显示完整错误）。
        """
        if state not in self._STATE_META:
            state = "unknown"
        self._state = state
        self._last_error = last_error or ""
        color_name, text, _menu = self._STATE_META[state]
        self._light.set_color(color_name)
        self.setToolTip(self._build_tooltip(text))
        self.update()

    def _build_tooltip(self, text: str) -> str:
        if self._state == "failed" and self._last_error:
            # N2：tooltip 显示完整 last_error（截断的摘要由 BlockWidget header 常驻）
            return f"设备状态：{text}\n最近错误：{self._last_error}"
        return f"设备状态：{text}"

    def state(self) -> str:
        return self._state

    # ------------------------------------------------------------------
    # 菜单
    # ------------------------------------------------------------------
    def _on_clicked(self) -> None:
        _color, _text, items = self._STATE_META[self._state]
        if not items:
            return  # connecting：无菜单
        menu = QtWidgets.QMenu(self)
        for label in items:
            action = menu.addAction(label)
            # P3b：实验运行中菜单置灰（动作由页面守卫拒绝兜底）
            action.setEnabled(not self._actions_locked)
            action.triggered.connect(
                lambda _checked=False, lbl=label: self._emit_action(lbl)
            )
        menu.exec_(QtCore.QPoint(
            self.mapToGlobal(self.rect().bottomLeft()).x(),
            self.mapToGlobal(self.rect().bottomLeft()).y(),
        ))

    def _emit_action(self, label: str) -> None:
        mapping = {"断连": "disconnect", "重连": "reconnect",
                   "删除": "delete", "重试加载": "retry"}
        self.actionRequested.emit(mapping.get(label, "delete"))

    # ------------------------------------------------------------------
    # 绘制：灯在按钮中央（QToolButton 默认不画图标的变体）
    # ------------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        # 让内嵌 StatusLight 居中显示在按钮上
        lw, lh = self._light.width(), self._light.height()
        self._light.move((self.width() - lw) // 2, (self.height() - lh) // 2)
        self._light.raise_()
