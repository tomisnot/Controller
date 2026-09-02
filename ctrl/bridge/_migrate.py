"""
bridge/_migrate.py — configInstru → DeviceBridge 迁移辅助

使用方式（在 ThreadRunExperiment16 中）：
    from ctrl.bridge._migrate import get_migrator
    migrator = get_migrator()
    ...
    self._migrator.config("Blue Frequency", 1420.0)   # MHz → bridge.set("frequency", 1420e6, "Hz")
    self._migrator.config("RB1 amp", 200)             # mV → bridge.set("power", 200, "mV")

unit_hint 转换规则（旧代码 paramInstru 值 → bridge.set() 值）：
  "MHz_Hz"   : val_MHz * 1e6  → bridge param Hz
  "mV_Vpp"   : val_mV / 1000  → bridge power Vpp（adapter 默认 Vpp，'mV' 覆盖）
  "Hz"       : val_Hz         → bridge param Hz（不变）
  "dBm"      : val_dBm        → bridge param dBm（不变）
  "mV"       : val_mV         → bridge offset/offset param，adapter 默认 mV
  "kHz_Hz"   : val_kHz*1000   → bridge frequency Hz
  "mV_offset": val_int        → AddressingXY offset_x/y，adapter 乘 1e-6
  "skip"     : 不迁移，保留旧函数
  "raw"      : raw_value 直接发送（unit_hint="raw" 时 bridge_param=原始命令模板字符串）

[MIGRATE-LATER] 标记的 key：adapter 暂不支持，保留旧函数调用。
"""

from __future__ import annotations

import sys as _sys, os as _os
from typing import Dict, Optional, Tuple, Union

# Ensure project root on sys.path
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT not in _sys.path:
    _sys.path.insert(0, _ROOT)

from ctrl.bridge.core import get_bridge


# ---------------------------------------------------------------------------
# paramInstru key → (device_name, bridge_param, unit_hint)
# ---------------------------------------------------------------------------

# _PARAM_MAP entry formats:
#   ("device_name", "bridge_param", "unit_hint")  — 标准参数
#   ("device_name", "C1:MDWV HFRQ,{val}Hz", "raw") — 原始 SCPI 命令（val 不转换直接嵌入）
#   None                                          — [MIGRATE-LATER] / skip
#   "FSK_CARRIER"                                 — RB1Adapter.set_fsk_sequence() (t51)
#   "FSK_HOP"                                     — RB1Adapter.set_hop_freq() (t51)
#   其他字符串                                     — generic COMPOSITE（待扩展）

_PARAM_MAP: Dict[str, Union[Tuple[str, str, str], None, str]] = {
    # --- EOM（freq: MHz→Hz, power: dBm）---
    "Blue Frequency":     ("BlueEOM",        "frequency", "MHz_Hz"),
    "Blue amplitude":     ("BlueEOM",        "power",     "dBm"),
    "Red Frequency":      ("RedEOM",         "frequency", "MHz_Hz"),
    "Red amplitude":      ("RedEOM",         "power",     "dBm"),

    # --- MW（freq: MHz→Hz）---
    "MW Generator 1":  ("MWGenerator_1",  "frequency", "MHz_Hz"),
    "MW Generator 2":  ("MWGenerator_2",  "frequency", "MHz_Hz"),
    "MW Carrier":      ("MWCarrier",      "frequency", "MHz_Hz"),

    # --- AWG ---
    "AWG Generator":   ("AWGGenerator",   "frequency", "MHz_Hz"),

    # --- Electrode: Vx/Vy/Vz（mV）and 8×offset（mV）---
    # ElectrodeAdapter offset param 默认单位 mV → 直接传 mV 值，adapter 内部 mV→V
    "Vx":              ("V100",           "offset",    "mV"),
    "Vy":              ("V010",           "offset",    "mV"),
    "Vz":              ("V001",           "offset",    "mV"),
    "V1offset(V001)": ("V001",           "offset",    "mV"),
    "V2offset(V011)": ("V011",           "offset",    "mV"),
    "V3offset(V000)": ("V000",           "offset",    "mV"),
    "V4offset(V010)": ("V010",           "offset",    "mV"),
    "V5offset(V100)": ("V100",           "offset",    "mV"),
    "V6offset(V110)": ("V110",           "offset",    "mV"),
    "V7offset(V101)": ("V101",           "offset",    "mV"),
    "V8offset(V111)": ("V111",           "offset",    "mV"),

    # --- Raman ---
    "Raman frequency": ("RamanEOM",      "frequency", "MHz_Hz"),
    # Raman modulation: adapter 支持 "modulation" ON/OFF → :SOUR:AM:STATe ON|OFF
    # NOTE: RamanEOMAdapter 端口 2000（旧代码 5025 是预存 bug，从未被调用）
    # [HW-ONLY] 真机验证：RamanEOM 端口 2000，modulation 命令是否生效
    "Raman modulation": ("RamanEOM",      "modulation", ""),
    "Raman amplitude": ("RamanEOM",      "power",     "dBm"),
    "Raman":           "COMPOSITE",       # 调用两次：RamanEOM.frequency + RamanEOM.power

    # --- RF signal generators (C4e1 + C4e2) ---
    # frequency: paramInstru = MHz → adapter needs Hz → unit_hint = "MHz_Hz"
    # amplitude: paramInstru = mV → adapter needs Vpp → unit_hint = "mV_Vpp"
    "840 trap AOM(amp)":       ("TrapRF",          "amplitude", "mV_Vpp"),
    "840 trap FRE":            ("TrapRF",          "frequency", "MHz_Hz"),
    "moving tweezer AOM(amp)": ("MovingTweezer",   "amplitude", "mV_Vpp"),
    "moving tweezer FRE":      ("MovingTweezer",   "frequency", "MHz_Hz"),
    "coolmot AOM(amp)":        ("CoolmotAOM",      "amplitude", "mV_Vpp"),
    "coolmot FRE":              ("CoolmotAOM",      "frequency", "MHz_Hz"),
    "coolpush AOM(amp)":       ("CoolpushAOM",     "amplitude", "mV_Vpp"),
    "coolpush FRE":            ("CoolpushAOM",     "frequency", "MHz_Hz"),
    "repump AOM(amp)":         ("Repump",          "amplitude", "mV_Vpp"),
    "repump FRE":              ("Repump",          "frequency", "MHz_Hz"),
    "raman_repump AOM(amp)":   ("RamanRepump",     "amplitude", "mV_Vpp"),
    "raman_repump FRE":        ("RamanRepump",     "frequency", "MHz_Hz"),
    "Push for OP fre":         ("PushOP",          "frequency", "MHz_Hz"),
    "Push for OP amp":         ("PushOP",          "amplitude", "mV_Vpp"),
    "Optical Pumping fre":    ("OpticalPumpingRF","frequency", "MHz_Hz"),
    # OPAdapter supports "power" not "amplitude" (siglent_sdg_md command table)
    "Optical Pumping amp":    ("OpticalPumpingRF","power",     "mV_Vpp"),

    # --- RB1（FSK）---
    # configRB1fre: paramInstru=MHz → Hz
    "RB1 fre":        ("RB1",          "frequency", "MHz_Hz"),
    # RB1Adapter uses siglent_sdg_md; supports "power" not "amplitude"
    "RB1 amp":        ("RB1",          "power",     "mV_Vpp"),
    # configRB1FSK_fre1: carrier freq → full 5-step FSK sequence
    # t51: COMPOSITE sends 5 commands via RB1Adapter.set_fsk_sequence()
    # raw_value = carrier_freq(MHz), hop = 100MHz (旧代码默认值)
    "RB1 FSK carrier": "FSK_CARRIER",
    # configRB1FSK_fre2: hop freq → MDWV HFRQ + FSK_SRC,EXT + STATE,ON
    # t51: COMPOSITE sends 3 commands via RB1Adapter.set_hop_freq()
    # raw_value = hop_freq(MHz)
    "RB1 FSK hop":    "FSK_HOP",

    # --- RB2 / RB3 ---
    "RB2 fre":        ("RB2",          "frequency", "MHz_Hz"),
    # RB2Adapter uses siglent_sdg; supports "power" not "amplitude"
    "RB2 amp":        ("RB2",          "power",     "mV_Vpp"),
    "RB3 fre":        ("RB3",          "frequency", "MHz_Hz"),
    "RB3 amp":        ("RB3",          "power",     "mV_Vpp"),

    # --- Addressing ---
    # AddressingXY adapter 自动乘 1e-6（旧代码同）
    "Addressing offset_x": ("AddressingXY", "offset_x", "mV_offset"),
    "Addressing offset_y": ("AddressingXY", "offset_y", "mV_offset"),

    # --- FreezingPulse ---
    # frequency: old=val_MHz*1000 → kHz；adapter 收 Hz，自动 *1e-3 → kHz
    "freezing pulse freq": ("FreezingPulse", "frequency", "kHz_Hz"),
    "freezing pulse amp":  ("FreezingPulse", "power",     "dBm"),

    # --- Not in dispatch (code exists but never called) ---
    "Addressing fre":  None,   # never dispatched
    "Addressing amp":  None,   # never dispatched
    # --- Rydberg (all commented out in configInstru) ---
    "Rydberg Blue fre": None,
    "Rydberg Blue amp": None,
    "Rydberg Red fre":  None,
    "Rydberg Redg amp": None,
}


# ---------------------------------------------------------------------------
# 单位转换
# ---------------------------------------------------------------------------

def _convert(value: float, unit_hint: str) -> float:
    """Apply unit conversion before calling bridge.set()."""
    if unit_hint == "MHz_Hz":
        return float(value) * 1e6
    if unit_hint == "mV_Vpp":
        return float(value) / 1000.0
    if unit_hint == "kHz_Hz":
        return float(value) * 1000.0
    if unit_hint in ("Hz", "dBm", "mV", "mV_offset"):
        return float(value)
    if unit_hint == "skip":
        raise ValueError(f"Cannot migrate key with unit_hint='skip'")
    if unit_hint == "raw":
        raise ValueError("raw unit_hint should be handled in config(), not _convert()")
    return float(value)


# ---------------------------------------------------------------------------
# Migrator
# ---------------------------------------------------------------------------

class _Migrator:
    """Thread-safe bridge migrator for configInstru.

    Usage in ThreadRunExperiment16:
        self._migrator = get_migrator()
        self._migrator.config("Blue Frequency", 1420.0)   # MHz → 1.42e9 Hz
        self._migrator.config("RB1 amp", 200)              # mV → 0.2 Vpp
    """

    __slots__ = ("_bridge", "_cache", "_lock")

    def __init__(self) -> None:
        self._bridge = get_bridge()
        self._cache: Dict[str, Optional[Union[Tuple[str, str, str], str]]] = {}
        self._lock = __import__("threading").Lock()

    def _resolve(self, key: str):
        """Lazily resolve param key → entry (cached).

        Returns:
            - ("device", "param", "unit_hint") tuple: standard parameter
            - None: caller must handle (e.g. [MIGRATE-LATER])
            - special string ("COMPOSITE", "FSK_CARRIER", "FSK_HOP"): handled in config()
        """
        with self._lock:
            if key not in self._cache:
                entry = _PARAM_MAP.get(key)
                # Cache None and string entries as-is; tuples go straight to cache
                if entry is None or isinstance(entry, str):
                    self._cache[key] = entry
                else:
                    self._cache[key] = entry   # tuple
            return self._cache[key]

    def config(self, key: str, raw_value: float, *, unit: str = "",
               ramp: bool = False) -> None:
        """Bridge-equivalent of a configXXX() call.

        Args:
            key:       paramInstru key (e.g. "Blue Frequency")
            raw_value: raw value from paramInstru[index][1]
            unit:      optional explicit unit override for bridge.set()
            ramp:      EOM frequency ramp (despacito 1 MHz stepping).
                       Passed to adapter._ramp for EOM adapters only;
                       no-op for non-EOM adapters.
        """
        resolved = self._resolve(key)
        if resolved is None:
            return  # [MIGRATE-LATER] — caller must handle

        # Handle special composite entries (t51 RB1 FSK)
        if isinstance(resolved, str):
            self._config_composite(key, resolved, raw_value)
            return

        device_name, bridge_param, unit_hint = resolved

        if unit_hint == "raw":
            # bridge_param is a raw SCPI command template with {val} placeholder.
            # Pass raw_value as-is (no conversion before formatting).
            adapter = self._bridge._get_adapter(device_name)
            adapter.send(bridge_param.format(val=raw_value))
            return

        value = _convert(raw_value, unit_hint)
        adapter = self._bridge._get_adapter(device_name)

        # [t54] EOM ramp: set _ramp flag on adapter (EOM adapters only)
        if ramp and hasattr(adapter, '_ramp'):
            orig_ramp = getattr(adapter, '_ramp', False)
            adapter._ramp = True
            try:
                adapter.set(bridge_param, value, unit=unit)
            finally:
                adapter._ramp = orig_ramp
        else:
            adapter.set(bridge_param, value, unit=unit)

    def _config_composite(self, key: str, entry: str, raw_value: float) -> None:
        """Handle COMPOSITE / FSK_CARRIER / FSK_HOP entries."""
        if entry == "FSK_CARRIER":
            # configRB1FSK_fre1: carrier freq → full 5-step FSK sequence
            # raw_value = carrier_freq in MHz; hop defaults to 100MHz (旧代码)
            carrier_hz = float(raw_value) * 1e6
            hop_hz = 100e6  # 旧代码默认值
            adapter = self._bridge._get_adapter("RB1")
            adapter.set_fsk_sequence(carrier_hz, hop_hz)
            return

        if entry == "FSK_HOP":
            # configRB1FSK_fre2: hop freq → MDWV HFRQ + FSK_SRC,EXT + STATE,ON
            # raw_value = hop_freq in MHz
            hop_hz = float(raw_value) * 1e6
            adapter = self._bridge._get_adapter("RB1")
            adapter.set_hop_freq(hop_hz)
            return

        # Generic COMPOSITE (e.g. "Raman" → two separate bridge.set calls)
        # Currently no other composites defined, but structure allows expansion.
        pass

    def is_migratable(self, key: str) -> bool:
        """True if this key has a bridge path (standard or COMPOSITE)."""
        entry = _PARAM_MAP.get(key)
        return entry is not None  # None = [MIGRATE-LATER]

    def get_entry(self, key: str) -> Optional[Union[Tuple[str, str, str], str]]:
        """Direct access to resolved entry (for custom handling)."""
        return self._resolve(key)


_MIGRATOR: Optional[_Migrator] = None
_MIGRATOR_LOCK = __import__("threading").Lock()


def get_migrator() -> _Migrator:
    global _MIGRATOR
    with _MIGRATOR_LOCK:
        if _MIGRATOR is None:
            _MIGRATOR = _Migrator()
        return _MIGRATOR

