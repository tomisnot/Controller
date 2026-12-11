"""Two timing documents for one object: a column table and an edge list.

Both describe a piecewise-constant level per channel over a window, but they are
peers, not one derived from the other. A table owns columns; an edge list owns
instants and relations. Conversion is explicit and only runs when the frontend
changes form.
"""
from __future__ import annotations

import json

FORM_TABLE = "table"
FORM_EDGES = "edges"
FORMS = (FORM_TABLE, FORM_EDGES)
ORIGIN = "t0"


class DocumentError(ValueError):
    """A timing document that cannot be read."""

    def __init__(self, path, message):
        super().__init__(message)
        self.path = path


def form_of(document):
    form = document.get("form") if isinstance(document, dict) else None
    if form not in FORMS:
        raise DocumentError("form", "时序文档需要 form 为 table 或 edges")
    return form


def _edges_of(channels):
    for channel in channels:
        for edge in channel.get("edges") or []:
            yield channel, edge


def resolve(channels):
    """edge id -> absolute nanoseconds. t0 is the window origin; cycles fail."""
    index = {edge["id"]: edge for _, edge in _edges_of(channels)}
    times, stack = {}, []

    def walk(edge_id):
        if edge_id in times:
            return times[edge_id]
        if edge_id in stack:
            raise DocumentError(f"edge[{edge_id}]", "边沿的引用成环了")
        edge = index.get(edge_id)
        if edge is None:
            raise DocumentError(f"edge[{edge_id}]", f"引用了不存在的边沿 {edge_id}")
        stack.append(edge_id)
        try:
            ref = edge.get("ref") or ""
            if ref:
                base = 0.0 if ref == ORIGIN else walk(ref)
                value = base + float(edge.get("delay_ns") or 0.0)
            else:
                value = float(edge.get("at_ns") or 0.0)
        finally:
            stack.pop()
        times[edge_id] = value
        return value

    for _, edge in _edges_of(channels):
        walk(edge["id"])
    return times


def table_from_edges(channels, span_ns):
    """Columns are every instant where some channel changes; relations become absolute."""
    times = resolve(channels)
    span = float(span_ns)
    moments = {0.0, span}
    for moment in times.values():
        if 0.0 < moment < span:
            moments.add(float(moment))
    boundaries = sorted(moments)
    rows = []
    for channel in channels:
        initial = float(channel.get("initial") or 0.0)
        changes = sorted((times[edge["id"]], float(edge["value"]))
                         for edge in channel.get("edges") or [])
        values = []
        for left in boundaries[:-1]:
            level = initial
            for moment, value in changes:
                if moment <= left:
                    level = value
                else:
                    break
            values.append(level)
        row = {"id": channel["id"], "values": values}
        if channel.get("binding"):
            row["binding"] = channel["binding"]
        rows.append(row)
    return {"boundaries_ns": boundaries, "channels": rows}


def apply_override(document, path, value):
    """Return a copy of an input timing document with one sweep value applied.

    Times are nanoseconds; a cell value is the level itself. Over-definition is
    refused here, not later in the compiler.
    """
    document = json.loads(json.dumps(document))
    prefix = str(document.get("device", "")) + "/timing/"
    if not path.startswith(prefix):
        raise DocumentError(path, "不是这个设备的时序地址")
    rest = path[len(prefix):]
    form = document.get("form", "edges")
    if rest == "span":
        span = _number(value, path)
        if form == "table":
            delta = span - float(document["boundaries_ns"][-1])
            document["boundaries_ns"] = [float(item) + (delta if i == len(document["boundaries_ns"]) - 1 else 0)
                                         for i, item in enumerate(document["boundaries_ns"])]
        document["span_ns"] = span
        return document
    if rest.startswith("edge[") and rest.endswith((".at", ".delay")):
        suffix = rest.rsplit(".", 1)[1]
        edge_id = rest[len("edge["):len(rest) - len("." + suffix) - 1]
        if form != "edges":
            raise DocumentError(path, "表格文档没有边沿地址")
        edge = next((item for channel in document.get("channels", [])
                     for item in channel.get("edges", []) if item.get("id") == edge_id), None)
        if edge is None:
            raise DocumentError(path, f"边沿 {edge_id} 不在文档里")
        amount = _number(value, path)
        if suffix == "at":
            if edge.get("ref"):
                raise DocumentError(path, "相对边沿没有自己的时刻（过定义）")
            edge["at_ns"] = amount
        else:
            if not edge.get("ref"):
                raise DocumentError(path, "绝对边沿没有距离可改")
            edge["delay_ns"] = amount
        return document
    if rest.startswith("cell[") and rest.endswith("]"):
        if form != "table":
            raise DocumentError(path, "边沿文档没有格子地址")
        inner = rest[len("cell["):-1]
        channel_id, _, raw_index = inner.rpartition("][")
        channel = next((item for item in document.get("channels", [])
                        if item.get("id") == channel_id), None)
        if channel is None:
            raise DocumentError(path, f"通道 {channel_id} 不在文档里")
        index = _index(raw_index, path)
        values = channel.get("values") or []
        if not 0 <= index < len(values):
            raise DocumentError(path, "列号超出表格")
        values[index] = _number(value, path)
        return document
    if rest.startswith("column[") and rest.endswith(".duration"):
        if form != "table":
            raise DocumentError(path, "边沿文档没有列地址")
        index = _index(rest[len("column["):-len("].duration")], path)
        boundaries = [float(item) for item in document["boundaries_ns"]]
        if not 0 <= index < len(boundaries) - 1:
            raise DocumentError(path, "列号超出表格")
        amount = _number(value, path)
        if amount <= 0:
            raise DocumentError(path, "列时长必须为正")
        delta = amount - (boundaries[index + 1] - boundaries[index])
        for position in range(index + 1, len(boundaries)):
            boundaries[position] += delta
        document["boundaries_ns"] = boundaries
        document["span_ns"] = boundaries[-1]
        return document
    raise DocumentError(path, "未知的时序地址")


def apply(devices, path, value):
    """Write one {device}/timing/... override into a snapshot document."""
    uid, _, key = str(path).partition("/")
    config = devices.get(uid)
    if not isinstance(config, dict):
        raise ValueError(f"设备不存在：{uid}")
    document = config.get("timing") if key else None
    if not isinstance(document, dict):
        raise ValueError(f"设备没有时序文档：{path}")
    try:
        edited = apply_override({**document, "device": uid}, str(path), value)
    except DocumentError as exc:
        raise ValueError(str(exc)) from exc
    edited.pop("device", None)
    config["timing"] = edited
    return uid


def _number(value, path):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise DocumentError(path, "需要数值") from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise DocumentError(path, "需要有限数值")
    return number


def _index(raw, path):
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise DocumentError(path, "列号需要整数") from exc


def edges_from_table(boundaries, channels):
    """One absolute edge per value change; identifiers are assigned afresh."""
    rows = []
    for channel in channels:
        values = list(channel.get("values") or [])
        if not values:
            raise DocumentError(f"channels[{channel.get('id')}].values", "表格通道需要至少一列")
        if len(values) != len(boundaries) - 1:
            raise DocumentError(f"channels[{channel.get('id')}].values",
                                "每行格子数必须等于列数")
        edges = []
        for index in range(1, len(values)):
            if values[index] != values[index - 1]:
                edges.append({"id": f"{channel['id']}:{len(edges) + 1}",
                              "at_ns": boundaries[index], "value": values[index]})
        row = {"id": channel["id"], "initial": values[0], "edges": edges}
        if channel.get("binding"):
            row["binding"] = channel["binding"]
        rows.append(row)
    return rows
