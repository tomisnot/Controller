"""Device state authority, serialized I/O, durable operations and resource ownership."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import threading
import uuid

from .addressing import (endpoint_key, identity_key, normalize_endpoint, normalize_identity, text,
                         transport_catalog, transport_resource)
from .backend import DriverLoader
from .catalog import CARD_VERSION, REGISTRY_VERSION, describe, editable_spec, has_command, parse_registry, resource_key, validate_specs
from .model import DeviceError, DeviceSpec, Observation, clone, identifier, now, require
from .registry_file import file_digest, mirror, read_draft
from .store import Store, encode


def mark_stale(state):
    for value in state["values"].values():
        for key in ("sent", "confirmed", "observed"):
            if value.get(key):
                value[key]["stale"] = True


def close_session(state):
    state.update(connection="disconnected", session_id=None, identity_status="unverified")
    if state.get("observed_identity"):
        state["observed_identity"] = {**state["observed_identity"], "stale": True}
    mark_stale(state)
    for value in state["values"].values():
        value.pop("read_error", None)


@dataclass
class Entry:
    spec: DeviceSpec
    state: dict
    lock: object = field(default_factory=threading.RLock)
    backend: object = None


class DeviceManager:
    """Trusted in-process API. A transport must bind actor on the server, not from JSON.

    Device methods block until their adapter returns. Different devices can run in
    parallel; one device's driver never receives concurrent calls. No GUI imports.
    """

    def __init__(self, database, driver_loader: DriverLoader | None = None, *, registry_file=None):
        self.driver_loader = driver_loader or DriverLoader()
        self._store = Store(database)
        self.registry_file = Path(registry_file).resolve() if registry_file is not None else None
        self._registry_file_status = {}
        self._registry_meta = self._store.metadata("registry")
        self._candidates = {record["id"]: record for record in self._store.candidates()}
        self._guard = threading.RLock()
        self._drained = threading.Condition(self._guard)
        self._active = 0
        self._local = threading.local()
        self._entries = {}
        self._locks = {}
        self._closed = False
        self._closing = False
        self._fault = None
        self.stream_id = uuid.uuid4().hex
        self.mode = "human"
        self.control_epoch = uuid.uuid4().hex
        for raw, old in self._store.load():
            spec = DeviceSpec.from_dict(raw)
            state = clone(old)
            uncertain = old["connection"] != "disconnected" or old.get("busy") or old.get("lease") or old["quarantined"]
            close_session(state)
            if state.get("external_status"):
                state["external_status"]["stale"] = True
            state.update(busy=None, quarantined=bool(uncertain),
                         activity="unknown" if uncertain or not old.get("contacted", True) else "idle", revision=old["revision"] + 1)
            self._entries[spec.id] = Entry(spec, state, self._lock_for(spec))
            self._store.commit([(spec.to_dict(), state)], {"kind": "recovered", "device": spec.id,
                                                          "needs_reconciliation": bool(uncertain)})
        for request_id, fingerprint, receipt in self._store.pending():
            receipt.update(status="unknown", error={"code": "interrupted", "message": "服务曾在操作完成前中断；请核对设备，勿重放", "details": {}})
            self._store.commit([], {"kind": "operation_interrupted", "request_id": request_id},
                               operation=(request_id, fingerprint, receipt))
        if self._registry_meta is None:
            self._registry_meta = {"revision": 0, "order": list(self._entries),
                                   "categories": list(dict.fromkeys(e.spec.category for e in self._entries.values()))}
        self._registry_meta.setdefault("retired_ids", [])
        try:
            self._load_registry_file()
        except Exception:
            self._store.close()
            raise

    def _lock_for(self, spec):
        return self._locks.setdefault(resource_key(spec), threading.RLock())

    def _siblings(self, spec):
        key = resource_key(spec)
        return (entry for entry in self._entries.values()
                if entry.spec.id != spec.id and resource_key(entry.spec) == key)

    def _resource_blocker(self, spec):
        for peer in self._siblings(spec):
            state = peer.state
            if (state["connection"] != "disconnected" or state["lease"] or state["busy"]
                    or state["quarantined"] or state["activity"] == "active"):
                return peer.spec.id
        return None

    def _available(self):
        require(not self._closed and not self._closing, "closed", "设备管理服务正在关闭或已关闭")
        require(self._fault is None, "storage_fault", "存储故障后已阻止新操作，请重新启动并核对状态", cause=self._fault)

    def _permit(self, actor, epoch):
        self._available()
        require(actor in ("human", "ai"), "invalid_actor", "未知调用通道")
        require(self.mode in ("shared", actor), "write_denied", f"当前写权为 {self.mode}")
        if actor == "ai":
            require(epoch == self.control_epoch, "stale_control", "控制权已变化，请重读状态")

    def _commit(self, states, kind, *, extra=None, remove=(), operation=None):
        """Called with guard. Publish in-memory state only after the SQL transaction commits."""
        event = {"kind": kind, "request_id": getattr(self._local, "request_id", None), **(extra or {})}
        rows = [(self._entries[k].spec.to_dict(), v) for k, v in states.items()]
        self._persist(rows, event, remove=remove, operation=operation)
        for key, state in states.items():
            self._entries[key].state = state

    def _persist(self, rows, event, **changes):
        try:
            self._store.commit(rows, event, **changes)
        except Exception as exc:
            self._fault = str(exc)
            raise DeviceError("storage_fault", "持久记录失败；操作结果需要核对", cause=str(exc)) from exc

    def _change(self, device, kind, update, **extra):
        with self._guard:
            before = self._entries[device].state
            state = clone(before)
            update(state)
            state["revision"] += 1
            changed = {k: {"before": before.get(k), "after": v} for k, v in state.items()
                       if k not in ("lease", "busy") and before.get(k) != v}
            self._commit({device: state}, kind, extra={"device": device, "changes": changed, **extra})

    def _view(self, entry, actor="human"):
        state = clone(entry.state)
        if state["lease"]:
            state["lease"].pop("token", None)
        spec = entry.spec
        identity, description = describe(spec)
        endpoint_kind = spec.endpoint["transport"]
        blocker = self._resource_blocker(spec)
        supported = has_command(spec) and self.driver_loader.available(spec.driver)
        online = supported and state["connection"] == "connected"
        writable = self.mode in (actor, "shared")
        if endpoint_kind == "none":
            availability = "no_command"
        elif endpoint_kind == "unconfigured":
            availability = "unconfigured"
        elif state.get("identity_status") == "mismatch":
            availability = "identity_mismatch"
        elif state["quarantined"]:
            availability = "needs_reconciliation"
        elif blocker:
            availability = "resource_busy"
        elif state["busy"]:
            availability = "busy"
        elif state["lease"]:
            availability = "leased"
        elif online:
            availability = "available"
        elif state["error"]:
            availability = "failed"
        else:
            availability = state["connection"] if supported else "driver_unavailable"
        active = online and not state["busy"] and not blocker
        commands = {}
        def command(name, offered, enabled, mutates, **fields):
            if offered:
                commands[name] = {"command": name, "available": bool(enabled), "mutates": mutates, **fields}
        changeable = writable and active and not state["quarantined"]
        command("connect", supported, writable and not blocker and state["connection"] == "disconnected",
                True)
        command("disconnect", supported, changeable and not state["lease"] and state["activity"] == "idle", True)
        command("read", supported and any(p.readable for p in spec.parameters.values()), active, False)
        command("configure", supported and any(p.writable for p in spec.parameters.values()), changeable,
                True, requires_lease=True)
        command("identify", online and callable(getattr(entry.backend, "identify_identity", None)),
                active and not state["lease"] and not state["quarantined"] and state["activity"] == "idle", False)
        command("read_status", self.driver_loader.status_source(spec.status_source) is not None, not state["busy"], False)
        raw_spec = spec.to_dict()
        for key, action in spec.actions.items():
            command(f"invoke:{key}", supported, changeable if action.mutates else active, action.mutates,
                    action=key, requires_lease=action.mutates, parameters=raw_spec["actions"][key]["parameters"])
        card_state = {"connection": state["connection"], "activity": state["activity"], "availability": availability,
                      "error": state["error"], "values": state["values"], "last_action": state["last_action"],
                      "revision": state["revision"], "identity_status": state.get("identity_status", "unverified"),
                      "observed_identity": state.get("observed_identity"), "resource_blocker": blocker,
                      "session_id": state.get("session_id"), "source": "device_manager",
                      "external_status": state.get("external_status") or {
                          "source": spec.status_source, "state": "unknown" if spec.status_source else "unconfigured"}}
        return {"spec": raw_spec, **state,
                "card": {"version": CARD_VERSION, "identity": identity, "description": description,
                         "state": card_state, "commands": commands}}

    def snapshot(self, device=None, *, actor="human"):
        with self._guard:
            require(not self._closed, "closed", "服务已关闭")
            if device:
                require(device in self._entries, "not_found", "设备不存在", device=device)
                return {**self._view(self._entries[device], actor), "schema_version": CARD_VERSION,
                        "registry_revision": self._registry_meta["revision"], "mode": self.mode,
                        "stream_id": self.stream_id, "cursor": self._store.cursor()}
            return {"schema_version": CARD_VERSION, "registry_revision": self._registry_meta["revision"],
                    "categories": clone(self._registry_meta["categories"]),
                    "registry_file": clone(self._registry_file_status),
                    "stream_id": self.stream_id, "cursor": self._store.cursor(), "mode": self.mode,
                    "control_epoch": self.control_epoch, "storage_fault": self._fault,
                    "transports": self.transports(),
                    "devices": [self._view(self._entries[key], actor) for key in self._registry_meta["order"]]}

    def sync(self, after, stream_id, registry_revision, *, actor="human"):
        """Incremental device projection from the same lock and event cursor."""
        with self._guard:
            require(not self._closed, "closed", "服务已关闭")
            delta = self.changes(after, limit=500, stream_id=stream_id)
            if (delta.get("reset_required") or delta.get("has_more")
                    or registry_revision != self._registry_meta["revision"]
                    or any(e["kind"] == "control_changed" for e in delta["events"])):
                return {"snapshot": self.snapshot(actor=actor)}
            changed = {e.get("device") for e in delta["events"]}
            for event in delta["events"]:
                changed.update(event.get("devices", []))
            resources = {resource_key(self._entries[key].spec) for key in changed if key in self._entries}
            return {"stream_id": self.stream_id, "cursor": delta["cursor"],
                    "registry_file": clone(self._registry_file_status), "storage_fault": self._fault,
                    "devices": [self._view(entry, actor) for entry in self._entries.values()
                                if resource_key(entry.spec) in resources]}

    def changes(self, after=0, limit=100, stream_id=None):
        require(type(after) is int and after >= 0 and type(limit) is int and 1 <= limit <= 500,
                "invalid_arguments", "事件游标或页大小不合法")
        with self._guard:
            if stream_id is not None and stream_id != self.stream_id:
                return {"reset_required": True, "stream_id": self.stream_id}
            events = self._store.events(after, limit)
            return {"stream_id": self.stream_id, "events": events,
                    "cursor": events[-1]["seq"] if events else after,
                    "has_more": bool(events and events[-1]["seq"] < self._store.cursor())}

    def operation(self, request_id, *, actor="human"):
        with self._guard:
            row = self._store.operation(request_id)
            require(row is not None, "not_found", "请求不存在")
            receipt = row[1]
            require(actor == "human" or receipt["actor"] == actor, "read_denied", "不能读取另一个通道的操作回执")
            return receipt

    def execute(self, command, arguments=None, *, actor="human", request_id=None, control_epoch=None):
        """Idempotent command receipt. Even unknown outcomes retain their original request ID."""
        require(arguments is None or isinstance(arguments, dict), "invalid_arguments", "命令参数必须是对象")
        require(isinstance(command, str), "invalid_arguments", "命令名必须是字符串")
        arguments = clone(arguments or {})
        request_id = identifier(request_id or uuid.uuid4().hex)
        fingerprint = hashlib.sha256(encode([command, arguments, actor]).encode()).hexdigest()
        with self._guard:
            self._available()
            require(actor in ("human", "ai"), "invalid_actor", "未知调用通道")
            old = self._store.operation(request_id)
            if old:
                require(old[0] == fingerprint, "request_conflict", "同一请求 ID 已用于不同操作")
                return old[1]
            methods = {name: getattr(self, "_" + name) for name in (
                "register", "update", "remove", "connect", "disconnect", "read", "configure",
                 "invoke", "stop", "acquire", "release", "reclaim", "set_mode", "identify", "read_status",
                 "registry_apply", "registry_apply_file", "propose_candidate", "discover",
                 "claim_candidate", "dismiss_candidate")}
            require(command in methods, "unknown_command", f"未知命令 {command}")
            receipt = {"request_id": request_id, "command": command, "actor": actor, "status": "pending", "accepted_at": now(),
                       "arguments": {k: v for k, v in arguments.items() if k != "token"}}
            self._commit({}, "operation_accepted", extra={"request_id": request_id, "command": command, "actor": actor},
                         operation=(request_id, fingerprint, receipt))
            self._active += 1
        self._local.request_id = request_id
        try:
            result = methods[command](actor=actor, epoch=control_epoch, **arguments)
            receipt.update(status="completed", result=clone(result))
        except DeviceError as exc:
            receipt.update(status="unknown" if exc.code in ("device_outcome_unknown", "storage_fault") else "failed", error=exc.payload())
        except (TypeError, ValueError) as exc:
            receipt.update(status="failed", error=DeviceError("invalid_arguments", str(exc)).payload())
        except Exception as exc:
            receipt.update(status="unknown", error=DeviceError("internal_error", str(exc)).payload())
        finally:
            self._local.request_id = None
        receipt["finished_at"] = now()
        with self._guard:
            try:
                self._commit({}, "operation_finished", extra={"request_id": request_id, "status": receipt["status"]},
                             operation=(request_id, fingerprint, receipt))
            finally:
                self._active -= 1
                self._drained.notify_all()
        return receipt

    def _specs(self):
        return {key: self._entries[key].spec for key in self._registry_meta["order"]}

    def registry(self):
        with self._guard:
            require(not self._closed, "closed", "服务已关闭")
            return {"version": REGISTRY_VERSION, "registry_revision": self._registry_meta["revision"],
                    "categories": clone(self._registry_meta["categories"]),
                    "devices": [editable_spec(spec) for spec in self._specs().values()]}

    @contextmanager
    def run_submission(self, revision, *, actor, control_epoch):
        """Serialize the final snapshot publication with registry and ownership updates."""
        with self._guard:
            self._permit(actor, control_epoch)
            if revision is not None:
                self._expect_registry(revision)
            yield

    def _sync_registry_file(self, accepted_digest=None):
        if self.registry_file is None:
            self._registry_file_status = {"path": None, "state": "unconfigured"}
            return
        # Records, active version and approved text digest commit before the
        # editable mirror. After a crash the active version is recoverable.
        previous = self._store.metadata("registry_file_digest")
        current = self._store.metadata("registry_file_submission")
        result = mirror(self.registry_file, self.registry(), safe_digests={previous, current, accepted_digest})
        if result["state"] == "synced" and (
                previous != result["digest"] or self._store.metadata("registry_file_pending")):
            try:
                self._store.commit([], {"kind": "registry_file_synced", "revision": self._registry_meta["revision"]},
                                   metadata={"registry_file_digest": result["digest"],
                                             "registry_file_submission": None, "registry_file_pending": False})
            except Exception as exc:
                result = {**result, "state": "error", "message": str(exc)}
        self._registry_file_status = result

    def _load_registry_file(self):
        """Activate edits made while stopped, or finish a previously accepted publication."""
        if (self.registry_file is None or not self.registry_file.exists()
                or self._store.metadata("registry_file_pending")):
            self._sync_registry_file()
            return
        document, digest = read_draft(self.registry_file)
        if digest == self._store.metadata("registry_file_digest"):
            self._registry_file_status = {"path": str(self.registry_file), "state": "synced", "digest": digest}
            return
        revision, categories, specs = parse_registry(document)
        fresh = self._store.metadata("registry") is None and not self._entries
        if not fresh:
            self._expect_registry(revision)
        self._publish_registry(specs, categories, actor="human", reason="启动时读取设备注册表",
                               kind="registry_loaded", accepted_digest=digest,
                               initial_revision=revision if fresh else None)

    def _check_registry_file(self, expected_digest):
        if self.registry_file is None:
            return
        try:
            current = file_digest(self.registry_file)
        except OSError as exc:
            raise DeviceError("registry_file_error", str(exc)) from exc
        if current != expected_digest:
            self._registry_file_status = {"path": str(self.registry_file), "state": "edited",
                                          "message": "注册表文件已有改动，请先校验并提交文件"}
            raise DeviceError("registry_file_conflict", self._registry_file_status["message"])

    def _expect_registry(self, revision):
        require(type(revision) is int and revision == self._registry_meta["revision"],
                "registry_conflict", "注册表版本已变化，请比较当前版本后重新提交",
                current_revision=self._registry_meta["revision"])

    @staticmethod
    def _binding(spec):
        if spec is None:
            return None
        return {"endpoint": spec.endpoint, "identity": spec.identity, "resource_id": spec.resource_id}

    @staticmethod
    def _only_presentation(previous, replacement):
        ignored = {"label", "category"}
        before, after = editable_spec(previous), editable_spec(replacement)
        return all(before[key] == value for key, value in after.items() if key not in ignored)

    def _registry_diff(self, specs, categories):
        before = self._specs()
        return {"added": [key for key in specs if key not in before],
                "removed": [key for key in before if key not in specs],
                "changed": [key for key in specs if key in before and before[key] != specs[key]],
                "order_changed": list(before) != list(specs),
                "categories_changed": categories != self._registry_meta["categories"]}

    def registry_preview(self, document=None):
        file_digest = None
        if document is None:
            require(self.registry_file is not None, "registry_file_unconfigured", "服务未配置注册表文件")
            document, file_digest = read_draft(self.registry_file)
        revision, categories, specs = parse_registry(document)
        with self._guard:
            self._available()
            self._expect_registry(revision)
            diff = self._registry_diff(specs, categories)
            for key in diff["added"] + diff["changed"]:
                self._validate_binding(self._specs().get(key), specs[key], "human")
                if key not in self._entries or not self._only_presentation(self._entries[key].spec, specs[key]):
                    self._make_backend(specs[key])
            blockers = {}
            for key in diff["added"] + diff["changed"] + diff["removed"]:
                try:
                    self._check_replacement(self._entries.get(key), specs.get(key))
                except DeviceError as exc:
                    blockers[key] = exc.payload()
            return {"registry_revision": revision, **diff, "blockers": blockers, "file_digest": file_digest}

    def driver_versions(self):
        paths = {entry.spec.driver for entry in self._entries.values() if has_command(entry.spec)}
        return {path: self.driver_loader.version(path) for path in paths}

    def _make_backend(self, spec):
        return self.driver_loader.create(spec) if has_command(spec) else None

    def _validate_binding(self, old, new, actor):
        if old is None:
            require(new.id not in self._registry_meta["retired_ids"], "retired_device_id",
                    "该设备 ID 已退役，不能指向另一台设备", device=new.id)
        if old is not None and identity_key(old.identity) is not None:
            require(identity_key(old.identity) == identity_key(new.identity), "identity_mismatch",
                    "已登记的物理身份不能覆盖；请修正端点或另登记设备", device=old.id)
        if actor == "ai" and self._binding(old) != self._binding(new):
            key = endpoint_key(new.endpoint)
            require(key is None or not any(item["status"] == "pending" and endpoint_key(item["endpoint"]) == key
                                           for item in self._candidates.values()),
                    "human_confirmation_required", "候选端点需要人工确认")

    def _check_replacement(self, old, new):
        if old is not None and new is not None and self._only_presentation(old.spec, new):
            return
        if old is not None:
            self._free(old)
            require(old.state["connection"] == "disconnected", "connected", "请先断开设备再修改绑定",
                    device=old.spec.id)
            blocked = self._resource_blocker(old.spec)
            require(not blocked, "resource_in_use", "原物理资源仍在使用", device=blocked)
        if new is not None:
            blocked = self._resource_blocker(new)
            require(not blocked, "resource_in_use", "目标物理资源仍在使用", device=blocked)

    def _publish_registry(self, specs, categories, *, actor, reason, kind, candidate=None,
                          accepted_digest=None, initial_revision=None):
        """Called under the command guard. Publish all definitions in one transaction."""
        reason = text(reason, "reason", maximum=1000)
        file_base = accepted_digest or self._store.metadata("registry_file_digest")
        self._check_registry_file(file_base)
        diff = self._registry_diff(specs, categories)
        if not any(diff.values()) and candidate is None and initial_revision is None:
            self._sync_registry_file(accepted_digest)
            return {"registry_revision": self._registry_meta["revision"], **diff,
                    "registry_file": clone(self._registry_file_status)}
        touched = diff["added"] + diff["changed"] + diff["removed"]
        entries = {}
        bindings = []
        locks = {}
        for key in touched:
            old = self._entries.get(key)
            new = specs.get(key)
            if old is not None and new is not None and self._only_presentation(old.spec, new):
                continue
            for spec in (old.spec if old else None, new):
                if spec is not None:
                    locks[resource_key(spec)] = self._lock_for(spec)
        with self._try_locks(locks.values()):
            for key in touched:
                old, new = self._entries.get(key), specs.get(key)
                if new is not None:
                    self._validate_binding(old.spec if old else None, new, actor)
                self._check_replacement(old, new)
                before = self._binding(old.spec if old else None)
                after = self._binding(new)
                if before != after:
                    bindings.append({"device": key, "before": before, "after": after,
                                     "evidence": candidate["identity"] if candidate else
                                     (new.identity if new else old.spec.identity)})
                if new is None:
                    continue
                if old is not None and self._only_presentation(old.spec, new):
                    entries[key] = (new, {**old.state, "revision": old.state["revision"] + 1}, old.backend)
                else:
                    state = {"revision": old.state["revision"] + 1 if old else 1,
                             "connection": "disconnected", "activity": "unknown", "quarantined": False,
                             "contacted": False, "lease": None, "busy": None, "error": None, "values": {},
                             "last_action": None, "session_id": None, "identity_status": "unverified",
                             "observed_identity": None}
                    entries[key] = (new, state, self._make_backend(new))
            revision = self._registry_meta["revision"] + 1 if initial_revision is None else initial_revision
            meta = {"revision": revision, "categories": list(categories), "order": list(specs),
                    "retired_ids": self._registry_meta["retired_ids"] + diff["removed"]}
            metadata = {"registry": meta}
            if self.registry_file is not None:
                self._check_registry_file(file_base)
                metadata.update(registry_file_submission=file_base, registry_file_pending=True)
            event = {"kind": kind, "request_id": getattr(self._local, "request_id", None), "actor": actor, "reason": reason,
                     "registry_revision": revision, "bindings": bindings, **diff}
            if len(touched) == 1:
                event["device"] = touched[0]
            if candidate:
                event.update(candidate=candidate["id"], proposed_by=candidate["proposed_by"])
            self._persist([(new.to_dict(), state) for new, state, _ in entries.values()], event,
                          remove=diff["removed"], metadata=metadata, candidates=[candidate] if candidate else [])
            for key in diff["removed"]:
                del self._entries[key]
            for key, (new, state, backend) in entries.items():
                old = self._entries.get(key)
                if old is not None and self._only_presentation(old.spec, new):
                    old.spec, old.state = new, state
                else:
                    self._entries[key] = Entry(new, state, self._lock_for(new), backend)
            self._registry_meta = meta
            if candidate:
                self._candidates[candidate["id"]] = candidate
        self._sync_registry_file(accepted_digest)
        return {"registry_revision": revision, **diff, "registry_file": clone(self._registry_file_status)}

    def _apply_document(self, document, reason, actor, epoch, accepted_digest=None):
        revision, categories, specs = parse_registry(document)
        with self._guard:
            self._permit(actor, epoch)
            self._expect_registry(revision)
            return self._publish_registry(specs, categories, actor=actor, reason=reason,
                                          kind="registry_applied", accepted_digest=accepted_digest)

    def _registry_apply(self, document, reason, *, actor, epoch):
        return self._apply_document(document, reason, actor, epoch)

    def _registry_apply_file(self, reason, expected_digest, *, actor, epoch):
        require(self.registry_file is not None, "registry_file_unconfigured", "服务未配置注册表文件")
        document, digest = read_draft(self.registry_file)
        require(digest == expected_digest,
                "registry_file_conflict", "文件在预览之后被修改，请重新校验差异")
        return self._apply_document(document, reason, actor, epoch, digest)

    def _register(self, spec, reason="显式登记设备", *, actor, epoch):
        definition = DeviceSpec.from_dict(spec)
        with self._guard:
            self._permit(actor, epoch)
            specs = self._specs()
            require(definition.id not in specs, "already_exists", "设备 ID 已存在")
            specs[definition.id] = definition
            validate_specs(specs)
            categories = list(dict.fromkeys(self._registry_meta["categories"] + [definition.category]))
            self._publish_registry(specs, categories, actor=actor, reason=reason, kind="registered")
            return self._view(self._entries[definition.id], actor)

    def transports(self):
        return transport_catalog(self.driver_loader.enumerators())

    def _candidate_blocker(self, candidate, device=None):
        """Readable preflight. Claim repeats these checks under the write lock."""
        for entry in self._entries.values():
            if entry.spec.id != device and endpoint_key(entry.spec.endpoint) == endpoint_key(candidate["endpoint"]):
                return {"code": "address_in_use", "device": entry.spec.id}
            if (entry.spec.id != device and identity_key(candidate["identity"]) is not None
                    and identity_key(entry.spec.identity) == identity_key(candidate["identity"])):
                return {"code": "identity_in_use", "device": entry.spec.id}
            if ((transport_resource(entry.spec.endpoint) == transport_resource(candidate["endpoint"])
                 or entry.spec.id == device)
                    and (entry.state["lease"] or entry.state["busy"] or entry.state["quarantined"]
                         or entry.state["connection"] != "disconnected")):
                return {"code": "resource_in_use", "device": entry.spec.id}
        if device in self._entries:
            blocked = self._resource_blocker(self._entries[device].spec)
            if blocked:
                return {"code": "resource_in_use", "device": blocked}
            expected = identity_key(self._entries[device].spec.identity)
            found = identity_key(candidate["identity"])
            if expected is not None and expected != found:
                return {"code": "identity_mismatch" if found else "identity_unverified", "device": device}
        return None

    def candidates(self, *, include_resolved=False, device=None):
        with self._guard:
            if device is not None:
                require(isinstance(device, str) and device in self._entries, "not_found", "目标设备不存在")
            return [{"candidate": clone(item), "blocker": self._candidate_blocker(item, device)}
                    for item in self._candidates.values() if include_resolved or item["status"] == "pending"]

    def _record_candidates(self, records, source, actor, reason):
        with self._guard:
            self._available()
            result, new = [], []
            for raw in records:
                endpoint = normalize_endpoint(raw["endpoint"])
                require(endpoint["transport"] not in {"none", "unconfigured"},
                        "invalid_endpoint", "候选必须有具体端点")
                identity = normalize_identity(raw.get("identity", {"kind": "endpoint_only", "source": source}))
                match = next((item for item in list(self._candidates.values()) + new
                              if item["status"] == "pending" and item["endpoint"] == endpoint
                              and item["identity"] == identity and item["source"] == source), None)
                if match is None:
                    match = {"id": uuid.uuid4().hex, "status": "pending", "endpoint": endpoint,
                             "identity": identity, "source": source, "proposed_by": actor,
                             "observed_at": now(), "reason": reason}
                    new.append(match)
                result.append({"candidate": clone(match), "blocker": self._candidate_blocker(match)})
            if new:
                self._persist([], {"kind": "candidates_proposed", "request_id": self._local.request_id,
                                   "actor": actor, "candidate_ids": [item["id"] for item in new]},
                              candidates=new)
                self._candidates.update((item["id"], item) for item in new)
            return {"candidates": result}

    def _propose_candidate(self, endpoint, reason, identity=None, *, actor, epoch):
        # Proposals have their own journal, confer no write control and do no I/O.
        evidence = normalize_identity(identity if identity is not None else {"kind": "endpoint_only"})
        require(evidence["kind"] != "reported", "invalid_identity", "设备自报证据只能由枚举器或设备驱动提供")
        return self._record_candidates([{"endpoint": endpoint, "identity": evidence}], "proposal",
                                       actor, text(reason, "reason"))

    def _discover(self, transport, *, actor, epoch):
        identifier(transport)
        # Providers are passive. Probing an instrument through an unowned
        # session would race existing leases; active identify is a separate op.
        records = self.driver_loader.enumerate(transport)
        require(isinstance(records, list) and len(records) <= 1024 and
                all(isinstance(record, dict) and isinstance(record.get("endpoint"), dict)
                    and record["endpoint"].get("transport") == transport for record in records),
                "driver_contract", "枚举器必须返回本传输类型的候选列表")
        return self._record_candidates(records, f"enumerator:{transport}", actor, "主动枚举端点")

    def _pending_candidate(self, candidate_id):
        identifier(candidate_id)
        item = self._candidates.get(candidate_id)
        require(item is not None and item["status"] == "pending",
                "candidate_unavailable", "候选不存在或已处理")
        return item

    def _claim_candidate(self, candidate_id, expected_registry_revision, reason, *, actor, epoch,
                         spec=None, device=None):
        require(actor == "human", "human_confirmation_required", "候选需要经人工入口确认")
        require((spec is None) != (device is None), "invalid_arguments", "请选择登记新设备或改绑已有设备")
        with self._guard:
            self._permit(actor, epoch)
            self._expect_registry(expected_registry_revision)
            candidate = self._pending_candidate(candidate_id)
            blocker = self._candidate_blocker(candidate, device)
            require(blocker is None, blocker["code"] if blocker else "", "候选冲突，请核对身份或纠正绑定",
                    **({"device": blocker["device"]} if blocker else {}))
            specs = self._specs()
            if device is not None:
                identifier(device)
                require(device in specs, "not_found", "目标设备不存在")
                raw = editable_spec(specs[device])
                # A manually recorded asset number remains useful until an
                # enumerator supplies a comparable device identity.
                evidence = candidate["identity"] if identity_key(candidate["identity"]) else specs[device].identity
            else:
                require(isinstance(spec, dict), "invalid_arguments", "需要设备定义")
                raw = dict(spec)
                require(identifier(raw.get("id")) not in specs, "already_exists", "设备 ID 已存在")
                evidence = candidate["identity"]
            raw.update(endpoint=candidate["endpoint"], identity=evidence)
            definition = DeviceSpec.from_dict(raw)
            specs[definition.id] = definition
            validate_specs(specs, strict=True)
            categories = list(dict.fromkeys(self._registry_meta["categories"] + [definition.category]))
            claimed = {**candidate, "status": "claimed", "resolved_at": now(),
                       "confirmed_by": actor, "device": definition.id, "resolution_reason": reason}
            return self._publish_registry(specs, categories, actor=actor, reason=reason,
                                          kind="candidate_claimed", candidate=claimed)

    def _dismiss_candidate(self, candidate_id, reason, *, actor, epoch):
        require(actor == "human", "human_confirmation_required", "候选需要经人工入口处理")
        with self._guard:
            self._permit(actor, epoch)
            candidate = self._pending_candidate(candidate_id)
            dismissed = {**candidate, "status": "dismissed", "resolved_at": now(),
                         "confirmed_by": actor, "resolution_reason": text(reason, "reason")}
            self._persist([], {"kind": "candidate_dismissed", "candidate": candidate_id,
                               "request_id": self._local.request_id, "actor": actor}, candidates=[dismissed])
            self._candidates[candidate_id] = dismissed
            return {"candidate": clone(dismissed)}

    @contextmanager
    def _entry(self, device):
        with self._guard:
            self._available()
            require(device in self._entries, "not_found", "设备不存在", device=device)
            entry = self._entries[device]
        with entry.lock:
            with self._guard:
                require(self._entries.get(device) is entry, "not_found", "设备已被移除")
            yield entry

    def _revision(self, entry, expected_revision):
        require(type(expected_revision) is int and expected_revision == entry.state["revision"],
                "revision_conflict", "设备状态已变化，请刷新后重提", current_revision=entry.state["revision"])

    def _update(self, device, changes, expected_revision, reason="显式更新设备登记", *, actor, epoch):
        with self._entry(device) as entry, self._guard:
            self._permit(actor, epoch)
            self._revision(entry, expected_revision)
            allowed = {"label", "settings", "endpoint", "category", "kind",
                       "resource_id", "identity", "status_source"}
            require(isinstance(changes, dict) and changes.keys() <= allowed,
                    "invalid_arguments", "设备修改字段无效")
            raw = editable_spec(entry.spec)
            raw.update(changes)
            spec = DeviceSpec.from_dict(raw)
            specs = self._specs()
            specs[device] = spec
            validate_specs(specs)
            categories = list(dict.fromkeys(self._registry_meta["categories"] + [spec.category]))
            self._publish_registry(specs, categories, actor=actor, reason=reason, kind="definition_updated")
            return self._view(self._entries[device], actor)

    def _free(self, entry):
        require(not entry.state["busy"], "busy", "设备正在执行操作")
        require(entry.state["lease"] is None, "leased", "设备仍被占用")
        require(not entry.state["quarantined"] and (entry.state["activity"] == "idle" or not entry.state.get("contacted", True)),
                "needs_reconciliation", "输出未确认停止")

    @contextmanager
    def _resource_locks(self, devices):
        for device in devices:
            require(device in self._entries, "not_found", "设备不存在", device=device)
        with self._try_locks(self._entries[device].lock for device in sorted(devices)):
            yield

    @contextmanager
    def _try_locks(self, locks):
        """Nonblocking under guard: never invert the resource-lock/guard order."""
        acquired = []
        try:
            for lock in dict.fromkeys(locks):
                require(lock.acquire(blocking=False), "busy", "物理资源正在执行操作")
                acquired.append(lock)
            yield
        finally:
            for lock in reversed(acquired):
                lock.release()

    def _remove(self, device, expected_revision, reason="显式移除设备", *, actor, epoch):
        with self._entry(device) as entry, self._guard:
            self._permit(actor, epoch)
            self._revision(entry, expected_revision)
            specs = self._specs()
            del specs[device]
            self._publish_registry(specs, self._registry_meta["categories"],
                                   actor=actor, reason=reason, kind="removed")
            return {"removed": device}

    def _lease(self, entry, token, actor):
        lease = entry.state["lease"]
        require(lease is not None and lease["token"] == token and lease["actor"] == actor,
                "lease_required", "需要本调用通道持有的有效占用令牌")

    def _acquire(self, devices, owner, expected_revisions=None, *, actor, epoch):
        require(isinstance(devices, list) and devices and len(set(devices)) == len(devices), "invalid_arguments", "设备列表不能为空或重复")
        require(isinstance(owner, str) and 0 < len(owner) <= 120, "invalid_arguments", "需要占用者名称或 run_id")
        with self._guard, self._resource_locks(devices):
            self._permit(actor, epoch)
            if expected_revisions is not None:
                require(isinstance(expected_revisions, dict) and set(expected_revisions) == set(devices),
                        "invalid_arguments", "占用版本必须与设备列表对应")
            for device in devices:
                require(device in self._entries, "not_found", "设备不存在", device=device)
                entry = self._entries[device]
                if expected_revisions is not None:
                    self._revision(entry, expected_revisions[device])
                self._free(entry)
                self._online(entry)
                blocked = self._resource_blocker(entry.spec)
                require(not blocked, "resource_in_use", "同一物理资源已有连接或占用", device=blocked)
            token = uuid.uuid4().hex
            states = {}
            for device in devices:
                states[device] = {**self._entries[device].state, "revision": self._entries[device].state["revision"] + 1,
                                  "lease": {"token": token, "actor": actor, "owner": owner, "acquired_at": now()}}
            self._commit(states, "acquired", extra={"devices": devices, "owner": owner, "actor": actor})
            return {"token": token, "devices": devices, "owner": owner,
                    "revisions": {device: states[device]["revision"] for device in devices}}

    def _release(self, devices, token, *, actor, epoch):
        require(isinstance(devices, list) and devices and len(set(devices)) == len(devices), "invalid_arguments", "设备列表无效")
        with self._guard, self._resource_locks(devices):
            self._permit(actor, epoch)
            states = {}
            for device in devices:
                require(device in self._entries, "not_found", "设备不存在")
                entry = self._entries[device]
                self._lease(entry, token, actor)
                require(not entry.state["busy"], "busy", "设备正在执行操作")
                require(not entry.state["quarantined"] and entry.state["activity"] == "idle", "needs_reconciliation", "输出尚未确认停止，不能释放占用")
                states[device] = {**entry.state, "lease": None, "revision": entry.state["revision"] + 1}
            self._commit(states, "released", extra={"devices": devices})
            return {"released": devices}

    def _reclaim(self, device, *, actor, epoch):
        require(actor == "human", "write_denied", "只有人能回收已停止设备的旧占用")
        with self._entry(device) as entry, self._guard:
            require(not entry.state["quarantined"] and entry.state["activity"] == "idle",
                    "needs_reconciliation", "请先连接并停止设备，确认输出结束后再回收占用")
            self._change(device, "lease_reclaimed", lambda s: s.update(lease=None), previous_owner=(entry.state["lease"] or {}).get("owner"))
            return self.snapshot(device)

    def _set_mode(self, mode, *, actor, epoch):
        require(actor == "human", "write_denied", "只有人工控制入口能切换写权")
        require(mode in ("human", "ai", "shared", "locked"), "invalid_arguments", "未知控制模式")
        with self._guard:
            self._available()
            new_epoch = uuid.uuid4().hex
            self._commit({}, "control_changed", extra={"mode": mode, "control_epoch": new_epoch})
            self.mode, self.control_epoch = mode, new_epoch
            return {"mode": mode, "control_epoch": new_epoch,
                    "in_flight": [e.spec.id for e in self._entries.values() if e.state["busy"]],
                    "note": "阻止后续写入；已进入驱动的调用仍需等待回执。未暂停 AI 宿主或实验时序。"}

    def _activity(self, entry):
        value = entry.backend.activity()
        require(value in ("idle", "active", "unknown"), "driver_contract", "驱动返回无效的活动状态")
        return value

    @contextmanager
    def _io(self, entry, *, mutates=True, actor=None, epoch=None):
        device = entry.spec.id
        with self._guard:
            if actor is not None:
                self._permit(actor, epoch)
            self._change(device, "io_started", lambda s: s.update(busy={"request_id": self._local.request_id, "since": now()}))
        try:
            yield
        except Exception as exc:
            error = DeviceError("device_outcome_unknown" if mutates else "read_failed", str(exc))
            def fail(s):
                s["error"] = error.payload()
                if mutates:
                    s.update(quarantined=True, activity="unknown")
                    mark_stale(s)
            self._change(device, "io_failed", fail)
            raise error from exc
        finally:
            self._change(device, "io_finished", lambda s: s.update(busy=None))

    def _connect(self, device, *, actor, epoch):
        with self._entry(device) as entry:
            with self._guard:
                self._permit(actor, epoch)
                self._require_command(entry.spec)
                blocked = self._resource_blocker(entry.spec)
                require(not blocked, "resource_in_use", "同一物理资源已有连接、占用或待核对状态", device=blocked)
                require(entry.state["connection"] == "disconnected", "connected", "设备已连接；重连前先停止并断开")
                # Recovery can reconnect a quarantined lease, but must not restore outputs.
                self._change(device, "connecting", lambda s: s.update(connection="connecting", contacted=True))
            identity_error = None
            try:
                with self._io(entry, actor=actor, epoch=epoch):
                    if entry.backend is None:
                        entry.backend = self.driver_loader.create(entry.spec)
                    entry.backend.connect()
                    observed = self._observe_identity(entry)
                    identity_error = self._compare_identity(entry, observed)
                    if identity_error:
                        self._reject_identity(entry, observed, identity_error)
                    else:
                        activity = self._activity(entry)
                        self._change(device, "connected", lambda s: s.update(
                            connection="connected", activity=activity, session_id=uuid.uuid4().hex,
                            observed_identity=observed, identity_status=self._matched_status(entry, observed),
                            quarantined=s["quarantined"] or activity == "unknown", error=None,
                            last_action=self._last_action("connect")))
            except DeviceError:
                # A timeout does not prove the adapter never opened a session.
                if entry.backend is not None:
                    try:
                        entry.backend.disconnect()
                    except Exception:
                        pass  # _io already recorded quarantine and unknown outcome.
                self._change(device, "connection_failed", close_session)
                raise
            if identity_error:
                raise identity_error
            return self.snapshot(device, actor=actor)

    @staticmethod
    def _require_command(spec):
        kind = spec.endpoint["transport"]
        require(kind != "none", "no_command_channel", "设备没有命令通道", device=spec.id)
        require(kind != "unconfigured", "endpoint_unconfigured", "尚未配置命令端点", device=spec.id)

    def _last_action(self, name):
        return {"action": name, "at": now(), "request_id": self._local.request_id}

    def _observe_identity(self, entry):
        reader = getattr(entry.backend, "identify_identity", None)
        if reader is None:
            return None
        evidence = reader()
        if evidence is None:
            return None
        evidence = normalize_identity(evidence)
        require(identity_key(evidence) is not None, "driver_contract", "驱动身份读回需要可比较的自报证据")
        return {"evidence": evidence, "at": now(), "endpoint": entry.spec.endpoint, "stale": False}

    @staticmethod
    def _compare_identity(entry, observation):
        expected = identity_key(entry.spec.identity)
        found = identity_key(observation["evidence"]) if observation else None
        if expected is not None and expected != found:
            return DeviceError("identity_mismatch" if found else "identity_unverified",
                               "端点身份与登记不符" if found else "未能确认登记的物理身份",
                               expected=entry.spec.identity, observed=observation)
        return None

    @staticmethod
    def _matched_status(entry, observation):
        if identity_key(entry.spec.identity) is not None:
            return "verified"
        return "observed" if observation else "unverified"

    def _reject_identity(self, entry, observation, error):
        try:
            entry.backend.disconnect()
        except Exception as exc:
            def mark_unknown(state):
                close_session(state)
                state.update(identity_status="mismatch" if observation else "unverified",
                             observed_identity={**observation, "stale": True} if observation else None,
                             activity="unknown", quarantined=True)
            self._change(entry.spec.id, "identity_rejected", mark_unknown)
            raise DeviceError("device_outcome_unknown", "身份未核验，且未能确认连接已关闭",
                              identity=error.payload()) from exc
        def rejected(state):
            close_session(state)
            state.update(identity_status="mismatch" if observation else "unverified",
                         observed_identity={**observation, "stale": True} if observation else None,
                         error=error.payload(), activity="unknown", contacted=False)
        self._change(entry.spec.id, "identity_rejected", rejected, evidence=observation)

    def _identify(self, device, *, actor, epoch):
        with self._entry(device) as entry:
            self._online(entry)
            self._free(entry)
            require(callable(getattr(entry.backend, "identify_identity", None)), "unsupported",
                    "驱动没有可比较的身份接口")
            with self._io(entry, mutates=False):
                observed = self._observe_identity(entry)
            error = self._compare_identity(entry, observed)
            if error:
                self._reject_identity(entry, observed, error)
                raise error
            self._change(device, "identity_observed", lambda s: s.update(
                observed_identity=observed, identity_status=self._matched_status(entry, observed),
                last_action=self._last_action("identify")), evidence=observed)
            return self.snapshot(device, actor=actor)

    def _read_status(self, device, *, actor, epoch):
        with self._entry(device) as entry:
            source = entry.spec.status_source
            read = self.driver_loader.status_source(source)
            require(read is not None, "unsupported", "未装配这个外部程序的状态来源")
            try:
                with self._io(entry, mutates=False):
                    observation = read(entry.spec)
                    require(observation in ("running", "stopped", "unknown"),
                            "driver_contract", "外部状态应为 running、stopped 或 unknown")
                    fact = {"source": source, "state": observation, "observed_at": now(), "stale": False}
                    self._change(device, "external_status_observed", lambda s: s.update(
                        external_status=fact, error=None, last_action=self._last_action("read_status")))
            except DeviceError:
                self._change(device, "external_status_failed", lambda s: s.update(
                    external_status={"source": source, "state": "failed", "observed_at": now(), "stale": False}))
                raise
            return self.snapshot(device, actor=actor)

    def _disconnect(self, device, *, actor, epoch):
        with self._entry(device) as entry:
            with self._guard:
                self._permit(actor, epoch)
                self._require_command(entry.spec)
                self._free(entry)
                if entry.state["connection"] == "disconnected":
                    return self.snapshot(device, actor=actor)
            with self._io(entry, actor=actor, epoch=epoch):
                if entry.backend:
                    entry.backend.disconnect()
                def disconnected(s):
                    close_session(s)
                    s.update(error=None, last_action=self._last_action("disconnect"))
                self._change(device, "disconnected", disconnected)
            return self.snapshot(device, actor=actor)

    def _online(self, entry):
        self._require_command(entry.spec)
        require(entry.state["connection"] == "connected", "not_connected", "设备未连接")

    def _read(self, device, parameters=None, *, actor, epoch):
        with self._entry(device) as entry:
            self._online(entry)
            names = parameters if parameters is not None else [k for k, p in entry.spec.parameters.items() if p.readable]
            require(isinstance(names, list) and all(isinstance(k, str) and k in entry.spec.parameters and entry.spec.parameters[k].readable for k in names),
                    "not_readable", "请求包含不可回读的参数")
            with self._io(entry, mutates=False):
                for name in names:
                    try:
                        observation = entry.backend.read(name)
                        require(isinstance(observation, Observation), "driver_contract", "驱动未返回 Observation")
                        entry.spec.parameters[name].validate(observation.value, name)
                        require(observation.quality != "sent", "driver_contract", "读回不能只有发送证据")
                        evidence = observation.to_dict()
                    except Exception as exc:
                        def read_failed(state):
                            field = state["values"].setdefault(name, {})
                            if field.get("observed"):
                                field["observed"]["stale"] = True
                            field["read_error"] = {"message": str(exc), "at": now()}
                        self._change(device, "observation_failed", read_failed, parameter=name)
                        raise

                    def read_observed(state):
                        field = state["values"].setdefault(name, {})
                        field["observed"] = evidence
                        field.pop("read_error", None)
                    self._change(device, "observed", read_observed, parameter=name)
                activity = self._activity(entry)
                def read_complete(state):
                    state.update(activity=activity, last_action=self._last_action("read"))
                    if (state["error"] or {}).get("code") == "read_failed":
                        state["error"] = None
                self._change(device, "read_complete", read_complete)
            return self.snapshot(device, actor=actor)

    def _configure(self, device, values, token, expected_revision, *, actor, epoch):
        with self._entry(device) as entry:
            with self._guard:
                self._permit(actor, epoch)
                self._online(entry)
                self._lease(entry, token, actor)
                self._revision(entry, expected_revision)
                require(not entry.state["quarantined"], "needs_reconciliation", "请先停止并核对设备")
                require(isinstance(values, dict) and bool(values), "invalid_arguments", "参数修改不能为空")
                for name, value in values.items():
                    require(name in entry.spec.parameters and entry.spec.parameters[name].writable, "not_writable", f"参数不可写：{name}")
                    entry.spec.parameters[name].validate(value, name)
                validator = getattr(entry.backend, "validate_configuration", None)
                if validator:
                    validator(clone(values))  # Pure cross-field validation, before any I/O.
                def requested(s):
                    for name, value in values.items():
                        s["values"].setdefault(name, {}).update(desired=value, desired_at=now())
                self._change(device, "configuration_requested", requested, parameters=list(values))
            completed = []
            try:
                with self._io(entry, actor=actor, epoch=epoch):
                    for name, value in values.items():
                        with self._guard:
                            self._permit(actor, epoch)
                        observation = entry.backend.write(name, value)
                        require(isinstance(observation, Observation), "driver_contract", "驱动未返回写入证据")
                        entry.spec.parameters[name].validate(observation.value, name)
                        evidence = observation.to_dict()
                        def written(s):
                            field = s["values"][name]
                            field.pop("read_error", None)
                            field["sent"] = {"value": value, "source": entry.spec.driver, "quality": "sent", "observed_at": now(), "stale": False}
                            if field.get("observed"):
                                field["observed"]["stale"] = True
                            if field.get("confirmed"):
                                field["confirmed"]["stale"] = True
                            if evidence["quality"] in ("confirmed", "measured"):
                                field["confirmed"] = evidence
                        self._change(device, "parameter_written", written, parameter=name)
                        completed.append(name)
                    activity = self._activity(entry)
                    self._change(device, "configuration_complete", lambda s: s.update(
                        activity=activity, error=None, last_action=self._last_action("configure")))
            except DeviceError as exc:
                exc.details["completed_parameters"] = completed
                exc.details["uncompleted_parameters"] = [k for k in values if k not in completed]
                raise
            return {"device": self.snapshot(device, actor=actor), "completed_parameters": completed}

    def _invoke(self, device, action, arguments, token=None, *, actor, epoch):
        with self._entry(device) as entry:
            require(action in entry.spec.actions, "unknown_action", "设备不支持这个动作")
            spec = entry.spec.actions[action]
            arguments = spec.validate(arguments)
            with self._guard:
                self._online(entry)
                if spec.mutates:
                    self._permit(actor, epoch)
                    self._lease(entry, token, actor)
                    require(not entry.state["quarantined"], "needs_reconciliation", "请先核对设备")
            with self._io(entry, mutates=spec.mutates, actor=actor if spec.mutates else None, epoch=epoch):
                result = clone(entry.backend.invoke(action, arguments))
                require(isinstance(result, dict), "driver_contract", "动作必须返回 JSON 对象")
                activity = self._activity(entry)
                def completed(state):
                    state.update(activity=activity, last_action=self._last_action(action))
                    if spec.mutates:
                        mark_stale(state)
                self._change(device, "action_completed", completed)
            return {"device": device, "action": action, "result": result}

    def _stop(self, device, token=None, *, actor, epoch):
        # Human stop remains available in AI/locked mode. It never transfers ownership.
        with self._entry(device) as entry:
            with self._guard:
                self._online(entry)
                if actor != "human":
                    self._permit(actor, epoch)
                    self._lease(entry, token, actor)
            with self._io(entry):
                result = clone(entry.backend.stop())
                require(result.get("stopped") is True and self._activity(entry) == "idle", "stop_unconfirmed", "驱动尚未确认输出停止")
                def stopped(s):
                    s.update(activity="idle", quarantined=False, error=None)
                    # Stop can alter several outputs. Old acknowledgments no longer describe them.
                    for value in s["values"].values():
                        for key in ("sent", "confirmed", "observed"):
                            if value.get(key):
                                value[key]["stale"] = True
                self._change(device, "stopped", stopped)
            return {"device": self.snapshot(device, actor=actor), "evidence": result}

    def close(self):
        """Drain accepted work, ask backends to stop, persist uncertainty on failure.

        Not a hardware emergency stop: a blocked driver must time out itself.
        """
        with self._guard:
            if self._closed:
                return
            if self._closing:
                while not self._closed:
                    self._drained.wait()
                return
            self._closing = True
            while self._active:
                self._drained.wait()
        failures = []
        for device, entry in list(self._entries.items()):
            with entry.lock:
                state = clone(entry.state)
                try:
                    if entry.backend and state["connection"] == "connected":
                        result = entry.backend.stop()
                        require(result.get("stopped") is True and self._activity(entry) == "idle", "stop_unconfirmed", "关闭时未确认停止")
                        entry.backend.disconnect()
                        state.update(quarantined=False, activity="idle", lease=None, error=None)
                    close_session(state)
                    state["busy"] = None
                except Exception as exc:
                    failures.append({"device": device, "error": str(exc)})
                    state.update(quarantined=True, activity="unknown", busy=None, error={"code": "shutdown_unknown", "message": str(exc)})
                mark_stale(state)
                state["revision"] += 1
                with self._guard:
                    try:
                        self._commit({device: state}, "shutdown_device", extra={"device": device})
                    except DeviceError as exc:
                        # Keep trying to stop the remaining devices even if the ledger failed.
                        failures.append({"device": device, "error": str(exc), "stage": "persist_shutdown"})
        with self._guard:
            try:
                self._store.close()
            finally:
                self._closed = True
                self._drained.notify_all()
        return {"failures": failures}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
