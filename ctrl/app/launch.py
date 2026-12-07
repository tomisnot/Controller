"""Launch the console: devices, timing pages, runs."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.app.shell import ConsoleWindow

STYLE = """
QWidget { background: #ffffff; color: #23262b; }
QTabWidget::pane { border-top: 1px solid #e3e6ea; }
QTabBar::tab { padding: 8px 18px; font-size: 15px; color: #5b6472;
               border: none; background: transparent; }
QTabBar::tab:selected { color: #23262b; border-bottom: 2px solid #3b82f6; }
QLabel#pageTitle { font-size: 16px; font-weight: 600; }
QStatusBar { background: #fbfbfc; color: #8b93a1; border-top: 1px solid #eceff3;
             font-size: 13px; }
QPushButton { font-size: 13px; padding: 5px 12px; border: 1px solid #d8dce2;
              border-radius: 6px; background: #ffffff; }
QPushButton:hover { border-color: #3b82f6; color: #2f6fd0; }
QTableWidget { font-size: 13px; alternate-background-color: #fbfcfd; }
QHeaderView::section { background: #f7f8fa; border: none; padding: 6px 8px; }
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="实验室控制台")
    parser.add_argument("--registry", default=str(ROOT / "data/app/registry.json"))
    parser.add_argument("--data", default=str(ROOT / "data/app"))
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=940)
    parser.add_argument("--shot", default="", help="渲染到 PNG 后退出")
    parser.add_argument("--page", type=int, default=0)
    args = parser.parse_args(argv)

    app = QtWidgets.QApplication(sys.argv[:1])
    app.setStyleSheet(STYLE)
    font = QtGui.QFont("Microsoft YaHei UI")
    font.setPixelSize(15)
    app.setFont(font)
    window = ConsoleWindow(args.registry, args.data)
    window.tabs.setCurrentIndex(args.page)
    if args.shot:
        window.resize(args.width, args.height)
        window.show()
    else:
        window.showMaximized()
    app.processEvents()
    if args.shot:
        for _ in range(3):
            app.processEvents()
        window.grab().save(args.shot)
        print(f"已渲染 {window.width()}x{window.height()} → {args.shot}")
        return 0
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
