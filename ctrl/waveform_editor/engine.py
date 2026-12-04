"""Finite nested schedules, explicit phase histories and ordered calibration chains."""
from copy import deepcopy

import numpy as np

from .recipe import ENVELOPES, evaluate


TRANSFORMS = {
    "gain": ("增益 / 偏置", {"gain": 1., "offset": 0.}),
    "square": ("平方", {}),
    "sqrt": ("平方根", {}),
    "polynomial": ("多项式", {"coefficients": [0., 1.]}),
    "lookup": ("查表映射", {"points": [[0., 0.], [1., 1.]]}),
    "aom": ("AOM 逆映射", {"input_max": 1., "output_max": 1., "power": True}),
    "iq": ("I/Q 矩阵校准", {"matrix": [[1., 0.], [0., 1.]], "offset": [0., 0.]}),
    "fir": ("FIR 预补偿", {"taps": [1.]}),
    "clip": ("显式限幅", {"low": -1., "high": 1.}),
}


def transform(kind):
    return dict(kind=kind, name=TRANSFORMS[kind][0], version="1", enabled=True,
                **deepcopy(TRANSFORMS[kind][1]))


def points_array(value, normalized=False):
    try:
        points = np.asarray(value, dtype=float)
    except (ValueError, TypeError) as exc:
        raise ValueError("控制点必须是两列数值") from exc
    if (points.ndim != 2 or points.shape[1] != 2 or not 2 <= len(points) <= 4096
            or not np.isfinite(points).all() or np.any(np.diff(points[:, 0]) <= 0)):
        raise ValueError("需要 2–4096 个递增的有限控制点")
    if normalized and (points[0, 0] != 0 or points[-1, 0] != 1):
        raise ValueError("曲线位置应从 0 到 1")
    return points


def validate_chain(chain, envelope=False):
    if not isinstance(chain, list) or len(chain) > 32:
        raise ValueError("校准链应包含至多 32 个有序步骤")
    for step in chain:
        if not isinstance(step, dict) or step.get("kind") not in TRANSFORMS:
            raise ValueError("未知校准步骤")
        kind = step["kind"]
        if envelope and kind in ("fir", "iq"):
            raise ValueError("FIR 和 I/Q 矩阵请放入输出校准链")
        if not isinstance(step.get("enabled", True), bool):
            raise ValueError("校准 enabled 应为布尔值")
        try:
            if kind == "gain":
                evaluate(step["gain"], {})
                evaluate(step["offset"], {})
            elif kind in ("polynomial", "fir"):
                coefficients = np.asarray(step["coefficients" if kind == "polynomial" else "taps"], dtype=float)
                if coefficients.ndim != 1 or not 1 <= len(coefficients) <= (32 if kind == "polynomial" else 512) or not np.isfinite(coefficients).all():
                    raise ValueError("系数需为有限的一维数组")
            elif kind == "lookup":
                points_array(step["points"])
            elif kind == "aom":
                if evaluate(step["input_max"], {}) <= 0 or evaluate(step["output_max"], {}) <= 0 or not isinstance(step["power"], bool):
                    raise ValueError("AOM 量程必须为正数，power 为布尔值")
            elif kind == "iq":
                matrix, offset = np.asarray(step["matrix"], dtype=float), np.asarray(step["offset"], dtype=float)
                if matrix.shape != (2, 2) or offset.shape != (2,) or not np.isfinite(matrix).all() or not np.isfinite(offset).all():
                    raise ValueError("需要 2×2 矩阵和两个偏置")
            elif kind == "clip" and evaluate(step["low"], {}) >= evaluate(step["high"], {}):
                raise ValueError("限幅下界应小于上界")
        except (KeyError, TypeError) as exc:
            raise ValueError(f"{TRANSFORMS[kind][0]} 的配置不完整") from exc


def chain_tail(chain):
    return sum(len(step["taps"]) - 1 for step in chain
               if step.get("enabled", True) and step["kind"] == "fir")


def apply_chain(values, chain):
    result = values.copy()
    for step in chain:
        if not step.get("enabled", True):
            continue
        kind = step["kind"]
        try:
            if kind in ("sqrt", "lookup", "aom", "clip"):
                if np.iscomplexobj(result) and np.any(abs(result.imag) > 1e-12):
                    raise ValueError("该变换需要实数输入；调制前的物理量映射请放入包络链")
                result = result.real
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                if kind == "gain":
                    result = result * evaluate(step["gain"], {}) + evaluate(step["offset"], {})
                elif kind == "square":
                    result = result ** 2
                elif kind == "sqrt":
                    if np.any(result < 0):
                        raise ValueError("平方根输入小于零")
                    result = np.sqrt(result)
                elif kind == "polynomial":
                    result = np.polynomial.polynomial.polyval(result, np.asarray(step["coefficients"], dtype=float))
                elif kind == "lookup":
                    points = points_array(step["points"])
                    if np.any(result < points[0, 0]) or np.any(result > points[-1, 0]):
                        raise ValueError("输入超出查表校准范围")
                    result = np.interp(result, points[:, 0], points[:, 1])
                elif kind == "aom":
                    normalized = result / evaluate(step["input_max"], {})
                    if np.any(normalized < 0) or np.any(normalized > 1):
                        raise ValueError("输入超出 AOM 校准范围 [0, input_max]")
                    if step["power"]:
                        normalized = np.sqrt(normalized)
                    result = 2 / np.pi * np.arcsin(normalized) * evaluate(step["output_max"], {})
                elif kind == "iq":
                    if not np.iscomplexobj(result):
                        raise ValueError("I/Q 矩阵需要复数基带输出")
                    iq = np.asarray(step["matrix"], dtype=float) @ np.vstack((result.real, result.imag))
                    iq += np.asarray(step["offset"], dtype=float)[:, None]
                    result = iq[0] + 1j * iq[1]
                elif kind == "fir":
                    result = np.convolve(result, np.asarray(step["taps"], dtype=float), mode="full")
                elif kind == "clip":
                    result = np.clip(result, evaluate(step["low"], {}), evaluate(step["high"], {}))
            if not np.isfinite(result).all():
                raise ValueError("输出包含非有限值")
        except (ValueError, FloatingPointError) as exc:
            raise ValueError(f"校准 {step.get('name', kind)} · {exc}") from exc
    return result


def parameter_values(definition):
    raw = definition["parameters"]
    if not isinstance(raw, dict) or len(raw) > 128:
        raise ValueError("共享参数应为至多 128 项的对象")
    values = {}
    pending = dict(raw)
    for _ in range(len(raw) + 1):
        progress = False
        for key in list(pending):
            if not isinstance(key, str) or not key.isidentifier():
                raise ValueError("参数名必须为标识符")
            try:
                value = evaluate(pending[key], values)
            except ValueError:
                continue
            values[key] = value
            del pending[key]
            progress = True
        if not pending:
            return values
        if not progress:
            raise ValueError("参数循环依赖、未知引用或无效表达式 · " + ", ".join(pending))
    raise ValueError("参数依赖无法解析")


def compile_plan(definition):
    """Resolve in integer sample coordinates; group tails participate in sequencing."""
    fs = evaluate(definition["sample_rate_hz"], {})
    if fs <= 0:
        raise ValueError("采样率必须大于零")
    parameters = parameter_values(definition)
    budget = [0, 0]

    def compile_rows(rows, origin, arrangement, gap, path, scope, depth):
        if depth > 8 or not isinstance(rows, list) or not 1 <= len(rows) <= 200:
            raise ValueError("每组需 1–200 项，嵌套深度至多 8 层")
        children = []
        cursor = origin
        for index, row in enumerate(rows):
            offset = cursor if arrangement == "sequence" else origin
            node = compile_row(row, offset, path + (index,), scope, depth)
            children.append(node)
            cursor = node["end"] + gap
        return children

    def compile_row(row, origin, path, scope, depth):
        if not isinstance(row, dict):
            raise ValueError("信号块必须为对象")
        try:
            if not isinstance(row.get("reset_phase", False), bool):
                raise ValueError("reset_phase 应为布尔值")
            if not isinstance(row.get("frame", "main"), str) or not row.get("frame", "main").strip():
                raise ValueError("相位参考名不能为空")
            repeat_value = evaluate(row.get("repeat", 1), parameters)
            if not repeat_value.is_integer() or not 1 <= repeat_value <= 200:
                raise ValueError("重复次数应为 1–200 整数")
            start_value = evaluate(row.get("start", 0), parameters)
            if start_value < 0:
                raise ValueError("起点或延时应非负")
            start = origin + round(start_value * fs)
            chain = row.get("transforms", [])
            validate_chain(chain)
            instances = []
            period = None
            for iteration in range(int(repeat_value)):
                budget[0] += 1
                if budget[0] > 4096:
                    raise ValueError("展开实例超过 4096 个")
                local_parameters = dict(parameters, iteration=iteration)
                at = start + iteration * (period or 0)
                instance_scope = scope
                if row.get("reset_phase", False):
                    instance_scope += f"/{path}:{iteration}"
                if "children" in row:
                    arrangement = row.get("arrangement", "parallel")
                    if arrangement not in ("sequence", "parallel"):
                        raise ValueError("组编排应为 sequence 或 parallel")
                    gap = evaluate(row.get("gap", 0), local_parameters)
                    if gap < 0:
                        raise ValueError("组内间隔应非负")
                    children = compile_rows(row["children"], at, arrangement, round(gap * fs), path, instance_scope, depth + 1)
                    content_end = max(child["end"] for child in children)
                    node = dict(children=children)
                else:
                    item = deepcopy(row)
                    if item.get("shape") not in ENVELOPES or item.get("output") not in ("direct", "modulated"):
                        raise ValueError("包络或输出类型无效")
                    if item.get("phase_reference") not in ("local", "global", "continuous", "hold"):
                        raise ValueError("相位策略无效")
                    for key in ("duration", "amplitude", "frequency", "end_frequency", "phase"):
                        item[key] = evaluate(row[key], local_parameters)
                    duration = round(item["duration"] * fs)
                    if duration < 1:
                        raise ValueError("每块至少需要一个采样点")
                    for key, upper in (("sigma", 1), ("edge", .5)):
                        item[key] = evaluate(row.get(key, .16), local_parameters)
                        if not 0 < item[key] <= upper:
                            raise ValueError(f"{key} 超出范围")
                    points_array(row["points"], normalized=True)
                    for key in ("frequency_points", "phase_points"):
                        if row.get(key):
                            points_array(row[key], normalized=True)
                    item["light_shift"] = evaluate(row.get("light_shift", 0), local_parameters)
                    validate_chain(row.get("envelope_transforms", []), envelope=True)
                    item["frame"] = str(row.get("frame", "main")) + instance_scope
                    content_end = at + duration
                    node = dict(item=item)
                end = content_end + chain_tail(chain)
                if not 0 <= at < end <= 2_000_000:
                    raise ValueError("输出样本位置超出范围")
                budget[1] += end - at
                if budget[1] > 8_000_000:
                    raise ValueError("配方累计计算量超过 800 万样本")
                node.update(start=at, content_end=content_end, end=end, transforms=chain,
                            path=path, name=str(row.get("name", "信号块")))
                instances.append(node)
                if period is None:
                    period_text = row.get("period", "auto")
                    period = end - at if period_text == "auto" else round(evaluate(period_text, parameters) * fs)
                    if repeat_value > 1 and period <= 0:
                        raise ValueError("重复周期应为正数")
            return dict(start=start, content_end=max(node["end"] for node in instances),
                        end=max(node["end"] for node in instances), children=instances, transforms=[], path=path)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            raise ValueError(f"块 {'.'.join(str(i + 1) for i in path)} · {exc}") from exc

    children = compile_rows(definition["blocks"], 0, "parallel", 0, (), "", 0)
    chain = definition.get("transforms", [])
    validate_chain(chain)
    tail = evaluate(definition.get("tail_s", 0), {})
    if tail < 0:
        raise ValueError("尾部空闲应非负")
    content_end = max(node["end"] for node in children)
    return dict(start=0, content_end=content_end, end=content_end + chain_tail(chain) + round(tail * fs),
                children=children, transforms=chain, path=(), tail=round(tail * fs))


def leaves(plan):
    if "item" in plan:
        yield plan
    else:
        for child in plan["children"]:
            yield from leaves(child)


def leaf_samples(node, fs, kind, frames):
    item = node["item"]
    count = node["content_end"] - node["start"]
    # Include the endpoint for trapezoidal integration and exact history transfer.
    local = np.arange(count + 1) / fs
    duration = count / fs
    u = local / duration
    envelope = np.ones(count + 1)
    shape = item["shape"]
    if shape == "gaussian":
        envelope = np.exp(-.5 * ((u - .5) / item["sigma"]) ** 2)
    elif shape == "flat_top":
        distance = np.maximum(np.maximum(item["edge"] - u, u - (1 - item["edge"])), 0) / item["edge"]
        envelope = np.exp(-4.5 * distance ** 2)
    elif shape == "ramp":
        envelope = u
    elif shape == "exponential":
        envelope = np.exp(-u / item["sigma"])
    elif shape == "points":
        points = points_array(item["points"])
        envelope = np.interp(u, points[:, 0], points[:, 1])
    amplitude = apply_chain(item["amplitude"] * envelope, item.get("envelope_transforms", []))
    if item["output"] == "direct":
        return amplitude[:-1].astype(complex if kind == "VSG" else float)
    frequency = np.linspace(item["frequency"], item["end_frequency"], count + 1)
    if item.get("frequency_points"):
        points = points_array(item["frequency_points"])
        frequency = np.interp(u, points[:, 0], points[:, 1])
    frequency = frequency + item["light_shift"] * abs(amplitude) ** 2
    if np.max(abs(frequency)) >= fs / 2:
        raise ValueError(f"{node['name']} · 含光移修正的频偏超出 Nyquist 范围")
    phase = np.concatenate(([0.], np.cumsum((frequency[:-1] + frequency[1:]) * np.pi / fs)))
    reference = item["phase_reference"]
    offset = 0.
    if reference == "global":
        offset = 2 * np.pi * item["frequency"] * node["start"] / fs
    elif reference in ("continuous", "hold"):
        frame = item["frame"]
        previous = frames.get(frame)
        if previous:
            if node["start"] < previous["end"]:
                raise ValueError(f"相位参考 {frame} 的信号块重叠，请分配独立参考")
            offset = previous["phase"]
            if reference == "continuous":
                offset += 2 * np.pi * previous["frequency"] * (node["start"] - previous["end"]) / fs
        frames[frame] = dict(end=node["content_end"], phase=offset + phase[-1], frequency=frequency[-1])
    phase += offset + np.deg2rad(item["phase"])
    if item.get("phase_points"):
        points = points_array(item["phase_points"])
        phase += np.deg2rad(np.interp(u, points[:, 0], points[:, 1]))
    if kind == "VSG":
        return amplitude[:-1] * np.exp(1j * phase[:-1])
    return amplitude[:-1] * np.cos(phase[:-1])


def render_plan(plan, fs, kind):
    frames = {}
    samples = {}
    for node in sorted(leaves(plan), key=lambda node: node["start"]):
        samples[id(node)] = leaf_samples(node, fs, kind, frames)

    def render(node):
        if "item" in node:
            values = samples.pop(id(node))
        else:
            values = np.zeros(node["content_end"] - node["start"], dtype=complex if kind == "VSG" else float)
            for child in node["children"]:
                data = render(child)
                first = child["start"] - node["start"]
                values[first:first + len(data)] += data
        result = apply_chain(values, node["transforms"])
        if node.get("tail", 0):
            result = np.pad(result, (0, node["tail"]))
        return result

    return render(plan)
