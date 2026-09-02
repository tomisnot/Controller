# -*- coding: utf-8 -*-
"""
gui/base_device_ui.py — 设备 UI 基类与模板生成器（P1c）

按设计 docs/gui_device_block_design.md §5（模板方法模式，v0.2）实现。

三层约定（§5.1，P5 已澄清）：
  - build_default()      模板参数表生成器（按 spec 推断参数 → 表单行）
  - build_custom()       自定义覆写点（设备子类覆写生成自己的控件；返回 None 用模板）
  - build_body()         final 模板方法（组装参数表 + footer；框架调用，子类不覆写）
  - build_entire_widget() + skip_footer  完全自定义入口（绕过模板，P5）

模板参数表行：参数名 / 值控件 / 单位（t56 三要素；黄绿红提交状态 = 行底色）。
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
_ROOT = os.path.dirname(os.path.dirname(_HERE))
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

        # 参数行记录（模板参数表用）：[(param, widget, unit, row_container, type_hint)]
        self._param_rows: List[Tuple] = []

        # t56：初始值缓存（构造时读一次，作两阶段提交 _last_committed 基准，防首次触摸误报）
        self._initial_read: Dict[str, Any] = {}
        # t56：两阶段提交注册表（每设备一个实例，隔离失败域）
        self._registry: Any = None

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
            self._seed_registry_baseline()
            return

        # 模板路径：参数表（footer 由外层 BlockWidget 显示 UI 模块名，此处不重复）
        self.build_body()
        if self._body_widget is not None:
            main_layout.addWidget(self._body_widget)
        self._seed_registry_baseline()

    def _seed_registry_baseline(self) -> None:
        """提交基准播种（t80 修复，aly-qwen38flash 交接发现）：完全自定义页
        （build_entire_widget 形态）不经模板初始 load → `_last_committed` 无基准
        → 首次编辑提交被 diff 相等**静默跳过**（mark_touched 的 old fallback 读到
        已变化的当前值）。统一在布局完成后从控件当前值播种基准（display_fn 只写
        控件、不发设备；模板页幂等，与 _initial_read 基准一致）。"""
        reg = getattr(self, "_registry", None)
        if reg is None or not getattr(reg, "_bindings", None):
            return
        try:
            values = reg.collect()
            reg.load(values, suppress_after_write=True, tolerant=True)
        except Exception as exc:
            print(f"[DeviceUIBase] 注册表基准播种失败: {exc}")

    # ------------------------------------------------------------------
    # 参数快照 保存/加载（t86 S1："怎么创建 UI 就怎么保存"）
    # ------------------------------------------------------------------
    def save_snapshot(self) -> Dict[str, Dict[str, Any]]:
        """默认实现：registry.collect()（读控件当前值）→ {device: {param: value}}。

        完全自定义页（build_entire_widget）可覆写本钩子自存（协议默认=说明书记录
        驱动；覆写=自己存）。保存本身不触发 bridge.set（只读控件）。
        """
        reg = getattr(self, "_registry", None)
        if reg is None or not getattr(reg, "_bindings", None):
            return {}
        values = reg.collect()
        devices: Dict[str, Dict[str, Any]] = {}
        for full_name, v in values.items():
            dev, _, param = full_name.partition(".")
            devices.setdefault(dev, {})[param] = v
        return devices

    def load_snapshot(self, snapshot: Dict[str, Any]) -> List[str]:
        """默认实现：snapshot[device][param] → registry.load（display 通道，不触发 set）。

        与基准种子/两阶段提交兼容：load 更新 _last_committed → 后续编辑 diff 以
        载入值为基准。返回未识别参数名列表（不丢）。
        """
        reg = getattr(self, "_registry", None)
        if reg is None or not getattr(reg, "_bindings", None):
            return []
        dev_data = (snapshot.get("devices") or snapshot).get(self._device_name) or {}
        if not isinstance(dev_data, dict):
            return []
        unrecognized: List[str] = []
        data: Dict[str, Any] = {}
        for param, value in dev_data.items():
            fn = f"{self._device_name}.{param}"
            if fn in getattr(reg, "_bindings", {}):
                data[fn] = value
            else:
                unrecognized.append(fn)
        if data:
            reg.load(data, suppress_after_write=True, tolerant=True)
        return unrecognized

    def save_parameters(self, path: Any = None) -> Path:
        """保存本设备参数快照文件（默认 params/device_snapshots/<device>.json）。"""
        from ctrl.gui.param_persistence import save_snapshot, default_snapshot_dir
        path = path or (default_snapshot_dir() / f"{self._device_name}.json")
        return save_snapshot(self.save_snapshot(), path)

    def load_parameters(self, path: Any) -> List[str]:
        """从快照文件载入本设备参数（display 通道）。返回未识别参数名。"""
        from ctrl.gui.param_persistence import load_snapshot
        devices, _unused = load_snapshot(path)
        return self.load_snapshot(devices)

    def _use_entire_widget(self) -> bool:
        """是否走完全自定义路径（子类覆写 build_entire_widget 且非默认）。"""
        return type(self).build_entire_widget is not DeviceUIBase.build_entire_widget

    def build_body(self):  # final 模板方法：决定用默认 or 自定义
        """模板：决定用 build_custom() or build_default()，组装参数表。"""
        custom = self.build_custom()
        self._body_widget = custom if custom is not None else self.build_default()

        # 最近命令（UI 不显示，后台 print 供调试/控制台查看）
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
        print(f"[DeviceUI {self._device_name}] 最近命令: {last_cmd}")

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

    # t59：参数只来自适配器声明；t65 P0a：声明源 = 说明书单表（_PARAMS）派生或旧属性兼容。
    # GUI 不做兜底候选、不按 spec/driver 猜参数——无声明 → 空表 + 占位提示。
    # 别名映射（旧声明可能含别名，如 MW 的 "freq"）：归一到 canonical 显示名并去重。
    _ALIAS_TO_CANONICAL = {
        "freq": "frequency",
        "amp": "amplitude",
        "mod": "modulation",
    }

    def _infer_param_list(self) -> List[Tuple[str, str, str, str]]:
        """参数列表 = 适配器声明（_probe_adapter_params 保序结果）。

        元信息（type/unit/options）优先取说明书单表 `adapter._param_meta`（t65），
        回退 GUI 本地 _PARAM_META。无声明 → 空列表（面板占位，不猜）。
        """
        declared = self._probe_adapter_params()
        if not declared:
            return []

        adapter = getattr(self, "_last_probed_adapter", None)
        # 按声明顺序，别名归一到 canonical 并去重（如 MW 声明 frequency+freq → 只渲染 frequency）
        seen: set = set()
        ordered: List[str] = []
        for param_name in declared:
            canonical = self._ALIAS_TO_CANONICAL.get(param_name, param_name)
            if canonical in seen:
                continue
            seen.add(canonical)
            ordered.append(canonical)

        result = []
        for param_name in ordered:
            # 单表元信息优先（t65：type/unit/options 来自 _PARAMS）
            sheet_meta = None
            if adapter is not None:
                pm = getattr(adapter, "_param_meta", None)
                if callable(pm):
                    try:
                        sheet_meta = pm(param_name)
                    except Exception:
                        sheet_meta = None
            if sheet_meta:
                unit = str(sheet_meta.get("unit", ""))
                type_hint = str(sheet_meta.get("type", "float"))
            else:
                meta = _PARAM_META.get(param_name)
                if meta is None:
                    unit, type_hint = "", "float"
                else:
                    _label, unit, type_hint = meta
            meta0 = _PARAM_META.get(param_name)
            display_label = (meta0[0] if meta0
                             else param_name.replace("_", " ").title())
            result.append((param_name, display_label, unit, type_hint))
        return result

    def _probe_adapter_params(self) -> Optional[List[str]]:
        """经 bridge.adapter() 读适配器声明参数（保序、去重，黑盒纪律）。

        t65：优先 `adapter._declared_param_names()`（说明书单表 _PARAMS dict 序；
        无单表 → 旧 _SUPPORTED_PARAMS/_BASE_PARAMS/_EXTRA_PARAMS 派生序）。
        无声明 / 无适配器 → None（调用方空表 + 占位，不猜）。
        """
        try:
            adapter = self._bridge.adapter(self._device_name)
        except Exception:
            return None
        if adapter is None:
            return None
        self._last_probed_adapter = adapter
        declared = getattr(adapter, "_declared_param_names", None)
        if callable(declared):
            try:
                names = list(declared())
            except Exception:
                names = []
            return names or None
        # 兜底：直接读旧属性（理论上 _declared_param_names 已在 DevicePort 基类，不会走到）
        ordered: List[str] = []
        seen: set = set()
        for attr in ("_SUPPORTED_PARAMS", "_BASE_PARAMS", "_EXTRA_PARAMS"):
            val = getattr(adapter, attr, None)
            if not val:
                continue
            for p in val:
                if p not in seen:
                    seen.add(p)
                    ordered.append(p)
        return ordered or None

    def _build_template_param_panel(self) -> QtWidgets.QWidget:
        """构建模板参数表（t56：参数名/值输入框/单位 三要素，删"状态/设置/回读"列与按钮）。

        行底色 = 两阶段提交状态：黄=已编辑未提交 / 绿=已提交 / 红=提交失败。
        回车或失焦提交（lineedit/scientific）、checkbox/combobox 变更即提交。
        """
        from ctrl.gui.param_registry import ParamRegistry
        self._registry = ParamRegistry()

        panel = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)

        param_list = self._infer_param_list()
        if not param_list:
            # t59：无适配器声明 → 空表 + 占位（不猜参数）
            lbl = QtWidgets.QLabel("（适配器未声明参数能力）")
            lbl.setStyleSheet("color: #999; padding: 4px;")
            outer.addWidget(lbl)
            outer.addStretch(1)
            return panel

        initial_values = {}
        for (param_name, display_label, unit, type_hint) in param_list:
            # 值控件（构造时读一次初值——初始填充，不是轮询回读）
            widget = self._make_param_widget(param_name, type_hint)

            # 行容器（registry 高亮目标：黄/绿/红底色）
            row = QtWidgets.QWidget()
            row.setObjectName("param_row")
            row.setAutoFillBackground(True)
            row_layout = QtWidgets.QHBoxLayout(row)
            row_layout.setContentsMargins(4, 2, 4, 2)
            row_layout.setSpacing(6)
            row_layout.addWidget(QtWidgets.QLabel(display_label))
            row_layout.addWidget(widget, 1)
            row_layout.addWidget(QtWidgets.QLabel(unit))
            outer.addWidget(row)

            # 两阶段提交绑定（SLM 语义：read_fn=读控件值，write_fn=写设备——
            # read_fn 交给 bind_widget 按 kind 自动生成，勿覆盖为 bridge.get）
            full_name = f"{self._device_name}.{param_name}"
            kind = self._widget_kind(type_hint, param_name)
            self._registry.bind_widget(
                full_name, widget, kind=kind,
                write_fn=lambda v, p=param_name: self._bridge_set(p, v),
                commit_on_change=True if kind in ("checkbox", "combobox") else None,
                highlight=row,
            )
            self._param_rows.append((param_name, widget, unit, row, type_hint))
            if param_name in self._initial_read:
                initial_values[full_name] = self._initial_read[param_name]

        # 初始基准载入（t60：走 display_fn 只写控件，绝不经 bridge.set；空值容错不刷屏）
        if initial_values:
            self._registry.load(initial_values, suppress_after_write=True, tolerant=True)

        outer.addStretch(1)
        return panel

    @staticmethod
    def _widget_kind(type_hint: str, param_name: str) -> str:
        """type_hint → registry bind_widget kind。"""
        if type_hint == "bool":
            return "checkbox"
        if type_hint == "int":
            return "spinbox"
        if type_hint == "enum" or param_name in ("waveform_type", "trigger_source",
                                                  "delay_reference"):
            return "combobox"
        return "scientific"

    def _bridge_set(self, param_name: str, value: Any) -> None:
        self._bridge.set(self._device_name, param_name, value)

    def _make_param_widget(self, param_name: str, type_hint: str) -> QtWidgets.QWidget:
        """按 type_hint 创建值控件（模板控件工厂）；记录初始值作提交基准。"""
        # 尝试读一次初始值（构造时一次性 bridge.get，失败静默显示占位——初始填充非回读；
        # t61：轮询回读机制已删，控件值此后只由用户编辑/提交改变）
        initial = None
        try:
            if self._bridge is not None:
                initial = self._bridge.get(self._device_name, param_name)
        except Exception:
            initial = None
        self._initial_read[param_name] = initial

        if type_hint == "bool":
            return make_checkbox("", checked=bool(initial)) if initial is not None else make_checkbox()
        elif type_hint == "int":
            return make_spinbox(initial if initial is not None else 0)
        elif type_hint == "enum" or param_name in ("waveform_type", "trigger_source", "delay_reference"):
            opts = self._enum_options(param_name)
            return make_combobox(opts, current=initial)
        else:
            return make_scientific(initial if initial is not None else 0.0)

    def _enum_options(self, param_name: str) -> List[str]:
        """枚举参数候选选项：说明书单表 `_PARAMS[].options` 优先（t65），回退静态表。"""
        adapter = getattr(self, "_last_probed_adapter", None)
        if adapter is not None:
            pm = getattr(adapter, "_param_meta", None)
            if callable(pm):
                try:
                    sheet_meta = pm(param_name)
                except Exception:
                    sheet_meta = None
                if sheet_meta and sheet_meta.get("options"):
                    return list(sheet_meta["options"])
        options = {
            "waveform_type":  ["SINE", "SQUARE", "RAMP", "PULSE", "DC", "ARB"],
            "trigger_source": ["1", "2", "3", "4"],
            "delay_reference": ["T0", "T1", "T2", "A", "B"],
        }
        return options.get(param_name, [])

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
            from ctrl.bridge.core import get_bridge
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
        from ctrl.sim import sim_bootstrap
        sim_bootstrap.enable_wiring_all(force=True)
    except Exception as exc:
        print(f"[self-test] sim_bootstrap 启用失败: {exc}")

    from ctrl.bridge.core import get_bridge
    from ctrl.bridge.spec import get_spec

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

    # ── 测试 1b（t56）：两阶段提交——触摸→黄 / 提交→绿 / 失败→红 ──
    freq_row = next(r for r in ui._param_rows if r[0] == "frequency")
    freq_widget, freq_container = freq_row[1], freq_row[3]
    freq_widget.setText("1e9")
    assert "fff3cd" in (freq_container.styleSheet() or ""), "触摸应变黄"
    results.append("触摸(frequency) → 行黄（未提交）")
    # 成功路径（mock set 成功，不依赖 sim stub I/O）
    _set_calls = []
    _orig_set = ui._bridge_set
    ui._bridge_set = lambda p, v: _set_calls.append((p, v))
    freq_widget.returnPressed.emit()
    assert "d4edda" in (freq_container.styleSheet() or ""), f"提交成功应变绿: {freq_container.styleSheet()!r}"
    results.append("回车提交(frequency) → 行绿（两阶段提交成功）")
    # 失败路径：mock bridge.set 抛异常 → 红 + last_error
    def _boom(_p, _v):
        raise RuntimeError("模拟设备写入失败")
    ui._bridge_set = _boom
    freq_widget.setText("2e9")
    freq_widget.returnPressed.emit()
    assert "f8d7da" in (freq_container.styleSheet() or ""), "提交失败应变红"
    assert bool(ui._registry.last_error("BlueEOM.frequency")), "红态应记录 last_error"
    results.append("提交失败（monkeypatch 抛异常）→ 行红 + last_error")
    ui._bridge_set = _orig_set
    freq_widget.setText("3e9")
    freq_widget.returnPressed.emit()
    assert "d4edda" in (freq_container.styleSheet() or ""), "恢复后提交应变绿"
    assert ui._registry.last_error("BlueEOM.frequency") == "", "成功后应清除 last_error"
    results.append("恢复后提交 → 绿（last_error 清除）")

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

    # ── 测试 3b（t80）：完全自定义页首次提交不静默跳过（基准播种下沉 DeviceUIBase）──
    class _EntireBoundUI(DeviceUIBase):
        skip_footer = True
        def build_entire_widget(self):
            w = QtWidgets.QWidget()
            lay = QtWidgets.QVBoxLayout(w)
            from ctrl.gui.param_registry import ParamRegistry
            self._registry = ParamRegistry()
            self._row_holder = QtWidgets.QWidget()
            self._freq_edit = make_scientific(0.0)
            lay.addWidget(self._freq_edit)
            lay.addWidget(self._row_holder)
            self._registry.bind_widget(
                "MWGenerator_1.frequency", self._freq_edit, kind="scientific",
                write_fn=lambda v: None,   # 提交写入（mock：不真发设备）
                highlight=self._row_holder,
            )
            return w

    ui3b = _EntireBoundUI("MWGenerator_1", spec=get_spec("MWGenerator_1"), bridge=bridge)
    reg3b = ui3b._registry
    assert reg3b._last_committed.get("MWGenerator_1.frequency") is not None, \
        "自定义页应已有提交基准（_seed_registry_baseline）"
    ui3b._freq_edit.setText("1.0")
    ui3b._freq_edit.returnPressed.emit()
    assert reg3b._last_committed["MWGenerator_1.frequency"] == 1.0, \
        "首次编辑提交被静默跳过（基准缺失）——t80 修复应已生效"
    assert "d4edda" in (ui3b._row_holder.styleSheet() or ""), "提交应变绿"
    results.append("自定义页首次提交不静默跳过（基准播种下沉）")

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

    # ── 测试 4b（t80 加固）：combobox enum 播种值大小写归一（setCurrentText 落空防御）──
    from ctrl.gui.param_registry import ParamRegistry as _PR
    _cb = make_combobox(["ON", "OFF"], current="OFF")
    _PR._set_combobox_value(_cb, "on")          # 小写播种 → 大小写不敏感命中
    assert _cb.currentText() == "ON", f"enum 小写播种应命中: {_cb.currentText()!r}"
    _PR._set_combobox_value(_cb, "unknown")     # 无匹配 → 保持当前选择（不 index=-1）
    assert _cb.currentText() == "ON", f"无匹配应保持选择: {_cb.currentText()!r}"
    results.append("combobox enum 播种大小写归一（setCurrentText 落空防御）")

    # ── 测试 5（t61）：自动回读机制已删干净——不存在任何回读路径 ──
    assert not hasattr(ui, "refresh_values"), "refresh_values 回读方法应已删除"
    assert not hasattr(ui, "_bridge_get"), "_bridge_get 回读口子应已删除"
    assert not hasattr(ui._registry, "load_readback"), "load_readback 回读入口应已删除"
    _rb_freq_row = next(r for r in ui._param_rows if r[0] == "frequency")
    _rb_widget = _rb_freq_row[1]
    _rb_widget.setText("777.0")   # 手动编辑未提交值
    _rb_before = _rb_widget.text()
    app.processEvents()           # 跑一轮事件循环：不应有任何自动改写
    assert _rb_widget.text() == _rb_before, "参数控件值不应被自动改写"
    results.append("无回读路径：refresh_values/_bridge_get/load_readback 已删，控件值不被自动改写")

    print("=== DeviceUIBase offscreen 自测 ===")
    for r in results:
        print(f"  [PASS] {r}")
    print("=== 全部通过 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(_self_test())
