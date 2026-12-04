"""Device state authority, serialized I/O, durable operations and resource ownership."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import threading
import uuid

from .backend import DriverRegistry
from .model import DeviceError, DeviceSpec, Observation, clone, identifier, now, require
from .store import Store, encode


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

    def __init__(self, database, drivers: DriverRegistry | None = None):
        self.drivers = drivers or DriverRegistry()
        self._store = Store(database)
        self._guard = threading.RLock()
        self._drained = threading.Condition(self._guard)
        self._active = 0
        self._local = threading.local()
        self._entries = {}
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
            state.update(connection="disconnected", busy=None, quarantined=bool(uncertain),
                         activity="unknown" if uncertain or not old.get("contacted", True) else "idle", revision=old["revision"] + 1)
            for value in state["values"].values():
                for key in ("sent", "confirmed", "observed"):
                    if value.get(key):
                        value[key]["stale"] = True
            self._entries[spec.id] = Entry(spec, state)
            self._store.commit([(spec.to_dict(), state)], {"kind": "recovered", "device": spec.id,
                                                          "needs_reconciliation": bool(uncertain)})
        for request_id, fingerprint, receipt in self._store.pending():
            receipt.update(status="unknown", error={"code": "interrupted", "message": "服务曾在操作完成前中断；请核对设备，勿重放", "details": {}})
            self._store.commit([], {"kind": "operation_interrupted", "request_id": request_id},
                               operation=(request_id, fingerprint, receipt))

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
        try:
            self._store.commit(rows, event, remove=remove, operation=operation)
        except Exception as exc:
            self._fault = str(exc)
            raise DeviceError("storage_fault", "持久记录失败；操作结果需要核对", cause=str(exc)) from exc
        for key, state in states.items():
            self._entries[key].state = state

    def _change(self, device, kind, update, **extra):
        with self._guard:
            before = self._entries[device].state
            state = clone(before)
            update(state)
            state["revision"] += 1
            changed = {k: {"before": before.get(k), "after": v} for k, v in state.items()
                       if k not in ("lease", "busy") and before.get(k) != v}
            self._commit({device: state}, kind, extra={"device": device, "changes": changed, **extra})

    def _view(self, entry):
        state = clone(entry.state)
        if state["lease"]:
            state["lease"].pop("token", None)
        return {"spec": entry.spec.to_dict(), **state}

    def snapshot(self, device=None):
        with self._guard:
            require(not self._closed, "closed", "服务已关闭")
            if device:
                require(device in self._entries, "not_found", "设备不存在", device=device)
                return self._view(self._entries[device])
            return {"stream_id": self.stream_id, "cursor": self._store.cursor(), "mode": self.mode,
                    "control_epoch": self.control_epoch, "storage_fault": self._fault,
                    "drivers": self.drivers.names(),
                    "devices": [self._view(e) for e in self._entries.values()]}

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
                "invoke", "stop", "acquire", "release", "reclaim", "set_mode")}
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

    def _register(self, spec, *, actor, epoch):
        definition = DeviceSpec.from_dict(spec)
        with self._guard:
            self._permit(actor, epoch)
            require(definition.id not in self._entries, "already_exists", "设备 ID 已存在")
            require(definition.driver in self.drivers.names(), "driver_unavailable", "驱动尚未安装")
            backend = self.drivers.create(definition)  # Constructors validate; connection is explicit.
            self._check_address(definition)
            state = {"revision": 1, "connection": "disconnected", "activity": "unknown", "quarantined": False, "contacted": False,
                     "lease": None, "busy": None, "error": None, "values": {}, "last_action": None}
            self._store.commit([(definition.to_dict(), state)], {"kind": "registered", "device": definition.id,
                                "request_id": self._local.request_id})
            self._entries[definition.id] = Entry(definition, state, backend=backend)
            return self._view(self._entries[definition.id])

    def _check_address(self, spec):
        for entry in self._entries.values():
            require(entry.spec.id == spec.id or not spec.address or entry.spec.address != spec.address,
                    "address_in_use", "连接地址已被另一设备登记", device=entry.spec.id)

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

    def _update(self, device, changes, expected_revision, *, actor, epoch):
        with self._entry(device) as entry, self._guard:
            self._permit(actor, epoch)
            self._revision(entry, expected_revision)
            self._free(entry)
            require(entry.state["connection"] == "disconnected", "connected", "请先断开设备再修改连接配置")
            require(isinstance(changes, dict) and set(changes) <= {"label", "address", "settings"},
                    "invalid_arguments", "仅可修改名称、地址和驱动配置；能力由驱动定义")
            spec = DeviceSpec.from_dict({**entry.spec.to_dict(), **changes})
            backend = self.drivers.create(spec)
            self._check_address(spec)
            state = {**entry.state, "revision": entry.state["revision"] + 1}
            self._store.commit([(spec.to_dict(), state)], {"kind": "definition_updated", "device": device,
                                "request_id": self._local.request_id})
            entry.spec, entry.state, entry.backend = spec, state, backend
            return self._view(entry)

    def _free(self, entry):
        require(not entry.state["busy"], "busy", "设备正在执行操作")
        require(entry.state["lease"] is None, "leased", "设备仍被占用")
        require(not entry.state["quarantined"] and (entry.state["activity"] == "idle" or not entry.state.get("contacted", True)),
                "needs_reconciliation", "输出未确认停止")

    @contextmanager
    def _resource_locks(self, devices):
        """Nonblocking under guard: never invert the device-lock/guard lock order."""
        acquired = []
        try:
            for device in sorted(devices):
                require(device in self._entries, "not_found", "设备不存在", device=device)
                lock = self._entries[device].lock
                require(lock.acquire(blocking=False), "busy", "设备正在执行操作", device=device)
                acquired.append(lock)
            yield
        finally:
            for lock in reversed(acquired):
                lock.release()

    def _remove(self, device, expected_revision, *, actor, epoch):
        with self._entry(device) as entry, self._guard:
            self._permit(actor, epoch)
            self._revision(entry, expected_revision)
            self._free(entry)
            require(entry.state["connection"] == "disconnected", "connected", "请先断开设备")
            self._commit({}, "removed", extra={"device": device}, remove=[device])
            del self._entries[device]
            return {"removed": device}

    def _lease(self, entry, token, actor):
        lease = entry.state["lease"]
        require(lease is not None and lease["token"] == token and lease["actor"] == actor,
                "lease_required", "需要本调用通道持有的有效占用令牌")

    def _acquire(self, devices, owner, *, actor, epoch):
        require(isinstance(devices, list) and devices and len(set(devices)) == len(devices), "invalid_arguments", "设备列表不能为空或重复")
        require(isinstance(owner, str) and 0 < len(owner) <= 120, "invalid_arguments", "需要占用者名称或 run_id")
        with self._guard, self._resource_locks(devices):
            self._permit(actor, epoch)
            for device in devices:
                require(device in self._entries, "not_found", "设备不存在", device=device)
                entry = self._entries[device]
                self._free(entry)
                require(entry.state["connection"] == "connected", "not_connected", "请先连接设备", device=device)
            token = uuid.uuid4().hex
            states = {}
            for device in devices:
                states[device] = {**self._entries[device].state, "revision": self._entries[device].state["revision"] + 1,
                                  "lease": {"token": token, "actor": actor, "owner": owner, "acquired_at": now()}}
            self._commit(states, "acquired", extra={"devices": devices, "owner": owner, "actor": actor})
            return {"token": token, "devices": devices, "owner": owner}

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
                    for value in s["values"].values():
                        for key in ("sent", "confirmed", "observed"):
                            if value.get(key):
                                value[key]["stale"] = True
            self._change(device, "io_failed", fail)
            raise error from exc
        finally:
            self._change(device, "io_finished", lambda s: s.update(busy=None))

    def _connect(self, device, *, actor, epoch):
        with self._entry(device) as entry:
            with self._guard:
                self._permit(actor, epoch)
                require(entry.state["connection"] == "disconnected", "connected", "设备已连接；重连前先停止并断开")
                # Recovery can reconnect a quarantined lease, but must not restore outputs.
                self._change(device, "connecting", lambda s: s.update(connection="connecting", contacted=True))
            try:
                with self._io(entry, actor=actor, epoch=epoch):
                    if entry.backend is None:
                        entry.backend = self.drivers.create(entry.spec)
                    entry.backend.connect()
                    activity = self._activity(entry)
                    self._change(device, "connected", lambda s: s.update(connection="connected", activity=activity,
                                 quarantined=s["quarantined"] or activity == "unknown", error=None))
            except DeviceError:
                self._change(device, "connection_failed", lambda s: s.update(connection="disconnected"))
                raise
            return self.snapshot(device)

    def _disconnect(self, device, *, actor, epoch):
        with self._entry(device) as entry:
            with self._guard:
                self._permit(actor, epoch)
                self._free(entry)
                if entry.state["connection"] == "disconnected":
                    return self.snapshot(device)
            with self._io(entry, actor=actor, epoch=epoch):
                if entry.backend:
                    entry.backend.disconnect()
                def disconnected(s):
                    s.update(connection="disconnected")
                    for value in s["values"].values():
                        for key in ("sent", "confirmed", "observed"):
                            if value.get(key):
                                value[key]["stale"] = True
                self._change(device, "disconnected", disconnected)
            return self.snapshot(device)

    def _online(self, entry):
        require(entry.state["connection"] == "connected", "not_connected", "设备未连接")

    def _read(self, device, parameters=None, *, actor, epoch):
        with self._entry(device) as entry:
            self._online(entry)
            names = parameters if parameters is not None else [k for k, p in entry.spec.parameters.items() if p.readable]
            require(isinstance(names, list) and all(isinstance(k, str) and k in entry.spec.parameters and entry.spec.parameters[k].readable for k in names),
                    "not_readable", "请求包含不可回读的参数")
            with self._io(entry, mutates=False):
                for name in names:
                    observation = entry.backend.read(name)
                    require(isinstance(observation, Observation), "driver_contract", "驱动未返回 Observation")
                    entry.spec.parameters[name].validate(observation.value, name)
                    require(observation.quality != "sent", "driver_contract", "读回不能只有发送证据")
                    evidence = observation.to_dict()
                    self._change(device, "observed", lambda s, n=name, e=evidence: s["values"].setdefault(n, {}).update(observed=e), parameter=name)
                activity = self._activity(entry)
                self._change(device, "read_complete", lambda s: s.update(activity=activity))
            return self.snapshot(device)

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
                    self._change(device, "configuration_complete", lambda s: s.update(activity=activity, error=None))
            except DeviceError as exc:
                exc.details["completed_parameters"] = completed
                exc.details["uncompleted_parameters"] = [k for k in values if k not in completed]
                raise
            return {"device": self.snapshot(device), "completed_parameters": completed}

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
                self._change(device, "action_completed", lambda s: s.update(activity=activity, last_action={"action": action, "at": now(), "request_id": self._local.request_id}))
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
            return {"device": self.snapshot(device), "evidence": result}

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
                    state.update(connection="disconnected", busy=None)
                except Exception as exc:
                    failures.append({"device": device, "error": str(exc)})
                    state.update(quarantined=True, activity="unknown", busy=None, error={"code": "shutdown_unknown", "message": str(exc)})
                for value in state["values"].values():
                    for key in ("sent", "confirmed", "observed"):
                        if value.get(key):
                            value[key]["stale"] = True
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
