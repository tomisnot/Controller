"""Controller formal application entry point."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5 import QtGui, QtWidgets

from ControllerService import REGISTRY_PATH, SERVICE_DATA, ensure_service
from ctrl.app.shell import ConsoleWindow

STYLE = """
QWidget { background: #ffffff; color: #23262b; }
QTabWidget::pane { border-top: 1px solid #e3e6ea; }
QTabBar::tab { padding: 9px 20px; font-size: 17px; color: #5b6472;
               border: none; background: transparent; }
QTabBar::tab:selected { color: #23262b; border-bottom: 2px solid #3b82f6; }
QLabel#pageTitle { font-size: 19px; font-weight: 600; }
QStatusBar { background: #fbfbfc; color: #8b93a1; border-top: 1px solid #eceff3;
             font-size: 14px; }
QPushButton { font-size: 15px; padding: 6px 14px; border: 1px solid #d8dce2;
              border-radius: 6px; background: #ffffff; }
QPushButton:hover { border-color: #3b82f6; color: #2f6fd0; }
QTableWidget { font-size: 15px; alternate-background-color: #fbfcfd; }
QHeaderView::section { background: #f7f8fa; border: none; padding: 6px 8px; }
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="Controller 实验室控制台")
    parser.add_argument("--data", default=str(ROOT / "data/runtime/gui"),
                        help="控制台布局与当前快照的保存目录")
    parser.add_argument("--service-data", default=str(SERVICE_DATA),
                        help="设备服务的数据库、端点和日志目录")
    parser.add_argument("--registry", default=str(REGISTRY_PATH), help="设备注册表文件")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=940)
    parser.add_argument("--shot", default="", help="渲染到 PNG 后退出")
    parser.add_argument("--page", type=int, default=0)
    args = parser.parse_args(argv)

    app = QtWidgets.QApplication(sys.argv[:1])
    app.setStyleSheet(STYLE)
    font = QtGui.QFont("Microsoft YaHei UI")
    font.setPixelSize(17)
    app.setFont(font)

    try:
        client = ensure_service(args.service_data, args.registry)
    except Exception as exc:
        print(f"无法启动正式设备服务：{exc}", file=sys.stderr)
        return 1

    window = ConsoleWindow(args.data, client=client,
                           initial_path=ROOT / "data/initial_config.json",
                           initial_snapshot=ROOT / "data/initial_snapshot.json")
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
        window.close()
        return 0
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
