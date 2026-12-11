"""VSG front end: a baseband I/Q pair."""
from __future__ import annotations

from ctrl.frontends.waveform import build

KIND = "VSG"


def build_block(device, ports=None, parent=None, values=None):
    return build(device, ports, parent, values, KIND)
