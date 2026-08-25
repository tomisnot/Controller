"""
sim/adapter_smoke_ps.py -- PulseStreamer adapter SIM_MODE smoke test

Tests:
1. PulseStreamerAdapter(sim=True): open() starts local JSON-RPC stub server
2. upload_sequence(...) -> stub records sequence data
3. start() -> stub running = True
4. stop() -> stub running = False
5. is_running() -> returns correct value after explicit start/stop
6. Sequence encoding aligns with pulse_streamer_jrpc.enc() format
7. Output C4C_SMOKE_RESULT=PASS

Usage:
    python -m sim.adapter_smoke_ps
"""

from __future__ import annotations

import base64
import os
import struct
import sys
import unittest

# Ensure project root in sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bridge.ports import PulseSequence
from devices.adapters.pulse_streamer import (
    PulseStreamerAdapter,
    _encode_sequence,
)
from sim.pulse_streamer_stub import PulseStreamerState


def _ok(msg):
    """Print test OK marker (ASCII-safe for Windows GBK)."""
    print(f"  [OK] {msg}")


class TestPulseStreamerAdapter(unittest.TestCase):
    """PulseStreamer adapter smoke test."""

    def setUp(self) -> None:
        self.adapter = PulseStreamerAdapter(sim=True)

    def tearDown(self) -> None:
        try:
            self.adapter.close()
        except Exception:
            pass

    def test_open_starts_stub_server(self) -> None:
        """open() -> local stub server started"""
        self.adapter.open()
        self.assertIsNotNone(self.adapter.stub_state)
        self.assertIsInstance(self.adapter.stub_state, PulseStreamerState)
        _ok("open() started local stub server")

    def test_status_before_open(self) -> None:
        """Before open, status().connected == False"""
        self.assertFalse(self.adapter.status().connected)
        _ok("Before open, connected == False")

    def test_status_after_open(self) -> None:
        """After open, status().connected == True"""
        self.adapter.open()
        self.assertTrue(self.adapter.status().connected)
        _ok("After open, connected == True")

    def test_upload_sequence(self) -> None:
        """upload_sequence(seq) -> stub records sequence"""
        self.adapter.open()
        seq = PulseSequence(
            pulses=[
                (0, 0x01, 0.0, 0.0),
                (1000, 0x03, 0.5, -0.3),
                (2000, 0x01, 0.0, 0.0),
            ],
            n_runs=1,
            final={"analog0": 0.0, "analog1": 0.0},
        )
        self.adapter.upload_sequence(seq)

        stub = self.adapter.stub_state
        self.assertTrue(self.adapter._sequence_uploaded)
        # _call_stub("stream") calls set_sequence() then start(),
        # which log as "setSequence" and "start" respectively
        log = stub.get_log()
        seq_logs = [e for e in log if e.get("method") == "setSequence"]
        self.assertGreater(len(seq_logs), 0, "stub should record setSequence call")
        _ok(f"upload_sequence(3 pulses) -> stub log: {len(seq_logs)} setSequence entries")

    def test_start_sets_running(self) -> None:
        """start() -> stub running = True"""
        self.adapter.open()
        seq = PulseSequence(
            pulses=[(0, 0x01, 0.0, 0.0), (1000, 0x03, 0.5, 0.0)],
            n_runs=1,
        )
        self.adapter.upload_sequence(seq)
        self.adapter.start()

        stub = self.adapter.stub_state
        status = stub.get_status()
        self.assertTrue(status.get("isRunning", False))
        _ok("start() -> stub isRunning == True")

    def test_stop_sets_not_running(self) -> None:
        """stop() -> stub running = False"""
        self.adapter.open()
        seq = PulseSequence(
            pulses=[(0, 0x01, 0.0, 0.0), (1000, 0x03, 0.5, 0.0)],
            n_runs=1,
        )
        self.adapter.upload_sequence(seq)
        self.adapter.start()
        self.adapter.stop()

        stub = self.adapter.stub_state
        status = stub.get_status()
        self.assertFalse(status.get("isRunning", True))
        _ok("stop() -> stub isRunning == False")

    def test_is_running_roundtrip(self) -> None:
        """is_running() returns correct value after explicit start/stop"""
        self.adapter.open()
        seq = PulseSequence(
            pulses=[(0, 0x01, 0.0, 0.0)],
            n_runs=1,
        )
        self.adapter.upload_sequence(seq)

        # After upload_sequence, _call_stub("stream") calls start() on the stub.
        # Reset running state by halting the stub directly.
        self.adapter.stub_state.halt()
        self.adapter._running = False

        # Now is_running should be False
        self.assertFalse(self.adapter.is_running())

        # After start
        self.adapter.start()
        self.assertTrue(self.adapter.is_running())

        # After stop
        self.adapter.stop()
        self.assertFalse(self.adapter.is_running())
        _ok("is_running() state toggle correct")

    def test_empty_sequence_rejected(self) -> None:
        """upload_sequence(empty) -> ValueError"""
        self.adapter.open()
        empty_seq = PulseSequence(pulses=[])
        with self.assertRaises(ValueError):
            self.adapter.upload_sequence(empty_seq)
        _ok("upload_sequence(empty) -> ValueError")

    def test_name(self) -> None:
        """name property == 'PulseStreamer'"""
        self.assertEqual(self.adapter.name, "PulseStreamer")
        _ok("PulseStreamer name == 'PulseStreamer'")

    def test_idempotent_open(self) -> None:
        """open() idempotent: calling twice doesn't raise"""
        self.adapter.open()
        self.adapter.open()  # should not raise
        _ok("open() idempotent")


class TestSequenceEncoding(unittest.TestCase):
    """Sequence base64 encoding test (aligns with pulse_streamer_jrpc.enc).

    Struct format: >IBhh per pulse
    I = uint32 (4 bytes), B = uint8 (1 byte), h = int16 (2 bytes), h = int16 (2 bytes)
    Total = 9 bytes per pulse
    """

    def test_encode_single_pulse(self) -> None:
        """Single pulse encoding: (0, 1, 0.0, 0.0)"""
        pulses = [(0, 1, 0.0, 0.0)]
        b64 = _encode_sequence(pulses)
        data = base64.b64decode(b64)
        self.assertEqual(len(data), 9)  # IBhh = 4+1+2+2 = 9 bytes
        _ok(f"Single pulse encoding -> {len(data)} bytes")

    def test_encode_multiple_pulses(self) -> None:
        """Multi-pulse encoding: 3 pulses"""
        pulses = [
            (0, 0x01, 0.0, 0.0),
            (1000, 0x03, 0.5, -0.3),
            (2000, 0x07, 1.0, -1.0),
        ]
        b64 = _encode_sequence(pulses)
        data = base64.b64decode(b64)
        self.assertEqual(len(data), 27)  # 3 * 9 bytes
        _ok(f"3-pulse encoding -> {len(data)} bytes")

    def test_encode_analog_scaling(self) -> None:
        """Analog channel +/- 0.5V -> int16 scaling

        0x7FFF = 32767
        0.5 * 32767 = 16383.5 -> round() = 16384
        -0.5 * 32767 = -16383.5 -> round() = -16384
        """
        pulses = [(0, 0, 0.5, -0.5)]
        b64 = _encode_sequence(pulses)
        data = base64.b64decode(b64)
        t, mask, a0, a1 = struct.unpack(">IBhh", data)
        self.assertEqual(t, 0)
        self.assertEqual(mask, 0)
        # 0.5 * 0x7FFF = 16383.5 -> rounds to 16384
        self.assertEqual(a0, 16384)
        self.assertEqual(a1, -16384)
        _ok(f"analog scaling: 0.5V -> {a0}, -0.5V -> {a1}")

    def test_encode_empty(self) -> None:
        """Empty sequence encoding -> empty base64"""
        b64 = _encode_sequence([])
        self.assertEqual(b64, "")
        _ok("Empty sequence encoding -> ''")


def main() -> None:
    print("=" * 70)
    print("C4c PulseStreamer Adapter Smoke Test (SIM_MODE)")
    print("=" * 70)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    suite.addTests(loader.loadTestsFromTestCase(TestPulseStreamerAdapter))
    suite.addTests(loader.loadTestsFromTestCase(TestSequenceEncoding))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print()
    if result.wasSuccessful():
        print("C4C_SMOKE_RESULT=PASS")
        print("[PASS] PulseStreamer adapter smoke tests all passed")
    else:
        print("C4C_SMOKE_RESULT=FAIL")
        print(f"[FAIL] {len(result.failures)} failures, {len(result.errors)} errors")

    print("=" * 70)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
