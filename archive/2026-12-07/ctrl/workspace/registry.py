"""Build the canvas from the device service catalog or an offline snapshot."""
from __future__ import annotations

import json
from pathlib import Path

from ctrl.device_manager.catalog import CARD_VERSION, TIMING_SIGNALS, describe, parameter_evidence
from ctrl.device_manager.model import DeviceSpec
from .contracts import CanvasError, EDGES, END_EXPLICIT, END_OPEN, EXTERNAL, GRID, SOFTWARE, TIMING, WAVEFORM
from .document import Block, CanvasDocument, Channel, Parameter
from .timing import DeviceDeclaration, TimingDeclaration, plan_scopes, scope_id_for


def device_kind(spec):
    return _device_kind(*describe(spec))


def _device_kind(identity, description):
    kind = identity.get("kind", "simple")
    if kind == "timing" or description["timing"]:
        return TIMING
    if kind == "independent":
        return EXTERNAL
    if kind == "complex" or any(
            row["kind"] == "waveform_output" for row in description["channels"].values()):
        return WAVEFORM
    return SOFTWARE


def _initial(declared):
    given = declared["initial"]
    if given is not None:
        return given
    if declared["choices"]:
        return declared["choices"][0]
    if declared["kind"] == "boolean":
        return False
    if declared["kind"] == "string":
        return ""
    if declared["kind"] in ("number", "integer"):
        low, high = declared["minimum"], declared["maximum"]
        value = low if low is not None else 0
        return min(value, high) if high is not None else value
    return []


def _device_parameters(description):
    return [Parameter(key=key, label=declared["label"], unit=declared["unit"],
                      value=_initial(declared), minimum=declared["minimum"],
                      maximum=declared["maximum"], choices=tuple(declared["choices"]),
                      source="设备声明", writable=declared["writable"])
            for key, declared in description["parameters"].items()]


def _timing_channels(rows, span_ns):
    result = []
    for key, row in rows.items():
        if row["kind"] not in TIMING_SIGNALS or row["direction"] not in {"out", "inout"}:
            continue
        initial = row["initial"]
        if row["kind"] == "edge_output":
            bounded = row["minimum"] is not None or row["maximum"] is not None
            geometry = {"kind": EDGES, "at_ns": 0.0, "value": initial if bounded else 1.0}
        else:
            geometry = {"kind": GRID, "steps": [{"value": initial, "mode": "hold"}], "durations_ns": [span_ns]}
        result.append(Channel(key, row["name"], unit=row["unit"], initial=initial,
                              signal_kind=row["kind"], direction=row["direction"], number=row["number"],
                              minimum=row["minimum"], maximum=row["maximum"], **geometry))
    return sorted(result, key=lambda ch: (ch.number is None, ch.number or 0))


def build_document(specs, *, name="来自设备注册表", axis_ns=None, cards=None):
    """Adapt legacy DeviceSpec inputs to the same catalog projection."""
    cards = cards or {}
    records = []
    for spec in specs:
        if spec.id in cards:
            records.append(cards[spec.id])
        else:
            identity, description = describe(spec)
            records.append({"identity": identity, "description": description})
    return _build_document(records, name=name, axis_ns=axis_ns)


def _build_document(cards, *, name="来自设备注册表", axis_ns=None):
    cards = list(cards)
    by_id = {card["identity"]["id"]: card for card in cards}
    declarations = []
    for card in cards:
        identity, description = card["identity"], card["description"]
        declarations.append(DeviceDeclaration(
            identity["id"], identity["label"], identity["driver"],
            {"timing": description["timing"], "timed_by": description["timed_by"]}))
    ordered, timed_by, _roots = plan_scopes(declarations)
    spans = [declaration.span_ns for _device, declaration in ordered]
    document = CanvasDocument(name=name, axis_ns=float(axis_ns or max(spans or [500_000_000.0])))
    for device, declaration in ordered:
        card = by_id[device.id]
        document.blocks.append(timing_block(card["identity"], card["description"], declaration))
    for card in cards:
        identity, description = card["identity"], card["description"]
        if _device_kind(identity, description) == TIMING:
            continue
        role = timed_by.get(identity["id"], "")
        document.blocks.append(_device_block(identity, description,
                                             parent=scope_id_for(role) if role else ""))
    return document.validate()


def timing_block(identity, description, declaration):
    """A timing device is the background its devices sit in, not a card."""
    channels = _timing_channels(description["channels"], declaration.span_ns)
    return Block(
        scope_id_for(declaration.role), identity["label"], TIMING,
        device=identity["driver"], device_id=identity["id"], presenter=identity["kind"],
        start_ns=0.0, duration_ns=declaration.span_ns, end=END_EXPLICIT,
        resolution_ns=declaration.resolution_ns,
        parent=scope_id_for(declaration.parent_role) if declaration.parent_role else "",
        trigger_source=declaration.trigger, channels=channels,
        summary=(f"{len(channels)} 路时序输出" if channels else "未声明逐路时序输出"))


def device_block(card, *, parent=""):
    """One registered device as a block. ``parent`` empty = outside every scope."""
    identity, description = card["identity"], card["description"]
    kind = _device_kind(identity, description)
    if kind == TIMING:
        declaration = TimingDeclaration(**description["timing"])
        block = timing_block(identity, description, declaration)
        block.parent = parent
        return block
    return _device_block(identity, description, parent=parent)


def _device_block(identity, description, *, parent=""):
    return Block(
        identity["id"], identity["label"], _device_kind(identity, description),
        device=identity["driver"], device_id=identity["id"], presenter=identity["kind"],
        parent=parent, end=END_OPEN,
        parameters=_device_parameters(description), summary="来自设备注册表")


def _snapshot_records(raw):
    version = raw.get("schema_version") if isinstance(raw, dict) else None
    if version is not None and (type(version) is not int or version != CARD_VERSION):
        raise CanvasError(f"设备快照版本 {version} 不受支持", "devices")
    records = raw.get("devices", raw) if isinstance(raw, dict) else raw
    if not isinstance(records, list):
        raise CanvasError("设备快照缺少设备列表", "devices")
    return records, version


def _snapshot_cards(records):
    cards = {}
    for record in records:
        card = record.get("card") if isinstance(record, dict) else None
        if (not isinstance(card, dict) or card.get("version") != CARD_VERSION
                or not all(isinstance(card.get(section), dict)
                           for section in ("identity", "description", "state", "commands"))):
            raise CanvasError("设备卡结构不完整", "devices")
        uid = card["identity"].get("id")
        if not isinstance(uid, str) or not uid or uid in cards:
            raise CanvasError("设备卡 ID 缺失或重复", "devices")
        cards[uid] = card
    return cards


def _snapshot_specs(records):
    specs = {}
    for record in records:
        if not isinstance(record, dict):
            raise CanvasError("设备定义需要对象", "devices")
        definition = DeviceSpec.from_dict(record.get("spec", record))
        if definition.id in specs:
            raise CanvasError(f"设备 {definition.id} 重复", "devices")
        specs[definition.id] = definition
    return list(specs.values())


def snapshot_inputs(raw):
    """Read both sections of a legacy-compatible snapshot."""
    records, version = _snapshot_records(raw)
    specs = _snapshot_specs(records)
    cards = _snapshot_cards(records) if version is not None else {}
    if cards and list(cards) != [spec.id for spec in specs]:
        raise CanvasError("设备卡与兼容定义的 ID 不一致", "devices")
    return specs, cards


def specs_from_snapshot(path):
    return snapshot_inputs(json.loads(Path(path).read_text(encoding="utf-8")))[0]


def build_from_snapshot(raw):
    records, version = _snapshot_records(raw)
    if version is None:
        return build_document(_snapshot_specs(records))
    cards = _snapshot_cards(records)
    document = _build_document(cards.values())
    project_evidence(document, cards)
    return document


def project_evidence(document, cards, *, stale=False):
    """Refresh observed facts without overwriting the experiment's settings."""
    for block in document.blocks:
        if not block.device_id:
            continue
        card = cards.get(block.device_id)
        fields = card["state"]["values"] if card else {}
        if block.kind == EXTERNAL:
            status = card["state"]["external_status"] if card else {}
            block.external_state = ("unknown" if stale or status.get("stale")
                                    else status.get("state", "unknown"))
        for param in block.parameters:
            slots = fields.get(param.key, {})
            _, evidence = parameter_evidence(slots)
            for kind in ("sent", "confirmed", "observed"):
                fact = slots.get(kind, {})
                setattr(param, kind, None if fact.get("stale") else fact.get("value"))
            param.observed_at = evidence.get("observed_at", "")
            param.source = evidence.get("source", "设备声明")
            param.stale = bool(stale or not card or evidence.get("stale") or slots.get("read_error"))


def snapshot_of(specs, path):
    """Write a legacy-compatible snapshot for offline experiments."""
    payload = {"devices": [{"spec": spec.to_dict(), "state": {}} for spec in specs]}
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return Path(path)
