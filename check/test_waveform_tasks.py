"""Task protocol, real worker, small widget, workbench and registry integration."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

import numpy as np
from PyQt5 import QtCore, QtTest, QtWidgets as W
from ctrl.waveform_editor import limits
from ctrl.waveform_editor.model import generate
from ctrl.waveform_editor.tasks import TaskDefinition, generate_task, validate_instance
from ctrl.waveform_editor.task_session import TaskSession
from ctrl.waveform_editor.task_dialog import TaskDialog

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/waveform_tasks"


def task(name="aom_tone"):
    return TaskDefinition.from_file(EXAMPLES / (name + ".py"))


class TaskTests(unittest.TestCase):
    def test_metadata_is_static_and_schema_errors(self):
        source = task().source + "\nraise RuntimeError('must not execute on load')\n"
        loaded = TaskDefinition(source)
        self.assertEqual(loaded.meta["id"], "example.aom_tone")
        with self.assertRaises(RuntimeError):
            generate_task(loaded.instance(), "AWG")
        for source in ("TASK = dict()", task().source.replace('"type": "number"', '"type": "magic"'),
                       task().source.replace('"default": 80.0', '"default": 999.0')):
            with self.assertRaises(ValueError):
                TaskDefinition(source)

    def test_examples_generation_and_hidden_formula(self):
        definition, result = generate_task(task().instance(), "AWG")
        self.assertEqual(len(result.time_s), 2048)
        self.assertAlmostEqual(result.sample_rate_hz, 640e6)
        np.testing.assert_allclose(result.channels["Y"], .35 * np.cos(2*np.pi*80e6*result.time_s), atol=1e-10)
        gaussian = task("corrected_gaussian")
        self.assertEqual(set(gaussian.defaults()), {"peak_v", "sigma_us"})
        _, result = generate_task(gaussian.instance(), "AWG")
        u = (result.time_s-result.duration_s/2)/2e-6
        expected = np.exp(-.5*u*u)*(1+.08*u*u-.002*u**4)
        expected *= .6/np.max(np.abs(expected))
        np.testing.assert_allclose(result.channels["Y"], expected)

    def test_parameter_profile_and_snapshot_validation(self):
        item = task()
        for values in ({"frequency_mhz": float("nan"), "amplitude_v": .2},
                       {"frequency_mhz": True, "amplitude_v": .2}, {},
                       {"frequency_mhz": 80, "amplitude_v": 2}):
            with self.assertRaises(ValueError):
                item.instance(values)
        with mock.patch.object(limits, "MAX_SAMPLE_RATE", 100e6):
            with self.assertRaises(ValueError):
                generate_task(item.instance(), "AWG")
        with mock.patch.object(limits, "AMPLITUDE_LIMIT", .1):
            with self.assertRaises(ValueError):
                generate_task(item.instance(), "AWG")
        with self.assertRaises(ValueError):
            validate_instance(item.instance(), "VSG")
        snapshot = item.instance()
        snapshot["task"]["sha256"] = "0"*64
        with self.assertRaises(ValueError):
            validate_instance(snapshot, "AWG")

    def test_scanning_a_task_parameter_writes_every_channel_of_the_task(self):
        from ctrl.waveform_editor import values
        item = task()
        group = item.group_id(("1", "2"))
        devices = {"awg": {"parameters": {
            channel: {"target": {"definition": item.slice(channel, {"frequency_mhz": 80.0,
                                                                    "amplitude_v": 0.2}, group)}}
            for channel in ("1", "2")
        }}}
        values.apply(devices, "awg/waveform[1].frequency_mhz", 85.0)
        for channel in ("1", "2"):
            definition = devices["awg"]["parameters"][channel]["target"]["definition"]
            self.assertEqual(definition["parameters"]["frequency_mhz"], 85.0)
            self.assertNotIn("resolved", definition)

    def test_old_snapshot_replays_after_source_revision(self):
        original = task("corrected_gaussian")
        snapshot = json.loads(json.dumps(original.instance()))
        changed = TaskDefinition(original.source.replace("c2=0.08", "c2=0.3"))
        first = generate(snapshot, "AWG")
        second = generate(changed.instance(), "AWG")
        self.assertFalse(np.allclose(first.channels["Y"], second.channels["Y"]))
        np.testing.assert_array_equal(first.channels["Y"], generate(snapshot, "AWG").channels["Y"])


class TaskGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        base = ROOT / "data/runtime"
        base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=base)
        self.sessions, self.widgets = [], []

    def tearDown(self):
        for widget in self.widgets:
            widget.shutdown()
            widget.close()
        for session in self.sessions:
            session.shutdown()
        self.app.processEvents()
        self.temp.cleanup()

    def session(self, source=None):
        session = TaskSession()
        self.sessions.append(session)
        session.set_source(source or task().source)
        return session

    def wait(self, predicate):
        deadline = time.monotonic()+12
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(.01)
        self.fail("后台任务未在期限内完成")

    def generate(self, session):
        session.generate()
        self.wait(lambda: session.process is None)
        self.assertFalse(session.error, session.error)
        return session.current_result()

    def test_worker_stale_cancel_timeout_and_failure(self):
        session = self.session()
        session.generate()
        session.set_parameters(dict(frequency_mhz=81., amplitude_v=.4))
        self.wait(lambda: session.process is None)
        with self.assertRaises(ValueError):
            session.current_result()
        self.generate(session)
        self.assertAlmostEqual(session.current_result().sample_rate_hz, 648e6)
        session.set_source(task().source + "\nraise ValueError('broken generator')\n")
        session.generate()
        self.wait(lambda: session.process is None)
        self.assertIn("broken generator", session.error)
        session.set_source(task().source + "\nwhile True: pass\n")
        session.timeout.setInterval(120)
        session.generate()
        self.wait(lambda: session.process is None)
        self.assertIn("超时", session.error)
        with self.assertRaises(ValueError):
            session.current_result()
        session.set_source(task().source)
        session.generate()
        session.cancel("已取消")
        self.assertIsNone(session.process)

    def test_task_dialog_confirms_one_task(self):
        session = self.session()
        dialog = TaskDialog("AWG", ["1"], {"1": session}, {"1": "#2f6fd0"})
        self.widgets.append(dialog)
        self.assertEqual(set(dialog.fields), {"frequency_mhz", "amplitude_v"})
        adopted = []
        dialog.adopted.connect(adopted.append)
        edit = dialog.fields["frequency_mhz"]
        edit.setText("82")
        dialog._edited()
        self.assertEqual(session.parameters["frequency_mhz"], 82)
        dialog.confirm()
        self.assertIn("source", adopted[0]["1"]["task"])
        self.assertNotIn("resolved", adopted[0]["1"])
        self.assertEqual(adopted[0]["1"]["parameters"]["frequency_mhz"], 82)
        dialog.shutdown()
        self.generate(session)  # borrowing the session does not kill it

    def test_invalid_input_blocks_confirmation(self):
        session = self.session()
        dialog = TaskDialog("AWG", ["1"], {"1": session}, {})
        self.widgets.append(dialog)
        edit = dialog.fields["frequency_mhz"]
        edit.selectAll()
        QtTest.QTest.keyClicks(edit, "invalid")
        self.assertFalse(dialog.confirm_button.isEnabled())
        edit.setText("82")
        dialog._edited()
        self.assertTrue(dialog.confirm_button.isEnabled())

    def test_task_dialog_shows_one_parameter_set_for_all_channels(self):
        source = '''TASK = {"schema_version":1,"id":"test.pair","version":"1","name":"Pair","kind":"AWG",
"channels":[{"key":"I"},{"key":"Q"}],
"parameters":[{"key":"amp","label":"幅度","type":"number","default":1.0}]}
def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset
    return preset("AWG")
'''
        first, second = TaskSession(channel="1"), TaskSession(channel="2")
        self.sessions.extend([first, second])
        first.set_source(source)
        second.set_source(source)
        dialog = TaskDialog("AWG", ["1", "2"], {"1": first, "2": second}, {})
        self.widgets.append(dialog)
        self.assertEqual(set(dialog.fields), {"amp"})
        self.assertEqual(dialog.fields["amp"].text(), "1.0")
        self.assertEqual(first.parameters["amp"], 1.0)
        dialog.fields["amp"].setText("2.5")
        dialog._edited()
        self.assertEqual(second.parameters["amp"], 2.5)
        self.assertEqual(first.parameters["amp"], 2.5)

    def test_task_dialog_form_types_and_invalid_source_keeps_definition(self):
        source = '''TASK = {"schema_version":1,"id":"test.types","version":"1","name":"Types","kind":"AWG",
"parameters":[{"key":"n","label":"次数","type":"integer","default":2,"minimum":1},
{"key":"on","label":"启用","type":"boolean","default":True},
{"key":"choice","label":"选择","type":"enum","default":"a","choices":["a","b"]}]}
def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset
    return preset("AWG")
'''
        session = self.session(source)
        dialog = TaskDialog("AWG", ["1"], {"1": session}, {})
        self.widgets.append(dialog)
        self.assertIsInstance(dialog.fields["on"], W.QCheckBox)
        self.assertIsInstance(dialog.fields["choice"], W.QComboBox)
        dialog.fields["on"].setChecked(False)
        dialog.fields["choice"].setCurrentText("b")
        self.assertEqual(session.parameters, dict(n=2, on=False, choice="b"))
        before = session.definition()
        with self.assertRaises(ValueError):
            session.set_source("invalid code !")
        self.assertEqual(session.definition(), before)

    def test_task_dialog_cancel_restores_parameters(self):
        session = self.session()
        dialog = TaskDialog("AWG", ["1"], {"1": session}, {})
        self.widgets.append(dialog)
        dialog.fields["frequency_mhz"].setText("90")
        dialog._edited()
        self.assertEqual(session.parameters["frequency_mhz"], 90)
        dialog.reject()
        self.assertEqual(session.parameters["frequency_mhz"], 80.0)

    def test_loading_a_four_channel_task_expands_the_dialog_to_free_channels(self):
        from ctrl.device_blocks import block_for
        spec = {"id": "awg_four", "label": "AWG", "kind": "complex",
                "frontend": "ctrl/waveform_editor/block.py",
                "driver": "ctrl/device_manager/sim_awg_4ch.py"}
        block = block_for(spec, None, None)
        source = TaskDefinition.from_file(ROOT / "data/waveform_tasks/four_tone.py").source
        dialog = TaskDialog("AWG", ["1"], {"1": block.session_for("1")}, {}, host=block)
        self.widgets.append(dialog)
        self.widgets.append(block)
        dialog._set_source(source)
        self.assertEqual(dialog.channels, ["1", "2", "3", "4"])
        self.assertEqual(set(dialog.fields), {"frequency_mhz", "amplitude_v", "phase_step_deg"})
        adopted = []
        dialog.adopted.connect(adopted.append)
        dialog.confirm()
        self.assertEqual(set(adopted[0]), {"1", "2", "3", "4"})

    def test_a_task_needing_more_channels_than_the_device_has_is_refused(self):
        from ctrl.device_blocks import block_for
        spec = {"id": "awg_two", "label": "AWG", "kind": "complex",
                "frontend": "ctrl/waveform_editor/block.py",
                "driver": "ctrl/device_manager/sim_awg_2ch.py"}
        block = block_for(spec, None, None)
        source = TaskDefinition.from_file(ROOT / "data/waveform_tasks/four_tone.py").source
        dialog = TaskDialog("AWG", ["1"], {"1": block.session_for("1")}, {}, host=block)
        self.widgets.append(dialog)
        self.widgets.append(block)
        with self.assertRaises(ValueError):
            dialog._set_source(source)
        self.assertEqual(dialog.channels, ["1"])

    def test_the_workbench_keeps_three_general_pages(self):
        from ctrl.waveform_editor.workbench import WaveformWorkbench
        editor = WaveformWorkbench()
        self.widgets.append(editor)
        self.assertEqual(editor.tabs.count(), 3)

    def test_the_full_view_expands_the_task_into_the_general_editor(self):
        from ctrl.device_blocks import block_for
        spec = {"id": "awg_demo", "label": "AWG", "kind": "complex",
                "frontend": "ctrl/waveform_editor/block.py",
                "driver": "ctrl/device_manager/sim_awg_2ch.py"}
        block = block_for(spec, None, None)
        self.widgets.append(block)
        block.assign_task(["1"], task("corrected_gaussian").source)
        session = block.session
        self.generate(session)
        block.adopt_task(["1"])
        self.assertIn("1", block._definitions)
        block.set_view("full")
        self.assertEqual(block.editor.tabs.count(), 4)
        definition = block.editor.get_definition()
        self.assertEqual(definition["schema_version"], 2)
        np.testing.assert_array_equal(
            generate(definition, "AWG").channels["Y"], session.current_result().channels["Y"])



if __name__ == "__main__":
    unittest.main()

