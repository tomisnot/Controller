"""The parameter-selection protocol: one slot is one sweepable value.

A block decides what can be clicked; this module decides how a selection is named,
and which names the service can still resolve later. Qt-free.
"""
from __future__ import annotations

from dataclasses import dataclass

# kind -> can the backend turn it into a sweep address today?
KINDS = {
    "param": True,
    "timing.edge.at": True,
    "timing.edge.delay": True,
    "timing.cell": True,
    "timing.column.duration": True,
    "timing.span": True,
    "waveform.task_param": True,
}

SWEEPABLE = frozenset(kind for kind, ok in KINDS.items() if ok)


@dataclass(frozen=True)
class Slot:
    """One value a block offered for sweeping."""

    device: str
    kind: str
    key: dict
    value: object = None
    unit: str = ""
    label: str = ""
    type: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"未知槽类型 {self.kind}")
        if not isinstance(self.device, str) or not self.device:
            raise ValueError("槽需要设备 id")
        if not isinstance(self.key, dict):
            raise ValueError("槽的 key 需要对象")

    @property
    def path(self):
        """A string that carries the locator; the backend parses it back."""
        if self.kind == "param":
            return f"{self.device}/{self.key['name']}"
        if self.kind.startswith("timing.edge."):
            return f"{self.device}/timing/edge[{self.key['edge']}].{self.kind.rsplit('.', 1)[1]}"
        if self.kind == "timing.cell":
            return f"{self.device}/timing/cell[{self.key['channel']}][{self.key['column']}]"
        if self.kind == "timing.column.duration":
            return f"{self.device}/timing/column[{self.key['column']}].duration"
        if self.kind == "timing.span":
            return f"{self.device}/timing/span"
        if self.kind == "waveform.task_param":
            return f"{self.device}/waveform[{self.key['channel']}].{self.key['parameter']}"
        raise ValueError(f"未知槽类型 {self.kind}")

    @property
    def freezable(self):
        return self.kind in SWEEPABLE

    def as_dict(self):
        return {"device": self.device, "kind": self.kind, "key": dict(self.key),
                "value": self.value, "unit": self.unit, "label": self.label,
                "type": self.type, "path": self.path, "freezable": self.freezable}
