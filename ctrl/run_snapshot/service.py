"""Run snapshot commands and queries, shared by local callers and the HTTP host."""
from __future__ import annotations

from contextlib import nullcontext
from copy import deepcopy

from .canonical import (SnapshotError, array, check, digest, encode, fields, identifier,
                        integer, json_value, mapping, reference, string)
from .compiler import SNAPSHOT_SLOTS, declared_point, prepare
from .registry import registry_devices
from .store import RunSnapshotStore


def _metadata(actor, author_id, reason):
    check(actor in ("human", "ai", "program"), "invalid_actor", "author.kind", "未知提交者类型")
    return {"kind": actor, "id": string(actor if author_id is None else author_id, "author.id")}, string(reason, "reason")


def _diff(path, before, after, changes):
    if before == after:
        return
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            child = f"{path}.{key}"
            if key not in before:
                changes.append({"path": child, "change": "added", "after": after[key]})
            elif key not in after:
                changes.append({"path": child, "change": "removed", "before": before[key]})
            else:
                _diff(child, before[key], after[key], changes)
    elif isinstance(before, list) and isinstance(after, list):
        for i in range(max(len(before), len(after))):
            child = f"{path}[{i}]"
            if i >= len(before):
                changes.append({"path": child, "change": "added", "after": after[i]})
            elif i >= len(after):
                changes.append({"path": child, "change": "removed", "before": before[i]})
            else:
                _diff(child, before[i], after[i], changes)
    else:
        changes.append({"path": path, "change": "changed", "before": before, "after": after})


def _diff_value(snapshot, slot):
    if slot == "objects":
        return {ref: row["encoding"] for ref, row in snapshot[slot].items()}
    if slot == "devices":
        data = snapshot["objects"]
        rows = snapshot["devices"]
        return {"order": [row["id"] for row in rows],
                "definitions": {row["id"]: data[row["revision"]]["data"] for row in rows}}
    return snapshot[slot]


class RunSnapshots:
    """Trusted backend. Attaching a DeviceManager binds definitions and write authority."""

    def __init__(self, directory, manager=None):
        self.store = RunSnapshotStore(directory)
        self.manager = manager

    def close(self):
        self.store.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _prepare(self, spec, expected_registry_revision=None):
        spec = mapping(spec, "$")
        if self.manager is None:
            return prepare(spec), None
        registry = self.manager.registry()
        revision = registry["registry_revision"]
        if expected_registry_revision is not None:
            check(integer(expected_registry_revision, "registry_revision", minimum=0) == revision,
                  "registry_conflict", "registry_revision", "生效注册修订已变化，请重新预览")
        ids = []
        for i, row in enumerate(array(spec.get("devices"), "devices")):
            path = f"devices[{i}]"
            if isinstance(row, dict):
                row = fields(row, path, ("id",))["id"]
            ids.append(identifier(row, path))
        check(len(ids) == len(set(ids)), "resource_conflict", "devices", "设备 ID 重复")
        devices = registry_devices(registry, ids, self.manager.drivers.versions())
        return prepare({**spec, "devices": devices}), revision

    def _preview(self, spec, *, expected_registry_revision=None, full=False):
        try:
            prepared, revision = self._prepare(deepcopy(spec), expected_registry_revision)
        except SnapshotError as exc:
            return {"ok": False, "diagnostics": [exc.diagnostic()]}
        value = prepared.snapshot.value()
        playback_ns = max((row["span_ns"] for row in value["timing"]), default=None)
        estimates = {"points": value["expect"]["points"], "repetitions": value["expect"]["repetitions"],
                     "max_local_window_ns": playback_ns, "total_duration_ns": None}
        return {"ok": True, "hash": prepared.snapshot.hash, "registry_revision": revision,
                "diagnostics": list(prepared.diagnostics), "estimates": estimates,
                "compiled": value["compiled"] if full else [
                    {key: row[key] for key in ("kind", "device", "channel", "samples", "count") if key in row}
                    for row in value["compiled"]]}

    def preview(self, spec, *, expected_registry_revision=None):
        return self._preview(spec, expected_registry_revision=expected_registry_revision)

    def _guard(self, revision, actor, epoch):
        if self.manager is None:
            return nullcontext()
        return self.manager.run_submission(revision, actor=actor, control_epoch=epoch)

    def _publish(self, spec, reason, *, actor, author_id, request_id, expected_registry_revision,
                 control_epoch, expected_hash=None, running=False, snapshot_id=None):
        author, reason = _metadata(actor, author_id, reason)
        fingerprint = None
        spec = deepcopy(spec)
        if snapshot_id is not None:
            snapshot_id = reference(snapshot_id, "snapshot_id")
        if expected_hash is not None:
            expected_hash = reference(expected_hash, "expected_hash")
        if request_id is not None:
            request_id = identifier(request_id, "request_id")
            fingerprint = digest(encode(json_value([running, spec, snapshot_id, author, reason,
                                                     expected_registry_revision, expected_hash], "request")))
            previous = self.store.previous(request_id, fingerprint)
            if previous is not None:
                return previous
        check(spec is not None or snapshot_id is not None, "invalid_snapshot", "spec", "请提供方案或历史快照 ID")
        prepared = revision = None
        if spec is not None:
            check(self.manager is None or expected_registry_revision is not None,
                  "registry_conflict", "registry_revision", "提交需要预览返回的生效注册修订")
            prepared, revision = self._prepare(spec, expected_registry_revision)
        if expected_hash is not None:
            actual = prepared.snapshot.hash if prepared is not None else snapshot_id
            check(actual == expected_hash, "snapshot_conflict", "expected_hash", "提交内容与预览哈希不同")
        with self._guard(revision, actor, control_epoch):
            return self.store.publish(prepared, author, reason, request_id=request_id, fingerprint=fingerprint,
                                      create_run=running, snapshot_id=snapshot_id)

    def commit(self, spec, reason, *, actor="human", author_id=None, request_id=None,
               expected_registry_revision=None, control_epoch=None, expected_hash=None):
        return self._publish(spec, reason, actor=actor, author_id=author_id, request_id=request_id,
                             expected_registry_revision=expected_registry_revision, control_epoch=control_epoch,
                             expected_hash=expected_hash)

    def submit(self, reason, *, request_id, spec=None, snapshot_id=None, actor="human", author_id=None,
               expected_registry_revision=None, control_epoch=None, expected_hash=None):
        identifier(request_id, "request_id")
        check((spec is None) != (snapshot_id is None), "invalid_snapshot", "spec", "请选择方案或历史快照")
        return self._publish(spec, reason, actor=actor, author_id=author_id, request_id=request_id,
                             expected_registry_revision=expected_registry_revision, control_epoch=control_epoch,
                             expected_hash=expected_hash, running=True, snapshot_id=snapshot_id)

    def derive(self, parent, overrides=None, *, point_id=None, actor="human", control_epoch=None):
        batch = self.store.get(parent)
        check(batch["kind"] == "batch", "invalid_plan", "parent", "点快照的父级必须是批次快照")
        if point_id is not None:
            identifier(point_id, "point_id")
        point = declared_point(batch, overrides, point_id=point_id)
        with self._guard(None, actor, control_epoch):
            return self.store.point(batch["snapshot_id"], point["point_id"])

    def get(self, id, *, slots=None, expand=True):
        return self.store.get(id, slots=slots, expand=expand)

    def compiled(self, id=None, *, spec=None, expected_registry_revision=None):
        check((id is None) != (spec is None), "invalid_snapshot", "id", "请选择已冻结快照或预览方案")
        if id is None:
            return self._preview(spec, expected_registry_revision=expected_registry_revision, full=True)
        snapshot = self.get(id, slots=["compiled"])
        return {"snapshot_id": snapshot["snapshot_id"], "compiled": snapshot["compiled"]}

    def diff(self, a, b):
        left, right = self.get(a), self.get(b)
        slots = {}
        for slot in SNAPSHOT_SLOTS:
            changes = []
            _diff(slot, _diff_value(left, slot), _diff_value(right, slot), changes)
            if changes:
                slots[slot] = changes
        return {"a": left["snapshot_id"], "b": right["snapshot_id"], "slots": slots}

    def list(self, filter=None, *, limit=100, offset=0):
        return self.store.list(filter, limit=limit, offset=offset)

    def rpc(self, op, args, actor):
        reads = {"snapshot.preview": self.preview, "snapshot.get": self.get,
                 "snapshot.compiled": self.compiled, "snapshot.diff": self.diff,
                 "snapshot.list": self.list, "experiment.status": self.store.status,
                 "experiment.events": self.store.events}
        writes = {"snapshot.commit": self.commit, "snapshot.derive": self.derive,
                  "experiment.submit": self.submit}
        if op in writes:
            check("author_id" not in args, "invalid_actor", "author_id", "作者身份由服务端确定")
            return writes[op](actor=actor, **args)
        check(op in reads, "unknown_operation", "op", "未知的运行快照操作")
        return reads[op](**args)
