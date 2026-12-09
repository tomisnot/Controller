"""Exercise the real console, registry publication and formal run store together."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtTest, QtWidgets

from ctrl.app.shell import ConsoleWindow
from ctrl.device_manager import DeviceClient, DeviceManager
from ctrl.device_manager.service import DeviceService
from ctrl.device_manager.sim import virtual_driver_loader
from ctrl.run_snapshot import RunSnapshots

ROOT = Path(__file__).resolve().parents[1]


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
        self.window = ConsoleWindow(root / "gui", client=self.client,
                                    initial_path=ROOT / "data/initial_config.json",
                                    initial_snapshot=ROOT / "data/initial_snapshot.json")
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
        self.assertEqual(window.snapshot.view("vsg"), "full")
        awg.mode_button.click()
        self.assertEqual(window.snapshot.view("awg"), "full")
        awg.editor.load_task_file(ROOT / "data/waveform_tasks/aom_tone.py")
        self.assertEqual(awg.session.task.meta["id"], "aom.tone")
        awg.editor.generate_preview()
        self.until(lambda: awg.session.process is None)
        awg.editor.adopt_current()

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
        wave = stored["devices"]["awg"]["parameters"]["Y"]["target"]
        self.assertNotIn("sample_rate_hz", wave)
        self.assertNotIn("count", wave)
        self.assertEqual(stored["devices"]["awg"]["parameters"]["rate"]["target"], "640")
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
        self.assertEqual(window.picked_slots[-1]["path"], "dc/mode")
        self.assertEqual(window.picked_slots[-1]["type"], "string")
        window.tasks.pick_button.click()
        self.assertFalse(window._picking)
        self.assertFalse(window.config._glow.isVisible())

    def test_a_waveform_task_parameter_is_selectable(self):
        window = self.window
        awg = window.config.canvas.cells["awg"].body
        self.assertEqual(awg.mode, "compact")
        self.assertIn("frequency_mhz", awg.fields)
        window.begin_pick()
        from PyQt5 import QtCore as Core, QtTest
        QtTest.QTest.mouseClick(awg.fields["frequency_mhz"], Core.Qt.LeftButton)
        window.end_pick()
        slot = window.picked_slots[-1]
        self.assertEqual(slot["path"], "awg/waveform[Y].frequency_mhz")
        self.assertEqual(slot["kind"], "waveform.task_param")
        self.assertTrue(slot["freezable"])
        self.assertEqual(len(window.tasks.rows), 1)
        self.assertEqual(window.tasks.rows[0].path, "awg/waveform[Y].frequency_mhz")
        self.assertIsNotNone(getattr(awg.fields["frequency_mhz"], "_pick_glow", None))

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
        awg.editor.load_task_file(ROOT / "data/waveform_tasks/aom_tone.py")
        self.assertEqual(awg.session.task.meta["id"], "aom.tone")
        awg.editor.generate_preview()
        self.until(lambda: awg.session.process is None)
        awg.editor.adopt_current()
        window.begin_pick()
        QtTest.QTest.mouseClick(awg.fields["frequency_mhz"], Core.Qt.LeftButton)
        window.end_pick()
        row = window.tasks.rows[0]
        row.list_edit.setText("80, 85")
        QtTest.QTest.qWait(1500)
        axis = window.snapshot.plan["axes"][0]
        self.assertEqual(axis["values"], [80.0, 85.0])
        spec = window.submission_spec()
        self.assertEqual(spec["plan"]["axes"][0],
                         {"path": "awg/waveform[Y].frequency_mhz", "values": [80.0, 85.0]})

        window.runs._run(submit=True)
        self.until(lambda: window.runs.state.text().startswith("编排 1/"))
        self.assertAlmostEqual(float(awg.fields["frequency_mhz"].text()), 80.0)
        self.until(lambda: not window.runs._busy)
        folders = list((window.snapshot.path.parent / "sequences").iterdir())
        self.assertEqual(len(folders), 1)
        first = json.loads((folders[0] / "point-0001.json").read_text(encoding="utf-8"))
        target = first["devices"]["awg"]["parameters"]["Y"]["target"]
        self.assertAlmostEqual(float(target["definition"]["parameters"]["frequency_mhz"]), 80.0)
        self.assertNotIn("resolved", target["definition"])
        self.assertAlmostEqual(
            float(first["devices"]["awg"]["parameters"]["rate"]["target"]), 640.0)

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
        self.assertEqual(window.snapshot.plan["axes"][0]["values"], [1.0, 2.0, 3.0])
        self.assertEqual(window.snapshot.plan["axes"][0]["mode"], "list")
        submitted = window.submission_spec()["plan"]["axes"][0]
        self.assertEqual(set(submitted), {"path", "values"})
        self.assertEqual(submitted["values"], [1.0, 2.0, 3.0])
        self.assertEqual(window.tasks.summary.text(), "1 个轴 · 3 点")

        row.set_mode("linear")
        row.start_edit.setText("1")
        row.step_edit.setText("0.5")
        row.count_edit.setText("3")
        QtTest.QTest.qWait(500)
        self.assertEqual(window.snapshot.plan["axes"][0]["values"], [1.0, 1.5, 2.0])
        self.assertEqual(window.snapshot.plan["axes"][0]["mode"], "linear")
        self.assertEqual(window.submission_spec()["plan"]["axes"][0]["values"], [1.0, 1.5, 2.0])
        before = window.snapshot.devices["dc"]["parameters"]["voltage"]["target"]
        window.runs._run(submit=True)
        self.until(lambda: window.runs.state.text().startswith("编排 1/"))
        self.assertAlmostEqual(float(block.fields["voltage"].text()), 1.0)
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
        self.assertEqual(window.snapshot.devices["dc"]["parameters"]["voltage"]["target"], before)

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
        self.assertEqual(window.picked_slots[-1]["path"], "dc/voltage")
        self.assertEqual(window.picked_slots[-1]["unit"], "V")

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

    def test_reconcile_fills_seed_devices_and_uses_snapshot_meta(self):
        from ctrl.app.current_snapshot import CurrentSnapshot
        with tempfile.TemporaryDirectory() as directory:
            snapshot = CurrentSnapshot(directory, initial_snapshot=ROOT / "data/initial_snapshot.json")
            snapshot.devices.pop("awg")
            notes = snapshot.reconcile(self.window.definitions)
            self.assertIn("awg", snapshot.devices)
            self.assertTrue(any("补入基准设备" in item for item in notes))
            snapshot.environment["machine"] = "lab-pc"
            spec = snapshot.spec(self.window.definitions)
            self.assertEqual(spec["environment"]["machine"], "lab-pc")
            self.assertEqual(spec["stop"], snapshot.stop)
            self.assertEqual(spec["expect"], snapshot.expect)

    def test_snapshot_owns_parameter_status(self):
        snapshot = self.window.snapshot
        states = []
        snapshot.statusChanged.connect(lambda *args: states.append(args))
        self.assertEqual(snapshot.status("awg", "amplitude")[0], "compiled")
        snapshot.begin_edit("awg", "amplitude")
        self.assertEqual(snapshot.status("awg", "amplitude")[0], "dirty")
        snapshot.parameter("awg", "amplitude", 0.9)
        self.assertEqual(snapshot.status("awg", "amplitude")[0], "dirty")
        snapshot.mark_all_compiled({"devices": snapshot.devices}, "sha256:test")
        self.assertEqual(snapshot.status("awg", "amplitude")[0], "compiled")
        self.assertTrue(states)

    def test_snapshot_seeds_from_base(self):
        from ctrl.app.current_snapshot import CurrentSnapshot
        with tempfile.TemporaryDirectory() as directory:
            snapshot = CurrentSnapshot(directory, initial_snapshot=ROOT / "data/initial_snapshot.json")
            self.assertEqual(snapshot.devices["awg"]["parameters"]["Y"]["target"]["definition"]["task"]["id"],
                             "aom.tone")
            self.assertEqual(snapshot.view("awg"), "compact")

    def test_load_snapshot_rebuilds_awg_block_and_keeps_layout(self):
        document = json.loads((ROOT / "data/initial_snapshot.json").read_text(encoding="utf-8"))
        before = dict(self.window.config.canvas.place["awg"])
        self.window._import_current(document)
        awg = self.window.config.canvas.cells["awg"].body
        self.assertEqual(awg.session.task.meta["id"], "aom.tone")
        self.assertEqual(list(awg.fields), ["frequency_mhz", "amplitude_v"])
        self.assertEqual(self.window.config.canvas.place["awg"], before)
        self.assertEqual(self.window.snapshot.status("awg", "Y~frequency_mhz")[0], "compiled")
        awg.fields["frequency_mhz"].setText("90")
        awg.fields["frequency_mhz"].textEdited.emit("90")
        self.assertEqual(self.window.snapshot.status("awg", "Y~frequency_mhz")[0], "dirty")
        self.assertIn("#fff3cf", awg.fields["frequency_mhz"].styleSheet())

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
