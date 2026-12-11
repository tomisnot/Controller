"""JSON contracts, explicit units and evidence; no GUI or hardware dependencies."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import math
from pathlib import PurePosixPath, PureWindowsPath
import re
from typing import Any


def now():
    return datetime.now(timezone.utc).isoformat()


def clone(value):
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


class DeviceError(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details

    def payload(self):
        return {"code": self.code, "message": str(self), "details": self.details}


def require(test, code, message, **details):
    if not test:
        raise DeviceError(code, message, **details)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}", value),
            "invalid_id", "身份必须为 1–96 个字母、数字、下划线、点或连字符")
    return value


def validate_driver_path(value):
    require(isinstance(value, str) and bool(value), "invalid_driver", "驱动必须声明模块路径")
    windows = PureWindowsPath(value)
    posix = PurePosixPath(value.replace("\\", "/"))
    require(not windows.drive and not windows.root and not posix.is_absolute()
            and ".." not in windows.parts and posix.suffix == ".py",
            "invalid_driver", "驱动必须是项目内的 Python 模块路径")
    return posix.as_posix()


@dataclass(frozen=True)
class Parameter:
    label: str
    kind: str = "number"
    unit: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple = ()
    readable: bool = True
    writable: bool = True
    max_items: int = 4096
    # 呈现提示：怎么编辑这个值。它不影响值本身，也不进快照哈希。
    widget: str = ""

    def parse_text(self, text, name="value"):
        if self.kind == "boolean":
            words = {"true": True, "false": False, "1": True, "0": False}
            key = text.strip().lower()
            require(key in words, "invalid_value", f"{name} 请输入 true/false 或 1/0")
            value = words[key]
        else:
            parse = {"number": float, "integer": int, "string": str, "samples": json.loads}
            value = parse[self.kind](text)
        return self.validate(value, name)

    def validate(self, value, name="value"):
        if self.kind in ("number", "integer"):
            valid = type(value) in (int, float) and math.isfinite(value)
            if self.kind == "integer":
                valid = type(value) is int
            require(valid, "invalid_value", f"{name} 需要有限{self.kind}数值", field=name)
            require(self.minimum is None or value >= self.minimum, "out_of_range", f"{name} 低于下限", field=name)
            require(self.maximum is None or value <= self.maximum, "out_of_range", f"{name} 超过上限", field=name)
        elif self.kind == "boolean":
            require(type(value) is bool, "invalid_value", f"{name} 需要布尔值", field=name)
        elif self.kind == "string":
            require(isinstance(value, str) and len(value) <= 4096, "invalid_value", f"{name} 需要不超过 4096 字的字符串")
        elif self.kind == "samples":
            require(isinstance(value, list) and 1 <= len(value) <= self.max_items,
                    "invalid_value", f"{name} 样本数应为 1–{self.max_items}")
            scalar = Parameter(self.label, minimum=self.minimum, maximum=self.maximum)
            for v in value:
                scalar.validate(v, name)
        else:
            raise DeviceError("invalid_schema", f"未知参数类型 {self.kind}")
        require(not self.choices or value in self.choices, "invalid_choice", f"{name} 不在允许选项内", field=name)
        return clone(value)

    def __post_init__(self):
        require(self.kind in {"number", "integer", "boolean", "string", "samples"}, "invalid_schema", "未知参数类型")
        require(type(self.readable) is bool and type(self.writable) is bool, "invalid_schema", "读写声明必须是布尔值")
        require(isinstance(self.choices, (list, tuple)), "invalid_schema", "选项必须是列表")
        for bound in (self.minimum, self.maximum):
            require(bound is None or (type(bound) in (int, float) and math.isfinite(bound)), "invalid_schema", "量程必须有限")
        require(self.minimum is None or self.maximum is None or self.minimum <= self.maximum,
                "invalid_schema", "量程上下限顺序错误")
        require(type(self.max_items) is int and 1 <= self.max_items <= 200_000, "invalid_schema", "样本上限无效")
        require(self.widget in WIDGETS, "invalid_schema", "未知参数控件", field=self.widget)


@dataclass(frozen=True)
class Action:
    label: str
    parameters: dict[str, Parameter] = field(default_factory=dict)
    mutates: bool = True

    def __post_init__(self):
        require(type(self.mutates) is bool, "invalid_schema", "副作用声明必须是布尔值")

    def validate(self, args):
        require(isinstance(args, dict) and set(args) == set(self.parameters),
                "invalid_arguments", "动作参数必须与能力声明一致", required=list(self.parameters))
        return {k: p.validate(args[k], k) for k, p in self.parameters.items()}


KINDS = ("simple", "complex", "independent", "timing")
WIDGETS = ("", "auto", "line", "scientific", "combo", "multiline", "richtext", "color")


@dataclass(frozen=True)
class DeviceSpec:
    id: str
    label: str
    driver: str
    parameters: dict[str, Parameter] = field(default_factory=dict)
    actions: dict[str, Action] = field(default_factory=dict)
    channels: dict[str, dict] = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    simulated: bool = True
    capability_version: str = "1"
    endpoint: dict | None = None
    identity: dict = field(default_factory=lambda: {"kind": "manual"})
    resource_id: str = ""
    category: str = "未分类"
    # 设备类别（人填）：简单 / 复杂 / 独立 / 时序。它决定注册时要填哪些字段。
    kind: str = "simple"
    status_source: str | None = None
    # 前端块模块：项目内的 .py，需提供 build_block(device, ports, parent, values)。
    # 空表示按 kind 取默认块；复杂设备必须声明（发布时校验）。
    frontend: str = ""
    # 地址解析模块：项目内的纯 .py，需提供 apply(devices, path, value)。
    # 空表示该设备只接受主干的三条通用地址。
    values: str = ""

    def __post_init__(self):
        from .addressing import normalize_endpoint, normalize_identity, text

        identifier(self.id)
        require(isinstance(self.label, str) and bool(self.label.strip()), "invalid_schema", "设备显示名称不能为空")
        require(type(self.simulated) is bool, "invalid_schema", "后端类型声明必须是布尔值")
        require(all(isinstance(value, dict) for value in
                    (self.parameters, self.actions, self.channels, self.settings)),
                "invalid_schema", "参数、动作、通道与设置必须是对象")
        require(self.settings.keys() <= {"timing"},
                "invalid_schema", "设置只允许 timing")
        text(self.capability_version, "capability_version")
        for name in (*self.parameters, *self.actions, *self.channels):
            identifier(name)
        endpoint = normalize_endpoint(self.endpoint if self.endpoint is not None else {"transport": "unconfigured"})
        if endpoint["transport"] == "none":
            require(not self.actions and not any(parameter.writable for parameter in self.parameters.values()),
                    "invalid_schema", "无命令通道的设备不能声明可写参数或设备操作")
        if self.driver or endpoint["transport"] != "none":
            object.__setattr__(self, "driver", validate_driver_path(self.driver))
        if self.frontend:
            object.__setattr__(self, "frontend", validate_driver_path(self.frontend))
        if self.values:
            object.__setattr__(self, "values", validate_driver_path(self.values))
        require(isinstance(self.resource_id, str), "invalid_schema", "物理资源 ID 必须为文本")
        if self.resource_id:
            identifier(self.resource_id)
        if self.status_source is not None:
            text(self.status_source, "status_source")
        require(self.kind in KINDS, "invalid_schema", "设备类别只能是简单、复杂、独立或时序")
        if self.kind == "independent":
            require(endpoint["transport"] == "none", "invalid_schema",
                    "独立设备没有命令通道，端点必须是 none")
        if self.kind == "timing":
            require(isinstance(self.settings.get("timing"), dict), "invalid_schema",
                    "时序设备必须声明 settings.timing")
        object.__setattr__(self, "category", text(self.category, "category"))
        object.__setattr__(self, "identity", normalize_identity(self.identity))
        object.__setattr__(self, "endpoint", endpoint)

    def to_dict(self):
        data = clone(asdict(self))
        for key in ("frontend", "values"):
            if not data.get(key):
                data.pop(key, None)
        for row in data.get("parameters", {}).values():
            if not row.get("widget"):
                row.pop("widget", None)
        return data

    @classmethod
    def from_dict(cls, raw):
        raw = clone(raw)
        raw["parameters"] = {k: Parameter(**v) for k, v in raw.get("parameters", {}).items()}
        raw["actions"] = {k: Action(v["label"], {n: Parameter(**p) for n, p in v.get("parameters", {}).items()},
                                    v.get("mutates", True)) for k, v in raw.get("actions", {}).items()}
        return cls(**raw)


@dataclass(frozen=True)
class Observation:
    """An acknowledgment is not a physical measurement. Drivers must state their evidence."""
    value: Any
    source: str
    quality: str = "confirmed"
    observed_at: str = field(default_factory=now)

    def to_dict(self):
        require(self.quality in {"sent", "confirmed", "measured"}, "driver_contract", "无效的观测证据等级")
        require(bool(self.source), "driver_contract", "观测必须带来源")
        return {**clone(asdict(self)), "stale": False}
