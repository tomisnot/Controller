"""Device-independent multi-channel TTL pattern editor.

Importing this package creates no QApplication and touches no hardware: a host
injects a :class:`Capability` (time unit, channel budget, edge budget), hands
over a :class:`TTLPattern`, and embeds :class:`TTLPatternEditor`.
"""

import importlib

__all__ = [
    "TTLPatternEditor", "TTLPattern", "Channel", "Edge", "Dimension", "Timebase",
    "Capability", "LEVEL_GRID", "EDGE_LIST", "SINGLE_EDGE", "spec",
]


def __getattr__(name):
    if name == "TTLPatternEditor":
        module = importlib.import_module(f"{__name__}.widget")
        return module.TTLPatternEditor
    if name in ("TTLPattern", "Channel", "Edge", "Dimension", "Timebase"):
        return getattr(importlib.import_module(f"{__name__}.model"), name)
    if name in ("Capability", "LEVEL_GRID", "EDGE_LIST", "SINGLE_EDGE"):
        return getattr(importlib.import_module(f"{__name__}.capabilities"), name)
    if name == "spec":
        return importlib.import_module(f"{__name__}.spec")
    raise AttributeError(name)
