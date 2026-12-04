"""Signal projection of a level pattern: channels as lanes, transitions as draggable marks.

Digital lanes draw a two-level line (low/high) with filled high intervals.
Analog lanes draw a stepped voltage curve scaled to the device's analog range;
dragging an analog transition changes both its time (horizontal) and its voltage
(vertical).

Editing model:
  * drag a transition        -> move it (relative ones keep their reference)
  * ctrl+click two edges     -> create a *link* (the second follows the first)
  * shift+click two edges    -> create a *note* (measurement only)
  * double-click a dimension -> type the interval
  * Del                      -> delete selected transition / dimension
  * arrows                   -> nudge by one tick (shift = ten)
  * wheel / middle-drag / F  -> zoom / pan / fit
"""
from __future__ import annotations

import math

from PyQt5 import QtCore, QtGui, QtWidgets as W

from . import ui
from .capabilities import Capability
from .model import PatternError, TTLPattern

GUTTER = 148
RULER = 26
LANE_MIN = 30
HIT = 8


class TTLSignalView(W.QWidget):
    changed = QtCore.pyqtSignal()
    messageRaised = QtCore.pyqtSignal(str)
    selectionChanged = QtCore.pyqtSignal(list)

    def __init__(self, pattern: TTLPattern, capability: Capability, parent=None):
        super().__init__(parent)
        self.setObjectName("TTLView")
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMouseTracking(True)
        self._pattern = pattern
        self._capability = capability
        self._t0 = 0.0
        self._scale = 1.0
        self._selected: list[str] = []
        self._selected_dimension: int | None = None
        self._drag: dict | None = None
        self._pan: dict | None = None
        self._hover: str | None = None
        self._user_zoomed = False
        self._strip_height = 0
        self._dim_geometry: list[tuple[int, float, float, float, float]] = []
        self.setMinimumHeight(220)
        self._auto_scale()

    # ------------------------------------------------------------------ api
    @property
    def pattern(self) -> TTLPattern:
        return self._pattern

    def set_pattern(self, pattern: TTLPattern) -> None:
        self._pattern = pattern
        self._selected = []
        self._selected_dimension = None
        self._auto_scale()
        self.update()

    def set_capability(self, capability: Capability) -> None:
        self._capability = capability
        self.update()

    def selection(self) -> list[str]:
        return list(self._selected)

    def select_edge(self, edge_id: str | None) -> None:
        """Select one transition without moving the viewport (used by the side panel)."""
        if edge_id and edge_id in self._pattern.edge_ids():
            self._selected = [edge_id]
        else:
            self._selected = []
        self._selected_dimension = None
        self.selectionChanged.emit(self.selection())
        self.update()

    def refresh(self) -> None:
        """Re-read the model without touching zoom or selection."""
        self.update()

    def fit(self) -> None:
        self._auto_scale()
        self.update()

    def _auto_scale(self) -> None:
        self._user_zoomed = False
        width = max(self.width() - GUTTER - 12, 60)
        window = max(int(self._pattern.window), 1)
        self._scale = width / window
        self._t0 = 0.0

    # ------------------------------------------------------------- geometry
    def _plot_rect(self) -> QtCore.QRectF:
        return QtCore.QRectF(GUTTER, RULER, max(self.width() - GUTTER, 10),
                             max(self.height() - RULER, 10))

    def _lane_height(self) -> float:
        count = max(len(self._pattern.channels), 1)
        available = self.height() - RULER - self._strip_height
        return max(LANE_MIN, available / count)

    def _lane_top(self, index: int) -> float:
        return RULER + self._strip_height + index * self._lane_height()

    def _lane_center(self, index: int) -> float:
        return self._lane_top(index) + self._lane_height() / 2

    def _value_y(self, index: int, value: float) -> float:
        """Y position of an analog voltage inside its lane."""
        top = self._lane_top(index)
        height = self._lane_height()
        low, high = self._capability.analog_range_v
        span = (high - low) or 1.0
        fraction = (float(value) - low) / span
        fraction = min(max(fraction, 0.0), 1.0)
        return top + height - 6 - fraction * (height - 12)

    def x_of(self, tick: float) -> float:
        return GUTTER + (tick - self._t0) * self._scale

    def tick_of(self, x: float) -> float:
        return self._t0 + (x - GUTTER) / max(self._scale, 1e-9)

    def visible_ticks(self) -> tuple[float, float]:
        return self._t0, self.tick_of(self.width())

    # ----------------------------------------------------------------- paint
    def paintEvent(self, event):
        self._layout()
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor("white"))
        rect = self._plot_rect()
        painter.fillRect(rect, QtGui.QColor("#ffffff"))
        self._paint_grid(painter, rect)
        self._paint_lanes(painter)
        self._paint_edges(painter)
        self._paint_dimensions(painter)
        self._paint_gutter(painter)
        painter.end()

    def _nice_step(self) -> float:
        target = max(76.0 / max(self._scale, 1e-9), 1.0)
        magnitude = 10 ** math.floor(math.log10(target))
        for factor in (1, 2, 5, 10):
            if magnitude * factor >= target:
                return magnitude * factor
        return magnitude * 10

    def _paint_grid(self, painter, rect):
        painter.save()
        painter.fillRect(QtCore.QRectF(0, 0, self.width(), RULER), QtGui.QColor("#f6f9fc"))
        painter.setPen(ui.pen(ui.GRID))
        painter.drawLine(0, RULER, self.width(), RULER)
        step = self._nice_step()
        start = int(self._t0 // step) * step
        tick = start
        while tick <= self.tick_of(self.width()) + step:
            x = self.x_of(tick)
            if GUTTER - 1 <= x <= self.width():
                painter.setPen(ui.pen(ui.GRID, 1, dashed=True))
                painter.drawLine(QtCore.QPointF(x, RULER), QtCore.QPointF(x, self.height()))
                painter.setPen(ui.pen(ui.MUTED))
                painter.drawText(QtCore.QRectF(x - 60, 2, 120, RULER - 4),
                                 QtCore.Qt.AlignCenter, self._pattern.timebase.format(int(tick)))
            tick += step
        painter.restore()

    def _paint_lanes(self, painter):
        height = self._lane_height()
        segments = self._pattern.segments()
        for index, channel in enumerate(self._pattern.channels):
            top = self._lane_top(index)
            color = ui.channel_color(index)
            if index % 2:
                painter.fillRect(QtCore.QRectF(0, top, self.width(), height),
                                 QtGui.QColor("#fbfdff"))
            painter.setPen(ui.pen("#eef2f7"))
            painter.drawLine(QtCore.QPointF(0, top), QtCore.QPointF(self.width(), top))
            if channel.is_analog:
                self._paint_analog_lane(painter, index, channel, segments, color)
            else:
                self._paint_digital_lane(painter, index, channel, segments, color)

    def _paint_digital_lane(self, painter, index, channel, segments, color):
        height = self._lane_height()
        top = self._lane_top(index)
        high_y = top + 7
        low_y = top + height - 7
        soft = QtGui.QColor(color)
        soft.setAlpha(38)
        for segment in segments:
            start = self.x_of(segment["start"])
            end = self.x_of(segment["end"])
            if end < GUTTER or start > self.width():
                continue
            level = int(round(float(segment["values"][channel.id])))
            y = high_y if level else low_y
            painter.setPen(ui.pen(color.name(), 2))
            painter.drawLine(QtCore.QPointF(max(start, GUTTER), y),
                             QtCore.QPointF(min(end, self.width()), y))
            if level:
                painter.fillRect(QtCore.QRectF(max(start, GUTTER), high_y,
                                               min(end, self.width()) - max(start, GUTTER),
                                               max(low_y - high_y, 1)), soft)

    def _paint_analog_lane(self, painter, index, channel, segments, color):
        low, high = self._capability.analog_range_v
        if low < 0 < high:
            zero = self._value_y(index, 0.0)
            painter.setPen(ui.pen("#eef2f7", 1, dashed=True))
            painter.drawLine(QtCore.QPointF(GUTTER, zero), QtCore.QPointF(self.width(), zero))
        points: list[QtCore.QPointF] = []
        previous_y = self._value_y(index, float(channel.initial_value))
        for position, segment in enumerate(segments):
            start = max(self.x_of(segment["start"]), GUTTER - 1)
            end = min(self.x_of(segment["end"]), self.width() + 1)
            value = float(segment["values"][channel.id])
            y = self._value_y(index, value)
            if position:
                points.append(QtCore.QPointF(start, previous_y))
            points.append(QtCore.QPointF(start, y))
            points.append(QtCore.QPointF(end, y))
            previous_y = y
        if len(points) >= 2:
            path = QtGui.QPainterPath()
            path.moveTo(points[0])
            for point in points[1:]:
                path.lineTo(point)
            painter.setPen(ui.pen(color.name(), 2))
            painter.drawPath(path)

    def _paint_gutter(self, painter):
        painter.save()
        painter.fillRect(QtCore.QRectF(0, RULER, GUTTER, self.height() - RULER),
                         QtGui.QColor("#f8fbfe"))
        painter.setPen(ui.pen("#e1e7ef"))
        painter.drawLine(GUTTER, 0, GUTTER, self.height())
        height = self._lane_height()
        font = painter.font()
        small = QtGui.QFont(font)
        small.setPointSizeF(max(font.pointSizeF() - 1.5, 6.5))
        for index, channel in enumerate(self._pattern.channels):
            top = self._lane_top(index)
            color = ui.channel_color(index)
            painter.setPen(ui.pen(color.name(), 3))
            painter.drawLine(QtCore.QPointF(6, top + 6), QtCore.QPointF(6, top + height - 6))
            painter.setFont(font)
            painter.setPen(ui.pen(ui.INK))
            text = channel.name or channel.id
            metrics = painter.fontMetrics()
            painter.drawText(QtCore.QRectF(14, top, GUTTER - 22, height),
                             QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                             metrics.elidedText(text, QtCore.Qt.ElideRight,
                                                GUTTER - 58 if channel.is_analog else GUTTER - 26))
            if channel.is_analog:
                low, high = self._capability.analog_range_v
                painter.setFont(small)
                painter.setPen(ui.pen(ui.MUTED))
                label = (f"±{high:g} V" if abs(low + high) < 1e-9
                         else f"{low:g}…{high:g} V")
                painter.drawText(QtCore.QRectF(GUTTER - 52, top, 48, height),
                                 QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, label)
                painter.setFont(font)
        painter.restore()

    def _edge_positions(self) -> list[tuple[str, int, float, int, bool]]:
        """[(edge_id, channel_index, value, tick, is_relative)]"""
        resolved = self._pattern.resolve()
        rows = []
        for index, channel in enumerate(self._pattern.channels):
            for edge in channel.edges:
                rows.append((edge.id, index, float(edge.value), resolved[edge.id],
                             edge.ref is not None))
        return rows

    def _paint_edges(self, painter):
        height = self._lane_height()
        rows = sorted(self._edge_positions(), key=lambda row: (row[1], row[3]))
        label_right: dict[int, float] = {}
        font = painter.font()
        small = QtGui.QFont(font)
        small.setPointSizeF(max(font.pointSizeF() - 1.8, 6.5))
        for edge_id, index, value, tick, relative in rows:
            channel = self._pattern.channels[index]
            x = self.x_of(tick)
            y = self._value_y(index, value) if channel.is_analog else None
            spec = self._drag if (self._drag and self._drag["edge"] == edge_id) else None
            if spec is not None:
                x = self.x_of(spec["tick"])
                if channel.is_analog and spec.get("value") is not None:
                    y = self._value_y(index, spec["value"])
            if x < GUTTER - 2 or x > self.width() + 2:
                continue
            top = self._lane_top(index)
            color = ui.channel_color(index)
            is_selected = edge_id in self._selected
            painter.setPen(ui.pen("#00bfff" if is_selected else color.name(),
                                  3 if is_selected else 2))
            if channel.is_analog:
                painter.drawLine(QtCore.QPointF(x, max(y - 7, top + 2)),
                                 QtCore.QPointF(x, min(y + 7, top + height - 2)))
                marker = QtCore.QRectF(x - 4.5, y - 4.5, 9, 9)
            else:
                high_y, low_y = top + 7, top + height - 7
                painter.drawLine(QtCore.QPointF(x, high_y), QtCore.QPointF(x, low_y))
                marker = QtCore.QRectF(x - 4, (high_y if value else low_y) - 4, 8, 8)
            painter.setBrush(QtGui.QColor("#d9f2ff") if is_selected else color)
            painter.setPen(ui.pen("#0077b6" if is_selected else "white", 1.5))
            painter.drawEllipse(marker)
            if relative:
                painter.setPen(ui.pen(color.name(), 1))
                painter.drawLine(QtCore.QPointF(x, top + 5), QtCore.QPointF(x, top + 1))
            if not relative:
                self._paint_value_tag(painter, index, x, top, height, tick, value,
                                      channel.is_analog, label_right, small)
            if spec is not None:
                painter.setFont(font)
                painter.setPen(ui.pen(ui.INK))
                text = self._pattern.timebase.format(int(spec["tick"]))
                if channel.is_analog and spec.get("value") is not None:
                    text += f" · {spec['value']:g} V"
                box = QtCore.QRectF(x + 8, top + 2, 128, 18)
                painter.fillRect(box, QtGui.QColor(255, 255, 255, 232))
                painter.drawText(box, QtCore.Qt.AlignCenter, text)

    def _paint_value_tag(self, painter, index, x, top, height, tick, value,
                         analog, label_right, font):
        """Absolute transition -> its time (and voltage) is written inside its lane."""
        text = self._pattern.timebase.format(tick)
        if analog:
            text += f" {value:g}V"
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 8
        left = x + 7
        if left + width > self.width() - 4:
            return
        if left < label_right.get(index, -1e9) + 4:
            return
        if analog:
            anchor = self._value_y(index, value) - 19
            top_edge = max(anchor, top + 1)
        else:
            top_edge = top + height / 2 - 8
        box = QtCore.QRectF(left, top_edge, width, 15)
        painter.fillRect(box, QtGui.QColor(255, 255, 255, 170))
        painter.setPen(ui.pen("#5b6b7f"))
        painter.drawText(box, QtCore.Qt.AlignCenter, text)
        label_right[index] = left + width

    # -- dimensions -------------------------------------------------------- #
    def _layout(self) -> None:
        """Pack every dimension into a strip above the lanes (engineering drawing style)."""
        self._dim_geometry = []
        resolved = self._pattern.resolve()
        placed: list[tuple[int, float, float]] = []
        for index, dim in enumerate(self._pattern.dimensions):
            if dim.a not in resolved or dim.b not in resolved:
                continue
            x1, x2 = sorted((self.x_of(resolved[dim.a]), self.x_of(resolved[dim.b])))
            row = 0
            while any(placed_row == row and not (x2 < start - 14 or x1 > stop + 14)
                      for placed_row, start, stop in placed):
                row += 1
            placed.append((row, x1, x2))
            self._dim_geometry.append(
                (index, x1, x2, RULER + 13 + row * 17, resolved[dim.b] - resolved[dim.a]))
        rows = max((row for row, _, _ in placed), default=-1) + 1
        self._strip_height = rows * 17 + (8 if rows else 0)

    def _paint_dimensions(self, painter):
        lanes = {channel.id: index for index, channel in enumerate(self._pattern.channels)}
        for index, x1, x2, y, delta in self._dim_geometry:
            dim = self._pattern.dimensions[index]
            if x2 < GUTTER or x1 > self.width():
                continue
            lane_a = lanes.get(self._edge_channel(dim.a), 0)
            lane_b = lanes.get(self._edge_channel(dim.b), 0)
            color = ui.ACCENT if dim.kind == "link" else "#8a97a8"
            painter.setPen(ui.pen(color, 1, dashed=True))
            for x, lane in ((x1, lane_a), (x2, lane_b)):
                painter.drawLine(QtCore.QPointF(x, y + 2),
                                 QtCore.QPointF(x, self._lane_center(lane)))
            self._draw_dimension(painter, index, dim, x1, x2, y, delta)

    def _edge_channel(self, edge_id: str) -> str:
        for channel in self._pattern.channels:
            for edge in channel.edges:
                if edge.id == edge_id:
                    return channel.id
        return ""

    def _draw_dimension(self, painter, index, dim, x1, x2, y, delta):
        selected = index == self._selected_dimension
        color = ui.ACCENT if dim.kind == "link" else "#8a97a8"
        width = 2 if selected else 1.4
        dashed = dim.kind != "link"
        painter.save()
        painter.setPen(ui.pen(color, width, dashed=dashed))
        painter.drawLine(QtCore.QPointF(x1, y), QtCore.QPointF(x2, y))
        self._arrow(painter, x1, y, 1, color)
        self._arrow(painter, x2, y, -1, color)
        text = self._pattern.timebase.format(int(delta))
        if dim.kind == "link":
            text = "⇥ " + text
        font = painter.font()
        font.setPointSizeF(max(font.pointSizeF() - 0.5, 7.5))
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width_px = metrics.horizontalAdvance(text) + 12
        box = QtCore.QRectF((x1 + x2) / 2 - width_px / 2, y - 9, width_px, 17)
        painter.setBrush(QtGui.QColor(255, 255, 255, 236))
        painter.setPen(ui.pen(color, 1.6 if selected else 1))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(ui.pen(color))
        painter.drawText(box, QtCore.Qt.AlignCenter, text)
        painter.restore()

    @staticmethod
    def _arrow(painter, x, y, direction, color):
        painter.save()
        painter.setPen(ui.pen(color, 1.4))
        painter.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(x + 7 * direction, y - 3))
        painter.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(x + 7 * direction, y + 3))
        painter.restore()

    # ------------------------------------------------------------ hit tests
    def edge_at(self, pos: QtCore.QPoint) -> str | None:
        if pos.x() < GUTTER - 4:
            return None
        best, best_distance = None, HIT + 1
        for edge_id, index, value, tick, _relative in self._edge_positions():
            top = self._lane_top(index)
            height = self._lane_height()
            if not top - 4 <= pos.y() <= top + height + 4:
                continue
            channel = self._pattern.channels[index]
            dx = abs(self.x_of(tick) - pos.x())
            if channel.is_analog:
                dy = abs(self._value_y(index, value) - pos.y())
                distance = max(dx, dy)
            else:
                distance = dx
            if distance < best_distance:
                best, best_distance = edge_id, distance
        return best

    def dimension_at(self, pos: QtCore.QPoint) -> int | None:
        for index, x1, x2, y, _delta in self._dim_geometry:
            if abs(pos.y() - y) <= 9 and x1 - 8 <= pos.x() <= x2 + 8:
                return index
        return None

    # ------------------------------------------------------------- interaction
    def mousePressEvent(self, event):
        self._layout()
        pos = event.pos()
        dimension = self.dimension_at(pos)
        if dimension is not None and event.button() == QtCore.Qt.LeftButton:
            self._selected_dimension = dimension
            self._selected = []
            self.selectionChanged.emit([])
            self.update()
            return
        edge = self.edge_at(pos)
        if edge is None:
            self._selected = []
            self._selected_dimension = None
            self.selectionChanged.emit([])
            self.update()
            if event.button() == QtCore.Qt.MiddleButton:
                self._pan = {"x": pos.x(), "t0": self._t0}
            return
        modifiers = event.modifiers()
        if modifiers & QtCore.Qt.ControlModifier:
            self._create_link(edge)
            return
        if modifiers & QtCore.Qt.ShiftModifier:
            self._create_note(edge)
            return
        if event.button() == QtCore.Qt.LeftButton:
            self._selected = [edge]
            self._selected_dimension = None
            self.selectionChanged.emit(self.selection())
            channel, edge_obj = self._pattern.find_edge(edge)
            self._drag = {"edge": edge, "tick": self._tick_of_edge(edge),
                          "value": float(edge_obj.value) if channel.is_analog else None,
                          "analog": channel.is_analog, "index": self._pattern.channel_index(channel.id),
                          "moved": False}
            self.setCursor(QtCore.Qt.SizeAllCursor if channel.is_analog
                           else QtCore.Qt.SizeHorCursor)
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.pos()
        if self._pan is not None:
            delta = (pos.x() - self._pan["x"]) / max(self._scale, 1e-9)
            self._t0 = self._pan["t0"] - delta
            self.update()
            return
        if self._drag is not None:
            tick = max(int(round(self.tick_of(pos.x()))), 1)
            self._drag["tick"] = tick
            if self._drag["analog"]:
                self._drag["value"] = self._value_at_y(self._drag["index"], pos.y())
            self._drag["moved"] = True
            self.update()
            return
        edge = self.edge_at(pos)
        if edge != self._hover:
            self._hover = edge
            if edge:
                channel, _ = self._pattern.find_edge(edge)
                self.setCursor(QtCore.Qt.SizeAllCursor if channel.is_analog
                               else QtCore.Qt.SizeHorCursor)
            else:
                self.setCursor(QtCore.Qt.ArrowCursor)
        if self.dimension_at(pos) is not None:
            self.setCursor(QtCore.Qt.PointingHandCursor)

    def _value_at_y(self, index: int, y: float) -> float:
        top = self._lane_top(index)
        height = self._lane_height()
        low, high = self._capability.analog_range_v
        usable = max(height - 12, 1)
        fraction = (top + height - 6 - y) / usable
        fraction = min(max(fraction, 0.0), 1.0)
        raw = low + fraction * (high - low)
        return self._capability.quantize_voltage(raw)

    def mouseReleaseEvent(self, event):
        if self._pan is not None and event.button() == QtCore.Qt.MiddleButton:
            self._pan = None
            return
        if self._drag is None:
            return
        drag = self._drag
        self._drag = None
        self.setCursor(QtCore.Qt.ArrowCursor)
        if not drag["moved"]:
            self.update()
            return
        try:
            self._pattern.move_edge(drag["edge"], int(drag["tick"]),
                                    drag["value"] if drag["analog"] else None)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
        self.update()
        self.changed.emit()

    def mouseDoubleClickEvent(self, event):
        self._layout()
        dimension = self.dimension_at(event.pos())
        if dimension is None:
            return
        dim = self._pattern.dimensions[dimension]
        if dim.kind != "link":
            self.messageRaised.emit("派生标注只用于读数，不能改数值")
            return
        resolved = self._pattern.resolve()
        current = resolved[dim.b] - resolved[dim.a]
        value, ok = W.QInputDialog.getDouble(
            self, "设置时间差",
            f"{dim.a} → {dim.b}，单位 {self._pattern.timebase.unit_label}：",
            float(current), -10 ** 9, 10 ** 9, 0)
        if not ok:
            return
        ticks = int(round(value))
        try:
            self._pattern.move_edge(dim.b, resolved[dim.a] + ticks)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
        self.update()
        self.changed.emit()

    def wheelEvent(self, event):
        pos = event.pos()
        if pos.x() < GUTTER:
            return
        anchor = self.tick_of(pos.x())
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        self._user_zoomed = True
        self._scale = max(self._scale * factor, 1e-6)
        self._t0 = anchor - (pos.x() - GUTTER) / max(self._scale, 1e-9)
        self.update()

    def keyPressEvent(self, event):
        key = event.key()
        if key == QtCore.Qt.Key_F:
            self.fit()
            return
        if key == QtCore.Qt.Key_Escape:
            self._drag = None
            self._selected = []
            self.update()
            return
        if key in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self._delete_selection()
            return
        if key in (QtCore.Qt.Key_Left, QtCore.Qt.Key_Right) and self._selected:
            step = 10 if event.modifiers() & QtCore.Qt.ShiftModifier else 1
            direction = -1 if key == QtCore.Qt.Key_Left else 1
            resolved = self._pattern.resolve()
            for edge_id in self._selected:
                try:
                    self._pattern.move_edge(edge_id, resolved[edge_id] + step * direction)
                except PatternError as exc:
                    self.messageRaised.emit(str(exc))
                    break
            self.update()
            self.changed.emit()
            return
        super().keyPressEvent(event)

    # --------------------------------------------------------------- actions
    def _tick_of_edge(self, edge_id: str) -> int:
        return self._pattern.resolve()[edge_id]

    def _create_link(self, edge_id: str) -> None:
        if len(self._selected) != 1 or self._selected[0] == edge_id:
            self.messageRaised.emit("先选中一个沿，再 Ctrl+点击另一个沿来建立关系")
            return
        try:
            self._pattern.add_link(self._selected[0], edge_id)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self._selected = [edge_id]
        self.selectionChanged.emit(self.selection())
        self.update()
        self.changed.emit()

    def _create_note(self, edge_id: str) -> None:
        if len(self._selected) != 1 or self._selected[0] == edge_id:
            self.messageRaised.emit("先选中一个沿，再 Shift+点击另一个沿做标注")
            return
        try:
            self._pattern.add_note(self._selected[0], edge_id)
        except PatternError as exc:
            self.messageRaised.emit(str(exc))
            return
        self.update()
        self.changed.emit()

    def _delete_selection(self) -> None:
        if self._selected_dimension is not None:
            try:
                self._pattern.remove_dimension(self._selected_dimension)
            except (PatternError, IndexError) as exc:
                self.messageRaised.emit(str(exc))
            self._selected_dimension = None
            self.update()
            self.changed.emit()
            return
        if not self._selected:
            return
        for edge_id in list(self._selected):
            try:
                self._pattern.remove_edge(edge_id)
            except PatternError as exc:
                self.messageRaised.emit(str(exc))
                break
        self._selected = []
        self.selectionChanged.emit([])
        self.update()
        self.changed.emit()

    # ------------------------------------------------------------- lifecycle
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._user_zoomed:
            self._auto_scale()
