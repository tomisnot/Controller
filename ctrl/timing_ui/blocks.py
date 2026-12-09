"""Registry-declared timing device block."""
from __future__ import annotations

from ctrl.device_blocks import (ComplexBlock, DeviceBlock, ParamBlock, build_block as generic_build_block,
                                device_kind, device_label)

from .mapping import plan_from_device


class TimingBlock(ComplexBlock):
    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent, placeholder=False)
        from .widget import DaqEditor
        self.editor = DaqEditor(plan_from_device(device), device=device["id"])
        self.layout().addWidget(self.editor)
        self.editor.canvas.slotPicked.connect(self.slotPicked)

    def set_pick_mode(self, on):
        self._picking = bool(on)
        self.editor.canvas.set_pick_mode(on)

    def mark_selected(self, paths):
        prefix = f"{self.device_id()}/timing/"
        self.editor.canvas.set_marked({path for path in paths if path.startswith(prefix)})

def build_block(device, values=None, parent=None, factory=None):
    if device_kind(device) == "timing":
        block = TimingBlock(device, values, parent)
        block.setToolTip(device_label(device))
        return block
    return generic_build_block(device, values, parent, factory)


__all__ = ["ComplexBlock", "DeviceBlock", "ParamBlock", "TimingBlock", "build_block", "device_kind"]
