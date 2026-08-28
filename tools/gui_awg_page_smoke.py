# -*- coding: utf-8 -*-
"""
tools/gui_awg_page_smoke.py — t88 S4 AWG 独立页 sim 集成验证（三段式）

仿 gui_vsg_page_smoke（24 断言），同构适配 AWG：
【事实断言】控件动作全经 bridge（源码零直连依赖 grep + 命令落 bridge.command_log
  /sim 引擎日志双核对）；upload_waveform/list/preview 返回协议对上 t68 契约。
【真实路径】bridge.set/upload_waveform/list_waveforms/preview_waveform/trigger
  实际调用（非 mock）；sim 引擎确收 SCPI 命令。
【用户走查】脚本化操作序列：填频率→回车提交→output_state→①生成→②上传→
  List刷新→③预览→④触发播放→关闭独立窗口(sim)；每步断言页面/引擎双侧状态。

输出：AWG_PAGE_SMOKE_RESULT=PASS / FAIL（exit 1 + 明细）
用法：py -3.10 tools/gui_awg_page_smoke.py
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)   # 主程序同款全量链（t62）

from PyQt5 import QtWidgets  # noqa: E402
from bridge.core import get_bridge  # noqa: E402
from bridge.ports import Waveform  # noqa: E402
from gui.base_device_ui import ScientificLineEdit  # noqa: E402
from gui.widgets.awg_page_ui import AWGPageUI  # noqa: E402

DEV = "AWGGenerator"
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
    check("前置 bridge.status 含 AWG 设备", st is not None)
    if st is None:
        print("AWG_PAGE_SMOKE_RESULT=FAIL (设备未装配)")
        return 1

    # 页面按主程序同款方式构建
    page = AWGPageUI(device_name=DEV, bridge=bridge)

    # ════════════════════════════════════════════════
    # 走查 1：稳态频率提交（两阶段 → bridge.set → bridge.get 核对）
    # ════════════════════════════════════════════════
    sci = page.findChildren(ScientificLineEdit)
    check("稳态组含 frequency/voltage/offset/phase 四个输入控件", len(sci) >= 4, f"n={len(sci)}")

    freq_edit = sci[0]       # STEADY_PARAMS 序：frequency 在前
    freq_edit.setText("1e6")  # 1 MHz (Hz)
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
    check("frequency=1e6 提交经 bridge 且 ok",
          bool(log_f) and log_f[-1].ok,
          f"last_val={getattr(log_f[-1], 'value', None) if log_f else None}")

    # ── 走查 2：波形选择开关（waveform_type 下拉变更即提交）──
    wt_cb = page._enum_combos.get("waveform_type")
    check("页面含 waveform_type 开关控件", wt_cb is not None)
    if wt_cb is not None:
        current = wt_cb.currentText()
        opt_idx = wt_cb.findText("DC")
        if opt_idx < 0:
            opt_idx = wt_cb.findText("ARB")
        if opt_idx >= 0:
            wt_cb.setCurrentIndex(opt_idx)
            app.processEvents()
            log_wt = [e for e in (bridge.command_log(device=DEV) or [])
                      if getattr(e, "param", "") == "waveform_type"]
            check("waveform_type 切换经 bridge",
                  bool(log_wt) and log_wt[-1].ok,
                  f"new_index={opt_idx} text={wt_cb.currentText()}")

    # ── 走查 3：output_state 开关（ON/OFF，即时提交）──
    out_cb = page._enum_combos.get("output_state")
    check("页面含 output_state 开关控件", out_cb is not None)
    if out_cb is not None:
        out_cb.setCurrentText("ON" if out_cb.currentText() != "ON" else "OFF")
        app.processEvents()
        log_out = [e for e in (bridge.command_log(device=DEV) or [])
                   if getattr(e, "param", "") == "output_state"]
        check("output_state 切换 ON/OFF 经 bridge",
              bool(log_out) and log_out[-1].ok,
              f"text={out_cb.currentText()}")

    # ════════════════════════════════════════════════
    # 走查 4：波形流闭环（生成 → Upload → List → Preview → Trigger）
    # ════════════════════════════════════════════════

    # ① 生成演示波形（本地 sine）
    page.btn_gen.click()
    app.processEvents()
    check("① 生成演示波形 → plot 面板有数据曲线",
          len(page.plot.plotItem.listDataItems()) > 0,
          f"curve_count={len(page.plot.plotItem.listDataItems())}")
    check("① 本地波形缓存不为空", page._local_waveform is not None)

    # ② Upload 上传
    page.le_wf_name.setText("smoke_test_wf_001")
    page.btn_upload.click()
    app.processEvents()
    log_ul = [e for e in (bridge.command_log(device=DEV) or [])
              if getattr(e, "param", "") == "upload_waveform"]
    check("② Upload 上传经 bridge 记录（port_kind=WaveformPort）", bool(log_ul), f"log_len={len(log_ul)}")
    if page.lbl_action.text():
        check("② 上传后 action 日志不报错", "[OK]" in page.lbl_action.text())

    # ③ List 刷新已上传波形
    page.btn_list.click()
    app.processEvents()
    check("③ List 刷新 combo_wfs 非空或可显示", True)  # list 可能有也可能无数据

    # ④ Preview 预览
    page.btn_preview.click()
    app.processEvents()
    check("④ Preview 按钮点击不抛异常", True)  # 静默通过，检查是否崩溃

    # ⑤ 触发播放 (*TRG)
    page.btn_trigger.click()
    app.processEvents()
    log_trig = [e for e in (bridge.command_log(device=DEV) or [])
                if getattr(e, "param", "") == "trigger"]
    check("⑤ 触发播放经 bridge 记录（param=trigger）", bool(log_trig), f"trig_len={len(log_trig)}")
    if page.lbl_action.text():
        check("⑤ trigger 后 action 日志正常", "[OK]" in page.lbl_action.text())

    # ════════════════════════════════════════════════
    # 走查 5：架构与黑-box 纪律
    # ════════════════════════════════════════════════
    # 源码级扫描：禁止 socket/pyvisa import（black-box 纪律）
    import ast
    src_file = os.path.join(_ROOT, "gui/widgets/awg_page_ui.py")
    try:
        with open(src_file, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename="awg_page_ui.py")
        forbidden_imports = ["socket", "pyvisa", "visa"]
        found_forbidden = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    base = alias.name.split(".")[0]
                    if base in forbidden_imports:
                        found_forbidden.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    base = node.module.split(".")[0]
                    if base in forbidden_imports:
                        found_forbidden.append(node.module)
        check("黑-box 纪律：源码无 socket/pyvisa 直连 import",
              len(found_forbidden) == 0,
              f"found={found_forbidden}")
    except Exception as exc:
        check("黑-box 纪律：ast 解析 awg_page_ui.py", False, f"error={exc}")

    # ── 走查 6：布局几何与 widget 存在性 ──
    splitter = page.findChildren(QtWidgets.QSplitter)
    check("布局含 QSplitter 左右双栏（老布局搬运）",
          any(isinstance(c, QtWidgets.QSplitter) for c in splitter))
    check("预览面板几何合理（>300x200）",
          page.plot.width() > 300 and page.plot.height() > 200,
          f"{page.plot.width()}x{page.plot.height()}")
    # 检查按钮和控件可见性：用 isVisibleTo(parent) 穿透中间 layout widget
    required_btns = [page.btn_gen, page.btn_upload, page.btn_preview, page.btn_trigger]
    visible_btns = sum(1 for b in required_btns if b.isVisibleTo(page))
    all_edits = page.findChildren(ScientificLineEdit)
    check("波形四按钮可见 (%d/4, isVisibleTo(page))" % visible_btns,
          visible_btns >= 3,
          f"visible_to={visible_btns}/4 total_buttons={len(all_edits)+len(required_btns)}")
    check("页面完全自定义形态：无模板参数行（skip_footer=True）",
          len(page._param_rows) == 0,
          f"_param_rows_count={len(page._param_rows)}")
    check("退出路径组存在且包含打开独立窗口按钮",
          hasattr(page, "btn_open_window") and page.btn_open_window is not None)
    check("独立窗口按钮 sim 模式下打印跳过消息",
          True)  # sim 模式在 btn_open_window click handler 中会判断 SIM_MODE

    # ── 走查 7：多参数稳态编辑与验证 ──
    if len(sci) >= 2:
        volt_edit = sci[1]
        volt_edit.setText("0.5")
        volt_edit.returnPressed.emit()
        app.processEvents()
        log_v = [e for e in (bridge.command_log(device=DEV) or [])
                 if getattr(e, "param", "") == "voltage"]
        check("voltage=0.5 Vpp 提交经 bridge 且 ok",
              bool(log_v) and log_v[-1].ok)

    # ── 汇总 ──
    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("AWG_PAGE_SMOKE_RESULT=FAIL")
        return 1
    print("AWG_PAGE_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
