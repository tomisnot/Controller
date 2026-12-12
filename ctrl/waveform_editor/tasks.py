"""Task-definition protocol and compilation. No Qt, instruments or bundled examples.

TASK is a literal metadata dictionary; build(parameters, profile) returns a v2
waveform definition. Loading metadata never executes source. Compilation executes
trusted local Python and must run in a worker when called by an interactive UI.
"""
import ast
from copy import deepcopy
import hashlib
import math
from pathlib import Path
import re


class TaskDefinition:
    def __init__(self, source):
        if not isinstance(source, str) or len(source.encode("utf-8")) > 100_000:
            raise ValueError("任务代码必须是 UTF-8 文本，且不超过 100 KB")
        try:
            tree = ast.parse(source)
            compile(tree, "<waveform-task>", "exec")
            assignments = [n.value for n in tree.body if isinstance(n, ast.Assign)
                           and any(isinstance(t, ast.Name) and t.id == "TASK" for t in n.targets)]
            if len(assignments) != 1:
                raise ValueError("任务代码需要一个 TASK = {...} 字面量声明")
            meta = ast.literal_eval(assignments[0])
        except (SyntaxError, TypeError, RecursionError) as exc:
            raise ValueError(f"任务代码语法或 TASK 声明无效：{exc}") from exc
        if not isinstance(meta, dict) or meta.get("schema_version") != 1:
            raise ValueError("TASK.schema_version 必须为 1")
        for key in ("id", "version", "name", "kind"):
            if not isinstance(meta.get(key), str) or not meta[key].strip():
                raise ValueError(f"TASK 缺少非空字段 {key}")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", meta["id"]) or meta["kind"] not in ("AWG", "VSG"):
            raise ValueError("任务 ID 或输出类型无效")
        if not any(isinstance(n, ast.FunctionDef) and n.name == "build" for n in tree.body):
            raise ValueError("需要定义 build(parameters, profile) 函数")
        fields = meta.get("parameters")
        if not isinstance(fields, list) or len(fields) > 64:
            raise ValueError("TASK.parameters 需要至多 64 项参数声明")
        seen = set()
        for field in fields:
            if not isinstance(field, dict):
                raise ValueError("每个参数必须是字典")
            key = field.get("key", "")
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", key) or key in seen:
                raise ValueError("参数键无效或重复")
            seen.add(key)
            if not isinstance(field.get("label"), str) or not isinstance(field.get("unit", ""), str):
                raise ValueError(f"{key} 缺少显示名称或单位无效")
            if field.get("type") not in ("number", "integer", "boolean", "enum") or "default" not in field:
                raise ValueError(f"{key} 的类型或默认值无效")
            if field["type"] == "enum":
                choices = field.get("choices")
                if not isinstance(choices, list) or not choices or not all(isinstance(c, str) for c in choices):
                    raise ValueError(f"{key} 的枚举选项需要非空字符串列表")
            for bound in ("minimum", "maximum"):
                if bound in field and (type(field[bound]) not in (int, float) or not math.isfinite(field[bound])):
                    raise ValueError(f"{key} 的范围必须是有限数值")
        raw_channels = meta.get("channels")
        if raw_channels is None:
            raw_channels = [{"key": "out", "label": "输出"}]
        elif isinstance(raw_channels, int) and not isinstance(raw_channels, bool):
            raw_channels = [{"key": str(index + 1)} for index in range(raw_channels)]
        if not isinstance(raw_channels, list) or not 1 <= len(raw_channels) <= 8:
            raise ValueError("TASK.channels 需要 1..8 个通道声明")
        channels, labels = [], {}
        for item in raw_channels:
            if isinstance(item, str):
                key, label = item, item
            elif isinstance(item, dict):
                key, label = item.get("key"), item.get("label") or item.get("key")
            else:
                raise ValueError("TASK.channels 的每一项需要字符串或 {key,label}")
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", key):
                raise ValueError("TASK.channels 通道 key 无效")
            if key in labels:
                raise ValueError(f"TASK.channels 通道重复：{key}")
            channels.append(key)
            labels[key] = str(label)
        self.channels, self.channel_labels = tuple(channels), labels
        self.source, self.meta = source, deepcopy(meta)
        self.sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
        self.validate_parameters(self.defaults())

    @classmethod
    def from_file(cls, path):
        path = Path(path)
        if path.stat().st_size > 100_000:
            raise ValueError("任务文件超过 100 KB")
        return cls(path.read_text(encoding="utf-8-sig"))

    def defaults(self):
        return {p["key"]: p["default"] for p in self.meta["parameters"]}

    def validate_parameters(self, values):
        if not isinstance(values, dict) or set(values) != set(self.defaults()):
            raise ValueError("任务参数必须与声明完全一致")
        for p in self.meta["parameters"]:
            value, kind = values[p["key"]], p["type"]
            if kind in ("number", "integer"):
                if type(value) not in (float, int) or not math.isfinite(value):
                    raise ValueError(f"{p['label']} 需要有限数值")
                if kind == "integer" and type(value) is not int:
                    raise ValueError(f"{p['label']} 需要整数")
                if value < p.get("minimum", -math.inf) or value > p.get("maximum", math.inf):
                    raise ValueError(f"{p['label']} 超出范围")
            elif kind == "boolean" and type(value) is not bool:
                raise ValueError(f"{p['label']} 需要布尔值")
            elif kind == "enum" and value not in p["choices"]:
                raise ValueError(f"{p['label']} 不在枚举选项内")
        return deepcopy(values)

    def instance(self, parameters=None):
        return dict(schema_version=3, mode="specialized", kind=self.meta["kind"], name=self.meta["name"],
                    task=dict(id=self.meta["id"], version=self.meta["version"], sha256=self.sha256,
                              source=self.source, channels=list(self.channels)),
                    parameters=self.validate_parameters(self.defaults() if parameters is None else parameters))

    def group_id(self, channels):
        """Stable identity of one task instance over a concrete channel set."""
        return hashlib.sha256(f"{self.sha256}|{','.join(channels)}".encode("utf-8")).hexdigest()[:16]

    def slice(self, channel, parameters, group):
        """One channel's schema-3 slice of a (possibly multi-channel) task."""
        instance = self.instance(parameters)
        instance["task"]["group"] = group
        instance["task"]["channel"] = str(channel)
        return instance


def validate_instance(instance, kind="AWG"):
    if not isinstance(instance, dict) or instance.get("schema_version") != 3 or instance.get("mode") != "specialized":
        raise ValueError("专用方案需要 schema_version=3、mode=specialized")
    snapshot = instance.get("task")
    if not isinstance(snapshot, dict):
        raise ValueError("专用方案缺少任务源代码快照")
    task = TaskDefinition(snapshot.get("source"))
    if any(snapshot.get(k) != v for k, v in (("id", task.meta["id"]), ("version", task.meta["version"]), ("sha256", task.sha256))):
        raise ValueError("任务快照标识、版本或内容摘要不匹配")
    if task.meta["kind"] != kind or instance.get("kind") != kind:
        raise ValueError("任务与输出类型不匹配")
    result = task.instance(task.validate_parameters(instance.get("parameters")))
    for key in ("channel", "group"):
        if snapshot.get(key):
            result["task"][key] = snapshot[key]
    return result


def compile_task(instance, kind="AWG"):
    from .model import task_profile, validate_definition
    instance = validate_instance(instance, kind)
    namespace = {"__name__": "waveform_task"}
    exec(compile(instance["task"]["source"], f"<task:{instance['task']['id']}>", "exec"), namespace)
    definition = namespace["build"](deepcopy(instance["parameters"]),
                                     task_profile(kind, instance["task"].get("channel")))
    if not isinstance(definition, dict) or definition.get("schema_version") != 2:
        raise ValueError("build 必须返回 schema_version=2 的波形定义")
    return validate_definition(definition, kind)


def generate_task(instance, kind="AWG"):
    from .model import generate
    definition = compile_task(instance, kind)
    return definition, generate(definition, kind)
