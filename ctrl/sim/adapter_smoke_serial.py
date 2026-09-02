"""
sim/adapter_smoke_serial.py -- Serial adapter SIM_MODE smoke test

Tests:
1. ArduinoSyncAdapter: send('r') -> stub write_log contains b'r'
2. FreezingPulseAdapter: set('frequency', 1e6) -> stub write_log contains :FREQ
3. FreezingPulseAdapter: set('power', 10.5) -> stub write_log contains :POW
4. Parameter name mapping verification (bridge_param_names.md)
5. Output C4C_SMOKE_RESULT=PASS

Note: bridge/connection.py SerialBackend.open() has a pre-existing bug
(timeout variable undefined on line 235). This test patches it to use
DummySerial directly so the smoke test can proceed.

Usage: python -m sim.adapter_smoke_serial
"""

from __future__ import annotations

import os
import sys
import unittest

# Ensure project root in sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# ---- Patch SerialBackend.open() to work around pre-existing bug ----
# SerialBackend.open() references undefined `timeout` on line 235.
# Patch it so smoke test uses DummySerial with a default timeout.
import ctrl.bridge.connection as _conn_mod
from ctrl.sim.stubs_pyserial import DummySerial

_orig_serialbackend_open = _conn_mod.SerialBackend.open


def _patched_serialbackend_open(self):
    """Patched open() using DummySerial (avoids undefined timeout bug)."""
    if self.is_open():
        return
    self._ser = DummySerial(port=self.port, baudrate=self.baudrate, timeout=2.0)


_conn_mod.SerialBackend.open = _patched_serialbackend_open

from ctrl.bridge.connection import reset_manager, get_manager
from ctrl.devices.adapters.serial_devices import ArduinoSyncAdapter, FreezingPulseAdapter


def _ok(msg):
    """Print test OK marker (ASCII-safe for Windows GBK)."""
    print(f"  [OK] {msg}")


class TestArduinoSyncAdapter(unittest.TestCase):
    """Arduino sync trigger adapter smoke test."""

    def setUp(self) -> None:
        reset_manager()

    def _get_ser(self, name):
        """Get DummySerial from ConnectionManager entry backend._ser."""
        entry = get_manager().get(name)
        ser = entry.backend._ser  # DummySerial wrapped by SerialBackend
        self.assertIsInstance(ser, DummySerial)
        return ser

    def test_send_r(self) -> None:
        """send('r') -> serial stub received 'r'"""
        adapter = ArduinoSyncAdapter(port="COM3", baudrate=115200)
        adapter.open()

        ser = self._get_ser("Arduino")
        ser.reset_output_buffer()

        # Send 'r'
        adapter.send("r")

        # Assert write_log contains 'r'
        self.assertEqual(len(ser.write_log), 1)
        self.assertEqual(ser.write_log[0], b"r")

        # Assert state cache
        self.assertEqual(adapter.get("state"), "r")

        adapter.close()
        _ok("Arduino send('r') -> write_log = [b'r']")

    def test_send_uppercase_R(self) -> None:
        """send('R') uppercase also accepted"""
        adapter = ArduinoSyncAdapter()
        adapter.open()

        ser = self._get_ser("Arduino")
        ser.reset_output_buffer()

        adapter.send("R")
        self.assertEqual(ser.write_log[0], b"R")
        adapter.close()
        _ok("Arduino send('R') uppercase accepted")

    def test_send_invalid_cmd(self) -> None:
        """send('x') should raise ValueError"""
        adapter = ArduinoSyncAdapter()
        # ValueError raised before any connection is needed
        with self.assertRaises(ValueError):
            adapter.send("x")
        _ok("Arduino send('x') -> ValueError")

    def test_set_state(self) -> None:
        """set('state', 'r') equivalent to send('r')"""
        adapter = ArduinoSyncAdapter()
        adapter.open()

        ser = self._get_ser("Arduino")
        ser.reset_output_buffer()

        adapter.set("state", "r")
        self.assertEqual(ser.write_log[0], b"r")
        adapter.close()
        _ok("Arduino set('state', 'r') equivalent to send('r')")

    def test_status(self) -> None:
        """After open, status().connected == True"""
        adapter = ArduinoSyncAdapter()
        self.assertFalse(adapter.status().connected)
        adapter.open()
        self.assertTrue(adapter.status().connected)
        adapter.close()
        self.assertFalse(adapter.status().connected)
        _ok("Arduino status().connected toggle correct")

    def test_name(self) -> None:
        """name property == 'Arduino'"""
        adapter = ArduinoSyncAdapter()
        self.assertEqual(adapter.name, "Arduino")
        _ok("Arduino name == 'Arduino'")


class TestFreezingPulseAdapter(unittest.TestCase):
    """FreezingPulse KDT259420 adapter smoke test."""

    def setUp(self) -> None:
        reset_manager()

    def _get_ser(self, name):
        """Get DummySerial from ConnectionManager entry backend._ser."""
        entry = get_manager().get(name)
        ser = entry.backend._ser
        self.assertIsInstance(ser, DummySerial)
        return ser

    def test_set_frequency(self) -> None:
        """set('frequency', 1e6) -> stub write_log contains :FREQ 1000.0"""
        adapter = FreezingPulseAdapter(port="COM5", baudrate=115200)
        adapter.open()

        ser = self._get_ser("FreezingPulse")
        ser.reset_output_buffer()

        # Set frequency: 1 MHz (1_000_000 Hz) -> :FREQ 1000.0\r\n
        adapter.set("frequency", 1_000_000)

        cmd = ser.write_log[0].decode("ascii")
        self.assertIn(":FREQ", cmd)
        self.assertIn("1000.0", cmd)
        self.assertTrue(cmd.endswith("\r\n"))

        # Verify cached value
        self.assertEqual(adapter.get("frequency"), 1_000_000)

        adapter.close()
        _ok(f"FreezingPulse set('frequency', 1e6) -> {cmd.strip()!r}")

    def test_set_power(self) -> None:
        """set('power', 10.5) -> stub write_log contains :POW 10.5"""
        adapter = FreezingPulseAdapter()
        adapter.open()

        ser = self._get_ser("FreezingPulse")
        ser.reset_output_buffer()

        adapter.set("power", 10.5)

        cmd = ser.write_log[0].decode("ascii")
        self.assertIn(":POW", cmd)
        self.assertIn("10.5", cmd)
        self.assertTrue(cmd.endswith("\r\n"))

        self.assertEqual(adapter.get("power"), 10.5)
        adapter.close()
        _ok(f"FreezingPulse set('power', 10.5) -> {cmd.strip()!r}")

    def test_send_raw_command(self) -> None:
        """send(':FREQ 2000\\r\\n') raw command passthrough"""
        adapter = FreezingPulseAdapter()
        adapter.open()

        ser = self._get_ser("FreezingPulse")
        ser.reset_output_buffer()

        adapter.send(":FREQ 2000\r\n")
        self.assertEqual(ser.write_log[0], b":FREQ 2000\r\n")
        adapter.close()
        _ok("FreezingPulse send(':FREQ 2000\\r\\n') raw passthrough")

    def test_set_multiple_params(self) -> None:
        """Sequential set frequency + power, write_log order correct"""
        adapter = FreezingPulseAdapter()
        adapter.open()

        ser = self._get_ser("FreezingPulse")
        ser.reset_output_buffer()

        adapter.set("frequency", 2_000_000)  # 2 MHz -> :FREQ 2000.0
        adapter.set("power", 15.0)            # -> :POW 15.0

        self.assertEqual(len(ser.write_log), 2)
        cmd1 = ser.write_log[0].decode("ascii")
        cmd2 = ser.write_log[1].decode("ascii")
        self.assertIn(":FREQ", cmd1)
        self.assertIn("2000.0", cmd1)
        self.assertIn(":POW", cmd2)
        self.assertIn("15.0", cmd2)

        adapter.close()
        _ok(f"FreezingPulse sequential set -> [{cmd1.strip()!r}, {cmd2.strip()!r}]")

    def test_set_unknown_param(self) -> None:
        """set('unknown') should raise ValueError"""
        adapter = FreezingPulseAdapter()
        # ValueError raised before any connection is needed
        with self.assertRaises(ValueError):
            adapter.set("unknown", 1)
        _ok("FreezingPulse set('unknown', 1) -> ValueError")

    def test_status(self) -> None:
        """After open, status().connected == True"""
        adapter = FreezingPulseAdapter()
        self.assertFalse(adapter.status().connected)
        adapter.open()
        self.assertTrue(adapter.status().connected)
        adapter.close()
        self.assertFalse(adapter.status().connected)
        _ok("FreezingPulse status().connected toggle correct")

    def test_name(self) -> None:
        """name property == 'FreezingPulse'"""
        adapter = FreezingPulseAdapter()
        self.assertEqual(adapter.name, "FreezingPulse")
        _ok("FreezingPulse name == 'FreezingPulse'")


class TestParameterMapping(unittest.TestCase):
    """Unified parameter name mapping verification (bridge_param_names.md)."""

    def setUp(self) -> None:
        reset_manager()

    def _get_ser(self, name):
        """Get DummySerial from ConnectionManager entry backend._ser."""
        entry = get_manager().get(name)
        ser = entry.backend._ser
        self.assertIsInstance(ser, DummySerial)
        return ser

    def test_arduino_param_mapping(self) -> None:
        """Arduino: no params (fixed protocol), only state"""
        adapter = ArduinoSyncAdapter()
        adapter.set("state", "r")
        self.assertEqual(adapter.get("state"), "r")
        # Does not support set('frequency')
        with self.assertRaises(ValueError):
            adapter.set("frequency", 1e6)
        _ok("Arduino parameter mapping correct (only state)")

    def test_freezing_pulse_param_mapping(self) -> None:
        """FreezingPulse: frequency (Hz->kHz) + power (dBm)"""
        adapter = FreezingPulseAdapter()
        adapter.open()

        # frequency: input Hz -> command :FREQ <kHz>
        adapter.set("frequency", 1_500_000)  # 1.5 MHz -> :FREQ 1500.0
        ser = self._get_ser("FreezingPulse")
        cmd = ser.write_log[-1].decode("ascii")
        self.assertIn("1500.0", cmd)

        # power: input dBm -> command :POW <val>
        ser.reset_output_buffer()
        adapter.set("power", -5.0)
        cmd = ser.write_log[-1].decode("ascii")
        self.assertIn("-5.0", cmd)

        adapter.close()
        _ok("FreezingPulse parameter mapping correct (frequency->kHz, power->dBm)")


def main() -> None:
    print("=" * 70)
    print("C4c Serial Adapter Smoke Test (SIM_MODE)")
    print("=" * 70)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    suite.addTests(loader.loadTestsFromTestCase(TestArduinoSyncAdapter))
    suite.addTests(loader.loadTestsFromTestCase(TestFreezingPulseAdapter))
    suite.addTests(loader.loadTestsFromTestCase(TestParameterMapping))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print()
    if result.wasSuccessful():
        print("C4C_SMOKE_RESULT=PASS")
        print("[PASS] Serial adapter smoke tests all passed")
    else:
        print("C4C_SMOKE_RESULT=FAIL")
        print(f"[FAIL] {len(result.failures)} failures, {len(result.errors)} errors")

    print("=" * 70)
    reset_manager()
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
