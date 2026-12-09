"""Expand a plan into points and apply one point to a snapshot document."""
from __future__ import annotations

from copy import deepcopy
from itertools import product

from ctrl.timing.document import DocumentError, apply_override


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


def apply(devices, path, value):
    """Apply one override; return the touched device id, or '' if it is not applicable."""
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict) or not key:
        return ""
    parameters = config.get("parameters")
    if isinstance(parameters, dict) and key in parameters:
        entry = parameters[key]
        if isinstance(entry, dict):
            entry["target"] = value
            entry.pop("suggested_by", None)
            return uid
    if key in ("mode", "view"):
        config[key] = value
        return uid
    if key.startswith("waveform[") and "]." in key:
        channel, _, name = key[len("waveform["):].partition("].")
        entry = (config.get("parameters") or {}).get(channel)
        target = entry.get("target") if isinstance(entry, dict) else None
        definition = target.get("definition") if isinstance(target, dict) else None
        if isinstance(definition, dict) and name:
            definition.setdefault("parameters", {})[name] = value
            return uid
        return ""
    if key == "timing" or key.startswith("timing/"):
        document = config.get("timing")
        if isinstance(document, dict):
            try:
                edited = apply_override({**document, "device": uid}, str(path), value)
            except DocumentError:
                return ""
            edited.pop("device", None)
            config["timing"] = edited
            return uid
    return ""


def document(base, overrides):
    """A point snapshot: the base document with this point's values applied."""
    result = deepcopy(base)
    devices = result.get("devices") or {}
    for path, value in overrides.items():
        apply(devices, path, value)
    result.pop("plan", None)
    return result
