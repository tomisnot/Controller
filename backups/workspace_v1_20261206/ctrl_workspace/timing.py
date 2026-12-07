"""Device-declared timing: what a device is, said by the device itself.

The panel must not know that a lab has "DG535" or that it sits under the DAQ. A
device declares its timing nature in its own spec (``DeviceSpec.settings["timing"]``,
see ``ctrl/device_manager/model.py``) and the panel builds scopes and nesting from
those declarations. Swap every instrument and only the declarations change.

A declaration says two different things depending on the device:

* a **scope** (``role`` set) owns a stretch of time at a resolution, and says which
  scope it nests into (``parent_role``);
* an ordinary device says which scope's role times it (``timed_by``).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import CanvasError

GRID_ROLE = "grid"
EDGES_ROLE = "edges"
SCOPE_ROLES = (GRID_ROLE, EDGES_ROLE)


@dataclass(frozen=True)
class TimingDeclaration:
    """What a timing scope is, declared by its device."""

    role: str                      # this scope's unique role id
    resolution_ns: float
    span_ns: float
    parent_role: str = ""          # "" = the root scope
    trigger: str = ""
    channels: int = 0
    kind: str = GRID_ROLE          # grid / edges

    def __post_init__(self):
        if not self.role:
            raise CanvasError("时序设备必须声明角色", "timing")
        if self.kind not in SCOPE_ROLES:
            raise CanvasError(f"未知的时序类型 {self.kind}", "timing")
        if self.resolution_ns <= 0 or self.span_ns <= 0:
            raise CanvasError("时序设备必须声明分辨率和范围", "timing")
        if self.parent_role == self.role:
            raise CanvasError(f"时序设备 {self.role} 不能嵌套到自己", "timing")


@dataclass(frozen=True)
class DeviceDeclaration:
    """The slice of a device spec the panel needs. A ``DeviceSpec`` fits this."""

    id: str
    label: str
    driver: str = ""
    settings: dict = field(default_factory=dict)

    @property
    def timing(self):
        raw = (self.settings or {}).get("timing")
        return TimingDeclaration(**raw) if raw else None

    @property
    def timed_by(self):
        return (self.settings or {}).get("timed_by", "")


def declarations_from_specs(specs):
    """Adapter: ``ctrl.device_manager.model.DeviceSpec`` objects in, declarations out.

    ``DeviceSpec`` already carries ``id``/``label``/``driver``/``settings``; this keeps
    the panel independent of the kernel while letting the real registry feed it.
    """
    return [DeviceDeclaration(id=spec.id, label=spec.label, driver=spec.driver,
                              settings=dict(spec.settings or {})) for spec in specs]


def plan_scopes(devices):
    """Return ``(scopes, timed_by, roots)`` from declarations alone.

    ``scopes`` is ordered parents-first; ``timed_by`` maps a device id to the scope
    role that times it; ``roots`` are the roles that nest into nothing. Unknown
    parent roles are an error, not a silent default - otherwise a typo flattens the
    tree and nobody notices.
    """
    by_role = {}
    for device in devices:
        declaration = device.timing
        if declaration is None:
            continue
        if declaration.role in by_role:
            raise CanvasError(f"两个设备声明了同一个时序角色 {declaration.role}",
                              f"device[{device.id}]")
        by_role[declaration.role] = (device, declaration)

    ordered = []
    remaining = dict(by_role)
    while remaining:
        advanced = False
        for role, (device, declaration) in list(remaining.items()):
            if not declaration.parent_role or declaration.parent_role in {
                    item[1].role for item in ordered}:
                ordered.append((device, declaration))
                remaining.pop(role)
                advanced = True
        if not advanced:
            raise CanvasError("时序声明成环或父角色不存在："
                              + "、".join(sorted(remaining)), "timing")

    timed_by = {}
    for device in devices:
        target = device.timed_by
        if not target:
            continue
        if target not in by_role:
            raise CanvasError(f"{device.label} 声明由 {target} 定时，但没有这个时序角色",
                              f"device[{device.id}]")
        timed_by[device.id] = target
    return ordered, timed_by, [role for role, (_, decl) in by_role.items()
                               if not decl.parent_role]


def scope_id_for(role):
    """A scope's block id derives from its role, so nothing else needs the mapping."""
    return f"scope:{role}"
