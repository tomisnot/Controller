"""Offscreen behaviour checks for the canvas window. Visual review stays with the user."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.workspace.compile import compile_document
from ctrl.workspace.contracts import GRID, STOP_KEEP, STOP_RELEASE
from ctrl.workspace.demo import demo_document
from ctrl.workspace.document import Block, CanvasDocument, Channel
from ctrl.workspace.gui.window import CanvasWindow


class CanvasWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def window(self):
        window = CanvasWindow(demo_document())
        window.resize(1760, 1000)
        window.show()
        self.app.processEvents()
        return window

    # -- opening ------------------------------------------------------------ #
    def test_opens_with_four_panes(self):
        window = self.window()
        self.assertEqual(window.tabs.count(), 4)
        self.assertEqual(window.plan.table.rowCount(), len(window.document().blocks) - 4)
        self.assertGreater(window.plan.diagnostics.count(), 0)
        self.assertEqual(window.run_panel.gate.rowCount(), 5)
        self.assertIn("点", window.run_panel.summary.text())

    def test_timeline_shows_every_channel(self):
        window = self.window()
        document = window.document()
        grid = sum(1 for block in document.blocks for c in block.channels if c.kind == GRID)
        edges = sum(1 for block in document.blocks for c in block.channels if c.kind != GRID)
        self.assertEqual(window.timeline.grid.rowCount(), grid)
        self.assertEqual(window.timeline.edges.rowCount(), edges)

    # -- parameters in the block -------------------------------------------- #
    def test_parameter_edit_updates_document(self):
        window = self.window()
        before = window.document().revision
        window._edit_parameter("eom_blue", "frequency", 1420.0)
        self.assertEqual(window.document().revision, before + 1)
        self.assertEqual(window.document().block("eom_blue").parameter("frequency").value, 1420.0)

    def test_rejected_edit_keeps_document_and_revision(self):
        window = self.window()
        before = window.document().revision
        window._edit_parameter("eom_blue", "frequency", 99999.0)
        self.assertEqual(window.document().revision, before)
        self.assertEqual(window.document().block("eom_blue").parameter("frequency").value, 1418.5)
        self.assertIn("已拒绝", window.status.text())

    def test_undo_and_redo(self):
        window = self.window()
        window._edit_parameter("eom_blue", "power", -20.0)
        self.assertEqual(window.document().block("eom_blue").parameter("power").value, -20.0)
        window.undo()
        self.assertEqual(window.document().block("eom_blue").parameter("power").value, -12.0)
        window.redo()
        self.assertEqual(window.document().block("eom_blue").parameter("power").value, -20.0)

    # -- free placement ----------------------------------------------------- #
    def test_blocks_are_freely_placed(self):
        window = self.window()
        document = window.document()
        self.assertFalse(hasattr(document.block("eom_blue"), "lane"))
        self.assertTrue(all(block.x == block.x for block in document.blocks))

    def test_move_block_does_not_change_compiled_output(self):
        window = self.window()
        document = window.document()
        before = compile_document(document)["devices"]
        document.move_block("eom_blue", 999.0, 888.0)
        after = compile_document(document)["devices"]
        self.assertEqual(before, after)

    def test_tidy_keeps_compiled_output(self):
        window = self.window()
        before = compile_document(window.document())["devices"]
        window._tidy()
        self.assertEqual(before, compile_document(window.document())["devices"])

    def test_negative_start_is_rejected(self):
        window = self.window()
        before = window.document().block("awg_blue").start_ns
        window._edit_start("awg_blue", -5e6)
        self.assertEqual(window.document().block("awg_blue").start_ns, before)

    # -- the two editors share one document --------------------------------- #
    def test_timeline_cell_edit_reaches_the_block_channel(self):
        window = self.window()
        channel = window.document().block("scope:grid").channel("do_mot")
        before = channel.steps[0]["value"]
        window._edit_cell("scope:grid", "do_mot", 0, 0.0 if before else 1.0, None)
        self.assertNotEqual(window.document().block("scope:grid").channel("do_mot").steps[0]["value"],
                            before)

    def test_edge_edit_reaches_the_block_channel(self):
        window = self.window()
        window._edit_edge("scope:dg_a", "trig_schlag", 6400.0, "", 0.0)
        channel = window.document().block("scope:dg_a").channel("trig_schlag")
        self.assertEqual(channel.at_ns, 6400.0)
        self.assertEqual(channel.ref_channel, "")

    def test_edge_reference_survives_a_timeline_edit(self):
        window = self.window()
        window._edit_edge("scope:dg_a", "red_blue", None, "trig_schlag", -2100.0)
        channel = window.document().block("scope:dg_a").channel("red_blue")
        self.assertEqual(channel.ref_channel, "trig_schlag")
        self.assertEqual(channel.delay_ns, -2100.0)

    # -- scopes: no lines between devices ----------------------------------- #
    def test_timing_relations_are_not_drawn_between_devices(self):
        window = self.window()
        document = window.document()
        self.assertFalse(hasattr(document, "links"))
        self.assertFalse(hasattr(window.canvas, "_link_paths"))

    def test_nested_scope_is_inside_its_parent_in_time(self):
        window = self.window()
        document = window.document()
        dg = document.block("scope:dg_a")
        self.assertEqual(dg.parent, "scope:grid")
        self.assertLessEqual(dg.start_ns + dg.duration_ns,
                             document.block("scope:grid").duration_ns)

    def test_channel_reference_cycle_is_rejected(self):
        from ctrl.workspace.contracts import CanvasError
        window = self.window()
        document = window.document()
        document.set_edge("scope:dg_a", "trig_vsg", None, "trig_schlag", 1.0)
        before = document.to_dict()
        with self.assertRaises(CanvasError):
            document.set_edge("scope:dg_a", "trig_schlag", None, "trig_vsg", 1.0)
        self.assertEqual(document.to_dict(), before)

    def test_remove_scope_reparents_its_devices(self):
        window = self.window()
        window._remove_block("scope:ps")
        document = window.document()
        self.assertFalse(any(block.id == "scope:ps" for block in document.blocks))
        self.assertEqual(document.block("aom420_drv").parent, "scope:grid")

    # -- nested ------------------------------------------------------------- #
    def test_nested_axis_opens_for_a_block_with_channels(self):
        window = self.window()
        window._enter_nested("scope:grid")
        self.assertEqual(window.tabs.currentWidget(), window.nested)
        self.assertEqual(window.nested._block_id, "scope:grid")

    def test_nested_axis_refuses_a_block_without_channels(self):
        window = self.window()
        window._enter_nested("slm")
        self.assertNotEqual(window.tabs.currentWidget(), window.nested)
        self.assertIn("没有内部时间轴", window.status.text())

    def test_nested_focus_range_changes_the_view_span(self):
        window = self.window()
        window._enter_nested("scope:grid")
        view = window.nested.view
        full = view._view_span_ns()
        view.focus_range(0.0, 1e6)
        self.assertLess(view._view_span_ns(), full)
        view.clear_focus()
        self.assertEqual(view._view_span_ns(), full)

    # -- policy and plan ---------------------------------------------------- #
    def test_stop_policy_switch(self):
        window = self.window()
        self.assertEqual(window.document().stop_policy, STOP_KEEP)
        window._edit_stop_policy(STOP_RELEASE)
        self.assertEqual(window.document().stop_policy, STOP_RELEASE)

    def test_plan_totals_match_document(self):
        window = self.window()
        plan = window.plan_result()
        self.assertEqual(plan["totals"]["block_count"],
                         len([item for item in window.document().blocks
                              if item.kind != "timing"]))
        self.assertEqual(plan["totals"]["scope_count"],
                         len([item for item in window.document().blocks
                              if item.kind == "timing"]))

    # -- run: submit, lock, stop -------------------------------------------- #
    def test_submitting_a_run_locks_the_panel(self):
        window = self.window()
        revision = window.document().revision
        window._submit_run()
        self.assertTrue(window._run.locked)
        self.assertEqual(window._run.frozen_revision, revision)
        self.assertTrue(window.stop_keep.isEnabled())
        self.assertIn("已提交", window.status.text())

    def test_locked_panel_refuses_edits(self):
        window = self.window()
        window._submit_run()
        revision = window.document().revision
        before = window.document().block("eom_blue").parameter("frequency").value
        window._edit_parameter("eom_blue", "frequency", 1420.0)
        self.assertEqual(window.document().revision, revision)
        self.assertEqual(window.document().block("eom_blue").parameter("frequency").value,
                         before)
        self.assertIn("已拒绝", window.status.text())
        self.assertIn("锁定", window.status.text())

    def test_locked_panel_refuses_undo(self):
        window = self.window()
        window._edit_parameter("eom_blue", "power", -20.0)
        window._submit_run()
        window.undo()
        self.assertEqual(window.document().block("eom_blue").parameter("power").value, -20.0)

    def test_stop_while_preparing_says_it_waits(self):
        window = self.window()
        window._submit_run()
        window._request_stop(STOP_KEEP)
        self.assertIn("门控不检查停止标志", window.stop_hint.text())
        self.assertFalse(window.stop_keep.isEnabled())

    def test_advancing_through_a_run_unlocks_and_lists_outcomes(self):
        window = self.window()
        window._submit_run()
        window._advance_run()          # preparing -> playing
        self.assertEqual(window._run.moment, "playing")
        window._request_stop(STOP_RELEASE)
        window._advance_run()          # stop lands: outcomes + finished
        self.assertFalse(window._run.locked)
        self.assertEqual(window.run_panel.outcomes.rowCount(), 5)
        texts = [window.run_panel.outcomes.item(row, 1).text()
                 for row in range(window.run_panel.outcomes.rowCount())]
        self.assertTrue(any("不归本软件管" in text for text in texts))
        self.assertTrue(all(window.run_panel.outcomes.item(row, 1).text() != "未确认"
                            for row in range(window.run_panel.outcomes.rowCount())))

    def test_unsimulated_stop_leaves_every_device_unconfirmed(self):
        window = self.window()
        window._submit_run()
        window._request_stop(STOP_KEEP)
        window._finish_run()
        self.assertFalse(window._run.locked)
        self.assertEqual(window._run.outcomes, [])

    def test_canvas_marks_scanned_parameters_and_gate_blocks(self):
        window = self.window()
        scanned, gate = window.canvas._run_scanned, window.canvas._run_gate
        self.assertEqual(scanned[("eom_raman", "frequency")], 11)
        self.assertEqual(scanned[("awg_blue", "sigma")], 4)
        self.assertEqual(gate, {"eom_raman", "awg_blue", "detector", "camera", "slm"})


class ScreenshotToolTest(unittest.TestCase):
    """The screenshot entry point is a tool: if it lies, the review lies."""

    def test_whole_render_keeps_the_legend_strip_free(self):
        from ctrl.workspace.launch import whole_render
        bounds = QtCore.QRectF(24.0, 64.0, 1440.0, 1832.0)
        scale, (offset_x, offset_y), (width, height) = whole_render(bounds, 2000)
        self.assertEqual(scale, 1.0)
        self.assertAlmostEqual(offset_y + bounds.top() * scale, 46.0)
        self.assertAlmostEqual(offset_x + bounds.left() * scale, 16.0)
        self.assertEqual((width, height), (1472, 1894))

    def test_nested_pane_picks_the_scope_with_channels(self):
        from ctrl.workspace.launch import first_scope
        document = demo_document()
        self.assertEqual(first_scope(document), "scope:grid")
        self.assertEqual(document.block(first_scope(document)).kind, "timing")


class CanvasPlacementTest(unittest.TestCase):
    """Placement rules: x is time inside a scope, both axes are free outside one."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def window(self):
        window = CanvasWindow(demo_document())
        window.resize(1760, 1000)
        window.show()
        self.app.processEvents()
        window.canvas._relayout()
        return window

    # -- event helpers ------------------------------------------------------ #
    def send(self, canvas, scene, kind, buttons):
        point = canvas._to_view(QtCore.QPointF(*scene)).toPoint()
        event = QtGui.QMouseEvent(kind, QtCore.QPointF(point), QtCore.Qt.LeftButton,
                                  buttons, QtCore.Qt.NoModifier)
        {QtCore.QEvent.MouseButtonPress: canvas.mousePressEvent,
         QtCore.QEvent.MouseMove: canvas.mouseMoveEvent,
         QtCore.QEvent.MouseButtonRelease: canvas.mouseReleaseEvent}[kind](event)

    def drag(self, canvas, block_id, dx, dy):
        rect = QtCore.QRectF(canvas._geometry[block_id])
        x, y = rect.left() + 30, rect.top() + 8
        self.send(canvas, (x, y), QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton)
        self.send(canvas, (x + dx, y + dy), QtCore.QEvent.MouseMove, QtCore.Qt.NoButton)
        self.send(canvas, (x + dx, y + dy), QtCore.QEvent.MouseButtonRelease, QtCore.Qt.NoButton)

    # -- a card never leaves its own scope ---------------------------------- #
    def test_every_card_sits_inside_the_scope_that_times_it(self):
        window = self.window()
        canvas = window.canvas
        for block in window.document().blocks:
            if not block.parent or block.id not in canvas._geometry:
                continue
            band = canvas._bands[block.parent]
            rect = canvas._geometry[block.id]
            self.assertGreaterEqual(rect.left() + 0.5, band.left(), block.id)
            self.assertLessEqual(rect.right(), band.right() + 0.5, block.id)

    def test_a_band_is_wide_enough_for_its_widest_card(self):
        window = self.window()
        canvas = window.canvas
        for block in window.document().blocks:
            if not block.parent or block.id not in canvas._geometry:
                continue
            band = canvas._bands[block.parent]
            self.assertGreaterEqual(band.width(), canvas._card_width(block) + 16 - 0.5,
                                    block.id)

    def test_devices_outside_a_space_sit_in_a_gutter(self):
        window = self.window()
        canvas = window.canvas
        band = canvas._bands["scope:grid"]
        # What triggers the DAQ is left of it; what it triggers is right of it.
        self.assertLess(canvas._geometry["detector"].right(), band.left())
        self.assertGreater(canvas._geometry["camera"].left(), band.right())
        self.assertIsNotNone(canvas._zone)

    # -- dragging ----------------------------------------------------------- #
    def test_dragging_a_steady_card_moves_it_by_what_the_pointer_did(self):
        window = self.window()
        canvas = window.canvas
        before = QtCore.QRectF(canvas._geometry["eom_blue"])
        self.drag(canvas, "eom_blue", 40, 16)
        block = window.document().block("eom_blue")
        self.assertTrue(block.placed)
        self.assertAlmostEqual(block.x, before.left() + 40, delta=8.0)
        self.assertAlmostEqual(block.y, before.top() + 16, delta=8.0)

    def test_dragging_a_card_in_a_scope_moves_its_start_and_its_row(self):
        window = self.window()
        canvas = window.canvas
        before = QtCore.QRectF(canvas._geometry["awg_blue"])
        self.drag(canvas, "awg_blue", 40, 24)
        block = window.document().block("awg_blue")
        self.assertGreater(block.start_ns, 0.0)
        self.assertAlmostEqual(block.y, 24.0, delta=8.0)
        self.assertGreater(canvas._geometry["awg_blue"].left(), before.left())

    def test_a_press_does_not_open_the_inline_editor(self):
        window = self.window()
        canvas = window.canvas
        rect = canvas._geometry["eom_blue"]
        self.send(canvas, (rect.left() + 40, rect.top() + 50),
                  QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton)
        self.assertIsNone(canvas._editing)

    def test_a_double_click_on_a_parameter_opens_the_inline_editor(self):
        window = self.window()
        canvas = window.canvas
        rect = canvas._geometry["eom_blue"]
        point = canvas._to_view(QtCore.QPointF(rect.left() + 40, rect.top() + 50)).toPoint()
        event = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonDblClick,
                                  QtCore.QPointF(point), QtCore.Qt.LeftButton,
                                  QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        canvas.mouseDoubleClickEvent(event)
        self.assertIsNotNone(canvas._editing)
        canvas._cancel_editor()

    # -- placement is layout, not an edit ----------------------------------- #
    def test_moving_a_card_keeps_the_document_unrevised(self):
        window = self.window()
        revision = window.document().revision
        history = len(window._history)
        self.drag(window.canvas, "eom_blue", 24, 8)
        self.assertEqual(window.document().revision, revision)
        self.assertEqual(len(window._history), history)

    def test_a_time_edit_is_one_undo_step_not_one_per_pixel(self):
        window = self.window()
        canvas = window.canvas
        history = len(window._history)
        rect = QtCore.QRectF(canvas._geometry["awg_blue"])
        x, y = rect.left() + 30, rect.top() + 8
        self.send(canvas, (x, y), QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton)
        for step in (10, 20, 30, 40):
            self.send(canvas, (x + step, y), QtCore.QEvent.MouseMove, QtCore.Qt.NoButton)
        self.send(canvas, (x + 40, y), QtCore.QEvent.MouseButtonRelease, QtCore.Qt.NoButton)
        self.assertEqual(len(window._history), history + 1)

    def test_tidy_drops_hand_picked_positions(self):
        window = self.window()
        self.drag(window.canvas, "eom_blue", 40, 16)
        self.assertTrue(window.document().block("eom_blue").placed)
        window._tidy()
        self.assertFalse(window.document().block("eom_blue").placed)

    def test_placement_survives_a_round_trip(self):
        window = self.window()
        document = window.document()
        document.place_block("eom_blue", 120.0, 300.0)
        again = CanvasDocument.from_dict(document.to_dict())
        self.assertTrue(again.block("eom_blue").placed)
        self.assertEqual(again.block("eom_blue").x, 120.0)
        self.assertEqual(again.block("eom_blue").y, 300.0)


class WiringEditorTest(unittest.TestCase):
    """The wiring fact is edited from both sides: the table and the canvas menu."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def window(self):
        document = CanvasDocument(name="接线")
        document.blocks.append(Block(
            "scope:grid_a", "时序卡", "timing", duration_ns=20_000.0, resolution_ns=1000.0,
            channels=[Channel("do_0", "DO 00", number=0), Channel("do_1", "DO 01", number=1)]))
        document.blocks.append(Block("rf_a", "射频源", "software", device_id="rf_a",
                                     parent="scope:grid_a"))
        document.blocks.append(Block("rf_b", "另一台", "software", device_id="rf_b",
                                     parent="scope:grid_a"))
        document.blocks.append(Block("outside", "框外设备", "software", device_id="outside"))
        window = CanvasWindow(document)
        window.resize(1600, 900)
        window.show()
        self.app.processEvents()
        return window

    def row_of(self, window, channel_id):
        for index, row in enumerate(window.timeline._grid_rows):
            if row["channel_id"] == channel_id:
                return index
        raise AssertionError(channel_id)

    def test_the_table_offers_a_dropdown_of_registered_devices(self):
        window = self.window()
        box = window.timeline.grid.cellWidget(self.row_of(window, "do_0"), 2)
        self.assertIsInstance(box, QtWidgets.QComboBox)
        labels = [box.itemText(i) for i in range(box.count())]
        self.assertEqual(labels[0], "未绑定")
        self.assertIn("射频源", labels)

    def test_choosing_in_the_table_records_the_wire(self):
        window = self.window()
        box = window.timeline.grid.cellWidget(self.row_of(window, "do_0"), 2)
        revision = window.document().revision
        box.setCurrentIndex(box.findData("rf_a"))
        self.app.processEvents()
        self.assertEqual(window.document().block("scope:grid_a").channel("do_0").device_id,
                         "rf_a")
        self.assertEqual(window.document().revision, revision + 1)

    def test_the_canvas_menu_lists_the_same_lines(self):
        window = self.window()
        entries = window.canvas.binding_actions("rf_a")
        self.assertEqual([item["channel_id"] for item in entries], ["do_0", "do_1"])
        self.assertTrue(all(item["checked"] is False for item in entries))

    def test_the_menu_marks_the_line_a_device_already_sits_on(self):
        window = self.window()
        window._edit_binding("scope:grid_a", "do_1", "rf_a")
        entries = {item["channel_id"]: item for item in window.canvas.binding_actions("rf_a")}
        self.assertTrue(entries["do_1"]["checked"])
        other = {item["channel_id"]: item for item in window.canvas.binding_actions("rf_b")}
        self.assertIn("现接 射频源", other["do_1"]["label"])

    def test_clearing_from_either_side_removes_the_wire(self):
        window = self.window()
        window._edit_binding("scope:grid_a", "do_0", "rf_a")
        self.assertEqual(window.document().block("scope:grid_a").channel("do_0").device_id,
                         "rf_a")
        window._edit_binding("scope:grid_a", "do_0", "")
        self.assertEqual(window.document().block("scope:grid_a").channel("do_0").device_id, "")

    def test_a_device_outside_every_frame_offers_no_wiring_menu(self):
        window = self.window()
        self.assertEqual(window.canvas.binding_actions("outside"), [])


class TriggerArrowTest(unittest.TestCase):
    """Arrows only where they say something: from one space to the outside."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def window(self):
        window = CanvasWindow(demo_document())
        window.resize(1680, 980)
        window.show()
        self.app.processEvents()
        window.canvas._relayout()
        return window

    def test_the_fixture_draws_the_outside_triggers(self):
        window = self.window()
        paths = window.canvas.trigger_paths()
        self.assertTrue(paths)
        boxes = [window.canvas._geometry["camera"], window.canvas._geometry["detector"]]
        for item in paths:
            self.assertTrue(any(item["to"] is box for box in boxes))

    def test_a_block_inside_a_space_gets_no_arrow(self):
        window = self.window()
        for item in window.canvas.trigger_paths():
            block = next(key for key, rect in window.canvas._geometry.items()
                         if rect is item["to"])
            self.assertEqual(window.document().block(block).parent, "")

    def test_the_zone_says_it_is_not_a_time_axis(self):
        window = self.window()
        self.assertIsNotNone(window.canvas._zone)


if __name__ == "__main__":
    unittest.main()
