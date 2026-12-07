"""A nested canvas: the inside of one block, with its own finer time axis.

Entering a block shows its channels and segments on that block's own axis (µs or
ns). The background axis of the parent canvas is not mixed in: this view has one
scale only, and leaving it returns to the parent with the selection intact.
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from ..contracts import EDGES, GRID
from . import theme
from .canvas import fmt_time


class NestedCanvas(QtWidgets.QWidget):
    """One block's inner time axis, drawn as lanes of segments and edges."""

    leaveRequested = QtCore.pyqtSignal()
    cellEdited = QtCore.pyqtSignal(str, str, int, object, object)
    edgeEdited = QtCore.pyqtSignal(str, str, object, str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._document = None
        self._block_id = ""
        self._cell_rects = []
        self._edge_rects = {}
        self._zoom = 1.0
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)
        head = QtWidgets.QHBoxLayout()
        back = QtWidgets.QPushButton("◂ 返回画布")
        back.clicked.connect(self.leaveRequested.emit)
        head.addWidget(back)
        self.title = QtWidgets.QLabel("")
        self.title.setObjectName("sectionTitle")
        head.addWidget(self.title)
        self.axis = QtWidgets.QLabel("")
        self.axis.setObjectName("faint")
        head.addWidget(self.axis)
        head.addStretch(1)
        zoom_out = QtWidgets.QPushButton("缩小")
        zoom_out.clicked.connect(lambda: self._set_zoom(self._zoom / 1.25))
        head.addWidget(zoom_out)
        zoom_in = QtWidgets.QPushButton("放大")
        zoom_in.clicked.connect(lambda: self._set_zoom(self._zoom * 1.25))
        head.addWidget(zoom_in)
        self.show_all = QtWidgets.QPushButton("看全长")
        self.show_all.clicked.connect(self._show_all)
        head.addWidget(self.show_all)
        layout.addLayout(head)

        self.view = _NestedView(self)
        layout.addWidget(self.view, 1)
        self.hint = QtWidgets.QLabel("")
        self.hint.setObjectName("faint")
        layout.addWidget(self.hint)

    def show_block(self, document, block_id):
        self._document = document
        self._block_id = block_id
        block = document.block(block_id)
        self.title.setText(f"{block.name} · 内部时间轴")
        span = block.nested.get("span_ns", 0) if block.nested else block.duration_ns
        self.axis.setText(f"{block.nested.get('label', '') if block.nested else ''}"
                          f" · 跨度 {fmt_time(span)}")
        self.hint.setText("这一屏只有这一个尺度；返回画布后背景 ms 轴不混入这里的数值")
        self.view.show_block(document, block_id)

    def _set_zoom(self, zoom):
        self._zoom = max(0.5, min(12.0, zoom))
        self.view.set_zoom(self._zoom)

    def _show_all(self):
        self.view.clear_focus()
        self._zoom = 1.0
        self.view.set_zoom(1.0)


class _NestedView(QtWidgets.QWidget):
    """Lanes for each channel; grid channels show segments, edge channels show marks."""

    def __init__(self, host):
        super().__init__(host)
        self._host = host
        self._document = None
        self._block_id = ""
        self._zoom = 1.0
        self._cells = []
        self._edges = {}
        self._lane_rects = {}
        self.setMouseTracking(True)
        self.setMinimumHeight(260)

    def show_block(self, document, block_id):
        self._document = document
        self._block_id = block_id
        self._cells = []
        self._edges = {}
        self._lane_rects = {}
        self._focus_ns = None
        self.setMinimumWidth(int(self._span_px() + 260))
        self.update()

    def focus_range(self, start_ns, end_ns):
        """Zoom to a sub-range so short steps become readable."""
        self._focus_ns = (float(start_ns), float(end_ns))
        self.update()

    def clear_focus(self):
        self._focus_ns = None
        self.update()

    def _view_span_ns(self):
        if self._focus_ns:
            return max(1.0, self._focus_ns[1] - self._focus_ns[0])
        return self._span_ns()

    def _view_origin_ns(self):
        return self._focus_ns[0] if self._focus_ns else 0.0

    def set_zoom(self, zoom):
        self._zoom = zoom
        self.setMinimumWidth(int(self._span_px() + 260))
        self.update()

    def _span_ns(self):
        block = self._document.block(self._block_id)
        if block.nested:
            return max(1.0, float(block.nested.get("span_ns", 1)))
        return max(1.0, float(block.duration_ns))

    def _span_px(self):
        return 900.0 * self._zoom

    def _x(self, ns):
        return 160.0 + (float(ns) - self._view_origin_ns()) / self._view_span_ns() * self._span_px()

    def paintEvent(self, event):
        if self._document is None:
            return
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor(theme.BG))
        block = self._document.block(self._block_id)
        self._paint_ruler(painter)
        self._cells = []
        self._edges = {}
        self._lane_rects = {}
        y = 40.0
        font = QtGui.QFont(self.font())
        font.setPixelSize(13)
        painter.setFont(font)
        for channel in block.channels:
            lane = QtCore.QRectF(0, y, self.width(), 44)
            self._lane_rects[channel.id] = lane
            painter.fillRect(QtCore.QRectF(0, y, 152, 44), QtGui.QColor(theme.PANEL))
            painter.setPen(QtGui.QColor(theme.FG))
            painter.drawText(QtCore.QRectF(10, y + 4, 136, 20),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, channel.name)
            painter.setPen(QtGui.QColor(theme.FAINT))
            kind = "网格" if channel.kind == GRID else "边沿"
            painter.drawText(QtCore.QRectF(10, y + 22, 136, 16),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, kind)
            if channel.kind == GRID:
                self._paint_segments(painter, channel, y)
            else:
                self._paint_edge(painter, channel, y)
            y += 52
        if not block.channels:
            painter.setPen(QtGui.QColor(theme.FAINT))
            painter.drawText(QtCore.QRectF(20, 60, self.width() - 40, 24),
                             QtCore.Qt.AlignLeft,
                             "这个块没有通道；它的时序由参数决定，不在此处编辑")
        painter.end()

    def _paint_ruler(self, painter):
        painter.fillRect(QtCore.QRectF(0, 0, self.width(), 30), QtGui.QColor(theme.PANEL))
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE), 1))
        painter.drawLine(0, 29, self.width(), 29)
        font = QtGui.QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        origin = self._view_origin_ns()
        span = self._view_span_ns()
        step = _nice_step(span / 12.0)
        value = origin
        while value <= origin + span:
            x = self._x(value)
            painter.setPen(QtGui.QColor(theme.MUTED))
            painter.drawText(QtCore.QRectF(x - 44, 6, 88, 16), QtCore.Qt.AlignHCenter,
                             fmt_time(value))
            painter.setPen(QtGui.QColor(theme.LINE2))
            painter.drawLine(QtCore.QPointF(x, 20), QtCore.QPointF(x, 30))
            value += step
        if self._focus_ns:
            painter.setPen(QtGui.QColor(theme.ACCENT))
            painter.drawText(QtCore.QRectF(10, 6, 240, 16), QtCore.Qt.AlignLeft,
                             f"已放大到 {fmt_time(origin)} – {fmt_time(origin + span)}")

    def _paint_segments(self, painter, channel, y):
        cursor = 0.0
        total = max(1.0, channel.total_ns)
        for index, step in enumerate(channel.steps):
            start = self._x(cursor)
            end = self._x(cursor + float(channel.durations_ns[index]))
            width = max(2.0, end - start - 1)
            rect = QtCore.QRectF(start, y + 6, width, 32)
            self._cells.append((channel.id, index, rect))
            value = float(step.get("value", 0))
            colour = QtGui.QColor(channel.color)
            if not value:
                colour.setAlpha(36)
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1))
            painter.setBrush(colour)
            painter.drawRoundedRect(rect, 3, 3)
            # A 1 µs step inside a 420 ms window is far narrower than its label.
            if width >= 22:
                painter.setPen(QtGui.QColor(theme.FG if value else theme.MUTED))
                painter.drawText(rect, QtCore.Qt.AlignCenter, f"{value:g}")
            cursor += float(channel.durations_ns[index])
        narrow = sum(1 for _, _, rect in self._cells if rect.width() < 22)
        if narrow:
            painter.setPen(QtGui.QColor(theme.FAINT))
            painter.drawText(QtCore.QRectF(self._x(total) + 10, y + 12, 300, 18),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                             f"{narrow} 段太窄，值未显示；放大后可见")

    def _paint_edge(self, painter, channel, y):
        at = channel.at_ns if channel.at_ns is not None else 0.0
        x = self._x(at)
        rect = QtCore.QRectF(x - 8, y + 4, 16, 36)
        self._edges[channel.id] = rect
        painter.setPen(QtGui.QPen(QtGui.QColor(channel.color), 2))
        painter.drawLine(QtCore.QPointF(x, y + 6), QtCore.QPointF(x, y + 38))
        painter.setBrush(QtGui.QColor(channel.color))
        painter.setPen(QtCore.Qt.NoPen)
        painter.drawEllipse(QtCore.QPointF(x, y + 10), 5, 5)
        painter.setPen(QtGui.QColor(theme.MUTED))
        text = f"{fmt_time(at)}" if channel.at_ns is not None else f"参考 {channel.ref_channel} {fmt_time(channel.delay_ns)}"
        painter.drawText(QtCore.QRectF(x + 10, y + 20, 220, 18),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, text)

    def mousePressEvent(self, event):
        point = event.pos()
        for channel_id, index, rect in self._cells:
            if rect.contains(point):
                channel = self._document.block(self._block_id).channel(channel_id)
                if rect.width() < 22:
                    # Too narrow to read: zoom to the step's neighbourhood first.
                    start = sum(float(v) for v in channel.durations_ns[:index])
                    span = float(channel.durations_ns[index])
                    pad = max(span * 3, self._view_span_ns() / 40)
                    self.focus_range(max(0.0, start - pad), start + span + pad)
                    return
                current = float(channel.steps[index].get("value", 0))
                self._host.cellEdited.emit(self._block_id, channel_id, index,
                                           1.0 if not current else 0.0, None)
                return
        for channel_id, rect in self._edges.items():
            if rect.contains(point):
                channel = self._document.block(self._block_id).channel(channel_id)
                at = self._x_to_ns(point.x())
                self._host.edgeEdited.emit(self._block_id, channel_id, at, "", 0.0)
                return

    def _x_to_ns(self, x):
        return max(0.0, self._view_origin_ns()
                   + (x - 160.0) / max(1.0, self._span_px()) * self._view_span_ns())


def _nice_step(raw):
    import math
    if raw <= 0:
        return 1.0
    exponent = math.floor(math.log10(raw))
    base = 10 ** exponent
    for factor in (1, 2, 5, 10):
        if raw <= factor * base:
            return factor * base
    return 10 * base
