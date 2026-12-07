"""The timeline editor: step grid and edge table over the same document.

This is the second editor. It does not own data: every cell and every edge row is a
channel on a block, so an edit here writes straight back and the canvas follows.
The canvas's links are the same ``ref``/``delay`` pairs these rows show.
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from ..contracts import CELL_HOLD, CELL_MODES, EDGES, GRID
from . import theme
from .canvas import fmt_time


class TimelinePanel(QtWidgets.QWidget):
    """Step grid and edge table. Both views read and write the document."""

    cellEdited = QtCore.pyqtSignal(str, str, int, object, object)
    durationEdited = QtCore.pyqtSignal(str, str, int, float)
    edgeEdited = QtCore.pyqtSignal(str, str, object, str, float)
    bindingEdited = QtCore.pyqtSignal(str, str, str)
    patternEdited = QtCore.pyqtSignal(str, object, object)
    blockSelected = QtCore.pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._document = None
        self._mode = GRID
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)

        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("时序编辑")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        self.hint = QtWidgets.QLabel("")
        self.hint.setObjectName("faint")
        head.addWidget(self.hint)
        head.addStretch(1)
        head.addWidget(QtWidgets.QLabel("视图"))
        self.mode = QtWidgets.QComboBox()
        self.mode.addItem("步骤网格（µs 域）", GRID)
        self.mode.addItem("图案（ttl_pattern）", "pattern")
        self.mode.addItem("边沿表（ns 域）", EDGES)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        head.addWidget(self.mode)
        layout.addLayout(head)

        self.stack = QtWidgets.QStackedWidget()
        self.grid = QtWidgets.QTableWidget()
        self.grid.verticalHeader().setVisible(False)
        self.grid.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                                  | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.grid.cellChanged.connect(self._grid_changed)
        self.grid.itemSelectionChanged.connect(self._grid_selection)
        self.stack.addWidget(self.grid)

        self.edges = QtWidgets.QTableWidget()
        self.edges.verticalHeader().setVisible(False)
        self.edges.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked
                                   | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.edges.cellChanged.connect(self._edge_changed)
        self.edges.itemSelectionChanged.connect(self._edge_selection)
        self.stack.addWidget(self.edges)
        self.pattern_page = QtWidgets.QWidget()
        page = QtWidgets.QVBoxLayout(self.pattern_page)
        page.setContentsMargins(0, 0, 0, 0)
        self.pattern_hint = QtWidgets.QLabel("")
        self.pattern_hint.setObjectName("faint")
        page.addWidget(self.pattern_hint)
        self._editor = None
        self._editor_block = ""
        self.stack.addWidget(self.pattern_page)
        layout.addWidget(self.stack, 1)
        self._loading = False

    # ------------------------------------------------------------------ api
    def show_document(self, document):
        self._document = document
        self._fill_grid()
        self._fill_edges()
        self._update_hint()

    def _mode_changed(self):
        self._mode = self.mode.currentData()
        if self._mode == GRID:
            self.stack.setCurrentIndex(0)
        elif self._mode == "pattern":
            self.stack.setCurrentIndex(2)
            self._fill_pattern()
        else:
            self.stack.setCurrentIndex(1)
        self._update_hint()

    def _timing_block(self):
        if self._document is None:
            return None
        for block in self._document.blocks:
            if block.kind == "timing" and block.channels:
                return block
        return None

    def _fill_pattern(self):
        """Hand the grid to ctrl.ttl_pattern's editor: one model, one widget."""
        block = self._timing_block()
        if block is None:
            self.pattern_hint.setText("没有带通道的时序区域")
            return
        from .pattern_bridge import block_to_pattern, capability_for
        pattern = block_to_pattern(block)
        if pattern is None:
            self.pattern_hint.setText("这份时序表达不了图案（零长步或边沿冲突）")
            return
        if self._editor is None:
            from ctrl.ttl_pattern.widget import TTLPatternEditor
            # NOTE: passing a capability built from the block crashes the Qt process
            # (0xC0000409) with 32 channels; the generic preset renders. Fix pending.
            self._editor = TTLPatternEditor(pattern)
            self._editor.changed.connect(self._pattern_changed)
            self.pattern_page.layout().addWidget(self._editor, 1)
        else:
            self._editor.set_pattern(pattern)
        self._editor_block = block.id
        self.pattern_hint.setText(
            f"{block.name} · {len(pattern.channels)} 路 · 1 格 = {block.resolution_ns:g} ns"
            " · 这里改的就是「时序编辑」那份文档")

    def _pattern_changed(self):
        if self._editor is None or self._document is None:
            return
        block = self._document.block(self._editor_block)
        from .pattern_bridge import steps_from_pattern
        converted = steps_from_pattern(block, self._editor.pattern)
        if converted is None:
            return
        durations, values = converted
        self.patternEdited.emit(self._editor_block, durations, values)

    def _update_hint(self):
        if self._mode == GRID:
            self.hint.setText("与画布同一份文档：改一格，画布上对应通道的条跟着变")
        elif self._mode == "pattern":
            self.hint.setText("复用 ctrl/ttl_pattern 的编辑器：表格/信号两个视图，改完回到同一份文档")
        else:
            self.hint.setText("参考列就是画布上的连线；改这里，画布的线跟着变")

    def _fill_grid(self):
        self._loading = True
        rows = [row for row in self._document.timeline_rows() if row["channel"].kind == GRID]
        self.grid.setRowCount(0)          # drops the old cell widgets too
        self.grid.setRowCount(len(rows))
        steps = max((len(row["channel"].steps) for row in rows), default=0)
        self.grid.setColumnCount(4 + steps)
        self.grid.setHorizontalHeaderLabels(
            ["通道", "设备", "接设备", "初值"] + [f"第 {i + 1} 段" for i in range(steps)])
        self._grid_rows = rows
        devices = [block for block in self._document.blocks
                   if block.device_id and block.kind != "timing"]
        for index, row in enumerate(rows):
            channel = row["channel"]
            head = [(0, channel.name), (1, row["block_name"]), (3, str(channel.initial))]
            for column, text in head:
                item = QtWidgets.QTableWidgetItem(text)
                item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
                item.setData(QtCore.Qt.UserRole, (row["block_id"], channel.id, -1))
                self.grid.setItem(index, column, item)
            self.grid.setCellWidget(index, 2, self._binding_box(row, channel, devices))
            for step in range(steps):
                if step < len(channel.steps):
                    cell = channel.steps[step]
                    text = f"{cell.get('value', 0):g}"
                    mode = cell.get("mode", CELL_HOLD)
                    if mode != CELL_HOLD:
                        text += f"  {mode}"
                    item = QtWidgets.QTableWidgetItem(text)
                    item.setData(QtCore.Qt.UserRole, (row["block_id"], channel.id, step))
                    if float(cell.get("value", 0)):
                        item.setBackground(QtGui.QColor(channel.color))
                        item.setForeground(QtGui.QColor("#ffffff"))
                    item.setToolTip(f"{channel.name} 第 {step + 1} 段 · 模式 {mode}"
                                    f" · 时长 {fmt_time(channel.durations_ns[step])}")
                else:
                    item = QtWidgets.QTableWidgetItem("")
                    item.setFlags(QtCore.Qt.ItemIsEnabled)
                self.grid.setItem(index, 4 + step, item)
        self.grid.resizeColumnsToContents()
        # Cell widgets keep the width they were given; pin the column after the resize.
        self.grid.setColumnWidth(2, 176)
        self._loading = False
    def _binding_box(self, row, channel, devices):
        """Which registered device this line is plugged into. A human records it."""
        box = QtWidgets.QComboBox()
        box.addItem("未绑定", "")
        for device in devices:
            box.addItem(device.name, device.device_id)
        index = box.findData(channel.device_id) if channel.device_id else 0
        if index < 0:
            box.addItem(f"{channel.device_id}（不在方案里）", channel.device_id)
            index = box.count() - 1
        box.setCurrentIndex(index)
        box.setToolTip("这一路实际接到哪台已注册设备；接错线软件无法发现，只能由人保证")
        box.currentIndexChanged.connect(
            lambda _index, scope=row["block_id"], key=channel.id, widget=box:
            self._binding_chosen(scope, key, widget))
        return box
    def _binding_chosen(self, block_id, channel_id, box):
        if self._loading:
            return
        value = box.currentData() or ""
        # The edit rebuilds this table, so leave the combo's own signal first.
        QtCore.QTimer.singleShot(0, lambda: self.bindingEdited.emit(block_id, channel_id, value))

    def focus_channel(self, block_id):
        """Put the caret on the first row of a block, from the canvas menu."""
        if self._mode != GRID:
            self.mode.setCurrentIndex(0)
        for index, row in enumerate(getattr(self, "_grid_rows", [])):
            if row["block_id"] == block_id:
                self.grid.selectRow(index)
                item = self.grid.item(index, 0)
                if item is not None:
                    self.grid.scrollToItem(item)
                return

    def _fill_edges(self):
        self._loading = True
        rows = [row for row in self._document.timeline_rows() if row["channel"].kind == EDGES]
        self.edges.clear()
        self.edges.setRowCount(len(rows))
        self.edges.setColumnCount(6)
        self.edges.setHorizontalHeaderLabels(
            ["边沿", "设备", "绝对时刻 ns", "参考", "延时 ns", "跳变后"])
        self._edge_rows = rows
        for index, row in enumerate(rows):
            channel = row["channel"]
            values = [channel.name, row["block_name"],
                      "" if channel.at_ns is None else f"{channel.at_ns:g}",
                      channel.ref_channel, f"{channel.delay_ns:g}", f"{channel.value:g}"]
            for column, text in enumerate(values):
                item = QtWidgets.QTableWidgetItem(text)
                item.setData(QtCore.Qt.UserRole, (row["block_id"], channel.id, column))
                if column < 2:
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
                if column == 3:
                    item.setToolTip("画布上连到这条边沿的线；留空表示绝对时刻")
                self.edges.setItem(index, column, item)
        self.edges.resizeColumnsToContents()
        self._loading = False

    # --------------------------------------------------------------- events
    def _grid_changed(self, row, column):
        if self._loading or column < 4:
            return
        item = self.grid.item(row, column)
        if item is None or not item.data(QtCore.Qt.UserRole):
            return
        block_id, channel_id, step = item.data(QtCore.Qt.UserRole)
        if step < 0:
            return
        text = item.text().strip()
        mode = None
        for candidate in CELL_MODES:
            if text.endswith(candidate):
                mode = candidate
                text = text[: -len(candidate)].strip()
                break
        try:
            value = float(text)
        except ValueError:
            self.show_document(self._document)
            return
        self.cellEdited.emit(block_id, channel_id, step, value, mode)

    def _edge_changed(self, row, column):
        if self._loading or column < 2:
            return
        item = self.edges.item(row, column)
        if item is None:
            return
        block_id, channel_id, _ = item.data(QtCore.Qt.UserRole)
        channel = self._document.block(block_id).channel(channel_id)
        at_text = self.edges.item(row, 2).text().strip()
        ref_text = self.edges.item(row, 3).text().strip()
        delay_text = self.edges.item(row, 4).text().strip()
        try:
            at_ns = float(at_text) if at_text else None
            delay = float(delay_text) if delay_text else 0.0
        except ValueError:
            self.show_document(self._document)
            return
        if at_ns is not None and ref_text:
            # Both given: the reference wins, because that is what a link means.
            at_ns = None
        self.edgeEdited.emit(block_id, channel_id, at_ns, ref_text, delay)

    def _grid_selection(self):
        item = self.grid.currentItem()
        if item is not None and item.data(QtCore.Qt.UserRole):
            self.blockSelected.emit(item.data(QtCore.Qt.UserRole)[0])

    def _edge_selection(self):
        item = self.edges.currentItem()
        if item is not None and item.data(QtCore.Qt.UserRole):
            self.blockSelected.emit(item.data(QtCore.Qt.UserRole)[0])
