"""Adaptive display for base units; values are always stored in the base unit."""
from __future__ import annotations

BASES = ("Hz", "s", "V", "A", "Sa/s")
PREFIXES = ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1.0, ""),
            (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p"))
_ALIASES = (("G", 1e9), ("M", 1e6), ("k", 1e3), ("m", 1e-3),
            ("µ", 1e-6), ("u", 1e-6), ("n", 1e-9), ("p", 1e-12), ("", 1.0))


def split(unit):
    """Return (base_unit, factor) for a unit name; factor converts it to base."""
    text = str(unit or "")
    for prefix, factor in _ALIASES:
        for base in BASES:
            if text == prefix + base:
                return base, factor
    return None, 1.0


def adaptive(unit):
    return split(unit)[0] is not None


def is_base(unit):
    return unit in BASES


def to_base(number, display_unit):
    """A number typed in display_unit, expressed in the base unit."""
    _, factor = split(display_unit)
    return float(number) * factor


def _format(number):
    if number == 0:
        return "0"
    magnitude = abs(number)
    if magnitude >= 100:
        digits = 1
    elif magnitude >= 10:
        digits = 2
    elif magnitude >= 1:
        digits = 3
    else:
        digits = 4
    text = f"{number:.{digits}f}".rstrip("0").rstrip(".")
    return text or "0"


def format_value(value, unit):
    """Return (text, display_unit) for a value stored in unit."""
    base, factor = split(unit)
    if base is None:
        return str(value), unit
    if value is None:
        return "", base
    try:
        amount = float(value) * factor
    except (TypeError, ValueError):
        return str(value), unit
    if amount == 0:
        return "0", base
    scale, prefix = 1.0, ""
    for candidate, name in PREFIXES:
        if abs(amount) >= candidate * (0.999999 if candidate > 1 else 1.0):
            scale, prefix = candidate, name
            break
    return _format(amount / scale), prefix + base
