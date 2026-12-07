"""Run the DAQ editor alone, to look at it and to argue with it.

    D:\\python310\\python.exe ctrl\\daq\\launch.py
    D:\\python310\\python.exe ctrl\\daq\\launch.py --lines 8
    D:\\python310\\python.exe ctrl\\daq\\launch.py --shot out.png
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5 import QtCore, QtGui, QtWidgets

# Run as a file, so import the package explicitly.
from ctrl.daq.demo import demo_plan
from ctrl.daq.model import AO, DO, Device, Line, Param
from ctrl.daq.widget import DaqEditor

STYLE = """
QWidget { background: #ffffff; color: #23262b; }
QLabel#daqTitle { font-size: 19px; font-weight: 600; }
QLabel#daqHint { color: #8b93a1; font-size: 13px; }
QLabel#daqWho { font-size: 15px; font-weight: 600; }
QWidget#daqBar { background: #fbfbfc; border-bottom: 1px solid #eceff3; }
QFrame#daqPopup { background: #ffffff; border: 1px solid #d6dae0; border-radius: 9px; }
QLabel#daqPopupTitle { font-size: 12px; font-weight: 600; color: #23262b; }
QLabel#daqPopupLabel { color: #8b93a1; font-size: 11px; }
QLineEdit#daqPopupBox { border: 1px solid #dfe3e8; border-radius: 4px; padding: 0 4px;
                        font-size: 12px; font-weight: 600; color: #23262b; }
QLineEdit#daqPopupBox:focus { border-color: #3b82f6; }
QLabel#daqPopupUnit { color: #9aa3af; font-size: 10px; }
QFrame#daqEnd { background: #ffffff; border: 1px solid #cfd6e0; border-radius: 5px; }
QLabel#daqEndLabel { color: #8b93a1; font-size: 10px; }
QLineEdit#daqEndValue { border: none; background: transparent; font-size: 12px;
                        font-weight: 600; color: #23262b; }
QLabel#daqEndUnit { color: #9aa3af; font-size: 9px; }
QPushButton#daqButton { font-size: 14px; padding: 5px 14px;
                         border: 1px solid #d8dce2; border-radius: 7px;
                         background: #ffffff; }
QPushButton#daqButton:hover { border-color: #3b82f6; color: #2f6fd0; }
QPushButton#daqButton:disabled { color: #b8bec8; }
QScrollArea { border: none; }
QTableWidget { font-size: 14px; gridline-color: #eef0f3;
               alternate-background-color: #fbfcfd; }
QHeaderView::section { background: #f7f8fa; border: none; padding: 6px 8px;
                        font-size: 13px; color: #5b6472; }
QPushButton#daqMode { font-size: 13px; padding: 3px 6px; border: 1px solid #d8dce2;
                      background: #ffffff; }
QPushButton#daqMode:checked { background: #e8f1ff; border-color: #3b82f6;
                              color: #2f6fd0; }
QStatusBar { background: #fbfbfc; color: #8b93a1; border-top: 1px solid #eceff3;
             font-size: 13px; }
"""


class DaqWindow(QtWidgets.QMainWindow):
    """The smallest useful host: the editor, a status line, a reload."""

    def __init__(self, plan):
        super().__init__()
        self.setWindowTitle("DAQ 区间编辑")
        self.editor = DaqEditor(plan)
        self.setCentralWidget(self.editor)
        self.statusBar().showMessage(
            "点区间＝选中并冒出 起点/终点/时长 三个小框（带手柄连到条上）；点别处消失"
            " · 悬停车道头＝参数浮窗 · 拖＝粗调并吸附 · 双击空白＝新建 · Delete＝删除")
        bar = self.menuBar()
        file_menu = bar.addMenu("文件")
        reload_action = file_menu.addAction("重新载入示例")
        reload_action.setShortcut(QtGui.QKeySequence("Ctrl+R"))
        reload_action.triggered.connect(self._reload)
        export_action = file_menu.addAction("导出快照 spec…")
        export_action.setShortcut(QtGui.QKeySequence("Ctrl+S"))
        export_action.triggered.connect(self._export)
        import_action = file_menu.addAction("从快照 spec 打开…")
        import_action.setShortcut(QtGui.QKeySequence("Ctrl+O"))
        import_action.triggered.connect(self._import)
        quit_action = file_menu.addAction("退出")
        quit_action.setShortcut(QtGui.QKeySequence("Ctrl+Q"))
        quit_action.triggered.connect(self.close)
        view_menu = bar.addMenu("视图")
        fit = view_menu.addAction("回到整段")
        fit.setShortcut(QtGui.QKeySequence("Ctrl+0"))
        fit.triggered.connect(lambda: self.editor.canvas.update())
        self.editor.planEdited.connect(self._edited)
        self._edits = 0
        self.resize(1400, 900)

    def _reload(self):
        self.editor.set_plan(demo_plan())
        self._edits = 0
        self.statusBar().showMessage("已重新载入示例")

    def _export(self):
        from ctrl.daq.snapshot import dump_spec
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出快照 spec", "daq_spec.json", "JSON (*.json)")
        if not path:
            return
        spec = dump_spec(self.editor.plan(), path)
        from ctrl.run_snapshot.compiler import prepare
        prepared = prepare(spec)
        self.statusBar().showMessage(
            f"已写 {path} · 快照 {prepared.snapshot.hash[:18]}…")

    def _import(self):
        from ctrl.daq.snapshot import load_plan
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "打开快照 spec", "", "JSON (*.json)")
        if not path:
            return
        try:
            plan = load_plan(path)
        except Exception as exc:
            self.statusBar().showMessage(f"读不了：{exc}")
            return
        self.editor.set_plan(plan)
        self._edits = 0
        self.statusBar().showMessage(
            f"已载入 {path} · {len(plan.lines)} 路"
            f" · {sum(len(line.intervals) for line in plan.lines)} 个区间")

    def _edited(self, plan):
        self._edits += 1
        self.statusBar().showMessage(
            f"第 {self._edits} 次编辑 · {len(plan.lines)} 路"
            f" · {sum(len(line.intervals) for line in plan.lines)} 个区间")


def build_plan(lines):
    plan = demo_plan()
    if lines is None or lines >= len(plan.lines):
        return plan
    keep = plan.lines[:lines]
    return type(plan)(plan.name, plan.span_ns, plan.resolution_ns,
                      [line for line in keep])


def main(argv=None):
    parser = argparse.ArgumentParser(description="DAQ 区间编辑器")
    parser.add_argument("--lines", type=int, default=None,
                        help="只显示前 N 路（默认全部）")
    parser.add_argument("--width", type=int, default=1400)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--shot", default="", help="渲染到 PNG 后退出")
    parser.add_argument("--registry", default="", help="设备注册表 JSON：右键通道头可以接设备")
    args = parser.parse_args(argv)

    app = QtWidgets.QApplication(sys.argv[:1])
    app.setStyleSheet(STYLE)
    font = QtGui.QFont("Microsoft YaHei UI")
    font.setPixelSize(15)
    app.setFont(font)
    window = DaqWindow(build_plan(args.lines))
    registry = args.registry
    if not registry:
        candidate = ROOT / "data/device_manager/registry.json"
        if candidate.exists():
            registry = str(candidate)
    if registry:
        from ctrl.daq.picker import devices_from_registry
        try:
            devices = devices_from_registry(registry)
            window.editor.set_devices(devices)
            window.statusBar().showMessage(f"设备表：{registry}（{len(devices)} 台）")
        except Exception as exc:
            print(f"读不了注册表：{exc}")
    else:
        print("没有设备表：加 --registry <注册表.json>")
    window.resize(args.width, args.height)
    if args.shot:
        window.show()
        app.processEvents()
        for _ in range(3):
            app.processEvents()
        window.grab().save(args.shot)
        print(f"已渲染 {window.width()}x{window.height()} → {args.shot}")
        return 0
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
