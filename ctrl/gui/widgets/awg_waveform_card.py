# -*- coding: utf-8 -*-
"""
gui/widgets/awg_waveform_card.py — AWG 波形卡片（t107 · AWG 页重构）

每卡对应一台 AWG 设备：设备名 + 波形 py 下拉（waveform_register）+ 动态参数表
（按所选 py 的 parameter_list 生成 QLineEdit）+ 上传/预览/触发。

- 换 py → 卸载旧模块 reload 新模块（py 改动也支持重载）→ 重建参数表
- 双击卡片标题 → openWindowRequested(device)（页面/主程序弹独立窗口，可并发多开）
- 动作全走 bridge（upload_waveform/preview_waveform/trigger——红线复用）
- 简单默认波形（demo sine）作为未选 py 时的兜底（两份键盘并存清晰）
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from PyQt5 import QtCore, QtWidgets

from ctrl.gui.waveform_register import (
    scan_waveforms, load_waveform_module, unload_waveform_module,
    module_params, module_initial, compute_waveform,
)


class AWGWaveformCard(QtWidgets.QWidget):
    """单台 AWG 的波形卡片。

    信号：
      openWindowRequested(str) — 双击标题/按钮 → 页面弹独立窗口（并发多开）
    """

    openWindowRequested = QtCore.pyqtSignal(str)

    def __init__(self, device_name: str, bridge: Any = None, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._bridge = bridge
        self._module = None
        self._param_edits: Dict[str, QtWidgets.QLineEdit] = {}
        self._waveforms: Dict[str, Any] = {}   # 波形名 → 路径
        self._build_ui()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        outer.setSpacing(4)
        self.setStyleSheet(
            "AWGWaveformCard { border: 1px solid #bbb; border-radius: 4px; }")

        # ── 标题行（双击 → 独立窗口）──
        self.lbl_title = QtWidgets.QLabel(f"<b>{self._device_name}</b>")
        self.lbl_title.setToolTip("双击标题 → 卡片弹为独立窗口（可并发多开）")
        self.btn_detach = QtWidgets.QPushButton("⧉ 独立窗口")
        self.btn_detach.clicked.connect(
            lambda: self.openWindowRequested.emit(self._device_name))
        head = QtWidgets.QHBoxLayout()
        head.addWidget(self.lbl_title)
        head.addStretch(1)
        head.addWidget(self.btn_detach)
        outer.addLayout(head)

        # ── 波形选择行 ──
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("波形:"))
        self.combo_waveform = QtWidgets.QComboBox()
        self.combo_waveform.currentTextChanged.connect(self._on_waveform_changed)
        self.btn_rescan = QtWidgets.QPushButton("重新扫描")
        self.btn_rescan.setToolTip("重新扫描 waveforms/awg_waveforms/（热更新）")
        self.btn_rescan.clicked.connect(self.rescan_waveforms)
        row.addWidget(self.combo_waveform, 1)
        row.addWidget(self.btn_rescan)
        outer.addLayout(row)

        # ── 参数表（随所选 py 动态）──
        self.params_box = QtWidgets.QGroupBox("波形参数")
        self.params_lay = QtWidgets.QVBoxLayout(self.params_box)
        self.params_lay.setContentsMargins(6, 4, 6, 4)
        self.params_lay.setSpacing(2)
        outer.addWidget(self.params_box)

        # ── 动作行 ──
        actions = QtWidgets.QHBoxLayout()
        self.btn_upload = QtWidgets.QPushButton("上传波形")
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
        self.lbl_status.setStyleSheet("color: #666; font-size: 11px;")
        actions.addWidget(self.lbl_status)
        outer.addLayout(actions)

        self.lbl_title.mouseDoubleClickEvent = self._on_title_double_clicked

        self.rescan_waveforms()

    # ------------------------------------------------------------------
    # 波形注册表 / 热更新
    # ------------------------------------------------------------------
    def rescan_waveforms(self) -> None:
        """重新扫描波形文件夹（开机/热更新入口）。"""
        self._waveforms = scan_waveforms()
        current = self.combo_waveform.currentText()
        self.combo_waveform.blockSignals(True)
        self.combo_waveform.clear()
        self.combo_waveform.addItem("(简单默认 sine)")
        for name in sorted(self._waveforms):
            self.combo_waveform.addItem(name)
        if current in self._waveforms:
            self.combo_waveform.setCurrentText(current)
        self.combo_waveform.blockSignals(False)
        # 触发一次以恢复参数表（当前选择不变也重建——热更新后参数表随模块）
        self._on_waveform_changed(self.combo_waveform.currentText())

    def _on_waveform_changed(self, name: str) -> None:
        """选择波形 py → 加载/重载模块 → 重建参数表。"""
        if not name or name.startswith("("):
            self._module = None
        else:
            unload_waveform_module(name)          # 换 py/热更新：清旧代
            try:
                self._module = load_waveform_module(name, reload=True)
            except Exception as exc:
                self._module = None
                self.lbl_status.setText(f"波形加载失败: {exc}")
        self._rebuild_params()

    def _rebuild_params(self) -> None:
        """按模块 parameter_list 重建参数输入行。"""
        while self.params_lay.count():
            item = self.params_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._param_edits = {}
        mod = self._module
        if mod is None:
            # 简单默认键盘：sine 两参数
            for name, val in (("frequency", 1e6), ("amplitude", 0.5)):
                self._add_param_row(name, val)
            return
        for name, init in zip(module_params(mod), module_initial(mod)):
            self._add_param_row(name, init)
        self.lbl_status.setText(f"波形模块: {getattr(mod, '__name__', '?')}")

    def _add_param_row(self, name: str, value: Any) -> None:
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(name))
        edit = QtWidgets.QLineEdit(str(value))
        row.addWidget(edit, 1)
        self.params_lay.addLayout(row)
        self._param_edits[name] = edit

    # ------------------------------------------------------------------
    # 动作（全走 bridge）
    # ------------------------------------------------------------------
    def _param_values(self) -> Dict[str, Any]:
        return {n: e.text() for n, e in self._param_edits.items()}

    def _make_waveform(self) -> Any:
        """按当前参数生成波形对象（py compute 或默认 sine）。"""
        from ctrl.bridge.ports import Waveform
        args = self._param_values()
        mod = self._module
        fs = 1e9
        t_max = float(args.get("t_max", 2e-6)) if mod else 1e-6
        n = max(16, int(t_max * fs))
        ts = [i / fs for i in range(n)]
        if mod is not None:
            try:
                vals = compute_waveform(mod, ts, args)
            except Exception:
                vals = None
        else:
            vals = None
        if vals is None:
            f0 = float(args.get("frequency", 1e6))
            amp = float(args.get("amplitude", 0.5))
            vals = [amp * math.sin(2.0 * math.pi * f0 * i / fs) for i in range(n)]
        return Waveform(name=self._device_name, time_axis=ts,
                        arrays={"Amplitude": vals}, params=args)

    def _on_upload(self) -> None:
        if self._bridge is None:
            self.lbl_status.setText("无 bridge")
            return
        try:
            wf = self._make_waveform()
            self._bridge.upload_waveform(self._device_name, wf)
            self.lbl_status.setText("波形已上传")
        except Exception as exc:
            self.lbl_status.setText(f"上传失败: {exc}")

    def _on_preview(self) -> None:
        if self._bridge is None:
            return
        try:
            wf = self._make_waveform()
            ok, result = self._bridge.preview_waveform(self._device_name, wf)
            self.lbl_status.setText(
                f"预览 {'OK' if ok else '失败'}: {result if isinstance(result, str) else '生成'}")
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

    # ------------------------------------------------------------------
    # 双击 → 独立窗口
    # ------------------------------------------------------------------
    def _on_title_double_clicked(self, event) -> None:
        if event.button() == QtCore.Qt.LeftButton:
            self.openWindowRequested.emit(self._device_name)

    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass
