"""Registry projection: a device card becomes a block, and registry changes reach the canvas."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtWidgets

from ctrl.device_manager.catalog import CARD_VERSION, describe
from ctrl.device_manager.model import DeviceSpec
from ctrl.workspace.contracts import GRID, TIMING, WAVEFORM
from ctrl.workspace.document import CanvasDocument
from ctrl.workspace.gui.window import CanvasWindow
from ctrl.workspace.registry import build_from_snapshot, device_block


def timing_spec():
    channels = {f"do_{i}": {"kind": "digital_output", "number": i, "name": f"DO {i:02d}"}
                for i in range(24)}
    channels.update({f"ao_{i}": {"kind": "analog_output", "number": i, "name": f"AO {i:02d}",
                                "minimum": -10, "maximum": 10} for i in range(8)})
    return DeviceSpec("timing_1", "时序卡", "virtual", category="时序设备",
                      endpoint={"transport": "sim", "name": "timing-1"}, channels=channels,
                      settings={"timing": {"role": "grid_a", "resolution_ns": 1000.0,
                                          "span_ns": 20_000.0}})


def awg_spec(timed_by="grid_a"):
    return DeviceSpec("awg_1", "AWG 一号", "virtual", category="未分类",
                      endpoint={"transport": "sim", "name": "awg-1"},
                      channels={"ch1": {"kind": "waveform_output", "unit": "V"}},
                      settings={"timed_by": timed_by})


def rf_spec():
    return DeviceSpec("rf_1", "射频源", "virtual", category="未分类",
                      endpoint={"transport": "sim", "name": "rf-1"})


def card(spec):
    identity, description = describe(spec)
    return {"version": CARD_VERSION, "identity": identity, "description": description,
            "state": {"availability": "disconnected", "connection": "disconnected",
                      "activity": "unknown", "error": None, "last_action": None, "revision": 1,
                      "identity_status": "unverified", "observed_identity": None,
                      "resource_blocker": None, "session_id": None, "values": {},
                      "source": "device_manager",
                      "external_status": {"source": None, "state": "unconfigured"}},
            "commands": {}}


def snapshot(*specs):
    return {"schema_version": CARD_VERSION, "cursor": 0, "stream_id": "s",
            "devices": [{"spec": spec.to_dict(), "card": card(spec)} for spec in specs]}


class ProjectionTest(unittest.TestCase):
    def test_a_timed_device_lands_inside_the_scope_that_times_it(self):
        document = build_from_snapshot(snapshot(timing_spec(), awg_spec()))
        self.assertEqual([b.id for b in document.blocks if b.kind == TIMING], ["scope:grid_a"])
        self.assertEqual(document.block("awg_1").parent, "scope:grid_a")

    def test_the_scope_channels_come_from_the_declaration(self):
        document = build_from_snapshot(snapshot(timing_spec()))
        channels = document.block("scope:grid_a").channels
        self.assertEqual(len(channels), 32)
        self.assertEqual({row.kind for row in channels}, {GRID})
        numbers = sorted(row.number for row in channels)
        self.assertEqual(numbers, sorted(list(range(24)) + list(range(8))))

    def test_a_device_block_takes_its_kind_from_the_presenter(self):
        self.assertEqual(device_block(card(awg_spec())).kind, WAVEFORM)
        self.assertEqual(device_block(card(rf_spec())).kind, "software")
        self.assertEqual(device_block(card(timing_spec())).kind, TIMING)


class RegistryChangeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    def window(self, *specs):
        document = (build_from_snapshot(snapshot(*specs)) if specs
                    else CanvasDocument(name="注册表变化"))
        window = CanvasWindow(document)
        window.resize(1600, 900)
        window.show()
        self.app.processEvents()
        return window

    def test_a_new_device_lands_outside_every_frame(self):
        window = self.window(timing_spec())
        window._update_device_cards(snapshot(timing_spec(), rf_spec()))
        block = next(item for item in window.document().blocks if item.device_id == "rf_1")
        self.assertEqual(block.parent, "")
        self.assertIn("新登记", block.summary)

    def test_a_registry_change_is_one_revision_and_one_undo_step(self):
        window = self.window(timing_spec())
        revision, history = window.document().revision, len(window._history)
        window._update_device_cards(snapshot(timing_spec(), rf_spec()))
        self.assertEqual(window.document().revision, revision + 1)
        self.assertEqual(len(window._history), history + 1)

    def test_removing_a_device_deletes_its_block(self):
        window = self.window(timing_spec(), rf_spec())
        self.assertTrue(any(item.device_id == "rf_1" for item in window.document().blocks))
        window._update_device_cards(snapshot(timing_spec()))
        self.assertFalse(any(item.device_id == "rf_1" for item in window.document().blocks))

    def test_removing_a_timing_device_hands_its_devices_back_to_the_canvas(self):
        window = self.window(timing_spec(), awg_spec())
        self.assertEqual(window.document().block("awg_1").parent, "scope:grid_a")
        window._update_device_cards(snapshot(awg_spec()))
        self.assertEqual(window.document().block("awg_1").parent, "")
        self.assertFalse(any(item.id == "scope:grid_a" for item in window.document().blocks))

    def test_removing_a_device_also_drops_the_line_that_carried_it(self):
        window = self.window(timing_spec(), awg_spec())
        window._edit_binding("scope:grid_a", "do_0", "awg_1")
        self.assertEqual(window.document().block("scope:grid_a").channel("do_0").device_id,
                         "awg_1")
        window._update_device_cards(snapshot(timing_spec()))
        channel = window.document().block("scope:grid_a").channel("do_0")
        self.assertEqual(channel.device_id, "")
        self.assertFalse(any(item.device_id == "awg_1" for item in window.document().blocks))

    def test_an_unchanged_registry_touches_nothing(self):
        window = self.window(timing_spec(), rf_spec())
        revision, history = window.document().revision, len(window._history)
        window._update_device_cards(snapshot(timing_spec(), rf_spec()))
        self.assertEqual(window.document().revision, revision)
        self.assertEqual(len(window._history), history)


if __name__ == "__main__":
    unittest.main()
