"""How a device plugs into the trunk. One file, one contract.

Registry
    frontend = "path/to/module.py"     block module; same path rules as driver
                                       (project .py, relative, no "..")
    values   = "path/to/module.py"     optional address resolver

A simple device declares parameters and gives up autonomy: the trunk renders
its inputs, writes its targets and resolves its addresses. A device that keeps
its own structure declares the code for it instead:

    frontend module     build_block(device, ports, parent, values) -> DeviceBlock
    values module       apply(devices, path, value)

Block (Qt)
    load(config)                       required   render a committed config,
                                                   including {} for a new device
    dirty_keys(config) -> tuple        required   editor values that differ
    snapshot_fragment(config) -> dict  required   what Enter writes
    shutdown()                         required   release editors and processes
    status_keys() / set_status()       optional   status lights
    set_pick_mode() / pick_fields() / mark_selected() / slotPicked
                                       optional   sweep-variable picking
    default_size / header_action()     optional   layout hints

Signals live on the base class: draftChanged, commitRequested,
validationChanged, slotPicked.

The trunk treats keys and addresses as opaque strings. It writes three generic
addresses itself (parameters[key], mode, view) and hands everything else to the
device values module. Every failure is reported by name, never swallowed.
"""
from __future__ import annotations

import importlib
from copy import deepcopy
from pathlib import Path

from ctrl.device_manager.model import validate_driver_path

ROOT = Path(__file__).resolve().parents[1]


class FrontendError(ValueError):
    """A declared module that cannot supply what it promised."""


class SlotError(ValueError):
    """A plan address that cannot be applied to this device configuration."""


_MODULES = {}


def _module(path):
    key = str(path or "")
    if key in _MODULES:
        return _MODULES[key]
    try:
        relative = validate_driver_path(key)
    except Exception as exc:
        raise FrontendError(f"模块路径无效：{key}") from exc
    target = (ROOT / relative).resolve()
    if ROOT not in target.parents or not target.is_file():
        raise FrontendError(f"模块不存在：{relative}")
    try:
        module = importlib.import_module(relative[:-3].replace("/", "."))
    except Exception as exc:
        raise FrontendError(f"无法载入模块 {relative}：{exc}") from exc
    _MODULES[key] = module
    return module


def builder(path):
    """The build_block() a device module exposes."""
    module = _module(path)
    build = getattr(module, "build_block", None)
    if not callable(build):
        raise FrontendError(f"模块 {path} 缺少 build_block()")
    return build


def resolver(path):
    """The apply() a device module exposes, or None when it declares none."""
    if not str(path or ""):
        return None
    module = _module(path)
    write = getattr(module, "apply", None)
    if not callable(write):
        raise FrontendError(f"解析模块 {path} 缺少 apply()")
    return write


def apply(devices, path, value, definitions=None):
    """Apply one override; return the touched device id or raise SlotError."""
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict):
        raise SlotError(f"设备不存在：{uid}")
    if not key:
        raise SlotError(f"地址缺少字段：{path}")
    parameters = config.get("parameters")
    if isinstance(parameters, dict) and key in parameters:
        entry = parameters[key]
        if not isinstance(entry, dict):
            raise SlotError(f"参数条目不可改：{path}")
        entry["target"] = value
        entry.pop("suggested_by", None)
        return uid
    if key in ("mode", "view"):
        config[key] = value
        return uid
    write = resolver(((definitions or {}).get(uid) or {}).get("values"))
    if write is not None:
        try:
            return write(devices, str(path), value) or uid
        except ValueError as exc:
            raise SlotError(str(exc)) from exc
    raise SlotError(f"地址不存在：{path}")


def check(devices, axes, definitions=None):
    """Problems [(path, reason)] for axes whose address cannot be applied.

    Only the first value of each axis is applied: this answers "does this
    address still exist", not "is every value in range".
    """
    problems = []
    for axis in axes or []:
        axis = axis if isinstance(axis, dict) else {}
        path, values = str(axis.get("path") or ""), axis.get("values") or []
        if not path:
            problems.append(("", "轴缺少地址"))
            continue
        if not values:
            problems.append((path, "没有取值"))
            continue
        try:
            apply(deepcopy(devices), path, values[0], definitions)
        except SlotError as exc:
            problems.append((path, str(exc)))
    return problems
