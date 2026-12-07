"""Entry point for the experiment workspace.

    D:\\python310\\python.exe Controller\\ctrl\\workspace\\launch.py
    D:\\python310\\python.exe Controller\\ctrl\\workspace\\launch.py --shot out.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# A band starts at the ruler; a whole-canvas render leaves the legend strip above
# it free, otherwise the topmost band's header sits under the legend text.
WHOLE_MARGIN = 16
WHOLE_TOP_MARGIN = 46


def build_window(document=None):
    from PyQt5 import QtGui, QtWidgets
    from ctrl.workspace import open_window

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    # A headless Qt falls back to Helvetica, which has no CJK glyphs. Ask for a
    # family that exists on the lab machines and let Qt pick the first available.
    for family in ("Microsoft YaHei UI", "Microsoft YaHei", "SimSun", "Noto Sans CJK SC"):
        font = QtGui.QFont(family, 9)
        if QtGui.QFontInfo(font).family() == family:
            break
    app.setFont(font)
    return app, open_window(document)


def first_scope(document):
    """The scope a screenshot can open: the first timing block that owns channels."""
    for block in document.blocks:
        if block.kind == "timing" and block.channels:
            return block.id
    return ""


def whole_render(bounds, max_width, top_margin=WHOLE_TOP_MARGIN, margin=WHOLE_MARGIN):
    """Scale, offset and pixmap size for a shot of the whole canvas.

    ``render()`` clips to the widget rect, so the caller has to resize the widget
    to the returned size. The offset is in widget space and already includes the
    margins.
    """
    scale = min(1.0, float(max_width) / max(1.0, bounds.width()))
    offset = (margin - bounds.left() * scale, top_margin - bounds.top() * scale)
    size = (int(round(bounds.width() * scale)) + 2 * margin,
            int(round(bounds.height() * scale)) + top_margin + margin)
    return scale, offset, size


def main():
    parser = argparse.ArgumentParser(description="时序编排画布")
    parser.add_argument("--shot", type=Path, help="离屏渲染到 PNG 后退出")
    parser.add_argument("--pane", choices=("canvas", "timeline", "nested", "run"),
                        default="canvas", help="截图时显示哪一页")
    parser.add_argument("--whole", action="store_true",
                        help="把动作树画布的整幅内容渲染成一张图（不受窗口和屏幕限制）")
    parser.add_argument("--block", help="--pane nested 进哪一个块；默认第一个带通道的时序区域")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--devices", type=Path, help="用离线设备快照装配方案")
    source.add_argument("--endpoint", type=Path, help="从设备服务读取设备卡和后续变更")
    parser.add_argument("--submit", action="store_true",
                        help="先提交一次运行再截图（原型状态，不驱动设备）")
    parser.add_argument("--width", type=int, default=1680)
    parser.add_argument("--height", type=int, default=980)
    args = parser.parse_args()

    from ctrl.workspace.demo import demo_document

    client = None
    if args.endpoint or args.devices:
        from ctrl.workspace.registry import build_from_snapshot
        if args.endpoint:
            from ctrl.device_manager import DeviceClient
            client = DeviceClient.from_endpoint(args.endpoint, timeout=8)
            snapshot = client.snapshot()
        else:
            snapshot = json.loads(args.devices.read_text(encoding="utf-8"))
        document = build_from_snapshot(snapshot)
    else:
        document = demo_document()
    app, window = build_window(document)
    if client is not None:
        from ctrl.device_panel.service_ports import ServicePorts
        window.attach_devices(ServicePorts(client, window, initial=snapshot))
    window.resize(args.width, args.height)
    window.show()
    if args.submit:
        window._submit_run()
    if args.pane == "nested":
        block_id = args.block or first_scope(window.document())
        if not block_id:
            raise SystemExit("没有带通道的时序区域可进入")
        window._enter_nested(block_id)
    else:
        window.tabs.setCurrentIndex({"canvas": 0, "timeline": 1, "run": 3}[args.pane])
    if args.shot and args.whole:
        from PyQt5 import QtCore, QtGui
        canvas = window.canvas
        canvas._relayout()
        bounds = canvas._bounds()
        if bounds is None:
            raise SystemExit("画布是空的，没有可截的内容")
        scale, (offset_x, offset_y), (width, height) = whole_render(bounds, args.width)
        canvas._zoom = scale
        canvas._offset = QtCore.QPointF(offset_x, offset_y)
        # render() clips to the widget rect, so the widget must be as large as the map
        canvas.resize(width, height)
        pixmap = QtGui.QPixmap(width, height)
        pixmap.fill(QtGui.QColor("#f4f6f8"))
        canvas.render(pixmap)
        pixmap.save(str(args.shot))
        print(f"已渲染整幅 {pixmap.width()}×{pixmap.height()} → {args.shot}")
        return 0
    if args.shot:
        app.processEvents()
        window.grab().save(str(args.shot))
        print(f"已渲染 {args.shot}")
        return 0
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
