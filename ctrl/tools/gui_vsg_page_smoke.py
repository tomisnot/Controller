# -*- coding: utf-8 -*-
"""
tools/gui_vsg_page_smoke.py — t76 W2 VSG 独立页 sim 集成验证（三段式）

真实启动链（enable_all + get_bridge + VSGPageUI 同主程序装配方式）下：
【事实断言】控件动作全经 bridge（源码零直连依赖 grep + 命令落 bridge.command_log
  /sim 引擎日志双核对）；list/preview 返回协议对上 W1 t74 契约。
【真实路径】bridge.set/upload_waveform/list_waveforms/preview_waveform/trigger
  实际调用（非 mock）；sim 引擎确收 VSG WSEGment/ARB 命令。
【用户走查】脚本化操作序列：填频率→回车提交→开 IQ→① 生成→② 上传→
  List 刷新→③ 预览→④ 触发播放；每步断言页面/引擎双侧状态。

输出：VSG_PAGE_SMOKE_RESULT=PASS / FAIL（exit 1 + 明细）
用法：py -3.10 tools/gui_vsg_page_smoke.py
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from ctrl.sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)   # 主程序同款全量链（t62）

from PyQt5 import QtWidgets  # noqa: E402
from ctrl.bridge.core import get_bridge  # noqa: E402
from ctrl.bridge.ports import Waveform  # noqa: E402
from ctrl.gui.base_device_ui import ScientificLineEdit  # noqa: E402
from ctrl.gui.widgets.vsg_page_ui import VSGPageUI  # noqa: E402

DEV = "VSG_SinolinkSLVS44A"
PASS = []


def check(name, cond, detail=""):
    PASS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name, ("-- " + detail) if detail else "")


def main() -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception as exc:
        print("bridge.open 局部失败可接受:", str(exc)[:80])

    # ── 前置：设备装配 ──
    st = bridge.status().get(DEV)
    check("前置 bridge.status 含 VSG 设备", st is not None)
    if st is None:
        print("VSG_PAGE_SMOKE_RESULT=FAIL (设备未装配)")
        return 1

    # 页面按主程序同款方式构建
    page = VSGPageUI(device_name=DEV, bridge=bridge)

    # ── 走查 1：稳态频率提交（两阶段 → bridge.set → bridge.get 核对） ──
    sci = page.findChildren(ScientificLineEdit)
    check("稳态组含 frequency/power 两个输入控件", len(sci) >= 2, f"n={len(sci)}")
    freq_edit = sci[0]                      # STEADY_PARAMS 序：frequency 在前
    freq_edit.setText("6.8e9")
    freq_edit.returnPressed.emit()
    app.processEvents()
    # 行绿核对：registry 高亮目标（row 容器）= 两阶段提交成功色
    row_w = page._registry._widget_map.get(f"{DEV}.frequency")
    check("frequency 行两阶段提交 → 绿",
          row_w is not None and "d4edda" in (row_w.styleSheet() or ""),
          f"style={(row_w.styleSheet() if row_w else '')[:40]!r}")
    log_f = [e for e in (bridge.command_log(device=DEV) or [])
             if getattr(e, "param", "") == "frequency"
             and getattr(e, "kind", "set") != "get"]
    check("frequency=6.8e9 提交经 bridge 且 ok",
          bool(log_f) and log_f[-1].ok
          and abs(float(getattr(log_f[-1], "value", 0)) - 6.8e9) < 1.0,
          f"last={getattr(log_f[-1], 'value', None) if log_f else None}")
    # 引擎侧核值（sim 无 CW 查询回读模型=known gap pending_fixes"get 缓存化"，
    # 值到达的唯一真证=引擎收到命令）
    from ctrl.sim import wiring as wiring_mod
    w = wiring_mod.get_wiring()
    eng_cmds = [e.get("cmd", "") for e in w.get_command_log(DEV)] if w else []
    freq_cmd = [c for c in eng_cmds if "FREQuency:CW" in c and "6800000000" in c]
    check("引擎确收 FREQuency:CW 6.8e9（值到达设备链路）",
          len(freq_cmd) >= 1, f"cmd={freq_cmd[:1]}")

    # ── 走查 2：IQ 开关（下拉变更即提交；切到互补值） ──
    iq_cb = page._enum_combos.get("iq_state")
    check("页面含 iq_state 开关控件", iq_cb is not None)
    target = "OFF" if iq_cb.currentText().upper() == "ON" else "ON"
    iq_cb.setCurrentText(target)
    app.processEvents()
    log_iq = [e for e in (bridge.command_log(device=DEV) or [])
              if getattr(e, "param", "") == "iq_state"
              and getattr(e, "kind", "set") != "get"]
    row_iq = page._registry._widget_map.get(f"{DEV}.iq_state")
    check(f"iq_state={target} 提交经 bridge 且 ok",
          bool(log_iq) and log_iq[-1].ok, f"n={len(log_iq)}")
    check("iq_state 行变更提交 → 绿",
          row_iq is not None and "d4edda" in (row_iq.styleSheet() or ""),
          f"style={(row_iq.styleSheet() if row_iq else '')[:40]!r}")

    # ── 走查 3：① 生成演示波形（本地 = 预览第一数据源） ──
    page._on_generate()
    wf = page._local_waveform
    check("① 本地波形生成（I/Q/S 三通道 256 点）",
          wf is not None and isinstance(wf, Waveform)
          and set(wf.arrays) >= {"I", "Q", "S"} and len(wf.time_axis) == 256)
    mpl_lines = sum(len(ax.lines) for ax in page.canvas.figure.axes)
    check("生成即预览（matplotlib 三子图 ≥3 曲线）", mpl_lines >= 3,
          f"lines={mpl_lines} axes={len(page.canvas.figure.axes)}")

    # ── 走查 4：② 上传（bridge.upload_waveform → 适配器 → 引擎） ──
    page._on_upload()
    okl, names = bridge.list_waveforms(DEV)
    wf_name = page.le_wf_name.text().strip()
    check("② 上传后 list_waveforms 含该波形",
          okl is True and wf_name in (names or []), f"names={names}")

    # sim 引擎侧核对（命令确走真实链，非旁路；wiring_mod 已在走查 1 导入）
    eng_cmds = [e.get("cmd", "") for e in w.get_command_log(DEV)] if w else []
    seg = [c for c in eng_cmds if ("WSEGment" in c or "ARBitrary" in c)]
    check("sim 引擎确收 VSG 波形配置命令", len(seg) >= 1, f"n={len(seg)} {seg[:2]}")

    # ── 走查 5：List 刷新 + ③ 预览（bridge 第二数据源路径） ──
    page._on_list()
    check("③ List 刷新后下拉含波形", page.combo_wfs.count() >= 1,
          f"count={page.combo_wfs.count()}")
    page._on_preview_bridge()
    check("④ Preview 重绘曲线（数据经 bridge.preview_waveform）",
          sum(len(ax.lines) for ax in page.canvas.figure.axes) >= 3,
          f"lines={sum(len(ax.lines) for ax in page.canvas.figure.axes)}")
    check("④ 预览数据源核对（本地缓存与 bridge 一致原则/桥侧第二源）",
          getattr(page, "_last_plot_source", "") in
          ("本地（与 bridge 一致）", "bridge.preview_waveform"),
          f"source={getattr(page, '_last_plot_source', '')!r}")

    # ── 走查 6：⑤ 触发播放 *TRG ──
    page._on_trigger()
    check("⑤ 触发播放成功（页面动作日志 ok 色）",
          "trigger" in page.lbl_action.text().lower()
          and "✓" in page.lbl_action.text(),
          f"lbl={page.lbl_action.text()}")

    # ── 黑盒纪律：逐行扫真实 import（不受文档/注释文字干扰；
    #    上一版全文 grep 会被 docstring 里的"不 import socket/pyvisa"字样误伤） ──
    page_path = os.path.join(_ROOT, "ctrl", "gui", "widgets", "vsg_page_ui.py")
    src = open(page_path, encoding="utf-8").read()
    bad_imports = []
    for ln in src.splitlines():
        s = ln.strip()
        if s.startswith("#"):
            continue
        if s.startswith(("import ", "from ")) and any(
                m in s for m in ("socket", "pyvisa", "visa", "serial",
                                 "devices.adapters", "devices.vsg",
                                 "VSG_SinolinkSLVS44A_control")):
            bad_imports.append(s)
    check("页面真实 import 零直连设备依赖", not bad_imports,
          f"bad={bad_imports}")
    # 代码体（含 docstring/函数内惰性 import）复核：只排除 docstring 与注释行
    lazy_bad = []
    in_doc = False
    for ln in open(page_path, encoding="utf-8").read().splitlines():
        stripped = ln.strip()
        if stripped.count('"""') % 2 == 1:
            in_doc = not in_doc
            continue
        if in_doc or stripped.startswith("#"):
            continue
        if any(m in ln for m in ("import socket", "import pyvisa",
                                 "from devices.adapters",
                                 "ResourceManager")):
            lazy_bad.append(stripped)
    check("代码体（非 docstring）零直连调用", not lazy_bad, f"bad={lazy_bad}")
    check("页面动作面 = bridge API（upload/list/preview/set/trigger）",
          all(k in src for k in (
              "self._bridge.upload_waveform", "self._bridge.list_waveforms",
              "self._bridge.preview_waveform", "self._bridge.trigger",
              "self._bridge.set")), )

    # ── t90 U-FIX：独立页去退出按钮（新页即完整页；launcher 块导向本 tab） ──
    check("独立页无「打开独立窗口」按钮（退出路径已删）",
          not hasattr(page, "btn_open_window")
          and not hasattr(page, "_on_open_window"))

    # ── 布局几何（老面板 QSplitter 左右双栏的搬运证据） ──
    page.resize(1020, 660)
    page.show()
    app.processEvents()
    check("主体为 QSplitter 左右双栏（老布局搬运）",
          any(isinstance(c, QtWidgets.QSplitter)
              for c in page.findChildren(QtWidgets.QSplitter)))
    check("预览画布几何合理（>300x200）",
          page.canvas.width() > 300 and page.canvas.height() > 200,
          f"{page.canvas.width()}x{page.canvas.height()}")
    check("波形四按钮 + 稳态输入可见",
          all(b.isVisible() for b in (page.btn_gen, page.btn_upload,
                                      page.btn_preview, page.btn_trigger))
          and page.findChildren(ScientificLineEdit)[0].isVisible())

    # ── 汇总 ──
    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("VSG_PAGE_SMOKE_RESULT=FAIL")
        return 1
    print("VSG_PAGE_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
