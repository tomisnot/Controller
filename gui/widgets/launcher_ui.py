# -*- coding: utf-8 -*-
"""
gui/widgets/launcher_ui.py — AWG/VSG 特殊启动器块 UI（P4b，t54）

设计 docs/gui_device_block_design.md v0.2 §6（用户蓝图 #7 AWG/VSG 例外）：
  - AWG 系（AWGGenerator / AWG_* 缺口）+ VSG 系设备 = launcher 块
  - 块内显示：状态灯（BlockWidget header 已承担）+ 「打开窗口」按钮
    （打开旧版独立窗口——AWG 8 独立子窗口 / VSG 窗口，P3 保留旧习惯，
    依据 t21 legacy_page_awg_vsg：多窗口并发操作习惯不能动）
  - 快捷参数行（1-2 个关键参数：frequency/power 的快速设置/回读）
  - 真正编辑仍在独立窗口（sim 模式跳过窗口实例化，Null 兜底）

与 BlockWidget 的关系：LauncherUI 是 body（内容区），由 DevicePage 装配；
「打开窗口」动作由页面统一接 gui.registry.get_window（sim 下不实例化）。
"""

from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from gui.base_device_ui import ScientificLineEdit, format_val, parse_scientific


class LauncherUI(QtWidgets.QWidget):
    """AWG/VSG 启动器块 body：打开窗口按钮 + 快捷参数行。

    信号：
      openWindowRequested(str) — 点击「打开窗口」（页面接 get_window，sim 跳过）
    """

    openWindowRequested = QtCore.pyqtSignal(str)

    # 快捷参数（按优先级取设备支持的 1-2 个关键参数）
    QUICK_PARAMS = ("frequency", "power", "phase", "output_state")

    def __init__(self, device_name: str, spec=None, bridge=None, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._spec = spec
        self._bridge = bridge

        # 懒初始化 bridge
        if self._bridge is None:
            try:
                from bridge.core import get_bridge
                self._bridge = get_bridge(sim_mode=True)
            except Exception:
                self._bridge = None

        self._quick_rows: list = []   # (param, lineedit, dot_label)
        self._build_ui()

    # ------------------------------------------------------------------
    # UI 构建
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # ── 打开窗口按钮（launcher 主动作） ──
        self.btn_open_window = QtWidgets.QPushButton("🪟 打开独立窗口")
        self.btn_open_window.setToolTip(
            "打开旧版独立控制窗口（AWG/VSG 完整编辑仍在此窗口，多窗口并发习惯保留）"
        )
        self.btn_open_window.clicked.connect(
            lambda: self.openWindowRequested.emit(self._device_name)
        )
        layout.addWidget(self.btn_open_window)

        # ── 快捷参数行（1-2 个关键参数：设置 + 回读） ──
        quick_params = self._pick_quick_params()
        for param in quick_params:
            row = self._build_quick_row(param)
            layout.addLayout(row)

        layout.addStretch(1)

    def _pick_quick_params(self) -> list:
        """选取设备支持的快捷参数（最多 2 个）。

        优先探测适配器实际支持（_SUPPORTED_PARAMS/_BASE_PARAMS/_EXTRA_PARAMS），
        否则按 QUICK_PARAMS 顺序取前 2 个。
        """
        supported = self._probe_supported()
        picked = [p for p in self.QUICK_PARAMS if p in supported]
        if not picked:
            picked = list(self.QUICK_PARAMS[:2])
        return picked[:2]

    def _probe_supported(self) -> set:
        """经 bridge.adapter() 探测适配器实际支持的参数集（黑盒纪律）。"""
        if self._bridge is None:
            return set()
        try:
            adapter = self._bridge.adapter(self._device_name)
        except Exception:
            return set()
        if adapter is None:
            return set()
        params: set = set()
        for attr in ("_SUPPORTED_PARAMS", "_BASE_PARAMS", "_EXTRA_PARAMS"):
            val = getattr(adapter, attr, None)
            if val:
                params |= set(val)
        return params

    def _build_quick_row(self, param: str) -> QtWidgets.QHBoxLayout:
        """快捷参数行：参数名 + scientific 输入 + 状态点 + 设置/回读。"""
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        label = QtWidgets.QLabel(self._param_label(param))
        label.setFixedWidth(64)
        row.addWidget(label)

        # 初始值（回读失败静默显示 0.0）
        initial = None
        try:
            if self._bridge is not None:
                initial = self._bridge.get(self._device_name, param)
        except Exception:
            initial = None
        edit = ScientificLineEdit(format_val(initial) if initial is not None else "0.0")
        edit.setFixedWidth(90)
        row.addWidget(edit)

        # 状态点（绿=最近一次 set 成功 / 红=失败；灰=未动）
        dot = QtWidgets.QLabel("●")
        dot.setStyleSheet("color: #9E9E9E;")
        dot.setFixedWidth(14)
        row.addWidget(dot)

        btn_set = QtWidgets.QPushButton("设")
        btn_set.setFixedWidth(28)
        btn_set.setToolTip(f"快捷设置 {param}")
        btn_set.clicked.connect(lambda checked=False, p=param, e=edit, d=dot: self._quick_set(p, e, d))
        row.addWidget(btn_set)

        btn_get = QtWidgets.QPushButton("读")
        btn_get.setFixedWidth(28)
        btn_get.setToolTip(f"快捷回读 {param}")
        btn_get.clicked.connect(lambda checked=False, p=param, e=edit, d=dot: self._quick_get(p, e, d))
        row.addWidget(btn_get)

        row.addStretch(1)
        self._quick_rows.append((param, edit, dot))
        return row

    @staticmethod
    def _param_label(param: str) -> str:
        labels = {
            "frequency": "频率",
            "power": "功率",
            "phase": "相位",
            "output_state": "输出",
        }
        return labels.get(param, param)

    # ------------------------------------------------------------------
    # 快捷 set/get（经 bridge，黑盒纪律）
    # ------------------------------------------------------------------
    def _quick_set(self, param: str, edit: ScientificLineEdit, dot: QtWidgets.QLabel) -> None:
        if self._bridge is None:
            dot.setStyleSheet("color: #F44336;")
            return
        try:
            value = parse_scientific(edit.text())
            self._bridge.set(self._device_name, param, value)
            dot.setStyleSheet("color: #4CAF50;")
        except Exception as exc:
            dot.setStyleSheet("color: #F44336;")
            print(f"[LauncherUI] 快捷设置 {self._device_name}.{param} 失败: {exc}")

    def _quick_get(self, param: str, edit: ScientificLineEdit, dot: QtWidgets.QLabel) -> None:
        if self._bridge is None:
            dot.setStyleSheet("color: #F44336;")
            return
        try:
            val = self._bridge.get(self._device_name, param)
            edit.setText(format_val(val) if val is not None else "0.0")
            dot.setStyleSheet("color: #4CAF50;")
        except Exception as exc:
            dot.setStyleSheet("color: #F44336;")
            print(f"[LauncherUI] 快捷回读 {self._device_name}.{param} 失败: {exc}")

    # ------------------------------------------------------------------
    # 热更新协议（可空实现；launcher 无定时器/子线程）
    # ------------------------------------------------------------------
    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass
