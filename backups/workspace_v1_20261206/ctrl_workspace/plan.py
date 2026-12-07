"""Resolve a run plan into what the panel can show.

An orchestration policy - a scan, a calibration, an optimiser - owns the plan. The
panel reads that plan, resolves it against one revision of the document and reports
points, write targets, gate, cost and diagnostics. Nothing here generates points,
runs anything or decides hardware behaviour.

Facts come from the execution layer. What it does not report stays unknown: never
zero, never a guess.

Paths address the document by a stable address, so a policy can point at any
editable value without knowing the model:

    block/parameter         a parameter of a block
    block/channel#index     step *index* of a grid channel
    block/@duration         the block's own duration
    block/@start            the block's own start time
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import (
    CanvasError, END_OPEN, EXTERNAL, GATE_REPORTS, GATE_SILENT, GATE_UNKNOWN, GRID,
    PREEMPT_PAUSE, PREEMPT_POLICIES, PREEMPT_TEXT, SEV_ERROR, SEV_INFO, SEV_WARNING,
    TIMING,
)

_BLOCK_FIELDS = ("duration", "start")


def _fmt_ns(value):
    value = float(value)
    if value == 0:
        return "0"
    if abs(value) >= 60e9:
        return f"{value / 60e9:g} min"
    if abs(value) >= 1e9:
        return f"{value / 1e9:g} s"
    if abs(value) >= 1e6:
        return f"{value / 1e6:g} ms"
    if abs(value) >= 1e3:
        return f"{value / 1e3:g} µs"
    return f"{value:g} ns"


def _short(value):
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def parse_path(path):
    """Split a stable path into ``(kind, block_id, ...)``.

    Raises ``CanvasError`` for anything that cannot address a value.
    """
    if not isinstance(path, str) or "/" not in path:
        raise CanvasError(f"路径「{path}」要写成 块/目标", f"path[{path}]")
    block_id, _, target = path.partition("/")
    if not block_id or not target:
        raise CanvasError(f"路径「{path}」要写成 块/目标", f"path[{path}]")
    if target.startswith("@"):
        name = target[1:]
        if name not in _BLOCK_FIELDS:
            raise CanvasError(f"块级目标只能是 @start 或 @duration，不是「{name}」",
                              f"path[{path}]")
        return ("block", block_id, name)
    if "#" in target:
        channel_id, _, raw = target.partition("#")
        try:
            index = int(raw)
        except ValueError:
            raise CanvasError(f"段号「{raw}」不是整数", f"path[{path}]") from None
        if index < 0:
            raise CanvasError("段号从 0 起", f"path[{path}]")
        return ("cell", block_id, channel_id, index)
    return ("parameter", block_id, target)


@dataclass(frozen=True)
class Axis:
    """One scanned quantity: where it points and which values it takes."""

    path: str
    label: str = ""
    values: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "values", tuple(self.values))

    @property
    def count(self):
        return len(self.values)

    @property
    def text(self):
        return self.label or self.path


@dataclass
class Plan:
    """What an orchestration policy hands over. The panel does not build these."""

    name: str = "未命名编排"
    origin: str = ""                    # which policy produced it
    axes: list = field(default_factory=list)
    iterations: int = 1                 # replays of one point
    count_known: bool = True            # False: the policy decides points while running
    point_count: int = None             # set when the policy counts for us
    gate_extra: tuple = ()              # blocks to wait for beyond the derived ones
    preempt: str = PREEMPT_PAUSE
    note: str = ""

    def axis_total(self):
        """How many points the axes span, or ``None`` when the policy decides."""
        if not self.count_known:
            return None
        if self.point_count is not None:
            return int(self.point_count)
        total = 1
        for axis in self.axes:
            total *= axis.count
        return total

    def check(self):
        if self.preempt not in PREEMPT_POLICIES:
            raise CanvasError(f"未知的中断处置 {self.preempt}", "preempt")
        if int(self.iterations) < 1:
            raise CanvasError("重复次数至少为 1", "iterations")
        return self


def _point_values(plan, index):
    """Values chosen by a point index; the innermost axis varies fastest."""
    slots = {}
    remainder = int(index)
    for axis in reversed(plan.axes):
        count = axis.count or 1
        remainder, slot = divmod(remainder, count)
        slots[axis.path] = axis.values[slot]
    return slots


def resolve_plan(document, plan, facts=None):
    """Return what the panel shows for this plan against this document revision.

    ``facts`` is what the execution layer reports. Missing keys mean unknown:

        {"prepare_ns": {block_id: ns}, "reads_status": {block_id: bool}}
    """
    plan.check()
    facts = facts or {}
    prepare_ns = dict(facts.get("prepare_ns") or {})
    reads_status = dict(facts.get("reads_status") or {})

    diagnostics = []
    axes = []
    targets = []
    followers = []
    owner_paths = {}

    def error(message, path):
        diagnostics.append({"severity": SEV_ERROR, "path": path, "message": message})

    def warning(message, path):
        diagnostics.append({"severity": SEV_WARNING, "path": path, "message": message})

    def info(message, path):
        diagnostics.append({"severity": SEV_INFO, "path": path, "message": message})

    for axis in plan.axes:
        entry = {"path": axis.path, "label": axis.text, "count": axis.count,
                 "values_text": _values_text(axis), "note": "", "ok": True}
        try:
            target = parse_path(axis.path)
        except CanvasError as exc:
            entry["ok"] = False
            entry["note"] = str(exc)
            error(f"轴「{axis.text}」的路径不成立：{exc}", exc.path)
            axes.append(entry)
            continue

        try:
            detail = _inspect(document, target)
        except CanvasError as exc:
            entry["ok"] = False
            entry["note"] = str(exc)
            error(f"轴「{axis.text}」指向 {axis.path}：{exc}", exc.path)
            axes.append(entry)
            continue
        if detail["problem"]:
            entry["ok"] = False
            entry["note"] = detail["problem"]
            error(f"轴「{axis.text}」：{detail['problem']}", f"path[{axis.path}]")

        if target in owner_paths:
            entry["ok"] = False
            entry["note"] = "和另一个轴写同一条路径"
            error(f"两个轴写同一条路径 {axis.path}；同一个值不能同时扫两遍",
                  f"path[{axis.path}]")
        else:
            owner_paths[target] = axis.path

        if axis.count == 0:
            entry["ok"] = False
            entry["note"] = "没有取值"
            error(f"轴「{axis.text}」没有取值；这份编排一个点也跑不了", f"path[{axis.path}]")

        targets.append({"path": axis.path, "label": axis.text, "kind": target[0],
                        "block_id": target[1], "name": detail["block"],
                        "value_label": detail["value_label"], "count": axis.count,
                        "current": detail["current"]})
        axes.append(entry)

        block = document.block(target[1])
        if block.id not in [item["block_id"] for item in followers]:
            followers.append({"block_id": block.id, "name": block.name,
                              "device": block.device, "written": True,
                              "reason": f"被「{axis.text}」写到"})
        if block.end == END_OPEN and target[0] != "block":
            warning(f"{block.name} 的右端是开口：{detail['value_label']} 点间会变，"
                    "播放中不变", f"block[{block.id}]")

    for block_id in plan.gate_extra:
        try:
            block = document.block(block_id)
        except CanvasError:
            error(f"门控里写了不存在的块 {block_id}", f"gate[{block_id}]")
            continue
        if block.id not in [item["block_id"] for item in followers]:
            followers.append({"block_id": block.id, "name": block.name,
                              "device": block.device, "written": False,
                              "reason": "显式加入门控"})

    gate = []
    for item in followers:
        block = document.block(item["block_id"])
        status = reads_status.get(block.id)
        if status is None:
            state = GATE_UNKNOWN
            note = "执行层没有说它能否上报就绪"
        elif status:
            state = GATE_REPORTS
            note = "运行期可上报"
        else:
            state = GATE_SILENT
            note = "没有状态源：就绪永远未知"
        gate.append({"block_id": block.id, "name": block.name, "device": block.device,
                     "reason": item["reason"], "reads_status": status, "state": state,
                     "note": note, "external": block.kind == EXTERNAL})

    silent = [item["name"] for item in gate if item["state"] == GATE_SILENT]
    if silent:
        warning(f"门控里有 {len(silent)} 台没有状态源：{'、'.join(silent)}；"
                "就绪永远未知，卡住时只能看到它在等", "gate")
    written = [item for item in followers if item["written"]]
    if len(written) > 1:
        warning(f"每点要重配 {len(written)} 台设备："
                f"{'、'.join(item['name'] for item in written)}；准备耗时见代价行", "plan")

    point_count = plan.axis_total()
    if not plan.count_known:
        info("点数不定：策略在运行中生成点，面板只能显示已经跑到的位置", "plan")
    elif point_count is not None and point_count > 200:
        warning(f"共 {point_count} 点；按每点秒级准备估算会跑很久", "plan")
    if not plan.origin:
        info("计划没有出处：面板说不清它由哪个策略产生", "plan")
    for item in gate:
        if not item["external"]:
            continue
        holds_trigger = any(
            scope.trigger_source and item["name"] in scope.trigger_source
            for scope in document.blocks if scope.kind == TIMING)
        if holds_trigger:
            info(f"{item['name']} 掌握触发权，运行可能被它打断"
                 f"（处置：{PREEMPT_TEXT[plan.preempt]}）", f"block[{item['block_id']}]")
        else:
            info(f"{item['name']} 在外部程序里运行；门控只能等它的状态", 
                 f"block[{item['block_id']}]")

    cost = _cost(document, plan, followers, prepare_ns, point_count)
    preview = []
    if point_count is not None:
        for index in range(min(int(point_count), 4)):
            slots = _point_values(plan, index)
            preview.append({"index": index + 1,
                            "values": [(path, slots[path]) for path in slots]})

    totals = {
        "axis_count": len(plan.axes),
        "target_count": len(targets),
        "follower_count": len(followers),
        "error_count": sum(1 for item in diagnostics if item["severity"] == SEV_ERROR),
        "warning_count": sum(1 for item in diagnostics if item["severity"] == SEV_WARNING),
        "info_count": sum(1 for item in diagnostics if item["severity"] == SEV_INFO),
    }
    return {
        "name": plan.name,
        "origin": plan.origin,
        "note": plan.note,
        "iterations": int(plan.iterations),
        "preempt": plan.preempt,
        "preempt_text": PREEMPT_TEXT[plan.preempt],
        "axes": axes,
        "targets": targets,
        "followers": followers,
        "gate": gate,
        "point_count": point_count,
        "point_known": point_count is not None,
        "point_text": _point_text(point_count, int(plan.iterations)),
        "cost": cost,
        "preview": preview,
        "diagnostics": diagnostics,
        "totals": totals,
    }


def _values_text(axis):
    """How a scanned range reads in a table cell: a count, then its ends."""
    if axis.count == 0:
        return "没有取值"
    first, last = axis.values[0], axis.values[-1]
    if axis.count == 1:
        return f"1 个 · {_short(first)}"
    return f"{axis.count} 个 · {_short(first)} … {_short(last)}"


def _point_text(point_count, iterations):
    if point_count is None:
        return "点数不定"
    text = f"{point_count} 点"
    if point_count == 0:
        return text
    if iterations > 1:
        text += f" × {iterations} 次"
    return text


def _inspect(document, target):
    """Check that a parsed path addresses an editable value; describe it."""
    kind, block_id = target[0], target[1]
    block = document.block(block_id)
    if kind == "block":
        if block.kind == EXTERNAL:
            raise CanvasError(f"{block.name} 在外部程序里运行，本软件写不进去",
                              f"block[{block_id}]")
        name = "@start" if target[2] == "start" else "@duration"
        current = block.start_ns if target[2] == "start" else block.duration_ns
        return {"block": block.name, "value_label": name, "current": current,
                "problem": ""}
    if kind == "cell":
        channel = block.channel(target[2])
        if channel.kind != GRID:
            raise CanvasError(f"{channel.name} 是边沿通道，没有段号可寻址",
                              f"channel[{channel.id}]")
        if not 0 <= target[3] < len(channel.steps):
            raise CanvasError(f"{channel.name} 没有第 {target[3] + 1} 段",
                              f"channel[{channel.id}]")
        return {"block": block.name,
                "value_label": f"{channel.name} 第 {target[3] + 1} 段",
                "current": channel.steps[target[3]].get("value"),
                "problem": "" if block.kind != EXTERNAL
                else f"{block.name} 在外部程序里运行，本软件写不进去"}
    parameter = block.parameter(target[2])
    problem = ""
    if not parameter.editable:
        problem = f"{parameter.label} 由公式「{parameter.formula}」派生，不能作为扫描目标"
    if block.kind == EXTERNAL:
        problem = f"{block.name} 在外部程序里运行，本软件写不进去"
    return {"block": block.name,
            "value_label": f"{parameter.label}",
            "current": parameter.value,
            "problem": problem}


def _cost(document, plan, followers, prepare_ns, point_count):
    """Playback from the document; prepare only if the execution layer reported it."""
    playback = max([block.stop_ns for block in document.blocks if block.duration_ns > 0]
                   or [0.0])
    iterations = max(1, int(plan.iterations))
    prepared = [prepare_ns.get(item["block_id"]) for item in followers]
    if not followers:
        prepare_point, prepare_source = 0.0, "没有要重配的设备"
    elif all(value is not None for value in prepared):
        prepare_point, prepare_source = float(sum(prepared)), "实测"
    else:
        prepare_point, prepare_source = None, "未知"

    play_total = playback * iterations
    per_point = None if prepare_point is None else play_total + prepare_point
    total = None if (per_point is None or point_count is None) else per_point * point_count
    lower = None if point_count is None else play_total * point_count
    return {
        "playback_ns": playback,
        "iterations": iterations,
        "play_total_ns": play_total,
        "prepare_ns": prepare_point,
        "prepare_source": prepare_source,
        "per_point_ns": per_point,
        "total_ns": total,
        "lower_ns": lower,
        "playback_text": _fmt_ns(playback),
        "play_total_text": _fmt_ns(play_total),
        "prepare_text": "未知" if prepare_point is None else _fmt_ns(prepare_point),
        "per_point_text": "未知" if per_point is None else _fmt_ns(per_point),
        "total_text": "未知" if total is None else _fmt_ns(total),
        "lower_text": "" if lower is None else _fmt_ns(lower),
    }
