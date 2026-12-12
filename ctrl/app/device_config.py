"""Device configuration: a paged grid of device blocks, layout remembered locally."""
from __future__ import annotations

import json
import math
import time
from copy import deepcopy
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.device_blocks import block_for, device_kind, device_label

COLS, ROWS = 8, 6
MARGIN = 18
GAP = 8
GRIP_H = 22
EDGE = 40
EDGE_DWELL = 0.45      # how long the pointer must rest at an edge before a page turn


def block_size(device, block=None):
    """Block-owned default; user size lives in layout.json, not registry."""
    if block is not None and getattr(block, "default_size", None):
        return block.default_size
    kind = device_kind(device)
    if kind == "timing":
        return COLS, 3          # a timing editor runs across the whole screen
    if kind == "complex":
        return 2, 2
    return 1, 1


class CellFrame(QtWidgets.QFrame):
    """One device block on the grid, draggable by its title bar."""

    def __init__(self, uid, title, body, canvas, parent=None):
        super().__init__(canvas)
        self.uid, self.canvas = uid, canvas
        self.body = body
        self.setObjectName("cell")
        self.setStyleSheet(
            "QFrame#cell { background:#ffffff; border:1px solid #e0e4ea; border-radius:8px; }"
            "QFrame#cell[selected=\"true\"] { border:2px solid #3b82f6; }")
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(8, 4, 8, 6)
        box.setSpacing(4)
        self.title = QtWidgets.QLabel(title)
        self.title.setTextFormat(QtCore.Qt.PlainText)
        self.title.setStyleSheet("font-weight:600; color:#253d52;")
        self.title.setCursor(QtCore.Qt.OpenHandCursor)
        self.title.setFixedHeight(GRIP_H)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(self.title, 1)
        self.header_actions = QtWidgets.QHBoxLayout()
        self.header_actions.setContentsMargins(0, 0, 0, 0)
        self.header_actions.setSpacing(4)
        header.addLayout(self.header_actions)
        box.addLayout(header)
        action = getattr(body, "header_action", None)
        if callable(action):
            button = action()
            if button is not None:
                self.header_actions.addWidget(button)
        body.setParent(self)
        box.addWidget(body, 1)
        for widget in (self, self.title):
            widget.installEventFilter(self)
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def _menu(self, point):
        menu = QtWidgets.QMenu(self)
        action = menu.addAction("占格…")
        action.triggered.connect(lambda: self.canvas.ask_size(self.uid))
        menu.exec_(self.mapToGlobal(point))

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.MouseButtonPress and event.button() == QtCore.Qt.LeftButton:
            self.canvas.begin_drag(self, event.globalPos())
            return True
        if event.type() == QtCore.QEvent.MouseMove and self.canvas.dragging is self:
            self.canvas.drag_to(event.globalPos())
            return True
        if event.type() == QtCore.QEvent.MouseButtonRelease and self.canvas.dragging is self:
            self.canvas.end_drag()
            return True
        return super().eventFilter(obj, event)


class DeviceCanvas(QtWidgets.QWidget):
    """Pages of cells; drag a block to an edge to flip the page."""

    moved = QtCore.pyqtSignal()
    pageChanged = QtCore.pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells = {}
        self.place = {}          # uid -> {page,row,col,w,h}
        self.page = 0
        self.dragging = None
        self._drag_offset = QtCore.QPoint()
        self._preview = None
        self._edge = (None, 0.0)
        self._edge_dwell = EDGE_DWELL
        self.setMinimumHeight(360)
        self.setMouseTracking(True)

    # -- geometry --------------------------------------------------------- #
    def cell_size(self):
        width = max(60.0, (self.width() - 2 * MARGIN - (COLS - 1) * GAP) / COLS)
        height = max(50.0, (self.height() - 2 * MARGIN - (ROWS - 1) * GAP) / ROWS)
        return width, height

    def geometry_for(self, spot):
        width, height = self.cell_size()
        x = MARGIN + spot["col"] * (width + GAP)
        y = MARGIN + spot["row"] * (height + GAP)
        return QtCore.QRect(int(x), int(y),
                            int(spot["w"] * width + (spot["w"] - 1) * GAP),
                            int(spot["h"] * height + (spot["h"] - 1) * GAP))

    def pages(self):
        return max([spot["page"] for spot in self.place.values()] + [0]) + 1

    def _free(self, page, col, row, w, h, ignore=None):
        if col + w > COLS or row + h > ROWS:
            return False
        for uid, spot in self.place.items():
            if uid == ignore or spot["page"] != page:
                continue
            if not (col + w <= spot["col"] or spot["col"] + spot["w"] <= col
                    or row + h <= spot["row"] or spot["row"] + spot["h"] <= row):
                return False
        return True

    def _find_free(self, page, w, h, ignore=None):
        for row in range(ROWS - h + 1):
            for col in range(COLS - w + 1):
                if self._free(page, col, row, w, h, ignore):
                    return col, row
        return None

    def add_cell(self, uid, block, size, title=None):
        label = title or (device_label(block.device) if hasattr(block, "device") else uid)
        cell = CellFrame(uid, label, block, self)
        self.cells[uid] = cell
        return cell

    # -- layout ----------------------------------------------------------- #
    def load_layout(self, path, devices):
        """Place known devices from the file; everything else is packed fresh."""
        data = {}
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("version") == 3 and isinstance(raw.get("cells"), dict):
                data = raw["cells"]
        except (OSError, ValueError):
            data = {}
        self.place = {}
        for uid, spot in data.items():
            if uid not in devices or not isinstance(spot, dict):
                continue
            try:
                page = max(0, int(spot.get("page", 0)))
                w = max(1, min(COLS, int(spot.get("w", 1))))
                h = max(1, min(ROWS, int(spot.get("h", 1))))
                col = max(0, min(COLS - w, int(spot.get("col", 0))))
                row = max(0, min(ROWS - h, int(spot.get("row", 0))))
            except (TypeError, ValueError):
                continue
            self.place[uid] = {"page": page, "row": row, "col": col, "w": w, "h": h}
        for uid, device in devices.items():
            if uid in self.place:
                continue
            cell = self.cells.get(uid)
            w, h = block_size(device, getattr(cell, "body", None))
            for page in range(self.pages() + 1):
                found = self._find_free(page, w, h)
                if found:
                    break
            if not found:
                page, found = self.pages(), self._find_free(self.pages(), w, h)
            col, row = found or (0, 0)
            self.place[uid] = {"page": page, "row": row, "col": col, "w": w, "h": h}
        self.page = min(self.page, self.pages() - 1)
        self._apply()

    def save_layout(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        output = QtCore.QSaveFile(str(path))
        data = json.dumps({"version": 3, "cells": self.place}, ensure_ascii=False, indent=1).encode("utf-8")
        if not output.open(QtCore.QIODevice.WriteOnly) or output.write(data) != len(data) or not output.commit():
            raise OSError(output.errorString())

    def _apply(self):
        width, height = self.cell_size()
        for uid, cell in self.cells.items():
            spot = self.place.get(uid)
            if spot is None:
                cell.hide()
                continue
            cell.setVisible(spot["page"] == self.page)
            if spot["page"] == self.page:
                cell.setGeometry(self.geometry_for(spot))
        self.update()

    # -- paging ----------------------------------------------------------- #
    def set_page(self, page):
        page = max(0, min(page, self.pages() - 1))
        if page != self.page:
            self.page = page
            self._apply()
            self.pageChanged.emit(page)

    def next_page(self):
        self.set_page(self.page + 1)

    def previous_page(self):
        self.set_page(self.page - 1)

    # -- dragging --------------------------------------------------------- #
    def begin_drag(self, cell, global_pos):
        self.dragging = cell
        self._drag_offset = cell.mapFromGlobal(global_pos)
        self._preview = None
        cell.raise_()
        self.moved.emit()

    def drag_to(self, global_pos):
        cell = self.dragging
        if cell is None:
            return
        point = self.mapFromGlobal(global_pos)
        now = time.monotonic()
        if point.x() < EDGE and self.page > 0:
            self._turn_edge("left", now)
        elif point.x() > self.width() - EDGE:
            self._turn_edge("right", now)
        else:
            self._edge = (None, 0.0)
        width, height = self.cell_size()
        col = max(0, min(COLS - 1, round((point.x() - self._drag_offset.x() - MARGIN) / (width + GAP))))
        row = max(0, min(ROWS - 1, round((point.y() - self._drag_offset.y() - MARGIN) / (height + GAP))))
        spot = dict(self.place[cell.uid])
        spot.update(col=col, row=row, page=self.page)
        self._preview = {"uid": cell.uid, "page": self.page, "col": col, "row": row,
                         "w": spot["w"], "h": spot["h"],
                         "ok": self._free(self.page, col, row, spot["w"], spot["h"], ignore=cell.uid)}
        self.update()

    def _turn_edge(self, side, now):
        """A page turn needs a short dwell, so a quick swipe does not skip pages."""
        where, since = self._edge
        if where != side:
            self._edge = (side, now)
            since = now
        if now - since < self._edge_dwell:
            self.update()
            return
        if side == "right":
            if self.page + 1 >= self.pages():
                self.place[self.dragging.uid] = {**self.place[self.dragging.uid], "page": self.page + 1}
            self.set_page(self.page + 1)
        else:
            self.set_page(self.page - 1)
        self._edge = (side, now)
    def nearest_free(self, page, w, h, near_col, near_row, exclude=()):
        """Closest free slot to a desired position, so a pushed block stays near home."""
        best, distance = None, None
        for row in range(ROWS - h + 1):
            for col in range(COLS - w + 1):
                if not self._free(page, col, row, w, h, ignore=exclude):
                    continue
                gap = abs(col - near_col) + abs(row - near_row)
                if distance is None or gap < distance:
                    best, distance = (col, row), gap
        return best

    def ask_size(self, uid=None):
        if uid is None or uid not in self.place:
            return
        spot = self.place[uid]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("占格")
        form = QtWidgets.QFormLayout(dialog)
        width = QtWidgets.QSpinBox()
        width.setRange(1, COLS)
        width.setValue(spot["w"])
        height = QtWidgets.QSpinBox()
        height.setRange(1, ROWS)
        height.setValue(spot["h"])
        form.addRow("宽（格）", width)
        form.addRow("高（格）", height)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() != QtWidgets.QDialog.Accepted:
            return
        self.resize_cell(uid, width.value(), height.value())

    def resize_cell(self, uid, w, h):
        spot = dict(self.place[uid])
        spot.update(w=max(1, min(COLS, w)), h=max(1, min(ROWS, h)))
        self.place[uid] = spot
        self.settle(uid, spot["page"], spot["col"], spot["row"])

    def settle(self, uid, page, col, row):
        """Put the block down; whatever it lands on slides to the nearest free slot."""
        spot = dict(self.place[uid])
        spot.update(page=page, col=col, row=row)
        self.place[uid] = spot
        w, h = spot["w"], spot["h"]
        for _ in range(24):
            others = [(key, dict(place)) for key, place in self.place.items()
                      if key != uid and place["page"] == page
                      and not (col + w <= place["col"] or place["col"] + place["w"] <= col
                               or row + h <= place["row"] or place["row"] + place["h"] <= row)]
            if not others:
                break
            for key, place in others:
                target = self.nearest_free(page, place["w"], place["h"], place["col"], place["row"],
                                           exclude=(uid, key))
                if target is None:
                    page_number = self.pages()
                    target = self.nearest_free(page_number, place["w"], place["h"], 0, 0,
                                               exclude=(uid, key)) or (0, 0)
                    place["page"] = page_number
                place["col"], place["row"] = target
                self.place[key] = place
        self._apply()
        self.moved.emit()

    def end_drag(self):
        cell, self.dragging = self.dragging, None
        preview, self._preview = self._preview, None
        self._edge = (None, 0.0)
        if cell is None:
            return
        spot = dict(self.place[cell.uid])
        if preview and preview["uid"] == cell.uid:
            self.settle(cell.uid, preview["page"], preview["col"], preview["row"])
        else:
            self.settle(cell.uid, spot["page"], spot["col"], spot["row"])
        self.update()
    # -- paint ------------------------------------------------------------ #
    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor("#f6f7f9"))
        width, height = self.cell_size()
        for row in range(ROWS):
            for col in range(COLS):
                rect = QtCore.QRectF(MARGIN + col * (width + GAP), MARGIN + row * (height + GAP),
                                     width, height)
                painter.setPen(QtGui.QPen(QtGui.QColor("#d8dce2"), 1, QtCore.Qt.DashLine))
                painter.setBrush(QtGui.QColor("#f6f7f9"))
                painter.drawRoundedRect(rect, 6, 6)
        preview = self._preview
        if preview and preview["page"] == self.page:
            spot = {"col": preview["col"], "row": preview["row"],
                    "w": preview["w"], "h": preview["h"]}
            ghost = self.geometry_for(spot)
            colour = QtGui.QColor("#3b82f6") if preview["ok"] else QtGui.QColor("#e05656")
            if not preview["ok"]:
                painter.setBrush(QtGui.QColor(224, 86, 86, 26))
                painter.setPen(QtCore.Qt.NoPen)
                painter.drawRoundedRect(ghost, 8, 8)
            painter.setBrush(QtGui.QColor(59, 130, 246, 26))
            painter.setPen(QtGui.QPen(colour, 2, QtCore.Qt.DashLine))
            painter.drawRoundedRect(ghost, 8, 8)
        side, _since = self._edge
        if side:
            bar = QtCore.QRectF(0 if side == "left" else self.width() - 8, 0, 8, self.height())
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor(59, 130, 246, 70))
            painter.drawRect(bar)
            painter.setPen(QtGui.QColor("#2f6fd0"))
            painter.setFont(QtGui.QFont(self.font().family(), 18, QtGui.QFont.Bold))
            mark = "\u2039" if side == "left" else "\u203a"
            painter.drawText(QtCore.QRectF(0 if side == "left" else self.width() - 26,
                                           self.height() / 2 - 16, 26, 32),
                             QtCore.Qt.AlignCenter, mark)
        painter.setPen(QtGui.QColor("#8b93a1"))
        painter.drawText(QtCore.QRectF(0, self.height() - 18, self.width(), 14),
                         QtCore.Qt.AlignCenter, f"第 {self.page + 1} / {self.pages()} 页")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply()


class PickGlow(QtWidgets.QWidget):
    """A pulsing blue border over the page while parameters are being picked."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(QtCore.Qt.WA_NoSystemBackground, True)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        self._phase = 0.0
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        self.hide()
        parent.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QtCore.QEvent.Resize:
            self.setGeometry(self.parentWidget().rect())
        return False

    def _tick(self):
        self._phase = (self._phase + 0.055) % (2 * math.pi)
        self.update()

    def set_picking(self, on):
        if on:
            self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()
            self._timer.start()
        else:
            self._timer.stop()
            self.hide()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        pulse = 0.55 + 0.45 * math.sin(self._phase)
        for ring in range(4):
            alpha = int(max(0.0, (120 - 26 * ring) * pulse))
            painter.setPen(QtGui.QPen(QtGui.QColor(59, 130, 246, alpha), 3.0 + 3.0 * ring))
            painter.setBrush(QtCore.Qt.NoBrush)
            inset = 3 + 4 * ring
            painter.drawRoundedRect(self.rect().adjusted(inset, inset, -inset, -inset), 11, 11)


class DeviceConfigPage(QtWidgets.QWidget):
    """The main battlefield: every registered device as a block on a grid."""

    layoutError = QtCore.pyqtSignal(str)

    def __init__(self, data_root, parent=None, *, open_run=None):
        super().__init__(parent)
        self.layout_path = Path(data_root) / "layout.json"
        self._definitions = {}
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(10, 8, 10, 6)
        top = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("设备配置")
        title.setStyleSheet("font-size:19px; font-weight:600;")
        top.addWidget(title)
        top.addStretch(1)
        if open_run is not None:
            run = QtWidgets.QPushButton("运行…")
            run.clicked.connect(open_run)
            top.addWidget(run)
        self.page_label = QtWidgets.QLabel("")
        top.addWidget(self.page_label)
        self.previous = QtWidgets.QPushButton("‹")
        self.next = QtWidgets.QPushButton("›")
        top.addWidget(self.previous)
        top.addWidget(self.next)
        box.addLayout(top)
        self.canvas = DeviceCanvas()
        box.addWidget(self.canvas, 1)
        self._glow = PickGlow(self)
        self.previous.clicked.connect(lambda: self._turn(-1))
        self.next.clicked.connect(lambda: self._turn(1))
        self.canvas.moved.connect(self._sync)
        self.canvas.pageChanged.connect(self._flip)

    def set_pick_glow(self, on):
        self._glow.set_picking(on)

    def _turn(self, step):
        self.canvas.set_page(self.canvas.page + step)
        self._sync()

    def _flip(self, page):
        self._sync()
        self.page_label.setStyleSheet("color:#2f6fd0; font-weight:600;")
        QtCore.QTimer.singleShot(600, lambda: self.page_label.setStyleSheet(""))

    def _sync(self):
        self.page_label.setText(f"第 {self.canvas.page + 1} / {self.canvas.pages()} 页")
        try:
            self.canvas.save_layout(self.layout_path)
        except OSError as exc:
            self.layoutError.emit(f"布局保存失败 · {exc}")

    def shutdown(self):
        for cell in self.canvas.cells.values():
            callback = getattr(cell.body, "shutdown", None)
            if callback:
                callback()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)

    def set_devices(self, devices, factory=None, *, persist_layout=True):
        """Keep unaffected device widgets and the geometry keyed by their stable IDs."""
        for uid, cell in list(self.canvas.cells.items()):
            if uid in devices and self._definitions.get(uid) == devices[uid]:
                continue
            if self.canvas.dragging is cell:
                self.canvas.dragging = None
                self.canvas._preview = None
            callback = getattr(cell.body, "shutdown", None)
            if callback:
                callback()
            cell.hide()
            cell.deleteLater()
            del self.canvas.cells[uid]
        for uid, device in devices.items():
            if uid in self.canvas.cells:
                continue
            block = factory(uid, device) if factory else block_for(device, None, None)
            title = device.get("label") or device.get("name") or uid
            self.canvas.add_cell(uid, block, block_size(device, block), title)
        self._definitions = deepcopy(devices)
        self.canvas.load_layout(self.layout_path, devices)
        if persist_layout:
            self._sync()
