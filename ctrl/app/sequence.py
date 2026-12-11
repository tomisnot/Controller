"""Expand a plan into points and write one point onto a snapshot document."""
from __future__ import annotations

from copy import deepcopy
from itertools import product

from ctrl.protocol import SlotError, apply, check

__all__ = ["SlotError", "apply", "check", "document", "points"]


def points(plan):
    """All point overrides, in execution order."""
    plan = plan or {}
    explicit = plan.get("points")
    if isinstance(explicit, list) and explicit:
        return [dict(point.get("overrides") or {}) for point in explicit if isinstance(point, dict)]
    axes = [axis for axis in (plan.get("axes") or []) if isinstance(axis, dict)]
    if not axes:
        return []
    paths = [axis.get("path") for axis in axes]
    values = [axis.get("values") or [] for axis in axes]
    if any(not path or not items for path, items in zip(paths, values)):
        return []
    return [dict(zip(paths, combination)) for combination in product(*values)]


def document(base, overrides, definitions=None):
    """A point snapshot: the base document with this point's values applied."""
    result = deepcopy(base)
    devices = result.get("devices") or {}
    for path, value in overrides.items():
        apply(devices, path, value, definitions)
    result.pop("plan", None)
    return result
