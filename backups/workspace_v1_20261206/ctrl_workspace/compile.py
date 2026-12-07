"""Compile a canvas document into per-device programs and diagnostics.

Pure function: the same document always yields the same plan, and nothing here
touches a device. Three severities decide what happens to a finding:

* error   - physically impossible. Refused, and the message names what can do it.
* warning - possible with a cost. Allowed; the real value is recorded.
* info    - an external device we do not control. Shown, never blocks.

Timing scopes are reported separately: a scope is a stretch of time with its own
resolution, and the devices inside it are timed by it. The compile never invents a
relation between scopes; ``trigger_source`` says what starts one.
"""

from __future__ import annotations

from .contracts import (
    EDGE, END_BOUND, END_EXPLICIT, END_OPEN, EXTERNAL, SEV_ERROR, SEV_INFO, SEV_WARNING,
    SOFTWARE, TIMING, WAVEFORM,
)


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


def compile_document(document, *, device_cards=None):
    """Return ``{"devices": [...], "scopes": [...], "diagnostics": [...], "totals": {...}}``."""
    diagnostics = []
    devices = []
    scopes = []
    wired = {}
    for owner in document.blocks:
        for channel in owner.channels:
            if channel.device_id:
                wired.setdefault(channel.device_id, []).append(channel)
    for block in document.blocks:
        if device_cards is not None and block.device_id:
            card = device_cards.get(block.device_id)
            if card is None:
                diagnostics.append({"severity": SEV_ERROR, "path": f"block[{block.id}].device_id",
                                    "message": f"设备 {block.device_id} 已不在生效注册表"})
            elif block.kind == TIMING:
                declared = card["description"]["channels"]
                for channel in block.channels:
                    actual = declared.get(channel.id)
                    if actual is None:
                        issue = "已移除"
                    elif channel.signal_kind and any(
                            actual[key] != getattr(channel, attribute)
                            for key, attribute in (("kind", "signal_kind"), ("number", "number"),
                                                   ("direction", "direction"), ("unit", "unit"),
                                                   ("minimum", "minimum"), ("maximum", "maximum"))):
                        issue = "规格已变更，请核对通道声明"
                    else:
                        continue
                    diagnostics.append({"severity": SEV_ERROR,
                                        "path": f"block[{block.id}].channel[{channel.id}]",
                                        "message": f"设备 {block.device_id} 的通道 {channel.id} {issue}"})
        if block.kind == TIMING:
            if not block.parent and not block.triggers:
                diagnostics.append({
                    "severity": SEV_WARNING, "path": f"block[{block.id}].triggers",
                    "message": f"{block.name} 没有声明由什么启动：它的 t=0 未定义；"
                               "没有统一时间轴，只有触发",
                })
            for channel in block.channels:
                if channel.ref_channel and channel.delay_ns < 0:
                    diagnostics.append({
                        "severity": SEV_WARNING,
                        "path": f"block[{block.id}].channel[{channel.id}]",
                        "message": f"负延时 {_fmt_ns(channel.delay_ns)}：{channel.name} 早于 "
                                   f"{channel.ref_channel}；这不是异常，按实测处理",
                    })
            scopes.append(_scope_for(document, block))
            continue
        notes = []
        if block.end == END_OPEN and block.kind in (SOFTWARE, WAVEFORM):
            notes.append("稳态输出：没有结束时刻，停止后保持最后一次输出")
        if block.end == END_BOUND:
            notes.append("右端由它所在的时序区域决定")

        if block.end == END_EXPLICIT and block.duration_ns <= 0:
            diagnostics.append({
                "severity": SEV_ERROR, "path": f"block[{block.id}]",
                "message": f"{block.name} 标为明确结束但时长为零；给它时长，或把右端改成开口",
            })
        if block.end == END_OPEN and block.duration_ns > 0:
            diagnostics.append({
                "severity": SEV_WARNING, "path": f"block[{block.id}]",
                "message": f"{block.name} 有时长 {_fmt_ns(block.duration_ns)} 却是开口右端；"
                           "编译按开口处理，时长只用于画布显示",
            })
        if block.parent and block.device_id and not wired.get(block.device_id):
            scope = document.block(block.parent)
            diagnostics.append({
                "severity": SEV_WARNING, "path": f"block[{block.id}].device_id",
                "message": f"{block.name} 摆在 {scope.name} 的框里，但没有任何一路接它；"
                           "它什么时候开关还没有着落",
            })
        if block.parent and block.duration_ns > 0:
            scope = document.block(block.parent)
            if block.start_ns + block.duration_ns > scope.duration_ns:
                diagnostics.append({
                    "severity": SEV_ERROR, "path": f"block[{block.id}].start_ns",
                    "message": f"{block.name} 超出 {scope.name} 的范围："
                               f"{_fmt_ns(block.start_ns + block.duration_ns)} > "
                               f"{_fmt_ns(scope.duration_ns)}",
                })

        if block.kind == EXTERNAL:
            status = {"running": "运行中", "stopped": "已停止", "unconfigured": "未配置状态源",
                      "failed": "状态读取失败"}.get(block.external_state, "状态未知")
            diagnostics.append({"severity": SEV_INFO, "path": f"block[{block.id}]",
                                "message": f"{block.name} · 外部程序 · {status}"})

        for parameter in block.parameters:
            if parameter.stale:
                diagnostics.append({
                    "severity": SEV_WARNING, "path": f"block[{block.id}].parameter[{parameter.key}]",
                    "message": f"{block.name} · {parameter.label} 的证据已过期"
                               f"（最后观测 {parameter.observed_at or '未知'}）",
                })
            if parameter.failed:
                diagnostics.append({
                    "severity": SEV_ERROR, "path": f"block[{block.id}].parameter[{parameter.key}]",
                    "message": f"{block.name} · {parameter.label}：{parameter.failed}",
                })
            if (parameter.desired is not None and parameter.observed is not None
                    and not parameter.stale):
                if isinstance(parameter.desired, (int, float)) and isinstance(parameter.observed, (int, float)):
                    if abs(float(parameter.desired) - float(parameter.observed)) > 1e-9 * max(1.0, abs(float(parameter.desired))):
                        diagnostics.append({
                            "severity": SEV_WARNING,
                            "path": f"block[{block.id}].parameter[{parameter.key}]",
                            "message": f"{block.name} · {parameter.label} 读回 {parameter.observed} "
                                       f"与目标 {parameter.desired} 不一致",
                        })

        devices.append({
            "block_id": block.id,
            "device_id": block.device_id,
            "name": block.name,
            "kind": block.kind,
            "parent": block.parent,
            "start_ns": block.start_ns,
            "duration_ns": block.duration_ns,
            "end": block.end,
            "program": _program_for(block),
            "notes": notes,
            "triggers": [dict(item) for item in block.triggers],
        })

    totals = {
        "block_count": len(devices),
        "scope_count": len(scopes),
        "axis_ns": document.axis_ns,
        "error_count": sum(1 for item in diagnostics if item["severity"] == SEV_ERROR),
        "warning_count": sum(1 for item in diagnostics if item["severity"] == SEV_WARNING),
        "info_count": sum(1 for item in diagnostics if item["severity"] == SEV_INFO),
    }
    return {"devices": devices, "scopes": scopes, "diagnostics": diagnostics,
            "totals": totals}


def _scope_for(document, block):
    """A timing scope as the panel needs it: what it covers and what it times."""
    children = [item for item in document.children(block.id) if item.kind != TIMING]
    nested = [item for item in document.children(block.id) if item.kind == TIMING]
    return {
        "block_id": block.id,
        "device_id": block.device_id,
        "name": block.name,
        "controller": block.device,
        "start_ns": block.start_ns,
        "span_ns": block.duration_ns,
        "resolution_ns": block.resolution_ns,
        "trigger_source": block.trigger_source,
        "triggers": [dict(item) for item in block.triggers],
        "trigger_note": block.trigger_note,
        "channels": [{"id": item.id, "name": item.name, "kind": item.kind,
                      "device_id": item.device_id,
                      "signal_kind": item.signal_kind, "direction": item.direction, "unit": item.unit,
                      "number": item.number, "minimum": item.minimum, "maximum": item.maximum,
                      "initial": item.initial, "steps": [dict(step) for step in item.steps],
                      "durations_ns": list(item.durations_ns), "at_ns": item.at_ns,
                      "ref_channel": item.ref_channel, "delay_ns": item.delay_ns, "value": item.value}
                     for item in block.channels],
        "times": [item.id for item in children],
        "nested": [item.id for item in nested],
        "summary": block.summary,
    }


def _program_for(block):
    """A short human description of what this device will receive."""
    if block.kind == SOFTWARE:
        return f"每扫描点下发 {len(block.parameters)} 个设定值"
    if block.kind == WAVEFORM:
        return f"生成并装载「{block.task or '未指定任务'}」"
    if block.kind == EDGE:
        return f"装载 {_fmt_ns(block.duration_ns)} 的序列"
    return "外部程序；本软件只观察"
