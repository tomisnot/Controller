"""The DAQ module: a plan, its compilation, and the editor that makes both."""
import json
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.timing_ui import (AO, DO, DaqError, Device, Line, Param, Plan, TimingError,
                            edges_of, to_pattern)
from ctrl.timing_ui.compile import level_at
from examples.timing_demo import demo_plan
from ctrl.timing_ui.widget import DaqCanvas, DaqEditor, fmt_ns


def send(widget, kind, x, y, button, buttons):
    event = QtGui.QMouseEvent(kind, QtCore.QPointF(x, y), button, buttons,
                              QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(widget, event)


def small_plan():
    plan = Plan(name="t", span_ns=1000.0, resolution_ns=1.0, lines=[
        Line("do_mot", "MOT 光", 0, DO,
             device=Device("mot", "MOT 光闸", params=[Param("delay", "延时", "ns",
                                                        0.0, 0, 1000)])),
        Line("ao_coil", "线圈", 0, AO, unit="V"),
    ])
    plan = plan.with_interval("do_mot", 0, 200)
    plan = plan.with_interval("do_mot", 500, 700)
    plan = plan.with_interval("ao_coil", 100, 800, 3.5)
    return plan


class PlanTest(unittest.TestCase):
    def test_an_overlapping_interval_splits_the_line(self):
        # With edges as truth an overlap is not an error: the line simply turns off
        # and on again inside the stretch.
        plan = small_plan().with_interval("do_mot", 100, 600)
        windows = plan.line("do_mot").sorted_intervals()
        self.assertGreaterEqual(len(windows), 2)

    def test_a_reversed_drag_still_makes_a_forward_interval(self):
        plan = Plan(span_ns=1000.0, lines=[Line("do", "线", 0, DO)])
        plan = plan.with_interval("do", 400, 100)
        self.assertEqual(plan.line("do").sorted_intervals()[0].start_ns, 100)
        self.assertEqual(plan.line("do").sorted_intervals()[0].end_ns, 400)

    def test_an_interval_past_the_span_is_refused(self):
        with self.assertRaises(DaqError):
            small_plan().with_interval("do_mot", 900, 1200)

    def test_a_parameter_outside_its_range_is_refused(self):
        with self.assertRaises(DaqError):
            small_plan().with_param("do_mot", "delay", 5000)

    def test_touching_runs_of_one_level_become_one_interval(self):
        plan = Plan(span_ns=1000.0, lines=[Line("do", "线", 0, DO)])
        plan = plan.with_interval("do", 0, 100)
        plan = plan.with_interval("do", 100, 300)
        self.assertEqual(len(plan.line("do").sorted_intervals()), 1)
        self.assertEqual(plan.line("do").sorted_intervals()[0].end_ns, 300)

    def test_a_gap_still_separates_two_intervals(self):
        plan = Plan(span_ns=1000.0, lines=[Line("do", "线", 0, DO)])
        plan = plan.with_interval("do", 0, 100)
        plan = plan.with_interval("do", 101, 300)
        self.assertEqual(len(plan.line("do").sorted_intervals()), 2)

    def test_different_levels_do_not_merge(self):
        plan = Plan(span_ns=1000.0, lines=[Line("ao", "线", 0, AO, initial=0.0)])
        plan = plan.with_interval("ao", 0, 100, 1.0)
        plan = plan.with_interval("ao", 100, 200, 2.0)
        self.assertEqual(len(plan.line("ao").sorted_intervals()), 2)

    def test_deleting_an_interval_keeps_the_others(self):
        plan = small_plan().without_interval("do_mot", 0)
        self.assertEqual(len(plan.line("do_mot").sorted_intervals()), 1)
        self.assertEqual(plan.line("do_mot").sorted_intervals()[0].start_ns, 500)


class ColumnsTest(unittest.TestCase):
    """The table's columns are steps with durations; changing one shifts the rest."""

    def test_boundaries_are_every_edge(self):
        plan = small_plan()
        self.assertEqual(plan.boundaries(), [0.0, 100.0, 200.0, 500.0, 700.0, 800.0, 1000.0])

    def test_a_longer_column_moves_everything_after_it(self):
        plan = small_plan()
        before = len(plan.line("do_mot").sorted_intervals())
        changed = plan.with_column(2, 500.0)      # [200,500) is now 500 ns
        self.assertAlmostEqual(changed.span_ns, 1200.0, delta=0.5)
        self.assertAlmostEqual(changed.line("do_mot").sorted_intervals()[1].start_ns,
                               700.0, delta=0.5)
        self.assertEqual(len(changed.line("do_mot").sorted_intervals()), before)

    def test_a_column_cannot_be_squeezed_to_nothing(self):
        from ctrl.timing_ui import DaqError
        with self.assertRaises(DaqError):
            small_plan().with_column(0, -100.0)


class CompileTest(unittest.TestCase):
    def test_an_interval_at_zero_sets_the_initial_level(self):
        pattern = to_pattern(small_plan())
        mot = next(item for item in pattern.channels if item.id == "do_mot")
        self.assertEqual(mot.initial_value, 1.0)
        self.assertEqual([(edge.at, edge.value) for edge in mot.edges],
                         [(200, 0.0), (500, 1.0), (700, 0.0)])

    def test_an_analog_line_keeps_its_value(self):
        pattern = to_pattern(small_plan())
        coil = next(item for item in pattern.channels if item.id == "ao_coil")
        self.assertEqual([(edge.at, edge.value) for edge in coil.edges],
                         [(100, 3.5), (800, 0.0)])

    def test_the_markers_are_every_boundary(self):
        pattern = to_pattern(small_plan())
        self.assertEqual(pattern.markers, [100, 200, 500, 700, 800])

    def test_the_demo_plan_compiles(self):
        plan = demo_plan()
        pattern = to_pattern(plan)
        self.assertEqual(len(pattern.channels), len(plan.lines))
        self.assertTrue(any(channel.edges for channel in pattern.channels))


class EditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def editor(self):
        editor = DaqEditor(small_plan())
        editor.resize(900, 260)
        editor.show()
        self.app.processEvents()
        return editor

    def test_the_lane_header_shows_only_the_device(self):
        editor = self.editor()
        names = [widget.objectName() for widget in editor.canvas.findChildren(QtWidgets.QWidget)]
        self.assertNotIn("daqField", names)
        self.assertNotIn("daqPopup", names)

    def test_hovering_the_lane_opens_the_device_knobs(self):
        editor = self.editor()
        canvas = editor.canvas
        line = canvas.plan().line("do_mot")
        canvas._open_popup(line, QtCore.QPoint(20, int(canvas._row_top(0) + 8)))
        self.assertIsNotNone(canvas._popup)
        self.assertEqual(canvas._popup_line, "do_mot")
        canvas._close_popup()
        self.assertIsNone(canvas._popup)

    def test_a_knob_edit_reaches_the_plan(self):
        editor = self.editor()
        problems = []
        editor.canvas.problemRaised.connect(problems.append)
        editor.canvas._param_changed("do_mot", "delay", 120.0)
        self.assertEqual(editor.plan().line("do_mot").device.param("delay").value, 120.0)
        editor.canvas._param_changed("do_mot", "delay", 9999.0)
        self.assertEqual(editor.plan().line("do_mot").device.param("delay").value, 120.0)
        self.assertTrue(problems)

    def test_clicking_a_bar_summons_head_body_and_tail(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.select("do_mot", 0)
        self.assertEqual(sorted(canvas._ends), ["body", "head", "tail"])
        self.assertEqual(canvas._ends["head"]["edit"].text(), "0")
        self.assertEqual(canvas._ends["tail"]["edit"].text(), "0.2")
        self.assertEqual(canvas._ends["body"]["edit"].text(), "0.2")

    def test_typing_the_tail_moves_the_end(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.select("do_mot", 0)
        canvas._ends["tail"]["edit"].setText("0.15")
        canvas._commit_end("tail")
        item = editor.plan().line("do_mot").sorted_intervals()[0]
        self.assertAlmostEqual(item.end_ns, 150.0, delta=0.5)
        self.assertAlmostEqual(item.start_ns, 0.0, delta=0.5)

    def test_typing_the_body_moves_the_end_not_the_start(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.select("do_mot", 0)
        canvas._ends["body"]["edit"].setText("0.05")
        canvas._commit_end("body")
        item = editor.plan().line("do_mot").sorted_intervals()[0]
        self.assertAlmostEqual(item.start_ns, 0.0, delta=0.5)
        self.assertAlmostEqual(item.end_ns, 50.0, delta=0.5)

    def test_clicking_empty_space_takes_the_boxes_away(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.select("do_mot", 0)
        self.assertTrue(canvas._ends)
        canvas._select("", -1)
        self.assertFalse(canvas._ends)

    def test_an_impossible_tail_is_refused(self):
        editor = self.editor()
        canvas = editor.canvas
        problems = []
        canvas.problemRaised.connect(problems.append)
        canvas.select("do_mot", 0)
        canvas._ends["tail"]["edit"].setText("99")
        canvas._commit_end("tail")
        item = editor.plan().line("do_mot").sorted_intervals()[0]
        self.assertAlmostEqual(item.end_ns, 200.0, delta=0.5)
        self.assertTrue(problems)

    def test_the_handles_are_straight_when_the_bar_is_wide(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_view(0.0, 1000.0)
        canvas.select("ao_coil", 0)
        self.assertTrue(canvas._ends_straight)
        rect = canvas._ends_anchor
        centers = [canvas._ends[key]["frame"].x()
                   + canvas._ends[key]["frame"].width() / 2
                   for key in ("head", "body", "tail")]
        for center, anchor in zip(centers,
                                  (rect.left(), rect.center().x(), rect.right())):
            self.assertAlmostEqual(center, anchor, delta=1.5)

    def test_the_popup_stays_at_the_lane(self):
        editor = self.editor()
        canvas = editor.canvas
        line = canvas.plan().line("do_mot")
        canvas._open_popup(line)
        first = canvas._popup.geometry()
        canvas._open_popup(line)
        self.assertEqual(canvas._popup.geometry(), first)
        canvas._close_popup()

    def test_right_click_adds_and_removes(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.add_interval_at("ao_coil", 850.0)
        self.assertEqual(len(editor.plan().line("ao_coil").sorted_intervals()), 2)
        canvas.delete_at("ao_coil", 1)
        self.assertEqual(len(editor.plan().line("ao_coil").sorted_intervals()), 1)

    def test_a_dragged_head_snaps_to_a_neighbour_tail(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_view(0.0, 1000.0)
        rect = canvas._bar_rect(0, canvas.plan().line("do_mot").sorted_intervals()[0])
        y = int(rect.center().y())
        start = int(rect.center().x())
        target = int(canvas._time_to_x(505.0))
        send(canvas, QtCore.QEvent.MouseButtonPress, start, y,
             QtCore.Qt.LeftButton, QtCore.Qt.NoButton)
        send(canvas, QtCore.QEvent.MouseMove, target, y,
             QtCore.Qt.NoButton, QtCore.Qt.LeftButton)
        send(canvas, QtCore.QEvent.MouseButtonRelease, target, y,
             QtCore.Qt.LeftButton, QtCore.Qt.NoButton)
        starts = [item.start_ns for item in editor.plan().line("do_mot").sorted_intervals()]
        self.assertTrue(any(abs(value - 500.0) < 0.001 for value in starts))

    def test_a_drag_far_from_every_edge_keeps_the_grid(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_view(0.0, 1000.0)
        snapped, guide = canvas._snap_value(303.7)
        self.assertAlmostEqual(snapped, 304.0, delta=0.51)

    def test_dragging_in_an_empty_stretch_adds_an_interval(self):
        editor = self.editor()
        canvas = editor.canvas
        y = canvas._row_top(0) + 12
        start = int(canvas._time_to_x(250.0))
        end = int(canvas._time_to_x(400.0))
        self.assertLess(start, end)
        send(canvas, QtCore.QEvent.MouseButtonPress, start, y,
             QtCore.Qt.LeftButton, QtCore.Qt.NoButton)
        send(canvas, QtCore.QEvent.MouseMove, end, y,
             QtCore.Qt.NoButton, QtCore.Qt.LeftButton)
        send(canvas, QtCore.QEvent.MouseButtonRelease, end, y,
             QtCore.Qt.LeftButton, QtCore.Qt.NoButton)
        intervals = editor.plan().line("do_mot").sorted_intervals()
        self.assertTrue(any(200 < item.start_ns < 400 for item in intervals))

    def test_delete_removes_the_selected_interval(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.select("do_mot", 0)
        canvas.delete_selected()
        self.assertEqual(len(editor.plan().line("do_mot").sorted_intervals()), 1)

    def test_zoom_narrows_the_view(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_view(0.0, 100.0)
        self.assertAlmostEqual(canvas.view()[1], 100.0, places=3)
        canvas.zoom(2.0)
        self.assertAlmostEqual(canvas.view()[1], 50.0, places=3)


class GridModeTest(unittest.TestCase):
    """The same rows, with the capsule area turned into a table of cells."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def editor(self):
        editor = DaqEditor(small_plan())
        editor.resize(900, 260)
        editor.show()
        self.app.processEvents()
        return editor

    def test_the_three_modes_switch(self):
        editor = self.editor()
        self.assertEqual(editor.canvas.mode(), "bars")
        editor._set_mode("grid")
        self.assertTrue(editor.canvas.grid_mode())
        editor._set_mode("signal")
        self.assertEqual(editor.canvas.mode(), "signal")
        editor._set_mode("bars")
        self.assertFalse(editor.canvas.grid_mode())

    def test_the_signal_mode_keeps_the_same_plan(self):
        editor = self.editor()
        before = [(i.start_ns, i.end_ns) for i in editor.plan().line("do_mot").sorted_intervals()]
        editor._set_mode("signal")
        after = [(i.start_ns, i.end_ns) for i in editor.plan().line("do_mot").sorted_intervals()]
        self.assertEqual(before, after)

    def test_a_cell_flicks_one_column_of_one_line(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_grid(True)
        edges = canvas._boundaries()
        start, end = edges[2], edges[3]
        canvas.set_cell("do_mot", start, end, False)
        levels = [level_at(canvas.plan().line("do_mot"), canvas.plan(),
                           (a + b) / 2) for a, b in zip(edges, edges[1:])]
        self.assertFalse(any(abs(value - 1.0) < 1e-9
                             for value in levels[2:3]))

    def test_turning_a_cell_on_merges_with_its_neighbour(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_grid(True)
        edges = canvas._boundaries()
        start, end = edges[0], edges[1]
        canvas.set_cell("ao_coil", start, end, True)
        self.assertAlmostEqual(level_at(canvas.plan().line("ao_coil"),
                                        canvas.plan(), (start + end) / 2), 1.0,
                               places=6)

    def test_the_ruler_shows_the_column_durations(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_grid(True)
        durations = canvas.plan().step_durations()
        self.assertEqual(len(durations), len(canvas._boundaries()) - 1)
        canvas._columns_edit_text = None

    def test_typing_a_column_duration_shifts_the_bars(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_grid(True)
        before = canvas.plan().boundaries()[3]
        from ctrl.timing_ui.widget import fmt_us
        class Fake:
            def __init__(self, text):
                self._text = text
            def text(self):
                return self._text
            def deleteLater(self):
                pass
        canvas._commit_column(2, Fake("0.5"))        # 500 ns, was 300
        self.assertAlmostEqual(canvas.plan().boundaries()[3] - before, 200.0, delta=0.5)

    def test_the_cells_and_the_bars_are_the_same_plan(self):
        editor = self.editor()
        canvas = editor.canvas
        canvas.set_grid(True)
        edges = canvas._boundaries()
        canvas.set_cell("do_mot", edges[0], edges[1], False)
        plan = editor.plan()
        canvas.set_grid(False)
        self.assertEqual(plan, editor.plan())
        self.assertTrue(plan.line("do_mot").sorted_intervals())


class BindingTest(unittest.TestCase):
    """Right-click a channel header: pick a device from the registry."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def devices(self):
        from pathlib import Path
        from ctrl.timing_ui.picker import devices_from_registry
        root = Path(__file__).resolve().parents[1]
        return devices_from_registry(root / "data/device_manager/registry.json")

    def test_the_registry_turns_into_pickable_devices(self):
        devices = self.devices()
        self.assertTrue(devices)
        self.assertTrue(all(device.id and device.label for device in devices))

    def test_binding_and_unbinding_a_channel(self):
        editor = DaqEditor(small_plan())
        editor.set_devices(self.devices())
        target = self.devices()[0]
        editor._apply_device("do_mot", target)
        self.assertEqual(editor.plan().line("do_mot").device.id, target.id)
        editor._apply_device("do_mot", None)
        self.assertIsNone(editor.plan().line("do_mot").device)


class SnapshotTest(unittest.TestCase):
    """The plan compiles to a run snapshot, and a snapshot rebuilds the plan."""

    def test_the_plan_compiles_to_a_snapshot(self):
        from ctrl.timing_ui.snapshot import to_spec
        from ctrl.run_snapshot.compiler import prepare
        prepared = prepare(to_spec(demo_plan()))
        body = json.loads(prepared.snapshot.payload)
        self.assertEqual(prepared.snapshot.hash, prepared.snapshot.hash)
        self.assertEqual(len(body["timing"][0]["channels"]), 32)
        self.assertTrue(body["compiled"])

    def test_the_snapshot_rebuilds_the_same_plan(self):
        from ctrl.timing_ui.snapshot import from_body, to_spec
        from ctrl.run_snapshot.compiler import prepare
        source = demo_plan()
        body = json.loads(prepare(to_spec(source)).snapshot.payload)
        restored = from_body(body)
        self.assertEqual(len(restored.lines), len(source.lines))
        self.assertAlmostEqual(restored.span_ns, source.span_ns, delta=1.0)
        for line in source.lines:
            back = restored.line(line.id)
            self.assertIsNotNone(back)
            self.assertEqual([(i.start_ns, i.end_ns) for i in back.sorted_intervals()],
                             [(i.start_ns, i.end_ns) for i in line.sorted_intervals()])
            if line.device:
                self.assertEqual([p.key for p in back.device.params],
                                 [p.key for p in line.device.params])
                for left, right in zip(line.device.params, back.device.params):
                    self.assertAlmostEqual(left.value, right.value, places=6)

    def test_a_changed_plan_is_a_different_snapshot(self):
        from ctrl.timing_ui.snapshot import to_spec
        from ctrl.run_snapshot.compiler import prepare
        one = prepare(to_spec(demo_plan()))
        edited = demo_plan().with_interval("do_spare", 0, 1_000_000)
        two = prepare(to_spec(edited))
        self.assertNotEqual(one.snapshot.hash, two.snapshot.hash)

    def test_transient_state_is_not_in_the_snapshot(self):
        from ctrl.timing_ui.snapshot import to_spec
        spec = to_spec(demo_plan())
        text = json.dumps(spec)
        for word in ("view", "selected", "scroll"):
            self.assertNotIn(word, text)


class RelationTest(unittest.TestCase):
    """Edges carry relations: ref + delay. The views must never lose them."""

    def plan(self):
        plan = Plan(span_ns=1000.0, lines=[Line("do", "线", 0, DO)])
        return plan.with_interval("do", 100, 300)

    def test_a_relative_edge_resolves_through_its_reference(self):
        plan = self.plan().with_relation("do:2", "do:1", 50.0)
        self.assertEqual(plan.resolve()["do:2"], 150.0)

    def test_moving_a_relative_edge_changes_the_delay_not_the_reference(self):
        plan = self.plan().with_relation("do:2", "do:1", 50.0)
        moved = plan.with_edge_time("do:2", 400.0)
        self.assertEqual(moved.edge("do:2").ref, "do:1")
        self.assertEqual(moved.edge("do:2").delay, 300.0)
        self.assertEqual(moved.resolve()["do:2"], 400.0)

    def test_freezing_an_edge_drops_the_relation(self):
        plan = self.plan().with_relation("do:2", "do:1", 50.0)
        frozen = plan.with_edge_absolute("do:2", 320.0)
        self.assertEqual(frozen.edge("do:2").ref, "")
        self.assertEqual(frozen.resolve()["do:2"], 320.0)

    def test_a_reference_cycle_is_refused(self):
        plan = self.plan().with_relation("do:2", "do:1", 50.0)
        with self.assertRaises(TimingError):
            plan.with_relation("do:1", "do:2", 0.0)

    def test_a_column_shift_keeps_the_relation_and_moves_the_delay(self):
        plan = self.plan().with_relation("do:2", "do:1", 50.0)
        shifted = plan.with_column(2, 400.0)      # [200, 1000) column grows
        self.assertEqual(shifted.edge("do:2").ref, "do:1")
        self.assertAlmostEqual(shifted.edge("do:2").delay, 50.0, delta=0.5)

    def test_a_deleted_segment_does_not_take_its_neighbour_with_it(self):
        plan = self.plan().with_interval("do", 500, 700)
        after = plan.without_interval("do", 0)
        windows = after.line("do").sorted_intervals()
        self.assertEqual([(w.start_ns, w.end_ns) for w in windows], [(500.0, 700.0)])


class SnapshotRoundTripTest(unittest.TestCase):
    """Plan -> spec -> frozen body -> plan, with edges rebuilt from the absolute edges."""

    def test_the_snapshot_rebuilds_every_segment(self):
        import json
        from ctrl.run_snapshot.compiler import prepare
        from examples.timing_demo import demo_plan
        from ctrl.timing_ui.snapshot import from_body, to_spec
        source = demo_plan()
        body = json.loads(prepare(to_spec(source)).snapshot.payload)
        back = from_body(body)
        self.assertEqual(len(back.lines), len(source.lines))
        for line in source.lines:
            mine = [(w.start_ns, w.end_ns) for w in line.sorted_intervals()]
            theirs = [(w.start_ns, w.end_ns) for w in back.line(line.id).sorted_intervals()]
            self.assertEqual(mine, theirs, line.id)


class DeviceBlockTest(unittest.TestCase):
    """Every device is a block; the host only needs a widget."""

    def simple(self):
        return Device("mot", "MOT 光闸",
                      params=[Param("delay", "延时", "ns", 0.0, 0.0, 1000.0)])

    def test_a_simple_device_is_a_parameter_block(self):
        from ctrl.timing_ui.blocks import ParamBlock, build_block
        block = build_block(self.simple())
        self.assertIsInstance(block, ParamBlock)
        self.assertIn("delay", block.fields)

    def test_typing_drafts_and_enter_submits_once(self):
        from ctrl.timing_ui.blocks import build_block
        block = build_block(self.simple())
        drafts, seen = [], []
        block.draftChanged.connect(lambda *item: drafts.append(item))
        block.changed.connect(lambda *item: seen.append(item))
        field = block.fields["delay"]
        field.setText("5")
        field.textEdited.emit("5")
        self.assertEqual(seen, [])
        self.assertEqual(drafts, [("mot", "delay", "5")])
        field.editingFinished.emit()
        self.assertEqual(seen, [("mot", "delay", 5.0)])
        field.editingFinished.emit()
        self.assertEqual(len(seen), 1)          # the same text does not submit twice

    def test_a_complex_device_is_asked_for_its_own_block(self):
        from ctrl.timing_ui.blocks import ComplexBlock, build_block
        seen = []
        device = Device("awg", "Raman AWG", kind="complex")

        def factory(dev, values, parent):
            seen.append(dev.id)
            return ComplexBlock(dev, values, parent)

        block = build_block(device, factory=factory)
        self.assertIsInstance(block, ComplexBlock)
        self.assertEqual(seen, ["awg"])

    def test_the_header_popup_hosts_the_block(self):
        from ctrl.timing_ui.blocks import ComplexBlock
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        device = Device("awg", "Raman AWG", kind="complex")
        plan = Plan(span_ns=1000.0, lines=[Line("awg", "Raman AWG", 0, DO, "", 0.0, [])])
        plan.lines[0].device = device
        plan.lines[0]._plan = plan
        canvas = DaqCanvas(plan)
        canvas.resize(900, 220)
        canvas.show()
        app.processEvents()
        opened = []
        canvas.deviceEditRequested.connect(opened.append)
        canvas._open_popup(plan.lines[0])
        self.assertIsNotNone(canvas._popup)
        self.assertIsInstance(canvas._popup.block, ComplexBlock)
        canvas._popup.block.editRequested.emit("awg")
        self.assertEqual(opened, ["awg"])
        canvas._close_popup()
        canvas.close()



if __name__ == "__main__":
    unittest.main()