"""Right-hand list of every transition of one channel, with add / remove / edit.

The panel never edits the document on its own behalf: it calls the same model
operations the canvas uses, so both stay consistent by construction.
"""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets as W

from . import ui
from .capabilities import Capability
from .model import PatternError, TTLPattern

ROLE_EDGE = QtCore.Qt.UserRole
COLUMNS = ("时刻", "值", "关系")


class EdgeListPanel(W.QFrame):
    """Channel selector + one row per transition."""

    changed = QtCore.pyqtSignal()
    messageRaised = QtCore.pyqtSignal(str)
    edgeSelected = QtCore.pyqtSignal(str)

    def __init__(self, pattern: TTLPattern, capability: Capability, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._pattern = pattern
        self._capability = capability
        self._channel_id = pattern.channels[0].id if pattern.channels else ""
        self._loading = False
        self._build()
        self._sync_channel_box()
        self._rebuild()

    # ------------------------------------------------------------------ api
    @property
    def channel_id(self) -> str:
        return self._channel_id

    def set_capability(self, capability: Capability) -> None:
        self._capability = capability
        self._refresh_warning()

    def set_pattern(self, pattern: TTLPattern) -> None:
        self._pattern = pattern
        ids = [channel.id for channel in pattern.channels]
        if self._channel_id not in ids:
            self._channel_id = ids[0] if ids else ""
        self._sync_channel_box()
        self._rebuild()

    def set_channel(self, channel_id: str) -> None:
        if not channel_id or channel_id == self._channel_id:
            return
        if channel_id not in {channel.id for channel in self._pattern.channels}:
            return
        self._channel_id = channel_id
        self._sync_channel_box()
        self._rebuild()

    def refresh(self) -> None:
        self._rebuild()

    def selected_edge(self) -> str | None:
        item = self.table.currentItem()
        return item.data(ROLE_EDGE) if item is not None else None

    def select_edge(self, edge_id: str | None) -> None:
        self._loading = True
        try:
            for row in range(self.table.rowCount()):
                item = self.table.item(row, 0)
                if item is not None and item.data(ROLE_EDGE) == edge_id:
                    self.table.selectRow(row)
                    break
        finally:
            self._loading = False

    # ---------------------------------------------------------------- build
    def _build(self) -> None:
        box = W.QVBoxLayout(self)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(6)
        box.addWidget(ui.label("通道翻转", "sectionTitle"))
        self.channel_box = W.QComboBox()
        self.channel_box.currentIndexChanged.connect(self._on_channel_changed)
        box.addWidget(self.channel_box)

        self.table = W.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.DoubleClicked
                                   | W.QAbstractItemView.SelectedClicked)
        self.table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, W.QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, W.QHeaderView.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._on_selection)
        box.addWidget(self.table, 1)

        bar = ui.row_layout(6)
        bar.addWidget(ui.button("+ 新增", self._on_add, "在当前通道末尾附近加一个翻转"))
        bar.addWidget(ui.button("− 删除", self._on_remove, "删除选中的翻转"))
        bar.addStretch(1)
        box.addLayout(bar)
        box.addWidget(ui.hint("时刻与值都能双击改；关系列显示它跟着谁、偏多少。"))
        self.warning = ui.label("", "warning")
        self.warning.setWordWrap(True)
        box.addWidget(self.warning)

    # -------------------------------------------------------------- refresh
    def _sync_channel_box(self) -> None:
        self._loading = True
        self.channel_box.clear()
        for channel in self._pattern.channels:
            self.channel_box.addItem(channel.name or channel.id, channel.id)
        index = self.channel_box.findData(self._channel_id)
        if index >= 0:
            self.channel_box.setCurrentIndex(index)
        self._loading = False

    def _rebuild(self) -> None:
        self._loading = True
        self.table.setRowCount(0)
        if not self._channel_id:
            self._loading = False
            return
        channel = self._pattern.channel(self._channel_id)
        resolved = self._pattern.resolve()
        rows = sorted(channel.edges, key=lambda edge: resolved[edge.id])
        analog = channel.is_analog
        self.table.setRowCount(len(rows))
        for index, edge in enumerate(rows):
            tick = resolved[edge.id]
            time_item = W.QTableWidgetItem(str(tick))
            time_item.setData(ROLE_EDGE, edge.id)
            time_item.setTextAlignment(QtCore.Qt.AlignCenter)
            self.table.setItem(index, 0, time_item)

            value_text = f"{float(edge.value):g}" if analog else str(int(round(float(edge.value))))
            value_item = W.QTableWidgetItem(value_text)
            value_item.setData(ROLE_EDGE, edge.id)
            value_item.setTextAlignment(QtCore.Qt.AlignCenter)
            value_item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable
                                | QtCore.Qt.ItemIsSelectable)
            value_item.setToolTip(f"{float(edge.value):g} V" if analog else "0 / 1")
            self.table.setItem(index, 1, value_item)

            relation = ("绝对" if edge.ref is None
                        else f"← {edge.ref} {_signed(edge.delay)}")
            relation_item = W.QTableWidgetItem(relation)
            relation_item.setData(ROLE_EDGE, edge.id)
            relation_item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
            relation_item.setToolTip(self._pattern.timebase.format(tick))
            self.table.setItem(index, 2, relation_item)
        self._loading = False
        self._refresh_warning()

    def _refresh_warning(self) -> None:
        problems = self._capability.check(self._pattern)
        self.warning.setText("；".join(problems))

    # ------------------------------------------------------------- handlers
    def _on_channel_changed(self, index: int) -> None:
        if self._loading:
            return
        channel_id = self.channel_box.itemData(index)
        if channel_id:
            self._channel_id = channel_id
            self._rebuild()

    def _on_selection(self) -> None:
        if self._loading:
            return
        edge_id = self.selected_edge()
        if edge_id:
            self.edgeSelected.emit(edge_id)

    def _on_item_changed(self, item) -> None:
        if self._loading or item is None:
            return
        edge_id = item.data(ROLE_EDGE)
        if not edge_id:
            return
        try:
            channel, _ = self._pattern.find_edge(edge_id)
            if item.column() == 0:
                self._pattern.move_edge(edge_id, int(item.text()))
            elif item.column() == 1:
                if channel.is_analog:
                    value = self._capability.quantize_voltage(float(item.text()))
                else:
                    value = int(item.text())
                self._pattern.set_edge_value(edge_id, value)
            else:
                return
        except (ValueError, PatternError) as exc:
            self.messageRaised.emit(str(exc) or "输入无效")
            self._rebuild()
            return
        self._rebuild()
        self.changed.emit()

    def _on_add(self) -> None:
        if not self._channel_id:
            return
        channel = self._pattern.channel(self._channel_id)
        resolved = self._pattern.resolve()
        rows = sorted((resolved[edge.id], edge) for edge in channel.edges)
        if rows:
            last_tick = rows[-1][0]
            last_value = float(rows[-1][1].value)
        else:
            last_tick = 0
            last_value = float(channel.initial_value)
        if channel.is_analog:
            low, high = self._capability.analog_range_v
            candidate = 0.0 if abs(last_value) > 1e-9 else min(1.0, high)
            value = self._capability.quantize_voltage(candidate)
            if abs(value - last_value) < 1e-9:
                value = self._capability.quantize_voltage(min(last_value + 1.0, high))
        else:
            value = 0 if int(round(last_value)) == 1 else 1
        step = max(self._pattern.window // 10, 1)
        tick = min(last_tick + step, self._pattern.window - 1)
        if tick <= last_tick:
            self.messageRaised.emit("窗口已满，先拉长窗口或减少翻转")
            return
        try:
            edge_id = self._pattern.add_edge(self._channel_id, tick, value)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._rebuild()
        self.select_edge(edge_id)
        self.changed.emit()

    def _on_remove(self) -> None:
        edge_id = self.selected_edge()
        if not edge_id:
            self.messageRaised.emit("先选中一行")
            return
        try:
            self._pattern.remove_edge(edge_id)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._rebuild()
        self.changed.emit()


def _signed(value) -> str:
    number = int(value)
    return f"+{number}" if number >= 0 else str(number)
