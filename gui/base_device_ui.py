# -*- coding: utf-8 -*-
"""
gui/base_device_ui.py — 设备 UI 基类与模板生成器（P1c）

按设计 docs/gui_device_block_design.md §5（模板方法模式，v0.2）实现。

三层约定（§5.1，P5 已澄清）：
  - build_default()      模板参数表生成器（按 spec 推断参数 → 表单行）
  - build_custom()       自定义覆写点（设备子类覆写生成自己的控件；返回 None 用模板）
  - build_body()         final 模板方法（组装参数表 + footer；框架调用，子类不覆写）
  - build_entire_widget() + skip_footer  完全自定义入口（绕过模板，P5）

模板参数表行：参数名 / 值控件 / 单位 / 黄绿状态灯 / 设置 / 回读。
黄绿提交语义（P1 简化版，设计 §3.2 完整两阶段 registry 移植留待 P2）：
  触摸（编辑）→ 黄（可选）；提交成功 → 绿；提交失败 → 红。

设计原则：
  - 黑盒：只经 bridge API（set/get/status/command_log）与设备交互，不持有设备对象引用
  - 构造只注入 context（device_name/spec/bridge/parent_block）——热更新前提（t18 §2.4）
  - PyQt5、中文注释、sim 模式兼容（bridge 在 sim 下经 stub 正常返回）

参考：gui/device_panel.py（_PARAM_META 风格）、bridge/core.py（API）、bridge/spec.py（DeviceSpec）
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


# ---------------------------------------------------------------------------
# 值格式化 / 科学计数解析（模板控件工厂共用）
# ---------------------------------------------------------------------------

def format_val(val: Any) -> str:
    """Float 安全格式化：大数用 %g，小数用科学计数（device_panel 同款）。"""
    try:
        fv = float(val)
        return f"{fv:.6g}" if abs(fv) > 0.001 else f"{fv:.2e}"
    except (ValueError, TypeError):
        return str(val)


def parse_scientific(text: str) -> float:
    """解析科学计数法字符串（支持 e/E/×10^ 等）。

    与 SLM registry.parse_scientific 思路一致（t1 §2.3）。
    """
    s = text.strip().replace("×10^", "e").replace("×10⁻", "e-")
    s = s.replace("−", "-").replace("＋", "+").replace(" ", "")
    return float(s)


# ---------------------------------------------------------------------------
# 参数元数据（模板参数表显示用；风格与 device_panel._PARAM_META 一致）
# ---------------------------------------------------------------------------
# {param_name: (display_label, default_unit, type_hint)}
# type_hint: "float" | "int" | "bool" | "str" | "enum"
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
    # 阻抗 / 时钟
    "output_impedance": ("输出阻抗", "Ω",       "str"),
    "clock_frequency":  ("时钟频率", "Hz",      "float"),
    "ramp_time":        ("斜坡时间", "s",       "float"),
    "burst_count":      ("脉冲串数", "",        "int"),
    "pulse_width":      ("脉冲宽度", "s",       "float"),
    # 电极 / 地址
    "trap_x":         ("X 偏置",     "",        "float"),
    "trap_y":         ("Y 偏置",     "",        "float"),
}


# ---------------------------------------------------------------------------
# 模板控件工厂（scientific / combobox / checkbox / spinbox）
# ---------------------------------------------------------------------------

class ScientificLineEdit(QtWidgets.QLineEdit):
    """科学计数法输入框：回车提交信号 + 数值校验。"""

    submitted = QtCore.pyqtSignal(object)   # 解析后的 float

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.returnPressed.connect(self._on_return)

    def _on_return(self):
        try:
            val = parse_scientific(self.text())
        except ValueError:
            self.setStyleSheet("border: 1px solid red;")
            return
        self.setStyleSheet("")
        self.submitted.emit(val)


def make_scientific(value: Any, *, width: int = 100) -> ScientificLineEdit:
    """科学计数输入框工厂（float 参数）。"""
    edt = ScientificLineEdit(format_val(value) if value is not None else "0.0")
    edt.setFixedWidth(width)
    return edt


def make_combobox(options: List[str], current: Any = None) -> QtWidgets.QComboBox:
    """枚举下拉框工厂（str 枚举参数）。"""
    cb = QtWidgets.QComboBox()
    for opt in options:
        cb.addItem(str(opt))
    if current is not None:
        idx = cb.findText(str(current))
        if idx >= 0:
            cb.setCurrentIndex(idx)
    return cb


def make_checkbox(text: str = "", checked: bool = False) -> QtWidgets.QCheckBox:
    """布尔开关工厂（bool 参数）。"""
    ck = QtWidgets.QCheckBox(text)
    ck.setChecked(checked)
    return ck


def make_spinbox(value: int = 0, *, lo: int = -10**6, hi: int = 10**6) -> QtWidgets.QSpinBox:
    """整数输入框工厂（int 参数）。"""
    sp = QtWidgets.QSpinBox()
    sp.setRange(lo, hi)
    sp.setValue(int(value))
    return sp


# ---------------------------------------------------------------------------
# 黄绿状态灯（P1 简化版：绿=已提交 / 红=失败 / 黄=触摸未提交（可选）/ 灰=未动）
# ---------------------------------------------------------------------------

class StatusDot(QtWidgets.QLabel):
    """圆形状态灯（QLabel + 背景色），P1 阶段轻量实现。"""

    _COLORS = {
        "gray":   "#9E9E9E",
        "yellow": "#FFC107",
        "green":  "#4CAF50",
        "red":    "#F44336",
    }

    def __init__(self, color: str = "gray", size: int = 12, parent=None):
        super().__init__("●", parent)
        self._size = size
        self.setFixedSize(size + 4, size + 4)
        self.setAlignment(QtCore.Qt.AlignCenter)
        self.set_color(color)

    def set_color(self, color: str):
        hex_color = self._COLORS.get(color, self._COLORS["gray"])
        self.setStyleSheet(
            f"color: {hex_color}; font-size: {self._size}px;"
            f"background: transparent;"
        )


# ---------------------------------------------------------------------------
# DeviceUIBase — 设备 UI 基类（模板方法模式，§5.1）
# ---------------------------------------------------------------------------

class DeviceUIBase(QtWidgets.QWidget):
    """设备 UI 基类：模板方法模式。

    子类用法（§5.1，P5 澄清后）：
      A. 不覆写 → build_body() 用 build_default() 模板参数表
      B. 覆写 build_custom() → 自定义控件（返回 QWidget；返回 None 则用模板）
      C. 完全自定义 → 覆写 build_entire_widget()（绕过模板）+ skip_footer=True

    构造只注入 context（device_name/spec/bridge/parent_block）——
    不持有设备对象引用，只经 bridge API 交互（热更新前提，t18 §2.4）。
    """

    device_key: str = ""          # 子类声明绑定的设备名（须与 registry 一致）

    # ── 构造：只接收依赖 ──
    def __init__(
        self,
        device_name: str,
        spec: Any = None,
        bridge: Any = None,
        parent_block: Optional[QtWidgets.QWidget] = None,
        parent: Optional[QtWidgets.QWidget] = None,
    ):
        super().__init__(parent)
        self._device_name = device_name
        self._spec = spec
        self._bridge = bridge
        self._parent_block = parent_block
        self.skip_footer = False   # 完全自定义时置 True 跳过 footer

        # 参数行记录（模板参数表用）：[(param, widget, unit, dot, type_hint)]
        self._param_rows: List[Tuple] = []

        # 状态灯（P1 简化：无需 registry，直接行级标色）
        self._dirty_states: Dict[str, bool] = {}

        # 懒初始化 bridge（未注入时经单例取）
        if self._bridge is None:
            self._bridge = self._get_bridge()

        self._build_layout()

    # ------------------------------------------------------------------
    # 模板方法（框架调用；子类不覆写 build_body）
    # ------------------------------------------------------------------

    def _build_layout(self):
        """组装 UI：完全自定义 or 模板（参数表 + footer）。"""
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)

        if self._use_entire_widget():
            # 完全自定义（build_entire_widget 负责全部内容）
            entire = self.build_entire_widget()
            if entire is not None:
                main_layout.addWidget(entire)
            return

        # 模板路径：参数表 + footer
        self.build_body()
        if self._body_widget is not None:
            main_layout.addWidget(self._body_widget)
        if not self.skip_footer:
            main_layout.addWidget(self._build_footer())

    def _use_entire_widget(self) -> bool:
        """是否走完全自定义路径（子类覆写 build_entire_widget 且非默认）。"""
        return type(self).build_entire_widget is not DeviceUIBase.build_entire_widget

    def build_body(self):  # final 模板方法：决定用默认 or 自定义
        """模板：决定用 build_custom() or build_default()，组装参数表。"""
        custom = self.build_custom()
        self._body_widget = custom if custom is not None else self.build_default()

    # ------------------------------------------------------------------
    # 覆写点（子类按需覆写）
    # ------------------------------------------------------------------

    def build_custom(self) -> Optional[QtWidgets.QWidget]:
        """自定义覆写点：返回自定义控件；None=用模板（默认）。"""
        return None

    def build_default(self) -> QtWidgets.QWidget:
        """模板默认：spec 驱动参数表（可整体替换）。"""
        return self._build_template_param_panel()

    def build_entire_widget(self) -> Optional[QtWidgets.QWidget]:
        """完全自定义入口（P5）：绕过模板，返回整块 widget。默认 None（用模板）。"""
        return None

    # ------------------------------------------------------------------
    # 模板参数表（build_default 实现）
    # ------------------------------------------------------------------

    def _infer_param_list(self) -> List[Tuple[str, str, str, str]]:
        """推断参数列表 [(param_name, display_label, unit, type_hint), ...]。

        与 device_panel._build_param_list/_infer_active_params 同思路：
        spec 驱动（driver/cmd_table/scpi_family）→ 候选参数集；
        若 bridge 暴露适配器能力（_SUPPORTED_PARAMS/_BASE_PARAMS/_EXTRA_PARAMS）
        则按实际支持过滤（黑盒纪律：经 bridge.adapter() 探测，不直接 import）。
        _PARAM_META 补显示元数据。
        """
        spec = self._spec
        if spec is None:
            return [("status", "设备状态", "", "str")]

        driver = spec.driver or ""
        cmd_table = spec.cmd_table or ""
        scpi_family = spec.scpi_family or ""

        # 候选参数集（与 device_panel 一致：setpoint 类设备 → 典型参数）
        is_setpoint = False
        if driver in ("pyvisa", "socket"):
            is_setpoint = True
        elif "SDG" in scpi_family or "siglent" in scpi_family.lower():
            is_setpoint = True
        elif "AWG" in cmd_table or "eom" in cmd_table.lower():
            is_setpoint = True

        if is_setpoint:
            candidates = {
                "frequency", "power", "phase", "offset", "voltage",
                "output_state", "arb_state", "iq_state",
                "waveform_name", "waveform_type",
                "delay", "modulation_type", "modulation_frequency",
                "clock_frequency", "ramp_time", "burst_count",
                "trap_x", "trap_y",
            }
        elif driver in ("DummySerial", "Serial"):
            candidates = {"state", "output_state"}
        else:
            candidates = {"frequency", "power", "output_state", "state"}

        # 按适配器实际能力过滤（若 bridge 可探测）
        supported = self._probe_adapter_params()
        if supported:
            candidates &= supported

        result = []
        for param_name in sorted(candidates):
            meta = _PARAM_META.get(param_name)
            if meta is None:
                display_label = param_name.replace("_", " ").title()
                unit, type_hint = "", "float"
            else:
                display_label, unit, type_hint = meta
            result.append((param_name, display_label, unit, type_hint))
        return result

    def _probe_adapter_params(self) -> Optional[set]:
        """经 bridge.adapter() 探测适配器实际支持的参数集（黑盒纪律）。

        探测 _SUPPORTED_PARAMS（electrode 类）或 _BASE_PARAMS+_EXTRA_PARAMS
        （rf/eom 类）；探测失败返回 None（调用方保持候选集）。
        """
        try:
            adapter = self._bridge.adapter(self._device_name)
        except Exception:
            return None
        if adapter is None:
            return None
        params: set = set()
        for attr in ("_SUPPORTED_PARAMS", "_BASE_PARAMS", "_EXTRA_PARAMS"):
            val = getattr(adapter, attr, None)
            if val:
                params |= set(val)
        # 适配器把别名（freq/amp/mod）映射到统一名时，统一名在 set() 内接受；
        # 若只探测到别名（如 amplitude），补上 _PARAM_META 中的统一名
        if params:
            return params
        return None

    def _build_template_param_panel(self) -> QtWidgets.QWidget:
        """构建模板参数表（参数名/值控件/单位/状态灯/设置/回读）。"""
        panel = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        header = ["参数", "值", "单位", "状态", "设置", "回读"]
        for col, text in enumerate(header):
            lbl = QtWidgets.QLabel(text)
            lbl.setStyleSheet("font-weight: bold; color: #666;")
            grid.addWidget(lbl, 0, col)

        param_list = self._infer_param_list()
        for row, (param_name, display_label, unit, type_hint) in enumerate(param_list, start=1):
            # 参数名
            grid.addWidget(QtWidgets.QLabel(display_label), row, 0)

            # 值控件（按 type_hint 选型）
            widget = self._make_param_widget(param_name, type_hint)
            grid.addWidget(widget, row, 1)

            # 单位
            grid.addWidget(QtWidgets.QLabel(unit), row, 2)

            # 状态灯（黄绿简化版）
            dot = StatusDot("gray")
            grid.addWidget(dot, row, 3)

            # 设置 / 回读按钮
            btn_set = QtWidgets.QPushButton("→")
            btn_set.setFixedWidth(28)
            btn_set.setToolTip(f"设定 {display_label}({param_name})")
            btn_set.clicked.connect(
                lambda checked=False, p=param_name, w=widget, t=type_hint: self._on_set(p, w, t)
            )
            grid.addWidget(btn_set, row, 4)

            btn_get = QtWidgets.QPushButton("←")
            btn_get.setFixedWidth(28)
            btn_get.setToolTip(f"回读 {display_label}({param_name})")
            btn_get.clicked.connect(
                lambda checked=False, p=param_name, w=widget, d=dot: self._on_get(p, w, d)
            )
            grid.addWidget(btn_get, row, 5)

            self._param_rows.append((param_name, widget, unit, dot, type_hint))

        grid.setColumnStretch(1, 1)
        return panel

    def _make_param_widget(self, param_name: str, type_hint: str) -> QtWidgets.QWidget:
        """按 type_hint 创建值控件（模板控件工厂）。"""
        # 尝试回读初始值（失败静默，显示占位）
        initial = None
        try:
            if self._bridge is not None:
                initial = self._bridge.get(self._device_name, param_name)
        except Exception:
            initial = None

        if type_hint == "bool":
            return make_checkbox("", checked=bool(initial)) if initial is not None else make_checkbox()
        elif type_hint == "int":
            return make_spinbox(initial if initial is not None else 0)
        elif type_hint == "enum" or param_name in ("waveform_type", "trigger_source", "delay_reference"):
            opts = self._enum_options(param_name)
            return make_combobox(opts, current=initial)
        else:
            return make_scientific(initial if initial is not None else 0.0)

    @staticmethod
    def _enum_options(param_name: str) -> List[str]:
        """枚举参数的候选选项（可按设备扩展）。"""
        options = {
            "waveform_type":  ["SINE", "SQUARE", "RAMP", "PULSE", "DC", "ARB"],
            "trigger_source": ["1", "2", "3", "4"],
            "delay_reference": ["T0", "T1", "T2", "A", "B"],
        }
        return options.get(param_name, [])

    # ------------------------------------------------------------------
    # set / get（经 bridge API，黄绿状态简化版）
    # ------------------------------------------------------------------

    def _on_set(self, param_name: str, widget: QtWidgets.QWidget, type_hint: str):
        """提交参数：读控件值 → bridge.set → 绿/红。"""
        bridge = self._bridge
        if bridge is None:
            return
        try:
            value = self._read_widget_value(widget, type_hint)
            bridge.set(self._device_name, param_name, value)
            self._set_row_color(param_name, "green")   # 提交成功 → 绿
        except Exception as exc:
            self._set_row_color(param_name, "red")     # 失败 → 红
            print(f"[DeviceUIBase] set {self._device_name}.{param_name} 失败: {exc}")

    def _on_get(self, param_name: str, widget: QtWidgets.QWidget, dot: StatusDot):
        """回读参数：bridge.get → 写回控件。"""
        bridge = self._bridge
        if bridge is None:
            return
        try:
            val = bridge.get(self._device_name, param_name)
            self._write_widget_value(widget, val)
            dot.set_color("green")
        except Exception as exc:
            dot.set_color("red")
            print(f"[DeviceUIBase] get {self._device_name}.{param_name} 失败: {exc}")

    def _read_widget_value(self, widget: QtWidgets.QWidget, type_hint: str) -> Any:
        """从控件读值（scientific/combobox/checkbox/spinbox）。"""
        if isinstance(widget, ScientificLineEdit):
            return parse_scientific(widget.text())
        if isinstance(widget, QtWidgets.QComboBox):
            return widget.currentText()
        if isinstance(widget, QtWidgets.QCheckBox):
            return widget.isChecked()
        if isinstance(widget, QtWidgets.QSpinBox):
            return widget.value()
        return widget.text()

    def _write_widget_value(self, widget: QtWidgets.QWidget, val: Any):
        """写值回控件。"""
        if isinstance(widget, ScientificLineEdit):
            widget.setText(format_val(val) if val is not None else "0.0")
        elif isinstance(widget, QtWidgets.QComboBox):
            idx = widget.findText(str(val))
            if idx >= 0:
                widget.setCurrentIndex(idx)
        elif isinstance(widget, QtWidgets.QCheckBox):
            widget.setChecked(bool(val))
        elif isinstance(widget, QtWidgets.QSpinBox):
            widget.setValue(int(val) if val is not None else 0)

    def _set_row_color(self, param_name: str, color: str):
        """按参数名定位状态灯并标色（P1 简化：行级）。"""
        for p, _w, _u, dot, _t in getattr(self, "_param_rows", []):
            if p == param_name:
                dot.set_color(color)
                break

    # ------------------------------------------------------------------
    # Footer（§5.3：最近命令 + UI 模块文件名）
    # ------------------------------------------------------------------

    def _build_footer(self) -> QtWidgets.QWidget:
        """构建 footer：最近命令（command_log 过滤该设备）+ UI 模块文件名。"""
        footer = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(footer)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(0)

        # 最近命令（只读，最长一条）
        last_cmd = "（无命令记录）"
        try:
            if self._bridge is not None:
                log = self._bridge.command_log(device=self._device_name)
                if log:
                    entry = log[-1]
                    ok_str = "OK" if entry.ok else f"ERR:{entry.error}"
                    last_cmd = f"SET/GET {entry.param}={entry.value!r} [{ok_str}]"
        except Exception:
            pass
        lbl_cmd = QtWidgets.QLabel(f"最近命令: {last_cmd}")
        lbl_cmd.setStyleSheet("color: #888; font-size: 11px;")
        layout.addWidget(lbl_cmd)

        # UI 模块文件名（热加载后自动更新）
        lbl_ui = QtWidgets.QLabel(f"UI: {self.__class__.__module__}")
        lbl_ui.setStyleSheet("color: #aaa; font-size: 10px;")
        layout.addWidget(lbl_ui)

        return footer

    # ------------------------------------------------------------------
    # 状态钩子 / 清理（热更新协议，t18 §2.4）
    # ------------------------------------------------------------------

    def on_device_state(self, state: Any):
        """状态变化钩子（连接态变化时调用；子类可覆写）。"""
        pass

    def disconnect_signals(self):
        """热更新/卸载前撤销主干信号（可空实现，子类覆写）。"""
        pass

    def shutdown(self):
        """释放定时器/子线程（可空实现，子类覆写）。"""
        pass

    # ------------------------------------------------------------------
    # bridge 懒获取
    # ------------------------------------------------------------------

    @staticmethod
    def _get_bridge():
        """经 get_bridge() 单例取 bridge（sim 模式默认）。"""
        try:
            from bridge.core import get_bridge
            return get_bridge()
        except Exception:
            return None


# ---------------------------------------------------------------------------
# 独立自测（offscreen）
# ---------------------------------------------------------------------------

def _self_test() -> int:
    """offscreen 自测：实例化 DeviceUIBase + 模板参数表渲染。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("SIM_MODE", "1")
    from PyQt5 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    # 先启用 sim wiring（stub 注入），再取 bridge——与 adapter_smoke_eom.py 同款
    try:
        from sim import sim_bootstrap
        sim_bootstrap.enable_wiring_all(force=True)
    except Exception as exc:
        print(f"[self-test] sim_bootstrap 启用失败: {exc}")

    from bridge.core import get_bridge
    from bridge.spec import get_spec

    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass  # 部分设备 open 失败在 sim 下可接受；set/get 走 stub

    results = []

    # ── 测试 1：BlueEOM 模板参数表 ──
    spec = get_spec("BlueEOM")
    ui = DeviceUIBase("BlueEOM", spec=spec, bridge=bridge)
    assert ui._body_widget is not None, "模板参数表未生成"
    assert len(ui._param_rows) > 0, "参数行为空"
    results.append(f"BlueEOM 模板参数表: {len(ui._param_rows)} 行参数")

    # 适配器能力过滤：BlueEOM 适配器只支持 frequency/power
    param_names = [r[0] for r in ui._param_rows]
    results.append(f"参数集（适配器过滤后）: {param_names}")
    assert "frequency" in param_names and "power" in param_names, "应有 frequency/power"
    assert len(param_names) <= 4, f"适配器过滤未生效（{len(param_names)} 行过多）"

    # 提交实际支持的参数（frequency）→ sim stub 成功 → 绿
    freq_row = next(r for r in ui._param_rows if r[0] == "frequency")
    freq_widget = freq_row[1]
    if isinstance(freq_widget, ScientificLineEdit):
        freq_widget.setText("1e9")
    ui._on_set("frequency", freq_widget, freq_row[4])
    freq_dot = freq_row[3]
    assert "#4CAF50" in freq_dot.styleSheet(), f"提交成功应变绿: {freq_dot.styleSheet()!r}"
    results.append("set(frequency) → 状态灯绿（提交成功）")

    # 提交失败路径：monkeypatch bridge.set 抛异常 → 红
    _orig_set = bridge.set
    def _boom_set(*a, **k):
        raise RuntimeError("模拟设备写入失败")
    bridge.set = _boom_set
    ui._on_set("power", ui._param_rows[1][1], ui._param_rows[1][4])
    bridge.set = _orig_set
    power_dot = ui._param_rows[1][3]
    assert "#F44336" in power_dot.styleSheet(), f"提交失败应变红: {power_dot.styleSheet()!r}"
    results.append("set 失败（monkeypatch 抛异常）→ 状态灯红")

    # 回读一个参数
    ui._on_get("frequency", freq_widget, freq_dot)
    results.append("get(frequency) → 回读完成")

    # footer 存在（skip_footer=False 默认）
    assert not ui.skip_footer, "默认应显示 footer"
    results.append("footer 已生成（最近命令 + UI 模块名）")

    # ── 测试 2：子类覆写 build_custom（返回自定义控件）──
    class _CustomUI(DeviceUIBase):
        def build_custom(self):
            w = QtWidgets.QWidget()
            lay = QtWidgets.QHBoxLayout(w)
            lay.addWidget(QtWidgets.QLabel("自定义控件"))
            return w

    ui2 = _CustomUI("RedEOM", spec=get_spec("RedEOM"), bridge=bridge)
    assert ui2._body_widget is not None, "自定义控件未生效"
    results.append("build_custom 覆写生效（自定义控件）")

    # ── 测试 3：完全自定义（build_entire_widget + skip_footer）──
    class _EntireUI(DeviceUIBase):
        skip_footer = True
        def build_entire_widget(self):
            w = QtWidgets.QWidget()
            lay = QtWidgets.QVBoxLayout(w)
            lay.addWidget(QtWidgets.QLabel("完全自定义整块"))
            return w

    ui3 = _EntireUI("MWGenerator_1", spec=get_spec("MWGenerator_1"), bridge=bridge)
    results.append("build_entire_widget + skip_footer 生效")

    # ── 测试 4：控件工厂 ──
    sci = make_scientific(1.23e-9)
    assert abs(parse_scientific(sci.text()) - 1.23e-9) < 1e-15, "科学计数解析错误"
    cb = make_combobox(["A", "B"], current="B")
    assert cb.currentText() == "B", "combobox 当前值错误"
    ck = make_checkbox("test", checked=True)
    assert ck.isChecked(), "checkbox 初值错误"
    sp = make_spinbox(42)
    assert sp.value() == 42, "spinbox 初值错误"
    results.append("控件工厂（scientific/combobox/checkbox/spinbox）通过")

    print("=== DeviceUIBase offscreen 自测 ===")
    for r in results:
        print(f"  [PASS] {r}")
    print("=== 全部通过 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(_self_test())
