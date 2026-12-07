"""The sidebar is a one-to-one map from a registration record."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

from PyQt5 import QtWidgets



def spec():
    return {
        "id": "timing_1", "label": "时序卡", "category": "时序设备", "kind": "timing",
        "simulated": True,
        "identity": {"kind": "manual"},
        "endpoint": {"transport": "sim", "name": "timing-1"},
        "driver": {"entry": "virtual", "version": "1"},
        "parameters": {"level": {"label": "电平", "kind": "number", "unit": "V",
                                  "minimum": 0, "maximum": 1, "initial": 0.5, "writable": True}},
        "channels": {"do0": {"kind": "digital_output", "direction": "out", "number": 0,
                               "unit": "", "initial": 0},
                      "ao0": {"kind": "analog_output", "direction": "out", "number": 0,
                               "unit": "V", "minimum": -10, "maximum": 10, "initial": 0.0}},
        "actions": {"identify": {"label": "识别", "parameters": {}, "mutates": False}},
        "settings": {"timing": {"role": "experiment", "span_ns": 10000,
                                  "resolution_ns": 1000}, "block": "ctrl.app.waveform_blocks:build_block"},
    }


def row():
    return {"id": "timing_1", "name": "时序卡", "category": "时序设备",
            "driver": "virtual", "address": "sim:timing-1", "kind": "timing",
            "parameters": [{"key": "level", "label": "电平", "unit": "V", "initial": 0.5}]}


class EditorWidgetTest(unittest.TestCase):
    """Components are chosen by key/type; values fill them."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def test_a_boolean_becomes_a_checkbox(self):
        from ctrl.device_panel.registration_editor import ScalarEditor
        editor = ScalarEditor(True, key="writable")
        self.assertIsInstance(editor.widget, QtWidgets.QCheckBox)
        self.assertTrue(editor.value())

    def test_a_number_comes_back_as_a_number(self):
        from ctrl.device_panel.registration_editor import ScalarEditor
        editor = ScalarEditor(1.5, key="minimum")
        editor.widget.setText("2.25")
        self.assertEqual(editor.value(), 2.25)

    def test_an_enum_returns_its_key(self):
        from ctrl.device_panel.registration_editor import ScalarEditor
        editor = ScalarEditor("complex", key="kind",
                              choices=(("simple", "简单"), ("complex", "复杂")))
        self.assertEqual(editor.value(), "complex")
        editor.widget.setCurrentIndex(0)
        self.assertEqual(editor.value(), "simple")

    def test_a_parameter_row_survives_a_round_trip(self):
        from ctrl.device_panel.registration_editor import ParametersTable
        table = ParametersTable({"level": {"label": "电平", "kind": "number", "unit": "V",
                                            "minimum": 0, "maximum": 1, "initial": 0.5}})
        table.add_row("phase", {"label": "相位", "kind": "number", "unit": "rad", "initial": 1.0})
        values = table.value()
        self.assertEqual(set(values), {"level", "phase"})
        self.assertEqual(values["phase"]["unit"], "rad")
        self.assertEqual(values["phase"]["initial"], 1.0)

    def test_a_channel_row_survives_a_round_trip(self):
        from ctrl.device_panel.registration_editor import ChannelsTable
        table = ChannelsTable({"do0": {"kind": "digital_output", "direction": "out",
                                        "number": 0, "initial": 0}})
        table.add_row("ao0", {"kind": "analog_output", "direction": "out", "number": 0,
                              "unit": "V", "minimum": -10, "maximum": 10, "initial": 0.0})
        values = table.value()
        self.assertEqual(values["ao0"]["kind"], "analog_output")
        self.assertEqual(values["ao0"]["number"], 0)
        self.assertEqual(values["do0"]["direction"], "out")

    def test_the_editor_returns_every_section(self):
        from ctrl.device_panel.registration_editor import RegistrationEditor
        editor = RegistrationEditor(spec(), ["时序设备", "未分类"])
        editor.label_edit.setText("改名了")
        editor.kind_edit.widget.setCurrentIndex(1)          # complex
        out = editor.spec_out()
        self.assertEqual(out["label"], "改名了")
        self.assertEqual(out["kind"], "complex")
        self.assertIn("do0", out["channels"])
        self.assertEqual(out["settings"]["timing"]["role"], "experiment")
        self.assertEqual(out["parameters"]["level"]["unit"], "V")


class PanelSaveTest(unittest.TestCase):
    """Saving through the sidebar reaches the registration document."""

    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def test_kind_and_block_persist(self):
        import json
        import tempfile
        from examples.device_demo import create_demo_backend
        from ctrl.device_panel.panel import DevicePanel

        root = Path(__file__).resolve().parents[1]
        demo = json.loads((root / "data/device_panel_demo/registry.json").read_text(encoding="utf-8"))
        path = Path(tempfile.mkdtemp()) / "registry.json"
        path.write_text(json.dumps(demo, ensure_ascii=False), encoding="utf-8")
        registry, state = create_demo_backend(path)
        panel = DevicePanel(registry, state)
        panel.resize(1200, 700)
        panel.show()
        self.app.processEvents()
        panel.inspect("awg")
        panel.editor.settings_edit.fields["block"].widget.setText("ctrl.app.waveform_blocks:build_block")
        panel.editor._save()
        self.app.processEvents()
        device = registry.device("awg")
        self.assertEqual(device["settings"]["block"], "ctrl.app.waveform_blocks:build_block")
        self.assertEqual(device["kind"], "complex")
        panel.close()
        state.shutdown()


if __name__ == "__main__":
    unittest.main()