"""Compact, shared pulse recipes used by the quick and composition views."""
from copy import deepcopy
import ast
import math
import operator

ENVELOPES = {"rect": "平顶", "gaussian": "高斯", "flat_top": "平顶高斯",
             "ramp": "线性边沿", "exponential": "指数", "points": "控制点"}
TEMPLATES = {"single": "单脉冲", "echo": "回波", "chirp": "往返扫频",
             "tones": "四音叠加", "train": "脉冲列", "free": "主链 + 自由脉冲"}
PARAMETERS = {"width": ("宽度", "µs", 1e-6), "gap": ("间隔", "µs", 1e-6),
              "amplitude": ("强度", "", 1), "frequency": ("频率 / 频偏", "MHz", 1e6),
              "spacing": ("音间距 / 扫宽", "MHz", 1e6), "count": ("次数", "", 1)}


def evaluate(value, parameters):
    """Evaluate a bounded arithmetic expression without executing Python code."""
    if isinstance(value, bool):
        raise ValueError("参数需要数值或算术表达式")
    if isinstance(value, (int, float)):
        result = float(value)
    else:
        source = str(value).strip()
        if len(source) > 256:
            raise ValueError("表达式超过 256 字符")
        try:
            tree = ast.parse(source, mode="eval")
        except SyntaxError as exc:
            raise ValueError("表达式语法错误") from exc
        operations = {ast.Add: operator.add, ast.Sub: operator.sub,
                      ast.Mult: operator.mul, ast.Div: operator.truediv}

        def visit(node):
            if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                return float(node.value)
            if isinstance(node, ast.Name) and node.id in parameters:
                return float(parameters[node.id])
            if isinstance(node, ast.BinOp) and type(node.op) in operations:
                return operations[type(node.op)](visit(node.left), visit(node.right))
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                return visit(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
            raise ValueError("只支持参数名、数值及 + − × / 运算")

        try:
            result = visit(tree.body)
        except (ZeroDivisionError, OverflowError, RecursionError) as exc:
            raise ValueError("表达式计算失败") from exc
    if not math.isfinite(result):
        raise ValueError("参数必须是有限数值")
    return result


def block(name="脉冲", **updates):
    result = dict(name=name, shape="gaussian", start="0", duration="width",
                  amplitude="amplitude", frequency="frequency", end_frequency="frequency",
                  phase="0", phase_reference="local", output="modulated", sigma=0.16,
                  edge=0.2, repeat="1", period="width + gap", points=[[0, 0], [0.5, 1], [1, 0]])
    result.update(updates)
    return result


def preset(kind="AWG", name="single"):
    rows = [block()]
    if name == "echo":
        rows = [block("写入"), block("回波", start="width + gap", duration="2 * width", phase="90"),
                block("读出", start="3 * width + 2 * gap")]
    elif name == "chirp":
        rows = [block("去程", shape="flat_top", frequency="frequency - spacing / 2",
                      end_frequency="frequency + spacing / 2"),
                block("回程", shape="flat_top", start="width + gap",
                      frequency="frequency + spacing / 2", end_frequency="frequency - spacing / 2")]
    elif name == "tones":
        rows = [block(f"分量 {i + 1}", amplitude="amplitude / 4",
                      frequency=f"frequency + {i - 1.5} * spacing",
                      end_frequency=f"frequency + {i - 1.5} * spacing") for i in range(4)]
    elif name == "train":
        rows = [block("脉冲列", repeat="count")]
    elif name == "free":
        rows = [block("主链", amplitude="amplitude / 2", repeat="count"),
                block("自由脉冲", start="1.5 * width", duration="2 * width",
                      amplitude="amplitude / 2", phase="90")]
    return dict(schema_version=2, kind=kind, name=TEMPLATES[name], template=name,
                mode="segments", sample_rate_hz=100e6, duration_s=10e-6,
                carrier_hz=6.8e9, power_dbm=-10., parameters=dict(width=2e-6, gap=1e-6,
                amplitude=0.6, frequency=2e6, spacing=1e6, count=4), blocks=rows,
                tail_s=0., script="samples = np.zeros(len(t))\n", script_params={})


def group(name="脉冲组", children=None, **updates):
    result = dict(name=name, children=children or [block()], arrangement="parallel",
                  start="0", repeat="1", period="auto", gap="0", reset_phase=False,
                  transforms=[])
    result.update(updates)
    return result


def resolve(definition):
    from .engine import compile_plan, leaves
    fs = float(definition["sample_rate_hz"])
    result = []
    for node in leaves(compile_plan(definition)):
        item = deepcopy(node["item"])
        item.update(start=node["start"] / fs, end=node["end"] / fs,
                    duration=(node["content_end"] - node["start"]) / fs,
                    repeat=1, period=0., path=node["path"])
        result.append(item)
    return result


def validate_recipe(definition, kind="AWG"):
    import json
    from . import limits
    from .engine import compile_plan
    result = deepcopy(definition)
    if result.get("kind") != kind or result.get("mode") not in ("segments", "script"):
        raise ValueError("配方的设备类型或生成来源无效")
    if not isinstance(result.get("name"), str) or not result["name"].strip():
        raise ValueError("请填写配方名称")
    fs = evaluate(result.get("sample_rate_hz"), {})
    if not 0 < fs <= limits.MAX_SAMPLE_RATE:
        raise ValueError("采样率超出范围")
    result["sample_rate_hz"] = fs
    plan = compile_plan(result)
    duration = plan["end"] / fs
    if result["mode"] == "script":
        duration = evaluate(result.get("duration_s"), {})
    if not 2 <= round(duration * fs) <= limits.MAX_SAMPLES:
        raise ValueError(f"输出需要 {round(duration * fs):,} 点，上限 {limits.MAX_SAMPLES:,}")
    result.update(duration_s=duration, tail_s=evaluate(result.get("tail_s", 0), {}))
    for key in ("carrier_hz", "power_dbm"):
        result[key] = evaluate(result.get(key), {})
    if result["carrier_hz"] <= 0:
        raise ValueError("载波频率必须大于零")
    if not isinstance(result.get("script"), str) or len(result["script"]) > 100000:
        raise ValueError("脚本无效或过长")
    if not isinstance(result.get("script_params"), dict):
        raise ValueError("脚本参数应为 JSON 对象")
    json.dumps(result, allow_nan=False)
    return result


def synthesize_recipe(definition, t, fs, kind):
    from .engine import compile_plan, render_plan
    return render_plan(compile_plan(definition), fs, kind)
