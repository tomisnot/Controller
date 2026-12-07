"""The choreography document: devices, and the timing scopes that time them.

One document is the single source for the canvas, the timing grid and the edge
tables. A device block carries parameters; a ``timing`` block owns a stretch of time
and every block whose ``parent`` names it is timed inside that stretch. Relations
between timing channels live in the edge table (``Channel.ref_channel``), never on
the canvas.

Every edit goes through ``copy -> validate -> commit`` so a rejected edit leaves the
document untouched (same rule as ``ctrl.ttl_pattern.model``).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import math

from .contracts import (
    CELL_HOLD, CELL_MODES, CanvasError, DEVICE_KINDS, EDGES, END_EXPLICIT, END_KINDS,
    END_OPEN, GRID, SCHEMA_VERSION, STOP_KEEP, STOP_POLICIES, TIMELINE_KINDS, TIMING,
)


def _runs(channel):
    """Maximal same-value runs of a grid channel, in scope time."""
    runs = []
    at = 0.0
    for duration, step in zip(channel.durations_ns, channel.steps):
        value = step.get("value", channel.initial)
        if runs and runs[-1]["value"] == value and abs(runs[-1]["end"] - at) < 1e-9:
            runs[-1]["end"] = at + duration
        else:
            runs.append({"start": at, "end": at + duration, "value": value})
        at += duration
    return runs


def _pattern_from_intervals(channel, instructions):
    """One channel's grid, cut at every instruction boundary, holding its level."""
    span = sum(channel.durations_ns) if channel.durations_ns else 0.0
    if span <= 0:
        return None
    cuts = {0.0, span}
    for item in instructions:
        start = min(max(0.0, float(item["start_ns"])), span)
        end = min(span, start + max(0.0, float(item["duration_ns"])))
        cuts.add(start)
        cuts.add(end)
    points = sorted(cuts)
    durations, steps = [], []
    for left, right in zip(points, points[1:]):
        if right - left <= 0:
            continue
        middle = (left + right) / 2.0
        level = channel.initial
        for item in instructions:
            start, length = float(item["start_ns"]), max(0.0, float(item["duration_ns"]))
            if length > 0 and start <= middle < start + length:
                level = float(item["value"])
        durations.append(right - left)
        steps.append({"value": level, "mode": CELL_HOLD})
    return durations, steps


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CanvasError(f"{name} 需要数值", name)
    return float(value)


@dataclass
class Parameter:
    """One configurable value with its evidence slots."""

    key: str
    label: str
    unit: str = ""
    value: object = 0.0
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple = ()
    # Evidence: what each slot currently holds. Times are ISO strings or "".
    draft: object = None
    desired: object = None
    sent: object = None
    confirmed: object = None
    observed: object = None
    observed_at: str = ""
    stale: bool = False
    pending: bool = False
    failed: str = ""
    conflict: str = ""
    source: str = "人工"
    # A derived parameter shows its formula and is not edited directly.
    formula: str = ""
    writable: bool = True

    @property
    def editable(self):
        return self.writable and not self.formula

    def check(self, value):
        if self.choices and value not in self.choices:
            raise CanvasError(f"{self.label} 只能是 {', '.join(map(str, self.choices))}",
                              f"parameter[{self.key}]")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number = float(value)
            if self.minimum is not None and number < self.minimum:
                raise CanvasError(f"{self.label} 低于下限 {self.minimum:g} {self.unit}",
                                  f"parameter[{self.key}]")
            if self.maximum is not None and number > self.maximum:
                raise CanvasError(f"{self.label} 超过上限 {self.maximum:g} {self.unit}",
                                  f"parameter[{self.key}]")
        return value


@dataclass
class Channel:
    """One output of a block: a row of the step grid or a row of the edge table.

    This is the bridge between the two editors. On the canvas a channel is a thin
    bar under its block; in the timeline it is a row the user edits directly. Both
    read and write this one object.
    """

    id: str
    name: str
    kind: str = GRID                 # GRID or EDGES
    unit: str = ""
    color: str = "#1f6fd0"
    initial: float = 0.0
    # GRID: one value per step, plus the step durations shared by the block.
    steps: list = field(default_factory=list)     # [{"value": 0/1 or V, "mode": hold|step|ramp}]
    durations_ns: list = field(default_factory=list)
    # EDGES: one transition per channel, absolute or referenced.
    at_ns: float | None = None
    ref_channel: str = ""
    delay_ns: float = 0.0
    value: float = 1.0
    signal_kind: str = ""
    direction: str = "out"
    number: int | None = None
    minimum: float | None = None
    maximum: float | None = None
    # Wiring: the device this line is physically connected to. A human records
    # it (no instrument knows which line it is plugged into); the compiler reads it.
    device_id: str = ""

    def _check_value(self, value, path):
        if not self.signal_kind:
            return
        if type(value) not in (int, float) or not math.isfinite(value):
            raise CanvasError(f"{self.name} 需要有限数值", path)
        if self.signal_kind == "digital_output" and value not in (0, 1):
            raise CanvasError(f"{self.name} 只能是 0 或 1", path)
        if ((self.minimum is not None and value < self.minimum)
                or (self.maximum is not None and value > self.maximum)):
            raise CanvasError(f"{self.name} 超出声明的输出量程", path)

    def check(self, block_id):
        path = f"block[{block_id}].channel[{self.id}]"
        self._check_value(self.initial, path)
        if self.kind not in TIMELINE_KINDS:
            raise CanvasError(f"未知时间轴类型 {self.kind}", f"channel[{self.id}].kind")
        if self.kind == GRID:
            if self.steps and len(self.steps) != len(self.durations_ns):
                raise CanvasError(f"{self.name} 的段数与时长数不一致",
                                  f"block[{block_id}].channel[{self.id}]")
            for index, step in enumerate(self.steps):
                mode = step.get("mode", CELL_HOLD)
                if mode not in CELL_MODES:
                    raise CanvasError(f"{self.name} 第 {index + 1} 段模式未知：{mode}",
                                      f"block[{block_id}].channel[{self.id}].steps[{index}]")
                if self.signal_kind == "digital_output" and mode == "ramp":
                    raise CanvasError(f"{self.name} 是数字电平通道，不能使用斜坡", path)
                self._check_value(step.get("value", self.initial), path)
            for value in self.durations_ns:
                if _number(value, "段时长") < 0:
                    raise CanvasError(f"{self.name} 的段时长不能为负",
                                      f"block[{block_id}].channel[{self.id}]")
        else:
            self._check_value(self.value, path)
            if self.at_ns is None and not self.ref_channel:
                raise CanvasError(f"{self.name} 需要绝对时刻或参考通道",
                                  f"block[{block_id}].channel[{self.id}]")
            if self.at_ns is not None and self.ref_channel:
                raise CanvasError(f"{self.name} 不能同时给绝对时刻和参考",
                                  f"block[{block_id}].channel[{self.id}]")
            if self.ref_channel:
                _number(self.delay_ns, "延时")

    @property
    def total_ns(self):
        return float(sum(self.durations_ns)) if self.kind == GRID else 0.0


@dataclass
class Block:
    """A device on the canvas, or a timing scope.

    Most blocks are devices: a thing with parameters. A block of kind ``timing`` is a
    **scope** instead: it owns a stretch of time (``duration_ns`` at ``resolution_ns``)
    and the blocks whose ``parent`` names it are timed by it. A timing block is not a
    peer of the devices it drives, and it is never joined to them by a line.

    ``start_ns`` is measured inside the parent scope's axis; for a block at the top it
    is the root axis. ``x``/``y`` are layout only and are never compiled.
    """

    id: str
    name: str
    kind: str
    device: str = ""
    start_ns: float = 0.0
    duration_ns: float = 0.0
    end: str = END_OPEN
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    group: str = ""
    placed: bool = False                 # layout only: the user put it here
    color: str = "#1f6fd0"
    parameters: list = field(default_factory=list)
    channels: list = field(default_factory=list)
    task: str = ""
    task_version: str = ""
    external_state: str = "unknown"       # running / stopped / unknown / unconfigured / failed
    external_note: str = ""
    nested: dict | None = None            # optional finer time axis inside the block
    summary: str = ""
    recipe: dict | None = None             # waveform task as a segment tree (editor shape)
    parent: str = ""                      # id of the timing scope that times this block

    resolution_ns: float = 0.0            # timing scopes only: the grid they run on
    trigger_source: str = ""              # free text: what starts it, for humans
    # The structured form of the same fact: which block's trigger starts this one.
    # A time axis is a space a timing device creates; outside it there is no common
    # time, only these triggers - that is what the arrows on the canvas draw.
    triggers: list = field(default_factory=list)
    # One block = one wake-up of its device: this is the level it drives while it runs.
    value: float = 1.0
    trigger_note: str = ""
    device_id: str = ""
    presenter: str = ""

    def parameter(self, key):
        for item in self.parameters:
            if item.key == key:
                return item
        raise CanvasError(f"块 {self.id} 没有参数 {key}", f"block[{self.id}]")

    def channel(self, channel_id):
        for item in self.channels:
            if item.id == channel_id:
                return item
        raise CanvasError(f"块 {self.id} 没有通道 {channel_id}", f"block[{self.id}]")

    @property
    def stop_ns(self):
        return self.start_ns + self.duration_ns

    def check(self):
        if self.kind not in DEVICE_KINDS:
            raise CanvasError(f"未知设备类型 {self.kind}", f"block[{self.id}].kind")
        if self.end not in END_KINDS:
            raise CanvasError(f"未知右端语义 {self.end}", f"block[{self.id}].end")
        if _number(self.start_ns, "起始时刻") < 0:
            raise CanvasError("起始时刻不能为负；需要更早的事件时用负延时表达",
                              f"block[{self.id}].start_ns")
        if _number(self.duration_ns, "时长") < 0:
            raise CanvasError("时长不能为负", f"block[{self.id}].duration_ns")
        if self.kind == TIMING:
            if self.duration_ns <= 0:
                raise CanvasError("时序区域必须有时间跨度", f"block[{self.id}].duration_ns")
            if _number(self.resolution_ns, "分辨率") <= 0:
                raise CanvasError("时序区域必须有分辨率", f"block[{self.id}].resolution_ns")
        elif self.end == END_EXPLICIT and self.duration_ns <= 0:
            raise CanvasError("右端为明确结束时，时长必须大于零", f"block[{self.id}].duration_ns")
        for item in self.parameters:
            item.check(item.value)
        seen = set()
        for item in self.channels:
            if item.id in seen:
                raise CanvasError(f"通道 ID 重复 {item.id}", f"block[{self.id}].channel[{item.id}]")
            seen.add(item.id)
            item.check(self.id)
        self._check_channel_references()

    def _check_channel_references(self):
        """A channel may reference another channel of the same scope; not in a cycle.

        This is where the edge table's ``ref`` column lives now. Reference relations
        belong to the timing layer, not to lines drawn between devices.
        """
        refs = {item.id: item.ref_channel for item in self.channels if item.ref_channel}
        colour = {}

        def visit(node, stack):
            state = colour.get(node)
            if state == "done":
                return
            if state == "open":
                chain = " → ".join(stack + [node])
                raise CanvasError(f"参考关系成环：{chain}",
                                  f"block[{self.id}].channel[{node}]")
            colour[node] = "open"
            parent = refs.get(node, "")
            if parent:
                if parent not in refs and parent not in {c.id for c in self.channels}:
                    raise CanvasError(f"引用了不存在的通道 {parent}",
                                      f"block[{self.id}].channel[{node}]")
                visit(parent, stack + [node])
            colour[node] = "done"

        for node in refs:
            visit(node, [])


@dataclass
class CanvasDocument:
    """The editable plan. ``revision`` advances on every committed edit."""

    schema_version: int = SCHEMA_VERSION
    name: str = "未命名方案"
    revision: int = 1
    axis_ns: float = 500_000_000.0          # root axis length (500 ms)
    stop_policy: str = STOP_KEEP
    blocks: list = field(default_factory=list)
    layout: dict = field(default_factory=dict)   # presentation only; never compiled

    # -- lookups ------------------------------------------------------------- #
    def block(self, block_id):
        for item in self.blocks:
            if item.id == block_id:
                return item
        raise CanvasError(f"没有块 {block_id}", f"block[{block_id}]")

    def link(self, link_id):
        raise CanvasError("参考与触发关系属于时序层（边沿表的 ref 列），画布上不再连线",
                          f"link[{link_id}]")

    def block_ids(self):
        return {item.id for item in self.blocks}

    def children(self, block_id):
        """Blocks timed by this scope, in document order."""
        return [item for item in self.blocks if item.parent == block_id]

    def scope_blocks(self):
        """Top-level blocks, in document order."""
        return [item for item in self.blocks if not item.parent]

    # -- validation ---------------------------------------------------------- #
    def validate(self):
        seen = set()
        for item in self.blocks:
            if item.id in seen:
                raise CanvasError(f"块 ID 重复 {item.id}", f"block[{item.id}]")
            seen.add(item.id)
            item.check()
        for item in self.blocks:
            if item.parent:
                if item.parent not in seen:
                    raise CanvasError(f"父区域不存在 {item.parent}", f"block[{item.id}].parent")
                if item.parent == item.id:
                    raise CanvasError("块不能以自己为父区域", f"block[{item.id}].parent")
                if self.block(item.parent).kind != TIMING:
                    raise CanvasError(
                        f"{self.block(item.parent).name} 不是时序区域，不能作为父范围",
                        f"block[{item.id}].parent")
        self._check_scope_graph()
        self._check_triggers()
        self._check_channel_bindings()
        if self.stop_policy not in STOP_POLICIES:
            raise CanvasError(f"未知停止策略 {self.stop_policy}", "stop_policy")
        return self

    def _check_scope_graph(self):
        """Scopes must nest without cycles: a cycle would never resolve to a time."""
        colour = {}

        def visit(node, stack):
            state = colour.get(node)
            if state == "done":
                return
            if state == "open":
                chain = " → ".join(stack + [node])
                raise CanvasError(f"时序区域嵌套成环：{chain}", f"block[{node}]")
            colour[node] = "open"
            parent = self.block(node).parent
            if parent:
                visit(parent, stack + [node])
            colour[node] = "done"

        for item in self.blocks:
            visit(item.id, [])

    def _check_channel_bindings(self):
        """A line wired to a device must name one that is inside the same scope."""
        owned = {}
        for block in self.blocks:
            if block.device_id and block.kind != TIMING:
                owned.setdefault(block.device_id, []).append(block)
        for owner in self.blocks:
            for channel in owner.channels:
                target = channel.device_id
                if not target:
                    continue
                path = f"block[{owner.id}].channel[{channel.id}].device_id"
                blocks = owned.get(target)
                if not blocks:
                    raise CanvasError(f"{channel.name} 接的设备 {target} 不在方案里", path)
                if any(item.parent != owner.id for item in blocks):
                    raise CanvasError(
                        f"{channel.name} 接的 {blocks[0].name} 不在 {owner.name} 的框里；"
                        "先把它摆进这个框，再接", path)

    def _check_triggers(self):
        """Who starts whom: a trigger names a block that exists, and never loops."""
        known = {item.id for item in self.blocks}
        for block in self.blocks:
            for entry in block.triggers:
                if not isinstance(entry, dict):
                    raise CanvasError("触发关系需要对象", f"block[{block.id}].triggers")
                source = entry.get("source", "")
                path = f"block[{block.id}].triggers"
                if not source:
                    raise CanvasError("触发关系必须写清由谁触发", path)
                if source not in known:
                    raise CanvasError(f"{block.name} 声明由 {source} 触发，但方案里没有它", path)
                if source == block.id:
                    raise CanvasError(f"{block.name} 不能触发它自己", path)
                _number(entry.get("delay_ns", 0.0), "触发延时")
        colour = {}

        def visit(node, stack):
            state = colour.get(node)
            if state == "done":
                return
            if state == "open":
                chain = " → ".join(stack + [node])
                raise CanvasError(f"触发关系成环：{chain}", f"block[{node}].triggers")
            colour[node] = "open"
            for entry in self.block(node).triggers:
                visit(entry.get("source", node), stack + [node])
            colour[node] = "done"

        for block in self.blocks:
            visit(block.id, [])

    def trigger_edges(self):
        """source id -> [target ids]: the arrows the canvas draws."""
        edges = {}
        for block in self.blocks:
            for entry in block.triggers:
                edges.setdefault(entry.get("source", ""), []).append(block.id)
        return edges

    # -- transactions -------------------------------------------------------- #

    def set_triggers(self, block_id, triggers):
        """Who starts this block. It is the only cross-space ordering fact."""
        def edit(draft):
            cleaned = []
            for entry in triggers:
                source = str(entry.get("source", ""))
                delay = entry.get("delay_ns", 0.0)
                note = str(entry.get("note", ""))
                cleaned.append({"source": source, "delay_ns": float(delay), "note": note})
            draft.block(block_id).triggers = cleaned
        self._mutate(edit)

    def set_channel_binding(self, block_id, channel_id, device_id):
        """Record which device this line drives. Empty string clears the wiring."""
        def edit(draft):
            draft.block(block_id).channel(channel_id).device_id = str(device_id)
        self._mutate(edit)
    def _mutate(self, edit):
        draft = deepcopy(self)
        edit(draft)
        draft.validate()
        revision = self.revision
        self.__dict__.update(draft.__dict__)
        self.revision = revision + 1

    def edit_structure(self, edit):
        """Blocks added or removed: the same copy → validate → commit transaction."""
        self._mutate(edit)

    def set_parameter(self, block_id, key, value):
        def edit(draft):
            draft.block(block_id).parameter(key).check(value)
            draft.block(block_id).parameter(key).value = value
        self._mutate(edit)

    def set_start(self, block_id, start_ns):
        def edit(draft):
            draft.block(block_id).start_ns = float(start_ns)
        self._mutate(edit)

    def set_duration(self, block_id, duration_ns):
        def edit(draft):
            block = draft.block(block_id)
            block.duration_ns = float(duration_ns)
            if block.end == END_OPEN and block.duration_ns > 0:
                block.end = END_EXPLICIT
        self._mutate(edit)

    def set_end(self, block_id, end):
        def edit(draft):
            draft.block(block_id).end = end
        self._mutate(edit)

    def set_stop_policy(self, policy):
        def edit(draft):
            draft.stop_policy = policy
        self._mutate(edit)

    def set_scope(self, block_id, parent_id):
        """Put a block inside a timing scope (or take it out with "")."""
        def edit(draft):
            block = draft.block(block_id)
            if parent_id:
                scope = draft.block(parent_id)
                if scope.kind != TIMING:
                    raise CanvasError(f"{scope.name} 不是时序区域", f"block[{parent_id}]")
                if block.kind == TIMING and block.duration_ns > scope.duration_ns:
                    raise CanvasError(
                        f"{block.name} 的时间跨度 {block.duration_ns:g} ns 超出 "
                        f"{scope.name} 的 {scope.duration_ns:g} ns",
                        f"block[{block_id}]")
            block.parent = parent_id
        self._mutate(edit)

    def place_block(self, block_id, x=None, y=None):
        """Free placement. Position is presentation; it never changes what is compiled."""
        block = self.block(block_id)
        if x is not None:
            block.x = float(x)
        if y is not None:
            block.y = float(y)
        block.placed = True

    def unplace_all(self):
        """Back to the automatic arrangement: nothing keeps a hand-picked spot."""
        for block in self.blocks:
            block.placed = False

    def move_block(self, block_id, x, y):
        self.place_block(block_id, x, y)

    def set_width(self, block_id, width):
        self.block(block_id).width = float(width)

    # -- timeline edits: written straight back to the owning channel ---------- #
    def set_cell(self, block_id, channel_id, index, value, mode=None):
        """Edit one grid cell. This is the timeline editor writing to the document."""
        def edit(draft):
            channel = draft.block(block_id).channel(channel_id)
            if channel.kind != GRID:
                raise CanvasError(f"{channel.name} 不是网格通道", f"channel[{channel_id}]")
            if not 0 <= index < len(channel.steps):
                raise CanvasError(f"第 {index + 1} 段不存在", f"channel[{channel_id}]")
            if mode is not None and mode not in CELL_MODES:
                raise CanvasError(f"第 {index + 1} 段模式未知：{mode}",
                                  f"channel[{channel_id}].steps[{index}]")
            cell = dict(channel.steps[index])
            cell["value"] = value
            if mode is not None:
                cell["mode"] = mode
            channel.steps[index] = cell
            if channel.device_id:
                # This line is wired to a device: the cell is that device's segment.
                draft._adopt_channel(channel)
        self._mutate(edit)

    def set_activations(self, block_id, windows):
        """Replace one device's wake-ups: one block per window, same identity."""
        def edit(draft):
            target = draft.block(block_id)
            device_id = target.device_id
            if not device_id:
                raise CanvasError("这个块没有设备身份，先把它接到一条线上",
                                  f"block[{block_id}]")
            kept = [item for item in draft.blocks if item.device_id != device_id]
            fresh = []
            for index, item in enumerate(windows):
                start = _number(item.get("start_ns", 0.0), "起点")
                length = _number(item.get("duration_ns", 0.0), "时长")
                value = _number(item.get("value", 1.0), "取值")
                if length <= 0:
                    raise CanvasError("一次唤醒必须有正的时长", f"block[{block_id}]")
                fresh.append(Block(
                    f"{device_id}#{index + 1}", target.name, target.kind,
                    device=target.device, device_id=device_id, parent=target.parent,
                    start_ns=start, duration_ns=length, end=END_EXPLICIT,
                    value=value, color=target.color, parameters=target.parameters))
            draft.blocks = kept + fresh
            draft._project_device(device_id)
        self._mutate(edit)

    def set_timing_steps(self, block_id, durations_ns, values):
        """The whole grid at once, from the pattern editor: cuts + per-channel levels."""
        def edit(draft):
            block = draft.block(block_id)
            durations = [float(item) for item in durations_ns]
            for channel in block.channels:
                column = list(values.get(channel.id, []))
                channel.durations_ns = list(durations)
                channel.steps = [{"value": column[index] if index < len(column)
                                  else channel.initial, "mode": CELL_HOLD}
                                 for index in range(len(durations))]
                if channel.device_id:
                    draft._adopt_channel(channel)
        self._mutate(edit)

    def _device_blocks(self, device_id):
        """Every wake-up of one device: one block each."""
        return [block for block in self.blocks
                if block.device_id == device_id and block.kind != TIMING]

    def _project_device(self, device_id):
        """A device's blocks are its intervals: the lines it drives follow them."""
        blocks = self._device_blocks(device_id)
        if not blocks:
            return
        windows = [{"start_ns": block.start_ns,
                    "duration_ns": block.duration_ns,
                    "value": float(block.value)} for block in blocks]
        for owner in self.blocks:
            for channel in owner.channels:
                if channel.device_id != device_id or channel.kind != GRID:
                    continue
                pattern = _pattern_from_intervals(channel, windows)
                if pattern is not None:
                    channel.durations_ns, channel.steps = pattern

    def _adopt_channel(self, channel):
        """A wired line was edited: its runs become the device's blocks, one each."""
        if channel.kind != GRID:
            return
        blocks = self._device_blocks(channel.device_id)
        if not blocks:
            return
        template = blocks[0]
        scope = template.parent
        runs = [run for run in _runs(channel)
                if run["value"] != channel.initial and run["end"] - run["start"] > 0]
        kept = [block for block in self.blocks if block.device_id != channel.device_id]
        fresh = []
        for index, run in enumerate(runs):
            block = Block(f"{channel.device_id}#{index + 1}", template.name, template.kind,
                          device=template.device, device_id=channel.device_id,
                          parent=scope, start_ns=run["start"],
                          duration_ns=run["end"] - run["start"], end=END_EXPLICIT,
                          value=run["value"], color=template.color,
                          parameters=template.parameters)
            fresh.append(block)
        self.blocks = kept + fresh
        for owner in self.blocks:
            for item in owner.channels:
                if item.device_id == channel.device_id and item.kind == GRID:
                    pattern = _pattern_from_intervals(item, [
                        {"start_ns": block.start_ns, "duration_ns": block.duration_ns,
                         "value": float(block.value)} for block in fresh])
                    if pattern is not None:
                        item.durations_ns, item.steps = pattern

    def set_step_duration(self, block_id, channel_id, index, duration_ns):
        def edit(draft):
            channel = draft.block(block_id).channel(channel_id)
            if not 0 <= index < len(channel.durations_ns):
                raise CanvasError(f"第 {index + 1} 段不存在", f"channel[{channel_id}]")
            channel.durations_ns[index] = float(duration_ns)
            block = draft.block(block_id)
            if block.end == END_EXPLICIT:
                block.duration_ns = channel.total_ns
        self._mutate(edit)

    def set_edge(self, block_id, channel_id, at_ns=None, ref_channel="", delay_ns=0.0):
        """Edit one edge-table row: absolute time, or a reference plus a delay."""
        def edit(draft):
            channel = draft.block(block_id).channel(channel_id)
            if channel.kind != EDGES:
                raise CanvasError(f"{channel.name} 不是边沿通道", f"channel[{channel_id}]")
            channel.at_ns = None if at_ns is None else float(at_ns)
            channel.ref_channel = ref_channel
            channel.delay_ns = float(delay_ns)
        self._mutate(edit)

    def timeline_rows(self):
        """Every channel as a timeline row, in block order. Derived, never stored."""
        rows = []
        for block in self.blocks:
            for channel in block.channels:
                rows.append({"block_id": block.id, "block_name": block.name,
                             "channel_id": channel.id, "channel": channel})
        return rows

    # -- persistence --------------------------------------------------------- #
    def to_dict(self):
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "revision": self.revision,
            "axis_ns": self.axis_ns,
            "stop_policy": self.stop_policy,
            "blocks": [_block_to_dict(item) for item in self.blocks],
            "layout": deepcopy(self.layout),
        }

    @classmethod
    def from_dict(cls, data):
        document = cls(
            schema_version=data.get("schema_version", SCHEMA_VERSION),
            name=data.get("name", "未命名方案"),
            revision=data.get("revision", 1),
            axis_ns=data.get("axis_ns", 500_000_000.0),
            stop_policy=data.get("stop_policy", STOP_KEEP),
            layout=deepcopy(data.get("layout", {})),
        )
        for raw in data.get("blocks", []):
            raw = deepcopy(raw)
            raw["parameters"] = [_parameter_from(item) for item in raw.get("parameters", [])]
            raw["channels"] = [_channel_from(item) for item in raw.get("channels", [])]
            document.blocks.append(Block(**raw))
        return document.validate()


def _parameter_from(raw):
    """Accept either a plain mapping (from JSON) or an existing Parameter."""
    if isinstance(raw, Parameter):
        return deepcopy(raw)
    return Parameter(**deepcopy(raw))


def _channel_from(raw):
    if isinstance(raw, Channel):
        return deepcopy(raw)
    return Channel(**deepcopy(raw))


def _block_to_dict(block):
    data = deepcopy(block.__dict__)
    data["parameters"] = [deepcopy(item.__dict__) for item in block.parameters]
    data["channels"] = [deepcopy(item.__dict__) for item in block.channels]
    return data
