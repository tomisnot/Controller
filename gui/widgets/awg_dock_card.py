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
import os
from typing import Any, Dict, Optional

from PyQt5 import QtCore, QtWidgets

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg  # t111 旧版观感
from matplotlib.figure import Figure

from gui.param_registry import ParamRegistry
from gui.base_device_ui import make_scientific
from gui.waveform_register import (
    scan_waveforms, load_waveform_module, unload_waveform_module,
    module_params, module_initial, compute_waveform, waveform_dir,
)


def make_mpl_canvas() -> FigureCanvasQTAgg:
    """旧版 plt 观感波形画布：黑底 + 网格 + 坐标轴。"""
    fig = Figure(figsize=(5, 2.6), dpi=100, facecolor="black")
    ax = fig.add_subplot(111)
    ax.set_facecolor("black")
    ax.tick_params(colors="white")
    ax.xaxis.label.set_color("white")
    ax.yaxis.label.set_color("white")
    ax.title.set_color("white")
    for spine in ax.spines.values():
        spine.set_color("#888")
    ax.grid(True, alpha=0.3)
    return FigureCanvasQTAgg(fig)


class AWGCard(QtWidgets.QFrame):
    """AWG 卡片（t110：QFrame 外壳，替代 QDockWidget——QMainWindow 嵌入 tab 不可见）。

    边框 QSS（卡片视觉）+ 自定义标题栏（设备名）+ **双击标题 → 独立窗口**：
      自管理弹出/回嵌——detach（setParent(None)+Window flag+show()）↔ attach
      （setParent(container)+回插布局+show()）。
    t112 Qt dock 原生语义（去按钮）：
      - detach 后标题条 = **dock 浮动窄蓝条**（小蓝边：窄高/蓝底/白字设备名）
      - **拖回容器即回嵌**：detached 时按住标题条拖动跟随，落入页面容器区域
        显示"可放置"高亮 → 释放 → 自动 _attach()
      - 保留：双击标题回嵌 + closeEvent 关闭即回嵌（dock 语义一致）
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
    # 弹出/回嵌（自管理，Qt dock 语义）
    # ------------------------------------------------------------------
    def toggle_detach(self) -> None:
        if not self._detached:
            self._detach()
        else:
            self._attach()

    def _detach(self) -> None:
        """弹为独立顶层窗口（标题条变 dock 浮动窄蓝条）。"""
        lay = self._container.layout()
        if lay is not None:
            lay.removeWidget(self)
        self.setParent(None)
        self.setWindowFlags(QtCore.Qt.Window)
        self._detached = True
        self._bar.set_attached(False)
        self.resize(560, 460)
        self.show()
        self.raise_()

    def _attach(self) -> None:
        """回嵌到横排容器（拖回/双击/关闭均可触发）。"""
        self._bar.clear_drop_highlight()
        self.setParent(self._container)
        self.setWindowFlags(QtCore.Qt.Widget)
        self._detached = False
        self._bar.set_attached(True)
        lay = self._container.layout()
        if lay is not None:
            lay.addWidget(self)
        self.show()

    def _container_rect_global(self):
        """容器全局矩形（拖回判定区域 = 页面横排容器）。"""
        tl = self._container.mapToGlobal(QtCore.QPoint(0, 0))
        return QtCore.QRect(tl, self._container.size())

    def closeEvent(self, event) -> None:  # noqa: N802
        """t111/t112：独立窗口关闭 → 回嵌卡片（不放回则事件忽略，保留窗口）。"""
        if self._detached:
            self._attach()
            event.ignore()
        else:
            super().closeEvent(event)


class _CardTitleBar(QtWidgets.QWidget):
    """标题栏（t112 Qt dock 语义，无按钮）。

    - 已嵌：正常高度浅底（设备名）
    - **已弹（detached）：dock 浮动窄蓝条**——窄高(16px)/蓝底/白字设备名（小蓝边）
    - 双击标题 → 弹出/回嵌
    - **拖回容器即回嵌**：detached 时按住标题条拖动跟随；落入页面容器区域显示
      "可放置"高亮 → 释放 → 自动 _attach()（Qt dock 拖回语义）
    """

    def __init__(self, title: str, card: AWGCard):
        super().__init__()
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)  # t113: QSS 背景生效(小蓝边可见)
        self._card = card
        self._drag_offset = None
        self._lbl = QtWidgets.QLabel(f"<b>{title}</b>")
        self._lbl.setToolTip("双击标题栏弹出/回嵌；拖动标题条回容器即可放回")
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(10, 3, 10, 3)
        lay.addWidget(self._lbl)
        lay.addStretch(1)
        self.set_attached(True)

    # ------------------------------------------------------------------
    # dock 浮动小蓝边样式切换
    # ------------------------------------------------------------------
    def set_attached(self, attached: bool) -> None:
        """已嵌=正常标题；已弹=dock 浮动窄蓝条（小蓝边，t113 蓝条 16→24px 可读）。"""
        if attached:
            self.setFixedHeight(26)
            self.setStyleSheet(
                "_CardTitleBar { background: #eceff1; border-bottom: 1px solid #bbb; }")
            self._lbl.setStyleSheet("color: #333;")
        else:
            self.setFixedHeight(24)          # dock 浮动条（t113：16 太小标题挤）
            self.setStyleSheet(
                "_CardTitleBar { background: #1e88e5; border-radius: 2px; }")
            self._lbl.setStyleSheet("color: white;")

    # ------------------------------------------------------------------
    # 拖回回嵌（Qt dock 拖回语义）
    # ------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == QtCore.Qt.LeftButton and self._card._detached:
            self._drag_offset = (event.globalPos()
                                 - self._card.frameGeometry().topLeft())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and self._card._detached:
            self._card.move(event.globalPos() - self._drag_offset)
            self._update_drop_highlight(event.globalPos())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            if self._card._detached:
                center = self._card.frameGeometry().center()
                if self._card._container_rect_global().contains(center):
                    self._card._attach()      # 拖回容器 → 放回
            self._card._bar.clear_drop_highlight()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def _update_drop_highlight(self, global_pos) -> None:
        """拖入容器区域 → 容器显示"可放置"高亮（dashed 蓝边）。"""
        over = self._card._container_rect_global().contains(
            self._card.frameGeometry().center())
        if over:
            self._card._container.setStyleSheet(
                "QWidget { border: 2px dashed #1e88e5; }")
        else:
            self._card._container.setStyleSheet("")

    def clear_drop_highlight(self) -> None:
        self._card._container.setStyleSheet("")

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

        # ── w2 波形选项（t111 旧版交互：Load Waveform 按钮 + 波形名 QLabel）──
        wf = QtWidgets.QHBoxLayout()
        self.btn_load_waveform = QtWidgets.QPushButton("Load Waveform:")
        self.btn_load_waveform.setToolTip(
            "从 waveforms/awg_waveforms/ 选择波形 py 文件（旧版交互：QFileDialog + importlib）")
        self.btn_load_waveform.clicked.connect(self._on_load_waveform_clicked)
        self.lbl_waveform_name = QtWidgets.QLabel("（未加载）")
        self.lbl_waveform_name.setStyleSheet("color: #3366cc;")
        self.btn_reload = QtWidgets.QPushButton("重载")
        self.btn_reload.setToolTip("重载当前波形 py（文件改动热更新）")
        self.btn_reload.clicked.connect(self.reload_current)
        wf.addWidget(self.btn_load_waveform)
        wf.addWidget(self.lbl_waveform_name, 1)
        wf.addWidget(self.btn_reload)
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

        # ── 波形图预览（matplotlib，旧版 plt 观感：黑底+网格）──
        self.canvas = make_mpl_canvas()
        self.canvas.setMinimumHeight(150)
        lay.addWidget(self.canvas, stretch=1)

    def _bridge_set(self, device: str, param: str, value: Any) -> None:
        if self._bridge is not None:
            self._bridge.set(device, param, value, raise_on_error=False)

    # ------------------------------------------------------------------
    # 波形注册表 / 热更新
    # ------------------------------------------------------------------
    # 波形加载（t111 旧版交互：Load Waveform 按钮 + importlib；热更新保留）
    # ------------------------------------------------------------------
    def _on_load_waveform_clicked(self) -> None:
        """旧版交互：QFileDialog 从波形目录选 py → importlib 加载 + 重建参数表。"""
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self.lbl_status.setText("offscreen：请用 load_waveform_file(path)")
            return
        from gui.waveform_register import waveform_dir
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load Waveform", str(waveform_dir()), "波形 py (*.py)")
        if path:
            self.load_waveform_file(path)

    def load_waveform_file(self, path: Any) -> bool:
        """按文件加载波形 py（unload 旧代 + reload 新代），重建参数表。"""
        import os as _os
        from pathlib import Path as _Path
        p = _Path(str(path))
        name = p.stem
        if not p.is_file() or p.suffix != ".py":
            self.lbl_status.setText(f"无效波形文件: {path}")
            return False
        unload_waveform_module(name)          # 热更新：清旧代
        try:
            self._module = load_waveform_module(name, reload=True)
        except Exception as exc:
            self._module = None
            self.lbl_status.setText(f"波形加载失败: {exc}")
            return False
        self.lbl_waveform_name.setText(name)
        self._rebuild_params()
        return True

    def reload_current(self) -> None:
        """重载当前波形 py（文件改动热更新）。"""
        mod = self._module
        if mod is None:
            self.lbl_status.setText("未加载波形 py")
            return
        name = getattr(mod, "__name__", "")
        self.load_waveform_file(os.path.join(str(waveform_dir()), name + ".py"))
        self.lbl_status.setText(f"已重载 {name}")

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
        """matplotlib 画布绘制（旧版 plt 观感）。"""
        try:
            self.canvas.figure.clear()
            ax = self.canvas.figure.add_subplot(111)
            ax.set_facecolor("black")
            ax.tick_params(colors="white")
            ax.xaxis.label.set_color("white")
            ax.yaxis.label.set_color("white")
            ax.title.set_color("white")
            for spine in ax.spines.values():
                spine.set_color("#888")
            ax.grid(True, alpha=0.3)
            ax.set_xlabel("Time (s)")
            ax.set_ylabel("Amplitude")
            ax.plot(wf.time_axis, wf.arrays.get("Amplitude", []), color="#4fc3f7")
            self.canvas.draw()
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
