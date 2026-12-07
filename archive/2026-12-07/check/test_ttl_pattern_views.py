# -*- coding: utf-8 -*-
"""Widget tests: both projections, the interactions between them, and JSON round trip."""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtCore, QtGui, QtTest, QtWidgets

from ctrl.ttl_pattern import samples
from ctrl.ttl_pattern.capabilities import EDGE_LIST, LEVEL_GRID, MIXED, SINGLE_EDGE
from ctrl.ttl_pattern.model import PatternError
from ctrl.ttl_pattern.widget import MODE_SIGNAL, MODE_TABLE, TTLPatternEditor

_APP = None


def app():
    global _APP
    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


def setUpModule():
    app()


def build(capability):
    editor = TTLPatternEditor(samples.sample_for(capability), capability)
    editor.resize(1280, 760)
    editor.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
    editor.show()
    app().processEvents()
    return editor


def click(widget, x: float, y: float, modifier=QtCore.Qt.NoModifier):
    point = QtCore.QPoint(int(x), int(y))
    QtTest.QTest.mouseClick(widget, QtCore.Qt.LeftButton, modifier, point)
    app().processEvents()


def send_mouse(widget, kind, x: float, y: float,
               button=QtCore.Qt.LeftButton, buttons=QtCore.Qt.NoButton):
    event = QtGui.QMouseEvent(kind, QtCore.QPointF(x, y), button, buttons,
                              QtCore.Qt.NoModifier)
    app().sendEvent(widget, event)
    app().processEvents()


def drag_xy(widget, x: float, y: float, dx: float, dy: float = 0.0):
    send_mouse(widget, QtCore.QEvent.MouseButtonPress, x, y,
               QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
    send_mouse(widget, QtCore.QEvent.MouseMove, x + dx, y + dy,
               QtCore.Qt.NoButton, QtCore.Qt.LeftButton)
    send_mouse(widget, QtCore.QEvent.MouseButtonRelease, x + dx, y + dy,
               QtCore.Qt.LeftButton, QtCore.Qt.NoButton)


def drag(widget, x: float, y: float, dx: float):
    send_mouse(widget, QtCore.QEvent.MouseButtonPress, x, y,
               QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
    send_mouse(widget, QtCore.QEvent.MouseMove, x + dx, y,
               QtCore.Qt.NoButton, QtCore.Qt.LeftButton)
    send_mouse(widget, QtCore.QEvent.MouseButtonRelease, x + dx, y,
               QtCore.Qt.LeftButton, QtCore.Qt.NoButton)


class EditorTest(unittest.TestCase):
    def setUp(self):
        self.editor = build(LEVEL_GRID)

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_default_mode_is_signal(self):
        self.assertEqual(self.editor.mode(), MODE_SIGNAL)
        self.assertTrue(self.editor.signal_button.isChecked())

    def test_mode_switch_shares_one_document(self):
        pattern = self.editor.pattern
        self.editor.set_mode(MODE_TABLE)
        self.assertEqual(self.editor.mode(), MODE_TABLE)
        self.assertIs(self.editor.table_view.pattern, pattern)
        self.assertIs(self.editor.signal_view.pattern, pattern)

    def test_table_shows_one_column_per_step(self):
        table = self.editor.table_view.table
        self.assertEqual(table.columnCount(), 1 + len(LEVEL_GRID_DURATIONS()))
        header = table.item(1, 1).text()
        self.assertEqual(header, "10")

    def test_clicking_a_cell_creates_two_edges(self):
        table = self.editor.table_view
        row = 4  # channel without any edge
        index = table.table.model().index(row, 4)
        rect = table.table.visualRect(index)
        QtTest.QTest.mouseClick(table.table.viewport(), QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, rect.center())
        app().processEvents()
        channel = self.editor.pattern.channels[1]
        edges = channel.edges
        self.assertEqual(len(edges), 2)
        self.assertEqual(sorted(edge.value for edge in edges), [0.0, 1.0])
        # the neighbouring cells keep their level
        self.assertEqual(self.editor.pattern.level_at(channel.id, 30), 0)
        self.assertEqual(self.editor.pattern.level_at(channel.id, 42), 1)
        self.assertEqual(self.editor.pattern.level_at(channel.id, 45), 0)
        self.assertEqual(self.editor.pattern.level_at(channel.id, 60), 0)

    def test_toolbar_insert_and_remove_segment(self):
        table = self.editor.table_view
        before = len(self.editor.pattern.segments())
        table._on_insert()
        self.assertEqual(len(self.editor.pattern.segments()), before + 1)
        table._on_remove()
        self.assertEqual(len(self.editor.pattern.segments()), before)

    def test_duration_edit_shifts_later_segments(self):
        table = self.editor.table_view
        item = table.table.item(1, 1)          # duration of segment 0
        item.setText(str(int(item.text()) + 5))
        app().processEvents()
        self.assertEqual(self.editor.pattern.segments()[1]["start"], 15)

    def test_header_reports_origin_and_resolution(self):
        self.assertIn("原点未定义", self.editor.origin_label.text())
        self.assertIn("1 µs", self.editor.origin_label.text())

    def test_capability_violation_is_shown(self):
        self.editor.set_capability(SINGLE_EDGE)
        self.assertIn("上限", self.editor.warning.text())


class SignalInteractionTest(unittest.TestCase):
    def setUp(self):
        self.editor = build(EDGE_LIST)
        self.editor.set_mode(MODE_SIGNAL)
        app().processEvents()
        self.view = self.editor.signal_view
        self.view._layout()

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_drag_moves_an_edge(self):
        edge_id = "A:0"
        before = self.view.pattern.resolve()[edge_id]
        drag(self.view, self.view.x_of(before), self.view._lane_center(0), 40)
        after = self.view.pattern.resolve()[edge_id]
        self.assertGreater(after, before)

    def test_ctrl_click_creates_a_link(self):
        first = "A:0"
        target = "C:0"
        x, y = self.view.x_of(self.view.pattern.resolve()[first]), self.view._lane_center(0)
        click(self.view, x, y)
        x2 = self.view.x_of(self.view.pattern.resolve()[target])
        y2 = self.view._lane_center(2)
        click(self.view, x2, y2, QtCore.Qt.ControlModifier)
        links = [dim for dim in self.view.pattern.dimensions if dim.kind == "link"]
        self.assertTrue(any(dim.a == first and dim.b == target for dim in links))
        self.assertEqual(self.view.pattern.find_edge(target)[1].ref, first)

    def test_shift_click_creates_a_note(self):
        first, second = "A:0", "A:1"
        click(self.view, self.view.x_of(self.view.pattern.resolve()[first]),
              self.view._lane_center(0))
        click(self.view, self.view.x_of(self.view.pattern.resolve()[second]),
              self.view._lane_center(0), QtCore.Qt.ShiftModifier)
        notes = [dim for dim in self.view.pattern.dimensions if dim.kind == "note"]
        self.assertTrue(any(dim.a == first and dim.b == second for dim in notes))

    def test_delete_removes_the_selected_edge(self):
        self.view._selected = ["A:3"]
        self.view._delete_selection()
        app().processEvents()
        with self.assertRaises(PatternError):
            self.view.pattern.find_edge("A:3")

    def test_zoom_and_fit(self):
        scale = self.view._scale
        self.view.setFocus()
        QtTest.QTest.keyClick(self.view, QtCore.Qt.Key_F)
        self.assertAlmostEqual(self.view._scale, scale, places=6)
        self.view._t0 = 100.0
        self.view.fit()
        self.assertEqual(self.view._t0, 0.0)


class EdgeListPanelTest(unittest.TestCase):
    def setUp(self):
        self.editor = build(EDGE_LIST)
        self.editor.set_mode(MODE_SIGNAL)
        app().processEvents()
        self.panel = self.editor.sidebar

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_lists_current_channel_transitions(self):
        self.assertEqual(self.panel.channel_id, "A")
        self.assertEqual(self.panel.table.rowCount(), 4)
        self.assertEqual(self.panel.table.item(0, 0).text(), "100")
        self.assertEqual(self.panel.table.item(0, 2).text(), "绝对")

    def test_relative_row_shows_reference(self):
        self.panel.set_channel("B")
        app().processEvents()
        relations = [self.panel.table.item(row, 2).text()
                     for row in range(self.panel.table.rowCount())]
        self.assertTrue(any(item.startswith("← A:0") for item in relations))

    def test_edit_time_moves_the_edge(self):
        item = self.panel.table.item(0, 0)
        item.setText("120")
        app().processEvents()
        self.assertEqual(self.editor.pattern.resolve()["A:0"], 120)

    def test_add_and_remove(self):
        before = len(self.editor.pattern.channels[0].edges)
        self.panel._on_add()
        app().processEvents()
        self.assertEqual(len(self.editor.pattern.channels[0].edges), before + 1)
        self.panel._on_remove()
        app().processEvents()
        self.assertEqual(len(self.editor.pattern.channels[0].edges), before)

    def test_bad_input_is_rejected(self):
        messages = []
        self.panel.messageRaised.connect(messages.append)
        self.panel.table.item(0, 0).setText("99999")
        app().processEvents()
        self.assertTrue(messages)
        self.assertEqual(self.editor.pattern.resolve()["A:0"], 100)

    def test_selecting_a_row_selects_the_edge(self):
        self.panel.table.selectRow(1)
        app().processEvents()
        self.assertEqual(self.editor.signal_view.selection(), ["A:1"])


class MixedChannelsTest(unittest.TestCase):
    def setUp(self):
        self.editor = build(MIXED)
        app().processEvents()

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_header_counts_both_kinds(self):
        self.assertIn("8 数字", self.editor.metrics.text())
        self.assertIn("4 模拟", self.editor.metrics.text())

    def test_table_shows_voltage_numbers(self):
        table = self.editor.table_view
        self.editor.set_mode(MODE_TABLE)
        app().processEvents()
        row = 3 + len(self.editor.pattern.channels_of("digital"))
        text = table.table.item(row, 1).text()
        self.assertRegex(text, r"^-?\d")

    def test_editing_an_analog_cell_creates_steps(self):
        pattern = self.editor.pattern
        analog = pattern.channels_of("analog")[0]
        table = self.editor.table_view
        item = table.table.item(3 + pattern.channel_index(analog.id), 3)
        item.setText("4.25")
        app().processEvents()
        self.assertAlmostEqual(pattern.value_at(analog.id, 25), 4.25)

    def test_sidebar_lists_voltage(self):
        panel = self.editor.sidebar
        panel.set_channel("Vx")
        app().processEvents()
        self.assertEqual(panel.table.rowCount(), len(self.editor.pattern.channel("Vx").edges))
        values = [panel.table.item(row, 1).text() for row in range(panel.table.rowCount())]
        self.assertTrue(any(float(value) != 0 for value in values))

    def test_dragging_an_analog_edge_changes_voltage(self):
        self.editor.set_mode(MODE_SIGNAL)
        app().processEvents()
        view = self.editor.signal_view
        view._layout()
        edge_id = self.editor.pattern.channel("Vx").edges[0].id
        index = self.editor.pattern.channel_index("Vx")
        tick = view.pattern.resolve()[edge_id]
        value = view.pattern.find_edge(edge_id)[1].value
        x = view.x_of(tick)
        y = view._value_y(index, value)
        drag_xy(view, x, y, 0.0, 25.0)
        after = view.pattern.find_edge(edge_id)[1].value
        self.assertLess(after, value)

    def test_invert_only_available_for_digital(self):
        messages = []
        self.editor.table_view.messageRaised.connect(messages.append)
        self.editor.table_view._current_channel = "Vx"
        self.editor.table_view._on_invert()
        self.assertTrue(messages)
        self.assertIn("数字", messages[-1])


class RoundTripTest(unittest.TestCase):
    def setUp(self):
        self.editor = build(EDGE_LIST)

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_json_round_trip_keeps_everything(self):
        text = self.editor.export_json()
        other = TTLPatternEditor(samples.sample_for(LEVEL_GRID), EDGE_LIST)
        other.resize(900, 600)
        self.assertTrue(other.import_json(text))
        self.assertEqual(other.pattern.to_dict(), self.editor.pattern.to_dict())
        other.close()
        other.deleteLater()

    def test_bad_json_is_reported(self):
        messages = []
        self.editor.messageRaised.connect(messages.append)
        self.assertFalse(self.editor.import_json('{"format": "nope"}'))
        self.assertTrue(messages)
        self.assertIn("导入失败", messages[-1])


class SingleEdgePresetTest(unittest.TestCase):
    def setUp(self):
        self.editor = build(SINGLE_EDGE)
        self.editor.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)

    def tearDown(self):
        self.editor.close()
        self.editor.deleteLater()

    def test_every_channel_has_one_transition(self):
        values = self.editor.pattern.single_edges()
        self.assertEqual(len(values), 8)
        self.assertEqual(len(self.editor.pattern.edge_ids()), 8)


def LEVEL_GRID_DURATIONS():
    return samples.LEVEL_GRID_DURATIONS if hasattr(samples, "LEVEL_GRID_DURATIONS") \
        else [10, 10, 20, 5, 5, 30, 40, 40, 100, 50, 50, 20, 20, 10, 10, 200, 100, 100, 50, 50, 50]


if __name__ == "__main__":
    unittest.main()
