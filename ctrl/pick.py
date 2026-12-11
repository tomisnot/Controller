"""The sweep-variable hand-off: one slot is one value a block offers.

The block owns the address. The trunk carries the string, never parses it,
and hands it back to the device module that produced it. Qt-free.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Slot:
    """One value a block offered for sweeping."""

    device: str
    path: str                 # this block's own address; the trunk treats it as opaque
    kind: str = ""            # a label for diagnosis, not a dispatch key
    key: dict = field(default_factory=dict)
    value: object = None
    unit: str = ""            # the unit the value is stored and applied in
    label: str = ""
    type: str = ""
    display_unit: str = ""    # the unit the block shows this value in

    def __post_init__(self):
        if not isinstance(self.device, str) or not self.device:
            raise ValueError("槽需要设备 id")
        if not isinstance(self.path, str) or not self.path.startswith(self.device + "/"):
            raise ValueError("槽的地址需要以设备 id 开头")
        if not isinstance(self.key, dict):
            raise ValueError("槽的 key 需要对象")
        if not isinstance(self.display_unit, str):
            raise ValueError("槽的显示单位需要文本")

    def as_dict(self):
        return {"device": self.device, "kind": self.kind, "key": dict(self.key),
                "value": self.value, "unit": self.unit,
                "display_unit": self.display_unit or self.unit, "label": self.label,
                "type": self.type, "path": self.path}
