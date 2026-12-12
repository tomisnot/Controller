"""A device declares its block; the host only resolves and inserts it."""
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, ParamBlock, UnavailableBlock, block_for


def complex_spec(kind="awg"):
    return {"id": "awg_1", "label": "Raman AWG", "kind": "complex",
            "frontend": f"ctrl/frontends/waveform_{kind}.py"}


class EntryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def test_the_device_block_wins(self):
        from ctrl.frontends.waveform import WaveformBlock
        block = block_for(complex_spec(), None, None)
        self.assertIsInstance(block, WaveformBlock)
        self.assertEqual(block.kind, "AWG")
        block.shutdown()
        block.deleteLater()

    def test_a_complex_device_without_a_declared_block_is_a_placeholder(self):
        block = block_for({"id": "box", "label": "Box", "kind": "complex", "settings": {}}, None, None)
        self.assertIsInstance(block, ComplexBlock)
        block.deleteLater()

    def test_a_complex_device_with_parameters_is_not_silently_a_parameter_block(self):
        spec = {"id": "box", "label": "Box", "kind": "complex", "settings": {},
                "parameters": {"gain": {"label": "增益"}}}
        block = block_for(spec, None, None)
        self.assertIsInstance(block, ComplexBlock)
        self.assertNotIsInstance(block, ParamBlock)

    def test_a_broken_frontend_module_is_reported_by_the_placeholder(self):
        spec = {"id": "box", "label": "Box", "kind": "complex",
                "frontend": "ctrl/nope.py", "settings": {}}
        block = block_for(spec, None, None)
        self.assertIsInstance(block, UnavailableBlock)
        self.assertIn("不存在", block.findChild(QtWidgets.QLabel).text())
        block.deleteLater()

    def test_a_declared_module_wins_over_the_kind_default(self):
        spec = {"id": "custom", "label": "Custom", "kind": "simple",
                "parameters": {"x": {"label": "x"}},
                "frontend": "ctrl/frontends/waveform_awg.py"}
        block = block_for(spec, None, None)
        self.assertEqual(type(block).__name__, "WaveformBlock")
        block.shutdown()
        block.deleteLater()

    def test_an_slm_panel_commit_asks_the_host_to_write_the_snapshot(self):
        from types import SimpleNamespace
        from ctrl.frontends.slm import SlmBlock
        block = SlmBlock({"id": "slm", "label": "SLM", "kind": "complex"})
        block.host = SimpleNamespace(
            registry=SimpleNamespace(submit_changes=lambda *args, **kwargs: {"values": {}}))
        commits = []
        block.commitRequested.connect(commits.append)
        block._watch_commits()
        block.host.registry.submit_changes({"主控页.Tiny.gain": 1.5}, True, "user")
        self.assertEqual(commits, ["slm"])
        block.deleteLater()

    def test_slm_lights_compare_widget_values_with_the_snapshot(self):
        from types import SimpleNamespace
        from ctrl.frontends.slm import SlmBlock
        field = QtWidgets.QLineEdit("1.5")
        binding = SimpleNamespace(spec=SimpleNamespace(type=float, unit="V"),
                                  read=lambda: field.text(),
                                  stage_write=lambda value: None, widget=field)

        painted = []

        class Registry:
            _bindings = {"g.S.gain": binding}
            _committed = {"g.S.gain": 1.0}

            def wired(self):
                return ["g.S.gain"]

            def committed(self):
                return dict(self._committed)

            @staticmethod
            def _values_differ(old, new):
                try:
                    return float(old) != float(new)
                except (TypeError, ValueError):
                    return old != new

            @staticmethod
            def _coerce(spec, value):
                return float(value)

            def paint(self, name, state, text=""):
                painted.append((name, state, text))

        block = SlmBlock({"id": "slm", "label": "SLM", "kind": "complex"})
        block.host = SimpleNamespace(registry=Registry())
        self.assertEqual(block.status_keys(), ("g.S.gain",))
        self.assertEqual(block.dirty_keys({"params": {"g.S.gain": 1.0}}), ("g.S.gain",))
        self.assertEqual(block.dirty_keys({"params": {"g.S.gain": 1.5}}), ())
        block.set_status("slm", "g.S.gain", "dirty", "有未提交修改")
        block.set_status("slm", "g.S.gain", "compiled", "已写入快照")
        self.assertEqual(painted, [("g.S.gain", "dirty", "有未提交修改"),
                                   ("g.S.gain", "compiled", "已写入快照")])
        self.assertEqual(block.snapshot_fragment({})["params"], {"g.S.gain": 1.5})
        self.assertNotIn("link", block.snapshot_fragment({}))
        block.deleteLater()

    def test_slm_link_config_is_a_file_outside_the_snapshot(self):
        from ctrl.frontends import slm_link
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "link.json"
            slm_link.write_link("10.0.0.7", 1234, path)
            self.assertEqual(slm_link.read_link(path), {"host": "10.0.0.7", "port": 1234})
            path.write_text("{", encoding="utf-8")
            self.assertEqual(slm_link.read_link(path),
                             {"host": slm_link.DEFAULT_HOST, "port": slm_link.DEFAULT_PORT})
            with self.assertRaises(ValueError):
                slm_link.write_link("", 7600, path)

    def test_slm_pick_slot_speaks_the_console_type_vocabulary(self):
        from types import SimpleNamespace
        from ctrl.frontends.slm import SlmBlock
        gain = QtWidgets.QLineEdit("1.5")
        mode = QtWidgets.QLineEdit("single")
        writable = SimpleNamespace(type=float, type_name="number", unit="V", desc="增益", writable=True)
        readonly = SimpleNamespace(type=str, type_name="string", unit="", desc="模式", writable=False)

        class Registry:
            _bindings = {
                "g.S.gain": SimpleNamespace(spec=writable, read=lambda: gain.text(),
                                            stage_write=lambda value: None, widget=gain),
                "g.S.mode": SimpleNamespace(spec=readonly, read=lambda: mode.text(),
                                            stage_write=lambda value: None, widget=mode),
            }
            _committed = {"g.S.gain": 1.0, "g.S.mode": "single"}

            @staticmethod
            def _coerce(spec, value):
                return float(value) if spec.type is float else str(value)

        block = SlmBlock({"id": "slm", "label": "SLM", "kind": "complex"})
        block.host = SimpleNamespace(registry=Registry())
        self.assertEqual(tuple(block.pick_fields()), ("g.S.gain",))   # read-only is not offered
        slot = block.pick_slot("g.S.gain")
        self.assertEqual(slot["path"], "slm/params/g.S.gain")
        self.assertEqual(slot["type"], "number")
        self.assertEqual(slot["value"], 1.5)
        self.assertEqual(slot["unit"], "V")
        self.assertEqual(slot["label"], "增益")
        block.deleteLater()

    def test_slm_addresses_apply_to_params_and_reject_unknown_names(self):
        from ctrl.frontends import slm_values
        from ctrl.protocol import check
        definitions = {"slm": {"values": "ctrl/frontends/slm_values.py"}}
        devices = {"slm": {"params": {"g.S.gain": 1.0}}}
        slm_values.apply(devices, "slm/params/g.S.gain", 2.0)
        self.assertEqual(devices["slm"]["params"]["g.S.gain"], 2.0)
        with self.assertRaises(ValueError):
            slm_values.apply(devices, "slm/params/g.S.missing", 1.0)
        with self.assertRaises(ValueError):
            slm_values.apply(devices, "slm/link", 1.0)
        fresh = {"slm": {"link": {"host": "127.0.0.1", "port": 7600}}}
        slm_values.apply(fresh, "slm/params/g.S.gain", 3.0)   # no baseline yet: create it
        self.assertEqual(fresh["slm"]["params"], {"g.S.gain": 3.0})
        self.assertEqual(check(devices, [{"path": "slm/params/g.S.gain", "values": [2.0]}],
                               definitions), [])
        problems = check(devices, [{"path": "slm/params/g.S.missing", "values": [2.0]}],
                         definitions)
        self.assertEqual(problems[0][0], "slm/params/g.S.missing")
        from ctrl.app import sequence as run_sequence
        point = run_sequence.document(
            {"devices": {"slm": {"params": {"g.S.gain": 1.0}}}},
            {"slm/params/g.S.gain": 2.0}, definitions)
        self.assertEqual(point["devices"]["slm"]["params"]["g.S.gain"], 2.0)


    def test_waveform_task_declares_required_channels(self):
        from ctrl.waveform_editor.tasks import TaskDefinition
        source = '''
TASK = {
  "schema_version": 1, "id": "pair", "version": "1", "name": "双通道",
  "kind": "AWG",
  "channels": [{"key": "I", "label": "I"}, {"key": "Q", "label": "Q"}],
  "parameters": [{"key": "amp", "label": "幅度", "type": "number", "unit": "V", "default": 1.0}],
}

def build(parameters, profile):
    return {"schema_version": 2}
'''
        task = TaskDefinition(source)
        self.assertEqual(task.channels, ("I", "Q"))
        group = task.group_id(("1", "2"))
        first = task.slice("1", {"amp": 2.0}, group)
        second = task.slice("2", {"amp": 3.0}, group)
        self.assertEqual(first["parameters"]["amp"], 2.0)
        self.assertEqual(second["parameters"]["amp"], 3.0)
        self.assertEqual(first["task"]["group"], second["task"]["group"])

    def test_waveform_block_uses_driver_channels_and_one_task_group(self):
        from ctrl.device_blocks import block_for
        from ctrl.waveform_editor.tasks import TaskDefinition
        spec = {"id": "awg_demo", "label": "AWG", "kind": "complex",
                "frontend": "ctrl/frontends/waveform_awg.py",
                "driver": "ctrl/device_manager/sim_awg_2ch.py"}
        block = block_for(spec, None, None)
        try:
            self.assertEqual(block.channels, ("1", "2"))
            self.assertIn("1", block.channel_buttons)
            source = '''
TASK = {
  "schema_version": 1, "id": "pair", "version": "1", "name": "双通道",
  "kind": "AWG",
  "channels": [{"key": "I"}, {"key": "Q"}],
  "parameters": [{"key": "amp", "label": "幅度", "type": "number", "unit": "V", "default": 1.0}],
}

def build(parameters, profile):
    return {"schema_version": 2}
'''
            task = TaskDefinition(source)
            group = task.group_id(("1", "2"))
            block.load({"parameters": {
                "1": {"target": {"definition": task.slice("1", {"amp": 2.0}, group)}},
                "2": {"target": {"definition": task.slice("2", {"amp": 3.0}, group)}},
            }, "view": "compact"})
            fragment = block.snapshot_fragment({})
            self.assertEqual(set(fragment["parameters"]), {"view", "1", "2"})
            self.assertEqual(fragment["parameters"]["1"]["target"]["definition"]["parameters"]["amp"], 2.0)
            self.assertEqual(fragment["parameters"]["2"]["target"]["definition"]["parameters"]["amp"], 3.0)
            self.assertEqual(block._group_channels("1"), ["1", "2"])
            self.assertEqual(block._empty_channels(), [])
            self.assertEqual(block.channel_buttons, {})
            self.assertEqual(len(block.group_cards), 1)
            self.assertEqual(block._group_channels("2"), ["1", "2"])
        finally:
            block.shutdown()
            block.deleteLater()



    def test_waveform_task_adoption_maps_declared_channels_to_physical(self):
        from ctrl.device_blocks import block_for
        from ctrl.waveform_editor.tasks import TaskDefinition
        source = '''TASK = {"schema_version":1,"id":"pair","version":"1","name":"双通道","kind":"AWG",
"channels":[{"key":"I"},{"key":"Q"}],
"parameters":[{"key":"amp","label":"幅度","type":"number","unit":"V","default":1.0}]}
def build(parameters, profile):
    return {"schema_version": 2}
'''
        task = TaskDefinition(source)
        spec = {"id": "awg_adopt", "label": "AWG", "kind": "complex",
                "frontend": "ctrl/frontends/waveform_awg.py",
                "driver": "ctrl/device_manager/sim_awg_2ch.py"}
        block = block_for(spec, None, None)
        try:
            block.selected_channels = {"1", "2"}
            block._adopted({"definitions": {
                "1": task.instance({"amp": 2.0}),
                "2": task.instance({"amp": 3.0}),
            }})
            self.assertEqual(block._group_channels("1"), ["1", "2"])
            self.assertEqual(block._definitions["1"]["parameters"]["amp"], 2.0)
            self.assertEqual(block._definitions["2"]["parameters"]["amp"], 3.0)
            self.assertEqual(block._definitions["1"]["task"]["channel"], "1")
            self.assertEqual(block._definitions["2"]["task"]["channel"], "2")
        finally:
            block.shutdown()
            block.deleteLater()
    def test_a_simple_device_is_a_parameter_block(self):
        spec = {"id": "dc", "label": "电源", "kind": "simple",
                "parameters": {"voltage": {"label": "电压", "unit": "V"}}}
        block = block_for(spec, None, None)
        self.assertIsInstance(block, ParamBlock)
        self.assertIn("voltage", block.fields)
        block.deleteLater()

    def test_pick_mode_emits_one_slot_per_numeric_parameter(self):
        from PyQt5 import QtTest
        spec = {"id": "dc", "label": "电源", "kind": "simple",
                "parameters": {"voltage": {"label": "电压", "unit": "V"},
                               "note": {"label": "备注", "kind": "string"}}}
        block = block_for(spec, None, None, {"voltage": "2.75"})
        block.show()
        self.app.processEvents()
        seen = []
        block.slotPicked.connect(seen.append)
        block.set_pick_mode(True)
        QtTest.QTest.mouseClick(block.fields["voltage"], QtCore.Qt.LeftButton)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["path"], "dc/voltage")
        self.assertAlmostEqual(float(seen[0]["value"]), 2.75)   # stored unit, not the typed text
        self.assertEqual(seen[0]["unit"], "V")
        self.assertEqual(seen[0]["display_unit"], "V")
        self.assertEqual(seen[0]["type"], "number")
        QtTest.QTest.mouseClick(block.fields["note"], QtCore.Qt.LeftButton)
        self.assertEqual(len(seen), 2)          # 字符串参数同样可选
        self.assertEqual(seen[1]["path"], "dc/note")
        self.assertEqual(seen[1]["type"], "string")
        block.set_pick_mode(False)
        QtTest.QTest.mouseClick(block.fields["voltage"], QtCore.Qt.LeftButton)
        self.assertEqual(len(seen), 2)          # 退出选取态后点击恢复原样
        block.deleteLater()

    def test_a_boolean_parameter_is_a_checkbox(self):
        spec = {"id": "sw", "label": "开关", "kind": "simple",
                "parameters": {"enabled": {"label": "使能", "kind": "boolean"}}}
        block = block_for(spec, None, None, {"enabled": True})
        field = block.fields["enabled"]
        self.assertIsInstance(field, QtWidgets.QCheckBox)
        self.assertTrue(field.isChecked())
        commits = []
        block.commitRequested.connect(commits.append)
        field.setChecked(False)
        self.assertEqual(commits, ["sw"])
        fragment = block.snapshot_fragment({"parameters": {"enabled": {"target": True}}})
        self.assertIs(fragment["parameters"]["enabled"]["target"], False)

    def test_a_picked_number_carries_the_stored_value_and_the_display_unit(self):
        from PyQt5 import QtTest
        spec = {"id": "gen", "label": "源", "kind": "simple",
                "parameters": {"frequency": {"label": "频率", "unit": "Hz"}}}
        block = block_for(spec, None, None, {"frequency": 6.8e9})
        block.show()
        self.app.processEvents()
        self.assertEqual(block.fields["frequency"].text(), "6.8")
        seen = []
        block.slotPicked.connect(seen.append)
        block.set_pick_mode(True)
        QtTest.QTest.mouseClick(block.fields["frequency"], QtCore.Qt.LeftButton)
        self.assertAlmostEqual(float(seen[0]["value"]), 6.8e9)
        self.assertEqual(seen[0]["unit"], "Hz")
        self.assertEqual(seen[0]["display_unit"], "GHz")
        block.set_pick_mode(False)
        block.deleteLater()

    def test_choices_become_a_combo_and_numbers_use_adaptive_units(self):
        spec = {"id": "gen", "label": "源", "kind": "simple",
                "parameters": {"mode": {"label": "模式", "kind": "string",
                                        "choices": ["cw", "pulse"]},
                               "frequency": {"label": "频率", "unit": "Hz"}}}
        block = block_for(spec, None, None, {"mode": "cw", "frequency": 6.8e9})
        self.assertIsInstance(block.fields["mode"], QtWidgets.QComboBox)
        self.assertIsInstance(block.fields["frequency"], QtWidgets.QLineEdit)
        self.assertEqual(block.fields["frequency"].text(), "6.8")
        self.assertEqual(block.unit_labels["frequency"].text(), "GHz")
        config = {"parameters": {"mode": {"target": "cw"}, "frequency": {"target": 6.8e9}}}
        commits = []
        block.commitRequested.connect(commits.append)
        block.fields["frequency"].setText("2.75")
        block.fields["frequency"].returnPressed.emit()
        self.assertEqual(commits, ["gen"])
        fragment = block.snapshot_fragment(config)
        self.assertEqual(fragment["parameters"]["frequency"]["target"], 2.75e9)
        config = fragment
        block.fields["mode"].setCurrentText("pulse")
        block.fields["mode"].activated.emit(1)
        fragment = block.snapshot_fragment(config)
        self.assertEqual(fragment["parameters"]["mode"]["target"], "pulse")

    def test_widget_hints_pick_the_editor(self):
        spec = {"id": "plot", "label": "图", "kind": "simple",
                "parameters": {"colour": {"label": "颜色", "kind": "string", "widget": "color"},
                               "note": {"label": "备注", "kind": "string", "widget": "multiline"}}}
        block = block_for(spec, None, None, {"colour": "#ff0000", "note": "hello"})
        self.assertIsInstance(block.fields["colour"], QtWidgets.QPushButton)
        self.assertEqual(block.editors["colour"].value(), "#ff0000")
        self.assertIsInstance(block.fields["note"], QtWidgets.QPushButton)
        self.assertEqual(block.editors["note"].value(), "hello")

    def test_the_block_embeds_the_real_waveform_editor(self):
        from ctrl.waveform_editor import WaveformEditor
        block = block_for(complex_spec(), None, None)
        self.assertIsInstance(block.editor, WaveformEditor)
        self.assertEqual(block.editor.tabs.count(), 4)
        self.assertTrue(block.editor.isHidden())
        self.assertIsNone(block.session.task)
        block.shutdown()
        block.deleteLater()

    def test_draft_full_block_embeds_editor_directly(self):
        from ctrl.device_blocks import block_for
        block = block_for(complex_spec(), None, None)
        block.set_view("full")
        self.assertFalse(block.editor.isHidden())
        self.assertEqual(block.default_size, (4, 4))
        block.shutdown()
        block.deleteLater()

    def test_block_can_toggle_frontend_editor_mode(self):
        from ctrl.device_blocks import block_for
        block = block_for(complex_spec(), None, None)
        changed = []
        block.waveformModeChanged.connect(lambda uid, mode: changed.append((uid, mode)))
        block.full_button.click()
        self.assertEqual(block.mode, "full")
        self.assertEqual(changed, [("awg_1", "full")])
        self.assertEqual(block.default_size, (4, 4))
        block.shutdown()
        block.deleteLater()

    def test_task_button_opens_the_full_editor_popup(self):
        from ctrl.device_blocks import block_for
        block = block_for(complex_spec(), None, None)
        def check_visible():
            self.assertIsNotNone(block._dialog)
            self.assertTrue(block.editor.isVisible())
            block._dialog.accept()

        QtCore.QTimer.singleShot(0, check_visible)
        block._open_editor()
        self.assertIsNone(block._dialog)
        self.assertTrue(block.editor.isHidden())
        block.shutdown()
        block.deleteLater()

    def test_a_vsg_front_end_states_its_own_kind(self):
        from ctrl.device_blocks import block_for
        block = block_for(complex_spec("vsg"), None, None)
        self.assertEqual(block.session.kind, "VSG")
        self.assertIsNone(block.session.task)
        block.shutdown()
        block.deleteLater()

    def test_clicking_a_card_selects_it(self):
        import json
        import tempfile
        from check.demo_backend import create_demo_backend, seed_registry
        from ctrl.device_panel.panel import DevicePanel
        from PyQt5 import QtTest, QtCore

        demo = seed_registry()
        path = Path(tempfile.mkdtemp()) / "registry.json"
        path.write_text(json.dumps(demo, ensure_ascii=False), encoding="utf-8")
        registry, state = create_demo_backend(path)
        panel = DevicePanel(registry, state)
        panel.resize(1200, 700)
        panel.show()
        self.app.processEvents()
        card = panel.cards["blue"]
        QtTest.QTest.mouseClick(card.content, QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, QtCore.QPoint(4, card.content.height() - 4))
        self.assertEqual(panel.selected, "blue")
        self.assertTrue(panel.details.isVisible())
        current = panel.tree.currentItem()
        self.assertEqual(tuple(current.data(0, QtCore.Qt.UserRole)[:2]), ("device", "blue"))
        panel.close()
        state.shutdown()


if __name__ == "__main__":
    unittest.main()
