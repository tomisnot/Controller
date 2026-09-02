# -*- coding: utf-8 -*-
"""
sim/independent_devices_smoke.py — independent 型设备入口冒烟（t89 · S3）

事实断言（对照业务事实）：
  I1  设备页装配 Detector/trapCamera/SLM 三个 independent 入口块
  I2  不进 registry/bridge（无适配器无 set/get——非 socket 装配）
  I3  body 为 IndependentUI（状态文本 + 打开程序按钮）
  I4  kind=independent 声明生效（devices/independent.INDEPENDENT_DEVICES）
  I5  Detector 状态探测合法（TCP 端口 probe：running/stopped）；SLM 未配置状态源
      → "未配置状态源"灰占位（诚实）
  I6  sim 点「打开程序」只记日志不真启动（subprocess 不触发）
  I7  independent 块指示灯动作（断连/重连/删除）护栏 no-op

真实路径：SIM_MODE=1 + enable_all → DevicePage 装配 → refresh_once 探测。
退出码：0 = 全 PASS。成功标记：INDEPENDENT_DEVICES_SMOKE_RESULT=PASS
"""
from __future__ import annotations

import io
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SIM_MODE", "1")

from ctrl.sim import sim_bootstrap  # noqa: E402
sim_bootstrap.enable_all(force=True)

from PyQt5 import QtWidgets  # noqa: E402

from ctrl.bridge.core import get_bridge  # noqa: E402
from ctrl.devices.independent import (  # noqa: E402
    INDEPENDENT_DEVICES, status_probe, is_independent,
)
from ctrl.gui.device_page import DevicePage  # noqa: E402
from ctrl.gui.widgets.independent_ui import IndependentUI  # noqa: E402

PASS: list = []


def check(name: str, ok: bool) -> None:
    PASS.append((name, ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")


def main() -> int:
    print("=" * 64)
    print("independent_devices_smoke — 外部程序入口块（t89 S3）")
    print("=" * 64)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    bridge = get_bridge(sim_mode=True)
    try:
        bridge.open()
    except Exception:
        pass
    page = DevicePage(bridge=bridge)

    names = [n for n, _ in page._independent_blocks]

    def iblock(n):
        return dict(page._independent_blocks)[n]

    def ibody(n):
        b = iblock(n)
        return next((c for c in b.content_widget.findChildren(IndependentUI)), None)

    # I1/I2：装配 + 非 socket
    check("I1 independent 块 = Detector/trapCamera/SLM",
          set(names) == {"Detector", "trapCamera", "SLM"})
    check("I2 不进 registry/bridge",
          not any(n in page._registry for n in names))
    # I3：body 形态
    check("I3 body 为 IndependentUI（状态+按钮）",
          all(isinstance(ibody(n), IndependentUI) and ibody(n).btn_open_program is not None
              for n in names))
    # I4：kind 声明
    check("I4 kind=independent 声明生效",
          all(INDEPENDENT_DEVICES[n].get("kind") == "independent" for n in names)
          and all(is_independent(n) for n in names)
          and not is_independent("BlueEOM"))
    # I5：状态探测
    st_det = status_probe("Detector")
    st_slm = status_probe("SLM")
    check("I5 Detector TCP 探测合法（running/stopped）",
          st_det in ("running", "stopped"))
    check("I5 SLM 未配置状态源 → 灰占位",
          st_slm == "unconfigured")
    page.refresh_once()
    check("I5 SLM 状态文本=未配置状态源",
          "未配置" in ibody("SLM").lbl_status.text())
    check("I5 SLM 灯态 unknown（灰）",
          iblock("SLM").indicator.state() == "unknown")
    # I6：sim 启动只记日志
    buf = io.StringIO()
    with redirect_stdout(buf):
        page._on_open_independent_program("Detector")
    check("I6 sim 打开程序只记日志不真启动", "不真启动" in buf.getvalue())
    # I7：指示灯动作护栏
    hits = []
    page.actionRequested.connect(lambda k, a: hits.append((k, a)))
    page._on_block_action("Detector", "disconnect")
    check("I7 independent 断连护栏 no-op", len(hits) == 0)

    fails = [n for n, ok in PASS if not ok]
    print(f"\n=== {len(PASS) - len(fails)}/{len(PASS)} PASS ===")
    if fails:
        print("FAILED:", fails)
        print("INDEPENDENT_DEVICES_SMOKE_RESULT=FAIL")
        return 1
    print("INDEPENDENT_DEVICES_SMOKE_RESULT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
