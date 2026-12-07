"""Table projection of a level pattern: one row per channel, one column per segment.

Digital cells are painted on/off and flip on click. Analog cells show the
voltage of that segment and are edited in place (double-click), snapped to the
device's precision. The duration row edits segment lengths; every later boundary
shifts with it, like a spreadsheet column width.
"""
from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets as W

from . import ui
from .capabilities import Capability
from .model import PatternError, TTLPattern

ROLE_VALUE = QtCore.Qt.UserRole
ROLE_CHANNEL = QtCore.Qt.UserRole + 1
ROLE_SEGMENT = QtCore.Qt.UserRole + 2
ROLE_KIND = QtCore.Qt.UserRole + 3


class _CellDelegate(W.QStyledItemDelegate):
    """Paint digital cells as on/off, edit durations and analog voltages."""

    def __init__(self, table, capability: Capability):
        super().__init__(table)
        self._capability = capability

    def paint(self, painter, option, index):
        value = index.data(ROLE_VALUE)
        kind = index.data(ROLE_KIND)
        if kind != "digital" or value is None:
            super().paint(painter, option, index)
            return
        channel = int(index.data(ROLE_CHANNEL) or 0)
        rect = option.rect
        painter.save()
        if float(value):
            painter.fillRect(rect, ui.channel_color(channel))
        else:
            painter.fillRect(rect, QtGui.QColor("white"))
        if option.state & W.QStyle.State_Selected:
            painter.setPen(ui.pen("#00bfff", 2))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
        painter.restore()

    def createEditor(self, parent, option, index):
        kind = index.data(ROLE_KIND)
        if kind == "duration":
            editor = W.QLineEdit(parent)
            editor.setValidator(QtGui.QIntValidator(1, 10 ** 9, editor))
            editor.setAlignment(QtCore.Qt.AlignCenter)
            return editor
        if kind == "analog":
            low, high = self._capability.analog_range_v
            editor = W.QLineEdit(parent)
            editor.setValidator(QtGui.QDoubleValidator(low, high, 6, editor))
            editor.setAlignment(QtCore.Qt.AlignCenter)
            return editor
        return None


class TTLTableView(W.QWidget):
    """Grid editor bound to one :class:`TTLPattern`."""

    changed = QtCore.pyqtSignal()
    messageRaised = QtCore.pyqtSignal(str)

    def __init__(self, pattern: TTLPattern, capability: Capability, parent=None):
        super().__init__(parent)
        self.setObjectName("TTLView")
        self._pattern = pattern
        self._capability = capability
        self._loading = False
        self._current_channel = pattern.channels[0].id if pattern.channels else ""
        self._build()

    # ------------------------------------------------------------------ api
    @property
    def pattern(self) -> TTLPattern:
        return self._pattern

    def set_pattern(self, pattern: TTLPattern) -> None:
        self._pattern = pattern
        if pattern.channels:
            self._current_channel = pattern.channels[0].id
        self._rebuild()

    def set_capability(self, capability: Capability) -> None:
        self._capability = capability
        self.table.setItemDelegate(_CellDelegate(self.table, capability))
        self._rebuild()

    def refresh(self) -> None:
        self._rebuild()

    @property
    def current_channel(self) -> str:
        return self._current_channel

    # ---------------------------------------------------------------- build
    def _build(self) -> None:
        root = W.QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)
        root.addLayout(self._build_toolbar())
        self.table = W.QTableWidget()
        self.table.setObjectName("TTLTable")
        self.table.setEditTriggers(W.QAbstractItemView.DoubleClicked
                                   | W.QAbstractItemView.SelectedClicked
                                   | W.QAbstractItemView.EditKeyPressed)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectItems)
        self.table.horizontalHeader().hide()
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.setItemDelegate(_CellDelegate(self.table, self._capability))
        root.addWidget(self.table, 1)
        self._rebuild()

    def _build_toolbar(self) -> W.QHBoxLayout:
        bar = ui.row_layout(6)
        bar.addWidget(ui.label("表格模式", "metric"))
        bar.addSpacing(8)
        bar.addWidget(ui.button("插入段", self._on_insert,
                                "在当前段前插入一个空段，后面整体右移"))
        bar.addWidget(ui.button("删除段", self._on_remove, "删除当前段，后面整体左移"))
        bar.addSpacing(8)
        bar.addWidget(ui.button("反转通道", self._on_invert, "数字通道电平整体取反"))
        bar.addWidget(ui.button("清空通道", self._on_clear, "删除该通道所有边沿"))
        bar.addStretch(1)
        self.metrics = ui.label("", "hint")
        bar.addWidget(self.metrics)
        return bar

    # -------------------------------------------------------------- rebuild
    def _rebuild(self) -> None:
        segments = self._pattern.segments()
        self._loading = True
        table = self.table
        table.clear()
        table.setColumnCount(1 + len(segments))
        table.setRowCount(3 + len(self._pattern.channels))

        unit = self._pattern.timebase.unit_label
        headers = ["段号", f"时长 ({unit})", f"起始 ({unit})"]
        for row, title in enumerate(headers):
            header = self._static(title, bold=True)
            header.setToolTip("时长 = 该段的 tick 数；起始 = 该段起点的绝对 tick（相对原点）")
            table.setItem(row, 0, header)
        for index, segment in enumerate(segments):
            column = index + 1
            number = self._static(str(index + 1))
            number.setToolTip(f"段 {index + 1}")
            table.setItem(0, column, number)
            duration = self._editable(str(segment["end"] - segment["start"]), "duration", index)
            duration.setToolTip(self._pattern.timebase.format(segment["end"] - segment["start"]))
            table.setItem(1, column, duration)
            table.setItem(2, column, self._static(str(segment["start"])))

        for index, channel in enumerate(self._pattern.channels):
            row = 3 + index
            name = self._static(channel.name or channel.id, bold=True)
            name.setToolTip(self._channel_tooltip(channel))
            name.setData(ROLE_CHANNEL, channel.id)
            table.setItem(row, 0, name)
            for segment_index, segment in enumerate(segments):
                value = float(segment["values"][channel.id])
                if channel.is_analog:
                    cell = self._analog_cell(value, index, segment_index)
                else:
                    cell = W.QTableWidgetItem("")
                    cell.setData(ROLE_VALUE, value)
                    cell.setData(ROLE_CHANNEL, index)
                    cell.setData(ROLE_SEGMENT, segment_index)
                    cell.setData(ROLE_KIND, "digital")
                    cell.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                table.setItem(row, segment_index + 1, cell)

        table.setColumnWidth(0, 148)
        table.horizontalHeader().setMinimumSectionSize(44)
        table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.Fixed)
        for column in range(1, len(segments) + 1):
            table.horizontalHeader().setSectionResizeMode(column, W.QHeaderView.Stretch)
        self._loading = False
        self._refresh_metrics()

    def _analog_cell(self, value: float, channel_index: int, segment: int) -> W.QTableWidgetItem:
        cell = W.QTableWidgetItem(f"{value:g}")
        cell.setTextAlignment(QtCore.Qt.AlignCenter)
        cell.setData(ROLE_VALUE, value)
        cell.setData(ROLE_CHANNEL, channel_index)
        cell.setData(ROLE_SEGMENT, segment)
        cell.setData(ROLE_KIND, "analog")
        cell.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable
                      | QtCore.Qt.ItemIsSelectable)
        cell.setForeground(QtGui.QBrush(QtGui.QColor(ui.INK)))
        cell.setToolTip(f"{value:g} V")
        return cell

    def _channel_tooltip(self, channel) -> str:
        if channel.is_analog:
            low, high = self._capability.analog_range_v
            return (f"{channel.id} · 模拟 · 初始 {float(channel.initial_value):g} V · "
                    f"范围 {low:g}..{high:g} V")
        return f"{channel.id} · 数字 · 初始电平 {int(channel.initial_value)}"

    def _refresh_metrics(self) -> None:
        totals = self._pattern.totals()
        self.metrics.setText(
            f"{totals['digital_count']} 数字 + {totals['analog_count']} 模拟 · "
            f"{len(self._pattern.segments())} 段 · {totals['edge_count']} 个边沿 · "
            f"窗口 {self._pattern.timebase.format(totals['window_ticks'])}")

    def _refresh_values(self) -> None:
        segments = self._pattern.segments()
        self._loading = True
        for index, channel in enumerate(self._pattern.channels):
            for segment_index, segment in enumerate(segments):
                item = self.table.item(3 + index, segment_index + 1)
                if item is None:
                    continue
                value = float(segment["values"][channel.id])
                item.setData(ROLE_VALUE, value)
                if channel.is_analog:
                    item.setText(f"{value:g}")
        self._loading = False
        self.table.viewport().update()
        self._refresh_metrics()

    # -------------------------------------------------------------- helpers
    @staticmethod
    def _static(text: str, bold: bool = False) -> W.QTableWidgetItem:
        item = W.QTableWidgetItem(text)
        item.setTextAlignment(QtCore.Qt.AlignCenter)
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        if bold:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
        return item

    def _editable(self, text: str, kind: str, segment: int) -> W.QTableWidgetItem:
        item = W.QTableWidgetItem(text)
        item.setTextAlignment(QtCore.Qt.AlignCenter)
        item.setData(ROLE_KIND, kind)
        item.setData(ROLE_SEGMENT, segment)
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable
                      | QtCore.Qt.ItemIsSelectable)
        return item

    def _current_segment(self) -> int:
        item = self.table.currentItem()
        segment = item.data(ROLE_SEGMENT) if item is not None else None
        return int(segment) if segment is not None else 0

    # ------------------------------------------------------------- handlers
    def _on_cell_clicked(self, row: int, column: int) -> None:
        item = self.table.item(row, column)
        if item is None:
            return
        if column == 0 and row >= 3:
            channel_id = item.data(ROLE_CHANNEL)
            if channel_id:
                self._current_channel = channel_id
            return
        kind = item.data(ROLE_KIND)
        if kind not in ("digital", "analog"):
            return
        channel = self._pattern.channels[int(item.data(ROLE_CHANNEL))]
        segment = int(item.data(ROLE_SEGMENT))
        self._current_channel = channel.id
        if kind == "analog":
            return  # analog values are edited in place, not toggled
        try:
            self._pattern.toggle_cell(channel.id, segment)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._refresh_values()
        self.changed.emit()

    def _on_item_changed(self, item: W.QTableWidgetItem) -> None:
        if self._loading or item is None:
            return
        kind = item.data(ROLE_KIND)
        if kind == "duration":
            self._on_duration_changed(item)
            return
        if kind == "analog":
            self._on_analog_changed(item)

    def _on_duration_changed(self, item: W.QTableWidgetItem) -> None:
        segment = int(item.data(ROLE_SEGMENT))
        try:
            value = int(item.text())
        except ValueError:
            self.messageRaised.emit("段时长必须是整数个 tick")
            self._rebuild()
            return
        try:
            self._pattern.set_segment_length(segment, value)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            self._rebuild()
            return
        self._rebuild()
        self.changed.emit()

    def _on_analog_changed(self, item: W.QTableWidgetItem) -> None:
        channel = self._pattern.channels[int(item.data(ROLE_CHANNEL))]
        segment = int(item.data(ROLE_SEGMENT))
        try:
            raw = float(item.text())
        except ValueError:
            self.messageRaised.emit("电压必须是数字")
            self._refresh_values()
            return
        value = self._capability.quantize_voltage(raw)
        try:
            self._pattern.set_cell(channel.id, segment, value)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            self._refresh_values()
            return
        self._refresh_values()
        self.changed.emit()

    def _on_insert(self) -> None:
        try:
            self._pattern.insert_segment(self._current_segment())
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._rebuild()
        self.changed.emit()

    def _on_remove(self) -> None:
        try:
            self._pattern.remove_segment(self._current_segment())
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._rebuild()
        self.changed.emit()

    def _on_invert(self) -> None:
        try:
            self._pattern.invert_channel(self._current_channel)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._rebuild()
        self.changed.emit()

    def _on_clear(self) -> None:
        try:
            self._pattern.clear_channel(self._current_channel)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._rebuild()
        self.changed.emit()
