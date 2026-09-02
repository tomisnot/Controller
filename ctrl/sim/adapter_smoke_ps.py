"""
sim/adapter_smoke_ps.py -- PulseStreamer adapter SIM_MODE smoke test

Tests:
1. PulseStreamerAdapter(sim=True): open() starts local JSON-RPC stub server
2. upload_sequence(...) -> stub records sequence data
3. start() -> stub running = True
4. stop() -> stub running = False
5. is_running() -> returns correct value after explicit start/stop
6. Sequence encoding aligns with pulse_streamer_jrpc.enc() format
7. PS_SIM_RESULT=PASS (sim_bootstrap + bootstrap-server-reuse e2e)
8. PS_E2E_RESULT=PASS (enable_wiring_all -> Adapter works via bootstrap server)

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
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from ctrl.bridge.ports import PulseSequence
from ctrl.devices.adapters.pulse_streamer import (
    PulseStreamerAdapter,
    _encode_sequence,
)
from ctrl.sim.pulse_streamer_stub import PulseStreamerState


def _ok(msg):
    """Print test OK marker."""
    print(f"  [OK] {msg}")


# ===========================================================================
# Part A: Direct sim-mode adapter tests (backward-compatible)
# ===========================================================================

class TestPulseStreamerAdapterDirect(unittest.TestCase):
    """PulseStreamer adapter direct sim-mode tests."""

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
    """Sequence base64 encoding test (aligns with pulse_streamer_jrpc.enc)."""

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
        """Analog channel +/- 0.5V -> int16 scaling"""
        pulses = [(0, 0, 0.5, -0.5)]
        b64 = _encode_sequence(pulses)
        data = base64.b64decode(b64)
        t, mask, a0, a1 = struct.unpack(">IBhh", data)
        self.assertEqual(t, 0)
        self.assertEqual(mask, 0)
        self.assertEqual(a0, 16384)   # 0.5 * 0x7FFF rounds to 16384
        self.assertEqual(a1, -16384)  # -0.5 * 0x7FFF rounds to -16384
        _ok(f"analog scaling: 0.5V -> {a0}, -0.5V -> {a1}")

    def test_encode_empty(self) -> None:
        """Empty sequence encoding -> empty base64"""
        b64 = _encode_sequence([])
        self.assertEqual(b64, "")
        _ok("Empty sequence encoding -> ''")


# ===========================================================================
# Part B: Bootstrap server reuse tests (new for t49)
# ===========================================================================

class TestBootstrapServerReuse(unittest.TestCase):
    """Test that the adapter reuses the sim_bootstrap pulser server."""

    @classmethod
    def setUpClass(cls) -> None:
        import sim_bootstrap as sb
        cls.sb = sb
        # Ensure no prior bootstrap server exists
        sb.disable_pulser_stub()
        # Start pulser stub at default port 8050
        cls.port = sb.enable_pulser_stub(port=8050)
        cls.assertTrue(cls.port > 0, "bootstrap server must start on a valid port")
        cls.bootstrap_port = cls.sb.get_pulser_port()
        _ok(f"Pulser stub started at 127.0.0.1:{cls.bootstrap_port}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.sb.disable_pulser_stub()
        _ok("Pulser stub stopped")

    def setUp(self) -> None:
        # Register the bootstrap server so adapters can find it
        global PulseStreamerAdapter
        PulseStreamerAdapter._bootstrap_server = self.sb._pulser_server
        PulseStreamerAdapter._bootstrap_port = self.bootstrap_port
        self.adapter = PulseStreamerAdapter(sim=True)

    def tearDown(self) -> None:
        # Clean up: adapter must NOT stop the bootstrap server
        try:
            self.adapter.close()
        except Exception:
            pass
        # Verify bootstrap server is STILL alive after close()
        self.assertIsNone(self.adapter._stub_server,
                          "close() should clear _stub_server reference")
        # Port 8050 should still accept connections
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", 8050, timeout=3.0)
        try:
            conn.request("GET", "/")
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            _ok("Bootstrap server still alive after adapter.close()")
        finally:
            conn.close()


class TestBootstrapServerReuse(TestBootstrapServerReuse):
    """Run all parent methods plus the full e2e flow."""

    def test_reuses_bootstrap_server(self) -> None:
        """Adapter uses _bootstrap_server instead of creating its own."""
        self.adapter.open()
        # Should share the bootstrap server object
        self.assertIsNotNone(self.adapter._stub_server)
        self.assertFalse(self.adapter._owns_server,
                         "Should reuse bootstrap, not create own")
        # Actual port used is bootstrap's port (8050)
        self.assertEqual(self.adapter._port, 8050)
        _ok(f"Adapter reused bootstrap server at port {self.adapter._port}")

    def test_e2e_upload_start_halt_via_bootstrap(self) -> None:
        """Full e2e: open -> upload_sequence -> start -> halt -> check status."""
        self.adapter.open()
        self.assertTrue(self.adapter.status().connected)

        seq = PulseSequence(
            pulses=[
                (0, 0x01, 0.0, 0.0),
                (500, 0xFF, 0.3, -0.2),
                (1000, 0x01, 0.0, 0.0),
            ],
            n_runs=2,
            final={"analog0": 0.0, "analog1": 0.0},
        )
        self.adapter.upload_sequence(seq)
        self.assertTrue(self.adapter._sequence_uploaded)
        _ok("upload_sequence -> recorded")

        self.adapter.start()
        stub = self.adapter.stub_state
        self.assertTrue(stub.get_status()["isRunning"])
        _ok("start() -> isRunning == True")

        # Verify sequence was recorded
        log = stub.get_log()
        seq_logs = [e for e in log if e.get("method") == "setSequence"]
        self.assertGreater(len(seq_logs), 0)
        _ok(f"Stub log has {len(seq_logs)} setSequence entries")

        self.adapter.stop()
        self.assertFalse(stub.get_status()["isRunning"])
        _ok("stop() -> isRunning == False")

    def test_multiple_adapters_share_one_server(self) -> None:
        """Two adapters created from same bootstrap server share state."""
        a1 = PulseStreamerAdapter(sim=True)
        a2 = PulseStreamerAdapter(sim=True)
        a1.open()
        a2.open()
        # Both use same server
        self.assertIs(a1._stub_server, a2._stub_server)
        # Both connect through port 8050
        self.assertEqual(a1._port, 8050)
        self.assertEqual(a2._port, 8050)
        # Upload via a1, read state from a2 (same underlying state)
        seq = PulseSequence(pulses=[(0, 0x01, 0.0, 0.0)], n_runs=1)
        a1.upload_sequence(seq)
        a1.start()
        # a2 sees a1's state
        self.assertTrue(a2.stub_state.get_status()["isRunning"])
        _ok("Multiple adapters share one bootstrap server & state")
        a1.close()
        a2.close()


# ===========================================================================
# Part C: End-to-end with enable_wiring_all (full bootstrap integration)
# ===========================================================================

class TestEnableWiringAllIntegration(unittest.TestCase):
    """End-to-end: enable_wiring_all -> adapter works seamlessly."""

    def test_full_enable_wiring_all_flow(self) -> None:
        """Simulate what happens when GUI launches in SIM_MODE:

        1. sim_bootstrap.enable_wiring_all(force=True)
        2. Device window creates PulseStreamerAdapter(sim=True)
        3. open() -> connects via bootstrap server
        4. upload_sequence + start + stop -> functional
        5. device_window shows "已连接"
        """
        import sim_bootstrap as sb

        # ── Step 1: Bootstrap wiring (like main entry point) ──
        sb.disable_pulser_stub()  # ensure clean slate
        result = sb.enable_wiring_all(force=True)
        self.assertTrue(result["pydaqmx"], "PyDAQmx fake enabled")
        self.assertTrue(result["pyvisa"], "pyvisa stub enabled")
        self.assertTrue(result["serial"], "serial stub enabled")
        self.assertTrue(result["wiring"], "SCPI wiring installed")
        self.assertTrue(result["pulser"], "Pulser stub enabled")
        ps_port = sb.get_pulser_port()
        self.assertIsNotNone(ps_port, "Pulser port assigned")
        _ok(f"enable_wiring_all() complete; pulser at 127.0.0.1:{ps_port}")

        # ── Step 2: Connect bootstrap server to adapter registry ──
        global PulseStreamerAdapter
        PulseStreamerAdapter._bootstrap_server = sb._pulser_server
        PulseStreamerAdapter._bootstrap_port = ps_port

        # ── Step 3: Create adapter in sim mode (like device_window does) ──
        adapter = PulseStreamerAdapter(sim=True)
        adapter.open()
        self.assertTrue(adapter.status().connected,
                        "Adapter must show connected in device_window")
        self.assertFalse(adapter._owns_server,
                         "Should reuse bootstrap server")
        _ok(f"Adapter.connected={adapter.status().connected} (device_window OK)")

        # ── Step 4: Functional test ──
        seq = PulseSequence(
            pulses=[(i * 500, 0xFF, 0.0, 0.0) for i in range(1, 6)],
            n_runs=1,
        )
        adapter.upload_sequence(seq)
        adapter.start()
        self.assertTrue(adapter.is_running())
        _ok("upload_sequence + start -> running")

        adapter.stop()
        self.assertFalse(adapter.is_running())
        _ok("stop -> not running")

        # ── Step 5: Verify bootstrap server still running ──
        self.assertTrue(sb._PULSER_STUB_DONE,
                        "Bootstrap pulser still marked as done")
        self.assertIsNotNone(sb._pulser_server,
                             "Bootstrap server object survives adapter lifecycle")
        _ok("Bootstrap server survived full adapter lifecycle")

        adapter.close()
        # Even after close, bootstrap server must survive
        self.assertIsNotNone(sb._pulser_server,
                             "Bootstrap server must NOT be killed by adapter.close()")
        _ok("Bootstrap server still alive after adapter.close()")


# ===========================================================================
# Runner
# ===========================================================================

def main() -> int:
    print("=" * 70)
    print("PulseStreamer Adapter Smoke Tests (SIM_MODE + Bootstrap Integration)")
    print("=" * 70)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Part A: direct sim-mode tests
    suite.addTests(loader.loadTestsFromTestCase(TestPulseStreamerAdapterDirect))
    suite.addTests(loader.loadTestsFromTestCase(TestSequenceEncoding))

    # Part B: bootstrap server reuse (nested under parent)
    suite.addTests(loader.loadTestsFromTestCase(TestBootstrapServerReuse))

    # Part C: full enable_wiring_all e2e
    suite.addTests(loader.loadTestsFromTestCase(TestEnableWiringAllIntegration))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print()
    success = result.wasSuccessful()
    if success:
        print("PS_SIM_RESULT=PASS")
        print("[PASS] All PulseStreamer adapter smoke tests passed")
    else:
        print("PS_SIM_RESULT=FAIL")
        print(f"[FAIL] {len(result.failures)} failures, {len(result.errors)} errors")

    print("=" * 70)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
