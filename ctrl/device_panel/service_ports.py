"""Qt projections of one device service. The panel owns only view and draft state."""
from copy import deepcopy
from pathlib import Path
import uuid

from PyQt5 import QtCore

from ctrl.device_manager.catalog import CARD_VERSION, REGISTRY_VERSION, parameter_evidence
from ctrl.device_manager.qt_tasks import Task, text_value
from ctrl.device_manager.model import DeviceError, Parameter


class ServiceRegistry(QtCore.QObject):
    changed = QtCore.pyqtSignal()

    def __init__(self, ports):
        super().__init__(ports)
        self.ports = ports
        self.data = {"categories": [], "devices": [], "registry_revision": 0}

    @property
    def path(self):
        path = self.ports.snapshot.get("registry_file", {}).get("path")
        return Path(path) if path else None

    def device(self, uid):
        return next(device for device in self.data["devices"] if device["id"] == uid)

    def commit(self, candidate):
        definitions = []
        for device in candidate["devices"]:
            definition = deepcopy(self.ports.records[device["id"]]["spec"])
            definition.pop("address", None)
            definition.update(label=device["name"], category=device["category"])
            if isinstance(device.get("settings"), dict):
                definition["settings"] = deepcopy(device["settings"])
            if device.get("kind"):
                definition["kind"] = device["kind"]
            definitions.append(definition)
        draft = {"version": REGISTRY_VERSION, "registry_revision": candidate["registry_revision"],
                 "categories": list(candidate["categories"]), "devices": definitions}
        self.ports.command("registry_apply", {"document": draft, "reason": "从设备管理页编辑登记"})

    def apply_spec(self, uid, spec):
        """Submit the edited registration; the service validates it."""
        definitions = []
        for key, record in self.ports.records.items():
            definition = deepcopy(record["spec"])
            definition.pop("address", None)
            if key == uid:
                patch = deepcopy(spec)
                patch.pop("address", None)
                definition.update(patch)
            definitions.append(definition)
        document = {"version": REGISTRY_VERSION,
                    "registry_revision": self.data["registry_revision"],
                    "categories": list(self.data["categories"]), "devices": definitions}
        self.ports.command("registry_apply",
                           {"document": document, "reason": "从设备管理页编辑登记"})

    def edit(self, uid, name, category, before=None, move=False, fields=None):
        data = deepcopy(self.data)
        device = next(device for device in data["devices"] if device["id"] == uid)
        device.update(name=name.strip(), category=category)
        for key, value in (fields or {}).items():
            if key == "kind" and value:
                device["kind"] = value
            elif key == "block":
                settings = dict(device.get("settings") or {})
                if value:
                    settings["block"] = value
                else:
                    settings.pop("block", None)
                device["settings"] = settings
        if move and before != uid:
            data["devices"].remove(device)
            index = next((i for i, item in enumerate(data["devices"]) if item["id"] == before),
                         len(data["devices"]))
            data["devices"].insert(index, device)
        self.commit(data)

    def reload(self):
        self.ports.refresh()


class ServicePorts(QtCore.QObject):
    changed = QtCore.pyqtSignal(str)
    snapshotChanged = QtCore.pyqtSignal(object)
    connectionLost = QtCore.pyqtSignal(str)
    messageRaised = QtCore.pyqtSignal(str)

    def __init__(self, client, parent=None, *, initial=None):
        super().__init__(parent)
        self.client = client
        self.registry = ServiceRegistry(self)
        self.snapshot, self.records = {}, {}
        self.values, self.drafts, self.pending, self.connection_jobs = {}, {}, {}, {}
        self.connections, self.connection_errors, self.commands = {}, {}, {}
        self._draft_bases, self._errors, self._tokens = {}, {}, {}
        self._jobs = {}
        self._offline = False
        self._refreshing = False
        self._closing = False
        self._pool = QtCore.QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._timer = QtCore.QTimer(self, interval=550)
        self._timer.timeout.connect(self.refresh)
        if initial is not None:
            self._accept(initial)
        self._timer.start()
        self.refresh()

    @property
    def is_simulation(self):
        return all(record["card"]["identity"]["simulated"] for record in self.records.values())

    @property
    def actions_locked(self):
        return self._offline or self.snapshot.get("mode") not in {"human", "shared"} or bool(self.snapshot.get("storage_fault"))

    @property
    def service_online(self):
        return bool(self.snapshot) and not self._offline

    @property
    def offline(self):
        return {uid for uid, connection in self.connections.items() if connection != "connected" or self._offline}

    def async_call(self, fn, callback):
        if self._closing:
            return
        job_id = uuid.uuid4().hex
        task = Task(job_id, fn)
        task.signals.done.connect(self._done)
        self._jobs[job_id] = (task, callback)
        self._pool.start(task)

    @QtCore.pyqtSlot(str, object, object)
    def _done(self, job_id, value, error):
        job = self._jobs.pop(job_id, None)
        if job and not self._closing:
            job[1](value, error)

    def refresh(self):
        if self._refreshing or self._closing:
            return
        self._refreshing = True
        known = self.snapshot
        use_delta = bool(known) and not self._offline

        def fetch():
            if not use_delta:
                return self.client.snapshot()
            result = self.client.call("sync", after=known["cursor"], stream_id=known["stream_id"],
                                      registry_revision=known["registry_revision"])
            if "snapshot" in result:
                return result["snapshot"]
            updates = {record["spec"]["id"]: record for record in result["devices"]}
            return {**known, **result, "devices": [updates.get(record["spec"]["id"], record)
                                                  for record in known["devices"]]}

        def finished(value, error):
            self._refreshing = False
            if error:
                if not self._offline:
                    self._offline = True
                    for uid in self.records:
                        self.changed.emit(uid)
                    self.connectionLost.emit(str(error))
                    self.messageRaised.emit("设备服务失联，读回已过期")
                return
            self._accept(value)
        self.async_call(fetch, finished)

    def _accept(self, snapshot):
        if snapshot.get("schema_version") != CARD_VERSION:
            self._offline = True
            for uid in self.records:
                self.changed.emit(uid)
            self.connectionLost.emit("设备快照版本不受支持")
            self.messageRaised.emit("设备快照版本不受支持")
            return
        previous, self.snapshot = self.snapshot, snapshot
        was_offline, self._offline = self._offline, False
        stream_changed = previous.get("stream_id") != snapshot["stream_id"]
        registry_changed = stream_changed or previous.get("registry_revision") != snapshot["registry_revision"]
        before = self.records
        self.records = {record["card"]["identity"]["id"]: record for record in snapshot["devices"]}
        if stream_changed:
            self._tokens.clear()
        removed = before.keys() - self.records.keys()
        for uid in removed:
            for mapping in (self.values, self.drafts, self.pending, self.connection_jobs, self.connections,
                            self.connection_errors, self.commands, self._errors, self._tokens):
                mapping.pop(uid, None)
        if removed:
            self._draft_bases = {key: sig for key, sig in self._draft_bases.items() if key[0] not in removed}
        if registry_changed:
            self.registry.data = {"registry_revision": snapshot["registry_revision"],
                                  "categories": snapshot["categories"], "devices": self._device_rows()}
        for uid, record in self.records.items():
            self._project(uid, record["card"])
        if registry_changed:
            self.registry.changed.emit()
        global_state_changed = (was_offline or previous.get("mode") != snapshot["mode"]
                                or previous.get("storage_fault") != snapshot["storage_fault"])
        for uid in self.records:
            if global_state_changed or before.get(uid) != self.records[uid]:
                self.changed.emit(uid)
        if global_state_changed or registry_changed or before != self.records:
            self.snapshotChanged.emit(snapshot)

    def _device_rows(self):
        result = []
        for record in self.records.values():
            card = record["card"]
            identity = card["identity"]
            params = [{"key": key, **value} for key, value in card["description"]["parameters"].items()
                      if value["kind"] != "samples"]
            spec = record["spec"]
            result.append({"id": identity["id"], "name": identity["label"], "category": identity["category"],
                           "driver": identity["driver_path"] or identity["driver"] or "—",
                           "address": identity["address_label"], "kind": identity["kind"],
                           "parameters": params, "settings": deepcopy(spec.get("settings") or {}),
                           "channels": deepcopy(spec.get("channels") or {}),
                           "summary": (spec.get("settings") or {}).get("summary", "")})
        return result

    def _project(self, uid, card):
        state = card["state"]
        params = card["description"]["parameters"]
        values = {}
        for key, parameter in params.items():
            slots = state["values"].get(key, {})
            _, evidence = parameter_evidence(slots)
            values[key] = evidence["value"] if evidence else parameter["initial"]
        self.values[uid] = values
        self.drafts[uid] = {key: value for key, value in self.drafts.get(uid, {}).items() if key in params}
        self.connections[uid] = ("failed" if state["connection"] == "disconnected" and state["error"]
                                 else state["connection"])
        self.connection_errors[uid] = (state["error"] or {}).get("message", "")
        action = state.get("last_action")
        self.commands[uid] = f"{action['action']} · {action['request_id']}" if action else "—"

    def status(self, uid):
        card = self.records[uid]["card"]
        state = card["state"]
        if self._offline:
            return "offline", "服务失联 · 显示上次收到的数据"
        if uid in self.pending or uid in self.connection_jobs:
            return "pending", "操作进行中"
        if uid in self._errors:
            return "error", self._errors[uid]
        if state["error"]:
            return "error", state["error"]["message"]
        if self.drafts[uid]:
            return "draft", f"{len(self.drafts[uid])} 项待提交"
        if state["availability"] == "no_command":
            return "normal", "无命令通道"
        if uid in self.offline:
            return "offline", card["identity"]["address_label"] if state["availability"] == "unconfigured" else "设备离线"
        return "normal", "已连接"

    def field_status(self, uid, key):
        if uid in self.offline:
            return self.status(uid) if self._offline else ("offline", "设备未连接")
        if key in self.pending.get(uid, {}):
            return "pending", "提交中"
        if key in self.drafts[uid]:
            if self._draft_bases[uid, key] != self._baseline(uid, key):
                return "error", "设备事实已变化。重新核对并编辑后提交"
            return ("error", self._errors[uid]) if uid in self._errors else ("draft", "尚未提交")
        state = self.records[uid]["card"]["state"]
        slots = state["values"].get(key, {})
        if state["availability"] in {"needs_reconciliation", "identity_mismatch"}:
            return "error", "设备需要核对"
        if slots.get("read_error"):
            return "error", f"读回失败 · {slots['read_error']['message']}"
        kind, evidence = parameter_evidence(slots)
        if not evidence:
            return "normal", "声明的初始值 · 尚无设备证据"
        source = f"{evidence['source']} · {evidence['observed_at']}"
        if evidence["stale"]:
            return "offline", f"证据已过期 · {source}"
        sent = slots.get("sent")
        if kind in {"observed", "confirmed"} and sent and not sent["stale"]:
            if evidence["value"] != sent["value"]:
                return "error", f"设备返回值与已发送的值不一致 · {source}"
            if kind == "observed":
                return "confirmed", f"读回一致 · {source}"
        label = {"observed": "观测值", "confirmed": "设备确认 · 等待读回", "sent": "已发送 · 等待读回"}[kind]
        return "normal", f"{label} · {source}"

    def field_writable(self, uid, key):
        card = self.records[uid]["card"]
        held = self.records[uid].get("lease")
        return (not self.actions_locked and card["description"]["parameters"][key]["writable"]
                and card["commands"].get("configure", {}).get("available", False)
                and (not held or uid in self._tokens))

    def is_independent(self, uid):
        return self.records[uid]["card"]["identity"]["endpoint"]["transport"] == "none"

    def _baseline(self, uid, key):
        state = self.records[uid]["card"]["state"]
        return state["session_id"], state["values"].get(key, {})

    def stage(self, uid, key, text):
        self.drafts[uid][key] = text
        self._draft_bases[uid, key] = self._baseline(uid, key)
        self._errors.pop(uid, None)
        self.changed.emit(uid)

    def _execute(self, name, arguments):
        receipt = self.client.execute(name, arguments)
        if receipt["status"] != "completed":
            error = receipt.get("error") or {}
            raise DeviceError(error.get("code", receipt["status"]),
                              f"{error.get('message', '操作结果待查询')}（{receipt['request_id']}）")
        return receipt["result"]

    def command(self, name, arguments, callback=None):
        def finished(result, error):
            if error:
                self.messageRaised.emit(str(error))
            else:
                file = result.get("registry_file") or {}
                self.messageRaised.emit(file.get("message") or "操作已完成")
            if callback:
                callback(result, error)
            self.refresh()
        self.async_call(lambda: self._execute(name, arguments), finished)

    def connection_action(self, uid, action):
        if self.actions_locked or uid in self.connection_jobs or uid in self.pending:
            raise ValueError("设备操作已锁定或有操作在途")
        name = "disconnect" if action == "disconnect" else "connect"
        if not self.records[uid]["card"]["commands"].get(name, {}).get("available"):
            raise ValueError("当前连接操作不可用，请检查端点、占用或设备状态")
        self.connection_jobs[uid] = name
        self._errors.pop(uid, None)
        self.changed.emit(uid)

        def finished(_, error):
            self.connection_jobs.pop(uid, None)
            if error:
                self._errors[uid] = str(error)
            if uid in self.records:
                self.changed.emit(uid)
        self.command(name, {"device": uid}, finished)

    def _parse(self, uid, key, raw):
        metadata = dict(self.records[uid]["card"]["description"]["parameters"][key])
        metadata.pop("initial")
        parameter = Parameter(**metadata)
        if parameter.kind == "boolean":
            words = {"true": True, "false": False, "1": True, "0": False}
            if raw.strip().lower() not in words:
                raise ValueError("布尔参数请输入 true/false 或 1/0")
            value = words[raw.strip().lower()]
        else:
            value = {"number": float, "integer": int, "string": str}[parameter.kind](raw)
        return parameter.validate(value, key)

    def submit(self, uid, key=None):
        if uid in self.pending or uid in self.connection_jobs:
            return
        drafts = {k: value for k, value in self.drafts[uid].items() if key is None or k == key}
        if not drafts:
            return
        try:
            values = {}
            for name, raw in drafts.items():
                if not self.field_writable(uid, name):
                    raise ValueError("当前设备参数不可写")
                if self._draft_bases[uid, name] != self._baseline(uid, name):
                    raise ValueError("设备状态已变化，请核对当前值后重新编辑")
                values[name] = self._parse(uid, name, raw)
        except (DeviceError, ValueError) as exc:
            self._errors[uid] = str(exc)
            self.changed.emit(uid)
            return
        revision = self.records[uid]["revision"]
        token = self._tokens.get(uid)
        self.pending[uid] = values
        self._errors.pop(uid, None)
        self.changed.emit(uid)

        def write():
            lease, expected = token, revision
            retained, applied, error = lease, False, None
            try:
                if lease is None:
                    acquired = self._execute("acquire", {"devices": [uid], "owner": "设备管理页",
                                                         "expected_revisions": {uid: revision}})
                    lease, expected = acquired["token"], acquired["revisions"][uid]
                retained = lease
                self._execute("configure", {"device": uid, "values": values, "token": lease,
                                            "expected_revision": expected})
                applied = True
                readable = [name for name in values if readable_parameters[name]]
                if readable:
                    self._execute("read", {"device": uid, "parameters": readable})
            except (DeviceError, OSError) as exc:
                error = str(exc)
            if lease is not None:
                try:
                    self._execute("release", {"devices": [uid], "token": lease})
                    retained = None
                except (DeviceError, OSError) as exc:
                    error = (error + "\n" if error else "") + f"占用待处理：{exc}"
            return applied, retained, error

        readable_parameters = {name: self.records[uid]["card"]["description"]["parameters"][name]["readable"]
                               for name in values}

        def finished(result, error):
            self.pending.pop(uid, None)
            if uid not in self.records:
                return
            if error:
                self._errors[uid] = str(error)
            else:
                applied, lease, note = result
                if lease:
                    self._tokens[uid] = lease
                else:
                    self._tokens.pop(uid, None)
                if applied:
                    for name, raw in drafts.items():
                        if self.drafts[uid].get(name) == raw:
                            self.drafts[uid].pop(name)
                            self._draft_bases.pop((uid, name), None)
                if note:
                    self._errors[uid] = note
            self.changed.emit(uid)
            self.refresh()
        self.async_call(write, finished)

    def shutdown(self):
        self._closing = True
        self._timer.stop()
        # In-flight RPCs finish with their original request ID. The service
        # lifetime is independent of this view.
        self._pool.waitForDone()

    def display_value(self, uid, key):
        return text_value(self.values[uid][key])
