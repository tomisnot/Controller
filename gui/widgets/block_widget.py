# -*- coding: utf-8 -*-
"""
gui.widgets.block_widget — 可折叠设备块组件（P1，t45）

实现 docs/gui_device_block_design.md v0.2 §1-§2 的 BlockWidget：
- header 36px 固定：折叠箭头（▶/▼）+ 设备名 + 状态文字 + 指示灯按钮（可点击弹菜单）
- content 容器：setVisible 折叠切换（零动画，gdb2 §1.2 推荐）
- footer：最近命令 + UI 模块文件名（设计 §5.3 模板内置；随内容区展开显示）
- 折叠/展开状态机（设计 §2.4）：
    connected      → 可任意开闭 + body 可编辑；自动展开仅限"运行中单块状态转换"
                     （N1 批量例外：首次装配/批量连接保持折叠只更新灯色）
    failed/disconnected → 强制折叠 + body 禁用 + 手动展开被拒（点击提示"请重连"，N3）
    unknown        → 折叠 + 禁用（"未装配"）
    connecting     → 保持当前形态（过渡）
- QSettings 折叠记忆仅在 connected 态生效（失败/断开强制折叠覆盖记忆）
- N2：failed 态 header 常驻截断错误摘要 + tooltip 完整 last_error

信号：
  actionRequested(str)  — 转发 IndicatorButton 菜单动作（P3 接线 bridge）
  promptReconnect(str)  — 禁用态点击块体时发出（页面提示"请重连"，N3）
  expansionChanged(bool) — 展开态变化（页面可记忆 QSettings）
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from gui.widgets.status_light import IndicatorButton

# QSettings 组织/应用名（与设计 §4.2 约定一致）
_ORG = "Controller"
_APP = "DevicePage"


class BlockWidget(QtWidgets.QWidget):
    """可折叠设备块：header + 内容容器 + footer。"""

    actionRequested = QtCore.pyqtSignal(str)
    promptReconnect = QtCore.pyqtSignal(str)
    expansionChanged = QtCore.pyqtSignal(bool)

    # 状态 → (状态文字, 是否可展开/编辑)
    _STATE_META = {
        "unknown":      ("未装配", False),
        "connecting":   ("连接中…", False),
        "connected":    ("已连接", True),
        "failed":       ("错误", False),
        "disconnected": ("已断连", False),
    }

    def __init__(self, device_name: str, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._state = "unknown"
        self._last_error = ""
        self._bulk_mode = False          # N1：批量装配模式（抑制自动展开）
        self._prev_state = "unknown"     # 状态转换检测（N1 自动展开条件）
        self._collapsed = True

        self.setObjectName("BlockWidget")
        self.setStyleSheet(self._style_sheet())

        # ── 主布局 ──
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self._header = self._build_header()
        main_layout.addWidget(self._header)

        # ── 内容容器（折叠 = setVisible(False)，零动画） ──
        self.content_widget = QtWidgets.QWidget()
        self.content_layout = QtWidgets.QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(8, 4, 8, 8)
        self.content_layout.setSpacing(6)
        self.content_widget.setVisible(False)
        main_layout.addWidget(self.content_widget)

        # ── 底部细线（块间分隔） ──
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setStyleSheet("background: palette(mid); color: palette(mid); max-height: 1px;")
        main_layout.addWidget(line)

        # header 点击：connected 态 toggle；禁用态 → promptReconnect（N3）
        self._header.mousePressEvent = self._on_header_click  # type: ignore

        # 初始态 = unknown：折叠 + 禁用 + "未装配"文字（N3）
        self.set_device_state("unknown")

    # ------------------------------------------------------------------
    # 构建
    # ------------------------------------------------------------------
    def _build_header(self) -> QtWidgets.QWidget:
        widget = QtWidgets.QWidget()
        widget.setFixedHeight(36)
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(6)

        self.arrow = QtWidgets.QLabel("▶")
        self.arrow.setFixedWidth(16)
        layout.addWidget(self.arrow)

        self.title_label = QtWidgets.QLabel(self._device_name)
        font = QtGui.QFont()
        font.setBold(True)
        self.title_label.setFont(font)
        layout.addWidget(self.title_label)

        # 状态文字（N2：failed 态常驻截断错误摘要；N3：unknown 显示"未装配"）
        self.status_label = QtWidgets.QLabel("")
        self.status_label.setStyleSheet("color: gray;")
        layout.addWidget(self.status_label)

        layout.addStretch()

        # 指示灯按钮（可点击弹菜单）
        self.indicator = IndicatorButton(self)
        self.indicator.actionRequested.connect(self.actionRequested)
        layout.addWidget(self.indicator)

        return widget

    def _build_footer(self) -> None:
        """模板 footer（设计 §5.3）：最近命令 + UI 模块文件名。"""
        self.footer_widget = QtWidgets.QWidget()
        footer_layout = QtWidgets.QVBoxLayout(self.footer_widget)
        footer_layout.setContentsMargins(0, 2, 0, 0)
        footer_layout.setSpacing(0)
        self.recent_command_label = QtWidgets.QLabel("最近命令: —")
        self.recent_command_label.setStyleSheet("color: gray; font-size: 11px;")
        self.ui_module_label = QtWidgets.QLabel("UI: —")
        self.ui_module_label.setStyleSheet("color: gray; font-size: 11px;")
        footer_layout.addWidget(self.recent_command_label)
        footer_layout.addWidget(self.ui_module_label)
        self.content_layout.addWidget(self.footer_widget)

    @staticmethod
    def _style_sheet() -> str:
        return """
            BlockWidget QLabel { background: transparent; }
            BlockWidget QWidget#block_header:hover { background: rgba(240,240,240,0.5); }
        """

    # ------------------------------------------------------------------
    # 内容管理
    # ------------------------------------------------------------------
    def add_content_widget(self, widget: QtWidgets.QWidget) -> None:
        """添加设备 UI 到内容区（footer 之前插入，保持 footer 沉底）。"""
        if not hasattr(self, "footer_widget"):
            self._build_footer()
        self.content_layout.insertWidget(self.content_layout.count() - 1, widget)

    def set_recent_command(self, text: str) -> None:
        if hasattr(self, "recent_command_label"):
            self.recent_command_label.setText(f"最近命令: {text}")

    def set_ui_module(self, text: str) -> None:
        if hasattr(self, "ui_module_label"):
            self.ui_module_label.setText(f"UI: {text}")

    # ------------------------------------------------------------------
    # 折叠/展开（connected 态可任意开闭；其余强制折叠）
    # ------------------------------------------------------------------
    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_expanded(self, expanded: bool) -> bool:
        """请求展开/折叠。

        返回 False = 被拒绝（非 connected 态不可展开，设计 §2.4 规则 4）。
        """
        can_expand = self._state == "connected"
        if expanded and not can_expand:
            return False
        self._collapsed = not expanded
        self.content_widget.setVisible(expanded)
        self.arrow.setText("▼" if expanded else "▶")
        self.expansionChanged.emit(expanded)
        # QSettings 记忆仅在 connected 态生效（设计 §2.4 规则 2）
        if self._state == "connected":
            self._remember_fold()
        return True

    def _on_header_click(self, event: QtGui.QMouseEvent) -> None:
        if self._state == "connected":
            self.set_expanded(self._collapsed)
        else:
            # N3：禁用态点击块体 → 提示"请重连"
            self.promptReconnect.emit(self._device_name)

    # ------------------------------------------------------------------
    # 状态机（设计 §2.4 + N1/N2/N3）
    # ------------------------------------------------------------------
    def set_bulk_mode(self, enabled: bool) -> None:
        """N1：批量装配/批量重连模式——抑制"自动展开"（只更新灯色）。"""
        self._bulk_mode = enabled

    def set_device_state(self, state: str, last_error: str = "") -> None:
        """设置设备状态并联动块形态。

        状态转换规则（§2.4）：
          → connected：单块运行中状态转换时自动展开（N1）；批量模式保持折叠；
                       QSettings 折叠记忆恢复
          → failed/disconnected/unknown：强制折叠 + body 禁用 + 手动展开被拒
          → connecting：保持当前形态
        """
        if state not in self._STATE_META:
            state = "unknown"
        self._prev_state = self._state
        self._state = state
        self._last_error = last_error or ""

        text, editable = self._STATE_META[state]
        self.status_label.setText(self._status_text(text))
        self.indicator.set_device_state(state, last_error)
        self._apply_enabled(editable)

        if state == "connected":
            self._on_connected()
        elif state in ("failed", "disconnected", "unknown"):
            self._force_collapsed()

    def _status_text(self, base_text: str) -> str:
        if self._state == "failed" and self._last_error:
            # N2：header 常驻截断错误摘要（完整错误在 tooltip）
            snippet = self._last_error[:40]
            return f"错误: {snippet}…"
        return base_text

    def _apply_enabled(self, editable: bool) -> None:
        # body（内容区 + footer）随状态启用/禁用；header 仅样式区分
        self.content_widget.setEnabled(editable)
        if hasattr(self, "footer_widget"):
            self.footer_widget.setEnabled(editable)
        if editable:
            self._header.setStyleSheet("")
        else:
            self._header.setStyleSheet("background: rgba(230,230,230,0.6);")

    def _on_connected(self) -> None:
        # N1：自动展开仅限"运行中单块状态转换"（failed/disconnected/unknown→connected）；
        # 批量模式（首次装配/批量重连）→ 保持折叠、只更新灯色。
        transition = self._prev_state in ("failed", "disconnected", "unknown")
        if not transition:
            return  # 重新上报同一状态：保持当前形态
        if self._bulk_mode:
            self._force_collapsed()
        else:
            self.set_expanded(True)

    def _force_collapsed(self) -> None:
        # 强制折叠 + 禁用（手动展开被拒由 set_expanded 守卫实现）
        self._collapsed = True
        self.content_widget.setVisible(False)
        self.arrow.setText("▶")
        self.expansionChanged.emit(False)

    # ------------------------------------------------------------------
    # QSettings 折叠记忆（设计 §4.2 规则 3：仅 connected 态生效）
    # ------------------------------------------------------------------
    def _settings_key(self) -> str:
        return f"fold/{self._device_name}"

    def _remember_fold(self) -> None:
        settings = QtCore.QSettings(_ORG, _APP)
        settings.setValue(self._settings_key(), self._collapsed)

    def _load_fold_memory(self):
        settings = QtCore.QSettings(_ORG, _APP)
        value = settings.value(self._settings_key(), None)
        if value is None:
            return None
        return str(value).lower() == "true"
