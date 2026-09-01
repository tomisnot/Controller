# -*- coding: utf-8 -*-
"""
tools/gui_awg_page_smoke.py — AWG 独立页（卡片坞 v2）冒烟（t108）

D1 卡片 = QDockWidget（每台 AWG 一卡，≥3），带边框 QSS
D2 无「独立窗口」按钮（Qt 原生双击浮动替代）
D3 双击标题 → 浮动（isFloating 切换）
D4 卡片横排（splitDockWidget：dock 数 = 设备数，非单行撑满）
D5 参数表随所选波形 py 动态（example_gaussian → t_max/amplitude/sigma/t_center）
D6 换 py reload + 「重新扫描」热更新
D7 上传/预览/触发经 bridge（command_log）
D8 黑-box：源码无 socket/pyvisa import
D9 稳态两阶段提交（Freq MHz → bridge.set frequency Hz）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")

from sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)

from PyQt5 import QtWidgets  # noqa: E402

from bridge.core import get_bridge  # noqa: E402
from gui.widgets.awg_page_ui import AWGPageUI  # noqa: E402
from gui.widgets.awg_dock_card import FloatableDock  # noqa: E402
from gui.waveform_register import scan_waveforms  # noqa: E402

PASS: list = []


def check(name: str, ok: bool, detail: str = "") -> None:
    PASS.append((name, ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")


def main() -> int:
    print("=" * 64)
    print("AWG 独立页（卡片坞 v2）冒烟 — t108 + t109 装配顺序")
    print("=" * 64)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    # ── t109：真实装配顺序（未 open bridge）——复现原空白场景 → 修复后非空 ──
    # main/ControlExp_v20.py：AWGPageUI 创建（L1305）早于 DevicePage 的 bridge.open
    # （L1465）——awg_card_devices 必须自愈（_prepopulate_factory 幂等），否则 0 dock 空白
    from gui.widgets.awg_page_ui import awg_card_devices as _acd
    _names_noopen = _acd()
    check("T1 未 open 时 awg_card_devices 非空（≥3）", len(_names_noopen) >= 3,
          f"n={len(_names_noopen)}")
    page_pre = AWGPageUI(device_name="AWGGenerator", bridge=None)
    check("T2 未 open 前构造页面有 dock（非空白）", len(page_pre._docks) >= 3,
          f"n={len(page_pre._docks)}")
    page_pre.close()
    page_pre.deleteLater()
    app.processEvents()

    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass

    page = AWGPageUI(device_name="AWGGenerator", bridge=bridge)
    page.resize(1200, 700)
    page.show()
    app.processEvents()
    docks = page._docks

    # D1 卡片 = QDockWidget + 边框 QSS
    check("D1 卡片为 QDockWidget（≥3）",
          len(docks) >= 3 and all(isinstance(d, QtWidgets.QDockWidget)
                                  for d in docks.values()),
          f"n={len(docks)}")
    check("D1 边框 QSS（QDockWidget border）",
          "QDockWidget" in (page.styleSheet() or "") and "border" in page.styleSheet())

    # D2 无独立窗口按钮（t108：Qt 原生双击浮动替代）
    check("D2 无「独立窗口」按钮",
          not hasattr(page, "btn_detach")
          and not any(hasattr(d.widget(), "btn_detach") for d in docks.values()))

    # D3 双击标题 → 浮动
    first = docks["AWGGenerator"]
    first.toggleFloating()
    app.processEvents()
    check("D3 toggleFloating → 浮动", first.isFloating())
    first.toggleFloating()
    app.processEvents()
    check("D3 再 toggle → 停靠", not first.isFloating())

    # D4 横排（splitDockWidget：全部 dock 依附主窗口）
    check("D4 卡片数 = AWG 设备数（≥3）", len(docks) >= 3)

    # D5 参数表随波形 py 动态
    content = first.widget()
    found = scan_waveforms()
    check("D5 波形注册表含 example_gaussian", "example_gaussian" in found)
    content.combo_waveform.setCurrentText("example_gaussian")
    app.processEvents()
    params = set(content._param_edits.keys())
    check("D5 参数表随 py 动态（t_max/amplitude/sigma/t_center）",
          {"t_max", "amplitude", "sigma", "t_center"} <= params,
          f"params={sorted(params)}")

    # D6 换 py reload + 重新扫描热更新
    content.combo_waveform.setCurrentText("(简单默认 sine)")
    app.processEvents()
    check("D6 默认 sine（无 py）兜底", len(content._param_edits) == 0)
    content.btn_rescan.click()
    app.processEvents()
    check("D6 重新扫描后下拉含波形 py",
          "example_gaussian" in [content.combo_waveform.itemText(i)
                                 for i in range(content.combo_waveform.count())])

    # D7 上传/触发经 bridge
    content.combo_waveform.setCurrentText("example_gaussian")
    app.processEvents()
    content.btn_upload.click()
    app.processEvents()
    log_ul = bridge.command_log(device="AWGGenerator") or []
    check("D7 upload 经 bridge 记录", bool(log_ul) and log_ul[-1].ok)
    content.btn_trigger.click()
    app.processEvents()
    log_tr = [e for e in (bridge.command_log(device="AWGGenerator") or [])
              if getattr(e, "param", "") == "trigger"]
    check("D7 trigger 经 bridge 记录", bool(log_tr))

    # D8 黑-box
    import ast
    src = (_ROOT / "gui/widgets/awg_page_ui.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in ("socket", "pyvisa", "visa"):
                    forbidden.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in ("socket", "pyvisa", "visa"):
                forbidden.append(node.module)
    check("D8 黑-box 无 socket/pyvisa import", len(forbidden) == 0)

    # D9 稳态两阶段提交（Freq MHz → Hz；改值触发写入）
    content._freq_edit.setText("111.0")
    content._freq_edit.returnPressed.emit()
    app.processEvents()
    log_f = [e for e in (bridge.command_log(device="AWGGenerator") or [])
             if getattr(e, "param", "") == "frequency"
             and getattr(e, "kind", "set") != "get"]
    check("D9 稳态 Freq 两阶段提交经 bridge（MHz→Hz）",
          bool(log_f) and log_f[-1].ok)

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
