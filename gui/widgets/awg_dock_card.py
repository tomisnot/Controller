# -*- coding: utf-8 -*-
"""
gui/widgets/awg_dock_card.py — AWG 卡片坞（t108 · AWG 页重构 v2）

QDockWidget 卡片：
  - FloatableDock：自定义标题栏（设备名）+ 双击标题 → 浮动/停靠切换（Qt 原生
    弹窗语义，无"独立窗口"按钮——删除 t107 的按钮方案）
  - AWGDockContent：旧版 OneAWG 布局搬回——w1 稳态（Freq MHz/Amp Vpp 两阶段提交）
    + w2 波形下拉（waveform_register）+ w3 动态参数 QLineEdit（按所选 py
    parameter_list 重建）+ 波形图预览（pyqtgraph）+ 上传/预览/触发
  - 波形 py 机制保留：扫描/热更新/换 py reload（sys.modules 清理）

红线：bridge 波形三方法复用；黑盒零直连；默认 sine 兜底。
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from PyQt5 import QtCore, QtWidgets

import pyqtgraph as pg

from gui.param_registry import ParamRegistry
from gui.base_device_ui import make_scientific
from gui.waveform_register import (
    scan_waveforms, load_waveform_module, unload_waveform_module,
    module_params, module_initial, compute_waveform,
)


class AWGCard(QtWidgets.QFrame):
    """AWG 卡片（t110：QFrame 外壳，替代 QDockWidget——QMainWindow 嵌入 tab 不可见）。

    边框 QSS（卡片视觉）+ 自定义标题栏（设备名）+ **双击标题 → 独立窗口**：
      自管理弹出/回嵌——detach（setParent(None)+Window flag+show()）↔ attach
      （setParent(container)+回插布局+show()），双击来回切换（可拖回等价）。
    """

    def __init__(self, title: str, content: QtWidgets.QWidget,
                 container: QtWidgets.QWidget, parent=None):
        super().__init__(parent)
        self._container = container
        self._detached = False
        self.setStyleSheet(
            "AWGCard { border: 2px solid #90a4ae; border-radius: 4px; }")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._bar = _CardTitleBar(title, self)
        lay.addWidget(self._bar)
        lay.addWidget(content, 1)

    # ------------------------------------------------------------------
    # 弹出/回嵌（自管理，Qt 风格）
    # ------------------------------------------------------------------
    def toggle_detach(self) -> None:
        if not self._detached:
            self._detach()
        else:
            self._attach()

    def _detach(self) -> None:
        """弹为独立顶层窗口（保留内容，可再双击回嵌）。"""
        lay = self._container.layout()
        if lay is not None:
            lay.removeWidget(self)
        self.setParent(None)
        self.setWindowFlags(QtCore.Qt.Window)
        self._detached = True
        self.resize(560, 460)
        self.show()
        self.raise_()

    def _attach(self) -> None:
        """回嵌到横排容器（双击再次切换）。"""
        self.setParent(self._container)
        self.setWindowFlags(QtCore.Qt.Widget)
        self._detached = False
        lay = self._container.layout()
        if lay is not None:
            lay.addWidget(self)
        self.show()


class _CardTitleBar(QtWidgets.QWidget):
    """可双击的标题栏（设备名 + 双击弹出提示）。"""

    def __init__(self, title: str, card: AWGCard):
        super().__init__()
        self._card = card
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lbl = QtWidgets.QLabel(f"<b>{title}</b>")
        lbl.setToolTip("双击标题栏 → 卡片弹为独立窗口（再双击回嵌）")
        lay.addWidget(lbl)
        lay.addStretch(1)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == QtCore.Qt.LeftButton:
            self._card.toggle_detach()


class AWGDockContent(QtWidgets.QWidget):
    """单台 AWG 的 dock 内容（旧 OneAWG w1/w2/w3 + 波形图）。"""

    def __init__(self, device_name: str, bridge: Any = None, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._bridge = bridge
        self._module = None
        self._param_edits: Dict[str, QtWidgets.QLineEdit] = {}
        self._registry = ParamRegistry()
        self._build_ui()
        self.rescan_waveforms()
        self._seed_registry_baseline()   # t81 同思路：播种 _last_committed（两阶段 diff 基准）

    def _seed_registry_baseline(self) -> None:
        """布局完成后从控件当前值播种提交基准（否则首次提交 diff old==new 静默跳过）。"""
        try:
            values = self._registry.collect()
            self._registry.load(values, suppress_after_write=True, tolerant=True)
        except Exception as exc:
            print(f"[AWGDockContent] 注册表基准播种失败: {exc}")

    # ------------------------------------------------------------------
    # UI（w1 稳态 / w2 波形选项 / w3 波形参数 / 波形图）
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)

        # ── w1 稳态（旧面板：Freq MHz + Amp Vpp，两阶段提交）──
        steady = QtWidgets.QGroupBox("稳态")
        grid = QtWidgets.QGridLayout(steady)
        grid.setSpacing(4)
        self._freq_edit = make_scientific(110.0)
        self._amp_edit = make_scientific(0.002)
        grid.addWidget(QtWidgets.QLabel("Freq (MHz)"), 0, 0)
        grid.addWidget(self._freq_edit, 0, 1)
        grid.addWidget(QtWidgets.QLabel("Amp (Vpp)"), 1, 0)
        grid.addWidget(self._amp_edit, 1, 1)
        self._row_steady = QtWidgets.QWidget()
        grid.addWidget(self._row_steady, 2, 0, 1, 2)
        self._registry.bind_widget(
            f"{self._device_name}.frequency", self._freq_edit, kind="scientific",
            write_fn=lambda v, d=self._device_name: self._bridge_set(
                d, "frequency", float(v) * 1e6),      # MHz → Hz（旧习惯）
            highlight=self._row_steady)
        self._registry.bind_widget(
            f"{self._device_name}.power", self._amp_edit, kind="scientific",
            write_fn=lambda v, d=self._device_name: self._bridge_set(
                d, "power", float(v)),                 # Vpp 直传
            highlight=self._row_steady)
        lay.addWidget(steady)

        # ── w2 波形选项 ──
        wf = QtWidgets.QHBoxLayout()
        wf.addWidget(QtWidgets.QLabel("波形:"))
        self.combo_waveform = QtWidgets.QComboBox()
        self.combo_waveform.currentTextChanged.connect(self._on_waveform_changed)
        self.btn_rescan = QtWidgets.QPushButton("重新扫描")
        self.btn_rescan.clicked.connect(self.rescan_waveforms)
        wf.addWidget(self.combo_waveform, 1)
        wf.addWidget(self.btn_rescan)
        lay.addLayout(wf)

        # ── w3 波形参数（随所选 py 动态）──
        self.params_box = QtWidgets.QGroupBox("波形参数")
        self.params_lay = QtWidgets.QVBoxLayout(self.params_box)
        self.params_lay.setContentsMargins(6, 4, 6, 4)
        self.params_lay.setSpacing(2)
        lay.addWidget(self.params_box)

        # ── 动作 + 状态 ──
        actions = QtWidgets.QHBoxLayout()
        self.btn_upload = QtWidgets.QPushButton("上传")
        self.btn_upload.clicked.connect(self._on_upload)
        self.btn_preview = QtWidgets.QPushButton("预览")
        self.btn_preview.clicked.connect(self._on_preview)
        self.btn_trigger = QtWidgets.QPushButton("触发")
        self.btn_trigger.clicked.connect(self._on_trigger)
        actions.addWidget(self.btn_upload)
        actions.addWidget(self.btn_preview)
        actions.addWidget(self.btn_trigger)
        actions.addStretch(1)
        self.lbl_status = QtWidgets.QLabel("")
        self.lbl_status.setStyleSheet("color: #666; font-size: 10px;")
        actions.addWidget(self.lbl_status)
        lay.addLayout(actions)

        # ── 波形图预览（pyqtgraph）──
        self.plot = pg.PlotWidget()
        self.plot.setMinimumHeight(140)
        lay.addWidget(self.plot, stretch=1)

    def _bridge_set(self, device: str, param: str, value: Any) -> None:
        if self._bridge is not None:
            self._bridge.set(device, param, value, raise_on_error=False)

    # ------------------------------------------------------------------
    # 波形注册表 / 热更新
    # ------------------------------------------------------------------
    def rescan_waveforms(self) -> None:
        found = scan_waveforms()
        current = self.combo_waveform.currentText()
        self.combo_waveform.blockSignals(True)
        self.combo_waveform.clear()
        self.combo_waveform.addItem("(简单默认 sine)")
        for name in sorted(found):
            self.combo_waveform.addItem(name)
        if current in found:
            self.combo_waveform.setCurrentText(current)
        self.combo_waveform.blockSignals(False)
        self._on_waveform_changed(self.combo_waveform.currentText())

    def _on_waveform_changed(self, name: str) -> None:
        if not name or name.startswith("("):
            self._module = None
        else:
            unload_waveform_module(name)          # 热更新：清旧代
            try:
                self._module = load_waveform_module(name, reload=True)
            except Exception as exc:
                self._module = None
                self.lbl_status.setText(f"波形加载失败: {exc}")
        self._rebuild_params()

    def _rebuild_params(self) -> None:
        while self.params_lay.count():
            item = self.params_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._param_edits = {}
        mod = self._module
        if mod is None:
            self.lbl_status.setText("简单默认 sine（无波形 py）")
            return
        for name, init in zip(module_params(mod), module_initial(mod)):
            row = QtWidgets.QHBoxLayout()
            row.addWidget(QtWidgets.QLabel(name))
            edit = QtWidgets.QLineEdit(str(init))
            row.addWidget(edit, 1)
            self.params_lay.addLayout(row)
            self._param_edits[name] = edit
        self.lbl_status.setText(f"波形模块: {getattr(mod, '__name__', '?')}")

    # ------------------------------------------------------------------
    # 动作（全走 bridge）
    # ------------------------------------------------------------------
    def _param_values(self) -> Dict[str, Any]:
        return {n: e.text() for n, e in self._param_edits.items()}

    def _make_waveform(self) -> Any:
        from bridge.ports import Waveform
        args = self._param_values()
        mod = self._module
        fs = 1e9
        t_max = float(args.get("t_max", 2e-6)) if mod else 1e-6
        ts = [i / fs for i in range(max(16, int(t_max * fs)))]
        vals = None
        if mod is not None:
            try:
                vals = compute_waveform(mod, ts, args)
            except Exception:
                vals = None
        if vals is None:
            f0 = 1e6
            amp = 0.5
            vals = [amp * math.sin(2.0 * math.pi * f0 * i / fs) for i in range(len(ts))]
        return Waveform(name=self._device_name, time_axis=ts,
                        arrays={"Amplitude": vals}, params=args)

    def _plot_waveform(self, wf: Any) -> None:
        try:
            self.plot.clear()
            self.plot.plot(wf.time_axis, wf.arrays.get("Amplitude", []))
        except Exception:
            pass

    def _on_upload(self) -> None:
        if self._bridge is None:
            return
        try:
            wf = self._make_waveform()
            self._bridge.upload_waveform(self._device_name, wf)
            self._plot_waveform(wf)
            self.lbl_status.setText("波形已上传")
        except Exception as exc:
            self.lbl_status.setText(f"上传失败: {exc}")

    def _on_preview(self) -> None:
        if self._bridge is None:
            return
        try:
            wf = self._make_waveform()
            ok, result = self._bridge.preview_waveform(self._device_name, wf)
            self._plot_waveform(wf)
            self.lbl_status.setText(f"预览 {'OK' if ok else '失败'}")
        except Exception as exc:
            self.lbl_status.setText(f"预览失败: {exc}")

    def _on_trigger(self) -> None:
        if self._bridge is None:
            return
        try:
            self._bridge.trigger(self._device_name)
            self.lbl_status.setText("已触发 (*TRG)")
        except Exception as exc:
            self.lbl_status.setText(f"触发失败: {exc}")

    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass
