"""The canvas: time on x, and one band per timing scope.

The canvas is a time map, not a picture of a timeline. Its x axis **is** time: a
block's left edge is where it starts, its width is how long it lasts. What is free
is only the vertical direction (which row a block sits on) and the layout of the
whole scene.

A block of kind ``timing`` is drawn as a **band**: a scope that owns a stretch of
time and runs on its own resolution. Devices inside it are timed by it and sit
inside its band. A scope nested in another scope is drawn as an inset anchored at
its true start time, with its own scale; the inset is widened for reading, so it
says "×N 放大" and never pretends to be to scale.

Nothing is joined by lines: timing relations live in the edge table, not on the
canvas. Two read-only marks remain - ``×N`` on a scanned parameter, and a dashed
frame on a block the run waits for.
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from ..contracts import (
    BAND_HEADER, BAND_MIN_HEIGHT, BAND_MIN_WIDTH, BAND_PAD, BAND_ROW, CanvasError,
    DEFAULT_BLOCK_WIDTH, END_BOUND, END_EXPLICIT, END_OPEN,
    MIN_BLOCK_WIDTH, PARAM_COLUMNS, PARAM_ROW, TIMING, WAVEFORM,
)
from ..evidence import GLYPH, display_state
from . import theme

TOP_RULER = 34
LEFT = 24
GUTTER = 280            # a column beside a band: what triggers it / what it triggers
AXIS_PX = 1440.0
ROW_H = PARAM_ROW
HEADER_H = 30
OPEN_TAIL = 46
NESTED_H = 22


def fmt_time(ns):
    ns = float(ns)
    if ns == 0:
        return "0"
    if abs(ns) >= 1e6:
        return f"{ns / 1e6:g} ms"
    if abs(ns) >= 1e3:
        return f"{ns / 1e3:g} µs"
    return f"{ns:g} ns"


def _short(value):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        text = f"{value:.6g}"
        if "." not in text and "e" not in text and "n" not in text:
            text += ".0"
    else:
        text = str(value)
    return text if len(text) <= 12 else text[:11] + "…"


_PREVIEW_CACHE = {}


def _preview_samples(kind):
    """Real samples from the waveform editor's model, cached; [] if unavailable."""
    if kind in _PREVIEW_CACHE:
        return _PREVIEW_CACHE[kind]
    try:
        from ctrl.waveform_editor.model import DeviceProfile, default_definition, generate
        result = generate(default_definition(kind), DeviceProfile(kind=kind))
        channels = getattr(result, "channels", None) or {}
        first = next(iter(channels.values()), [])
        values = [float(item) for item in first]
        if len(values) > 240:
            step = len(values) / 240
            values = [values[int(index * step)] for index in range(240)]
        _PREVIEW_CACHE[kind] = values
    except Exception:
        _PREVIEW_CACHE[kind] = []
    return _PREVIEW_CACHE[kind]


class CanvasView(QtWidgets.QWidget):
    """Draws the document and turns pointer gestures into edit requests."""

    blockSelected = QtCore.pyqtSignal(str)
    selectionChanged = QtCore.pyqtSignal(list)
    parameterEdited = QtCore.pyqtSignal(str, str, object)
    startChanged = QtCore.pyqtSignal(str, float)
    durationChanged = QtCore.pyqtSignal(str, float)
    blockRemovalRequested = QtCore.pyqtSignal(str)
    nestedRequested = QtCore.pyqtSignal(str)
    waveformRequested = QtCore.pyqtSignal(str)
    bindingChanged = QtCore.pyqtSignal(str, str, str)
    timelineRequested = QtCore.pyqtSignal(str)
    messageRaised = QtCore.pyqtSignal(str)

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self._document = document
        self._selected = set()
        self._hover = ""
        self._drag = None
        self._pan = None
        self._band = None
        self._zoom = 1.0
        self._offset = QtCore.QPointF(0, 0)
        self._bands = {}
        self._band_content_top = {}
        self._zone = None
        self._geometry = {}
        self._param_rects = []
        self._nested_rects = {}
        self._tool_rects = {}
        self._editing = None
        self._run_scanned = {}
        self._run_gate = set()
        self._playhead = None
        self.setMinimumSize(900, 600)

    # ------------------------------------------------------------------ api
    def set_document(self, document):
        # An in-place edit hands back the same document object; keep the selection
        # so a drag does not lose what it is dragging.
        if document is not self._document:
            self._selected.clear()
        self._document = document
        self._cancel_editor()
        self._relayout()
        self.update()

    def set_run_marks(self, scanned=None, gate=None):
        self._run_scanned = dict(scanned or {})
        self._run_gate = set(gate or ())
        self.update()

    def set_playhead(self, ns):
        """Where the run has reached, in root time. ``None`` hides it."""
        self._playhead = None if ns is None else float(ns)
        self.update()

    def select_block(self, block_id, exclusive=True):
        if exclusive:
            self._selected = {block_id} if block_id else set()
        elif block_id:
            self._selected.add(block_id)
        self.selectionChanged.emit(sorted(self._selected))
        self.update()

    def selected_blocks(self):
        return sorted(self._selected)

    def zoom(self):
        return self._zoom

    def set_zoom(self, zoom, anchor=None):
        zoom = max(0.25, min(3.0, float(zoom)))
        if anchor is not None:
            before = self._to_scene(anchor)
            self._zoom = zoom
            after = self._to_scene(anchor)
            self._offset += (after - before) * zoom
        else:
            self._zoom = zoom
        self._relayout()
        self.update()

    def reset_view(self):
        self._zoom = 1.0
        self._offset = QtCore.QPointF(0, 0)
        self._relayout()
        self.update()

    def fit(self):
        bounds = self._bounds()
        if bounds is None:
            return
        available = QtCore.QRectF(self.rect()).adjusted(16, TOP_RULER + 12, -16, -16)
        scale = min(available.width() / max(1.0, bounds.width()),
                    available.height() / max(1.0, bounds.height()))
        self._zoom = max(0.25, min(1.4, scale))
        self._offset = QtCore.QPointF(available.left() - bounds.left() * self._zoom,
                                       available.top() - bounds.top() * self._zoom)
        self._relayout()
        self.update()

    # ------------------------------------------------------------- geometry
    def _bounds(self):
        if not self._bands and not self._geometry:
            return None
        rects = list(self._bands.values()) + list(self._geometry.values())
        if self._zone is not None:
            rects.append(self._zone)
        left = min(item.left() for item in rects)
        top = min(item.top() for item in rects)
        right = max(item.right() for item in rects)
        bottom = max(item.bottom() for item in rects)
        return QtCore.QRectF(left, top, right - left, bottom - top)

    def _to_scene(self, point):
        return QtCore.QPointF((point.x() - self._offset.x()) / self._zoom,
                              (point.y() - self._offset.y()) / self._zoom)

    def _to_view(self, point):
        return QtCore.QPointF(point.x() * self._zoom + self._offset.x(),
                              point.y() * self._zoom + self._offset.y())

    def _block_at(self, point):
        for block_id in reversed(list(self._geometry)):
            if self._geometry[block_id].contains(point):
                return block_id
        return ""

    def _band_at(self, point):
        for block_id in reversed(list(self._bands)):
            if self._bands[block_id].contains(point):
                return block_id
        return ""

    def _param_at(self, point):
        for block_id, key, rect in reversed(self._param_rects):
            if rect.contains(point):
                return block_id, key
        return "", ""

    def _nested_at(self, point):
        for block_id, rect in self._nested_rects.items():
            if rect.contains(point):
                return block_id
        return ""

    def _tool_at(self, point):
        for block_id, rect in self._tool_rects.items():
            if rect.contains(point):
                return block_id
        return ""

    def _scope_of(self, block):
        return block.parent

    def _band_span(self, block_id):
        """Span and width of the band a block is drawn in."""
        if block_id in self._bands:
            rect = self._bands[block_id]
            return self._document.block(block_id).duration_ns, rect.width()
        return float(self._document.axis_ns), AXIS_PX

    # ---------------------------------------------------------------- layout
    def _card_width(self, block):
        """A card is as wide as its own content needs; zoom fixes the rest."""
        metrics = QtGui.QFontMetrics(self.font())
        widest = 0
        if block.recipe:
            for group in block.recipe.get("groups", []):
                widest = max(widest, metrics.horizontalAdvance(
                    f"{group.get('kind', '')} · {group.get('summary', '')}"))
            return max(MIN_BLOCK_WIDTH, min(620.0, 170 + widest))
        for parameter in block.parameters:
            text = (metrics.horizontalAdvance(parameter.label)
                    + metrics.horizontalAdvance(_short(parameter.value))
                    + metrics.horizontalAdvance(parameter.unit))
            widest = max(widest, text)
        dense = 44 + widest * PARAM_COLUMNS + 34
        width = max(MIN_BLOCK_WIDTH, min(560.0, dense))
        return width

    @staticmethod
    def _is_timed(block):
        """One block = one wake-up: a device switched several times owns several blocks."""
        return bool(block.parent) and block.end == END_EXPLICIT and not block.recipe

    def _card_height(self, block):
        if self._is_timed(block):
            return HEADER_H + 16
        if block.recipe:
            return (HEADER_H + 8 + 34 + len(block.recipe.get("groups", [])) * 18
                    + 18 + NESTED_H)
        rows = (len(block.parameters) + PARAM_COLUMNS - 1) // PARAM_COLUMNS
        height = HEADER_H + 6 + rows * ROW_H + 6
        if block.summary:
            height += 16
        return height

    def _band_needs(self, block):
        """How wide a band must be to hold its own cards."""
        children = [item for item in self._document.children(block.id)
                    if item.kind != TIMING]
        widest = max([self._card_width(item) for item in children] or [0.0])
        return max(BAND_MIN_WIDTH, widest + 16)

    def _time_x(self, child, band_rect, span, width):
        """A card's left edge: its start time, clamped inside its own band."""
        width = min(width, max(8.0, band_rect.width() - 16))
        x = band_rect.left() + child.start_ns / span * band_rect.width()
        return min(max(x, band_rect.left() + 8), band_rect.right() - width - 8), width

    def _relayout(self):
        self._bands = {}
        self._geometry = {}
        self._param_rects = []
        self._nested_rects = {}
        self._tool_rects = {}
        self._band_content_top = {}
        self._zone = None
        y = TOP_RULER + 28
        root = [item for item in self._document.blocks if not item.parent]
        pre, post, rest = self._trigger_split(root)
        for block in root:
            if block.kind != TIMING:
                continue
            width = max(float(block.width or AXIS_PX), self._band_needs(block))
            # Room on the left for whatever triggers the band, on the right for what it
            # triggers: the ordering is read off the page, not off an arrow's routing.
            rect = QtCore.QRectF(LEFT + GUTTER, y, width, BAND_MIN_HEIGHT)
            self._layout_gutter(pre, LEFT, y)
            self._layout_band(block, rect)
            self._layout_post(post, rect)
            y = rect.bottom() + 24
        if pre or post:
            y = max(y, max((self._geometry[item.id].bottom() for item in pre + post),
                           default=y)) + 12
        y = self._layout_zone(rest, y + 16)
        self._extent = y
    def _trigger_split(self, root):
        """Outside blocks with a side: what leads into a band, and what follows it."""
        inside = {item.id for item in self._document.blocks if item.parent}
        bands = {item.id for item in root if item.kind == TIMING}
        by_id = {item.id: item for item in self._document.blocks}
        upstream, frontier = set(), list(bands)
        while frontier:
            node = frontier.pop()
            block = by_id.get(node)
            if block is None:
                continue
            for entry in block.triggers:
                source = entry.get("source", "")
                if source and source not in upstream:
                    upstream.add(source)
                    frontier.append(source)
        downstream, frontier = set(), list(bands | inside)
        while frontier:
            node = frontier.pop()
            block = by_id.get(node)
            if block is None:
                continue
            for entry in block.triggers:
                pass
            for other in self._document.blocks:
                if any(item.get("source") == node for item in other.triggers):
                    if other.id not in downstream:
                        downstream.add(other.id)
                        frontier.append(other.id)
        pre, post, rest = [], [], []
        for block in root:
            if block.kind == TIMING:
                continue
            if block.id in upstream:
                pre.append(block)
            elif block.id in downstream:
                post.append(block)
            else:
                rest.append(block)
        return pre, post, rest

    def _layout_gutter(self, blocks, x, top):
        cursor = top
        for block in blocks:
            rect = QtCore.QRectF(x, cursor, min(self._card_width(block), GUTTER - 20),
                                 self._card_height(block))
            self._geometry[block.id] = rect
            self._layout_card_body(block, rect)
            cursor = rect.bottom() + 12

    def _layout_post(self, blocks, band_rect):
        self._layout_gutter(blocks, band_rect.right() + 30, band_rect.top())

    def _layout_band(self, block, rect):
        """A scope frame: its instruction bars, the rest of its cards, then its insets."""
        self._bands[block.id] = rect
        span = max(1.0, block.duration_ns)
        content_top = rect.top() + BAND_HEADER + 26
        self._band_content_top[block.id] = content_top
        children = [item for item in self._document.children(block.id)
                    if item.kind != TIMING]
        nested = [item for item in self._document.children(block.id)
                  if item.kind == TIMING]
        rest = list(children)
        cursor = content_top
        placed = sorted([item for item in rest if item.placed],
                        key=lambda item: (item.y, item.start_ns))
        flowing = sorted([item for item in rest if not item.placed],
                         key=lambda item: (item.start_ns, item.y))
        bottoms = [cursor]
        for child in placed:
            bottom = self._place_card(child, rect, span, content_top + float(child.y))
            bottoms.append(bottom)
        cursor = max(bottoms) + 8
        for child in flowing:
            bottom = self._place_card(child, rect, span, cursor)
            bottoms.append(bottom)
            cursor = bottom + 8
        cursor = max(bottoms) + 12
        for child in nested:
            width = min(self._band_needs(child), rect.width() - 16)
            x = rect.left() + child.start_ns / span * rect.width()
            x = min(max(x, rect.left() + 8), rect.right() - width - 8)
            child_rect = QtCore.QRectF(x, cursor, width, BAND_MIN_HEIGHT)
            self._layout_band(child, child_rect)
            cursor = child_rect.bottom() + 12
        rect.setHeight(max(BAND_MIN_HEIGHT, cursor + BAND_PAD - rect.top()))

    def _pack_timed(self, blocks, band_rect, span, top):
        """Instruction bars: y is free, so pack them into as few rows as fit."""
        if not blocks:
            return top
        lane_height = 22.0
        ends = []
        for child in sorted(blocks, key=lambda item: item.start_ns):
            width = max(5.0, child.duration_ns / span * band_rect.width())
            width = min(width, max(5.0, band_rect.width() - 4))
            if child.placed:
                x, width = self._time_x(child, band_rect, span, width)
                self._geometry[child.id] = QtCore.QRectF(
                    x, top + float(child.y), width, self._card_height(child))
                continue
            x = band_rect.left() + child.start_ns / span * band_rect.width()
            x = min(max(x, band_rect.left() + 8), max(band_rect.left() + 2, band_rect.right() - width - 8))
            lane = next((index for index, end in enumerate(ends) if x >= end + 4),
                        None)
            if lane is None:
                ends.append(0.0)
                lane = len(ends) - 1
            ends[lane] = x + width
            rect = QtCore.QRectF(x, top + lane * lane_height, width,
                                 self._card_height(child))
            self._geometry[child.id] = rect
        return top + max(1, len(ends)) * lane_height + 6

    def _place_card(self, child, band_rect, span, top):
        """One card inside its band: x from its start time, y from the caller."""
        width = self._card_width(child)
        x, width = self._time_x(child, band_rect, span, width)
        top = max(top, band_rect.top() + BAND_HEADER + 20)
        child_rect = QtCore.QRectF(x, top, width, self._card_height(child))
        self._geometry[child.id] = child_rect
        self._layout_card_body(child, child_rect)
        return child_rect.bottom()

    def _layout_zone(self, blocks, top):
        """Devices with no scope: written once per scan point, so no axis of their own."""
        if not blocks:
            return top
        pad = 14
        inner_top = top + BAND_HEADER + 12
        columns = 3
        cursor_x, cursor_y, row_h, column = LEFT + pad, inner_top, 0.0, 0
        rects = {}
        for block in blocks:
            width = float(block.width) if block.width else self._card_width(block)
            height = self._card_height(block)
            if block.placed:
                left = max(float(block.x), LEFT + 4)
                card_top = max(float(block.y), inner_top)
            else:
                left, card_top = cursor_x, cursor_y
            rects[block.id] = QtCore.QRectF(left, card_top, width, height)
            if block.placed:
                continue
            row_h = max(row_h, height)
            column += 1
            if column >= columns:
                column, cursor_x = 0, LEFT + pad
                cursor_y += row_h + 12
                row_h = 0.0
            else:
                cursor_x += width + 14
        right = max(rect.right() for rect in rects.values())
        bottom = max(rect.bottom() for rect in rects.values())
        self._zone = QtCore.QRectF(LEFT, top, max(AXIS_PX, right - LEFT + pad),
                                   bottom - top + pad)
        for block_id, rect in rects.items():
            self._geometry[block_id] = rect
            self._layout_card_body(self._document.block(block_id), rect)
        return self._zone.bottom() + 18

    def _layout_card_body(self, block, rect):
        if self._is_timed(block):
            return
        for index, parameter in enumerate(block.parameters):
            row, column = divmod(index, PARAM_COLUMNS)
            column_width = (rect.width() - 24) / PARAM_COLUMNS
            left = rect.left() + 12 + column * column_width
            top = rect.top() + HEADER_H + 4 + row * ROW_H
            self._param_rects.append(
                (block.id, parameter.key, QtCore.QRectF(left, top, column_width, ROW_H)))
        if block.channels or block.nested:
            self._nested_rects[block.id] = QtCore.QRectF(
                rect.left() + 10, rect.bottom() - NESTED_H - 2, rect.width() - 20, NESTED_H)
        if block.kind == WAVEFORM:
            self._tool_rects[block.id] = QtCore.QRectF(
                rect.left() + 10, rect.bottom() - NESTED_H - 2, rect.width() - 20, NESTED_H)



    # ----------------------------------------------------------------- paint
    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QtGui.QColor(theme.BG))
        painter.save()
        painter.translate(self._offset)
        painter.scale(self._zoom, self._zoom)
        self._paint_grid(painter)
        if self._zone is not None:
            self._paint_zone(painter)
        for block in self._document.blocks:
            if block.kind == TIMING and block.id in self._bands:
                self._paint_band(painter, block)
        for block in self._document.blocks:
            if block.kind != TIMING and block.id in self._geometry:
                self._paint_card(painter, block)
        self._paint_triggers(painter)
        self._paint_playhead(painter)
        painter.restore()
        self._paint_ruler(painter)

    def _paint_grid(self, painter):
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE), 1))
        step = 60.0
        left = 0.0 - 4000
        x = left
        while x < AXIS_PX + 200:
            painter.drawLine(QtCore.QPointF(x, TOP_RULER), QtCore.QPointF(x, self._extent))
            x += step
        y = TOP_RULER
        while y < self._extent:
            painter.drawLine(QtCore.QPointF(-4000, y), QtCore.QPointF(AXIS_PX + 200, y))
            y += 24

    def _paint_ruler(self, painter):
        painter.setPen(QtGui.QColor(theme.FAINT))
        font = QtGui.QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        legend = ("x 就是时间 · 每个区域有自己的刻度、可拖宽（改比例不改跨度）"
                  " · 右端：实线=明确结束 / 橙色虚线=到区域结束 / 点线=保持"
                  " · ×N=被扫描 · 绿虚框=本点等它就绪 · 箭头=触发（空间之外的先后）")
        painter.drawText(QtCore.QRectF(10, 6, self.width() - 20, 16),
                         QtCore.Qt.AlignLeft, legend)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1))
        painter.drawLine(0, TOP_RULER, self.width(), TOP_RULER)

    def _paint_zone(self, painter):
        """The devices that are written once per scan point and then hold."""
        rect = self._zone
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1, QtCore.Qt.DashLine))
        painter.setBrush(QtGui.QColor(theme.PANEL))
        painter.drawRoundedRect(rect, 8, 8)
        font = QtGui.QFont(self.font())
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.FG))
        painter.drawText(QtCore.QRectF(rect.left() + 10, rect.top() + 4, 460, 16),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                         "触发与独立设备")
        font.setBold(False)
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.MUTED))
        painter.drawText(QtCore.QRectF(rect.left() + 10, rect.top() + 20,
                                       rect.width() - 20, 14),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                         "这里不是时间轴：排布只看触发先后，箭头指向被触发的对象")

    def trigger_paths(self):
        """Arrows for the triggers that come from outside a space.

        Inside a space, position on x already means time; between spaces there is no
        common axis, so the only ordering fact is the trigger - and that is an arrow.
        """
        spaces = [self._bands[item.id] for item in self._document.blocks
                  if item.kind == TIMING and item.id in self._bands]
        paths = []
        for block in self._document.blocks:
            target = self._geometry.get(block.id)
            if target is None or block.parent:
                continue                    # a block inside a space is placed by time
            if any(space.contains(target.center()) for space in spaces):
                continue
            lane = 0
            for entry in block.triggers:
                source = self._bands.get(entry.get("source", ""))
                if source is None:
                    source = self._geometry.get(entry.get("source", ""))
                if source is None or source.contains(target.center()):
                    continue
                paths.append({"from": source, "to": target, "lane": lane,
                              "entry": entry})
                lane += 1
        return paths

    def _paint_triggers(self, painter):
        paths = self.trigger_paths()
        if not paths:
            return
        font = QtGui.QFont(self.font())
        font.setPixelSize(10)
        colour = QtGui.QColor(theme.C_TRIGGER)
        for item in paths:
            source, target = item["from"], item["to"]
            entry = item["entry"]
            # Run down the left margin instead of across the cards.
            lane = LEFT - 14 - item["lane"] * 10
            upward = target.center().y() < source.center().y()
            start = QtCore.QPointF(source.left() + 6, source.center().y())
            end = QtCore.QPointF(target.left() + 26,
                                 target.bottom() if upward else target.top())
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(colour, 1.4))
            painter.drawPolyline(QtGui.QPolygonF([
                start, QtCore.QPointF(lane, start.y()),
                QtCore.QPointF(lane, end.y()), end]))
            painter.setBrush(colour)
            painter.setPen(QtCore.Qt.NoPen)
            tip = -7 if upward else 7
            painter.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(end.x() - 4, end.y() - tip),
                QtCore.QPointF(end.x() + 4, end.y() - tip),
                QtCore.QPointF(end.x(), end.y())]))
            note = str(entry.get("note", ""))
            delay = float(entry.get("delay_ns", 0.0) or 0.0)
            label = note
            if delay:
                label = (label + " · " if label else "") + f"+{fmt_time(delay)}"
            if not label:
                continue
            painter.setFont(font)
            painter.setPen(colour)
            metrics = QtGui.QFontMetrics(font)
            width = min(260, metrics.horizontalAdvance(label) + 8)
            painter.setBrush(QtGui.QColor(theme.PANEL))
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawRoundedRect(QtCore.QRectF(lane + 6, start.y() - 16, width, 14), 3, 3)
            painter.setPen(colour)
            painter.drawText(QtCore.QRectF(lane + 10, start.y() - 16, width - 4, 14),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, label)

    def _paint_playhead(self, painter):
        if self._playhead is None:
            return
        for block in self._document.blocks:
            if block.kind != TIMING or block.id not in self._bands:
                continue
            rect = self._bands[block.id]
            local = self._playhead - block.start_ns
            if not 0 <= local <= block.duration_ns:
                continue
            x = rect.left() + local / max(1.0, block.duration_ns) * rect.width()
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.C_FAILED), 2))
            painter.drawLine(QtCore.QPointF(x, rect.top()),
                             QtCore.QPointF(x, rect.bottom()))
            painter.setBrush(QtGui.QColor(theme.C_FAILED))
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(x - 5, rect.top() - 7),
                QtCore.QPointF(x + 5, rect.top() - 7),
                QtCore.QPointF(x, rect.top()),
            ]))

    def _paint_band(self, painter, block):
        rect = self._bands[block.id]
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1))
        painter.setBrush(QtGui.QColor(theme.PANEL))
        painter.drawRoundedRect(rect, 8, 8)
        if block.id in self._run_gate:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.ACCENT), 1.2, QtCore.Qt.DashLine))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 10, 10)

        font = QtGui.QFont(self.font())
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.FG))
        painter.drawText(QtCore.QRectF(rect.left() + 10, rect.top() + 4, 340, 16),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, block.name)
        font.setBold(False)
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.MUTED))
        scale = (f"范围 {fmt_time(block.duration_ns)} · 分辨率 {fmt_time(block.resolution_ns)}"
                 f" · 起点 {fmt_time(block.start_ns)}")
        if block.trigger_source:
            scale += f" · 起于 {block.trigger_source}"
        painter.drawText(QtCore.QRectF(rect.left() + 10, rect.top() + 20, rect.width() - 300, 14),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, scale)
        painter.setPen(QtGui.QColor(theme.FAINT))
        painter.drawText(QtCore.QRectF(rect.right() - 250, rect.top() + 4, 240, 16),
                         QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, block.device)
        self._paint_band_note(painter, block, rect)
        self._paint_band_ruler(painter, block, rect)
        if block.channels or block.nested:
            self._paint_nested_chip(painter, block, rect)

    def _paint_band_note(self, painter, block, rect):
        """What this scope is, and where its sequence is edited: not here."""
        font = QtGui.QFont(self.font())
        font.setPixelSize(10)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.MUTED))
        count = len(block.channels)
        note = (f"{count} 个通道 · 序列在「时序编辑」页里改，画布只放配置"
                if count else "没有通道")
        painter.drawText(QtCore.QRectF(rect.left() + 10, rect.top() + BAND_HEADER + 4,
                                       rect.width() - 20, 14),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, note)

    def _paint_band_ruler(self, painter, block, rect):
        """Ticks in this scope's own scale: the whole point of a band."""
        y = rect.bottom() - 12
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE), 1))
        painter.drawLine(QtCore.QPointF(rect.left() + 10, y), QtCore.QPointF(rect.right() - 10, y))
        font = QtGui.QFont(self.font())
        font.setPixelSize(9)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.FAINT))
        ticks = 8
        for index in range(ticks + 1):
            fraction = index / ticks
            x = rect.left() + 10 + fraction * (rect.width() - 20)
            painter.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(x, y + 4))
            value = block.duration_ns * fraction
            painter.drawText(QtCore.QRectF(x - 30, y + 4, 60, 10),
                             QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop, fmt_time(value))

    def _paint_card(self, painter, block):
        rect = self._geometry.get(block.id)
        if rect is None:
            return

        selected = block.id in self._selected
        body = QtCore.QRectF(rect)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, 18))
        painter.drawRoundedRect(body.translated(0, 2), 8, 8)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1))
        painter.setBrush(QtGui.QColor(theme.PANEL))
        painter.drawRoundedRect(body, 8, 8)
        if block.end == END_OPEN:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1, QtCore.Qt.DotLine))
            painter.drawLine(QtCore.QPointF(body.right() + 4, body.top() + 8),
                             QtCore.QPointF(body.right() + 22, body.bottom() - 8))
        elif block.end == END_BOUND:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.C_TRIGGER), 1.6, QtCore.Qt.DashLine))
            painter.drawLine(QtCore.QPointF(body.right(), body.top() + 5),
                             QtCore.QPointF(body.right(), body.bottom() - 5))
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(block.color))
        painter.drawRoundedRect(QtCore.QRectF(body.left(), body.top(), 5, body.height()), 2, 2)
        if selected:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.ACCENT), 2))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 9, 9)
        elif block.id == self._hover:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.LINE2), 1.4))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 9, 9)
        if block.id in self._run_gate:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.ACCENT), 1.2, QtCore.Qt.DashLine))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 10, 10)
        self._paint_card_header(painter, block, body)
        if block.recipe:
            self._paint_recipe(painter, block, body)
        elif self._is_timed(block):
            self._paint_activation(painter, block, body)
        else:
            self._paint_parameters(painter, block, body)
        self._paint_nested_chip(painter, block, rect)
        self._paint_tool_chip(painter, block)

    def _paint_tool_chip(self, painter, block):
        chip = self._tool_rects.get(block.id)
        if chip is None:
            return
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(theme.ACCENT_SOFT))
        painter.drawRoundedRect(chip, 4, 4)
        font = QtGui.QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.ACCENT))
        painter.drawText(chip, QtCore.Qt.AlignCenter, "波形工作台 ▸")

    def _paint_card_header(self, painter, block, body):
        font = QtGui.QFont(self.font())
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.FG))
        painter.drawText(QtCore.QRectF(body.left() + 14, body.top() + 3, body.width() - 100, 20),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, block.name)
        font.setBold(False)
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.MUTED))
        tag = {"software": "配置", "waveform": "波形", "edge": "时序",
               "external": "外部", "timing": "区域"}.get(block.kind, "")
        painter.drawText(QtCore.QRectF(body.right() - 66, body.top() + 3, 58, 20),
                         QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, tag)
        painter.setPen(QtGui.QColor(theme.FAINT))
        line = f"{fmt_time(block.start_ns)} 起"
        if block.end == END_EXPLICIT:
            line += f" · 长 {fmt_time(block.duration_ns)}"
        elif block.end == END_OPEN:
            line += " · 保持"
        else:
            line += " · 到区域结束"
        painter.drawText(QtCore.QRectF(body.left() + 14, body.top() + 18, body.width() - 24, 14),
                         QtCore.Qt.AlignLeft, line)

    def _paint_recipe(self, painter, block, body):
        """A waveform block is a recipe: a segment tree and a pulse preview."""
        recipe = block.recipe or {}
        top = body.top() + HEADER_H + 4
        strip = QtCore.QRectF(body.left() + 12, top, body.width() - 24, 26)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(theme.PANEL2))
        painter.drawRoundedRect(strip, 4, 4)
        groups = recipe.get("groups") or []
        samples = _preview_samples(recipe.get("preview_kind", "AWG"))
        if samples:
            poly = QtGui.QPolygonF()
            peak = max(abs(value) for value in samples) or 1.0
            for index, value in enumerate(samples):
                px = strip.left() + 2 + (strip.width() - 4) * index / max(1, len(samples) - 1)
                py = strip.center().y() - value / peak * (strip.height() / 2 - 3)
                poly.append(QtCore.QPointF(px, py))
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.ACCENT), 1.2))
            painter.drawPolyline(poly)
            groups = groups  # the tree below still describes the segments
        total = max(1, sum(int(item.get("span_pct", 10)) for item in groups))
        x = strip.left() + 2
        for index, item in enumerate(groups):
            width = (strip.width() - 4) * int(item.get("span_pct", 10)) / total
            colour = QtGui.QColor(theme.TRACK_COLORS[index % len(theme.TRACK_COLORS)])
            colour.setAlpha(190)
            if not samples:
                painter.setBrush(colour)
                painter.drawRect(QtCore.QRectF(x, strip.top() + 4, max(2.0, width - 2),
                                               strip.height() - 8))
            x += width
        font = QtGui.QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        y = strip.bottom() + 2
        for index, item in enumerate(groups):
            painter.setPen(QtGui.QColor(theme.FAINT))
            painter.drawText(QtCore.QRectF(body.left() + 14, y, 16, 16),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, str(index + 1))
            painter.setPen(QtGui.QColor(theme.FG))
            painter.drawText(QtCore.QRectF(body.left() + 32, y, 110, 16),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, item["name"])
            painter.setPen(QtGui.QColor(theme.MUTED))
            painter.drawText(QtCore.QRectF(body.left() + 140, y, body.width() - 154, 16),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                             f"{item.get('kind', '')} · {item.get('summary', '')}")
            y += 18
        painter.setPen(QtGui.QColor(theme.FAINT))
        painter.drawText(QtCore.QRectF(body.left() + 14, y, body.width() - 28, 14),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                         recipe.get("globals", ""))

    def _paint_activation(self, painter, block, body):
        """A wake-up block: when it runs, and which line carries it."""
        font = QtGui.QFont(self.font())
        font.setPixelSize(10)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.MUTED))
        span = f"{fmt_time(block.start_ns)}–{fmt_time(block.start_ns + block.duration_ns)}"
        painter.drawText(QtCore.QRectF(body.left() + 14, body.top() + 30,
                                       body.width() - 28, 14),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, span)
        painter.setPen(QtGui.QColor(theme.FAINT))
        painter.drawText(QtCore.QRectF(body.left() + 14, body.top() + 44,
                                       body.width() - 28, 12),
                         QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, block.summary)

    def _paint_parameters(self, painter, block, body):
        font = QtGui.QFont(self.font())
        font.setPixelSize(13)
        painter.setFont(font)
        column_width = (body.width() - 24) / PARAM_COLUMNS
        for index, parameter in enumerate(block.parameters):
            row, column = divmod(index, PARAM_COLUMNS)
            left = body.left() + 12 + column * column_width
            top = body.top() + HEADER_H + 4 + row * ROW_H
            state, _ = display_state(parameter)
            colour = QtGui.QColor(theme.state_color(state))
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(colour)
            painter.drawRect(QtCore.QRectF(left, top + 3, 3, ROW_H - 8))
            count = self._run_scanned.get((block.id, parameter.key))
            metrics = QtGui.QFontMetrics(font)
            unit_w = 0.0
            if parameter.unit:
                unit_w = min(column_width * 0.32,
                             metrics.horizontalAdvance(parameter.unit) + 3.0)
            badge_w = 24.0 if count else 0.0
            leftover = max(20.0, column_width - 10.0 - unit_w - badge_w - 10.0)
            label_w = leftover * 0.40
            value_w = leftover * 0.60
            painter.setPen(QtGui.QColor(theme.MUTED))
            painter.drawText(QtCore.QRectF(left + 7, top, label_w, ROW_H - 2),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, parameter.label)
            painter.setPen(QtGui.QColor(theme.FG))
            value = parameter.draft if parameter.draft is not None else parameter.value
            painter.drawText(QtCore.QRectF(left + 7 + label_w, top, value_w, ROW_H - 2),
                             QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter, _short(value))
            painter.setPen(QtGui.QColor(theme.FAINT))
            painter.drawText(QtCore.QRectF(left + 7 + label_w + value_w + 2, top,
                                           unit_w, ROW_H - 2),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, parameter.unit)
            painter.setPen(colour)
            painter.drawText(QtCore.QRectF(left + column_width - 12, top, 10, ROW_H - 2),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, GLYPH.get(state, "·"))
            if count:
                badge = QtGui.QFont(font)
                badge.setPixelSize(10)
                badge.setBold(True)
                painter.setFont(badge)
                painter.setPen(QtGui.QColor(theme.ACCENT))
                painter.drawText(QtCore.QRectF(left + 7 + label_w + value_w + unit_w, top,
                                               badge_w, ROW_H - 2),
                                 QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, f"×{count}")
                painter.setFont(font)
        if not block.parameters:
            painter.setPen(QtGui.QColor(theme.FAINT))
            painter.drawText(QtCore.QRectF(body.left() + 14, body.top() + HEADER_H + 4,
                                           body.width() - 28, 18),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter,
                             block.summary or "无参数")

    def _paint_nested_chip(self, painter, block, rect):
        chip = self._nested_rects.get(block.id)
        if chip is None:
            return
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(theme.ACCENT_SOFT))
        painter.drawRoundedRect(chip, 4, 4)
        font = QtGui.QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.ACCENT))
        label = "进入区域 ▸" if block.kind == TIMING else "进入通道 ▸"
        painter.drawText(chip, QtCore.Qt.AlignCenter, label)

    # ---------------------------------------------------------------- events
    def mousePressEvent(self, event):
        point = self._to_scene(event.pos())
        if event.button() == QtCore.Qt.MiddleButton:
            self._pan = (event.pos(), QtCore.QPointF(self._offset))
            return
        if event.button() != QtCore.Qt.LeftButton:
            return
        tool = self._tool_at(point)
        if tool:
            self.waveformRequested.emit(tool)
            return
        nested = self._nested_at(point)
        if nested:
            self.nestedRequested.emit(nested)
            return
        hit = self._block_at(point) or self._band_at(point)
        if not hit:
            self._selected.clear()
            self.selectionChanged.emit([])
            self._pan = (event.pos(), QtCore.QPointF(self._offset))
            self.update()
            return
        block = self._document.block(hit)
        if event.modifiers() & QtCore.Qt.ShiftModifier:
            self.select_block(hit, exclusive=False)
        else:
            self.select_block(hit)
        self.blockSelected.emit(hit)
        if self._near_right_edge(hit, point):
            self._drag = {"block": hit, "start": point, "moved": False,
                          "rect": QtCore.QRectF(self._geometry.get(hit)
                                                or self._bands.get(hit)),
                          "edge": True, "duration": block.duration_ns}
            return
        if block.kind == TIMING:
            # A scope frame is a surface, not a card: dragging it pans the view.
            self._pan = (event.pos(), QtCore.QPointF(self._offset))
            return
        # A card moves as soon as the pointer does; the document is touched only
        # on release, so one drag is one edit and not sixty.
        self._drag = {"block": hit, "start": point, "moved": False,
                      "rect": QtCore.QRectF(self._geometry[hit]), "edge": False,
                      "start_ns": block.start_ns,
                      "content_top": self._band_content_top.get(block.parent, 0.0),
                      "zone_top": ((self._zone.top() + BAND_HEADER + 12)
                                    if self._zone is not None else 0.0)}

    def _near_right_edge(self, block_id, point):
        rect = self._geometry.get(block_id) or self._bands.get(block_id)
        return bool(rect) and abs(point.x() - rect.right()) < 8

    def mouseMoveEvent(self, event):
        point = self._to_scene(event.pos())
        if self._pan is not None:
            origin, offset = self._pan
            self._offset = offset + QtCore.QPointF(event.pos() - origin)
            self.update()
            return
        if self._drag is not None:
            self._drag_to(point)
            return
        hover = self._block_at(point) or self._band_at(point)
        edge = bool(hover) and self._near_right_edge(hover, point)
        self.setCursor(QtCore.Qt.SizeHorCursor if edge else QtCore.Qt.ArrowCursor)
        if hover != self._hover:
            self._hover = hover
            self.update()

    def _drag_to(self, point):
        """Move what is being dragged. Nothing reaches the document until release."""
        drag = self._drag
        block = self._document.block(drag["block"])
        dx = point.x() - drag["start"].x()
        dy = point.y() - drag["start"].y()
        if not drag["moved"] and abs(dx) < 3 and abs(dy) < 3:
            return
        drag["moved"] = True
        rect = QtCore.QRectF(drag["rect"])
        if drag["edge"] and block.kind == TIMING:
            self._document.set_width(block.id, max(BAND_MIN_WIDTH, rect.width() + dx))
            self._relayout()
            self.update()
            return
        if drag["edge"]:
            if not block.parent and block.end == END_OPEN:
                # No scope and no end: there is no length to drag.
                return
            span, width = self._band_span(block.parent)
            duration = max(0.0, drag["duration"] + dx / max(1.0, width) * span)
            rect.setWidth(max(24.0, rect.width() + dx))
            self._geometry[block.id] = rect
            drag["result"] = ("duration", duration)
            self.update()
            return
        if block.parent:
            span, width = self._band_span(block.parent)
            resolution = self._resolution_of(block)
            start = drag["start_ns"] + dx / max(1.0, width) * span
            start = max(0.0, round(start / resolution) * resolution)
            moved_x = drag["rect"].left() + (start - drag["start_ns"]) / span * width
            # Horizontal is time; vertical is the row the user picked.
            moved_y = max(drag["content_top"], drag["rect"].top() + dy)
            rect.moveTo(moved_x, moved_y)
            self._geometry[block.id] = rect
            drag["result"] = ("start", start, moved_y - drag["content_top"])
        else:
            # No scope, so no time: both axes are free placement.
            moved_x = max(LEFT + 4, drag["rect"].left() + dx)
            moved_y = max(drag["zone_top"] or 0.0, drag["rect"].top() + dy)
            rect.moveTo(round(moved_x / 8.0) * 8.0, round(moved_y / 8.0) * 8.0)
            self._geometry[block.id] = rect
            drag["result"] = ("move", rect.left(), rect.top())
        self.update()

    def _resolution_of(self, block):
        if block.kind == TIMING:
            return max(1.0, block.resolution_ns)
        if block.parent:
            return max(1.0, self._document.block(block.parent).resolution_ns)
        return 1000.0

    def mouseReleaseEvent(self, event):
        if self._pan is not None:
            self._pan = None
            return
        drag = self._drag
        self._drag = None
        self._band = None
        if drag is None or not drag["moved"]:
            return
        result = drag.get("result")
        if result is None:
            return
        block_id = drag["block"]
        if result[0] == "move":
            self._document.place_block(block_id, result[1], result[2])
            self._relayout()
            self.update()
            self.messageRaised.emit(
                f"已摆放 {self._document.block(block_id).name}（只动位置，不进编译）")
        elif result[0] == "start":
            self._document.place_block(block_id, y=result[2])
            self.startChanged.emit(block_id, result[1])
        elif result[0] == "duration":
            self.durationChanged.emit(block_id, result[1])

    def binding_actions(self, block_id):
        """The wiring menu a device block offers: one line per channel of its scope."""
        block = self._document.block(block_id)
        if block.kind == TIMING or not block.parent:
            return []
        scope = self._document.block(block.parent)
        entries = []
        for channel in scope.channels:
            label = channel.name if channel.number is None else (
                f"{channel.number:02d} · {channel.name}")
            if channel.device_id and channel.device_id != block.device_id:
                owner = next((item for item in self._document.blocks
                              if item.device_id == channel.device_id), None)
                label += f"（现接 {owner.name if owner else channel.device_id}）"
            entries.append({"channel_id": channel.id, "label": label,
                            "checked": channel.device_id == block.device_id})
        return entries

    def contextMenuEvent(self, event):
        """Right-click a device inside a frame: bind it to one of that scope's lines."""
        point = self._to_scene(event.pos())
        hit = self._block_at(point)
        if not hit:
            return
        block = self._document.block(hit)
        if block.kind == TIMING or not block.device_id:
            return
        menu = QtWidgets.QMenu(self)
        entries = self.binding_actions(block.id)
        if not entries:
            label = menu.addAction("不在任何时序框里：先摆进一个框，再选它接到哪一路")
            label.setEnabled(False)
        else:
            scope = self._document.block(block.parent)
            sub = menu.addMenu(f"通道绑定 · {scope.name}")
            for entry in entries:
                action = sub.addAction(entry["label"])
                action.setCheckable(True)
                action.setChecked(entry["checked"])
                action.setToolTip("勾上＝这一路接这台设备；再点一次＝解除")
                action.triggered.connect(
                    lambda checked, scope_id=scope.id, key=entry["channel_id"],
                    uid=block.device_id:
                    self.bindingChanged.emit(scope_id, key, uid if checked else ""))
        menu.addSeparator()
        reveal = menu.addAction("在时序表格里看这一块")
        reveal.triggered.connect(lambda: self.timelineRequested.emit(block.id))
        menu.exec_(event.globalPos())

    def mouseDoubleClickEvent(self, event):
        point = self._to_scene(event.pos())
        block_id, key = self._param_at(point)
        if block_id:
            self._begin_edit(block_id, key)
            return
        hit = self._block_at(point) or self._band_at(point)
        if not hit:
            return
        block = self._document.block(hit)
        if block.channels or block.nested:
            self.nestedRequested.emit(hit)

    def wheelEvent(self, event):
        if event.modifiers() & QtCore.Qt.ControlModifier:
            factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            self.set_zoom(self._zoom * factor, event.pos())
            return
        delta = event.angleDelta().y() or event.angleDelta().x()
        self._offset += QtCore.QPointF(0, delta * 0.6)
        self.update()

    def keyPressEvent(self, event):
        if event.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            for block_id in list(self._selected):
                self.blockRemovalRequested.emit(block_id)
            return
        if event.key() == QtCore.Qt.Key_F:
            self.fit()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------ in-place edit
    def _begin_edit(self, block_id, key):
        block = self._document.block(block_id)
        parameter = block.parameter(key)
        if not parameter.editable:
            self.messageRaised.emit(f"{parameter.label} 由公式派生，不能直接改")
            return
        rect = None
        for item_block, item_key, item_rect in self._param_rects:
            if item_block == block_id and item_key == key:
                rect = item_rect
                break
        if rect is None:
            return
        view = self._to_view(QtCore.QPointF(rect.left(), rect.top()))
        editor = QtWidgets.QLineEdit(self)
        self._editing = (editor, block_id, key)
        editor.setText("" if parameter.value is None else str(parameter.value))
        editor.setGeometry(int(view.x()), int(view.y()),
                           int(rect.width() * self._zoom), int(ROW_H * self._zoom))
        editor.selectAll()
        editor.show()
        editor.setFocus()
        editor.installEventFilter(self)

    def eventFilter(self, obj, event):
        if self._editing and obj is self._editing[0]:
            if event.type() == QtCore.QEvent.KeyPress and event.key() == QtCore.Qt.Key_Escape:
                self._cancel_editor()
                return True
            if event.type() == QtCore.QEvent.FocusOut:
                self._commit_editor()
                return True
        return super().eventFilter(obj, event)

    def _commit_editor(self):
        if not self._editing:
            return
        editor, block_id, key = self._editing
        text = editor.text()
        self._editing = None
        editor.deleteLater()
        parameter = self._document.block(block_id).parameter(key)
        try:
            if isinstance(parameter.value, float):
                value = float(text)
            elif isinstance(parameter.value, int) and not isinstance(parameter.value, bool):
                value = int(float(text))
            elif isinstance(parameter.value, bool):
                value = text.strip().lower() in ("1", "true", "是", "开")
            else:
                value = text
        except ValueError:
            self.messageRaised.emit(f"「{text}」不是数值")
            return
        self.parameterEdited.emit(block_id, key, value)

    def _cancel_editor(self):
        if self._editing:
            editor = self._editing[0]
            self._editing = None
            editor.deleteLater()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._cancel_editor()
