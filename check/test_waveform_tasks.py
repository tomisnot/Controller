"""Task protocol, real worker, small widget, workbench and registry integration."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest

import numpy as np
from PyQt5 import QtCore, QtTest, QtWidgets as W
from ctrl.waveform_editor.model import DeviceProfile, generate
from ctrl.waveform_editor.tasks import TaskDefinition, generate_task, validate_instance
from ctrl.waveform_editor.task_session import TaskSession
from ctrl.waveform_editor.task_bindings import RegistryTaskBindings
from ctrl.waveform_editor.specialized import SpecializedWaveformEditor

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
            generate_task(loaded.instance(), DeviceProfile())
        for source in ("TASK = dict()", task().source.replace('"type": "number"', '"type": "magic"'),
                       task().source.replace('"default": 80.0', '"default": 999.0')):
            with self.assertRaises(ValueError):
                TaskDefinition(source)

    def test_examples_generation_and_hidden_formula(self):
        definition, result = generate_task(task().instance(), DeviceProfile())
        self.assertEqual(len(result.time_s), 2048)
        self.assertAlmostEqual(result.sample_rate_hz, 640e6)
        np.testing.assert_allclose(result.channels["Y"], .35 * np.cos(2*np.pi*80e6*result.time_s), atol=1e-10)
        gaussian = task("corrected_gaussian")
        self.assertEqual(set(gaussian.defaults()), {"peak_v", "sigma_us"})
        _, result = generate_task(gaussian.instance(), DeviceProfile())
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
        with self.assertRaises(ValueError):
            generate_task(item.instance(), DeviceProfile(max_sample_rate=100e6))
        with self.assertRaises(ValueError):
            generate_task(item.instance(), DeviceProfile(amplitude_limit=.1))
        with self.assertRaises(ValueError):
            validate_instance(item.instance(), DeviceProfile(kind="VSG"))
        snapshot = item.instance()
        snapshot["task"]["sha256"] = "0"*64
        with self.assertRaises(ValueError):
            validate_instance(snapshot, DeviceProfile())

    def test_old_snapshot_replays_after_source_revision(self):
        original = task("corrected_gaussian")
        snapshot = json.loads(json.dumps(original.instance()))
        changed = TaskDefinition(original.source.replace("c2=0.08", "c2=0.3"))
        first = generate(snapshot, DeviceProfile())
        second = generate(changed.instance(), DeviceProfile())
        self.assertFalse(np.allclose(first.channels["Y"], second.channels["Y"]))
        np.testing.assert_array_equal(first.channels["Y"], generate(snapshot, DeviceProfile()).channels["Y"])


class TaskGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        base = ROOT / "data/device_panel_demo"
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

    def test_compact_fields_invalid_input_and_external_session(self):
        session = self.session()
        widget = SpecializedWaveformEditor(session=session)
        self.widgets.append(widget)
        widget.show()
        self.assertEqual(set(widget.fields), {"frequency_mhz", "amplitude_v"})
        self.generate(session)
        adopted = []
        widget.adopted.connect(adopted.append)
        widget.adopt_current()
        self.assertIn("source", adopted[0]["definition"]["task"])
        self.assertIn("resolved", adopted[0]["definition"])
        edit = widget.fields["frequency_mhz"]
        edit.selectAll()
        QtTest.QTest.keyClicks(edit, "invalid")
        self.assertFalse(widget.adopt_button.isEnabled())
        with self.assertRaises(ValueError):
            widget.get_definition()
        edit.setText("82")
        widget._parameters_edited()
        self.assertEqual(session.parameters["frequency_mhz"], 82)
        widget.shutdown()
        self.generate(session)  # removing a borrowed view does not kill its session

    def test_form_boolean_enum_integer_and_invalid_source_keeps_definition(self):
        source = '''TASK = {"schema_version":1,"id":"test.types","version":"1","name":"Types","kind":"AWG",
"parameters":[{"key":"n","label":"次数","type":"integer","default":2,"minimum":1},
{"key":"on","label":"启用","type":"boolean","default":True},
{"key":"choice","label":"选择","type":"enum","default":"a","choices":["a","b"]}]}
def build(parameters, profile):
    from ctrl.waveform_editor.recipe import preset
    return preset("AWG")
'''
        session = self.session(source)
        widget = SpecializedWaveformEditor(session=session)
        self.widgets.append(widget)
        self.assertIsInstance(widget.fields["on"], W.QCheckBox)
        self.assertIsInstance(widget.fields["choice"], W.QComboBox)
        widget.fields["on"].setChecked(False)
        widget.fields["choice"].setCurrentText("b")
        self.assertEqual(session.parameters, dict(n=2, on=False, choice="b"))
        before = session.definition()
        with self.assertRaises(ValueError):
            session.set_source("invalid code !")
        self.assertEqual(session.definition(), before)

    def test_registry_pin_reload_conflict_and_other_devices_unchanged(self):
        from ctrl.device_panel.registry import RegistryDocument
        from ctrl.device_panel.demo_backend import seed_registry
        path = Path(self.temp.name)/"registry.json"
        registry = RegistryDocument(path, initial=seed_registry())
        bindings = RegistryTaskBindings(registry)
        session = self.session()
        widget = SpecializedWaveformEditor(session=session, bindings=bindings, device_id="awg", slot="CH1")
        self.widgets.append(widget)
        with self.assertRaises(ValueError):
            widget.bind_current()
        self.generate(session)
        ref = widget.bind_current()
        self.assertNotIn("waveform_tasks", registry.device("vsg"))
        reopened = RegistryTaskBindings(RegistryDocument(path))
        self.assertEqual(reopened.load("awg", "CH1").sha256, session.task.sha256)
        original = deepcopy(registry.data)
        changed = TaskDefinition(task().source.replace('"version": "1"', '"version": "2"'))
        bindings.bind("awg", "CH2", changed)
        self.assertEqual(bindings.load("awg", "CH1").sha256, ref["sha256"])
        self.assertNotEqual(bindings.load("awg", "CH2").sha256, ref["sha256"])
        path.write_text(json.dumps(original), encoding="utf-8")
        with self.assertRaises(ValueError):
            bindings.bind("awg", "CH1", changed)
        registry.reload()
        source_path = path.parent/ref["source_file"]
        source_path.write_text("# altered", encoding="utf-8")
        with self.assertRaises(ValueError):
            bindings.load("awg", "CH1")

    def test_workbench_fourth_mode_and_roundtrip_to_free(self):
        from ctrl.waveform_editor.workbench import WaveformWorkbench
        editor = WaveformWorkbench()
        self.widgets.append(editor)
        self.assertEqual(editor.tabs.count(), 4)
        free = editor.get_definition()
        editor.load_task_file(EXAMPLES/"corrected_gaussian.py")
        self.assertEqual(editor.tabs.currentIndex(), 3)
        self.assertTrue(editor.preview_panel.isHidden())
        self.assertEqual(editor.get_definition()["schema_version"], 3)
        self.generate(editor.specialized.session)
        specialized = editor.get_definition()
        output = editor.current_result().channels["Y"].copy()
        editor.specialized.expand_to_free()
        self.assertEqual(editor.tabs.currentIndex(), 2)
        np.testing.assert_array_equal(generate(editor.get_definition(), editor.profile).channels["Y"], output)
        editor.code.setPlainText("samples = np.zeros(len(t))")
        editor._edited()
        editor.tabs.setCurrentIndex(3)
        self.assertEqual(editor.get_definition(), specialized)
        editor.set_definition(free)
        self.assertNotEqual(editor.tabs.currentIndex(), 3)
        editor.set_definition(json.loads(json.dumps(specialized)))
        self.assertEqual(editor.tabs.currentIndex(), 3)
        with self.assertRaises(ValueError):
            editor.current_result()


if __name__ == "__main__":
    unittest.main()
