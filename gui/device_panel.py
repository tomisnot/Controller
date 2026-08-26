# -*- coding: utf-8 -*-
"""
gui/device_panel.py — 规格驱动通用参数面板（C6 交付）

根据 DeviceSpec 自动生成参数表格，支持 set/get。

功能：
- 读取设备对应的 DeviceSpec（从 instrument_registry.json）
- 根据 spec 的已知属性 + 统一参数名规范，生成参数表格
- 每行：参数名 / 当前值 / 单位 / 设置按钮 / 回读按钮
- 走 bridge.set(device, param, value) / bridge.get(device, param)
- sim 模式下显示最近命令是否 matched

设计原则：
- 黑盒：只通过 bridge API 访问设备，不直接 import 适配器/驱动
- 规格驱动：新增设备的参数自动出现（只要 registry 中有对应 spec）
- 对无 spec 参数的设备也兼容：用 adapter.status() 的 extra 信息兜底
"""

from __future__ import annotations

import sys
import os
from typing import Any, Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from PyQt5 import QtCore, QtWidgets

from gui.base import BaseWindow


# ── 预定义参数元数据 ──
# {param_name: (display_label, default_unit, type_hint)}
# type_hint: "float" | "int" | "bool" | "str"
_PARAM_META: Dict[str, Tuple[str, str, str]] = {
    # 通用
    "output_state":   ("输出状态",   "",        "str"),
    "state":          ("状态",      "",        "str"),
    # EOM / 激光
    "frequency":      ("频率",       "Hz",      "float"),
    "power":          ("功率",       "dBm",     "float"),
    "phase":          ("相位",       "rad",     "float"),
    # 微波
    "raman_freq":     ("拉曼频率",   "Hz",      "float"),
    "mw_freq":        ("微波频率",   "Hz",      "float"),
    # 延时
    "delay":          ("延迟",       "s",       "float"),
    "delay_reference":("延迟参考",   "",        "str"),
    "trigger_source": ("触发源",     "",        "str"),
    # 电极
    "voltage":        ("电压",       "V",       "float"),
    "offset":         ("偏移",       "V",       "float"),
    # AWG / VSG
    "waveform_name":  ("波形名称",   "",        "str"),
    "waveform_type":  ("波形类型",   "",        "str"),
    "arb_state":      ("ARB 使能",   "",        "bool"),
    "iq_state":       ("IQ 调制",    "",        "bool"),
    # 脉冲序列
    "n_runs":         ("运行次数",   "",        "int"),
    # 射频
    "modulation_type":("调制类型",   "",        "str"),
    "modulation_frequency": ("调制频率", "Hz",  "float"),
    "modulation_depth": ("调制深度", "%",       "float"),
    # 阻抗
    "output_impedance": ("输出阻抗", "Ω",       "str"),
    "clock_frequency":  ("时钟频率", "Hz",      "float"),
    "ramp_time":        ("斜坡时间", "s",       "float"),
    "burst_count":      ("脉冲串数", "",        "int"),
    "pulse_width":      ("脉冲宽度", "s",       "float"),
}


class DevicePanel(BaseWindow):
    """设备通用参数面板 —— 规格驱动的动态参数表格。

    UI 布局：
    ┌──────────────────────────────────────────────┐
    │  📡 BlueEOM  —  socket / 192.168.1.19:5025  │ ← header
    ├──────────────────────────────────────────────┤
    │ Parameter │ Value │ Unit │ Set │ Get │ CmdLog│
    │ frequency │ ...   │ Hz   │ [→] │[←] │ ...   │
    │ power     │ ...   │ dBm  │ [→] │[←] │ ...   │
    │ phase     │ ...   │ rad  │ [→] │[←] │ ...   │
    ├──────────────────────────────────────────────┤
    │ 模拟模式: 命令日志显示 matched=True/False    │
    └──────────────────────────────────────────────┘
    """

    def __init__(self, device_name: str, parent=None, tab=None):
        """
        Args:
            device_name:  要控制的设备逻辑名（与 instrument_registry.json 一致）
            parent:       父窗口（ExpControl 或 DeviceOverviewWindow）
            tab:          所属 QTabWidget 页
        """
        # 必须先调 QWidget.__init__（BaseWindow 约定），再调 BaseWindow.__init__
        QtWidgets.QWidget.__init__(self, parent)
        BaseWindow.__init__(self, parent=parent, tab=tab)
        self._device_name = device_name
        self.setWindowTitle(f"设备参数 — {device_name}")
        self.resize(700, 400)

        # 核心组件
        self._bridge = None
        self._last_cmd_log = []

        self.creationInterface()

    def creationInterface(self):
        """构建 UI。"""
        # BaseWindow 是 QWidget，用 setLayout 而非 setCentralWidget
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # ── Header ──
        header_widget = self._build_header()
        main_layout.addWidget(header_widget)

        # ── Table ──
        headers = ["参数名", "值", "单位", "设置", "回读"]
        self.param_table = QtWidgets.QTableWidget(0, len(headers))
        self.param_table.setHorizontalHeaderLabels(headers)
        self.param_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.param_table.verticalHeader().setVisible(False)
        self.param_table.horizontalHeader().setStretchLastSection(True)

        col_widths = [120, 150, 70, 60, 50]
        for i, w in enumerate(col_widths):
            self.param_table.setColumnWidth(i, w)

        main_layout.addWidget(self.param_table)

        # ── Command log (sim mode) ──
        self.cmd_text = QtWidgets.QPlainTextEdit()
        self.cmd_text.setReadOnly(True)
        self.cmd_text.setMaximumHeight(100)
        self.cmd_text.setPlaceholderText("最近命令日志（sim 模式可见 matched 状态）")
        main_layout.addWidget(self.cmd_text)

        # ── Status ──
        self.status_label = QtWidgets.QLabel("")
        main_layout.addWidget(self.status_label)

        # ── 懒初始化并填充 ──
        self._populate_params()

    # ------------------------------------------------------------------
    # Header 区域
    # ------------------------------------------------------------------

    def _build_header(self) -> QtWidgets.QWidget:
        """构建顶部信息栏。"""
        widget = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 4)

        # Refresh button
        btn_refresh = QtWidgets.QPushButton("🔄 刷新")
        btn_refresh.clicked.connect(self._on_refresh)
        layout.addWidget(btn_refresh)

        # Device info label
        self.lbl_device_info = QtWidgets.QLabel(f"加载中... ({self._device_name})")
        layout.addWidget(self.lbl_device_info)

        # Spacer
        layout.addStretch()

        # Manual refresh interval hint
        lbl_sim = QtWidgets.QLabel("")
        self.lbl_mode = lbl_sim
        layout.addWidget(lbl_sim)

        return widget

    # ------------------------------------------------------------------
    # 参数列表填充
    # ------------------------------------------------------------------

    def _populate_params(self):
        """根据 spec 和预定义元数据生成参数行。"""
        from bridge.spec import get_spec

        spec = get_spec(self._device_name)

        if spec is None:
            self.lbl_device_info.setText(f"未找到设备: {self._device_name}")
            self.status_label.setText("该设备暂无 DeviceSpec")
            return

        # 更新 header
        addr_parts = []
        if spec.ip and spec.port:
            addr_parts.append(f"{spec.ip}:{spec.port}")
        elif spec.address:
            addr_parts.append(spec.address)
        elif spec.serial_port:
            addr_parts.append(spec.serial_port)
        addr_str = ", ".join(addr_parts) or "—"

        self.lbl_device_info.setText(
            f"{self._device_name}  —  {spec.driver or '—'} / {addr_str}"
        )

        # 确定哪些参数需要展示
        # 策略：扫描所有有定义的参数名 → 检查 bridge adapter 是否有对应 get/set 能力
        param_list = self._build_param_list(spec)

        # 填充表格
        self.param_table.setRowCount(len(param_list))

        for row, (param_name, display_label, unit, type_hint) in enumerate(param_list):
            # Parameter name
            self.param_table.setItem(row, 0, QtWidgets.QTableWidgetItem(display_label))

            # Value (初始占位符)
            val_item = QtWidgets.QTableWidgetItem("—")
            val_item.setForeground(QtCore.Qt.gray)
            self.param_table.setItem(row, 1, val_item)

            # Unit
            self.param_table.setItem(row, 2, QtWidgets.QTableWidgetItem(unit))

            # Set button
            set_btn = QtWidgets.QPushButton("→")
            set_btn.setToolTip(f'设定 {display_label}({param_name})')
            set_btn.clicked.connect(lambda checked, r=row: self._on_set(r))
            self.param_table.setCellWidget(row, 3, set_btn)

            # Get button
            get_btn = QtWidgets.QPushButton("←")
            get_btn.setToolTip(f'回读 {display_label}({param_name})')
            get_btn.clicked.connect(lambda checked, r=row: self._on_get(r))
            self.param_table.setCellWidget(row, 4, get_btn)

        # 保存参数映射供回调使用
        self._param_rows = param_list
        self._spec = spec

        self.status_label.setText(f"{len(param_list)} 个参数已加载")

    def _build_param_list(self, spec) -> List[Tuple[str, str, str, str]]:
        """构建参数列表 [(param_name, display_label, unit, type_hint), ...]。

        优先使用 spec 的字段信息（如 cmd_table、scpi_family），再结合
        _PARAM_META 预定义元数据。
        """
        result = []

        # 根据设备的 cmd_table / driver 推断可用参数集
        active_params = self._infer_active_params(spec)

        for param_name in sorted(active_params):
            meta = _PARAM_META.get(param_name)
            if meta is None:
                # 未知参数名：用默认显示名
                display_label = param_name.replace("_", " ").title()
                unit = ""
                type_hint = "float"
            else:
                display_label, unit, type_hint = meta
            result.append((param_name, display_label, unit, type_hint))

        # 如果没有可推断的参数，给一个提示行
        if not result:
            result.append(("status", "设备状态", "", "str"))

        return result

    def _infer_active_params(self, spec) -> set:
        """根据 DeviceSpec 推断该设备支持的参数名集合。

        规则：
        - SCPI 设备（socket/pyvisa）且 cmd_table 非空 → 常见 setpoint 参数
        - Serial 设备 → 仅 state / output_state
        - 串口/脉冲 → 不显示参数面板（无 setpoint 协议）
        - 默认 fallback → 通用参数
        """
        driver = spec.driver or ""
        cmd_table = spec.cmd_table or ""
        scpi_family = spec.scpi_family or ""

        # 判断是否为 setpoint 类设备
        is_setpoint = False

        if driver in ("pyvisa", "socket"):
            is_setpoint = True
        elif "SDG" in scpi_family or "siglent" in scpi_family.lower():
            is_setpoint = True
        elif "AWG" in cmd_table or "eom" in cmd_table.lower():
            is_setpoint = True

        if is_setpoint:
            # SetpointPort 典型参数
            return {
                "frequency", "power", "phase", "offset", "voltage",
                "output_state", "arb_state", "iq_state",
                "waveform_name", "waveform_type",
                "delay", "modulation_type", "modulation_frequency",
                "clock_frequency", "ramp_time", "burst_count",
            }
        elif driver in ("DummySerial", "Serial"):
            return {"state", "output_state"}
        else:
            # 兜底：通用 setpoint 参数
            return {"frequency", "power", "output_state", "state"}

    # ------------------------------------------------------------------
    # Bridge API 调用
    # ------------------------------------------------------------------

    def _get_bridge(self):
        """懒初始化 bridge。"""
        if self._bridge is None:
            from bridge.core import get_bridge
            try:
                self._bridge = get_bridge()
                self._bridge.open()
            except Exception as exc:
                self.status_label.setText(f"Bridge 不可用: {exc}")
                return None
        return self._bridge

    # ------------------------------------------------------------------
    # 事件处理
    # ------------------------------------------------------------------

    def _on_refresh(self):
        """刷新参数值和命令日志。"""
        bridge = self._get_bridge()
        if bridge is None:
            return

        # 刷新状态
        try:
            states = bridge.status(name=self._device_name)
            ds = states.get(self._device_name)
            if ds:
                sd = ds.to_dict() if hasattr(ds, 'to_dict') else ds
                connected = sd.get("connected", False)
                self.lbl_mode.setText(
                    f"{'●' if connected else '○'} {'sim' if ds.sim_mode else 'real'}"
                )
        except Exception:
            pass

        # 尝试回读所有参数
        for row, (param_name, display_label, unit, type_hint) in \
                enumerate(getattr(self, '_param_rows', [])):
            try:
                val = bridge.get(self._device_name, param_name)
                if val is not None:
                    try:
                        float_val = float(val)
                        formatted = f"{float_val:.6g}" if abs(float_val) > 0.001 else f"{float_val:.2e}"
                    except (ValueError, TypeError):
                        formatted = str(val)
                    self.param_table.item(row, 1).setText(formatted)
                    self.param_table.item(row, 1).setForeground(QtCore.Qt.darkGreen)
                else:
                    self.param_table.item(row, 1).setText("—")
                    self.param_table.item(row, 1).setForeground(QtCore.Qt.gray)
            except NotImplementedError:
                # 适配器不支持此参数的 get
                self.param_table.item(row, 1).setText("N/A")
                self.param_table.item(row, 1).setForeground(QtCore.Qt.gray)
            except Exception:
                self.param_table.item(row, 1).setText("ERR")
                self.param_table.item(row, 1).setForeground(QtCore.Qt.red)

        # 更新命令日志
        self._update_command_log(bridge)
        self.status_label.setText(f"{self._device_name} 已刷新")

    def _on_set(self, row):
        """弹出输入框，向设备发送设定值。"""
        if row >= len(getattr(self, '_param_rows', [])):
            return

        param_name, display_label, unit, type_hint = self._param_rows[row]
        bridge = self._get_bridge()
        if bridge is None:
            return

        # 对话框输入
        ok, text = QtWidgets.QInputDialog.getText(
            self,
            f"设定 {display_label}",
            f"请输入 {display_label} 的值（单位: {unit or '无'}）:\n"
            f"参数名: {param_name}\n"
            f"类型: {type_hint}",
            QtWidgets.QLineEdit.Normal,
            "",
        )
        if not ok or not text.strip():
            return

        # 解析数值
        try:
            value = self._parse_value(text.strip(), type_hint)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(
                self, "输入错误", f"无法将 '{text}' 转换为 {type_hint}: {exc}"
            )
            return

        # 发送设定
        try:
            bridge.set(self._device_name, param_name, value, unit=unit)
            # 刷新以显示新值
            self._on_refresh()
        except Exception as exc:
            QtWidgets.QMessageBox.critical(
                self, "设定失败",
                f"set('{param_name}', {value!r}) 异常:\n{exc}"
            )

    def _on_get(self, row):
        """回读单个参数。"""
        if row >= len(getattr(self, '_param_rows', [])):
            return

        param_name, display_label, unit, type_hint = self._param_rows[row]
        bridge = self._get_bridge()
        if bridge is None:
            return

        try:
            val = bridge.get(self._device_name, param_name, unit=unit)
            if val is None:
                QtWidgets.QMessageBox.information(self, "回读结果",
                                                  f"{display_label} = (None)\n适配器可能不支持此参数的回读")
            else:
                try:
                    fv = float(val)
                    display_val = f"{fv:.6g}" if abs(fv) > 0.001 else f"{fv:.2e}"
                except (ValueError, TypeError):
                    display_val = str(val)
                QtWidgets.QMessageBox.information(self, "回读结果",
                                                  f"{display_label} = {display_val} {unit}")
        except NotImplementedError:
            QtWidgets.QMessageBox.information(self, "不支持",
                                              f"{display_label} 的回读不受此适配器支持")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "回读失败",
                                           f"get('{param_name}') 异常:\n{exc}")

    def _update_command_log(self, bridge):
        """在底部文本框显示最近的命令日志。"""
        try:
            log = bridge.command_log(device=self._device_name)[-10:]  # 最近10条
        except Exception:
            log = []

        self._last_cmd_log = log
        lines = []
        for entry in log:
            ts_str = f"{entry.ts:.1f}" if hasattr(entry, 'ts') else "?"
            ok_str = "OK" if entry.ok else f"ERR:{entry.error}"
            lines.append(f"[{ts_str}] {entry.param}={entry.value!r} [{ok_str}]")

        self.cmd_text.setPlainText("\n".join(lines) if lines else "(无命令记录)")

    @staticmethod
    def _parse_value(text: str, type_hint: str) -> Any:
        """根据 type_hint 解析字符串值。"""
        if type_hint == "int":
            return int(text)
        elif type_hint == "bool":
            return text.lower() in ("true", "1", "on", "yes")
        elif type_hint == "str":
            return text
        else:  # float (default)
            return float(text)

    def closeEvent(self, event):
        """关闭时清理。"""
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
    """独立运行某设备的参数面板（需 PyQt5）。"""
    if len(sys.argv) < 2:
        print(f"用法: python {sys.argv[0]} <device_name>")
        print(f"可用设备: ")
        from bridge.spec import print_summary
        print_summary()
        return

    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication(sys.argv)
    win = DevicePanel(sys.argv[1])
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    _main()
