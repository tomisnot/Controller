"""Exercise the real console, registry publication and formal run store together."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtTest, QtWidgets

from ctrl.app.shell import ConsoleWindow
from ctrl.device_manager import DeviceClient, DeviceManager
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import virtual_driver_loader
from ctrl.run_snapshot import RunSnapshots

ROOT = Path(__file__).resolve().parents[1]


class PlanAddressTests(unittest.TestCase):
    """Address resolution is the difference between "scanned" and "quietly not scanned"."""

    def test_an_unknown_address_is_reported(self):
        from ctrl.app import sequence
        devices = {"dc": {"parameters": {"voltage": {"target": 1}}}}
        self.assertEqual(sequence.check(devices, [{"path": "dc/voltage", "values": [2]}]), [])
        problems = sequence.check(devices, [{"path": "dc/nope", "values": [2]}])
        self.assertEqual(len(problems), 1)
        self.assertIn("地址不存在", problems[0][1])
        with self.assertRaises(sequence.SlotError):
            sequence.document(devices, {"dc/nope": 2})

    def test_a_stale_timing_edge_address_is_reported(self):
        from ctrl.app import sequence
        document = {"form": "table", "span_ns": 100.0, "boundaries_ns": [0.0, 100.0],
                    "channels": [{"id": "dg_a", "values": [0]}]}
        definitions = {"dg": {"values": "ctrl/timing/document.py"}}
        problems = sequence.check({"dg": {"timing": document}},
                                  [{"path": "dg/timing/edge[dg_a:1].at", "values": [10]}],
                                  definitions)
        self.assertEqual(len(problems), 1)
        self.assertIn("表格文档没有边沿地址", problems[0][1])

    def test_a_device_without_a_declared_resolver_cannot_be_swept(self):
        from ctrl.app import sequence
        devices = {"box": {"parameters": {}, "blob": {"x": 1}}}
        problems = sequence.check(devices, [{"path": "box/blob.x", "values": [2]}], {"box": {}})
        self.assertEqual(problems, [("box/blob.x", "地址不存在：box/blob.x")])


class ConsoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        base = ROOT / "data/runtime"
        base.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.registry = root / "registry.json"
        shutil.copyfile(ROOT / "data/registry.json", self.registry)
        shutil.copytree(ROOT / "data/waveform_tasks", root / "waveform_tasks",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.manager = DeviceManager(root / "devices.sqlite3", virtual_driver_loader(), registry_file=self.registry)
        self.addCleanup(self.manager.close)
        self.runs = RunSnapshots(root / "runs", self.manager)
        self.addCleanup(self.runs.close)
        service = DeviceService(self.manager, run_snapshots=self.runs).start()
        self.addCleanup(service.close)
        self.client = DeviceClient(service.url, service.tokens["human"])
        shutil.copyfile(ROOT / "check/fixtures/current_snapshot.json",
                        root / "current_snapshot.json")
        self.window = ConsoleWindow(root / "gui", client=self.client)
        self.addCleanup(self.window.close)
        self.window.show()

    def until(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate() and time.monotonic() < deadline:
            QtTest.QTest.qWait(20)
        self.assertTrue(predicate(), self.window.runs.state.text())

    def test_mixed_gui_snapshot_runs_through_formal_service(self):
        window = self.window
        cells = window.config.canvas.cells
        self.assertEqual(len(cells), 60)
        self.assertEqual(set(window.timing_blocks), {"daq", "dg", "ps"})
        self.assertEqual(set(window.submission_spec()["devices"]), set(window.definitions))

        voltage = cells["dc"].body.fields["voltage"]
        voltage.setText("2.75")
        voltage.returnPressed.emit()
        dg = window.timing_blocks["dg"].editor
        plan = dg.plan().with_edge("dg_a", 50, 1)
        plan = plan.with_edge("dg_a", plan.span_ns, 0)
        plan = plan.with_relation("dg_a:2", "dg_a:1", plan.span_ns - 50)
        dg.canvas._emit(plan)

        awg = cells["awg"].body
        self.assertEqual(window.config.canvas.cells["vsg"].body.mode, "full")
        awg.full_button.click()
        self.assertEqual(window.config.canvas.cells["awg"].body.mode, "full")
        awg.assign_task(["1"], (ROOT / "data/waveform_tasks/aom_tone.py").read_text(encoding="utf-8"))
        self.assertEqual(awg.session.task.meta["id"], "aom.tone")
        awg.generate_task(["1"])
        self.until(lambda: awg.session.process is None)
        awg.adopt_task(["1"])

        def submit():
            window.runs._run(submit=True)
            self.until(lambda: not window.runs._busy)

        self.manager.execute("set_mode", {"mode": "ai"})
        submit()
        self.assertIn("ai", window.runs.state.text())
        self.manager.execute("set_mode", {"mode": "human"})
        submit()
        receipt = window.runs.last_result
        self.assertIsNotNone(receipt, window.runs.state.text())
        stored = window.submission_spec()
        self.assertEqual(set(stored["devices"]), set(window.definitions))
        self.assertAlmostEqual(
            float(stored["devices"]["dc"]["parameters"]["voltage"]["target"]), 2.75)
        self.assertAlmostEqual(
            float(stored["devices"]["dc"]["parameters"]["limit"]["target"]), 0.05)
        self.assertEqual(window.snapshot.status("dc", "voltage")[0], "compiled")
        self.assertIn("#e7f5ee", cells["dc"].body.fields["voltage"].styleSheet())
        wave = stored["devices"]["awg"]["parameters"]["1"]["target"]
        self.assertNotIn("sample_rate_hz", wave)
        self.assertNotIn("count", wave)
        self.assertEqual(stored["devices"]["awg"]["parameters"]["view"]["target"], "full")
        self.assertNotIn("samples", wave)
        self.assertIn("task", wave["definition"])
        self.assertNotIn("resolved", wave["definition"])
        backups = sorted((window.snapshot.path.parent / "snapshots").glob("*.json"))
        self.assertTrue(backups, "运行成功后应存档提交的配置")
        archived = json.loads(backups[-1].read_text(encoding="utf-8"))
        self.assertEqual(archived["schema_version"], 1)
        self.assertEqual(archived["devices"]["dc"]["parameters"]["voltage"]["target"], 2.75)
        self.assertIn("compile", archived)
        self.assertTrue(backups[-1].name.endswith(
            receipt["snapshot_id"].removeprefix("sha256:")[:16] + ".json"))

    def test_pick_glow_is_off_until_picking(self):
        self.assertFalse(self.window.config._glow.isVisible())
        self.window.begin_pick()
        self.assertTrue(self.window.config._glow.isVisible())
        self.window.end_pick()
        self.assertFalse(self.window.config._glow.isVisible())

    def test_the_orchestration_page_enters_pick_mode(self):
        window = self.window
        self.assertEqual([window.tabs.tabText(index) for index in range(window.tabs.count())],
                         ["设备配置", "任务编排", "运行", "设备管理"])
        window.tabs.setCurrentWidget(window.tasks)
        window.tasks.pick_button.click()
        self.assertTrue(window._picking)
        self.assertIs(window.tabs.currentWidget(), window.config)
        self.assertTrue(window.config._glow.isVisible())
        from PyQt5 import QtCore as Core, QtTest
        block = window.config.canvas.cells["dc"].body
        QtTest.QTest.mouseClick(block.fields["mode"], Core.Qt.LeftButton)
        self.assertEqual(window.plan.variables[-1]["path"], "dc/mode")
        self.assertEqual(window.plan.variables[-1]["type"], "string")
        window.tasks.pick_button.click()
        self.assertFalse(window._picking)
        self.assertFalse(window.config._glow.isVisible())

    def test_a_waveform_task_parameter_is_selectable(self):
        window = self.window
        awg = window.config.canvas.cells["awg"].body
        self.assertEqual(awg.mode, "compact")
        self.assertIn("1~frequency_mhz", awg.fields)
        window.begin_pick()
        from PyQt5 import QtCore as Core, QtTest
        QtTest.QTest.mouseClick(awg.fields["1~frequency_mhz"], Core.Qt.LeftButton)
        window.end_pick()
        slot = window.plan.variables[-1]
        self.assertEqual(slot["path"], "awg/waveform[1].frequency_mhz")
        self.assertEqual(slot["kind"], "waveform.task_param")
        self.assertEqual(len(window.tasks.rows), 1)
        self.assertEqual(window.tasks.rows[0].path, "awg/waveform[1].frequency_mhz")
        self.assertIsNotNone(getattr(awg.fields["1~frequency_mhz"], "_pick_glow", None))

    def test_selected_variables_stay_marked_and_appear_in_the_table(self):
        window = self.window
        from PyQt5 import QtCore as Core, QtTest
        window.begin_pick()
        block = window.config.canvas.cells["dc"].body
        QtTest.QTest.mouseClick(block.fields["voltage"], Core.Qt.LeftButton)
        window.end_pick()
        self.assertIsNotNone(getattr(block.fields["voltage"], "_pick_glow", None))
        self.assertEqual(len(window.tasks.rows), 1)
        self.assertEqual(window.tasks.rows[0].path, "dc/voltage")

        window.begin_pick()
        QtTest.QTest.mouseClick(block.fields["mode"], Core.Qt.LeftButton)
        window.end_pick()
        self.assertEqual(len(window.tasks.rows), 2)
        self.assertEqual(window.tasks.rows[1].path, "dc/mode")

    def test_value_generators(self):
        from ctrl.app.orchestration import evaluate, generate
        self.assertEqual(generate({"type": "number"}, "list", "left", "", "", "", "", "1, 2，3"),
                         ([1.0, 2.0, 3.0], ""))
        self.assertEqual(generate({"type": "integer"}, "linear", "left", "1", "1", "3", "", ""),
                         ([1, 2, 3], ""))
        self.assertEqual(generate({"type": "number"}, "linear", "middle", "0", "1", "5", "", ""),
                         ([0.0, 1.0, -1.0, 2.0, -2.0], ""))
        self.assertEqual(generate({"type": "number"}, "log", "left", "1", "10", "3", "", ""),
                         ([1.0, 10.0, 100.0], ""))
        self.assertEqual(generate({"type": "number"}, "script", "left", "", "", "",
                                  "linspace(1, 3, 3)", ""), ([1.0, 2.0, 3.0], ""))
        self.assertEqual(generate({"type": "string"}, "linear", "left", "1", "1", "3", "", "a, b"),
                         (["a", "b"], ""))
        self.assertEqual(generate({"kind": "waveform.task_param", "type": "number"}, "list",
                                  "left", "", "", "", "", "80, 85"), ([80.0, 85.0], ""))
        with self.assertRaises(ValueError):
            evaluate("__import__('os').system('x')")

    def test_a_waveform_task_axis_writes_values(self):
        window = self.window
        from PyQt5 import QtCore as Core, QtTest
        awg = window.config.canvas.cells["awg"].body
        awg.assign_task(["1"], (ROOT / "data/waveform_tasks/aom_tone.py").read_text(encoding="utf-8"))
        self.assertEqual(awg.session.task.meta["id"], "aom.tone")
        awg.generate_task(["1"])
        self.until(lambda: awg.session.process is None)
        awg.adopt_task(["1"])
        window.begin_pick()
        QtTest.QTest.mouseClick(awg.fields["1~frequency_mhz"], Core.Qt.LeftButton)
        window.end_pick()
        row = window.tasks.rows[0]
        row.list_edit.setText("80, 85")
        QtTest.QTest.qWait(1500)
        axis = window.plan.axes[0]
        self.assertEqual(axis["values"], [80.0, 85.0])
        spec = window.submission_spec()
        self.assertEqual(spec["plan"]["axes"][0],
                         {"path": "awg/waveform[1].frequency_mhz", "values": [80.0, 85.0]})

        window.runs._run(submit=True)
        self.until(lambda: window.runs.state.text().startswith("编排 1/"))
        self.assertAlmostEqual(float(awg.fields["1~frequency_mhz"].text()), 80.0)
        self.until(lambda: not window.runs._busy)
        folders = list((window.snapshot.path.parent / "sequences").iterdir())
        self.assertEqual(len(folders), 1)
        first = json.loads((folders[0] / "point-0001.json").read_text(encoding="utf-8"))
        target = first["devices"]["awg"]["parameters"]["1"]["target"]
        self.assertAlmostEqual(float(target["definition"]["parameters"]["frequency_mhz"]), 80.0)
        self.assertNotIn("resolved", target["definition"])

    def test_run_blocks_on_uncommitted_devices_and_commits_all(self):
        window = self.window
        field = window.config.canvas.cells["dc"].body.fields["voltage"]
        field.setText("3.3")
        field.textEdited.emit("3.3")
        window.runs._run(submit=True)
        self.until(lambda: not window.runs._busy)
        self.assertIn("未提交", window.runs.state.text())
        self.assertFalse(window.runs.commit_all.isHidden())
        self.assertEqual(float(window.snapshot.devices["dc"]["parameters"]["voltage"]["target"]), 1.2)
        window.runs.commit_all.click()
        self.until(lambda: not window.runs._busy and window.runs.last_result is not None)
        self.assertEqual(float(window.snapshot.devices["dc"]["parameters"]["voltage"]["target"]), 3.3)
        self.assertTrue(window.runs.commit_all.isHidden())

    def test_plan_expands_to_points(self):
        from ctrl.app.sequence import apply, points
        plan = {"axes": [{"path": "dc/voltage", "values": [1, 2]},
                         {"path": "dc/limit", "values": [0.1, 0.2]}]}
        self.assertEqual(points(plan), [
            {"dc/voltage": 1, "dc/limit": 0.1},
            {"dc/voltage": 1, "dc/limit": 0.2},
            {"dc/voltage": 2, "dc/limit": 0.1},
            {"dc/voltage": 2, "dc/limit": 0.2}])
        devices = {"dc": {"parameters": {"voltage": {"target": 0}}}}
        self.assertEqual(apply(devices, "dc/voltage", 3), "dc")
        self.assertEqual(devices["dc"]["parameters"]["voltage"]["target"], 3)

    def test_an_axis_is_saved_submitted_and_archived(self):
        window = self.window
        from PyQt5 import QtCore as Core, QtTest
        window.begin_pick()
        block = window.config.canvas.cells["dc"].body
        QtTest.QTest.mouseClick(block.fields["voltage"], Core.Qt.LeftButton)
        window.end_pick()
        self.assertEqual(len(window.tasks.rows), 1)
        row = window.tasks.rows[0]
        row.list_edit.setText("1, 2, 3")
        QtTest.QTest.qWait(500)
        self.assertEqual(window.plan.axes[0]["values"], [1.0, 2.0, 3.0])
        self.assertEqual(window.plan.axes[0]["mode"], "list")
        submitted = window.submission_spec()["plan"]["axes"][0]
        self.assertEqual(set(submitted), {"path", "values"})
        self.assertEqual(submitted["values"], [1.0, 2.0, 3.0])
        self.assertEqual(window.tasks.summary.text(), "1 个轴 · 3 点")

        row.set_mode("linear")
        row.start_edit.setText("1")
        row.step_edit.setText("0.5")
        row.count_edit.setText("3")
        QtTest.QTest.qWait(500)
        self.assertEqual(window.plan.axes[0]["values"], [1.0, 1.5, 2.0])
        self.assertEqual(window.plan.axes[0]["mode"], "linear")
        self.assertEqual(window.submission_spec()["plan"]["axes"][0]["values"], [1.0, 1.5, 2.0])
        before = window.snapshot.devices["dc"]["parameters"]["voltage"]["target"]
        window.runs._run(submit=True)
        self.until(lambda: window.runs.state.text().startswith("编排 1/"))
        self.assertAlmostEqual(float(block.fields["voltage"].text()), float(before))
        self.until(lambda: not window.runs._busy)
        receipt = window.runs.last_result
        self.assertIsNotNone(receipt, window.runs.state.text())
        folders = list((window.snapshot.path.parent / "sequences").iterdir())
        self.assertEqual(len(folders), 1)
        plan_document = json.loads((folders[0] / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan_document["plan"]["axes"][0]["values"], [1.0, 1.5, 2.0])
        first = json.loads((folders[0] / "point-0001.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(float(first["devices"]["dc"]["parameters"]["voltage"]["target"]), 1.0)
        self.assertTrue((folders[0] / "results").is_dir())
        for index in (2, 3):
            self.assertTrue((folders[0] / f"point-{index:04d}.json").is_file())
        self.assertEqual(window.snapshot.devices["dc"]["parameters"]["voltage"]["target"], before)

    def test_an_unresolvable_axis_blocks_the_run(self):
        window = self.window
        window.plan.variables = [{"device": "dc", "kind": "param", "key": {"name": "nope"},
                                  "value": 1.0, "unit": "V", "display_unit": "V",
                                  "label": "无", "type": "number", "path": "dc/nope"}]
        window.plan.axes = [{"path": "dc/nope", "mode": "list", "direction": "left",
                             "values": [1.0]}]
        window._refresh_selection()
        window.runs._run(submit=True)
        self.until(lambda: not window.runs._busy)
        self.assertIn("地址不可用", window.runs.state.text())
        self.assertIsNone(window.runs.last_result)
        self.assertFalse(window.snapshot.running)

    def test_a_sequence_can_be_stopped(self):
        window = self.window
        folder = window.snapshot.path.parent / "sequences" / "manual"
        (folder / "results").mkdir(parents=True)
        window._sequence = {"points": [{"dc/voltage": 2.0}], "index": 0,
                            "base": window.snapshot.export_document(),
                            "folder": folder, "count": 1}
        window._sequence_start()
        self.assertFalse(window.runs.stop_button.isHidden())
        window._stop_sequence()
        self.assertTrue(window.runs.stop_button.isHidden())
        self.assertFalse(window.snapshot.running)
        self.assertFalse(window.runs._busy)

    def test_plan_file_survives_refresh_and_snapshot_does_not_own_it(self):
        from ctrl.app.plan_file import PlanFile
        window = self.window
        from PyQt5 import QtCore as Core, QtTest
        window.begin_pick()
        block = window.config.canvas.cells["dc"].body
        QtTest.QTest.mouseClick(block.fields["voltage"], Core.Qt.LeftButton)
        window.end_pick()
        window.tasks.rows[0].list_edit.setText("1, 2")
        QtTest.QTest.qWait(500)
        self.assertTrue(window.plan.path.is_file())
        self.assertNotIn("plan", window.snapshot.export_document())
        self.window._project_devices()
        self.assertEqual(window.plan.variables[-1]["path"], "dc/voltage")
        self.assertEqual(window.plan.axes[0]["values"], [1.0, 2.0])
        restored = PlanFile(window.plan.path.parent)
        self.assertEqual(restored.variables[-1]["path"], "dc/voltage")
        self.assertEqual(restored.axes[0]["values"], [1.0, 2.0])

    def test_the_enriched_simple_devices_show_their_editors(self):
        from PyQt5 import QtWidgets
        cells = self.window.config.canvas.cells
        self.assertIsInstance(cells["dc"].body.fields["mode"], QtWidgets.QComboBox)
        self.assertIsInstance(cells["dc"].body.fields["note"], QtWidgets.QPushButton)
        self.assertIsInstance(cells["dc"].body.fields["sequence"], QtWidgets.QPushButton)
        self.assertIsInstance(cells["do_sync"].body.fields["enabled"], QtWidgets.QCheckBox)
        self.assertIsInstance(cells["do_sync"].body.fields["indicator"], QtWidgets.QPushButton)
        self.assertIsInstance(cells["blue"].body.fields["trigger"], QtWidgets.QComboBox)

    def test_picking_a_simple_parameter_yields_its_path(self):
        window = self.window
        window.begin_pick()
        block = window.config.canvas.cells["dc"].body
        from PyQt5 import QtCore as Core, QtTest
        QtTest.QTest.mouseClick(block.fields["voltage"], Core.Qt.LeftButton)
        window.end_pick()
        self.assertEqual(window.plan.variables[-1]["path"], "dc/voltage")
        self.assertEqual(window.plan.variables[-1]["unit"], "V")

    def test_a_picked_scaled_parameter_records_the_stored_value(self):
        window = self.window
        from PyQt5 import QtCore as Core, QtTest
        block = window.config.canvas.cells["blue"].body
        self.assertEqual(block.fields["frequency"].text(), "80")
        self.assertEqual(block.unit_labels["frequency"].text(), "MHz")
        window.begin_pick()
        QtTest.QTest.mouseClick(block.fields["frequency"], Core.Qt.LeftButton)
        window.end_pick()
        slot = window.plan.variables[-1]
        self.assertEqual(slot["path"], "blue/frequency")
        self.assertEqual(slot["unit"], "Hz")
        self.assertEqual(slot["display_unit"], "MHz")
        self.assertAlmostEqual(float(slot["value"]), 80000000.0)

    def test_axis_values_are_written_in_the_stored_unit(self):
        window = self.window
        from PyQt5 import QtCore as Core, QtTest
        from ctrl.app import sequence
        block = window.config.canvas.cells["blue"].body
        window.begin_pick()
        QtTest.QTest.mouseClick(block.fields["frequency"], Core.Qt.LeftButton)
        window.end_pick()
        row = window.tasks.rows[0]
        self.assertEqual(row.unit_label.text(), "MHz")
        row.list_edit.setText("80, 85")
        QtTest.QTest.qWait(600)
        self.assertEqual(window.plan.axes[0]["values"], [80000000.0, 85000000.0])
        self.assertEqual(window.plan.axes[0]["unit"], "Hz")
        self.assertEqual(window.submission_spec()["plan"]["axes"][0]["values"],
                         [80000000.0, 85000000.0])
        point = sequence.document(window.snapshot.export_document(),
                                  {"blue/frequency": 85000000.0})
        self.assertEqual(point["devices"]["blue"]["parameters"]["frequency"]["target"], 85000000.0)

        row.set_mode("linear")
        row.start_edit.setText("80")
        row.step_edit.setText("2.5")
        row.count_edit.setText("3")
        QtTest.QTest.qWait(600)
        self.assertEqual(window.plan.axes[0]["values"], [80000000.0, 82500000.0, 85000000.0])
        self.assertEqual(window.plan.axes[0]["start"], 80000000.0)
        self.assertEqual(window.plan.axes[0]["step"], 2500000.0)

    def test_timing_header_popup_uses_bound_device(self):
        window = self.window
        for uid in ("daq", "dg", "ps"):
            canvas = window.timing_blocks[uid].editor.canvas
            line = canvas.plan().lines[0]
            self.assertIsNotNone(line.device)
            canvas._open_popup(line)
            self.assertIsNotNone(canvas._popup)
            self.assertIs(type(canvas._popup.block),
                         type(window.config.canvas.cells[line.device.id].body))
            canvas._close_popup()

    def test_timing_popup_block_uses_the_same_light_as_the_grid_block(self):
        window = self.window
        canvas = window.timing_blocks["dg"].editor.canvas
        line = canvas.plan().lines[0]
        canvas._open_popup(line)
        popup_block = canvas._popup.block
        uid = popup_block.device_id()
        key = next(iter(popup_block.fields))
        field = popup_block.fields[key]
        value = str(float(field.text() or 0) + 1)
        field.setText(value)
        field.textEdited.emit(value)
        self.assertIn("#fff3cf", field.styleSheet())
        grid = window.config.canvas.cells[uid].body
        self.assertIn("#fff3cf", grid.fields[key].styleSheet())
        field.returnPressed.emit()
        self.assertIn("#e7f5ee", field.styleSheet())
        self.assertIn("#e7f5ee", grid.fields[key].styleSheet())
        canvas._close_popup()

    def test_snapshot_status_is_written_or_failed_and_draft_lives_in_the_block(self):
        window = self.window
        snapshot = window.snapshot
        block = window.config.canvas.cells["dc"].body
        self.assertEqual(snapshot.status("dc", "voltage")[0], "neutral")
        self.assertEqual(snapshot.status("dc", "limit")[0], "neutral")
        self.assertEqual(block.dirty_keys(snapshot.devices["dc"]), ())
        block.fields["voltage"].setText("2.9")
        block.fields["voltage"].textEdited.emit("2.9")
        self.assertIn("voltage", block.dirty_keys(snapshot.devices["dc"]))
        self.assertEqual(snapshot.devices["dc"]["parameters"]["voltage"]["target"], "1.2")
        block.fields["voltage"].returnPressed.emit()
        self.assertEqual(block.dirty_keys(snapshot.devices["dc"]), ())
        self.assertEqual(float(snapshot.devices["dc"]["parameters"]["voltage"]["target"]), 2.9)
        self.assertEqual(snapshot.status("dc", "voltage")[0], "compiled")
        self.assertEqual(snapshot.status("dc", "limit")[0], "neutral")
        block.fields["voltage"].setText("3.1")
        block.fields["voltage"].textEdited.emit("3.1")
        self.assertEqual(snapshot.status("dc", "voltage")[0], "neutral")
        self.assertIn("#fff3cf", block.fields["voltage"].styleSheet())
        snapshot.mark_write_failed("dc", "disk full")
        self.assertEqual(snapshot.status("dc", "voltage")[0], "failed")

    def test_load_snapshot_rebuilds_awg_block_and_keeps_layout(self):
        document = json.loads((ROOT / "check/fixtures/current_snapshot.json").read_text(encoding="utf-8"))
        before = dict(self.window.config.canvas.place["awg"])
        self.window._import_current(document)
        awg = self.window.config.canvas.cells["awg"].body
        self.assertEqual(awg.session.task.meta["id"], "aom.tone")
        self.assertEqual(list(awg.fields), ["1~frequency_mhz", "1~amplitude_v"])
        self.assertEqual(self.window.config.canvas.place["awg"], before)
        self.assertEqual(self.window.snapshot.status("awg", "1~frequency_mhz")[0], "neutral")
        awg.fields["1~frequency_mhz"].setText("90")
        awg.fields["1~frequency_mhz"].textEdited.emit("90")
        self.assertIn("1~frequency_mhz", awg.dirty_keys(self.window.snapshot.devices["awg"]))
        self.assertIn("#fff3cf", awg.fields["1~frequency_mhz"].styleSheet())
        definition = self.window.snapshot.devices["awg"]["parameters"]["1"]["target"]["definition"]
        self.assertEqual(definition["parameters"]["frequency_mhz"], 80.0)

    def test_deleting_a_waveform_task_is_written_and_the_block_updates(self):
        window = self.window
        awg = window.config.canvas.cells["awg"].body
        self.assertIn("1", awg._definitions)
        awg._delete_channels(["1"])
        self.assertNotIn("1", window.snapshot.devices["awg"]["parameters"])
        self.assertEqual(awg._empty_channels(), ["1", "2", "3", "4"])
        window._import_current(json.loads(window.snapshot.path.read_text(encoding="utf-8")))
        awg = window.config.canvas.cells["awg"].body
        self.assertEqual(awg._empty_channels(), ["1", "2", "3", "4"])

    def test_file_submission_and_management_edits_keep_the_grid_and_experiment_in_sync(self):
        window = self.window
        cell = window.config.canvas.cells["dc"]
        window.config.canvas.resize_cell("dc", 2, 1)
        layout = dict(window.config.canvas.place["dc"])

        window.registry.edit("dc", "管理页名称", "直流源")
        self.until(lambda: window.config.canvas.cells["dc"].title.text() == "管理页名称")
        document = json.loads(self.registry.read_text(encoding="utf-8"))
        dc = next(device for device in document["devices"] if device["id"] == "dc")
        self.assertEqual(dc["label"], "管理页名称")
        dc["label"] = "文件名称"
        self.registry.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.manager.snapshot("dc")["spec"]["label"], "管理页名称")
        preview = self.client.call("registry_preview")
        window.device_state.command("registry_apply_file", {"reason": "核对文件", "expected_digest": preview["file_digest"]})
        self.until(lambda: window.config.canvas.cells["dc"].title.text() == "文件名称")
        self.assertEqual(window.config.canvas.place["dc"], layout)
        self.assertFalse(hasattr(window.config.canvas.cells["dc"], "include"))


if __name__ == "__main__":
    unittest.main()
