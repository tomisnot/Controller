"""Compatibility re-export; the block mechanism lives in ctrl/device_blocks.py."""
from ctrl.device_blocks import (ComplexBlock, DeviceBlock, ParamBlock, build_block,
                                device_kind)

__all__ = ["ComplexBlock", "DeviceBlock", "ParamBlock", "build_block", "device_kind"]
