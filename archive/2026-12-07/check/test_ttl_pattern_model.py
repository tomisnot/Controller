# -*- coding: utf-8 -*-
"""Model and document-format tests: no Qt, no device."""
from __future__ import annotations

import json
import unittest

from ctrl.ttl_pattern import spec
from ctrl.ttl_pattern.capabilities import EDGE_LIST, LEVEL_GRID, MIXED, SINGLE_EDGE
from ctrl.ttl_pattern.model import (CycleError, PatternError, Timebase, TTLPattern,
                    shift_to_origin)
from ctrl.ttl_pattern.capabilities import Capability


def blank(window: int = 100, channels=("A", "B"), unit_ps: int = 1000) -> TTLPattern:
    return TTLPattern.blank(channels, window=window, timebase=Timebase(unit_ps=unit_ps))


class PatternBasicsTest(unittest.TestCase):
    def test_blank_defaults(self):
        pattern = blank()
        self.assertEqual([channel.id for channel in pattern.channels], ["A", "B"])
        self.assertTrue(all(channel.initial_level == 0 for channel in pattern.channels))
        self.assertEqual(pattern.segments(), [{"start": 0, "end": 100,
                                               "values": {"A": 0.0, "B": 0.0}}])

    def test_absolute_edges_build_levels(self):
        pattern = blank()
        first = pattern.add_edge("A", 10, 1)
        second = pattern.add_edge("A", 30, 0)
        self.assertEqual((first, second), ("A:0", "A:1"))
        self.assertEqual(pattern.level_at("A", 0), 0)
        self.assertEqual(pattern.level_at("A", 10), 1)
        self.assertEqual(pattern.level_at("A", 29), 1)
        self.assertEqual(pattern.level_at("A", 30), 0)
        self.assertEqual(pattern.boundaries(), [0, 10, 30, 100])

    def test_relative_edge_follows_reference(self):
        pattern = blank()
        pattern.add_edge("A", 10, 1)
        follow = pattern.add_edge("B", 25, 1, relative_to="A:0")
        self.assertEqual(pattern.resolve()[follow], 25)
        pattern.move_edge("A:0", 40)
        self.assertEqual(pattern.resolve()[follow], 55)

    def test_cycle_is_rejected(self):
        pattern = blank()
        first = pattern.add_edge("A", 10, 1)
        second = pattern.add_edge("A", 30, 0)
        pattern.link_edges(first, second)
        with self.assertRaises(CycleError):
            pattern.link_edges(second, first)
        self.assertEqual(pattern.resolve()[second] - pattern.resolve()[first], 20)

    def test_link_keeps_the_gap(self):
        pattern = blank()
        first = pattern.add_edge("A", 10, 1)
        second = pattern.add_edge("B", 40, 1)
        pattern.link_edges(first, second)
        self.assertEqual(pattern.resolve()[second], 40)
        pattern.move_edge(first, 30)
        self.assertEqual(pattern.resolve()[second], 60)
        pattern.unlink_edge(second)
        pattern.move_edge(first, 45)
        self.assertEqual(pattern.resolve()[second], 60)

    def test_samples_match_levels(self):
        pattern = blank(window=12)
        pattern.set_initial_level("A", 1)
        pattern.add_edge("A", 5, 0)
        samples = pattern.samples()["A"]
        self.assertEqual(samples[:5], [1, 1, 1, 1, 1])
        self.assertEqual(samples[5:], [0] * 7)

    def test_single_edges_compile(self):
        pattern = blank(channels=("A", "B"))
        pattern.add_edge("A", 7, 1)
        pattern.add_edge("B", 9, 1)
        self.assertEqual(pattern.single_edges(), {"A": 7, "B": 9})
        pattern.add_edge("A", 20, 0)
        with self.assertRaises(PatternError):
            pattern.single_edges()

    def test_invert_flips_initial_and_edges(self):
        pattern = blank()
        pattern.add_edge("A", 10, 1)
        pattern.add_edge("A", 30, 0)
        pattern.invert_channel("A")
        self.assertEqual(pattern.channels[0].initial_level, 1)
        self.assertEqual([edge.value for edge in pattern.channels[0].edges], [0.0, 1.0])

    def test_shift_to_origin(self):
        pattern = blank()
        pattern.add_edge("A", 10, 1)
        pattern.add_edge("A", 30, 0)
        pattern.channels[0].edges[0].at = -30  # simulate a document authored below zero
        shifted, delta = shift_to_origin(pattern)
        self.assertEqual(delta, 30)
        # the earliest edge lands on zero and folds into the initial level
        self.assertEqual(shifted.channels[0].initial_level, 1)
        self.assertEqual(shifted.resolve()["A:1"], 60)
        self.assertEqual(shifted.window, pattern.window + 30)


class TableEditingTest(unittest.TestCase):
    def test_toggle_cell_creates_and_removes_edges(self):
        pattern = blank(window=100)
        pattern.markers = [20, 40, 60, 80]
        pattern.toggle_cell("A", 1)          # 段 1 = [20, 40)
        self.assertEqual(len(pattern.channels[0].edges), 2)
        self.assertEqual(pattern.level_at("A", 25), 1)
        pattern.toggle_cell("A", 1)
        self.assertEqual(pattern.channels[0].edges, [])

    def test_first_segment_is_the_initial_level(self):
        pattern = blank()
        pattern.toggle_cell("A", 0)
        self.assertEqual(pattern.channels[0].initial_level, 1)
        self.assertEqual(pattern.channels[0].edges, [])

    def test_segment_length_shifts_later_boundaries(self):
        pattern = blank(window=100)
        pattern.add_edge("A", 30, 1)
        pattern.add_edge("A", 50, 0)
        pattern.markers = [30, 50]
        pattern.set_segment_length(0, 40)     # first segment 0..30 -> 0..40
        self.assertEqual(pattern.boundaries()[1], 40)
        self.assertEqual(pattern.resolve()["A:0"], 40)
        self.assertEqual(pattern.resolve()["A:1"], 60)
        self.assertEqual(pattern.window, 110)

    def test_relative_edge_keeps_gap_when_everything_moves(self):
        pattern = blank(window=100)
        first = pattern.add_edge("A", 20, 1)
        follow = pattern.add_edge("B", 40, 1, relative_to=first)
        pattern.set_segment_length(0, 30)     # +10 for everything at/after 20
        self.assertEqual(pattern.resolve()[first], 30)
        self.assertEqual(pattern.resolve()[follow], 50)

    def test_insert_and_remove_segment(self):
        pattern = blank(window=100)
        pattern.markers = [20, 40, 60, 80]
        pattern.add_edge("A", 40, 1)
        pattern.insert_segment(2, 25)         # insert before boundary 40
        self.assertEqual(pattern.window, 125)
        self.assertIn(40, pattern.markers)
        self.assertIn(65, pattern.markers)
        self.assertEqual(pattern.resolve()["A:0"], 65)
        pattern.remove_segment(2)
        self.assertEqual(pattern.window, 100)
        self.assertEqual(pattern.resolve()["A:0"], 40)

    def test_remove_last_segment_is_rejected(self):
        pattern = blank(window=100)
        with self.assertRaises(PatternError):
            pattern.remove_segment(0)

    def test_clear_channel_refuses_when_referenced(self):
        pattern = blank()
        first = pattern.add_edge("A", 10, 1)
        pattern.add_edge("B", 20, 1, relative_to=first)
        with self.assertRaises(PatternError):
            pattern.clear_channel("A")
        pattern.clear_channel("B")
        pattern.clear_channel("A")
        self.assertEqual(pattern.channels[0].edges, [])


class AnalogChannelTest(unittest.TestCase):
    def setUp(self):
        self.pattern = TTLPattern.blank(("A",), ("Vx",), window=100,
                                        timebase=Timebase(unit_ps=1_000_000))
        self.assertTrue(self.pattern.channel("Vx").is_analog)

    def test_blank_creates_kinds(self):
        self.assertEqual(self.pattern.channel("A").kind, "digital")
        self.assertEqual(self.pattern.channel("Vx").kind, "analog")
        self.assertAlmostEqual(self.pattern.channel("Vx").initial_value, 0.0)

    def test_voltage_steps(self):
        self.pattern.add_edge("Vx", 10, 3.4)
        self.pattern.add_edge("Vx", 40, -2.5)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 0), 0.0)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 9), 0.0)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 10), 3.4)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 39), 3.4)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 40), -2.5)
        samples = self.pattern.samples()["Vx"]
        self.assertAlmostEqual(samples[10], 3.4)
        self.assertAlmostEqual(samples[40], -2.5)

    def test_digital_values_are_restricted(self):
        with self.assertRaises(PatternError):
            self.pattern.add_edge("A", 10, 2)
        self.pattern.add_edge("Vx", 10, 2)  # analog accepts any finite voltage
        self.assertAlmostEqual(self.pattern.value_at("Vx", 10), 2.0)

    def test_painting_an_analog_cell_restores_neighbours(self):
        self.pattern.markers = [20, 40, 60, 80]
        self.pattern.set_cell("Vx", 1, 5.0)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 30), 5.0)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 10), 0.0)
        self.assertAlmostEqual(self.pattern.value_at("Vx", 50), 0.0)
        self.assertEqual(len(self.pattern.channel("Vx").edges), 2)

    def test_invert_is_digital_only(self):
        with self.assertRaises(PatternError):
            self.pattern.invert_channel("Vx")

    def test_round_trip_keeps_kind_and_voltage(self):
        self.pattern.add_edge("Vx", 10, 3.4)
        text = spec.dumps(self.pattern)
        result = spec.loads(text)
        self.assertTrue(result.ok, result.issues)
        self.assertEqual(result.pattern.channel("Vx").kind, "analog")
        self.assertAlmostEqual(result.pattern.value_at("Vx", 20), 3.4)
        self.assertEqual(result.pattern.to_dict(), self.pattern.to_dict())

    def test_document_version_two(self):
        self.assertEqual(self.pattern.to_dict()["version"], 2)
        payload = self.pattern.to_dict()
        payload["version"] = 1
        self.assertFalse(spec.load_document(payload).ok)


class AnalogCapabilityTest(unittest.TestCase):
    def test_presets_declare_both_kinds(self):
        self.assertEqual(MIXED.digital_count, 8)
        self.assertEqual(MIXED.analog_count, 4)
        self.assertEqual(LEVEL_GRID.analog_count, 0)

    def test_quantize_and_clamp(self):
        self.assertAlmostEqual(MIXED.quantize_voltage(3.14159), 3.14)
        self.assertAlmostEqual(MIXED.quantize_voltage(99.0), 10.0)
        self.assertAlmostEqual(MIXED.quantize_voltage(-99.0), -10.0)

    def test_range_violation_is_reported(self):
        pattern = MIXED.make_pattern()
        analog = pattern.channels_of("analog")[0]
        pattern.add_edge(analog.id, 10, 3.4)
        self.assertEqual(MIXED.check(pattern), [])
        pattern.set_initial_value(analog.id, 12.0)
        self.assertTrue(any("超出" in item for item in MIXED.check(pattern)))

    def test_off_grid_values_are_warned(self):
        pattern = MIXED.make_pattern()
        analog = pattern.channels_of("analog")[0]
        pattern.add_edge(analog.id, 10, 1.234)
        self.assertTrue(any("量化" in item for item in MIXED.warnings(pattern)))

    def test_edge_budget_and_window_limits(self):
        limited = Capability(name="t", unit_ps=1_000_000, digital_channel_ids=("A",),
                             max_edges_per_channel=1, max_window_ticks=500)
        pattern = limited.make_pattern(window=400)
        pattern.add_edge("A", 10, 1)
        pattern.add_edge("A", 20, 0)
        self.assertTrue(any("上限" in item for item in limited.check(pattern)))
        pattern.set_window(900)
        self.assertTrue(any("窗口" in item for item in limited.check(pattern)))


class ValidationTest(unittest.TestCase):
    def test_rejects_edge_at_zero(self):
        pattern = blank()
        with self.assertRaises(PatternError):
            pattern.add_edge("A", 0, 1)

    def test_rejects_edge_that_does_not_change_level(self):
        pattern = blank()
        with self.assertRaises(PatternError):
            pattern.add_edge("A", 10, 0)

    def test_rejects_duplicate_time(self):
        pattern = blank()
        pattern.add_edge("A", 10, 1)
        with self.assertRaises(PatternError):
            pattern.add_edge("A", 10, 0)

    def test_rejects_out_of_window(self):
        pattern = blank(window=50)
        with self.assertRaises(PatternError):
            pattern.add_edge("A", 60, 1)

    def test_issues_lists_problems(self):
        pattern = blank()
        pattern.add_edge("A", 10, 1)
        pattern.channels[0].edges[0].at = -5
        problems = pattern.issues()
        self.assertTrue(any("负" in item.message for item in problems))


class DocumentTest(unittest.TestCase):
    def test_round_trip(self):
        pattern = blank(window=120)
        pattern.add_edge("A", 10, 1)
        pattern.add_edge("A", 30, 0)
        pattern.add_edge("B", 40, 1, relative_to="A:1")
        pattern.add_note("A:0", "A:1")
        pattern.markers = [10, 30, 40]
        text = spec.dumps(pattern)
        result = spec.loads(text)
        self.assertTrue(result.ok, result.issues)
        self.assertEqual(result.pattern.to_dict(), pattern.to_dict())

    def test_unknown_key_is_a_warning(self):
        payload = blank().to_dict()
        payload["future_field"] = 1
        result = spec.load_document(payload)
        self.assertTrue(result.ok)
        self.assertTrue(any(item.severity == "warning" for item in result.issues))

    def test_rejects_bad_shapes(self):
        cases = []
        payload = blank().to_dict()
        payload["version"] = 99
        cases.append(payload)
        payload = blank().to_dict()
        payload["window"] = 0
        cases.append(payload)
        payload = blank().to_dict()
        payload["channels"][0]["edges"] = [{"id": "A:0", "level": 1}]
        cases.append(payload)
        payload = blank().to_dict()
        payload["channels"][0]["edges"] = [
            {"id": "A:0", "level": 1, "at": 5, "ref": "B:0", "delay": 1}]
        cases.append(payload)
        payload = blank().to_dict()
        payload["dimensions"] = [{"kind": "link", "a": "nope", "b": "nope"}]
        cases.append(payload)
        for payload in cases:
            with self.subTest(payload=json.dumps(payload)[:60]):
                self.assertFalse(spec.load_document(payload).ok)

    def test_duplicate_channel_ids_rejected(self):
        payload = blank().to_dict()
        payload["channels"].append(dict(payload["channels"][0]))
        self.assertFalse(spec.load_document(payload).ok)

    def test_next_index_recovers(self):
        payload = blank().to_dict()
        payload["channels"][0]["edges"] = [{"id": "A:7", "level": 1, "at": 5}]
        payload["channels"][0]["next_index"] = 0
        result = spec.load_document(payload)
        self.assertTrue(result.ok)
        self.assertEqual(result.pattern.channels[0].next_index, 8)

    def test_documentation_covers_format(self):
        text = spec.documentation()
        for key in ("timebase.unit_ps", "channels[].initial_value", "channels[].kind",
                    "edges[].value", "edges[].delay", "markers[]"):
            self.assertIn(key, text)


class CapabilityTest(unittest.TestCase):
    def test_presets_have_expected_shapes(self):
        self.assertEqual(LEVEL_GRID.channel_count, 24)
        self.assertEqual(EDGE_LIST.max_edges_per_channel, 8)
        self.assertEqual(SINGLE_EDGE.max_edges_per_channel, 1)

    def test_edge_budget_is_reported(self):
        pattern = blank(channels=("A",))
        pattern.add_edge("A", 10, 1)
        pattern.add_edge("A", 20, 0)
        problems = SINGLE_EDGE.check(pattern)
        self.assertTrue(any("上限" in item for item in problems))

    def test_unit_mismatch_is_reported(self):
        pattern = blank(unit_ps=1000)
        problems = LEVEL_GRID.check(pattern)
        self.assertTrue(any("时间单位" in item for item in problems))


if __name__ == "__main__":
    unittest.main()
