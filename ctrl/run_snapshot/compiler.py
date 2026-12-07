"""Validation and preparation of immutable, device-neutral run programs."""
from __future__ import annotations

import ast
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
import math
import operator

from ctrl.device_manager.addressing import (endpoint_key, identity_key, normalize_endpoint,
                                            normalize_identity, transport_resource)
from ctrl.device_manager.model import DeviceError

from .canonical import (SCHEMA_VERSION, CanonicalSnapshot, SnapshotError, add_object,
                        array, asset, check, decimal, decimal_text, fields,
                        identifier, integer, json_value, mapping, nanoseconds, object_table,
                        quantity, reference, shift, string, unit_info, unit_name)
from .timing import compile_timing, index_ref

COMPILER_VERSION = "1"
MAX_POINTS = 100_000
TERMINAL_STATES = {"completed", "failed", "cancelled", "interrupted", "outcome_unknown"}
SNAPSHOT_SLOTS = ("devices", "parameters", "tasks", "timing", "compiled", "externals",
                  "plan", "stop", "environment", "expect", "uncontrolled", "objects")


def _decimal_in(value, unit, path, *, base=None):
    amount, _ = quantity(value, unit, path, expected=base)
    return decimal_text(amount)


def _bounds(profile, unit, path):
    if "range" in profile:
        values = array(profile["range"], f"{path}.range")
        check(len(values) == 2, "invalid_snapshot", f"{path}.range", "量程需要两个边界")
    else:
        values = (profile.get("minimum"), profile.get("maximum"))
    base, _ = unit_info(unit, path)
    low, high = [None if item is None else _decimal_in(item, unit, f"{path}.range[{i}]", base=base)
                 for i, item in enumerate(values)]
    check(low is None or high is None or decimal(low, path) <= decimal(high, path),
          "out_of_range", f"{path}.range", "量程下限大于上限")
    return [low, high]


def _bool(value, path):
    check(type(value) is bool, "invalid_snapshot", path, "需要布尔值")
    return value


def _immutable_settings(value, path):
    """A settings object can embed values or content addresses."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            item_path = f"{path}.{key}"
            if (key.casefold() in {"file", "path"} or key.casefold().endswith(("_file", "_path"))) and item is not None:
                result[key] = reference(item, item_path)
            else:
                result[key] = _immutable_settings(item, item_path)
        return result
    if isinstance(value, list):
        return [_immutable_settings(item, f"{path}[{i}]") for i, item in enumerate(value)]
    return value


def _profile(profile, path, *, channel=False):
    fields(profile, path, ("kind",), ("label", "unit", "native_unit", "range", "minimum", "maximum",
                                     "choices", "writable", "readable", "max_items",
                                     "name", "number", "direction", "initial", "resolution", "ramp"))
    kind = string(profile["kind"], f"{path}.kind")
    unit = unit_name(profile.get("unit", ""), f"{path}.unit")
    base, _ = unit_info(unit, f"{path}.unit")
    native = unit_name(profile.get("native_unit", unit), f"{path}.native_unit")
    check(unit_info(native, path)[0] == base, "invalid_unit", f"{path}.native_unit", "原生单位与量程单位不匹配")
    result = {"kind": kind, "unit": base, "native_unit": native, "range": _bounds(profile, unit, path)}
    if channel:
        check(kind in {"digital_output", "analog_output", "edge_output", "waveform_output",
                       "rf_output", "analog_input", "digital_input", "trigger_input", "trigger_output"},
              "invalid_snapshot", f"{path}.kind", "未知通道类型")
        direction = profile.get("direction", "in" if kind.endswith("_input") else "out")
        check(direction in ("in", "out", "inout"), "invalid_snapshot", f"{path}.direction", "未知通道方向")
        check(direction == "inout" or (kind.endswith("_input") == (direction == "in")),
              "invalid_snapshot", f"{path}.direction", "通道方向与类型冲突")
        number = profile.get("number")
        resolution = profile.get("resolution")
        result.update(direction=direction,
                      number=None if number is None else integer(number, f"{path}.number", minimum=0),
                      initial=_decimal_in(profile.get("initial", 0), unit, f"{path}.initial", base=base),
                      resolution=None if resolution is None else _decimal_in(resolution, unit, f"{path}.resolution", base=base),
                      ramp=_bool(profile.get("ramp", False), f"{path}.ramp"))
    else:
        check(kind in {"number", "integer", "string", "boolean", "samples"},
              "invalid_snapshot", f"{path}.kind", "未知参数类型")
        choices = array(profile.get("choices", []), f"{path}.choices")
        result.update(writable=_bool(profile.get("writable", True), f"{path}.writable"),
                      readable=_bool(profile.get("readable", True), f"{path}.readable"),
                      max_items=integer(profile.get("max_items", 4096), f"{path}.max_items", minimum=1),
                      choices=[])
        result["choices"] = [_value(item, result, unit, f"{path}.choices[{i}]")
                             for i, item in enumerate(choices)]
    return result


def _resources(raw, path):
    rows = []
    for i, row in enumerate(array(raw, path)):
        item_path = f"{path}[{i}]"
        fields(row, item_path, ("kind", "id"), ("slot",))
        result = {"kind": string(row["kind"], f"{item_path}.kind"),
                  "id": string(row["id"], f"{item_path}.id")}
        if "slot" in row:
            result["slot"] = integer(row["slot"], f"{item_path}.slot", minimum=0)
        rows.append(result)
    return rows


def _device(raw, path):
    fields(raw, path, ("id", "driver", "endpoint"),
           ("label", "category", "kind", "capabilities", "parameters", "channels", "resources",
            "simulated", "timing_resolution_ns", "settings", "identity", "status_source"))
    kind = string(raw.get("kind", "simple"), f"{path}.kind")
    check(kind in ("simple", "complex", "independent", "timing"), "invalid_value",
          f"{path}.kind", "设备类别只能是简单、复杂、独立或时序")
    try:
        endpoint = normalize_endpoint(raw["endpoint"])
    except DeviceError as exc:
        raise SnapshotError(exc.code, f"{path}.endpoint", str(exc)) from exc
    try:
        identity = normalize_identity(raw.get("identity") or {"kind": "manual"})
    except DeviceError as exc:
        raise SnapshotError(exc.code, f"{path}.identity", str(exc)) from exc
    check(endpoint["transport"] != "unconfigured", "invalid_endpoint", f"{path}.endpoint", "设备端点未配置")
    driver = raw["driver"]
    if driver is not None or endpoint["transport"] != "none":
        fields(driver, f"{path}.driver", ("entry", "version"), ("release",))
        driver = {"entry": string(driver["entry"], f"{path}.driver.entry"),
                  "version": string(driver["version"], f"{path}.driver.version"),
                  **({"release": reference(driver["release"], f"{path}.driver.release")} if "release" in driver else {})}
        check(not any(mark in driver["entry"] for mark in ("/", "\\")),
              "invalid_reference", f"{path}.driver.entry", "驱动入口需要已发布的入口标识")
    params = mapping(raw.get("parameters", {}), f"{path}.parameters")
    channels = raw.get("channels", {})
    if isinstance(channels, (list, tuple)):
        indexed = {}
        for i, channel in enumerate(channels):
            row_path = f"{path}.channels[{i}]"
            channel = dict(mapping(channel, row_path))
            uid = identifier(channel.pop("id", None), f"{row_path}.id")
            check(uid not in indexed, "resource_conflict", row_path, "通道 ID 重复")
            indexed[uid] = channel
        channels = indexed
    channels = mapping(channels, f"{path}.channels")
    resolution = raw.get("timing_resolution_ns")
    settings = _immutable_settings(json_value(mapping(raw.get("settings", {}), f"{path}.settings"),
                                              f"{path}.settings"), f"{path}.settings")
    return {"id": identifier(raw["id"], f"{path}.id"),
            "label": string(raw.get("label", raw["id"]), f"{path}.label"),
            "category": string(raw.get("category", "未分类"), f"{path}.category"),
            "kind": kind,
            "driver": driver, "endpoint": endpoint, "simulated": _bool(raw.get("simulated", False), f"{path}.simulated"),
            "capabilities": json_value(raw.get("capabilities", []), f"{path}.capabilities"),
            "parameters": {identifier(key, f"{path}.parameters"): _profile(row, f"{path}.parameters[{key}]")
                           for key, row in params.items()},
            "channels": {identifier(key, f"{path}.channels"): _profile(row, f"{path}.channels[{key}]", channel=True)
                         for key, row in channels.items()},
            "resources": _resources(raw.get("resources", []), f"{path}.resources"),
            "identity": identity,
            "status_source": raw.get("status_source"),
            "settings": settings,
            "timing_resolution_ns": None if resolution is None else nanoseconds(resolution, f"{path}.timing_resolution_ns", minimum=1)}


def _devices(rows, objects):
    selected, definitions = [], {}
    for i, raw in enumerate(array(rows, "devices")):
        path = f"devices[{i}]"
        mapping(raw, path)
        expected = raw.get("revision")
        if "revision" in raw and "driver" not in raw:
            fields(raw, path, ("id", "revision"))
            _ref, content = asset(objects, expected, f"{path}.revision", encoding="json")
            check(isinstance(content, dict) and content.get("id") == raw["id"],
                  "invalid_asset", f"{path}.revision", "注册资产与设备 ID 不符")
        else:
            content = {key: value for key, value in raw.items() if key != "revision"}
        definition = _device(content, path)
        uid = definition["id"]
        check(uid not in definitions, "resource_conflict", f"{path}.id", f"设备 {uid} 重复")
        ref = add_object(objects, definition)
        if expected is not None:
            check(reference(expected, f"{path}.revision") == ref, "asset_digest_mismatch",
                  f"{path}.revision", "注册修订与冻结的设备定义不符")
        selected.append({"id": uid, "revision": ref})
        definitions[uid] = definition
    return selected, definitions


def _bound(amount, profile, path):
    low, high = profile["range"]
    check((low is None or amount >= decimal(low, path)) and (high is None or amount <= decimal(high, path)),
          "out_of_range", path, "值超出设备声明的范围")


def _value(value, profile, unit, path):
    kind = profile["kind"]
    if kind == "boolean":
        out = _bool(value, path)
    elif kind == "string":
        check(isinstance(value, str), "invalid_parameter", path, "需要文本值")
        out = value
    elif kind == "samples":
        values = array(value, path)
        check(0 < len(values) <= profile["max_items"], "out_of_range", path, "样本数量超出参数声明")
        scalar = {**profile, "kind": "number", "choices": []}
        out = [_value(item, scalar, unit, f"{path}[{i}]") for i, item in enumerate(values)]
    else:
        amount, _ = quantity(value, unit, path, expected=profile["unit"])
        _bound(amount, profile, path)
        if kind == "integer":
            integer(shift(amount, -unit_info(profile["native_unit"], path)[1]), path)
        out = decimal_text(amount)
    check(not profile["choices"] or out in profile["choices"], "out_of_range", path, "值不在登记选项中")
    return out


_ARITHMETIC = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
               ast.Div: operator.truediv, ast.UAdd: operator.pos, ast.USub: operator.neg}


def _expression_value(source, bindings):
    def calculate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return Fraction(str(node.value))
        if isinstance(node, ast.Name):
            return Fraction(bindings[node.id])
        if isinstance(node, ast.BinOp) and type(node.op) in _ARITHMETIC:
            return _ARITHMETIC[type(node.op)](calculate(node.left), calculate(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ARITHMETIC:
            return _ARITHMETIC[type(node.op)](calculate(node.operand))
        raise ValueError("未声明的公式语法")

    try:
        return calculate(ast.parse(source, mode="eval").body)
    except (ValueError, KeyError, SyntaxError, ZeroDivisionError, RecursionError):
        return None


def _parameter_rows(raw, devices, diagnostics):
    rows = {}
    for i, entry in enumerate(array(raw, "parameters")):
        path = f"parameters[{i}]"
        fields(entry, path, ("path", "device", "target"),
               ("unit", "source", "expression", "expanded", "bindings"))
        uid = identifier(entry["device"], f"{path}.device")
        check(uid in devices, "missing_device", f"{path}.device", f"参数引用的设备 {uid} 未冻结")
        device = devices[uid]
        names = {f"{uid}/{key}": item for key, item in device["parameters"].items()}
        key = index_ref(entry["path"], names, f"{path}.path")
        check(key not in rows, "resource_conflict", f"{path}.path", "同一参数配置了多次")
        profile = names[key]
        check(profile["writable"] and device["endpoint"]["transport"] != "none",
              "invalid_parameter", f"{path}.path", "设备没有该参数的写入能力")
        unit = entry.get("unit", profile["native_unit"])
        target = _value(entry["target"], profile, unit, f"{path}.target")
        row = {"path": key, "device": uid, "target": target, "unit": profile["unit"]}
        if "source" in entry:
            row["source"] = string(entry["source"], f"{path}.source")
        if "expression" in entry:
            expression = string(entry["expression"], f"{path}.expression")
            check(len(expression) <= 1024, "invalid_parameter", f"{path}.expression", "公式超出长度限制")
            check("expanded" in entry, "invalid_parameter", f"{path}.expanded", "公式需要冻结展开结果")
            expanded = _value(entry["expanded"], profile, unit, f"{path}.expanded")
            bindings = {name: decimal_text(decimal(value, f"{path}.bindings.{name}"))
                        for name, value in mapping(entry.get("bindings", {}), f"{path}.bindings").items()}
            calculated = _expression_value(expression, bindings)
            scale = unit_info(profile["native_unit"], path)[1]
            if (target != expanded or calculated is None or profile["kind"] not in {"integer", "number"}
                    or calculated * Fraction(10)**scale != Fraction(expanded)):
                diagnostics.append({"severity": "warning", "code": "formula_expansion",
                                    "path": f"{path}.expanded",
                                    "message": "公式结果与展开值不符或无法复核，执行使用已冻结的展开值"})
            row.update(expression=expression, expanded=expanded, bindings=bindings)
        else:
            check(not ({"expanded", "bindings"} & entry.keys()), "invalid_parameter", path, "展开结果需要公式")
        rows[key] = row
    return rows


def _overrides(raw, parameters, definitions, path, *, input_units):
    values = {}
    for key, value in mapping(raw, path).items():
        ref = index_ref(key, parameters, f"{path}.{key}")
        param = parameters[ref]
        check("expression" not in param, "invalid_plan", f"{path}.{key}", "公式参数的展开值已冻结")
        check(ref not in values, "resource_conflict", f"{path}.{key}", "同一参数被多次覆盖")
        profile = definitions[param["device"]]["parameters"][ref.split("/", 1)[1]]
        unit = profile["native_unit"] if input_units else param["unit"]
        values[ref] = _value(value, profile, unit, f"{path}.{key}")
    return values


def _plan(raw, parameters, devices, externals):
    fields(raw, "plan", optional=("axes", "points", "repeat_per_point", "order", "gate", "on_interrupt"))
    order = raw.get("order", "forward")
    check(order in ("forward", "reverse"), "invalid_plan", "plan.order", "需要固定的正序或倒序")
    axes, known = [], {}
    for i, axis in enumerate(array(raw.get("axes", []), "plan.axes")):
        path = f"plan.axes[{i}]"
        fields(axis, path, ("path", "values"))
        ref = index_ref(axis["path"], parameters, f"{path}.path")
        check(ref not in known, "resource_conflict", f"{path}.path", "两个轴覆盖同一个参数")
        values = [_overrides({ref: value}, parameters, devices, f"{path}.values[{j}]", input_units=True)[ref]
                  for j, value in enumerate(array(axis["values"], f"{path}.values"))]
        check(values, "invalid_plan", f"{path}.values", "扫描轴需要至少一个值")
        known[ref] = values
        axes.append({"path": ref, "values": values})
    if "points" in raw:
        points, seen = [], set()
        for i, point in enumerate(array(raw["points"], "plan.points")):
            path = f"plan.points[{i}]"
            fields(point, path, ("point_id", "overrides"))
            uid = identifier(point["point_id"], f"{path}.point_id")
            check(uid not in seen, "resource_conflict", f"{path}.point_id", "扫描点 ID 重复")
            seen.add(uid)
            values = _overrides(point["overrides"], parameters, devices, f"{path}.overrides", input_units=True)
            for ref, allowed in known.items():
                check(ref in values and values[ref] in allowed, "invalid_plan", f"{path}.overrides.{ref}",
                      "显式扫描点必须使用每个轴已声明的值")
            points.append({"point_id": uid, "overrides": values})
    else:
        count = math.prod(len(values) for values in known.values())
        check(count <= MAX_POINTS, "invalid_plan", "plan.axes", f"物化扫描点上限为 {MAX_POINTS}")
        points = [{"point_id": f"p{i + 1}", "overrides": dict(zip(known, values))}
                  for i, values in enumerate(product(*known.values()))]
    check(0 < len(points) <= MAX_POINTS, "invalid_plan", "plan.points", "点序列为空或超出支持数量")
    if order == "reverse":
        points.reverse()
    gate = []
    for i, uid in enumerate(array(raw.get("gate", []), "plan.gate")):
        path = f"plan.gate[{i}]"
        uid = identifier(uid, path)
        check(uid in devices or uid in externals, "missing_device", path, "门控设备未冻结")
        if uid in externals or devices[uid]["endpoint"]["transport"] == "none":
            check(uid in externals and "ready" in externals[uid]["declares"],
                  "unreachable_trigger", path, "外部门控未声明 ready")
        check(uid not in gate, "invalid_plan", path, "门控设备重复")
        gate.append(uid)
    interrupt = raw.get("on_interrupt", "discard")
    check(interrupt in ("pause", "discard", "rerun"), "invalid_plan", "plan.on_interrupt", "未知中断策略")
    repeat = integer(raw.get("repeat_per_point", 1), "plan.repeat_per_point", minimum=1)
    return {"axes": axes, "points": points, "repeat_per_point": repeat, "order": order,
            "gate": gate, "on_interrupt": interrupt}


def _externals(rows):
    result = {}
    for i, row in enumerate(array(rows, "externals")):
        path = f"externals[{i}]"
        fields(row, path, ("id", "protocol", "declares", "timeout_ns", "on_timeout"))
        uid = identifier(row["id"], f"{path}.id")
        check(uid not in result and uid != "operator", "invalid_external", f"{path}.id", "外部参与者 ID 重复或保留")
        protocol = mapping(row["protocol"], f"{path}.protocol")
        string(protocol.get("kind"), f"{path}.protocol.kind")
        ports = [identifier(name, f"{path}.declares[{j}]")
                 for j, name in enumerate(array(row["declares"], f"{path}.declares"))]
        check(ports and len(set(ports)) == len(ports), "invalid_external", f"{path}.declares", "需要唯一的可报告信号")
        check(row["on_timeout"] in ("abort", "continue", "skip_point"),
              "invalid_external", f"{path}.on_timeout", "未知外部超时策略")
        result[uid] = {"id": uid, "protocol": json_value(protocol, f"{path}.protocol"), "declares": ports,
                       "timeout_ns": nanoseconds(row["timeout_ns"], f"{path}.timeout_ns", minimum=1),
                       "on_timeout": row["on_timeout"]}
    return result


def _environment(raw, devices, objects):
    fields(raw, "environment", ("core", "modules", "machine"), ("firmware", "calibration", "seed"))
    modules = {key: string(value, f"environment.modules.{key}")
               for key, value in mapping(raw["modules"], "environment.modules").items()}
    check(modules.setdefault("snapshot_compiler", COMPILER_VERSION) == COMPILER_VERSION,
          "invalid_environment", "environment.modules.snapshot_compiler", "编译器版本与当前后端不一致")
    firmware = mapping(raw.get("firmware", {}), "environment.firmware")
    for uid, version in firmware.items():
        check(uid in devices, "missing_device", f"environment.firmware.{uid}", "固件所属设备未冻结")
        string(version, f"environment.firmware.{uid}")
    calibration = raw.get("calibration")
    if calibration is not None:
        calibration, _ = asset(objects, calibration, "environment.calibration")
    result = {"core": string(raw["core"], "environment.core"), "modules": modules,
              "machine": string(raw["machine"], "environment.machine"), "firmware": firmware,
              "calibration": calibration}
    if "seed" in raw:
        result["seed"] = integer(raw["seed"], "environment.seed", minimum=0)
    return result


def _stop(raw, devices):
    fields(raw, "stop", ("intent", "on_abort"), ("last_output",))
    for key in ("intent", "on_abort"):
        check(raw[key] in ("keep", "sink"), "invalid_stop", f"stop.{key}", "停止意图应为 keep 或 sink")
    writes = {f"{uid}/{key}": profile for uid, device in devices.items()
              if device["endpoint"]["transport"] != "none"
              for key, profile in device["parameters"].items() if profile["writable"]}
    final = {}
    for key, value in mapping(raw.get("last_output", {}), "stop.last_output").items():
        path = f"stop.last_output.{key}"
        ref = index_ref(key, writes, path)
        check(ref not in final, "resource_conflict", path, "同一结束值被声明多次")
        profile = writes[ref]
        final[ref] = {"value": _value(value, profile, profile["native_unit"], path), "unit": profile["unit"]}
    return {"intent": raw["intent"], "on_abort": raw["on_abort"], "last_output": final}


def _expect(raw, plan):
    fields(raw, "expect", ("artifacts", "terminal_state"), ("points", "repetitions"))
    points, repeats = len(plan["points"]), plan["repeat_per_point"]
    for key, expected in (("points", points), ("repetitions", repeats)):
        check(integer(raw.get(key, expected), f"expect.{key}", minimum=1) == expected,
              "invalid_expectation", f"expect.{key}", "完成期望与冻结计划不一致")
    names = [string(name, f"expect.artifacts[{i}]") for i, name in enumerate(array(raw["artifacts"], "expect.artifacts"))]
    check(len(set(names)) == len(names), "invalid_expectation", "expect.artifacts", "产物名称重复")
    state = string(raw["terminal_state"], "expect.terminal_state")
    check(state in TERMINAL_STATES, "invalid_expectation", "expect.terminal_state", "未知终态")
    return {"points": points, "repetitions": repeats, "artifacts": names, "terminal_state": state}


def _task_public(task, raw, path):
    raw = mapping(raw, path)
    public = dict(raw)
    runtime = dict(raw)
    for parameter in task.meta["parameters"]:
        key, kind = parameter["key"], parameter["type"]
        if key in raw and kind in ("number", "integer"):
            unit = parameter.get("unit", "")
            base, exponent = unit_info(unit, path)
            value, _ = quantity(raw[key], unit, f"{path}.{key}", expected=base)
            native = shift(value, -exponent)
            public[key] = decimal_text(native)
            runtime[key] = integer(native, f"{path}.{key}") if kind == "integer" else float(native)
    try:
        task.validate_parameters(runtime)
    except ValueError as exc:
        raise SnapshotError("invalid_task", path, str(exc)) from exc
    return public


def _tasks(rows, compiled, devices, objects):
    supplied = {}
    for i, entry in enumerate(array(compiled, "compiled")):
        path = f"compiled[{i}]"
        fields(entry, path, ("device", "channel", "samples", "sample_rate_hz"), ("unit",))
        uid = identifier(entry["device"], f"{path}.device")
        check(uid in devices, "missing_device", f"{path}.device", "波形设备未冻结")
        cid = identifier(entry["channel"], f"{path}.channel")
        check(cid in devices[uid]["channels"], "dangling_reference", f"{path}.channel", "波形输出通道未登记")
        check((uid, cid) not in supplied, "resource_conflict", path, "通道有多份波形程序")
        supplied[uid, cid] = (entry, path)
    tasks, programs, identities = [], [], set()
    for i, row in enumerate(array(rows, "tasks")):
        path = f"tasks[{i}]"
        fields(row, path, ("id", "source_sha256", "public", "device", "slots", "calibration"),
               ("version", "recipe"))
        uid = identifier(row["device"], f"{path}.device")
        check(uid in devices, "missing_device", f"{path}.device", "任务引用的设备未冻结")
        spec = devices[uid]
        check(spec["endpoint"]["transport"] != "none", "invalid_task", f"{path}.device", "任务设备没有波形装载端点")
        task_id = identifier(row["id"], f"{path}.id")
        check((uid, task_id) not in identities, "invalid_task", f"{path}.id", "同一设备的任务 ID 重复")
        identities.add((uid, task_id))
        source, text = asset(objects, row["source_sha256"], f"{path}.source_sha256", encoding="utf-8")
        calibration, _ = asset(objects, row["calibration"], f"{path}.calibration")
        from ctrl.waveform_editor.tasks import TaskDefinition
        try:
            task = TaskDefinition(text)
        except ValueError as exc:
            raise SnapshotError("invalid_task", f"{path}.source_sha256", str(exc)) from exc
        check(task_id == task.meta["id"] and row.get("version", task.meta["version"]) == task.meta["version"],
              "invalid_task", f"{path}.source_sha256", "任务源码标识或版本与声明不符")
        slots = [identifier(cid, f"{path}.slots[{j}]") for j, cid in enumerate(array(row["slots"], f"{path}.slots"))]
        check(slots and len(slots) == len(set(slots)), "invalid_task", f"{path}.slots", "需要唯一的输出槽")
        frozen = {"id": task_id, "device": uid, "slots": slots, "version": task.meta["version"],
                  "source_sha256": source, "public": _task_public(task, row["public"], f"{path}.public"),
                  "calibration": calibration}
        if "recipe" in row:
            if isinstance(row["recipe"], str):
                _, recipe = asset(objects, row["recipe"], f"{path}.recipe", encoding="json")
            else:
                recipe = row["recipe"]
            recipe = json_value(mapping(recipe, f"{path}.recipe"), f"{path}.recipe")
            frozen["recipe"] = add_object(objects, _immutable_settings(recipe, f"{path}.recipe"))
        tasks.append(frozen)
        for j, cid in enumerate(slots):
            slot_path = f"{path}.slots[{j}]"
            port = spec["channels"].get(cid)
            check(port and port["kind"] in ("waveform_output", "rf_output") and port["direction"] in ("out", "inout"),
                  "dangling_reference", slot_path, "槽位没有波形输出能力")
            check((uid, cid) in supplied, "missing_asset", slot_path, "缺少对应的已生成波形")
            entry, output_path = supplied.pop((uid, cid))
            _, data = asset(objects, entry["samples"], f"{output_path}.samples", encoding="json")
            data = array(data, f"{output_path}.samples")
            check(data, "invalid_asset", f"{output_path}.samples", "波形样本不能为空")
            unit = unit_name(entry.get("unit", port["native_unit"]), f"{output_path}.unit")
            values = []
            for k, sample in enumerate(data):
                sample_path = f"{output_path}.samples[{k}]"
                value, _ = quantity(sample, unit, sample_path, expected=port["unit"])
                _bound(value, port, sample_path)
                values.append(decimal_text(value))
            rate, _ = quantity(entry["sample_rate_hz"], "Hz", f"{output_path}.sample_rate_hz", expected="Hz")
            check(rate > 0, "out_of_range", f"{output_path}.sample_rate_hz", "采样率必须为正")
            programs.append({"kind": "waveform", "device": uid, "channel": cid,
                             "samples": add_object(objects, values),
                             "count": len(data), "sample_rate_hz": decimal_text(rate), "unit": port["unit"],
                             "task": task_id, "binding": add_object(objects, frozen)})
    check(not supplied, "dangling_reference", next(iter(supplied.values()), ({}, "compiled"))[1],
          "波形产物没有对应的任务和输出槽")
    return tasks, programs


def _profile_ref(definitions, parameter):
    return definitions[parameter["device"]]["parameters"][parameter["path"].split("/", 1)[1]]


def _native_value(value, profile, path):
    exponent = unit_info(profile["native_unit"], path)[1]
    if profile["kind"] in ("number", "integer"):
        return decimal_text(shift(decimal(value, path), -exponent))
    if profile["kind"] == "samples":
        return [decimal_text(shift(decimal(item, path), -exponent)) for item in value]
    return value


def parameter_programs(parameters, definitions):
    grouped = {}
    for param in parameters:
        profile = _profile_ref(definitions, param)
        value = _native_value(param.get("expanded", param["target"]), profile, param["path"])
        grouped.setdefault(param["device"], []).append({"path": param["path"], "value": value,
                                                        "unit": profile["native_unit"], "type": profile["kind"]})
    return [{"kind": "configure", "device": uid, "parameters": rows} for uid, rows in grouped.items()]


def _check_resources(definitions, writers):
    owners = {}
    for uid, spec in definitions.items():
        if uid not in writers:
            continue
        resources = [("declared", row["kind"], row["id"], row.get("slot")) for row in spec["resources"]]
        endpoint = endpoint_key(spec["endpoint"])
        shared = transport_resource(spec["endpoint"])
        identity = identity_key(spec["identity"])
        if endpoint:
            resources.append(("endpoint", endpoint))
        if shared:
            resources.append(("transport", shared))
        if identity:
            resources.append(("identity", identity))
        for resource in resources:
            owner = owners.setdefault(resource, uid)
            check(owner == uid, "resource_conflict", f"devices[{uid}].resources",
                  f"写入设备 {uid} 与 {owner} 共用物理资源 {resource}")


def _check_references(value, objects, path):
    if isinstance(value, dict):
        for key, item in value.items():
            _check_references(item, objects, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _check_references(item, objects, f"{path}[{i}]")
    elif isinstance(value, str) and value.startswith("sha256:"):
        asset(objects, value, path)


@dataclass(frozen=True)
class PreparedSnapshot:
    snapshot: CanonicalSnapshot
    diagnostics: tuple


def prepare(spec):
    """Compile a batch value, from declarations and assets alone."""
    fields(spec, "$", ("devices", "stop", "environment", "expect"),
           ("schema_version", "parameters", "tasks", "timing", "compiled", "externals",
            "plan", "uncontrolled", "objects", "presentation"))
    version = spec.get("schema_version", SCHEMA_VERSION)
    check(type(version) is int and version == SCHEMA_VERSION,
          "unsupported_snapshot_version", "schema_version", "不支持的运行快照版本")
    if "presentation" in spec:
        mapping(spec["presentation"], "presentation")
    notes = []
    objects = object_table(spec.get("objects", {}))
    device_rows, devices = _devices(spec["devices"], objects)
    externals = _externals(spec.get("externals", []))
    parameters = _parameter_rows(spec.get("parameters", []), devices, notes)
    plan = _plan(spec.get("plan", {}), parameters, devices, externals)
    timing, timing_programs, uncontrollable = compile_timing(spec.get("timing", []), devices, externals)
    wired = {channel["binding"].split("/", 1)[0] for row in timing for channel in row["channels"] if "binding" in channel}
    wired.update(link["target"].split("/", 1)[0] for row in timing for link in row["triggers"])
    for uid, device in devices.items():
        if device["endpoint"]["transport"] == "none":
            check(uid in externals or (uid in wired and device["status_source"] is None),
                  "invalid_external", f"devices[{uid}]", "需要声明外部协议或被动接线")
    tasks, waveforms = _tasks(spec.get("tasks", []), spec.get("compiled", []), devices, objects)
    for uid, entry in externals.items():
        uncontrollable.extend({"what": f"{uid}/{signal}", "why": "信号由外部参与者报告"} for signal in entry["declares"])
    uncontrolled = []
    for i, row in enumerate(array(spec.get("uncontrolled", []), "uncontrolled")):
        path = f"uncontrolled[{i}]"
        fields(row, path, ("what", "why"))
        uncontrolled.append({key: string(row[key], f"{path}.{key}") for key in ("what", "why")})
    seen = {item["what"] for item in uncontrolled}
    uncontrolled.extend(item for item in uncontrollable if item["what"] not in seen)
    params = list(parameters.values())
    compiled = parameter_programs(params, devices) + timing_programs + waveforms
    stop = _stop(spec["stop"], devices)
    _check_resources(devices, {row["device"] for row in compiled}
                     | {path.split("/", 1)[0] for path in stop["last_output"]})
    body = {"schema_version": SCHEMA_VERSION, "kind": "batch", "devices": device_rows,
            "parameters": params, "timing": timing, "tasks": tasks, "compiled": compiled,
            "externals": list(externals.values()), "plan": plan, "stop": stop,
            "environment": _environment(spec["environment"], devices, objects), "expect": _expect(spec["expect"], plan),
            "uncontrolled": uncontrolled}
    _check_references(body, objects, "$")
    for ref, entry in objects.items():
        if entry["encoding"] == "json":
            _check_references(entry["data"], objects, f"objects[{ref}]")
    body["objects"] = objects
    return PreparedSnapshot(CanonicalSnapshot.freeze(body), tuple(notes))


def definitions_from(body):
    return {row["id"]: body["objects"][row["revision"]]["data"] for row in body["devices"]}


def point_snapshot(batch_id, point, parameters, definitions):
    overrides, writes = {}, {}
    for path, value in point["overrides"].items():
        row = parameters[path]
        if value != row["target"]:
            overrides[path] = value
            writes[path] = _native_value(value, _profile_ref(definitions, row), path)
    return CanonicalSnapshot.freeze({"schema_version": SCHEMA_VERSION, "kind": "point",
                                     "parent": batch_id, "point_id": point["point_id"],
                                     "overrides": overrides, "compiled_overrides": writes})


def declared_point(batch, overrides=None, *, point_id=None):
    if overrides is not None:
        normalized = _overrides(overrides, {row["path"]: row for row in batch["parameters"]},
                                definitions_from(batch), "overrides", input_units=True)
    else:
        normalized = None
    matches = [row for row in batch["plan"]["points"]
               if (point_id is None or row["point_id"] == point_id)
               and (normalized is None or row["overrides"] == normalized)]
    check(len(matches) == 1, "invalid_plan", "plan.points", "请用点 ID 或其完整覆盖值确定唯一的冻结点")
    return matches[0]


def materialize_point(batch, delta):
    """Materialize a point solely from stored batch content and its delta."""
    for param in batch["parameters"]:
        if param["path"] in delta["overrides"]:
            param["target"] = delta["overrides"][param["path"]]
    for program in batch["compiled"]:
        if program["kind"] == "configure":
            for row in program["parameters"]:
                if row["path"] in delta["compiled_overrides"]:
                    row["value"] = delta["compiled_overrides"][row["path"]]
    old_plan = batch["plan"]
    batch["plan"] = {**old_plan, "axes": [], "order": "forward",
                     "points": [{"point_id": delta["point_id"], "overrides": delta["overrides"]}]}
    batch["expect"]["points"] = 1
    return batch
