"""Checks for the run plan resolver and the run state. No Qt."""

import unittest

from ctrl.workspace.contracts import (
    GATE_SILENT, GATE_UNKNOWN, OUTCOME_SELF, OUTCOME_UNCONFIRMED, SEV_ERROR, SEV_INFO,
    SEV_WARNING, STOP_DONE, STOP_READY, STOP_REQUESTED,
)
from ctrl.workspace.demo import demo_document, demo_facts, demo_plan
from ctrl.workspace.plan import Axis, Plan, parse_path, resolve_plan
from ctrl.workspace.runstate import RunState


class PathTest(unittest.TestCase):
    def test_parameter_path(self):
        self.assertEqual(parse_path("eom_raman/frequency"),
                         ("parameter", "eom_raman", "frequency"))

    def test_cell_path(self):
        self.assertEqual(parse_path("daq/do_mot#3"), ("cell", "daq", "do_mot", 3))

    def test_block_path(self):
        self.assertEqual(parse_path("daq/@duration"), ("block", "daq", "duration"))
        self.assertEqual(parse_path("daq/@start"), ("block", "daq", "start"))

    def test_bad_paths_are_refused(self):
        for path in ("", "eom_raman", "/frequency", "eom_raman/", "daq/@width",
                     "daq/do_mot#x", "daq/do_mot#-1"):
            with self.assertRaises(ValueError, msg=path):
                parse_path(path)


class AxisTest(unittest.TestCase):
    def test_points_are_the_product_of_axes(self):
        plan = Plan(axes=[Axis("eom_raman/frequency", values=(1, 2, 3)),
                          Axis("awg_blue/sigma", values=(0.2, 0.3))])
        self.assertEqual(plan.axis_total(), 6)

    def test_unknown_count(self):
        plan = Plan(axes=[], count_known=False)
        self.assertIsNone(plan.axis_total())

    def test_count_given_by_the_policy_wins(self):
        plan = Plan(axes=[Axis("eom_raman/frequency", values=(1, 2))], point_count=7)
        self.assertEqual(plan.axis_total(), 7)

    def test_iterations_must_be_positive(self):
        document = demo_document()
        with self.assertRaises(ValueError):
            resolve_plan(document, Plan(iterations=0))


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.document = demo_document()
        self.plan = demo_plan()
        self.facts = demo_facts()

    def resolve(self, plan=None, facts=None):
        return resolve_plan(self.document, plan or self.plan,
                            self.facts if facts is None else facts)

    def test_demo_plan_resolves_cleanly(self):
        resolved = self.resolve()
        self.assertEqual(resolved["totals"]["error_count"], 0)
        self.assertEqual(resolved["point_count"], 44)
        self.assertEqual(resolved["iterations"], 100)
        self.assertEqual(len(resolved["targets"]), 2)
        self.assertEqual([item["block_id"] for item in resolved["followers"]],
                         ["eom_raman", "awg_blue", "detector", "camera", "slm"])

    def test_resolution_does_not_touch_the_document(self):
        revision = self.document.revision
        self.resolve()
        self.assertEqual(self.document.revision, revision)

    def test_gate_reports_who_cannot_speak(self):
        gate = {item["block_id"]: item for item in self.resolve()["gate"]}
        self.assertEqual(gate["detector"]["state"], "reports")
        self.assertEqual(gate["slm"]["state"], GATE_SILENT)
        self.assertEqual(gate["eom_raman"]["state"], GATE_UNKNOWN)

    def test_missing_parameter_is_an_error(self):
        plan = Plan(axes=[Axis("eom_raman/nope", "错路径", (1, 2))])
        resolved = self.resolve(plan, {})
        self.assertEqual(resolved["totals"]["error_count"], 1)
        self.assertFalse(resolved["axes"][0]["ok"])

    def test_formula_parameter_cannot_be_scanned(self):
        plan = Plan(axes=[Axis("electrode/v_sum", "派生量", (1, 2))])
        resolved = self.resolve(plan, {})
        self.assertEqual(resolved["totals"]["error_count"], 1)
        self.assertIn("公式", resolved["diagnostics"][0]["message"])

    def test_external_block_cannot_be_written(self):
        plan = Plan(axes=[Axis("slm/@duration", "外部时长", (1, 2))])
        resolved = self.resolve(plan, {})
        self.assertEqual(resolved["totals"]["error_count"], 1)
        self.assertIn("外部", resolved["diagnostics"][0]["message"])

    def test_two_axes_on_one_path_is_refused(self):
        plan = Plan(axes=[Axis("eom_raman/frequency", "a", (1, 2)),
                          Axis("eom_raman/frequency", "b", (3, 4))])
        resolved = self.resolve(plan, {})
        self.assertEqual(resolved["totals"]["error_count"], 1)
        messages = [item["message"] for item in resolved["diagnostics"]]
        self.assertTrue(any("同一条路径" in text for text in messages))

    def test_empty_axis_is_refused(self):
        plan = Plan(axes=[Axis("eom_raman/frequency", "空", ())])
        resolved = self.resolve(plan, {})
        self.assertEqual(resolved["totals"]["error_count"], 1)

    def test_missing_gate_block_is_an_error(self):
        plan = Plan(axes=[Axis("eom_raman/frequency", "a", (1, 2))],
                    gate_extra=("nope",))
        resolved = self.resolve(plan, {})
        self.assertEqual(resolved["totals"]["error_count"], 1)

    def test_open_right_edge_warns(self):
        messages = [item["message"] for item in self.resolve()["diagnostics"]
                    if item["severity"] == SEV_WARNING]
        self.assertTrue(any("开口" in text for text in messages))

    def test_silent_follower_warns(self):
        messages = [item["message"] for item in self.resolve()["diagnostics"]
                    if item["severity"] == SEV_WARNING]
        self.assertTrue(any("状态源" in text for text in messages))

    def test_external_gate_is_an_info(self):
        infos = [item["message"] for item in self.resolve()["diagnostics"]
                 if item["severity"] == SEV_INFO]
        self.assertTrue(any("触发权" in text for text in infos))

    def test_cost_is_playback_only_when_prepare_is_unknown(self):
        cost = self.resolve()["cost"]
        self.assertEqual(cost["playback_ns"], 419_628_000.0)
        self.assertIsNone(cost["prepare_ns"])
        self.assertEqual(cost["prepare_source"], "未知")
        self.assertIsNone(cost["total_ns"])
        self.assertEqual(cost["lower_ns"], 44 * 419_628_000.0 * 100)

    def test_cost_counts_prepare_when_reported(self):
        facts = {"prepare_ns": {"eom_raman": 120_000_000.0, "awg_blue": 80_000_000.0,
                                "detector": 0.0, "camera": 0.0, "slm": 0.0},
                 "reads_status": {}}
        cost = self.resolve(facts=facts)["cost"]
        self.assertEqual(cost["prepare_ns"], 200_000_000.0)
        self.assertEqual(cost["prepare_source"], "实测")
        self.assertIsNotNone(cost["total_ns"])

    def test_preview_lists_the_first_points(self):
        preview = self.resolve()["preview"]
        self.assertEqual(len(preview), 4)
        self.assertEqual(preview[0]["index"], 1)
        self.assertEqual(preview[1]["values"][1], ("eom_raman/frequency", 6808.0))
        self.assertEqual(preview[1]["values"][0][1], 0.24)   # sigma varies fastest

    def test_diagnostics_are_categorised(self):
        resolved = self.resolve()
        severities = {item["severity"] for item in resolved["diagnostics"]}
        self.assertTrue(severities <= {SEV_ERROR, SEV_WARNING, SEV_INFO})
        self.assertEqual(resolved["totals"]["error_count"], 0)


class RunStateTest(unittest.TestCase):
    def state(self):
        return RunState().submit(plan_name="演示", revision=7, point_total=44,
                                  iterations=100)

    def test_idle_is_editable(self):
        state = RunState()
        self.assertFalse(state.locked)
        self.assertEqual(state.stop_button_state(), "disabled")
        self.assertEqual(state.moment_label(), "未运行")

    def test_submit_freezes_a_revision_and_locks(self):
        state = self.state()
        self.assertTrue(state.locked)
        self.assertEqual(state.frozen_revision, 7)
        self.assertEqual(state.point_index, 1)
        self.assertIn("准备中", state.moment_label())
        self.assertEqual(state.stop_button_state(), STOP_READY)

    def test_cannot_submit_twice(self):
        with self.assertRaises(ValueError):
            self.state().submit(plan_name="再来", revision=8)

    def test_stop_needs_a_run(self):
        with self.assertRaises(ValueError):
            RunState().request_stop()

    def test_stop_while_preparing_says_it_will_wait(self):
        state = self.state()
        state.wait_on(["SLM", "光强相机"])
        state.request_stop()
        self.assertEqual(state.stop_button_state(), STOP_REQUESTED)
        self.assertIn("门控不检查停止标志", state.stop_hint())
        self.assertIn("等 2 台", state.moment_label())

    def test_stop_while_playing_points_at_the_next_checkpoint(self):
        state = self.state()
        state.arrive("playing")
        state.request_stop()
        self.assertIn("下一个检查点", state.stop_hint())
        self.assertIn("播放中", state.moment_label())

    def test_outcomes_start_unconfirmed(self):
        state = self.state()
        state.expect_stop(["DAQ", "脉冲源"])
        self.assertEqual([item.result for item in state.outcomes],
                         [OUTCOME_UNCONFIRMED, OUTCOME_UNCONFIRMED])
        self.assertFalse(state.outcomes[0].confirmed)
        state.mount_outcome("DAQ", OUTCOME_SELF, at="12:00:01", evidence="IsTaskDone")
        self.assertTrue(state.outcomes[0].confirmed)
        self.assertEqual(state.outcomes[0].text, "已自停")

    def test_stopping_unlocks_the_panel(self):
        state = self.state()
        state.request_stop()
        state.note_stopped()
        self.assertFalse(state.locked)
        self.assertEqual(state.stop_button_state(), STOP_DONE)
        self.assertEqual(state.moment_label(), "已停")

    def test_lock_reason_names_the_frozen_revision(self):
        self.assertIn("r7", self.state().lock_reason())

    def test_iterations_are_reported(self):
        self.assertIn("第 1 / 100 次", self.state().progress_label())

    def test_unknown_moment_is_refused(self):
        with self.assertRaises(ValueError):
            self.state().arrive("flying")


if __name__ == "__main__":
    unittest.main()
