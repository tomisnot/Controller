"""Parameter evidence -> display state. Colour is a projection, never the truth.

The order below is the priority: the first matching rule wins. A parameter that lost
its fresh evidence must not keep a reassuring colour.
"""

from __future__ import annotations

from .contracts import (
    ST_ACCEPTED, ST_CONFIRMED, ST_CONFLICT, ST_DRAFT, ST_FAILED, ST_MISMATCH,
    ST_NEUTRAL, ST_PENDING, ST_STALE,
)

GLYPH = {
    ST_CONFLICT: "!", ST_FAILED: "×", ST_DRAFT: "✎", ST_PENDING: "…",
    ST_MISMATCH: "≠", ST_STALE: "?", ST_ACCEPTED: "✓", ST_CONFIRMED: "✓",
    ST_NEUTRAL: "·",
}

TEXT = {
    ST_CONFLICT: "外部已更新；输入已保留",
    ST_FAILED: "操作失败",
    ST_DRAFT: "草稿未提交",
    ST_PENDING: "等待回执",
    ST_MISMATCH: "读回与目标不一致",
    ST_STALE: "证据过期或未知",
    ST_ACCEPTED: "设备已接受；未读回",
    ST_CONFIRMED: "读回一致",
    ST_NEUTRAL: "只有读回，没有目标值",
}


def _close(a, b, tolerance=1e-9):
    if a is None or b is None:
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tolerance * max(1.0, abs(float(b)))
    return a == b


def display_state(parameter):
    """Return ``(state, explanation)`` for one parameter."""
    if parameter.conflict:
        return ST_CONFLICT, f"{parameter.conflict}；输入已保留"
    if parameter.failed:
        return ST_FAILED, parameter.failed
    if parameter.draft is not None:
        return ST_DRAFT, f"草稿 {parameter.draft} 未提交"
    if parameter.pending:
        return ST_PENDING, "请求在途，尚无最终回执"
    if parameter.stale:
        stamp = parameter.observed_at or "未知时间"
        return ST_STALE, f"最后观测 {stamp}；证据已过期"
    if parameter.desired is not None and parameter.observed is not None:
        if _close(parameter.desired, parameter.observed):
            return ST_CONFIRMED, f"读回 {parameter.observed} 与目标一致"
        return ST_MISMATCH, f"目标 {parameter.desired}，读回 {parameter.observed}"
    if parameter.sent is not None or parameter.confirmed is not None:
        return ST_ACCEPTED, "驱动已接受；没有新鲜读回"
    if parameter.observed is not None:
        return ST_NEUTRAL, f"只有读回 {parameter.observed}，没有目标值"
    return ST_NEUTRAL, "尚无证据"
