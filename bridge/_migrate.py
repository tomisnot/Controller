"""
bridge/_migrate.py — configInstru → DeviceBridge 迁移辅助

使用方式（在 ThreadRunExperiment16 中）：
    from bridge._migrate import get_migrator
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

from bridge.core import get_bridge


# ---------------------------------------------------------------------------
# paramInstru key → (device_name, bridge_param, unit_hint)
# ---------------------------------------------------------------------------

# _PARAM_MAP entry formats:
#   ("device_name", "bridge_param", "unit_hint")  — 标准参数
#   ("device_name", "C1:MDWV HFRQ,{val}Hz", "raw") — 原始 SCPI 命令（val 不转换直接嵌入）
#   None                                          — [MIGRATE-LATER] / skip
#   "COMPOSITE"                                    — 需多次调用，子类处理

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
    # configRB1FSK_fre1: carrier frequency — same path as configRB1fre
    "RB1 FSK carrier": ("RB1",          "frequency", "MHz_Hz"),
    # configRB1FSK_fre2: hop → C1:MDWV HFRQ,{Hz}Hz（[MIGRATE-LATER] — adapter 无 raw send）
    "RB1 FSK hop":    None,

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
        """Lazily resolve param key → entry (cached)."""
        with self._lock:
            if key not in self._cache:
                entry = _PARAM_MAP.get(key)
                if entry == "COMPOSITE":
                    self._cache[key] = None   # handled by caller
                else:
                    self._cache[key] = entry
            return self._cache[key]

    def config(self, key: str, raw_value: float, *, unit: str = "") -> None:
        """Bridge-equivalent of a configXXX() call.

        Args:
            key:       paramInstru key (e.g. "Blue Frequency")
            raw_value: raw value from paramInstru[index][1]
            unit:      optional explicit unit override for bridge.set()
        """
        resolved = self._resolve(key)
        if resolved is None:
            return  # COMPOSITE or None — caller must handle

        device_name, bridge_param, unit_hint = resolved

        if unit_hint == "raw":
            # bridge_param is a raw SCPI command template with {val} placeholder.
            # Pass raw_value as-is (no conversion before formatting).
            adapter = self._bridge._get_adapter(device_name)
            adapter.send(bridge_param.format(val=raw_value))
            return

        value = _convert(raw_value, unit_hint)
        adapter = self._bridge._get_adapter(device_name)
        adapter.set(bridge_param, value, unit=unit)

    def is_migratable(self, key: str) -> bool:
        """True if this key has a bridge path."""
        return self._resolve(key) is not None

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

