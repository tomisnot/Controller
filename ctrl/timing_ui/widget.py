"""The DAQ editor: narrow lanes, the interval is the object, parameters on hover."""
from __future__ import annotations

import hashlib

from PyQt5 import QtCore, QtGui, QtWidgets

from .compile import level_at, to_pattern
from .blocks import build_block
from .model import AO, DO, DaqError, Interval, Plan

ROW_H = 26          # preferred height; lanes stretch to fill the window
MIN_ROW = 18
HEADER_W = 148
RULER_H = 30
BAR_H = 18
PAD = 10
EDGE_GRIP = 6
SNAP_PX = 10          # how close an edge must be, in pixels, to grab it
GRID_PX = 4
MIN_VIEW_NS = 5_000.0

ACCENT = "#3b82f6"
TEXT = "#23262b"
MUTED = "#8b93a1"
GRID = "#eef0f3"
HEADER_BG = "#f7f8fa"
LANE_ALT = "#fbfcfd"

PALETTE = ["#e06c75", "#5b8def", "#4a9d5f", "#c99a2e", "#a86bd6", "#2fa3ad",
           "#c07a3e", "#6b8e7f", "#9b6bd0", "#3f9ad6"]


def colour_for(line_id):
    digest = hashlib.sha256(line_id.encode()).hexdigest()
    return PALETTE[int(digest[:4], 16) % len(PALETTE)]


def fmt_ns(value):
    if abs(value) >= 1e6:
        return f"{value / 1e6:g} ms"
    if abs(value) >= 1e3:
        return f"{value / 1e3:g} µs"
    return f"{value:g} ns"


def fmt_us(value_ns):
    value = value_ns / 1000.0
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.3f}".rstrip("0").rstrip(".")


def _text(value):
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f"{value:g}"


def _nice_step(span_ns, width):
    import math
    target = span_ns / max(3.0, width / 110.0)
    step = 10 ** max(0, int(math.floor(math.log10(max(1e-9, target)))))
    while step < target:
        step *= 10.0
    for factor in (5.0, 2.0, 1.0):
        if step / factor >= target:
            return step / factor
    return step


class BlockPopup(QtWidgets.QFrame):
    """A channel header's device block. Leave it and it is gone."""

    changed = QtCore.pyqtSignal(str, str, float)
    editRequested = QtCore.pyqtSignal(str)

    def __init__(self, line, parent=None, factory=None):
        super().__init__(parent)
        self.setObjectName("daqPopup")
        self.setStyleSheet("QFrame#daqPopup { background:#ffffff; border:1px solid #d9dee5;"
                           " border-radius:8px; }"
                           "QLabel#daqPopupTitle { font-size:13px; font-weight:600; color:#23262b; }"
                           "QLabel#deviceBlockLabel { color:#5b6472; font-size:12px; }"
                           "QLabel#deviceBlockUnit { color:#8b93a1; font-size:12px; }"
                           "QLabel#deviceBlockNote { color:#5b6472; font-size:12px; }"
                           "QLineEdit#deviceBlockField { border:1px solid #dfe3e8; border-radius:4px;"
                           " padding:2px 4px; font-size:12px; }"
                           "QPushButton#deviceBlockLink { border:none; background:transparent;"
                           " color:#2f6fd0; text-align:left; font-weight:600; padding:0; }"
                           "QPushButton#deviceBlockLink:hover { color:#1c4f9c; }"
                           "QPushButton#deviceBlockButton { border:1px solid #d8dce2; border-radius:5px;"
                           " padding:3px 10px; font-size:12px; background:#fbfbfc; }")
        self._line_id = line.id
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(10, 8, 10, 8)
        box.setSpacing(6)
        title = QtWidgets.QLabel(line.device.label)
        title.setObjectName("daqPopupTitle")
        box.addWidget(title)
        values = {item.key: item.value for item in line.device.params}
        self.block = build_block(line.device, values, self, factory)
        self.block.changed.connect(self.changed)
        self.block.editRequested.connect(self.editRequested)
        box.addWidget(self.block)
        self.adjustSize()




class EdgePopup(QtWidgets.QFrame):
    """One edge's relation: follow another edge plus a delay, or freeze to a time."""

    applied = QtCore.pyqtSignal(str, str, float)
    frozen = QtCore.pyqtSignal(str, float)

    def __init__(self, plan, edge_id, parent=None):
        super().__init__(parent)
        self.setObjectName("daqPopup")
        self._edge_id = edge_id
        times = plan.resolve()
        edge = plan.edge(edge_id)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        title = QtWidgets.QLabel(f"{edge_id} · {fmt_ns(times[edge_id])}")
        title.setObjectName("daqPopupTitle")
        layout.addWidget(title)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QtWidgets.QLabel("参考"))
        self._ref = QtWidgets.QComboBox()
        self._ref.addItem("绝对时刻", "")
        self._ref.addItem("T0", "t0")
        for line in plan.lines:
            for other in line.edges:
                if other.id == edge_id:
                    continue
                self._ref.addItem(f"{line.label} · {other.id}", other.id)
        row.addWidget(self._ref)
        layout.addLayout(row)
        delay_row = QtWidgets.QHBoxLayout()
        delay_row.addWidget(QtWidgets.QLabel("延时"))
        self._delay = QtWidgets.QDoubleSpinBox()
        self._delay.setDecimals(3)
        self._delay.setRange(-1e9, 1e9)
        self._delay.setSuffix(" µs")
        delay_row.addWidget(self._delay)
        layout.addLayout(delay_row)
        time_row = QtWidgets.QHBoxLayout()
        time_row.addWidget(QtWidgets.QLabel("时刻"))
        self._time = QtWidgets.QDoubleSpinBox()
        self._time.setDecimals(3)
        self._time.setRange(0, 1e9)
        self._time.setSuffix(" µs")
        time_row.addWidget(self._time)
        layout.addLayout(time_row)
        buttons = QtWidgets.QHBoxLayout()
        apply_button = QtWidgets.QPushButton("用参考")
        freeze_button = QtWidgets.QPushButton("改成绝对")
        apply_button.setObjectName("daqButton")
        freeze_button.setObjectName("daqButton")
        buttons.addWidget(apply_button)
        buttons.addWidget(freeze_button)
        layout.addLayout(buttons)
        self._ref.currentIndexChanged.connect(self._sync)
        apply_button.clicked.connect(self._apply)
        freeze_button.clicked.connect(self._freeze)
        self._sync()

    def _sync(self):
        self._enabled = bool(self._ref.currentData())
        self._delay.setEnabled(self._enabled)
        self._time.setEnabled(not self._enabled)

    def _apply(self):
        self.applied.emit(self._edge_id, self._ref.currentData() or "",
                          self._delay.value() * 1000.0)

    def _freeze(self):
        self.frozen.emit(self._edge_id, self._time.value() * 1000.0)


class DaqCanvas(QtWidgets.QWidget):
    """Narrow lanes. Hover a lane for its knobs, click a bar to edit its ends."""

    planEdited = QtCore.pyqtSignal(object)
    problemRaised = QtCore.pyqtSignal(str)
    hoverTime = QtCore.pyqtSignal(float)
    selectionChanged = QtCore.pyqtSignal(str, int)
    viewChanged = QtCore.pyqtSignal(float, float)
    deviceRequested = QtCore.pyqtSignal(str)
    edgeRequested = QtCore.pyqtSignal(str)
    deviceEditRequested = QtCore.pyqtSignal(str)

    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self._plan = plan
        self._drag = None
        self._hover = None
        self._selected = ("", -1)
        self._snap = None
        self._view_start = 0.0
        self._view_span = float(plan.span_ns)
        self._popup = None
        self._popup_line = ""
        self._mode = "bars"
        self._grid_hover = None
        self._ends = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMinimumWidth(HEADER_W + 320)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._check_popup)
        self._fit_height()

    # -- contract ---------------------------------------------------------- #
    def plan(self):
        return self._plan

    def selection(self):
        return self._selected

    def view(self):
        return self._view_start, self._view_span

    def set_plan(self, plan):
        self._plan = plan
        self._selected = ("", -1)
        self._drag = None
        self._snap = None
        self._view_start = 0.0
        self._view_span = float(plan.span_ns)
        self._hide_ends()
        self._close_popup()
        self._fit_height()
        self.update()
        self.selectionChanged.emit("", -1)
        self.viewChanged.emit(self._view_start, self._view_span)

    # -- view -------------------------------------------------------------- #
    def _floor(self):
        return max(1.0, float(self._plan.resolution_ns) * 4)

    def zoom(self, factor, anchor_ns=None):
        floor = self._floor()
        span = max(floor, min(float(self._plan.span_ns), self._view_span / factor))
        anchor = self._view_start + self._view_span / 2 if anchor_ns is None else anchor_ns
        ratio = (anchor - self._view_start) / max(1e-9, self._view_span)
        self.set_view(anchor - ratio * span, span)

    def set_view(self, start, span):
        floor = self._floor()
        span = max(floor, min(float(self._plan.span_ns), span))
        start = max(0.0, min(start, self._plan.span_ns - span))
        self._view_start, self._view_span = start, span
        self.update()
        self.viewChanged.emit(start, span)

    def fit(self):
        self.set_view(0.0, float(self._plan.span_ns))

    # -- geometry ---------------------------------------------------------- #
    def _track(self):
        return QtCore.QRectF(HEADER_W, RULER_H, max(10.0, self.width() - HEADER_W - PAD),
                             max(10.0, self.height() - RULER_H))

    def _time_to_x(self, time_ns):
        track = self._track()
        return track.left() + ((time_ns - self._view_start) / max(1e-9, self._view_span)
                               ) * track.width()

    def _x_to_time(self, x):
        track = self._track()
        ratio = (x - track.left()) / max(1.0, track.width())
        return max(0.0, min(self._plan.span_ns, self._view_start + ratio * self._view_span))

    def _row_height(self):
        count = max(1, len(self._plan.lines))
        available = self.height() - RULER_H - PAD
        return max(MIN_ROW, available / count)

    def _row_top(self, index):
        return RULER_H + index * self._row_height()

    def _row_at(self, y):
        if y < RULER_H:
            return -1
        index = int((y - RULER_H) // max(1.0, self._row_height()))
        return index if 0 <= index < len(self._plan.lines) else -1

    def _bar_rect(self, index, interval):
        row_h = self._row_height()
        bar_h = max(8.0, row_h * 0.62)   # capsules breathe with the lane
        top = self._row_top(index) + (row_h - bar_h) / 2
        left = self._time_to_x(interval.start_ns)
        right = self._time_to_x(interval.end_ns)
        return QtCore.QRectF(left, top, max(2.0, right - left), bar_h)

    def _fit_height(self):
        self.setMinimumHeight(RULER_H + len(self._plan.lines) * MIN_ROW + PAD)

    def _snap_edges(self, exclude=None):
        """Every edge an interval can line up with: bar heads, bar tails, the ends."""
        times = self._plan.resolve()
        edges = [0.0, float(self._plan.span_ns)]
        for line in self._plan.lines:
            for edge in line.edges:
                edges.append(times[edge.id])
        return edges

    def _snap_value(self, value, exclude=None):
        """Pull a time onto a nearby edge; the grid is the fallback, coarser."""
        width = max(1.0, self._track().width())
        tolerance = self._view_span * SNAP_PX / width
        best, gap = None, tolerance
        for edge in self._snap_edges(exclude):
            delta = abs(edge - value)
            if delta < gap:
                best, gap = edge, delta
        if best is not None:
            return best, (best if abs(best - value) > 1e-9 else None)
        # No capsule edge nearby: fall back to the grid, with a tighter zone.
        grid = round(value / self._plan.resolution_ns) * self._plan.resolution_ns
        if abs(grid - value) < self._view_span * GRID_PX / width:
            return grid, (grid if abs(grid - value) > 1e-9 else None)
        return value, None

    # -- grid (table) mode -------------------------------------------------- #
    def set_mode(self, mode):
        self._mode = mode if mode in ("bars", "grid", "signal") else "bars"
        self._hover = None
        self._grid_hover = None
        if self._mode != "bars":
            self._hide_ends()
        self.update()

    def set_grid(self, value):
        self.set_mode("grid" if value else "bars")

    def grid_mode(self):
        return self._mode == "grid"

    def mode(self):
        return self._mode

    def _boundaries(self):
        """The table columns: every interval edge, plus the ends."""
        return self._plan.boundaries()

    def _column_width(self):
        count = max(1, len(self._boundaries()) - 1)
        return max(2.0, (self.width() - HEADER_W - PAD) / count)

    def _column_x(self, index):
        return HEADER_W + index * self._column_width()

    def _column_at(self, x):
        width = self._column_width()
        index = int((x - HEADER_W) // max(1.0, width))
        return max(0, min(index, len(self._boundaries()) - 2))

    def _column_rect(self, index):
        width = self._column_width()
        left = self._column_x(index)
        return QtCore.QRectF(left, RULER_H, width, self.height() - RULER_H)

    def _edit_column(self, index):
        """Type a column duration: the columns after it shift, bars follow."""
        edges = self._boundaries()
        if not 0 <= index < len(edges) - 1:
            return
        edit = QtWidgets.QLineEdit(self)
        edit.setObjectName("daqEndValue")
        edit.setAlignment(QtCore.Qt.AlignCenter)
        edit.setText(fmt_us(edges[index + 1] - edges[index]))
        x = self._column_x(index)
        edit.setGeometry(int(x), 4, int(max(40.0, self._column_width())), 22)
        edit.show()
        edit.setFocus()
        edit.selectAll()
        edit.editingFinished.connect(lambda: self._commit_column(index, edit))

    def _commit_column(self, index, edit):
        text = edit.text().strip()
        edit.deleteLater()
        try:
            value = float(text) * 1000.0
        except ValueError:
            self.problemRaised.emit("列时长需要数值（µs）")
            return
        try:
            self._emit(self._plan.with_column(index, value))
        except DaqError as exc:
            self.problemRaised.emit(exc.message)

    def _edge_at(self, index, time_ns):
        """The edge of this line nearest to the cursor, if it is close enough."""
        line = self._plan.lines[index]
        times = self._plan.resolve()
        tolerance = self._view_span * EDGE_GRIP / max(1.0, self._track().width())
        best, gap = None, tolerance
        for edge in line.edges:
            delta = abs(times[edge.id] - time_ns)
            if delta <= gap:
                best, gap = edge.id, delta
        return best

    def _cell_at(self, index, time_ns):
        edges = self._boundaries()
        for left, right in zip(edges, edges[1:]):
            if left <= time_ns < right:
                return left, right
        return edges[-2], edges[-1]

    def set_cell(self, line_id, start_ns, end_ns, on):
        try:
            self._emit(self._plan.with_cell(line_id, start_ns, end_ns, on))
        except DaqError as exc:
            self.problemRaised.emit(exc.message)

    # -- parameters on hover ----------------------------------------------- #
    def _open_popup(self, line, anchor=None):
        """Anchor it to the lane, so the mouse can travel into it and click."""
        if self._popup is not None and self._popup_line == line.id:
            return
        self._close_popup()
        if line.device is None:
            return
        self._popup = BlockPopup(line, self, getattr(self, "block_factory", None))
        self._popup.changed.connect(self._param_changed)
        self._popup.editRequested.connect(self.deviceEditRequested)
        self._popup.adjustSize()
        index = self._plan.lines.index(line)
        left = int(HEADER_W + 10)
        top = int(self._row_top(index) + 2)
        if top + self._popup.height() > self.height() - 4:
            top = int(max(RULER_H + 4, self._row_top(index) - self._popup.height() - 2))
        self._popup.move(left, top)
        self._popup.show()
        self._popup.raise_()
        self._popup_line = line.id
        self._popup_row = index
        self._timer.start()

    def _close_popup(self):
        if self._popup is not None:
            self._popup.hide()
            self._popup.deleteLater()
            self._popup = None
            self._popup_line = ""
        self._timer.stop()

    def _check_popup(self):
        if self._popup is None:
            self._timer.stop()
            return
        point = self.mapFromGlobal(QtGui.QCursor.pos())
        inside = self._popup.geometry().contains(point)
        same_lane = (self._row_at(point.y()) == getattr(self, "_popup_row", -2)
                     and point.x() < HEADER_W + 10)
        if not inside and not same_lane:
            self._close_popup()

    def popup_for(self, line_id, global_pos):
        """Also used by contributors: drop the knobs where the change happened."""
        line = self._plan.line(line_id)
        if line is not None:
            anchor = self.mapFromGlobal(global_pos)
            self._open_popup(line, anchor)

    def _param_changed(self, line_id, key, value):
        try:
            self._emit(self._plan.with_param(line_id, key, value), keep=self._selected)
        except DaqError as exc:
            self.problemRaised.emit(exc.message)

    # -- ends (head / tail / body) ----------------------------------------- #
    def _build_ends(self):
        self._hide_ends()
        if not self._selected[0] or self._selected[1] < 0:
            return
        for key in ("head", "body", "tail"):
            row = QtWidgets.QFrame(self)
            row.setObjectName("daqEnd")
            row.setAttribute(QtCore.Qt.WA_StyledBackground, True)
            row.setAutoFillBackground(False)
            row.setStyleSheet("QFrame { background: transparent; border: none; }")
            layout = QtWidgets.QHBoxLayout(row)
            layout.setContentsMargins(4, 0, 3, 0)
            layout.setSpacing(2)
            edit = QtWidgets.QLineEdit("")
            edit.setObjectName("daqEndValue")
            edit.setFixedWidth(66)
            edit.setFrame(False)
            edit.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            unit = QtWidgets.QLabel("µs")
            unit.setObjectName("daqEndUnit")
            layout.addWidget(edit)
            layout.addWidget(unit)
            row.setFixedHeight(18)
            row.setFixedWidth(92)
            edit.editingFinished.connect(lambda key=key: self._commit_end(key))
            row.show()
            self._ends[key] = {"frame": row, "edit": edit}
        self._place_ends()

    def _hide_ends(self):
        for item in self._ends.values():
            item["frame"].hide()
            item["frame"].deleteLater()
        self._ends = {}

    def _place_ends(self):
        line_id, position = self._selected
        if not self._ends or not line_id or position < 0:
            return
        line = self._plan.line(line_id)
        items = line.sorted_intervals()
        if position >= len(items):
            return
        item = items[position]
        index = self._plan.lines.index(line)
        rect = self._bar_rect(index, item)
        head = self._ends["head"]["frame"]
        body = self._ends["body"]["frame"]
        tail = self._ends["tail"]["frame"]
        gap = 10
        track = self._track()
        anchors = (rect.left(), rect.center().x(), rect.right())
        widths = (head.width(), body.width(), tail.width())
        lefts = [anchor - width / 2 for anchor, width in zip(anchors, widths)]
        straight = (lefts[0] + widths[0] + gap <= lefts[1]
                    and lefts[1] + widths[1] + gap <= lefts[2])
        if not straight:
            total = sum(widths) + gap * 2
            start = rect.center().x() - total / 2
            start = max(track.left() + 4, min(start, track.right() - total - 4))
            lefts = [start, start + widths[0] + gap,
                     start + widths[0] + widths[1] + gap * 2]
        self._ends_straight = straight
        top = rect.top() - 26
        if top < RULER_H + 4:
            top = rect.bottom() + 6
        for frame, left in zip((head, body, tail), lefts):
            frame.move(int(left), int(top))
            frame.raise_()
        for key, value in (("head", item.start_ns), ("tail", item.end_ns),
                           ("body", item.end_ns - item.start_ns)):
            edit = self._ends[key]["edit"]
            edit.blockSignals(True)
            edit.setText(_text(round(value / 1000.0, 3)))
            edit.blockSignals(False)
        self._ends_anchor = rect

    def _commit_end(self, key):
        line_id, position = self._selected
        if not line_id or position < 0 or key not in self._ends:
            return
        line = self._plan.line(line_id)
        items = line.sorted_intervals()
        if position >= len(items):
            return
        item = items[position]
        try:
            value = float(self._ends[key]["edit"].text())
        except ValueError:
            self._place_ends()
            return
        start, end = item.start_ns, item.end_ns
        if key == "head":
            start = value * 1000.0
        elif key == "tail":
            end = value * 1000.0
        else:
            end = start + value * 1000.0
        try:
            updated = self._plan.with_interval_moved(line_id, position, start, end)
        except DaqError as exc:
            self.problemRaised.emit(exc.message)
            self._place_ends()
            return
        self._emit(updated, keep=(line_id, position))

    # -- painting ---------------------------------------------------------- #
    def paintEvent(self, event):
        try:
            self._paint_all(event)
        except Exception:
            import traceback
            traceback.print_exc()

    def _paint_all(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor("#ffffff"))
        self._paint_grid(painter)
        painter.fillRect(QtCore.QRectF(0, 0, HEADER_W, self.height()),
                         QtGui.QColor(HEADER_BG))
        painter.fillRect(QtCore.QRectF(0, 0, self.width(), RULER_H),
                         QtGui.QColor("#fbfbfc"))
        for index, line in enumerate(self._plan.lines):
            self._paint_lane(painter, index, line)
        self._paint_ends(painter)
        self._paint_overlay(painter)
        self._paint_ruler(painter)
        painter.setPen(QtGui.QPen(QtGui.QColor(GRID), 1))
        painter.drawLine(QtCore.QPointF(HEADER_W, RULER_H),
                         QtCore.QPointF(HEADER_W, self.height()))

    def _paint_grid(self, painter):
        track = self._track()
        step = _nice_step(self._view_span, track.width())
        first = int(self._view_start // step) * step
        painter.setPen(QtGui.QPen(QtGui.QColor(GRID), 1))
        value = first
        while value <= self._view_start + self._view_span:
            if value >= self._view_start:
                x = self._time_to_x(value)
                painter.drawLine(QtCore.QPointF(x, RULER_H),
                                 QtCore.QPointF(x, self.height()))
            value += step

    def _paint_ruler(self, painter):
        track = self._track()
        font = QtGui.QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        if self._mode == "grid":
            edges = self._boundaries()
            width = self._column_width()
            font.setPixelSize(9)
            painter.setFont(font)
            for index, (left, right) in enumerate(zip(edges, edges[1:])):
                x = self._column_x(index)
                painter.setPen(QtGui.QPen(QtGui.QColor("#e3e6ea"), 1))
                painter.drawLine(QtCore.QPointF(x, RULER_H - 7),
                                 QtCore.QPointF(x, RULER_H))
                if width < 26:
                    continue
                painter.setPen(QtGui.QColor(MUTED))
                painter.drawText(QtCore.QRectF(x + 2, 8, width - 4, 14),
                                 QtCore.Qt.AlignHCenter or QtCore.Qt.AlignLeft,
                                 fmt_ns(right - left))
            return
        step = _nice_step(self._view_span, track.width())
        value = int(self._view_start // step) * step
        while value <= self._view_start + self._view_span:
            if value >= self._view_start:
                x = self._time_to_x(value)
                painter.setPen(QtGui.QPen(QtGui.QColor("#cfd4db"), 1))
                painter.drawLine(QtCore.QPointF(x, RULER_H - 7),
                                 QtCore.QPointF(x, RULER_H))
                painter.setPen(QtGui.QColor(MUTED))
                painter.drawText(QtCore.QRectF(x - 42, 6, 84, 16),
                                 QtCore.Qt.AlignHCenter, fmt_ns(value))
            value += step


    def _paint_lane(self, painter, index, line):
        top = self._row_top(index)
        if getattr(self, "_header_hover", None) == index:
            painter.fillRect(QtCore.QRectF(0, top, HEADER_W - 2, self._row_height()),
                             QtGui.QColor("#eaf1ff"))
            painter.fillRect(QtCore.QRectF(0, top, 3, self._row_height()),
                             QtGui.QColor("#3b82f6"))
        if index % 2 == 1:
            painter.fillRect(QtCore.QRectF(HEADER_W, top, self.width() - HEADER_W, self._row_height()),
                             QtGui.QColor(LANE_ALT))
        colour = QtGui.QColor(colour_for(line.id))
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(QtCore.QRectF(10, top + self._row_height() / 2 - 3, 6, 6), 3, 3)
        font = QtGui.QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(TEXT))
        name = line.device.label if line.device else line.label
        painter.drawText(QtCore.QRectF(20, top, HEADER_W - 32, self._row_height()),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, name)
        painter.setPen(QtGui.QPen(QtGui.QColor("#f0f2f5"), 1))
        painter.drawLine(QtCore.QPointF(0, top + self._row_height()),
                         QtCore.QPointF(self.width(), top + self._row_height()))
        if self._mode == "grid":
            self._paint_cells(painter, index, line)
            return
        if self._mode == "signal":
            self._paint_signal(painter, index, line)
            return
        for position, interval in enumerate(line.sorted_intervals()):
            rect = self._bar_rect(index, interval)
            selected = self._selected == (line.id, position)
            hovered = self._hover == (line.id, position)
            fill = QtGui.QColor(colour)
            fill.setAlpha(70 if selected else 46 if hovered else 32)
            painter.setPen(QtGui.QPen(colour, 1.6 if selected else 1.0))
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 4, 4)
            if rect.width() > 70:
                small = QtGui.QFont(self.font())
                small.setPixelSize(10)
                painter.setFont(small)
                painter.setPen(QtGui.QColor(colour.darker(125)))
                painter.drawText(rect.adjusted(6, 0, -4, 0),
                                 QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                                 fmt_ns(interval.end_ns - interval.start_ns))

    def _paint_signal(self, painter, index, line):
        """Level trace: high while the line is on, low while off. Same data, drawn as a signal."""
        top = self._row_top(index)
        high = top + 5
        low = top + self._row_height() - 7
        colour = QtGui.QColor(colour_for(line.id))
        path = QtGui.QPainterPath()
        value = float(line.initial)
        start_x = self._time_to_x(0.0)
        path.moveTo(start_x, high if value else low)
        for window in line.sorted_intervals():
            x1 = self._time_to_x(window.start_ns)
            x2 = self._time_to_x(window.end_ns)
            path.lineTo(x1, high if value else low)
            path.lineTo(x1, high if window.value else low)
            path.lineTo(x2, high if window.value else low)
            path.lineTo(x2, high if line.initial else low)
            value = float(line.initial)
        path.lineTo(self._time_to_x(float(self._plan.span_ns)),
                    high if line.initial else low)
        painter.setPen(QtGui.QPen(colour, 1.6))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawPath(path)
        # tint the on-stretches so the rhythm reads at a glance
        fill = QtGui.QColor(colour)
        fill.setAlpha(26)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(fill)
        for window in line.sorted_intervals():
            x1 = self._time_to_x(window.start_ns)
            x2 = self._time_to_x(window.end_ns)
            if x2 - x1 < 1:
                continue
            painter.drawRect(QtCore.QRectF(x1, high, x2 - x1, low - high))

    def _paint_cells(self, painter, index, line):
        """One cell per column: filled means on. This is the table, on the same rows."""
        top = self._row_top(index)
        colour = QtGui.QColor(colour_for(line.id))
        edges = self._boundaries()
        width = self._column_width()
        for index, (left, right) in enumerate(zip(edges, edges[1:])):
            x1 = self._column_x(index)
            rect = QtCore.QRectF(x1, top + 1, max(1.0, width), self._row_height() - 2)
            if x1 > self.width():
                break
            level = level_at(line, self._plan, (left + right) / 2)
            on = abs(level - line.initial) > 1e-9
            if on:
                painter.setPen(QtGui.QPen(colour, 1.0))
                painter.setBrush(QtGui.QColor(colour).lighter(178))
                painter.drawRect(rect.adjusted(0.5, 2, -0.5, -2))
            else:
                painter.setPen(QtGui.QPen(QtGui.QColor("#eceff3"), 1))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.drawRect(rect.adjusted(0.5, 2, -0.5, -2))
            if self._grid_hover == (line.id, index):
                painter.setPen(QtGui.QPen(QtGui.QColor(ACCENT), 1.4))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.drawRect(rect.adjusted(0.5, 2, -0.5, -2))

    def _paint_ends(self, painter):
        if not self._ends or not hasattr(self, "_ends_anchor"):
            return
        rect = self._ends_anchor
        colour = QtGui.QColor(ACCENT)
        head = self._ends["head"]["frame"]
        body = self._ends["body"]["frame"]
        tail = self._ends["tail"]["frame"]
        # Paint the frames ourselves: the app stylesheet keeps QFrame from drawing.
        for frame in (head, body, tail):
            if not frame.isVisible():
                continue
            painter.setPen(QtGui.QPen(QtGui.QColor("#aeb8c6"), 1.2))
            painter.setBrush(QtGui.QColor(255, 255, 255, 252))
            painter.drawRoundedRect(QtCore.QRectF(frame.geometry()).adjusted(-2, -2, 2, 2),
                                    7, 7)
        above = head.y() < rect.top()
        for frame, x in ((head, rect.left()), (body, rect.center().x()),
                         (tail, rect.right())):
            if not frame.isVisible():
                continue
            origin = QtCore.QPointF(frame.x() + frame.width() / 2,
                                    frame.y() + frame.height() if above else frame.y())
            anchor = QtCore.QPointF(x, rect.top() if above else rect.bottom())
            painter.setPen(QtGui.QPen(QtGui.QColor("#6d788a"), 1.4))
            painter.setBrush(QtGui.QColor("#6d788a"))
            painter.drawEllipse(anchor, 2.2, 2.2)
            if getattr(self, "_ends_straight", False):
                painter.drawLine(origin, anchor)
            else:
                elbow = QtCore.QPointF(origin.x(), (origin.y() + anchor.y()) / 2)
                painter.drawPolyline(QtGui.QPolygonF([
                    origin, elbow, QtCore.QPointF(anchor.x(), elbow.y()), anchor]))
        painter.setPen(QtGui.QPen(colour, 1, QtCore.Qt.DotLine))
        painter.drawLine(rect.topLeft(), rect.topRight())

    def _paint_overlay(self, painter):
        if self._snap is None:
            return
        x = self._time_to_x(self._snap)
        painter.setPen(QtGui.QPen(QtGui.QColor(ACCENT), 1, QtCore.Qt.DashLine))
        painter.drawLine(QtCore.QPointF(x, RULER_H), QtCore.QPointF(x, self.height()))

    # -- mouse ------------------------------------------------------------- #
    def wheelEvent(self, event):
        over_axis = event.x() >= HEADER_W
        if over_axis or event.modifiers() & QtCore.Qt.ControlModifier:
            anchor = self._x_to_time(max(event.x(), HEADER_W + 1))
            self.zoom(1.25 if event.angleDelta().y() > 0 else 0.8, anchor)
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        try:
            self._press(event)
        except Exception:
            import traceback
            traceback.print_exc()

    def _press(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return super().mousePressEvent(event)
        if event.y() < RULER_H:
            return
        index = self._row_at(event.y())
        if index < 0:
            return
        line = self._plan.lines[index]
        if event.x() < HEADER_W:
            self._open_popup(line)
            return
        time_ns = self._x_to_time(event.x())
        if self._mode == "signal":
            edge_id = self._edge_at(index, time_ns)
            if edge_id:
                self.edgeRequested.emit(edge_id)
                return
        if self._mode == "grid":
            column = self._column_at(event.x())
            edges = self._boundaries()
            start, end = edges[column], edges[column + 1]
            on = abs(level_at(line, self._plan, (start + end) / 2) - line.initial) < 1e-9
            self.set_cell(line.id, start, end, on)
            return
        tolerance = self._view_span * EDGE_GRIP / max(1.0, self._track().width())
        for position, interval in enumerate(line.sorted_intervals()):
            if abs(time_ns - interval.start_ns) <= tolerance:
                self._begin("left", index, position)
                return
            if abs(time_ns - interval.end_ns) <= tolerance:
                self._begin("right", index, position)
                return
            if interval.start_ns <= time_ns <= interval.end_ns:
                self._select(line.id, position)
                self._drag = {"mode": "move", "line": index, "position": position,
                              "offset": time_ns - interval.start_ns, "ghost": None}
                return
        self._select(line.id, -1)
        self._drag = {"mode": "create", "line": index, "anchor": time_ns,
                      "ghost": None}

    def _begin(self, mode, index, position):
        line = self._plan.lines[index]
        self._select(line.id, position)
        self._drag = {"mode": mode, "line": index, "position": position,
                      "offset": 0.0, "ghost": None}

    def _select(self, line_id, position):
        changed = self._selected != (line_id, position)
        self._selected = (line_id, position)
        if changed or position < 0:
            self._hide_ends()
        if position >= 0 and self._mode == "bars":
            self._build_ends()
            self._place_ends()
        self.selectionChanged.emit(line_id, position)
        self.update()

    def select(self, line_id, position):
        self._select(line_id, position)

    def mouseMoveEvent(self, event):
        try:
            self._move(event)
        except Exception:
            import traceback
            traceback.print_exc()

    def _move(self, event):
        if self._drag is None:
            index = self._row_at(event.y())
            self._hover = None
            if index < 0:
                self._header_hover = None
            if index >= 0:
                line = self._plan.lines[index]
                time_ns = self._x_to_time(event.x())
                if self._mode == "grid" and event.x() >= HEADER_W:
                    self._grid_hover = (line.id, self._column_at(event.x()))
                    self.setCursor(QtCore.Qt.PointingHandCursor)
                    self.update()
                    return
                self._grid_hover = None
                if event.x() < HEADER_W:
                    self._header_hover = index
                    self.setCursor(QtCore.Qt.PointingHandCursor)
                    self.update()
                    self._open_popup(line)
                else:
                    self._header_hover = None
                    self.hoverTime.emit(time_ns)
                    for position, interval in enumerate(line.sorted_intervals()):
                        if interval.start_ns <= time_ns <= interval.end_ns:
                            self._hover = (line.id, position)
                            break
            self.update()
            return
        line = self._plan.lines[self._drag["line"]]
        time_ns = self._x_to_time(event.x())
        mode = self._drag["mode"]
        self._snap = None
        if mode == "create":
            anchor, _ = self._snap_value(self._drag["anchor"])
            moving, guide = self._snap_value(time_ns)
            self._snap = guide
            start = min(anchor, moving)
            end = max(anchor, moving)
            self._drag["ghost"] = Interval(start, max(end, start + self._plan.resolution_ns))
        else:
            item = line.sorted_intervals()[self._drag["position"]]
            if mode == "move":
                length = item.end_ns - item.start_ns
                proposed = max(0.0, min(time_ns - self._drag["offset"],
                                        self._plan.span_ns - length))
                head, head_guide = self._snap_value(proposed, exclude=item)
                tail, tail_guide = self._snap_value(proposed + length, exclude=item)
                if head_guide is not None and (tail_guide is None
                        or abs(head - proposed) <= abs(tail - (proposed + length))):
                    start, guide = head, head_guide
                elif tail_guide is not None:
                    start, guide = tail - length, tail_guide
                else:
                    start, guide = proposed, None
                start = max(0.0, min(start, self._plan.span_ns - length))
                self._snap = guide
                self._drag["ghost"] = Interval(start, start + length, item.value)
            elif mode == "left":
                snapped, guide = self._snap_value(time_ns, exclude=item)
                self._snap = guide
                start = max(0.0, min(snapped, item.end_ns - self._plan.resolution_ns))
                self._drag["ghost"] = Interval(start, item.end_ns, item.value)
            else:
                snapped, guide = self._snap_value(time_ns, exclude=item)
                self._snap = guide
                end = min(self._plan.span_ns,
                          max(snapped, item.start_ns + self._plan.resolution_ns))
                self._drag["ghost"] = Interval(item.start_ns, end, item.value)
        self.update()

    def mouseReleaseEvent(self, event):
        try:
            self._release(event)
        except Exception:
            import traceback
            traceback.print_exc()

    def _release(self, event):
        if self._drag is None:
            return super().mouseReleaseEvent(event)
        drag, self._drag = self._drag, None
        self._snap = None
        ghost = drag.get("ghost")
        if ghost is None:
            self.update()
            return
        line = self._plan.lines[drag["line"]]
        try:
            if drag["mode"] == "create":
                updated = self._plan.with_interval(line.id, ghost.start_ns, ghost.end_ns,
                                                   ghost.value)
                position = next((index for index, item in enumerate(
                    updated.line(line.id).sorted_intervals())
                    if item.start_ns == ghost.start_ns), -1)
            else:
                updated = self._plan.with_interval_moved(line.id, drag["position"],
                                                         ghost.start_ns, ghost.end_ns)
                position = drag["position"]
        except DaqError as exc:
            self.problemRaised.emit(exc.message)
            self.update()
            return
        self._emit(updated, keep=(line.id, position))

    def mouseDoubleClickEvent(self, event):
        if self._mode == "grid" and event.y() < RULER_H and event.x() >= HEADER_W:
            self._edit_column(self._column_at(event.x()))
            return
        if event.x() < HEADER_W or event.y() < RULER_H:
            return
        index = self._row_at(event.y())
        if index < 0:
            return
        line = self._plan.lines[index]
        start = self._x_to_time(event.x())
        length = max(self._plan.resolution_ns * 100, self._view_span / 40)
        try:
            updated = self._plan.with_interval(line.id, start,
                                               min(self._plan.span_ns, start + length))
        except DaqError as exc:
            self.problemRaised.emit(exc.message)
            return
        position = next((i for i, item in enumerate(
            updated.line(line.id).sorted_intervals()) if item.start_ns == start), -1)
        self._emit(updated, keep=(line.id, position))

    def contextMenuEvent(self, event):
        if event.pos().y() < RULER_H:
            return
        index = self._row_at(event.pos().y())
        if index < 0:
            return
        line = self._plan.lines[index]
        if event.pos().x() < HEADER_W:
            menu = QtWidgets.QMenu(self)
            pick = menu.addAction("选择设备")
            pick.triggered.connect(lambda: self.deviceRequested.emit(line.id))
            menu.exec_(event.globalPos())
            return
        line = self._plan.lines[index]
        time_ns = self._x_to_time(event.pos().x())
        hit = None
        for position, interval in enumerate(line.sorted_intervals()):
            if interval.start_ns <= time_ns <= interval.end_ns:
                hit = position
                break
        menu = QtWidgets.QMenu(self)
        if hit is not None:
            remove = menu.addAction("删除这一段")
            remove.triggered.connect(lambda: self.delete_at(line.id, hit))
            add = menu.addAction("在末尾加一段")
            add.triggered.connect(lambda: self.add_interval_at(line.id, None))
        else:
            add = menu.addAction("在这里加一段")
            add.triggered.connect(lambda: self.add_interval_at(line.id, time_ns))
        menu.exec_(event.globalPos())

    def add_interval_at(self, line_id, start_ns=None):
        """Add one interval on a line, at ``start_ns`` or after the last one."""
        line = self._plan.line(line_id)
        if line is None:
            return
        items = line.sorted_intervals()
        if start_ns is None:
            start = items[-1].end_ns if items else 0.0
        else:
            start = start_ns
        length = max(self._plan.resolution_ns * 100, self._view_span / 40)
        if start + length > self._plan.span_ns:
            start = max(0.0, self._plan.span_ns - length)
        try:
            updated = self._plan.with_interval(line_id, start, start + length)
        except DaqError as exc:
            self.problemRaised.emit(exc.message)
            return
        position = next((i for i, item in enumerate(
            updated.line(line_id).sorted_intervals()) if item.start_ns == start), -1)
        self._emit(updated, keep=(line_id, position))

    def delete_at(self, line_id, position):
        try:
            self._emit(self._plan.without_interval(line_id, position))
        except DaqError as exc:
            self.problemRaised.emit(exc.message)

    def keyPressEvent(self, event):
        if event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.delete_selected()
            return
        super().keyPressEvent(event)

    def delete_selected(self):
        line_id, position = self._selected
        if not line_id or position < 0:
            return
        try:
            self._emit(self._plan.without_interval(line_id, position))
        except DaqError as exc:
            self.problemRaised.emit(exc.message)

    def _emit(self, plan, keep=None):
        self._plan = plan
        self._hover = None
        if keep is not None:
            line = plan.line(keep[0])
            count = len(line.sorted_intervals()) if line else 0
            self._selected = (keep[0], min(keep[1], count - 1) if count else -1)
        else:
            self._selected = ("", -1)
        self._hide_ends()
        if self._selected[1] >= 0:
            self._build_ends()
            self._place_ends()
        self._fit_height()
        self.update()
        self.selectionChanged.emit(*self._selected)
        self.planEdited.emit(plan)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_ends()
        self.update()

class DaqEditor(QtWidgets.QWidget):
    deviceEditRequested = QtCore.pyqtSignal(str)
    """A thin bar (title, zoom, mode, status) over the lanes. No separate table view."""

    planEdited = QtCore.pyqtSignal(object)

    def __init__(self, plan=None, parent=None):
        super().__init__(parent)
        self._plan = plan or Plan()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QtWidgets.QWidget()
        bar.setObjectName("daqBar")
        row = QtWidgets.QHBoxLayout(bar)
        row.setContentsMargins(14, 7, 14, 7)
        row.setSpacing(8)
        self._title = QtWidgets.QLabel(self._plan.name)
        self._title.setObjectName("daqTitle")
        self._meta = QtWidgets.QLabel("")
        self._meta.setObjectName("daqHint")
        self._status = QtWidgets.QLabel("")
        self._status.setObjectName("daqHint")
        self._zoom_out = QtWidgets.QPushButton("−")
        self._zoom_in = QtWidgets.QPushButton("＋")
        self._zoom_fit = QtWidgets.QPushButton("适应")
        for button in (self._zoom_out, self._zoom_in, self._zoom_fit):
            button.setObjectName("daqButton")
        self._zoom_out.setFixedWidth(40)
        self._zoom_in.setFixedWidth(40)
        self._zoom_fit.setFixedWidth(60)
        self._mode_buttons = {}
        for name, caption, tip in (("bars", "区间", "胶囊条：时间就是宽度"),
                                   ("grid", "表格", "一格一列，双击列头改这一列的时长"),
                                   ("signal", "信号", "电平轨迹：每段的高低就是开关，拖动边沿改边界")):
            button = QtWidgets.QPushButton(caption)
            button.setObjectName("daqMode")
            button.setCheckable(True)
            button.setFixedWidth(52)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked, key=name: self._set_mode(key))
            self._mode_buttons[name] = button
        self._mode_buttons["bars"].setChecked(True)
        self._view_label = QtWidgets.QLabel("")
        self._view_label.setObjectName("daqHint")
        row.addWidget(self._title)
        row.addWidget(self._meta)
        row.addStretch(1)
        row.addWidget(self._view_label)
        row.addWidget(self._zoom_out)
        row.addWidget(self._zoom_in)
        row.addWidget(self._zoom_fit)
        row.addSpacing(6)
        for key in ("bars", "grid", "signal"):
            row.addWidget(self._mode_buttons[key])
        row.addSpacing(4)
        row.addWidget(self._status)
        layout.addWidget(bar)
        self.canvas = DaqCanvas(self._plan)
        self.canvas.planEdited.connect(self._edited)
        self.canvas.problemRaised.connect(self._problem)
        self.canvas.selectionChanged.connect(self._selected)
        self.canvas.hoverTime.connect(lambda value: self._meta.setText(
            f"{len(self._plan.lines)} 路 · {fmt_ns(self._plan.span_ns)}"
            f" · 光标 {fmt_ns(value)}"))
        self.canvas.viewChanged.connect(self._view_changed)
        self.canvas.deviceRequested.connect(self._pick_device)
        self.canvas.edgeRequested.connect(self._edit_edge)
        self.canvas.deviceEditRequested.connect(self.deviceEditRequested)
        self._devices = []
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(self.canvas)
        layout.addWidget(scroll, 1)
        self._bar = QtWidgets.QScrollBar(QtCore.Qt.Horizontal)
        self._bar.valueChanged.connect(
            lambda value: self.canvas.set_view(float(value), self.canvas.view()[1]))
        layout.addWidget(self._bar)
        self._zoom_in.clicked.connect(lambda: self.canvas.zoom(1.6))
        self._zoom_out.clicked.connect(lambda: self.canvas.zoom(0.625))
        self._zoom_fit.clicked.connect(self.canvas.fit)
        self._refresh()
        self._view_changed(0.0, self._plan.span_ns)

    def plan(self):
        return self._plan

    def set_plan(self, plan):
        self._plan = plan
        self._title.setText(plan.name)
        self.canvas.set_plan(plan)
        self._refresh()
        self._view_changed(*self.canvas.view())

    def set_block_factory(self, factory):
        """Host hook: build a complex device's own block."""
        self.canvas.block_factory = factory

    def set_devices(self, devices):
        self._devices = list(devices)

    def _pick_device(self, request):
        unbind = request.endswith("::")
        line_id = request[:-2] if unbind else request
        line = self._plan.line(line_id)
        if line is None:
            return
        if unbind:
            self._apply_device(line_id, None)
            return
        if not self._devices:
            self._problem("没有设备表：启动器加 --registry <注册表.json>")
            return
        from .picker import pick_device
        done, device = pick_device(self, self._devices,
                                   line.device.id if line.device else None)
        if not done:
            return
        self._apply_device(line_id, device)

    def _edit_edge(self, edge_id):
        popup = EdgePopup(self._plan, edge_id, self)
        popup.applied.connect(self._apply_relation)
        popup.frozen.connect(self._apply_absolute)
        popup.adjustSize()
        pos = self.mapFromGlobal(QtGui.QCursor.pos())
        popup.move(pos + QtCore.QPoint(12, 8))
        popup.show()
        popup.raise_()
        self._edge_popup = popup

    def _apply_relation(self, edge_id, ref, delay_ns):
        try:
            updated = self._plan.with_relation(edge_id, ref, delay_ns)
        except DaqError as exc:
            self._problem(exc.message)
            return
        self._close_edge_popup()
        self._plan = updated
        self.canvas.set_plan(updated)
        self._refresh()
        self.planEdited.emit(updated)

    def _apply_absolute(self, edge_id, time_ns):
        try:
            updated = self._plan.with_edge_absolute(edge_id, time_ns)
        except DaqError as exc:
            self._problem(exc.message)
            return
        self._close_edge_popup()
        self._plan = updated
        self.canvas.set_plan(updated)
        self._refresh()
        self.planEdited.emit(updated)

    def _close_edge_popup(self):
        popup = getattr(self, "_edge_popup", None)
        if popup is not None:
            popup.deleteLater()
            self._edge_popup = None

    def _apply_device(self, line_id, device):
        try:
            updated = self._plan.with_device(line_id, device)
        except DaqError as exc:
            self._problem(exc.message)
            return
        self._plan = updated
        self.canvas.set_plan(updated)
        self._refresh()
        self.planEdited.emit(updated)

    def _set_mode(self, name):
        for key, button in self._mode_buttons.items():
            button.setChecked(key == name)
        self.canvas.set_mode(name)

    def _view_changed(self, start, span):
        span = max(1.0, span)
        total = max(1.0, self._plan.span_ns)
        self._bar.blockSignals(True)
        self._bar.setRange(0, max(0, int(total - span)))
        self._bar.setPageStep(int(span))
        self._bar.setSingleStep(max(1, int(span / 20)))
        self._bar.setValue(int(start))
        self._bar.blockSignals(False)
        self._bar.setVisible(span < total - 1)
        self._view_label.setText(f"{fmt_ns(start)} – {fmt_ns(start + span)}")

    def _selected(self, line_id, position):
        if not line_id or position < 0:
            return
        line = self._plan.line(line_id)
        if line is None:
            return
        items = line.sorted_intervals()
        if position < len(items):
            item = items[position]
            self._status.setText(
                f"{line.label} · 第 {position + 1}/{len(items)} 段 · "
                f"{fmt_ns(item.start_ns)} → {fmt_ns(item.end_ns)}")
            self._status.setStyleSheet("color:#5b6472;")

    def _problem(self, message):
        self._status.setText(message)
        self._status.setStyleSheet("color:#c1483f;")

    def _edited(self, plan):
        self._plan = plan
        self._refresh()
        self.planEdited.emit(plan)

    def _refresh(self):
        try:
            pattern = to_pattern(self._plan)
            edges = sum(len(channel.edges) for channel in pattern.channels)
            self._meta.setText(
                f"{len(self._plan.lines)} 路 · {fmt_ns(self._plan.span_ns)}"
                f" · 1 格 {fmt_ns(self._plan.resolution_ns)}")
            if self._status.styleSheet().find("c1483f") < 0:
                self._status.setText(f"{edges} 条边沿 · 编译通过")
                self._status.setStyleSheet("color:#4a9d5f;")
        except DaqError as exc:
            self._meta.setText(f"{len(self._plan.lines)} 路")
            self._status.setText(exc.message)
            self._status.setStyleSheet("color:#c1483f;")