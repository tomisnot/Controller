"""Thin document format for a TTL pattern: one JSON object, strict, versioned.

    {
      "format": "ttl-pattern",
      "version": 2,
      "timebase": {"unit_ps": 1000, "origin": null},
      "window": 1000,
      "channels": [
        {"id": "A", "kind": "digital", "name": "EOM 420", "initial_value": 0, "next_index": 2,
         "edges": [{"id": "A:0", "value": 1, "at": 10},
                   {"id": "A:1", "value": 0, "ref": "A:0", "delay": 50}]},
        {"id": "Vx", "kind": "analog", "name": "Vx", "initial_value": 0.0, "next_index": 1,
         "edges": [{"id": "Vx:0", "value": 3.4, "at": 20}]}
      ],
      "dimensions": [{"kind": "link", "a": "A:0", "b": "A:1", "label": ""}]
    }

The format carries no device information: resolution, channel count and edge
budget are injected by the host, and ``origin`` stays ``null`` until a host
binds the pattern to a trigger.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .model import (DIGITAL, KINDS, Channel, Dimension, Edge, Issue,
                    PatternError, Timebase, TTLPattern)

FORMAT_NAME = "ttl-pattern"
FORMAT_VERSION = 2

TOP_KEYS = {"format", "version", "timebase", "window", "channels", "dimensions", "markers"}
TIMEBASE_KEYS = {"unit_ps", "origin"}
CHANNEL_KEYS = {"id", "kind", "name", "initial_value", "initial_level", "next_index", "edges"}
EDGE_KEYS = {"id", "value", "level", "at", "ref", "delay"}
DIMENSION_KEYS = {"kind", "a", "b", "label"}

FIELD_SPEC = (
    ("format", "string", "是", f'固定为 "{FORMAT_NAME}"'),
    ("version", "int", "是", f"当前 {FORMAT_VERSION}"),
    ("timebase.unit_ps", "int > 0", "是", "一个 tick 等于多少皮秒（设备分辨率）"),
    ("timebase.origin", "string | null", "是", "时间原点声明；接主程序前保持 null"),
    ("window", "int > 0", "是", "窗口长度，单位 tick，半开区间 [0, window)"),
    ("channels[]", "array", "是", "通道顺序即界面呈现顺序"),
    ("channels[].id", "string", "是", "通道标识，稳定唯一"),
    ("channels[].kind", '"digital" | "analog"', "否", '缺省 "digital"'),
    ("channels[].name", "string", "否", "显示名"),
    ("channels[].initial_value", "number", "是", "t=0 时的值：数字 0/1，模拟电压（V）"),
    ("channels[].next_index", "int >= 0", "否", "下一个边沿序号；缺省时按已有 id 推导"),
    ("channels[].edges[]", "array", "是", "按时间递增（可为相对引用）"),
    ("edges[].id", "string", "是", "通道内稳定唯一，形如 A:0"),
    ("edges[].value", "number", "是", "跳变后的值：数字 0/1，模拟电压（V）"),
    ("edges[].at", "int", "二选一", "绝对时刻（tick）"),
    ("edges[].ref", "string", "二选一", "参考边沿 id"),
    ("edges[].delay", "int", "二选一", "相对参考边沿的延时（tick，可为负）"),
    ("dimensions[]", "array", "否", "尺寸标注，纯显示；link 会同步到边沿引用"),
    ("dimensions[].kind", '"link" | "note"', "是", "约束型 / 派生型"),
    ("dimensions[].a", "string", "是", "起点边沿 id"),
    ("dimensions[].b", "string", "是", "终点边沿 id"),
    ("dimensions[].label", "string", "否", "自定义文字"),
    ("markers[]", "int", "否", "仅用于编辑的列分隔（不产生电平变化）"),
)


class SpecError(PatternError):
    """The document is not a valid TTL pattern."""

    def __init__(self, issues: list[Issue]):
        self.issues = issues
        text = "; ".join(f"{item.path}: {item.message}" for item in issues[:4])
        super().__init__(f"{len(issues)} 个问题: {text}", issues[0].path if issues else "")


@dataclass
class LoadResult:
    pattern: TTLPattern | None
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.pattern is not None and not any(
            item.severity == "error" for item in self.issues)

    @property
    def warnings(self) -> list[Issue]:
        return [item for item in self.issues if item.severity == "warning"]


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #
def load_document(raw: Any) -> LoadResult:
    """Parse and validate a document; never raises for bad input."""
    problems: list[Issue] = []
    pattern = _parse(raw, problems)
    if pattern is not None:
        problems.extend(pattern.issues())
    errors = [item for item in problems if item.severity == "error"]
    return LoadResult(None if errors else pattern, problems)


def pattern_from_dict(raw: dict) -> TTLPattern:
    """Strict variant used by code that wants an exception on bad input."""
    result = load_document(raw)
    if not result.ok:
        raise SpecError([item for item in result.issues
                         if item.severity == "error"] or result.issues)
    return result.pattern  # type: ignore[return-value]


def loads(text: str) -> LoadResult:
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        return LoadResult(None, [Issue("$", f"JSON 解析失败: {exc}")])
    return load_document(raw)


def dumps(pattern: TTLPattern, indent: int | None = 2) -> str:
    return json.dumps(pattern.to_dict(), ensure_ascii=False, indent=indent)


# --------------------------------------------------------------------------- #
# parsing
# --------------------------------------------------------------------------- #
def _parse(raw: Any, problems: list[Issue]) -> TTLPattern | None:
    if not isinstance(raw, dict):
        problems.append(Issue("$", "文档必须是 JSON 对象"))
        return None
    _unknown_keys(raw, TOP_KEYS, "", problems)

    if raw.get("format") != FORMAT_NAME:
        problems.append(Issue("format", f'必须是 "{FORMAT_NAME}"'))
    if raw.get("version") != FORMAT_VERSION:
        problems.append(Issue("version", f"只支持版本 {FORMAT_VERSION}，收到 {raw.get('version')!r}"))

    timebase = _parse_timebase(raw.get("timebase"), problems)
    window = _positive_int(raw.get("window"), "window", problems)
    channels = _parse_channels(raw.get("channels"), problems)
    dimensions = _parse_dimensions(raw.get("dimensions"), problems, channels)
    markers = _parse_markers(raw.get("markers"), problems)

    if _has_error(problems) or timebase is None or window is None:
        return None
    try:
        return TTLPattern(timebase=timebase, window=window, channels=channels,
                          dimensions=dimensions, markers=markers)
    except PatternError as exc:
        problems.append(Issue(exc.path or "$", str(exc)))
        return None


def _parse_timebase(raw: Any, problems: list[Issue]) -> Timebase | None:
    if not isinstance(raw, dict):
        problems.append(Issue("timebase", "缺少 timebase 对象"))
        return None
    _unknown_keys(raw, TIMEBASE_KEYS, "timebase", problems)
    unit = _positive_int(raw.get("unit_ps"), "timebase.unit_ps", problems)
    origin = raw.get("origin")
    if origin is not None and not isinstance(origin, str):
        problems.append(Issue("timebase.origin", "origin 必须是字符串或 null"))
        origin = None
    if unit is None:
        return None
    return Timebase(unit_ps=unit, origin=origin)


def _parse_channels(raw: Any, problems: list[Issue]) -> list[Channel]:
    if not isinstance(raw, list) or not raw:
        problems.append(Issue("channels", "channels 必须是非空数组"))
        return []
    channels: list[Channel] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        path = f"channels[{index}]"
        if not isinstance(item, dict):
            problems.append(Issue(path, "通道必须是对象"))
            continue
        _unknown_keys(item, CHANNEL_KEYS, path, problems)
        channel_id = item.get("id")
        if not isinstance(channel_id, str) or not channel_id:
            problems.append(Issue(f"{path}.id", "通道 id 必须是非空字符串"))
            continue
        if channel_id in seen:
            problems.append(Issue(f"{path}.id", f"通道 id 重复: {channel_id}"))
            continue
        seen.add(channel_id)
        kind = item.get("kind", DIGITAL)
        if kind not in KINDS:
            problems.append(Issue(f"{path}.kind", '通道类型必须是 "digital" 或 "analog"'))
            kind = DIGITAL
        raw_initial = item.get("initial_value", item.get("initial_level", 0))
        initial = _number(raw_initial, f"{path}.initial_value", problems)
        if initial is None:
            initial = 0.0
        edges, highest = _parse_edges(item.get("edges"), path, kind, problems)
        declared = 0
        if item.get("next_index") is not None:
            value = _int(item.get("next_index"), f"{path}.next_index", problems)
            if value is not None and value < 0:
                problems.append(Issue(f"{path}.next_index", "不能为负"))
            else:
                declared = int(value or 0)
        channels.append(Channel(id=channel_id, kind=kind,
                                name=str(item.get("name") or channel_id),
                                initial_value=float(initial), edges=edges,
                                next_index=max(highest + 1, declared)))
    return channels


def _parse_edges(raw: Any, path: str, kind: str,
                 problems: list[Issue]) -> tuple[list[Edge], int]:
    if raw is None:
        return [], -1
    if not isinstance(raw, list):
        problems.append(Issue(f"{path}.edges", "edges 必须是数组"))
        return [], -1
    edges: list[Edge] = []
    used: set[str] = set()
    highest = -1
    for index, item in enumerate(raw):
        edge_path = f"{path}.edges[{index}]"
        if not isinstance(item, dict):
            problems.append(Issue(edge_path, "边沿必须是对象"))
            continue
        _unknown_keys(item, EDGE_KEYS, edge_path, problems)
        edge_id = item.get("id")
        if not isinstance(edge_id, str) or not edge_id:
            problems.append(Issue(f"{edge_path}.id", "边沿 id 必须是非空字符串"))
            continue
        if edge_id in used:
            problems.append(Issue(f"{edge_path}.id", f"边沿 id 重复: {edge_id}"))
            continue
        used.add(edge_id)
        highest = max(highest, _edge_ordinal(edge_id))
        raw_value = item.get("value", item.get("level"))
        if raw_value is None:
            problems.append(Issue(f"{edge_path}.value", "缺少跳变后的值"))
            continue
        value = _number(raw_value, f"{edge_path}.value", problems)
        if value is None:
            continue
        has_at = item.get("at") is not None
        has_ref = item.get("ref") is not None
        if has_at == has_ref:
            problems.append(Issue(edge_path, "at 与 (ref, delay) 必须二选一"))
            continue
        if has_at:
            at = _int(item.get("at"), f"{edge_path}.at", problems)
            if at is None:
                continue
            edges.append(Edge(id=edge_id, value=float(value), at=at))
        else:
            reference = item.get("ref")
            delay = _int(item.get("delay"), f"{edge_path}.delay", problems)
            if not isinstance(reference, str) or delay is None:
                problems.append(Issue(edge_path, "相对边沿需要 ref 字符串与 delay 整数"))
                continue
            edges.append(Edge(id=edge_id, value=float(value), ref=reference, delay=delay))
    return edges, highest


def _parse_markers(raw: Any, problems: list[Issue]) -> list[int]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        problems.append(Issue("markers", "markers 必须是数组"))
        return []
    markers: list[int] = []
    for index, item in enumerate(raw):
        value = _int(item, f"markers[{index}]", problems)
        if value is not None:
            markers.append(value)
    return markers


def _parse_dimensions(raw: Any, problems: list[Issue],
                      channels: list[Channel]) -> list[Dimension]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        problems.append(Issue("dimensions", "dimensions 必须是数组"))
        return []
    edge_ids = {edge.id for channel in channels for edge in channel.edges}
    dimensions: list[Dimension] = []
    for index, item in enumerate(raw):
        path = f"dimensions[{index}]"
        if not isinstance(item, dict):
            problems.append(Issue(path, "标注必须是对象"))
            continue
        _unknown_keys(item, DIMENSION_KEYS, path, problems)
        kind = item.get("kind")
        if kind not in ("link", "note"):
            problems.append(Issue(f"{path}.kind", 'kind 必须是 "link" 或 "note"'))
            continue
        a, b = item.get("a"), item.get("b")
        if a not in edge_ids or b not in edge_ids:
            problems.append(Issue(path, "标注引用了不存在的边沿"))
            continue
        dimensions.append(Dimension(kind=kind, a=a, b=b,
                                    label=str(item.get("label") or "")))
    return dimensions


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _has_error(problems: list[Issue]) -> bool:
    return any(item.severity == "error" for item in problems)


def _unknown_keys(raw: dict, allowed: set[str], path: str, problems: list[Issue]) -> None:
    for key in raw:
        if key not in allowed:
            where = f"{path}.{key}" if path else key
            problems.append(Issue(where, "未知字段（已忽略）", "warning"))


def _number(value: Any, path: str, problems: list[Issue]) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(Issue(path, "必须是数字"))
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        problems.append(Issue(path, "必须是有限数"))
        return None
    return number


def _int(value: Any, path: str, problems: list[Issue]) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(Issue(path, "必须是整数"))
        return None
    number = int(value)
    if number != value:
        problems.append(Issue(path, "必须是整数"))
        return None
    return number


def _positive_int(value: Any, path: str, problems: list[Issue]) -> int | None:
    number = _int(value, path, problems)
    if number is None:
        return None
    if number <= 0:
        problems.append(Issue(path, "必须为正整数"))
        return None
    return number


def _edge_ordinal(edge_id: str) -> int:
    tail = edge_id.rsplit(":", 1)[-1]
    try:
        return int(tail)
    except ValueError:
        return 0


def documentation() -> str:
    """Markdown table of the format, generated from FIELD_SPEC."""
    lines = ["| 字段 | 类型 | 必需 | 说明 |", "| --- | --- | --- | --- |"]
    lines += [f"| `{name}` | {kind} | {required} | {note} |"
              for name, kind, required, note in FIELD_SPEC]
    return "\n".join(lines)
