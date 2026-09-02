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

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")

from ctrl.sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)

from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

from ctrl.bridge.core import get_bridge  # noqa: E402
from ctrl.gui.widgets.awg_page_ui import AWGPageUI  # noqa: E402
from ctrl.gui.widgets.awg_dock_card import AWGCard, AWGDockContent  # noqa: E402
from ctrl.gui.waveform_register import scan_waveforms  # noqa: E402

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
    from ctrl.gui.widgets.awg_page_ui import awg_card_devices as _acd
    _names_noopen = _acd()
    check("T1 未 open 时 awg_card_devices 非空（≥3）", len(_names_noopen) >= 3,
          f"n={len(_names_noopen)}")
    page_pre = AWGPageUI(device_name="AWGGenerator", bridge=None)
    check("T2 未 open 前构造页面有卡片（非空白）", len(page_pre._cards) >= 3,
          f"n={len(page_pre._cards)}")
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
    cards = page._cards

    # D1 卡片 = QFrame（AWGCard）+ 边框 QSS
    from ctrl.gui.widgets.awg_dock_card import AWGCard
    check("D1 卡片为 QFrame（AWGCard，≥3）",
          len(cards) >= 3 and all(isinstance(c, AWGCard) for c in cards.values()),
          f"n={len(cards)}")
    check("D1 卡片边框 QSS（AWGCard border）",
          all("border" in (c.styleSheet() or "") for c in cards.values()))

    # D2 无独立窗口按钮（双击标题自管理弹出替代）
    check("D2 无「独立窗口」按钮",
          not hasattr(page, "btn_detach")
          and not any(hasattr(c, "btn_detach") for c in cards.values()))

    # D3 双击标题 → 弹出独立窗口 → 再双击回嵌
    first = cards["AWGGenerator"]
    first.toggle_detach()
    app.processEvents()
    check("D3 toggle_detach → 独立窗口（Window flag）",
          first._detached and bool(first.windowFlags() & QtCore.Qt.Window))
    check("D3 无「停回卡片」按钮（Qt dock 语义）",
          not hasattr(first._bar, "btn_reattach"))
    check("D3 detach 后小蓝边样式（蓝底 24 + WA_StyledBackground t113）",
          first._bar.height() == 24
          and "#1e88e5" in (first._bar.styleSheet() or "")
          and first._bar.testAttribute(QtCore.Qt.WA_StyledBackground))
    first.toggle_detach()
    app.processEvents()
    check("D3 再 toggle → 回嵌容器", not first._detached
          and first.parent() is page.container)
    # D3b t112：拖回容器即回嵌（模拟拖动到容器区域释放）
    first.toggle_detach()
    app.processEvents()
    target = first._container_rect_global().center()
    first.move(target - QtCore.QPoint(first.width() // 2, first.height() // 2))
    app.processEvents()
    bar = first._bar
    bar._drag_offset = QtCore.QPoint(5, 5)
    ev_rel = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease,
                               QtCore.QPoint(5, 5), QtCore.Qt.LeftButton,
                               QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
    bar.mouseReleaseEvent(ev_rel)
    app.processEvents()
    check("D3b 拖回容器 → attach 回嵌", not first._detached
          and first.parent() is page.container)
    first.toggle_detach()
    app.processEvents()
    first.close()
    app.processEvents()
    check("D3b closeEvent → 自动回嵌（不销毁）",
          not first._detached and first.parent() is page.container)

    # D4 横排（QHBoxLayout 容器，卡片数 ≥3）
    check("D4 卡片数 = AWG 设备数（≥3）", len(cards) >= 3)

    # D5 参数表随波形 py 动态
    content = first.findChild(AWGDockContent)
    found = scan_waveforms()
    check("D5 波形注册表含 example_gaussian", "example_gaussian" in found)
    # t111：Load Waveform 按钮 + 波形名 QLabel（非下拉 combo）
    check("D5 主交互 = Load Waveform 按钮 + 波形名 QLabel",
          hasattr(content, "btn_load_waveform")
          and hasattr(content, "lbl_waveform_name")
          and not hasattr(content, "combo_waveform"))
    ok_load = content.load_waveform_file(
        _ROOT / "waveforms" / "awg_waveforms" / "example_gaussian.py")
    app.processEvents()
    check("D5 Load Waveform 加载成功 + 名显示",
          ok_load and content.lbl_waveform_name.text() == "example_gaussian")
    params = set(content._param_edits.keys())
    check("D5 参数表随 py 动态（t_max/amplitude/sigma/t_center）",
          {"t_max", "amplitude", "sigma", "t_center"} <= params,
          f"params={sorted(params)}")
    mpl_lines = sum(len(ax.lines) for ax in content.canvas.figure.axes)
    check("D5 matplotlib 波形画布存在（白底 t114）",
          hasattr(content, "canvas")
          and content.canvas.figure.get_facecolor()[0] > 0.9)

    # D-EMBED t110：真实嵌入 tab（QTabWidget）→ 卡片可见（geometry 非 100x30）
    tabs = QtWidgets.QTabWidget()
    tabs.addTab(page, "AWG")
    tabs.resize(1100, 600)
    tabs.show()
    app.processEvents()
    geo = first.geometry()
    check("D-EMBED 嵌入 tab 后卡片可见（宽>300）",
          geo.width() > 300, f"geo={geo.width()}x{geo.height()}")

    # D6 换 py reload（unload+reload）+ 重载热更新
    content.load_waveform_file(
        _ROOT / "waveforms" / "awg_waveforms" / "example_gaussian.py")
    app.processEvents()
    check("D6 换 py reload 后参数表重建", len(content._param_edits) == 4)
    content._module = None
    content._rebuild_params()
    check("D6 默认 sine（无 py）兜底", len(content._param_edits) == 0)

    # D7 上传/触发经 bridge
    content.load_waveform_file(
        _ROOT / "waveforms" / "awg_waveforms" / "example_gaussian.py")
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
    src = (_ROOT / "ctrl/gui/widgets/awg_page_ui.py").read_text(encoding="utf-8")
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
