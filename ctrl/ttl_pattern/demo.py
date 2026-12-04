"""Standalone host for the TTL pattern editor: pick a device shape, edit, export."""
from __future__ import annotations

import os
import sys

from PyQt5 import QtCore, QtGui, QtWidgets as W

from . import samples, spec, ui
from .capabilities import EDGE_LIST, LEVEL_GRID, MIXED, SINGLE_EDGE, Capability
from .widget import TTLPatternEditor

PRESETS = (LEVEL_GRID, EDGE_LIST, SINGLE_EDGE, MIXED)


class TTLDemoWindow(W.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TTL 信号配置 · 设备无关（示例）")
        self.resize(1480, 880)
        self.setStyleSheet(ui.STYLE)
        self._build()
        self._load(LEVEL_GRID)

    def _build(self) -> None:
        bar = W.QToolBar("演示")
        bar.setMovable(False)
        bar.addWidget(ui.label("设备形状"))
        self.selector = W.QComboBox()
        for preset in PRESETS:
            self.selector.addItem(preset.name)
        self.selector.currentIndexChanged.connect(self._on_preset)
        bar.addWidget(self.selector)
        bar.addSeparator()
        for text, slot, tip in (
            ("载入示例", self._on_sample, "按当前设备形状填一份示例"),
            ("清空", self._on_clear, "清空为空白图案"),
            ("查看 JSON", self._on_json, "当前文档与格式规范"),
        ):
            action = W.QAction(text, self)
            action.setToolTip(tip)
            action.triggered.connect(slot)
            bar.addAction(action)
        bar.addSeparator()
        bar.addWidget(ui.label("设备无关 · 不发任何命令", "hint"))
        self.addToolBar(bar)

        self.editor = TTLPatternEditor(samples.level_grid_pattern(LEVEL_GRID), LEVEL_GRID)
        self.editor.messageRaised.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.editor.changed.connect(self._on_changed)
        self.setCentralWidget(self.editor)
        self.statusBar().showMessage("选择一个设备形状，然后编辑；两种视图改的是同一份文档")

    # ------------------------------------------------------------- handlers
    def _load(self, capability: Capability) -> None:
        self.editor.set_capability(capability)
        self.editor.set_pattern(samples.sample_for(capability))
        self._on_changed()

    def _on_preset(self, index: int) -> None:
        self._load(PRESETS[index])

    def _on_sample(self) -> None:
        self._load(self.editor.capability)

    def _on_clear(self) -> None:
        capability = self.editor.capability
        self.editor.set_pattern(capability.make_pattern())
        self._on_changed()
        self.statusBar().showMessage("已清空", 4000)

    def _on_changed(self) -> None:
        totals = self.editor.pattern.totals()
        self.statusBar().showMessage(
            f"{totals['channel_count']} 通道 · {totals['edge_count']} 边沿 · "
            f"窗口 {self.editor.pattern.timebase.format(totals['window_ticks'])}", 4000)

    def _on_json(self) -> None:
        dialog = W.QDialog(self)
        dialog.setWindowTitle("TTL 文档与格式")
        dialog.resize(760, 640)
        box = W.QVBoxLayout(dialog)
        tabs = W.QTabWidget()
        current = W.QPlainTextEdit(spec.dumps(self.editor.pattern))
        current.setReadOnly(True)
        current.setStyleSheet("font-family: Consolas, monospace;")
        tabs.addTab(current, "当前文档")
        document = W.QPlainTextEdit(spec.documentation())
        document.setReadOnly(True)
        tabs.addTab(document, "格式规范")
        box.addWidget(tabs, 1)
        close = W.QPushButton("关闭")
        close.clicked.connect(dialog.accept)
        box.addWidget(close, 0, QtCore.Qt.AlignRight)
        dialog.exec_()


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--smoke" in argv:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    W.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling)
    app = W.QApplication.instance() or W.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(QtGui.QFont("Microsoft YaHei UI", 9))
    window = TTLDemoWindow()
    window.show()
    if "--smoke" in argv:
        app.processEvents()
        print("ttl demo: %d channels, %d edges, mode=%s"
              % (len(window.editor.pattern.channels),
                 window.editor.pattern.totals()["edge_count"],
                 window.editor.mode()))
        window.close()
        return 0
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
