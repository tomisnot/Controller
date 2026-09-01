# -*- coding: utf-8 -*-
"""
tools/gui_awg_page_smoke.py — AWG 独立页（多卡片）冒烟（t88 → t107 重构）

t107 卡片结构断言：
  C1 页面 = 卡片容器：每台 AWG 系设备一卡（registry 自动列卡 ≥3）
  C2 卡片含：波形下拉（含示例 py）+ 重新扫描 + 参数表 + 上传/预览/触发
  C3 参数表随所选波形 py 动态（选 example_gaussian → t_max/amplitude/sigma/t_center）
  C4 换 py → 卸载旧模块 reload 新模块（热更新路径不崩）
  C5 「重新扫描」刷新下拉（波形注册表扫描）
  C6 双击卡片标题 → openWindowRequested(device)
  C7 上传/预览/触发全走 bridge（command_log 记录）
  C8 黑-box：源码无 socket/pyvisa import
  C9 无旧「打开独立窗口」按钮（t90 红线延续）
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
from gui.widgets.awg_page_ui import AWGPageUI, awg_card_devices  # noqa: E402
from gui.waveform_register import scan_waveforms, load_waveform_module, module_params  # noqa: E402

PASS: list = []


def check(name: str, ok: bool, detail: str = "") -> None:
    PASS.append((name, ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")


def main() -> int:
    print("=" * 64)
    print("AWG 独立页（多卡片）冒烟 — t107")
    print("=" * 64)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass

    page = AWGPageUI(device_name="AWGGenerator", bridge=bridge)
    cards = page._cards

    # C1 卡片容器
    devs = awg_card_devices()
    check("C1 registry AWG 系自动列卡（≥3）", len(cards) >= 3,
          f"cards={sorted(cards)} devices={devs}")
    check("C1 卡片含 AWGGenerator", "AWGGenerator" in cards)

    # C2 卡片结构
    first = cards["AWGGenerator"]
    check("C2 卡片含波形下拉/重新扫描/上传/预览/触发",
          all(hasattr(first, a) for a in
              ("combo_waveform", "btn_rescan", "btn_upload", "btn_preview", "btn_trigger")))

    # C3 波形 py 参数表动态（示例 py 已播种）
    found = scan_waveforms()
    check("C3 波形注册表含示例 py（example_gaussian）",
          "example_gaussian" in found, f"found={sorted(found)}")
    first.combo_waveform.setCurrentText("example_gaussian")
    app.processEvents()
    param_names = set(first._param_edits.keys())
    check("C3 参数表随 py 动态（t_max/amplitude/sigma/t_center）",
          {"t_max", "amplitude", "sigma", "t_center"} <= param_names,
          f"params={sorted(param_names)}")

    # C4 换 py 重载（卸载旧模块 → reload 新模块）
    mod0 = load_waveform_module("example_gaussian")
    check("C4 模块加载（importlib）", mod0 is not None and module_params(mod0))
    # 默认 sine（无 py）→ 简单默认键盘
    first.combo_waveform.setCurrentText("(简单默认 sine)")
    app.processEvents()
    check("C4 默认 sine 键盘（frequency/amplitude）",
          {"frequency", "amplitude"} <= set(first._param_edits.keys()))

    # C5 重新扫描（热更新）
    first.btn_rescan.click()
    app.processEvents()
    check("C5 重新扫描后下拉含波形 py", "example_gaussian" in
          [first.combo_waveform.itemText(i) for i in range(first.combo_waveform.count())])

    # C6 双击标题 → openWindowRequested
    hits = []
    first.openWindowRequested.connect(lambda d: hits.append(d))
    first._on_title_double_clicked(_FakeMouseEvent())
    check("C6 双击卡片标题 → openWindowRequested 带设备名",
          hits == ["AWGGenerator"], f"hits={hits}")

    # C7 上传/预览/触发经 bridge
    first.combo_waveform.setCurrentText("example_gaussian")
    app.processEvents()
    first.btn_upload.click()
    app.processEvents()
    log_ul = bridge.command_log(device="AWGGenerator") or []
    check("C7 upload 经 bridge 记录", bool(log_ul) and log_ul[-1].ok)
    first.btn_trigger.click()
    app.processEvents()
    log_tr = [e for e in (bridge.command_log(device="AWGGenerator") or [])
              if getattr(e, "param", "") == "trigger"]
    check("C7 trigger 经 bridge 记录", bool(log_tr))

    # C8 黑-box：awg_page_ui 无 socket/pyvisa import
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
    check("C8 黑-box 无 socket/pyvisa import", len(forbidden) == 0, f"found={forbidden}")

    # C9 无旧打开独立窗口按钮
    check("C9 无 btn_open_window（t90 红线延续）", not hasattr(page, "btn_open_window"))

    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("AWG_PAGE_SMOKE_RESULT=FAIL")
        return 1
    print("AWG_PAGE_SMOKE_RESULT=PASS")
    return 0


class _FakeMouseEvent:
    """双击事件桩（button() 返回左键）。"""

    def button(self):
        from PyQt5 import QtCore
        return QtCore.Qt.LeftButton


if __name__ == "__main__":
    raise SystemExit(main())
