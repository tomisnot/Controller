"""Contract-layer checks: the document, its validation and its compiled plan."""
import unittest

from ctrl.workspace.compile import compile_document
from ctrl.workspace.contracts import (
    CanvasError, END_EXPLICIT, END_OPEN, SEV_ERROR, SEV_INFO, SEV_WARNING, STOP_KEEP,
    STOP_RELEASE, TIMING,
)
from ctrl.workspace.demo import demo_document
from ctrl.device_manager.model import DeviceSpec
from ctrl.device_manager.model import Parameter as DeviceParameter
from ctrl.workspace.document import Block, CanvasDocument, Channel, Parameter
from ctrl.workspace.registry import build_document, device_kind, snapshot_of, specs_from_snapshot
from ctrl.workspace.evidence import (
    ST_ACCEPTED, ST_CONFIRMED, ST_CONFLICT, ST_DRAFT, ST_FAILED, ST_MISMATCH,
    ST_NEUTRAL, ST_PENDING, ST_STALE, display_state,
)


def block(block_id="a", **kwargs):
    kwargs.setdefault("name", block_id)
    kwargs.setdefault("kind", "software")
    return Block(block_id, **kwargs)


class DocumentTest(unittest.TestCase):
    def test_demo_document_is_valid(self):
        document = demo_document()
        self.assertGreaterEqual(len(document.blocks), 10)
        scopes = [item for item in document.blocks if item.kind == TIMING]
        self.assertEqual([item.id for item in scopes], ["scope:grid", "scope:dg_a", "scope:dg_b", "scope:ps"])

    def test_round_trip_keeps_everything(self):
        document = demo_document()
        restored = CanvasDocument.from_dict(document.to_dict())
        self.assertEqual(restored.to_dict(), document.to_dict())

    def test_rejected_edit_leaves_document_and_revision(self):
        document = demo_document()
        before = document.to_dict()
        revision = document.revision
        with self.assertRaises(CanvasError):
            document.set_parameter("eom_blue", "frequency", 1e9)
        self.assertEqual(document.to_dict(), before)
        self.assertEqual(document.revision, revision)

    def test_negative_start_is_rejected(self):
        document = demo_document()
        with self.assertRaises(CanvasError):
            document.set_start("awg_blue", -1.0)

    def test_scope_nesting_cycle_is_rejected(self):
        document = CanvasDocument()
        document.blocks.append(Block("a", "A", TIMING, duration_ns=10.0,
                                     resolution_ns=1.0))
        document.blocks.append(Block("b", "B", TIMING, duration_ns=10.0,
                                     resolution_ns=1.0, parent="a"))
        document.block("a").parent = "b"
        with self.assertRaises(CanvasError) as caught:
            document.validate()
        self.assertIn("成环", str(caught.exception))

    def test_missing_scope_is_rejected(self):
        document = CanvasDocument()
        document.blocks.append(block("a", parent="nope"))
        with self.assertRaises(CanvasError):
            document.validate()

    def test_a_device_cannot_be_a_scope(self):
        document = CanvasDocument()
        document.blocks.append(block("a"))
        document.blocks.append(block("b", parent="a"))
        with self.assertRaises(CanvasError):
            document.validate()

    def test_channel_reference_cycle_is_rejected(self):
        document = CanvasDocument()
        document.blocks.append(Block(
            "a", "A", TIMING, duration_ns=100.0, resolution_ns=1.0, channels=[
                Channel("c1", "C1", kind="edges", ref_channel="c2", delay_ns=1.0),
                Channel("c2", "C2", kind="edges", ref_channel="c1", delay_ns=1.0),
            ]))
        with self.assertRaises(CanvasError) as caught:
            document.validate()
        self.assertIn("成环", str(caught.exception))

    def test_explicit_end_needs_a_duration(self):
        document = CanvasDocument()
        document.blocks.append(block("a", end=END_EXPLICIT, duration_ns=0))
        with self.assertRaises(CanvasError):
            document.validate()

    def test_scope_cannot_change_into_a_device(self):
        document = demo_document()
        with self.assertRaises(CanvasError):
            document.set_scope("eom_blue", "awg_blue")

    def test_layout_change_does_not_touch_compiled_output(self):
        document = demo_document()
        before = compile_document(document)["devices"]
        document.move_block("eom_blue", 500.0, 900.0)
        after = compile_document(document)["devices"]
        self.assertEqual(before, after)

    def test_timeline_edit_reaches_the_block_channel(self):
        document = demo_document()
        channel = document.block("scope:grid").channel("do_mot")
        before = channel.steps[0]["value"]
        document.set_cell("scope:grid", "do_mot", 0, 0.0 if before else 1.0)
        self.assertNotEqual(document.block("scope:grid").channel("do_mot").steps[0]["value"], before)

    def test_edge_edit_reaches_the_block_channel(self):
        document = demo_document()
        document.set_edge("scope:dg_a", "trig_schlag", at_ns=6400.0)
        channel = document.block("scope:dg_a").channel("trig_schlag")
        self.assertEqual(channel.at_ns, 6400.0)
        self.assertEqual(channel.ref_channel, "")

    def test_edge_needs_absolute_or_reference(self):
        document = demo_document()
        with self.assertRaises(CanvasError):
            document.set_edge("scope:dg_a", "trig_schlag", at_ns=None, ref_channel="")
        with self.assertRaises(CanvasError):
            document.set_edge("scope:dg_a", "trig_schlag", at_ns=1.0, ref_channel="trig_vsg")

    def test_grid_cell_mode_is_validated(self):
        document = demo_document()
        with self.assertRaises(CanvasError):
            document.set_cell("scope:grid", "do_mot", 0, 1.0, mode="nonsense")

    def test_step_duration_edit_moves_the_block_end(self):
        document = demo_document()
        channel = document.block("scope:grid").channel("do_mot")
        before = channel.total_ns
        document.set_step_duration("scope:grid", "do_mot", 0, channel.durations_ns[0] + 1000.0)
        after = document.block("scope:grid").channel("do_mot").total_ns
        self.assertAlmostEqual(after, before + 1000.0)

    def test_stop_policy_both_variants_validate(self):
        document = demo_document()
        for policy in (STOP_KEEP, STOP_RELEASE):
            document.set_stop_policy(policy)
            self.assertEqual(document.stop_policy, policy)
        with self.assertRaises(CanvasError):
            document.set_stop_policy("nonsense")


class EvidenceTest(unittest.TestCase):
    def test_each_state(self):
        cases = [
            (Parameter("k", "l", conflict="外部已改"), ST_CONFLICT),
            (Parameter("k", "l", failed="写入失败"), ST_FAILED),
            (Parameter("k", "l", draft=1.0), ST_DRAFT),
            (Parameter("k", "l", pending=True, desired=1.0), ST_PENDING),
            (Parameter("k", "l", desired=1.0, observed=2.0), ST_MISMATCH),
            (Parameter("k", "l", desired=1.0, observed=1.0, stale=True), ST_STALE),
            (Parameter("k", "l", sent=1.0), ST_ACCEPTED),
            (Parameter("k", "l", desired=1.0, observed=1.0), ST_CONFIRMED),
            (Parameter("k", "l", observed=1.0), ST_NEUTRAL),
            (Parameter("k", "l"), ST_NEUTRAL),
        ]
        for parameter, expected in cases:
            self.assertEqual(display_state(parameter)[0], expected, parameter)

    def test_stale_evidence_never_shows_confirmed(self):
        parameter = Parameter("k", "l", desired=1.0, observed=1.0, stale=True,
                              observed_at="11:58")
        state, text = display_state(parameter)
        self.assertEqual(state, ST_STALE)
        self.assertIn("11:58", text)

    def test_conflict_wins_over_everything(self):
        parameter = Parameter("k", "l", draft=1.0, failed="x", conflict="外部已改")
        self.assertEqual(display_state(parameter)[0], ST_CONFLICT)


class CompileTest(unittest.TestCase):
    def test_totals(self):
        plan = compile_document(demo_document())
        self.assertEqual(plan["totals"]["block_count"],
                         len([item for item in demo_document().blocks if item.kind != "timing"]))
        self.assertEqual(plan["totals"]["error_count"],
                         sum(1 for item in plan["diagnostics"] if item["severity"] == SEV_ERROR))

    def test_same_document_compiles_identically(self):
        document = demo_document()
        self.assertEqual(compile_document(document), compile_document(document))

    def test_negative_delay_is_a_warning_not_an_error(self):
        document = demo_document()
        plan = compile_document(document)
        negatives = [item for item in plan["diagnostics"] if "负延时" in item["message"]]
        self.assertTrue(negatives)
        self.assertTrue(all(item["severity"] == SEV_WARNING for item in negatives))

    def test_external_without_status_is_info(self):
        document = CanvasDocument()
        document.blocks.append(block("x", kind="external", external_state="unknown"))
        plan = compile_document(document)
        self.assertTrue(any(item["severity"] == SEV_INFO for item in plan["diagnostics"]))
        self.assertEqual(plan["totals"]["error_count"], 0)

    def test_open_end_with_duration_is_a_warning(self):
        document = CanvasDocument()
        document.blocks.append(block("a", end=END_OPEN, duration_ns=1000.0))
        plan = compile_document(document)
        self.assertTrue(any("开口" in item["message"] for item in plan["diagnostics"]))

    def test_failed_parameter_is_an_error(self):
        document = CanvasDocument()
        document.blocks.append(block("a", parameters=[
            Parameter("k", "l", failed="写入失败")]))
        plan = compile_document(document)
        self.assertEqual(plan["totals"]["error_count"], 1)

    def test_scope_reports_what_it_times(self):
        document = demo_document()
        plan = compile_document(document)
        scope = next(item for item in plan["scopes"] if item["block_id"] == "scope:dg_a")
        self.assertEqual(scope["resolution_ns"], 1.0)
        self.assertIn("awg_blue", scope["times"])
        daq = next(item for item in plan["scopes"] if item["block_id"] == "scope:grid")
        self.assertIn("scope:dg_a", daq["nested"])
        self.assertIn("scope:ps", daq["nested"])
        self.assertTrue(scope["trigger_source"])

    def test_device_outside_its_scope_is_an_error(self):
        document = CanvasDocument()
        document.blocks.append(Block("s", "S", TIMING, duration_ns=10.0,
                                     resolution_ns=1.0))
        document.blocks.append(block("a", parent="s", start_ns=9.0, duration_ns=5.0,
                                     end=END_EXPLICIT))
        plan = compile_document(document)
        self.assertEqual(plan["totals"]["error_count"], 1)
        self.assertTrue(any("超出" in item["message"] for item in plan["diagnostics"]))


class RegistryScaffoldTest(unittest.TestCase):
    """Scopes and nesting come from the declarations; no model name is matched."""

    @staticmethod
    def specs(parent_role="grid"):
        return [
            DeviceSpec("ni6534", "DAQ 步骤序列", "ni_daq", settings={"timing": {
                "role": "grid", "resolution_ns": 1000.0,
                "span_ns": 400_000_000.0, "channels": 32}}),
            DeviceSpec("dg_a", "DG535 (A)", "dg535_a", settings={"timing": {
                "role": "dg_a", "resolution_ns": 1.0, "span_ns": 21_000.0,
                "parent_role": parent_role, "kind": "edges", "channels": 8}}),
            DeviceSpec("awg1", "蓝光 AWG", "awg_ch1",
                       parameters={"amplitude": DeviceParameter("幅度", unit="V",
                                                          minimum=0, maximum=2)},
                       channels={"ch1": {"kind": "waveform_output", "unit": "V"}},
                       settings={"timed_by": "dg_a", "initial": {"amplitude": 0.5}}),
            DeviceSpec("mw", "微波源", "usb_mw",
                       parameters={"frequency": DeviceParameter("频率", unit="MHz",
                                                          minimum=1, maximum=9000)},
                       settings={"timed_by": "grid", "initial": {"frequency": 6800.0}}),
        ]

    def test_scopes_and_nesting_come_from_declarations(self):
        document = build_document(self.specs())
        ids = [item.id for item in document.blocks if item.kind == TIMING]
        self.assertEqual(ids, ["scope:grid", "scope:dg_a"])
        self.assertEqual(document.block("scope:dg_a").parent, "scope:grid")
        self.assertEqual(document.block("awg1").parent, "scope:dg_a")
        self.assertEqual(document.block("mw").parent, "scope:grid")

    def test_changing_a_parent_role_changes_the_nesting(self):
        document = build_document(self.specs(parent_role=""))
        self.assertEqual(document.block("scope:dg_a").parent, "")

    def test_kind_is_read_from_the_declared_channels(self):
        specs = {spec.id: spec for spec in self.specs()}
        self.assertEqual(device_kind(specs["awg1"]), "waveform")
        self.assertEqual(device_kind(specs["mw"]), "software")
        self.assertEqual(device_kind(specs["dg_a"]), TIMING)

    def test_parameter_values_come_from_the_declared_initial(self):
        document = build_document(self.specs())
        amplitude = document.block("awg1").parameter("amplitude")
        self.assertEqual(amplitude.value, 0.5)
        self.assertEqual(amplitude.unit, "V")
        self.assertEqual(document.block("mw").parameter("frequency").value, 6800.0)

    def test_a_snapshot_round_trips_into_the_same_document(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "devices.json"
            snapshot_of(self.specs(), path)
            rebuilt = build_document(specs_from_snapshot(path))
        self.assertEqual([item.id for item in rebuilt.blocks],
                         [item.id for item in build_document(self.specs()).blocks])

    def test_a_device_without_a_declared_scope_still_gets_a_card(self):
        document = build_document([DeviceSpec("lonely", "单独设备", "usb_dc")])
        self.assertEqual(document.block("lonely").parent, "")
        self.assertEqual(document.block("lonely").kind, "software")



class ChannelWiringTest(unittest.TestCase):
    """Which device a line is plugged into: a human record, read by the compiler."""

    def wired_document(self):
        document = CanvasDocument(name="接线")
        document.blocks.append(Block("scope:grid_a", "时序卡", TIMING, duration_ns=20_000.0,
                                     resolution_ns=1000.0,
                                     channels=[Channel("do_0", "DO 00", number=0),
                                               Channel("do_1", "DO 01", number=1)]))
        document.blocks.append(Block("rf_a", "射频源", "software", device_id="rf_a",
                                     parent="scope:grid_a"))
        document.blocks.append(Block("rf_b", "另一台", "software", device_id="rf_b",
                                     parent="scope:grid_a"))
        return document

    def test_binding_a_line_records_the_device(self):
        document = self.wired_document()
        revision = document.revision
        document.set_channel_binding("scope:grid_a", "do_0", "rf_a")
        self.assertEqual(document.revision, revision + 1)
        self.assertEqual(document.block("scope:grid_a").channel("do_0").device_id, "rf_a")
        self.assertEqual(self.wired_document().block("scope:grid_a").channel("do_0").device_id,
                         "")

    def test_binding_survives_a_round_trip(self):
        document = self.wired_document()
        document.set_channel_binding("scope:grid_a", "do_1", "rf_b")
        again = CanvasDocument.from_dict(document.to_dict())
        self.assertEqual(again.block("scope:grid_a").channel("do_1").device_id, "rf_b")

    def test_a_line_cannot_be_wired_to_a_device_outside_the_frame(self):
        document = CanvasDocument(name="接线")
        document.blocks.append(Block("scope:grid_a", "时序卡", TIMING, duration_ns=20_000.0,
                                     resolution_ns=1000.0, channels=[Channel("do_0", "DO 00")]))
        document.blocks.append(Block("outsider", "框外的设备", "software",
                                     device_id="outsider"))
        with self.assertRaises(CanvasError) as caught:
            document.set_channel_binding("scope:grid_a", "do_0", "outsider")
        self.assertIn("不在", str(caught.exception))

    def test_a_line_cannot_name_a_device_that_is_not_in_the_plan(self):
        document = self.wired_document()
        with self.assertRaises(CanvasError):
            document.set_channel_binding("scope:grid_a", "do_0", "ghost")

    def test_the_compiler_warns_about_a_device_no_line_carries(self):
        document = self.wired_document()
        document.set_channel_binding("scope:grid_a", "do_0", "rf_a")
        plan = compile_document(document)
        messages = [item["message"] for item in plan["diagnostics"]]
        self.assertTrue(any("没有任何一路接它" in text for text in messages))
        self.assertFalse(any("rf_a 摆在" in text for text in messages))

    def test_the_scope_output_carries_the_wiring(self):
        document = self.wired_document()
        document.set_channel_binding("scope:grid_a", "do_1", "rf_a")
        plan = compile_document(document)
        scope = plan["scopes"][0]
        by_id = {row["id"]: row for row in scope["channels"]}
        self.assertEqual(by_id["do_1"]["device_id"], "rf_a")
        self.assertEqual(by_id["do_0"]["device_id"], "")


class ActivationTest(unittest.TestCase):
    """One block = one wake-up: a device switched twice owns two blocks."""

    def document(self):
        document = CanvasDocument(name="唤醒")
        document.blocks.append(Block(
            "scope:grid_a", "时序卡", TIMING, duration_ns=100.0, resolution_ns=1.0,
            channels=[Channel("do_0", "DO 00", initial=0.0,
                              steps=[{"value": 0.0, "mode": "hold"}],
                              durations_ns=[100.0])]))
        document.blocks.append(Block("rf_a#1", "射频源", "software", device_id="rf_a",
                                     parent="scope:grid_a", start_ns=0.0,
                                     duration_ns=100.0, end=END_EXPLICIT, value=1.0))
        document.set_channel_binding("scope:grid_a", "do_0", "rf_a")
        return document

    def channel(self, document):
        return document.block("scope:grid_a").channel("do_0")

    def test_two_wake_ups_make_two_blocks(self):
        document = self.document()
        document.set_activations("rf_a#1", [{"start_ns": 20.0, "duration_ns": 30.0,
                                              "value": 1.0},
                                             {"start_ns": 70.0, "duration_ns": 10.0,
                                              "value": 1.0}])
        blocks = [item for item in document.blocks if item.device_id == "rf_a"]
        self.assertEqual([item.id for item in blocks], ["rf_a#1", "rf_a#2"])
        self.assertEqual([item.start_ns for item in blocks], [20.0, 70.0])

    def test_the_line_follows_the_wake_ups(self):
        document = self.document()
        document.set_activations("rf_a#1", [{"start_ns": 20.0, "duration_ns": 30.0,
                                              "value": 1.0}])
        channel = self.channel(document)
        self.assertEqual([step["value"] for step in channel.steps], [0.0, 1.0, 0.0])
        self.assertEqual(channel.durations_ns, [20.0, 30.0, 50.0])

    def test_editing_a_cell_rebuilds_the_blocks(self):
        document = self.document()
        channel = self.channel(document)
        document.set_cell("scope:grid_a", "do_0", 0, 1.0)
        blocks = [item for item in document.blocks if item.device_id == "rf_a"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].duration_ns, 100.0)

    def test_a_zero_length_wake_up_is_refused(self):
        document = self.document()
        with self.assertRaises(CanvasError):
            document.set_activations("rf_a#1", [{"start_ns": 10.0, "duration_ns": 0.0,
                                                  "value": 1.0}])

    def test_a_block_without_a_device_cannot_be_split(self):
        document = self.document()
        document.blocks.append(Block("loose", "没接线的块", "software",
                                      parent="scope:grid_a"))
        with self.assertRaises(CanvasError):
            document.set_activations("loose", [{"start_ns": 1.0, "duration_ns": 5.0,
                                                  "value": 1.0}])


class TriggerTest(unittest.TestCase):
    """A time axis is a space a timing device creates; outside it, only triggers."""

    def document(self):
        document = CanvasDocument(name="触发")
        document.blocks.append(Block("scope:grid", "时序卡", TIMING, duration_ns=100.0,
                                     resolution_ns=1.0))
        document.blocks.append(Block("detector", "Detector", "external"))
        document.blocks.append(Block("camera", "相机", "external",
                                     triggers=[{"source": "scope:grid", "note": "第 12 步"}]))
        return document

    def test_a_trigger_names_who_starts_the_block(self):
        document = self.document()
        document.set_triggers("scope:grid", [{"source": "detector",
                                               "note": "触发盒 e 沿"}])
        self.assertEqual(document.block("scope:grid").triggers[0]["source"], "detector")
        edges = document.trigger_edges()
        self.assertEqual(edges["detector"], ["scope:grid"])
        self.assertEqual(edges["scope:grid"], ["camera"])

    def test_a_trigger_from_nothing_is_refused(self):
        document = self.document()
        with self.assertRaises(CanvasError):
            document.set_triggers("camera", [{"source": "ghost"}])

    def test_a_block_cannot_trigger_itself(self):
        document = self.document()
        with self.assertRaises(CanvasError):
            document.set_triggers("camera", [{"source": "camera"}])

    def test_a_trigger_cycle_is_refused(self):
        document = self.document()
        document.set_triggers("detector", [{"source": "camera"}])
        with self.assertRaises(CanvasError) as caught:
            document.set_triggers("camera", [{"source": "detector"}])
        self.assertIn("成环", str(caught.exception))

    def test_every_scope_in_the_fixture_says_what_starts_it(self):
        document = demo_document()
        root = [item for item in document.blocks
                if item.kind == TIMING and not item.parent]
        for scope in root:
            self.assertTrue(scope.triggers, scope.id)
        self.assertEqual(document.block("scope:grid").triggers[0]["source"], "detector")
        self.assertEqual(document.block("camera").triggers[0]["source"], "scope:dg_b")

    def test_the_compiler_carries_the_trigger(self):
        document = demo_document()
        plan = compile_document(document)
        scope = next(item for item in plan["scopes"] if item["block_id"] == "scope:grid")
        self.assertEqual(scope["triggers"][0]["source"], "detector")


class DaqLineDeviceTest(unittest.TestCase):
    """Every line of the DAQ owns device blocks inside the DAQ frame: one per wake-up."""

    def test_a_line_with_several_wake_ups_owns_several_blocks(self):
        from ctrl.workspace.demo import STEP_US, US
        document = demo_document()
        scope = document.block("scope:grid")
        blocks = [item for item in document.blocks
                  if item.parent == "scope:grid" and item.device_id]
        self.assertGreater(len(blocks), len(scope.channels) - 1)
        mot = [item for item in blocks if item.device_id == "dev_do_mot"]
        self.assertGreaterEqual(len(mot), 2)
        for item in mot:
            self.assertGreater(item.duration_ns, 0)
            self.assertEqual(item.value, 1.0)
        repump = [item for item in blocks if item.device_id == "dev_do_repump"]
        self.assertEqual(len(repump), 1)
        self.assertAlmostEqual(repump[0].start_ns,
                               sum(value * US for value in STEP_US[:8]), delta=1.0)


class PatternBridgeTest(unittest.TestCase):
    """The document grid and ctrl/ttl_pattern describe the same thing; convert both ways."""

    def test_the_demo_grid_becomes_a_pattern(self):
        from ctrl.workspace.gui.pattern_bridge import block_to_pattern
        document = demo_document()
        block = document.block("scope:grid")
        pattern = block_to_pattern(block)
        self.assertIsNotNone(pattern)
        self.assertEqual(len(pattern.channels), 32)
        self.assertEqual(pattern.window, int(round(block.duration_ns / block.resolution_ns)))
        self.assertTrue(pattern.markers)

    def test_the_pattern_comes_back_as_steps(self):
        from ctrl.workspace.gui.pattern_bridge import block_to_pattern, steps_from_pattern
        document = demo_document()
        block = document.block("scope:grid")
        durations, values = steps_from_pattern(block, block_to_pattern(block))
        self.assertEqual(len(durations), len(values["do_mot"]))
        self.assertAlmostEqual(sum(durations), block.duration_ns, delta=block.resolution_ns)

    def test_setting_the_whole_grid_keeps_devices_in_step(self):
        document = demo_document()
        block = document.block("scope:grid")
        durations = [block.duration_ns / 2, block.duration_ns / 2]
        values = {channel.id: [0.0, 1.0] for channel in block.channels}
        document.set_timing_steps("scope:grid", durations, values)
        channel = document.block("scope:grid").channel("do_mot")
        self.assertEqual([step["value"] for step in channel.steps], [0.0, 1.0])
        blocks = [item for item in document.blocks
                  if item.device_id == channel.device_id]
        self.assertEqual(len(blocks), 1)
        self.assertAlmostEqual(blocks[0].start_ns, block.duration_ns / 2,
                               delta=block.resolution_ns)


if __name__ == "__main__":
    unittest.main()
