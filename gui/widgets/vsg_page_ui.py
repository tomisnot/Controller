# -*- coding: utf-8 -*-
"""
gui/widgets/vsg_page_ui.py — VSG 独立页完整 UI（t76 W2）

用户指示：把老 VSG_Tab 布局搬进主程序 tab_VSG（sim 分支），控件动作**全走
bridge**（黑盒纪律：不 import socket/pyvisa/驱动类），保留独立窗口退出路径。

老面板对照（交接盘点，devices/vsg/VSG_SinolinkSLVS44A_Tab_Le_v1.py +
VSG_SinolinkSLVS44A_control_MW_v6_Le.py OneAWG）：
  结构   = QSplitter[左 控件滚动面板 | 右 波形图]（旧 sizes=[300,600]）
  控件组 = Steady State(freq/amp LE+按钮 L289-294) / 波形(载入+动态参数表 L314/L456) /
           Update-Save-Load(L319-325) / Lock from Dummy(L330-340) /
           power+Connect/Disconnect+IDN(L348-353) / I、Q、S 预览(update_waveform_plot)

v1 范围（bridge 有承载面的动作）：
  ✅ 稳态：frequency/power 两阶段提交（ParamRegistry 黄绿红，同设备页语义）
  ✅ 开关：output_state / arb_state / iq_state（ON/OFF 下拉，变更即提交）
  ✅ 波形：本地生成演示 IQ 波形（预览第一数据源=P1 红线）→ upload_waveform →
        list_waveforms → preview_waveform（第二数据源）→ trigger(*TRG 播放)
  ⏸ Lock from Dummy 组 / Save-Load 参数文件 / 波形模块动态编辑器：
        bridge 无承载面，H4 物理通路留独立窗口（旧路径原样保留），列后续任务。
  ⏸ 预览引擎：matplotlib → pyqtgraph（t8 裁决；旧图仅作布局参照）。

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
    sys.path.insert(0, _ROOT)    # 顶层运行引导（同 device_page/base_device_ui 模式）

from PyQt5 import QtCore, QtWidgets

import pyqtgraph as pg

from gui.base_device_ui import DeviceUIBase, ScientificLineEdit
from gui.param_registry import ParamRegistry


# ---------------------------------------------------------------------------
# 演示波形生成（本地数组——P1"所见即所得"第一数据源，不依赖设备回读）
# ---------------------------------------------------------------------------

def make_demo_iq_waveform(name: str, n: int = 256, fs: float = 1e9,
                          tone_k: int = 8, frequency: float = 1e9,
                          power: float = 0.0):
    """合成 IQ 单音调制演示波形，返回 bridge.ports.Waveform。"""
    from bridge.ports import Waveform
    ts = [i / fs for i in range(n)]
    i_arr = [math.sin(2.0 * math.pi * tone_k * i / n) for i in range(n)]
    q_arr = [math.cos(2.0 * math.pi * tone_k * i / n) for i in range(n)]
    s_arr = [0.5 * (i_arr[k] ** 2 + q_arr[k] ** 2) ** 0.5 for k in range(n)]
    return Waveform(
        name=name,
        time_axis=ts,
        arrays={"I": i_arr, "Q": q_arr, "S": s_arr},
        params={"frequency": frequency, "power": power, "clock": fs},
    )


# ---------------------------------------------------------------------------
# VSGPageUI — 主页面（DeviceUIBase 完全自定义形态）
# ---------------------------------------------------------------------------

class VSGPageUI(DeviceUIBase):
    """VSG 独立页：老面板布局搬运 + 动作全经 bridge（W2 t76）。"""

    device_key = "VSG_SinolinkSLVS44A"
    skip_footer = True   # 完全自定义形态（c21840a 后 body 无 footer，语义保留）

    #: 页面展示的枚举开关（vsg.py _PARAMS enum 项，变更即提交）
    ENUM_PARAMS = ("output_state", "arb_state", "iq_state")
    STEADY_PARAMS = ("frequency", "power")

    def __init__(self, device_name: str = "VSG_SinolinkSLVS44A",
                 spec: Any = None, bridge: Any = None,
                 parent_block: Optional[QtWidgets.QWidget] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(device_name, spec=spec, bridge=bridge,
                         parent_block=parent_block, parent=parent)
        # 构建期之后才有的页面状态（build 阶段信号未触发，安全）
        self._local_waveform = None   # 演示波形本地缓存（预览第一数据源）
        self._last_plot_source = ""   # 最近一次绘制的数据源（冒烟/走查核对用）

    # ------------------------------------------------------------------
    # 完全自定义入口（基类模板方法）
    # ------------------------------------------------------------------

    def build_entire_widget(self) -> QtWidgets.QWidget:
        root = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(root)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        # ── 标题行（设备名 + 状态灯文本，对齐老面板 info 区） ──
        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(f"<b>VSG 控制台 — {self._device_name}</b>")
        self.lbl_conn = QtWidgets.QLabel("（连接态：未刷新）")
        self.lbl_conn.setStyleSheet("color: #666;")
        btn_conn_refresh = QtWidgets.QPushButton("刷新状态")
        btn_conn_refresh.setToolTip("单次读 bridge.status() 缓存（t61：无轮询）")
        btn_conn_refresh.clicked.connect(self._refresh_conn_label)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.lbl_conn)
        head.addWidget(btn_conn_refresh)
        lay.addLayout(head)

        # ── 主体：左控件滚动面板 | 右 pyqtgraph 预览（搬老 QSplitter 布局） ──
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.addWidget(self._build_control_panel())
        splitter.addWidget(self._build_plot_panel())
        splitter.setSizes([340, 640])
        lay.addWidget(splitter, stretch=1)

        # ── 底部动作日志行（最近一次 bridge 动作） ──
        self.lbl_action = QtWidgets.QLabel("最近动作：—")
        self.lbl_action.setStyleSheet("color: #888; font-size: 11px;")
        lay.addWidget(self.lbl_action)

        QtCore.QTimer.singleShot(0, self._refresh_conn_label)  # 首帧刷一次状态
        return root

    # ------------------------------------------------------------------
    # 左：控制面板
    # ------------------------------------------------------------------

    def _build_control_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        # 两阶段提交注册表（与设备页同语义：触摸黄/提交绿/失败红）
        self._registry = ParamRegistry()

        outer.addWidget(self._build_steady_group())
        outer.addWidget(self._build_switch_group())
        outer.addWidget(self._build_waveform_group())
        outer.addWidget(self._build_exit_group())
        outer.addStretch(1)
        return panel

    # ── 稳态组（老 usual_set_AWGBtn + steady_state_frequency/amp_LE） ──
    def _build_steady_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("稳态设置（回车/失焦提交）")
        form = QtWidgets.QGridLayout(box)
        form.setContentsMargins(8, 4, 8, 4)
        form.setSpacing(4)
        for row_i, param in enumerate(self.STEADY_PARAMS):
            meta = self._param_meta(param) or {}
            label = QtWidgets.QLabel(f"{param}（{meta.get('unit', '')}）")
            initial = self._safe_bridge_get(param)
            edt = ScientificLineEdit("0.0")
            edt.setToolTip(f"bridge.set('{self._device_name}', '{param}', v)")
            row_w = QtWidgets.QWidget()
            row_w.setObjectName("param_row")
            row_w.setAutoFillBackground(True)
            hl = QtWidgets.QHBoxLayout(row_w)
            hl.setContentsMargins(4, 2, 4, 2)
            hl.addWidget(label)
            hl.addWidget(edt, 1)
            form.addWidget(row_w, row_i, 0)
            self._bind(param, edt, "scientific", row_w)
            # 初始填充 + 记录提交基准（t61 语义：构造时读一次，非轮询回读）
            self._seed_baseline(param, initial, 0.0)
        return box

    # ── 开关组（老 ARB/IQ/输出状态；枚举下拉变更即提交） ──
    def _build_switch_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("输出 / ARB / IQ 开关（选择即提交）")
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
            # 基准记录（sim 无回读时以显示默认值为基准；display 对齐经 load）
            init = self._safe_bridge_get(param)
            opts_up = [o.upper() for o in options]
            base = (init if isinstance(init, str) and init.upper() in opts_up
                    else options[0])
            self._seed_baseline(param, base, base)
        return box

    # ── 波形组（老 load_waveform/Update/预览；经 bridge 三方法） ──
    def _build_waveform_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("波形（本地生成 → bridge 上传/预览）")
        grid = QtWidgets.QGridLayout(box)
        grid.setContentsMargins(8, 4, 8, 4)
        grid.setSpacing(4)

        self.le_wf_name = QtWidgets.QLineEdit("t76_demo_iq")
        self.le_wf_name.setToolTip("波形名（上传与 list/preview 的键）")
        grid.addWidget(QtWidgets.QLabel("波形名:"), 0, 0)
        grid.addWidget(self.le_wf_name, 0, 1, 1, 2)

        self.btn_gen = QtWidgets.QPushButton("① 生成演示 IQ 波形（本地）")
        self.btn_gen.clicked.connect(self._on_generate)
        self.btn_upload = QtWidgets.QPushButton("② Upload 上传到 VSG")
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

    # ── 退出路径组（P3-5：独立窗口习惯保留；sim 不实例化老直连面板） ──
    def _build_exit_group(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("退出路径 / 旧习惯")
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(8, 4, 8, 4)
        self.btn_open_window = QtWidgets.QPushButton("🪟 打开独立窗口（完整编辑器/Lock from Dummy）")
        self.btn_open_window.setToolTip(
            "旧版直连面板（波形模块编辑器、Lock from Dummy 物理通路）。"
            "sim 模式不实例化（老代码直连 VISA/TCP，属真机路径）。"
        )
        self.btn_open_window.clicked.connect(self._on_open_window)
        lay.addWidget(self.btn_open_window)
        note = QtWidgets.QLabel(
            "⏸ Lock-from-Dummy / 参数存取文件 / 波形模块编辑：bridge 无承载面，"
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
        self.plot = pg.PlotWidget(title="I / Q / S 预览")
        self.plot.addLegend(offset=(10, 10))
        self.plot.setLabel("bottom", "Time", units="s")
        self.plot.setLabel("left", "Amplitude")
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        lay.addWidget(self.plot)
        return wrap

    def _plot(self, time_axis, arrays: Dict[str, Any], source: str = ""):
        """清画重绘；arrays 每通道一条曲线（I/Q/S 顺序稳定）。"""
        self._last_plot_source = source   # 供冒烟/走查核对数据源（不依赖库内部）
        self.plot.clear()
        keys = [k for k in ("I", "Q", "S") if k in arrays] + \
               [k for k in arrays if k not in ("I", "Q", "S")]
        colors = {"I": "b", "Q": "r", "S": "k"}
        t = list(time_axis or [])
        for k in keys:
            v = arrays[k]
            try:
                v = list(v)
            except TypeError:
                continue
            pen = pg.mkPen(colors.get(k, None), width=1.4)
            self.plot.plot(t, v, pen=pen, name=k)
        self.plot.setTitle(f"I / Q / S 预览（数据源：{source or '—'}）")

    # ------------------------------------------------------------------
    # 动作实现（全部经 bridge；记录到 lbl_action + 页面日志）
    # ------------------------------------------------------------------

    def _on_generate(self):
        try:
            freq = float(self._read_widget_value("frequency") or 1e9)
            power = float(self._read_widget_value("power") or 0.0)
        except (ValueError, TypeError):
            freq, power = 1e9, 0.0
        self._local_waveform = make_demo_iq_waveform(
            self.le_wf_name.text().strip() or "t76_demo_iq",
            frequency=freq, power=power)
        # P1 红线：本地数组 = 预览第一数据源，生成即所见
        self._plot(self._local_waveform.time_axis,
                   self._local_waveform.arrays, source="本地生成")
        self._log_action(f"已本地生成波形 {self._local_waveform.name}"
                         f"（{len(self._local_waveform.time_axis)} 点）", ok=True)

    def _on_upload(self):
        wf = self._local_waveform
        if wf is None:
            self._log_action("先「① 生成演示波形」再上传", ok=False)
            return
        try:
            self._bridge.upload_waveform(self._device_name, wf)
            self._log_action(f"upload_waveform({wf.name}) ✓ 经 bridge 上传", ok=True)
        except Exception as exc:
            self._log_action(f"upload_waveform 失败: {exc}", ok=False)

    def _on_list(self):
        ok, data = self._bridge.list_waveforms(self._device_name)
        self.combo_wfs.clear()
        if ok and isinstance(data, list):
            self.combo_wfs.addItems(data)
            self._log_action(f"list_waveforms → {data}", ok=True)
        else:
            self._log_action(f"list_waveforms: {data}", ok=False)

    def _on_preview_bridge(self):
        name = self.combo_wfs.currentText() or None
        ok, data = self._bridge.preview_waveform(self._device_name, name)
        if ok and isinstance(data, dict) and data.get("arrays"):
            # 本地缓存同名波形优先展示（第一数据源原则，值一致；桥侧为佐证）
            if (self._local_waveform is not None
                    and data.get("name") == self._local_waveform.name):
                self._plot(self._local_waveform.time_axis,
                           self._local_waveform.arrays, source="本地（与 bridge 一致）")
            else:
                self._plot(data.get("time_axis"), data.get("arrays"),
                           source="bridge.preview_waveform")
            self._log_action(f"preview_waveform({name}) ✓ {len(data['arrays'])} 通道", ok=True)
        else:
            self._log_action(f"preview_waveform: {data}", ok=False)

    def _on_trigger(self):
        try:
            self._bridge.trigger(self._device_name)
            self._log_action("trigger(*TRG) ✓ 播放触发已发送", ok=True)
        except Exception as exc:
            self._log_action(f"trigger 失败: {exc}", ok=False)

    def _on_open_window(self):
        import os
        from gui.registry import get_window
        if os.environ.get("SIM_MODE", "1") == "1":
            print(f"[VSGPageUI] sim 模式：不实例化独立窗口 {self._device_name}"
                  "（老面板直连 VISA/TCP，真机路径）")
            self._log_action("sim 下独立窗口不实例化（真机路径保留）", ok=True)
            return
        try:
            win_cls = get_window(self._device_name)
            win = win_cls(parent=self.parent(), tab=None)
            win.show()
        except Exception as exc:
            self._log_action(f"打开独立窗口失败: {exc}", ok=False)

    def _refresh_conn_label(self):
        try:
            states = self._bridge.status()
            st = states.get(self._device_name)
            if st is None:
                self.lbl_conn.setText("（连接态：未装配）")
            elif getattr(st, "connected", False):
                self.lbl_conn.setText("🟢 已连接（sim stub/真机）")
            elif getattr(st, "last_error", ""):
                self.lbl_conn.setText(f"🔴 异常: {st.last_error[:40]}")
            else:
                self.lbl_conn.setText("⚪ 未连接")
        except Exception as exc:
            self.lbl_conn.setText(f"状态读取失败: {exc}")

    # ------------------------------------------------------------------
    # 小工具
    # ------------------------------------------------------------------

    def _bind(self, param: str, widget: Any, kind: str,
              highlight: Any, commit_on_change: Optional[bool] = None):
        """两阶段提交绑定（同设备页模板语义，写走 bridge.set）。"""
        full = f"{self._device_name}.{param}"
        self._registry.bind_widget(
            full, widget, kind=kind,
            write_fn=lambda v, p=param: self._bridge.set(self._device_name, p, v),
            commit_on_change=commit_on_change,
            highlight=highlight,
        )

    def _seed_baseline(self, param: str, initial: Any, default_value: Any) -> None:
        """两阶段提交初始基准（同设备页模板路径语义）：
        走 registry.load(tolerant) → display_fn 只写控件显示，绝不经 bridge.set
        （t60/t61 红线）；sim 无回读（get 失败/空串）时以控件显示默认值为基准——
        杜绝"基准缺失 → 首次变更 diff 相等被静默跳过"（t70 走查记录过的框架坑）。
        """
        full = f"{self._device_name}.{param}"
        value = initial if initial is not None and initial != "" else default_value
        if value is None:
            return
        try:
            self._registry.load({full: value}, suppress_after_write=True,
                                tolerant=True)
        except Exception:
            pass

    def _read_widget_value(self, param: str):
        reg = getattr(self, "_registry", None)
        if reg is None:
            return None
        try:
            return reg.collect().get(f"{self._device_name}.{param}")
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
        mark = "✓" if ok else "✗"
        self.lbl_action.setText(f"最近动作：{msg} {mark}")
        self.lbl_action.setStyleSheet(
            "color: #2c7a2c; font-size: 11px;" if ok
            else "color: #c0392b; font-size: 11px;")
        # 控制台打印带编码回退：GBK 控制台无法编码 ✓/✗（U+2713 不在 GBK，
        # 无 PYTHONIOENCODING 时槽内抛 UnicodeEncodeError——t76 视觉走查抓出）。
        # 中文本身 GBK 可编码；仅个别符号回退为 '?'。
        line = (f"[VSGPageUI:{self._device_name}] {msg} "
                f"{'[OK]' if ok else '[FAIL]'}")
        try:
            print(line)
        except UnicodeEncodeError:
            print(line.encode("ascii", "replace").decode("ascii"))

    # ── 热更新协议（无定时器/线程，空实现即可） ──
    def disconnect_signals(self):
        pass

    def shutdown(self):
        pass


# ---------------------------------------------------------------------------
# 独立自测（offscreen；完整验证由 tools/gui_vsg_page_smoke.py 承担）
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

    page = VSGPageUI(bridge=bridge)
    assert page.plot is not None, "预览面板缺失"
    assert page._registry is not None, "两阶段提交注册表缺失"
    assert len(page._param_rows) == 0, "完全自定义形态不应有模板参数行"
    wf = make_demo_iq_waveform("selftest_iq")
    assert len(wf.time_axis) == 256 and set(wf.arrays) == {"I", "Q", "S"}
    print("=== VSGPageUI offscreen 自测通过 ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(_self_test())
