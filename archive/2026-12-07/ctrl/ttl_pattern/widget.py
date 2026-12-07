"""Embeddable TTL pattern editor: one document, two projections.

The editor owns no device and starts no thread. A host injects a
:class:`~.capabilities.Capability` (units, channel budget, edge budget), hands
over a pattern, and listens to ``changed`` / ``messageRaised``.
"""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets as W

from . import spec, ui
from .capabilities import LEVEL_GRID, Capability
from .model import PatternError, TTLPattern
from .edge_list import EdgeListPanel
from .signal_view import TTLSignalView
from .table_view import TTLTableView

MODE_TABLE = "table"
MODE_SIGNAL = "signal"

HINTS = {
    MODE_TABLE: "点格子翻转电平 · 时长行直接改数字（后面整体平移）· 插入/删除段会新增或去掉列边界 · "
                "反转通道 = 整条取反（含初始电平）",
    MODE_SIGNAL: "拖动沿改时刻 · Ctrl+点两个沿建立关系（后者跟随前者）· Shift+点两个沿做派生标注 · "
                 "双击尺寸改数值 · 右侧列表可新增/删除/改时刻 · Del 删除 · 滚轮缩放 · F 适应窗口",
}


class TTLPatternEditor(W.QWidget):
    """Two views of one pattern: a level grid and an edge diagram.

    changed(): the document was mutated.
    messageRaised(str): a rejected edit, suitable for a status bar.
    """

    changed = QtCore.pyqtSignal()
    messageRaised = QtCore.pyqtSignal(str)

    def __init__(self, pattern: TTLPattern | None = None,
                 capability: Capability = LEVEL_GRID, parent=None):
        super().__init__(parent)
        self.setObjectName("TTLEditor")
        self.setStyleSheet(ui.STYLE)
        self._capability = capability
        self._pattern = pattern or capability.make_pattern()
        self._build()
        self._sync_header()

    # ------------------------------------------------------------------ api
    @property
    def pattern(self) -> TTLPattern:
        return self._pattern

    @property
    def capability(self) -> Capability:
        return self._capability

    def set_pattern(self, pattern: TTLPattern) -> None:
        self._pattern = pattern
        self.table_view.set_pattern(pattern)
        self.signal_view.set_pattern(pattern)
        self.sidebar.set_pattern(pattern)
        self._sync_header()

    def set_capability(self, capability: Capability) -> None:
        self._capability = capability
        self.table_view.set_capability(capability)
        self.signal_view.set_capability(capability)
        self.sidebar.set_capability(capability)
        self._sync_header()

    def mode(self) -> str:
        return MODE_TABLE if self.stack.currentIndex() == 0 else MODE_SIGNAL

    def set_mode(self, mode: str) -> None:
        self.stack.setCurrentIndex(0 if mode == MODE_TABLE else 1)
        self.sidebar.setVisible(mode == MODE_SIGNAL)
        self.table_button.setChecked(mode == MODE_TABLE)
        self.signal_button.setChecked(mode == MODE_SIGNAL)
        self.hint.setText(HINTS[mode])
        if mode == MODE_SIGNAL:
            self.signal_view.fit()

    def export_json(self) -> str:
        return spec.dumps(self._pattern)

    def import_json(self, text: str) -> bool:
        result = spec.loads(text)
        if not result.ok:
            problems = "；".join(f"{item.path}: {item.message}"
                                 for item in result.issues if item.severity == "error")[:400]
            self.messageRaised.emit(f"导入失败：{problems}")
            return False
        self.set_pattern(result.pattern)
        warnings = [item for item in result.issues if item.severity == "warning"]
        if warnings:
            self.messageRaised.emit(f"已导入，{len(warnings)} 条提示（未知字段已忽略）")
        else:
            self.messageRaised.emit("已导入")
        return True

    # ---------------------------------------------------------------- build
    def _build(self) -> None:
        root = W.QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)
        root.addLayout(self._build_header())

        self.table_view = TTLTableView(self._pattern, self._capability)
        self.signal_view = TTLSignalView(self._pattern, self._capability)
        for view in (self.table_view, self.signal_view):
            view.changed.connect(self._on_view_changed)
            view.messageRaised.connect(self.messageRaised)

        self.stack = W.QStackedWidget()
        self.stack.addWidget(self.table_view)
        self.stack.addWidget(self.signal_view)

        self.sidebar = EdgeListPanel(self._pattern, self._capability)
        self.sidebar.changed.connect(self._on_view_changed)
        self.sidebar.messageRaised.connect(self.messageRaised)
        self.sidebar.edgeSelected.connect(self.signal_view.select_edge)
        self.signal_view.selectionChanged.connect(self._on_selection)

        self.splitter = W.QSplitter(QtCore.Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.sidebar)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([1020, 300])
        root.addWidget(self.splitter, 1)
        root.addWidget(self._build_footer())
        self.set_mode(MODE_SIGNAL)
        self.signal_view.selectionChanged.connect(self._on_selection)

    def _build_header(self) -> W.QHBoxLayout:
        bar = ui.row_layout(8)
        titles = W.QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(ui.label("TTL PATTERN  /  多通道数字电平", "eyebrow"))
        self.title = ui.label("", "sectionTitle")
        titles.addWidget(self.title)
        bar.addLayout(titles)
        bar.addStretch(1)

        self.origin_label = ui.label("", "hint")
        bar.addWidget(self.origin_label)
        bar.addSpacing(10)
        self.table_button = ui.button("表格", lambda: self.set_mode(MODE_TABLE),
                                      "按段编辑：格内电平 + 段时长", checkable=True)
        self.signal_button = ui.button("信号", lambda: self.set_mode(MODE_SIGNAL),
                                       "按沿编辑：拖动沿、建立时间差", checkable=True)
        bar.addWidget(self.table_button)
        bar.addWidget(self.signal_button)
        bar.addSpacing(8)
        bar.addWidget(ui.button("适应窗口", lambda: self.signal_view.fit(),
                                "把整个窗口放进视图（信号模式）"))
        bar.addWidget(ui.button("导出 JSON…", self._on_export, "导出当前文档"))
        bar.addWidget(ui.button("导入 JSON…", self._on_import, "读入一份文档"))
        return bar

    def _build_footer(self) -> W.QWidget:
        holder = W.QWidget()
        box = W.QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        self.metrics = ui.label("", "metric")
        box.addWidget(self.metrics)
        self.selection_label = ui.label("", "hint")
        box.addWidget(self.selection_label)
        self.hint = ui.hint(HINTS[MODE_SIGNAL])
        box.addWidget(self.hint)
        self.warning = ui.label("", "warning")
        self.warning.setWordWrap(True)
        box.addWidget(self.warning)
        return holder

    # ------------------------------------------------------------- handlers
    def _on_view_changed(self) -> None:
        source = self.sender()
        if source is not self.table_view:
            self.table_view.refresh()
        if source is not self.signal_view:
            self.signal_view.refresh()
        if source is not self.sidebar:
            self.sidebar.refresh()
        self._sync_header()
        self.changed.emit()

    def _on_selection(self, edge_ids: list) -> None:
        if not edge_ids:
            self.selection_label.setText("")
            return
        try:
            resolved = self._pattern.resolve()
            channel, edge = self._pattern.find_edge(edge_ids[-1])
        except PatternError:
            self.selection_label.setText("")
            return
        shown = (f"{float(edge.value):g} V" if channel.is_analog
                 else f"电平 {int(round(float(edge.value)))}")
        text = (f"选中 {edge.id} · {channel.name or channel.id} · "
                f"{self._pattern.timebase.format(resolved[edge.id])} · {shown}")
        if edge.ref:
            text += f" · 相对 {edge.ref} {self._pattern.timebase.format(int(edge.delay))}"
        self.selection_label.setText(text)
        self.sidebar.set_channel(channel.id)
        self.sidebar.select_edge(edge.id)

    def _sync_header(self) -> None:
        totals = self._pattern.totals()
        self.title.setText(self._capability.name)
        origin = self._pattern.timebase.origin
        self.origin_label.setText(
            f"分辨率 {self._pattern.timebase.unit_label} · "
            + ("原点 " + origin if origin else "原点未定义（等待宿主注入）"))
        counts = f"{totals['digital_count']} 数字"
        if totals["analog_count"]:
            counts += f" + {totals['analog_count']} 模拟"
        self.metrics.setText(
            f"{counts} · {totals['edge_count']} 边沿 · "
            f"窗口 {self._pattern.timebase.format(totals['window_ticks'])} · "
            f"单通道最多 {totals['max_edges_per_channel']} 沿")
        problems = self._capability.check(self._pattern)
        notes = self._capability.warnings(self._pattern)
        self.warning.setText("；".join(problems + notes))

    def _on_export(self) -> None:
        path, _ = W.QFileDialog.getSaveFileName(self, "导出 TTL 文档",
                                                "ttl_pattern.json", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.export_json())
        except OSError as exc:
            self.messageRaised.emit(f"导出失败：{exc}")
            return
        self.messageRaised.emit(f"已导出 {path}")

    def _on_import(self) -> None:
        path, _ = W.QFileDialog.getOpenFileName(self, "导入 TTL 文档", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
        except OSError as exc:
            self.messageRaised.emit(f"读取失败：{exc}")
            return
        self.import_json(text)
