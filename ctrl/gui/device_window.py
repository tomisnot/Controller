# -*- coding: utf-8 -*-
"""
gui/device_window.py — 设备总览窗口（C6 交付）

继承 BaseWindow，用表格展示所有注册设备的实时状态。

功能：
- 从 load_specs() 加载全部 DeviceSpec
- 通过 bridge.get_bridge().status() 获取实时状态
- 刷新按钮 + QTimer 自动刷新（默认 2 秒间隔）
- 点击某行 → emit device_clicked(device_name) 信号，打开通用参数面板

设计原则：
- 黑盒：只通过 bridge API 访问设备，不直接 import 适配器/驱动
- sim 模式友好：桥接层在 sim 模式下装配 fake 适配器，status() 返回正常状态
"""

from __future__ import annotations

import sys
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PyQt5 import QtCore, QtWidgets

from ctrl.gui.base import BaseWindow


class DeviceOverviewWindow(BaseWindow):
    """设备总览窗口 —— 全设备状态一览。

    UI 布局：
    ┌─────────────────────────────────────────┐
    │  [🔄 刷新]  [⏸ 自动刷新: ON/OFF]       │ ← toolbar
    ├─────────────────────────────────────────┤
    │ Name | Model | Interface | Addr | Mode  │
    │ BlueEOM | EOM | socket | 192.168.1.19 | ...│
    │ ...                                   │ ← QTableWidget
    │                                         │
    │ Status: OK (32 devices connected)     │ ← status bar area
    └─────────────────────────────────────────┘

    信号：
        device_clicked(device_name: str) — 用户双击某行时发射
    """

    # 自定义信号：双击行 → 打开该设备的参数面板
    device_clicked = QtCore.pyqtSignal(str)

    def __init__(self, parent=None, tab=None):
        QtWidgets.QWidget.__init__(self, parent)
        BaseWindow.__init__(self, parent=parent, tab=tab)
        self.setWindowTitle("设备总览")
        self.resize(800, 500)

        # ── 核心数据 ──
        from ctrl.bridge.spec import load_specs
        self._specs = load_specs()          # {name: DeviceSpec}
        self._bridge = None                 # 懒初始化
        self._auto_refresh = True
        self._refresh_interval_ms = 2000
        self._last_status = {}              # {name: state_dict}

        self.creationInterface()

    def creationInterface(self):
        """构建 UI。"""
        # ── Layout（BaseWindow 是 QWidget，用 setLayout 而非 setCentralWidget）──
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # ── Toolbar ──
        toolbar = QtWidgets.QToolBar()
        toolbar.setMovable(False)
        toolbar.setIconSize(QtCore.QSize(16, 16))

        self.btn_refresh = QtWidgets.QPushButton("🔄 刷新")
        self.btn_refresh.clicked.connect(self.on_refresh)
        toolbar.addWidget(self.btn_refresh)

        self.lbl_auto = QtWidgets.QLabel("自动刷新: ")
        toolbar.addWidget(self.lbl_auto)

        self.cb_auto = QtWidgets.QCheckBox()
        self.cb_auto.setChecked(True)
        self.cb_auto.stateChanged.connect(self._on_auto_toggle)
        toolbar.addWidget(self.cb_auto)

        self.lbl_interval = QtWidgets.QLabel(" 间隔(ms): ")
        toolbar.addWidget(self.lbl_interval)

        self.sp_interval = QtWidgets.QSpinBox()
        self.sp_interval.setRange(500, 30000)
        self.sp_interval.setValue(self._refresh_interval_ms)
        self.sp_interval.valueChanged.connect(self._on_interval_change)
        toolbar.addWidget(self.sp_interval)

        toolbar.addSeparator()
        self.lbl_count = QtWidgets.QLabel(f"共 {len(self._specs)} 台设备")
        toolbar.addWidget(self.lbl_count)

        main_layout.addWidget(toolbar)

        # ── Table ──
        headers = ["设备名称", "型号/接口", "地址", "模式", "连接状态", "最近命令", "错误"]
        self.table = QtWidgets.QTableWidget(len(self._specs), len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSortingEnabled(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(self._on_table_double_click)

        # 设置列宽
        col_widths = [140, 130, 150, 70, 80, 200, 120]
        for i, w in enumerate(col_widths):
            self.table.setColumnWidth(i, w)

        main_layout.addWidget(self.table)

        # ── Status bar ──
        self.status_label = QtWidgets.QLabel("就绪")
        main_layout.addWidget(self.status_label)

        # ── QTimer ──
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.on_refresh)
        self._timer.start(self._refresh_interval_ms)

        # ── 初始填充 ──
        self._fill_table_static()
        self.on_refresh()

    # ------------------------------------------------------------------
    # 静态数据填充（spec 信息）
    # ------------------------------------------------------------------

    def _fill_table_static(self):
        """按 spec 填充 name / model / interface / address / mode 列。"""
        from ctrl.bridge.spec import list_by_mode

        # 排序：先 fake，再 real；各内部按名称排
        specs_sorted = sorted(
            self._specs.values(),
            key=lambda s: (0 if s.mode == "fake" else 1, s.name),
        )

        for row, spec in enumerate(specs_sorted):
            # Name
            self.table.setItem(row, 0, QtWidgets.QTableWidgetItem(spec.name))

            # Model / Interface
            model_parts = []
            if spec.cmd_table:
                model_parts.append(spec.cmd_table)
            if spec.scpi_family:
                model_parts.append(spec.scpi_family)
            if spec.driver:
                model_parts.append(spec.driver)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(
                " / ".join(model_parts) if model_parts else "—"
            ))

            # Address
            addr = ""
            if spec.ip and spec.port:
                addr = f"{spec.ip}:{spec.port}"
            elif spec.address:
                addr = spec.address
            elif spec.serial_port:
                addr = spec.serial_port
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(addr or "—"))

            # Mode
            mode_item = QtWidgets.QTableWidgetItem(spec.mode)
            if spec.mode == "fake":
                mode_item.setForeground(QtCore.Qt.blue)
            self.table.setItem(row, 3, mode_item)

    # ------------------------------------------------------------------
    # 实时状态刷新
    # ------------------------------------------------------------------

    def _get_bridge(self):
        """懒初始化 bridge（避免在无 GUI 环境 import）。

        独立运行本窗口时，若 SIM_MODE 未显式禁用，先注入 sim 模拟
        （enable_all + enable_wiring_all），使适配器走模拟路径、
        设备显示"已连接"；真机模式（SIM_MODE=0）则直连硬件。
        """
        if self._bridge is None:
            import os
            if os.environ.get("SIM_MODE", "1") != "0":
                try:
                    from ctrl.sim.sim_bootstrap import enable_all, enable_wiring_all
                    enable_all(force=True)
                    enable_wiring_all(force=True)
                except Exception as exc:  # 模拟注入失败不阻断窗口
                    print(f"[device_window] sim bootstrap skipped: {exc}")
            from ctrl.bridge.core import get_bridge
            self._bridge = get_bridge()
            self._bridge.open()  # 装配 + open 全部适配器
        return self._bridge

    def on_refresh(self):
        """从 bridge 拉取最新状态并更新表格。"""
        try:
            bridge = self._get_bridge()
        except Exception as exc:
            self.status_label.setText(f"Bridge 初始化失败: {exc}")
            return

        try:
            states = bridge.status()
        except Exception as exc:
            self.status_label.setText(f"status() 异常: {exc}")
            return

        self._last_status = states

        # 更新每个行的状态列（排序与 _fill_table_static 一致）
        specs_sorted = sorted(
            self._specs.values(),
            key=lambda s: (0 if s.mode == "fake" else 1, s.name),
        )
        for row, spec in enumerate(specs_sorted):
            name = spec.name
            ds = states.get(name)
            if ds is None:
                continue  # 还未装配

            state_dict = ds.to_dict() if hasattr(ds, 'to_dict') else ds
            connected = state_dict.get("connected", False)
            last_error = state_dict.get("last_error", "")
            last_cmd = ""

            # 从命令日志提取最近一条命令
            try:
                log = bridge.command_log(device=name)
                if log:
                    last_entry = log[-1]
                    last_cmd = f"{last_entry.param}={last_entry.value!r}"[:40]
            except Exception:
                pass

            # 连接状态
            conn_text = "✓" if connected else "✗"
            self.table.setItem(row, 4, QtWidgets.QTableWidgetItem(conn_text))

            # 最近命令
            self.table.setItem(row, 5, QtWidgets.QTableWidgetItem(last_cmd))

            # 错误
            err_item = QtWidgets.QTableWidgetItem(last_error if last_error else "—")
            if last_error:
                err_item.setForeground(QtCore.Qt.red)
            self.table.setItem(row, 6, err_item)

        # 汇总计数
        def _is_ok(s):
            return s.is_ok() if hasattr(s, 'is_ok') else getattr(s, 'connected', False)
        ok_count = sum(1 for s in states.values() if _is_ok(s))
        self.lbl_count.setText(
            f"共 {len(states)} 台设备 | OK={ok_count} | ERR={len(states) - ok_count}"
        )
        self.status_label.setText(f"已刷新 ({QtCore.QDateTime.currentDateTime().toString('hh:mm:ss')})")

    # ------------------------------------------------------------------
    # 事件处理
    # ------------------------------------------------------------------

    def _on_auto_toggle(self, state):
        self._auto_refresh = (state == QtCore.Qt.Checked)

    def _on_interval_change(self, value):
        self._refresh_interval_ms = value
        if self._auto_refresh:
            self._timer.stop()
            self._timer.start(value)

    def _on_table_double_click(self, index):
        """双击行 → 提取设备名 → 发射信号。"""
        row = index.row()
        # 取第 0 列（设备名称）
        item = self.table.item(row, 0)
        if item:
            device_name = item.text()
            self.device_clicked.emit(device_name)

    def closeEvent(self, event):
        """关闭时清理。"""
        self._timer.stop()
        if self._bridge:
            try:
                self._bridge.close()
            except Exception:
                pass
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# 独立运行入口（仅用于测试/调试）
# ---------------------------------------------------------------------------

def _main():
    """独立运行此窗口（需 PyQt5）。"""
    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication(sys.argv)
    win = DeviceOverviewWindow()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    _main()
