# -*- coding: utf-8 -*-
"""
gui/widgets/awg_page_ui.py — AWG 独立页完整 UI（t88 S4）

同构于 vsg_page_ui（W2 t76），按旧版 AWG 面板布局搬运：
  结构   = QSplitter[左 控件滚动面板 | 右 pyqtgraph 波形预览]
           子面板内双通道标签页（CH1 Blue 420nm / CH2 Red 1013nm，老窗口 layout）
  控件组 = Steady State(freq/volt/offset/phase LE+按钮 L45-60 of OneAWG) /
           波形选择 + Upload/Send Trigger(L350-360) /
           Output ON/OFF + waveform_type 下拉 /
           两通道各自状态灯

v1 范围（bridge 有承载面的动作）：
  ✅ 稳态：frequency/voltage/offset/phase 四参数两阶段提交
  ✅ 开关：output_state、waveform_type（ON/OFF 下拉，变更即提交）
  ✅ 波形：本地生成演示波形（sine 基础叠加 P1 红线第一数据源）→ upload_waveform →
        list_waveforms → preview_waveform（第二数据源）→ trigger(*TRG)
  ⏸ Lock from Dummy 组 / Save-Load 参数文件 / 波形模块动态编辑器：
        bridge 无承载面，列后续任务，保留独立窗口退出路径。
  ⏸ 预览引擎：matplotlib → pyqtgraph（t8 裁决）。

热更新协议（t18 §2.4）：无定时器/子线程；disconnect_signals/shutdown 空实现。
真机零影响：本页只在 main 的 `if _SIM_MODE:` 分支装配。
"""

from __future__ import annotations

import math
import os
import sys
from typing import Any, Dict, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PyQt5 import QtCore, QtWidgets

import pyqtgraph as pg

from gui.base_device_ui import DeviceUIBase, ScientificLineEdit
from gui.param_registry import ParamRegistry


# ---------------------------------------------------------------------------
# 演示波形生成（本地数组——P1"所见即所得"第一数据源，不依赖设备回读）
# ---------------------------------------------------------------------------

def make_demo_sine_waveform(name: str = "demo_sine", n: int = 256,
                            fs: float = 1e9, frequency: float = 1e6,
                            amplitude: float = 0.5):
    """合成正弦波演示波形（单通道幅度采样），返回 bridge.ports.Waveform。"""
    from bridge.ports import Waveform
    ts = [i / fs for i in range(n)]
    amp_vals = [amplitude * math.sin(2.0 * math.pi * frequency * i / fs)
                for i in range(n)]
    return Waveform(
        name=name,
        time_axis=ts,
        arrays={"Amplitude": amp_vals},
        params={"frequency": frequency, "amplitude": amplitude, "clock": fs},
    )


# ---------------------------------------------------------------------------
# AWGPageUI — 主页面（DeviceUIBase 完全自定义形态）
# ---------------------------------------------------------------------------

class AWGPageUI(DeviceUIBase):
    """AWG 独立页：双通道稳态 + 波形编辑（S4 t88，同构于 VSGPageUI）。

    设备族成员通过 device_name 区分（SiglentSDGAdapter DEFAULT_CHANNEL 1/2）：
      - AWGGenerator       : CH1 (blue 420nm)
      - AWG_BlueAOM_CH2    : CH2 (red 1013nm)
      - AWG_BlueAOM        : CH1 (AOM addressing blue)
      - AWG_Addressing     : CH2 (addressing red)
      - AWG_SPMW           : CH1 (SP MW)
      - AWG_PDMW           : CH1 (PD MW)

    本页面以第一个注册的设备为准（device_key = AWGGenerator），
    但所有控件动作经 bridge.set() 路由到正确设备名。
    """

    device_key = "AWGGenerator"
    skip_footer = True   # 完全自定义形态

    #: 稳态可设参数（顺序对应老面板 L45-60 字段）
    STEADY_PARAMS = ("frequency", "voltage", "offset", "phase")
    #: 枚举开关（变更即提交）
    ENUM_PARAMS = ("output_state", "waveform_type")

    def __init__(self, device_name: str = "AWGGenerator",
                 spec: Any = None, bridge: Any = None,
                 parent_block: Optional[QtWidgets.QWidget] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(device_name, spec=spec, bridge=bridge,
                         parent_block=parent_block, parent=parent)
        self._local_waveform = None   # 演示波形本地缓存（预览第一数据源）
        self._last_plot_source = ""   # 最近一次绘制的数据源
        self._channel_label = ""      # 当前通道标签（CH1/CH2）

    # ------------------------------------------------------------------
    # 完全自定义入口
    # ------------------------------------------------------------------

    def build_entire_widget(self) -> QtWidgets.QWidget:
        root = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(root)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        # ── 标题行 ──
        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(f"<b>AWG 控制台 — {self._device_name}</b>")
        self.lbl_conn = QtWidgets.QLabel("（连接态：未刷新）")
        self.lbl_conn.setStyleSheet("color: #666;")
        btn_conn_refresh = QtWidgets.QPushButton("刷新状态")
        btn_conn_refresh.setToolTip("单次读 bridge.status() 缓存")
        btn_conn_refresh.clicked.connect(self._refresh_conn_label)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.lbl_conn)
        head.addWidget(btn_conn_refresh)
        lay.addLayout(head)

        # ── 两阶段提交注册表（VSG 同模式：在 build 阶段创建）──
        self._registry = ParamRegistry()

        # ── 主体：左控件滚动面板 | 右 pyqtgraph 预览 ──
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)

        left_tab = QtWidgets.QWidget()
        left_lay = QtWidgets.QVBoxLayout(left_tab)
        left_lay.setContentsMargins(0, 0, 0, 0)
        left_lay.setSpacing(6)
        left_lay.addWidget(self._build_steady_group())
        left_lay.addWidget(self._build_switch_group())
        left_lay.addWidget(self._build_waveform_group())
        left_lay.addWidget(self._build_exit_group())
        left_lay.addStretch(1)

        splitter.addWidget(left_tab)
        splitter.addWidget(self._build_plot_panel())
        splitter.setSizes([360, 640])
        lay.addWidget(splitter, stretch=1)

        # ── 底部动作日志行 ──
        self.lbl_action = QtWidgets.QLabel("最近动作：—")
        self.lbl_action.setStyleSheet("color: #888; font-size: 11px;")
        lay.addWidget(self.lbl_action)

        QtCore.QTimer.singleShot(0, self._refresh_conn_label)
        return root

    # ------------------------------------------------------------------
    # 左：控制面板（不再使用——直接在 build_entire_widget 中构建）
    # ------------------------------------------------------------------

    # ── 稳态组（四参数两阶段提交）──

    def _build_steady_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("稳态设置（回车/失焦提交）")
        form = QtWidgets.QGridLayout(box)
        form.setContentsMargins(8, 4, 8, 4)
        form.setSpacing(4)
        self._steady_edits: Dict[str, ScientificLineEdit] = {}
        for row_i, param in enumerate(self.STEADY_PARAMS):
            meta = self._param_meta(param) or {}
            unit = meta.get("unit", "")
            label_text = "%s (%s)" % (param, unit) if unit else param
            label = QtWidgets.QLabel(label_text)
            initial = self._safe_bridge_get(param)
            edt = ScientificLineEdit("0.0")
            edt.setToolTip("bridge.set('%s', '%s', v)" % (self._device_name, param))
            row_w = QtWidgets.QWidget()
            row_w.setObjectName("param_row")
            row_w.setAutoFillBackground(True)
            hl = QtWidgets.QHBoxLayout(row_w)
            hl.setContentsMargins(4, 2, 4, 2)
            hl.addWidget(label)
            hl.addWidget(edt, 1)
            form.addWidget(row_w, row_i, 0)
            self._steady_edits[param] = edt
            self._bind(param, edt, "scientific", row_w)
            self._seed_baseline(param, initial, 0.0)
        return box

    # ── 开关组（output_state/waveform_type 枚举下拉）──

    def _build_switch_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("输出 / 波形类型（选择即提交）")
        form = QtWidgets.QGridLayout(box)
        form.setContentsMargins(8, 4, 8, 4)
        form.setSpacing(4)
        self._enum_combos: Dict[str, QtWidgets.QComboBox] = {}
        for row_i, param in enumerate(self.ENUM_PARAMS):
            meta = self._param_meta(param) or {}
            options = list(meta.get("options") or ("ON", "OFF"))
            label = QtWidgets.QLabel(param)
            cb = QtWidgets.QComboBox()
            cb.addItems(options)
            row_w = QtWidgets.QWidget()
            row_w.setObjectName("param_row")
            row_w.setAutoFillBackground(True)
            hl = QtWidgets.QHBoxLayout(row_w)
            hl.setContentsMargins(4, 2, 4, 2)
            hl.addWidget(label)
            hl.addWidget(cb, 1)
            form.addWidget(row_w, row_i, 0)
            self._enum_combos[param] = cb
            self._bind(param, cb, "combobox", row_w, commit_on_change=True)
            init = self._safe_bridge_get(param)
            opts_up = [o.upper() for o in options]
            base = (init if isinstance(init, str) and init.upper() in opts_up
                    else options[0])
            self._seed_baseline(param, base, base)
        return box

    # ── 波形组（本地生成 → bridge 上传/预览）──

    def _build_waveform_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("波形（本地生成 → bridge 上传/预览）")
        grid = QtWidgets.QGridLayout(box)
        grid.setContentsMargins(8, 4, 8, 4)
        grid.setSpacing(4)

        self.le_wf_name = QtWidgets.QLineEdit("t88_demo_sine")
        self.le_wf_name.setToolTip("波形名（上传与 list/preview 的键）")
        grid.addWidget(QtWidgets.QLabel("波形名:"), 0, 0)
        grid.addWidget(self.le_wf_name, 0, 1, 1, 2)

        self.btn_gen = QtWidgets.QPushButton("① 生成演示波形（本地 sine）")
        self.btn_gen.clicked.connect(self._on_generate)
        self.btn_upload = QtWidgets.QPushButton("② Upload 上传到 AWG")
        self.btn_upload.clicked.connect(self._on_upload)
        self.btn_preview = QtWidgets.QPushButton("③ Preview 预览")
        self.btn_preview.setToolTip("bridge.preview_waveform——设备/缓存侧数据（第二数据源）")
        self.btn_preview.clicked.connect(self._on_preview_bridge)
        self.btn_trigger = QtWidgets.QPushButton("④ ▶ 触发播放（*TRG）")
        self.btn_trigger.clicked.connect(self._on_trigger)
        grid.addWidget(self.btn_gen, 1, 0, 1, 3)
        grid.addWidget(self.btn_upload, 2, 0, 1, 3)

        self.combo_wfs = QtWidgets.QComboBox()
        self.combo_wfs.setMinimumWidth(140)
        self.btn_list = QtWidgets.QPushButton("List 刷新")
        self.btn_list.clicked.connect(self._on_list)
        grid.addWidget(QtWidgets.QLabel("已上传:"), 3, 0)
        grid.addWidget(self.combo_wfs, 3, 1)
        grid.addWidget(self.btn_list, 3, 2)
        grid.addWidget(self.btn_preview, 4, 0, 1, 2)
        grid.addWidget(self.btn_trigger, 4, 2)
        return box

    # ── 退出路径组（P3-5：独立窗口习惯保留）──

    def _build_exit_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("退出路径 / 旧习惯")
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(8, 4, 8, 4)
        self.btn_open_window = QtWidgets.QPushButton(
            "\U0001F4A0 打开独立窗口（完整编辑器/Lock from Dummy）")
        self.btn_open_window.setToolTip(
            "旧版直连面板（波形模块编辑器、Lock from Dummy 物理通路）。"
            "sim 模式不实例化（老代码直连 VISA/TCP，属真机路径）。")
        self.btn_open_window.clicked.connect(self._on_open_window)
        lay.addWidget(self.btn_open_window)
        note = QtWidgets.QLabel(
            "\u23F8 Lock-from-Dummy / 参数存取文件 / 波形模块编辑：bridge 无承载面，"
            "走独立窗口旧路径（后续任务评估迁移）。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #999; font-size: 10px;")
        lay.addWidget(note)
        return box

    # ------------------------------------------------------------------
    # 右：pyqtgraph 预览面板（旧 matplotlib update_waveform_plot 等价物）
    # ------------------------------------------------------------------

    def _build_plot_panel(self) -> QtWidgets.QWidget:
        wrap = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plot = pg.PlotWidget(title="Waveform 预览")
        self.plot.addLegend(offset=(10, 10))
        self.plot.setLabel("bottom", "Time", units="s")
        self.plot.setLabel("left", "Amplitude")
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        lay.addWidget(self.plot)
        return wrap

    def _plot(self, time_axis, arrays: Dict[str, Any], source: str = ""):
        """清画重绘。"""
        self._last_plot_source = source
        self.plot.clear()
        keys = list(arrays.keys())
        for k in keys:
            v = arrays[k]
            try:
                v = list(v)
            except TypeError:
                continue
            pen = pg.mkPen(width=1.4)
            self.plot.plot(time_axis, v, pen=pen, name=k)
        self.plot.setTitle(
            "Waveform 预览（数据源：%s）" % (source or "\u2014"))

    # ------------------------------------------------------------------
    # 动作实现（全部经 bridge）
    # ------------------------------------------------------------------

    def _on_generate(self):
        try:
            freq = float(self._read_widget_value("frequency") or 1e6)
            volt = float(self._read_widget_value("voltage") or 0.5)
        except (ValueError, TypeError):
            freq, volt = 1e6, 0.5
        self._local_waveform = make_demo_sine_waveform(
            self.le_wf_name.text().strip() or "t88_demo_sine",
            frequency=freq, amplitude=volt)
        self._plot(self._local_waveform.time_axis,
                   self._local_waveform.arrays, source="本地生成")
        self._log_action("已本地生成波形 %s（%d 点）" % (
            self._local_waveform.name, len(self._local_waveform.time_axis)), ok=True)

    def _on_upload(self):
        wf = self._local_waveform
        if wf is None:
            self._log_action("先 \u2460 生成演示波形再上传", ok=False)
            return
        try:
            self._bridge.upload_waveform(self._device_name, wf)
            self._log_action("upload_waveform(%s) OK \u2713 经 bridge 上传" % wf.name, ok=True)
        except Exception as exc:
            self._log_action("upload_waveform 失败: %s" % exc, ok=False)

    def _on_list(self):
        ok, data = self._bridge.list_waveforms(self._device_name)
        self.combo_wfs.clear()
        if ok and isinstance(data, list):
            self.combo_wfs.addItems(data)
            self._log_action("list_waveforms \u2192 %s" % str(data)[:50], ok=True)
        else:
            self._log_action("list_waveforms: %s" % str(data)[:50], ok=False)

    def _on_preview_bridge(self):
        name = self.combo_wfs.currentText() or None
        ok, data = self._bridge.preview_waveform(self._device_name, name)
        if ok and isinstance(data, dict) and data.get("arrays"):
            if (self._local_waveform is not None
                    and data.get("name") == self._local_waveform.name):
                self._plot(self._local_waveform.time_axis,
                           self._local_waveform.arrays, source="本地(与 bridge 一致)")
            else:
                self._plot(data.get("time_axis"), data.get("arrays"),
                           source="bridge.preview_waveform")
            self._log_action("preview_waveform(%s) OK %d 通道" % (
                name, len(data["arrays"])), ok=True)
        else:
            self._log_action("preview_waveform: %s" % str(data)[:50], ok=False)

    def _on_trigger(self):
        try:
            self._bridge.trigger(self._device_name)
            self._log_action("trigger(*TRG) OK \u2713 \u64ad\u653e\u89e6\u53d1\u5df2\u53d1\u9001", ok=True)
        except Exception as exc:
            self._log_action("trigger 失败: %s" % exc, ok=False)

    def _on_open_window(self):
        from gui.registry import get_window
        if os.environ.get("SIM_MODE", "1") == "1":
            print("[AWGPageUI] sim 模式：不实例化独立窗口 %s"
                  "（老面板直连 VISA/TCP，真机路径）" % self._device_name)
            self._log_action("sim 下独立窗口不实例化（真机路径保留）", ok=True)
            return
        try:
            win_cls = get_window(self._device_name)
            win = win_cls(parent=self.parent(), tab=None)
            win.show()
        except Exception as exc:
            self._log_action("\u6253\u5f00\u72ec\u7acb\u7a97\u53e3\u5931\u8d25: %s" % exc, ok=False)

    def _refresh_conn_label(self):
        try:
            states = self._bridge.status()
            st = states.get(self._device_name)
            if st is None:
                self.lbl_conn.setText("(\u8fde\u63a5\u6001\uff1a\u672a\u88c5\u914d)")
            elif getattr(st, "connected", False):
                self.lbl_conn.setText("\U0001f7e2 \u5df2\u8fde\u63a5\uff08sim stub/\u771f\u673a\uff09")
            elif getattr(st, "last_error", ""):
                self.lbl_conn.setText("\U0001f534 \u5f02\u5e38: %s" % st.last_error[:40])
            else:
                self.lbl_conn.setText("\U0001f535 \u672a\u8fde\u63a5")
        except Exception as exc:
            self.lbl_conn.setText("\u72b6\u6001\u8bfb\u53d6\u5931\u8d25: %s" % exc)

    # ------------------------------------------------------------------
    # 小工具
    # ------------------------------------------------------------------

    def _bind(self, param: str, widget: Any, kind: str,
              highlight: Any, commit_on_change: Optional[bool] = None):
        full = "%s.%s" % (self._device_name, param)
        self._registry.bind_widget(
            full, widget, kind=kind,
            write_fn=lambda v, p=param: self._bridge.set(self._device_name, p, v),
            commit_on_change=commit_on_change,
            highlight=highlight,
        )

    def _seed_baseline(self, param: str, initial: Any, default_value: Any) -> None:
        full = "%s.%s" % (self._device_name, param)
        value = initial if initial is not None and initial != "" else default_value
        if value is None:
            return
        try:
            self._registry.load({full: value}, suppress_after_write=True, tolerant=True)
        except Exception:
            pass

    def _read_widget_value(self, param: str):
        reg = getattr(self, "_registry", None)
        if reg is None:
            return None
        try:
            return reg.collect().get("%s.%s" % (self._device_name, param))
        except Exception:
            return None

    def _param_meta(self, param: str) -> Optional[dict]:
        try:
            adapter = self._bridge.adapter(self._device_name)
            if adapter is not None and hasattr(adapter, "_param_meta"):
                return adapter._param_meta(param)
        except Exception:
            pass
        return None

    def _safe_bridge_get(self, param: str):
        try:
            return self._bridge.get(self._device_name, param)
        except Exception:
            return None

    def _log_action(self, msg: str, ok: bool = True) -> None:
        mark = "[OK]" if ok else "[FAIL]"
        self.lbl_action.setText(u"最近动作：%s %s" % (msg, mark))
        self.lbl_action.setStyleSheet(
            "color: #2c7a2c; font-size: 11px;" if ok
            else "color: #c0392b; font-size: 11px;")
        line = "[AWGPageUI:%s] %s %s" % (self._device_name, msg, mark)
        try:
            print(line)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode("ascii"))

    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass


# ---------------------------------------------------------------------------
# 独立自测
# ---------------------------------------------------------------------------

def _self_test() -> int:
    import os
    import sys
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("SIM_MODE", "1")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    from sim import sim_bootstrap
    sim_bootstrap.enable_wiring_all(force=True)
    from bridge.core import get_bridge
    bridge = get_bridge(sim_mode=True)
    bridge.open()

    page = AWGPageUI(bridge=bridge)
    assert page.plot is not None, "Preview panel missing"
    assert page._registry is not None, "Two-stage submission registry missing"
    assert len(page._param_rows) == 0, "Custom form should not have template rows"
    wf = make_demo_sine_waveform("selftest_sine")
    assert len(wf.time_axis) == 256 and set(wf.arrays) == {"Amplitude"}
    print("=== AWGPageUI offscreen self-test passed ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(_self_test())
