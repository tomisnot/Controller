"""AWG front end: one voltage output, Y."""
from __future__ import annotations

from ctrl.frontends.waveform import build

KIND = "AWG"


def build_block(device, ports=None, parent=None, values=None):
    return build(device, ports, parent, values, KIND)
