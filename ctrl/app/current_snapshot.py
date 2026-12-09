"""The one editable plan: a long-lived current snapshot.

Editing changes the plan in place. Enter compiles one device; Run compiles dirty
devices and then uses the plan as the execution input. A successful run copies
the plan to the backup directory. The editable object is the snapshot.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PyQt5 import QtCore



class CurrentSnapshot(QtCore.QObject):
    statusChanged = QtCore.pyqtSignal(str, str, str, str)  # uid, key, state, text
    lockedChanged = QtCore.pyqtSignal(bool)

    schema_version = 1

    def __init__(self, directory, initial_path=None, initial_snapshot=None, parent=None):
        super().__init__(parent)
        self.path = Path(directory) / "current_snapshot.json"
        self.devices = {}
        self.compile = {}
        self.invalid = {}
        self.editing = set()
        self.running = False
        self.run_error = ""
        self.interrupted = False
        self.load_error = ""
        self.stop = {"intent": "sink", "on_abort": "sink"}
        self.environment = {"core": "2", "modules": {}, "machine": "controller"}
        self.expect = {"artifacts": [], "terminal_state": "completed"}
        self.plan = {}
        self._seed_path = Path(initial_snapshot) if initial_snapshot else None
        self._initial_path = Path(initial_path) if initial_path else None
        self.seed_devices = {}
        if self._seed_path and self._seed_path.exists():
            try:
                document = json.loads(self._seed_path.read_text(encoding="utf-8-sig"))
                self.seed_devices = self._seed_document(document)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.load_error = str(exc)
        if self.path.exists():
            self._load_current(self.path)
        elif self._seed_path and self._seed_path.exists():
            self._seed_file(self._seed_path)
        elif initial_path and Path(initial_path).exists():
            self._seed_file(Path(initial_path), snapshot=False)
    # ---------- loading ----------

    def _seed_file(self, path, snapshot=True):
        document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if snapshot:
            self.devices = self._seed_document(document, timing=False)
            self._read_meta(document)
            sid = document.get("snapshot", document).get("snapshot_id")
            for uid in self.devices:
                self.compile[uid] = {"state": "compiled", "hash": sid,
                                     "baseline": deepcopy(self.devices[uid]), "errors": {}}
        else:
            self.devices = deepcopy(document.get("devices", {}))
            for uid in self.devices:
                self.compile[uid] = {"state": "dirty", "hash": None,
                                     "baseline": {}, "errors": {}}
            for key in ("stop", "environment", "expect", "plan"):
                if key in document:
                    setattr(self, key, deepcopy(document[key]))
        self._fill_timing_from_initial()
        self.save()

    def _fill_timing_from_initial(self):
        if not self._initial_path or not self._initial_path.exists():
            return
        try:
            data = json.loads(self._initial_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, TypeError) as exc:
            self.load_error = self.load_error or str(exc)
            return
        changed = False
        for uid, row in (data.get("devices") or {}).items():
            timing = row.get("timing") if isinstance(row, dict) else None
            if not isinstance(timing, dict) or uid not in self.devices:
                continue
            if "timing" in self.devices[uid]:
                continue
            self.devices[uid]["timing"] = deepcopy(timing)
            self.compile[uid] = {"state": "dirty", "hash": None,
                                 "baseline": {}, "errors": {}}
            changed = True
        if changed:
            self.save()

    def _load_current(self, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(data.get("devices"), dict):
                raise ValueError("当前快照缺少 devices")
            if data.get("schema_version") != self.schema_version:
                raise ValueError("当前快照 schema_version 不匹配")
            self.devices = data["devices"]
            compile = data.get("compile")
            if isinstance(compile, dict):
                self.compile = {uid: deepcopy(value) for uid, value in compile.items()
                                if isinstance(value, dict)}
            else:
                self.compile = {}
            for uid in self.devices:
                self.compile.setdefault(uid, {"state": "dirty", "hash": None,
                                              "baseline": {}, "errors": {}})
            self._read_meta(data)
            self.running = bool(data.get("running", False))
            if self.running:
                self.running = False
                self.interrupted = True
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.load_error = str(exc)

    def _read_meta(self, document):
        snapshot = document.get("snapshot", document)
        for key in ("stop", "environment", "expect"):
            if key in snapshot:
                value = deepcopy(snapshot[key])
                if key == "expect" and isinstance(value, dict):
                    value.pop("points", None)
                    value.pop("repetitions", None)
                setattr(self, key, value)
        plan = snapshot.get("plan")
        if isinstance(plan, dict):
            self.plan = deepcopy(plan)

    @staticmethod
    def _seed_document(document, timing=True):
        snapshot = document.get("snapshot", document)
        devices, objects = snapshot["devices"], snapshot.get("objects", {})
        if not isinstance(devices, dict) or not isinstance(objects, dict):
            raise ValueError("快照不是按设备组织的批次快照")
        seeded = {}
        for uid, row in devices.items():
            if row.get("mode") == "observe":
                seeded[uid] = {"mode": "observe"}
                continue
            parameters = {}
            for key, entry in (row.get("parameters") or {}).items():
                if not isinstance(entry, dict):
                    continue
                if entry.get("kind") == "view":
                    parameters[key] = {"target": entry["target"]}
                elif entry.get("kind") == "waveform":
                    target = entry.get("target") or {}
                    definition = target.get("definition")
                    if isinstance(definition, str):
                        definition = objects.get(definition, {}).get("data")
                    if isinstance(definition, dict):
                        task = definition.get("task")
                        if isinstance(task, dict) and "source" not in task:
                            source = objects.get(task.get("source_sha256"), {}).get("data")
                            if isinstance(source, str):
                                definition["task"] = {**task, "source": source}
                        definition = {key: value for key, value in definition.items()
                                      if key != "resolved"}
                        item = {"definition": definition}
                        if "unit" in target:
                            item["unit"] = target["unit"]
                        parameters[key] = {"target": item}
                elif "target" in entry:
                    item = {"target": entry["target"]}
                    if "unit" in entry:
                        item["unit"] = entry["unit"]
                    parameters[key] = item
            config = {}
            if parameters:
                config["parameters"] = parameters
            if timing and "timing" in row:
                timing_config = deepcopy(row["timing"])
                timing_config.pop("start", None)
                for channel in timing_config.get("channels") or []:
                    if not isinstance(channel, dict):
                        continue
                    channel.pop("binding_delay_ns", None)
                    if not channel.get("edges"):
                        channel.pop("edges", None)
                config["timing"] = timing_config
            seeded[uid] = config
        return seeded

    # ---------- editing ----------

    @staticmethod
    def _device_id(device):
        return device if isinstance(device, str) else device["id"]

    def device_id(self, device):
        return self._device_id(device)

    def _mark_dirty(self, uid):
        entry = self.compile.setdefault(uid, {"hash": None, "baseline": {}, "errors": {}})
        if entry.get("state") != "compiling":
            entry["state"] = "dirty"
        entry["errors"] = {}
        self.invalid.pop(uid, None)
        self._notify(uid)

    def parameter(self, uid, key, value):
        parameters = self.devices.setdefault(uid, {}).setdefault("parameters", {})
        old = parameters.get(key)
        if isinstance(old, dict) and old.get("target") == value:
            self.editing.discard((uid, key))
            self._notify(uid, key)
            return
        parameters[key] = {"target": value}
        self.editing.discard((uid, key))
        self._mark_dirty(uid)

    def timing(self, uid, configuration):
        self.devices.setdefault(uid, {})["timing"] = configuration
        self._mark_dirty(uid)

    def waveform(self, uid, configuration, definition=None):
        parameters = self.devices.setdefault(uid, {}).setdefault("parameters", {})
        declared = (definition or {}).get("parameters") or {}
        mapping = ((definition or {}).get("settings") or {}).get("waveform_parameters") or {}
        for cid, value in configuration.items():
            target = value.get("target", value) if isinstance(value, dict) else value
            if not isinstance(target, dict) or "definition" not in target:
                continue
            definition = target["definition"]
            if isinstance(definition, dict):
                definition = {key: value for key, value in definition.items() if key != "resolved"}
            item = {"definition": definition}
            if "unit" in target:
                item["unit"] = target["unit"]
            parameters[cid] = {"target": item}
            for key, field in mapping.items():
                if key not in declared or field != "sample_rate_hz" or not target.get("sample_rate_hz"):
                    continue
                mhz = float(target["sample_rate_hz"]) / 1_000_000  # 登记单位是 MSa/s
                parameters[key] = {"target": str(int(mhz)) if mhz.is_integer() else str(mhz)}
        self._mark_dirty(uid)

    def update_task_parameters(self, uid, parameters):
        changed = False
        for key, entry in (self.devices.get(uid, {}).get("parameters") or {}).items():
            target = entry.get("target") if isinstance(entry, dict) else None
            definition = target.get("definition") if isinstance(target, dict) else None
            if not isinstance(definition, dict) or not isinstance(definition.get("parameters"), dict):
                continue
            definition["parameters"] = deepcopy(parameters)
            definition.pop("resolved", None)
            changed = True
        if changed:
            for item in list(self.editing):
                if item[0] == uid:
                    self.editing.discard(item)
            self._mark_dirty(uid)
        return changed

    def begin_edit(self, uid, key):
        self.editing.add((uid, key))
        entry = self.compile.setdefault(uid, {"baseline": {}, "hash": None, "errors": {}})
        if entry.get("state") != "compiling":
            entry["state"] = "dirty"
        entry["errors"] = {}
        self.invalid.pop(uid, None)
        self._notify(uid, key)

    def end_edit(self, uid, key):
        self.editing.discard((uid, key))
        entry = self.compile.get(uid, {})
        if entry.get("state") in ("compiling", "failed", "run_failed"):
            self._notify(uid, key)
            return
        baseline = entry.get("baseline")
        if isinstance(baseline, dict) and baseline and self.devices.get(uid, {}) == baseline:
            entry["state"] = "compiled"
        self._notify(uid, key)

    def end_edit_all(self, uid):
        for item_uid, item_key in list(self.editing):
            if item_uid == uid:
                self.editing.discard((item_uid, item_key))
        self._notify(uid)

    # ---------- compile state ----------

    def mark_all_compiled(self, spec, snapshot_id):
        for uid, config in (spec.get("devices") or {}).items():
            self.compile[uid] = {"state": "compiled", "hash": snapshot_id,
                                 "baseline": deepcopy(config), "errors": {}}
        self.running = False
        self.run_error = ""
        self._notify()
        self.save()

    def mark_run_failed(self, message):
        self.running = False
        self.run_error = str(message)
        self._notify()
        self.save()

    def set_running(self, value):
        self.running = bool(value)
        if not value:
            self.run_error = ""
        self.lockedChanged.emit(self.running)
        self._notify()
        self.save()

    # ---------- derived views ----------

    def _value(self, uid, key):
        parameters = self.devices.get(uid, {}).get("parameters", {})
        if "~" in key:
            channel, name = key.split("~", 1)
            entry = parameters.get(channel)
            target = entry.get("target") if isinstance(entry, dict) else None
            definition = target.get("definition") if isinstance(target, dict) else None
            if isinstance(definition, dict):
                return (definition.get("parameters") or {}).get(name, self._MISSING)
            return self._MISSING
        entry = parameters.get(key)
        if isinstance(entry, dict) and "target" in entry:
            return entry["target"]
        return self._MISSING

    _MISSING = object()

    def _keys(self, uid):
        for key, entry in (self.devices.get(uid, {}).get("parameters") or {}).items():
            yield key
            target = entry.get("target") if isinstance(entry, dict) else None
            definition = target.get("definition") if isinstance(target, dict) else None
            if isinstance(definition, dict):
                for name in (definition.get("parameters") or {}):
                    yield f"{key}~{name}"

    def status(self, uid, key):
        entry = self.compile.get(uid, {})
        base_key = key.split("~", 1)[0]
        error = (entry.get("errors", {}).get(key)
                 or entry.get("errors", {}).get(base_key)
                 or self.invalid.get(uid, {}).get(key)
                 or self.invalid.get(uid, {}).get(base_key))
        if error:
            return "failed", error
        state = entry.get("state")
        if state == "compiling":
            return "pending", "编译中"
        if self.run_error and state in ("compiled", "run_failed"):
            return "failed", self.run_error
        if state == "failed":
            return "failed", "提交失败"
        if state == "run_failed":
            return "failed", self.run_error or "运行失败"
        if (uid, key) in self.editing:
            return "dirty", "编辑中，回车保存"
        if state == "dirty" or not state:
            return "dirty", "有未编译修改"
        if state == "compiled":
            return "compiled", "已提交"
        return "neutral", "未编译"

    def _notify(self, uid=None, key=None):
        if uid is None:
            for item_uid in self.devices:
                for item_key in self._keys(item_uid):
                    state, text = self.status(item_uid, item_key)
                    self.statusChanged.emit(item_uid, item_key, state, text)
            return
        keys = [key] if key is not None else list(self._keys(uid))
        for item_key in keys:
            state, text = self.status(uid, item_key)
            self.statusChanged.emit(uid, item_key, state, text)

    # ---------- plan/spec ----------

    def values(self, device):
        uid = self._device_id(device)
        return {key: value["target"] for key, value in
                (self.devices.get(uid, {}).get("parameters") or {}).items()
                if isinstance(value, dict) and "target" in value}

    def view(self, uid):
        entry = self.devices.get(uid, {}).get("parameters", {}).get("view")
        return entry.get("target", "compact") if isinstance(entry, dict) else "compact"

    def waveforms(self, uid):
        parameters = self.devices.get(uid, {}).get("parameters", {})
        return {cid: entry["target"] for cid, entry in parameters.items()
                if isinstance(entry, dict) and isinstance(entry.get("target"), dict)
                and "definition" in entry["target"]}

    def submission_plan(self):
        """Only the addresses and values the run needs."""
        plan = deepcopy(self.plan) if isinstance(self.plan, dict) else {}
        axes = []
        for axis in plan.get("axes") or []:
            if not isinstance(axis, dict) or not axis.get("path"):
                continue
            axes.append({"path": axis["path"], "values": deepcopy(axis.get("values") or [])})
        if axes:
            plan["axes"] = axes
        else:
            plan.pop("axes", None)
        return plan

    def spec(self, definitions=None):
        devices = {uid: deepcopy(config) for uid, config in self.devices.items()}
        if definitions:
            from ctrl.timing_ui.mapping import plan_from_device, timing_configuration
            for uid, definition in definitions.items():
                if definition.get("kind") == "timing" and "timing" not in devices.get(uid, {}):
                    devices.setdefault(uid, {})["timing"] = timing_configuration(plan_from_device(definition))
        expect = deepcopy(self.expect)
        expect.pop("points", None)
        expect.pop("repetitions", None)
        submission = {"devices": devices, "stop": deepcopy(self.stop),
                      "environment": deepcopy(self.environment), "expect": expect}
        plan = self.submission_plan()
        if plan:
            submission["plan"] = plan
        return submission

    def device_spec(self, uid, definitions):
        definition = definitions.get(uid, {})
        if definition.get("kind") == "timing":
            from ctrl.timing_ui.mapping import plan_from_device, timing_configuration
            devices = {uid: deepcopy(self.devices.get(uid, {}))}
            if "timing" not in devices[uid]:
                devices[uid]["timing"] = timing_configuration(plan_from_device(definition))
            binding = str((self.devices.get(uid, {}).get("timing") or {}).get("binding", ""))
            for other in self.devices:
                if other != uid and binding and other == binding:
                    devices[other] = deepcopy(self.devices[other])
            if len(devices) == 1:
                devices = {key: deepcopy(value) for key, value in self.devices.items()}
        else:
            devices = {uid: deepcopy(self.devices.get(uid, {}))}
        return {"devices": devices, "stop": deepcopy(self.stop),
                "environment": deepcopy(self.environment), "expect": deepcopy(self.expect)}

    def validate_field(self, uid, key, error):
        if error:
            self.invalid.setdefault(uid, {})[key] = error
        else:
            self.invalid.get(uid, {}).pop(key, None)
            if uid in self.invalid and not self.invalid[uid]:
                del self.invalid[uid]
        self._notify(uid, key)

    def reconcile(self, definitions):
        notes = []
        for uid in definitions:
            if uid not in self.devices:
                self.devices[uid] = deepcopy(self.seed_devices.get(uid, {}))
                self.compile[uid] = {"state": "dirty", "hash": None,
                                     "baseline": {}, "errors": {}}
                notes.append(f"{uid}：补入基准设备")
        for uid in list(self.devices):
            if uid not in definitions:
                self.devices.pop(uid, None)
                self.compile.pop(uid, None)
                self.invalid.pop(uid, None)
                notes.append(f"{uid}：注册表已移除")
        return notes

    def mark_all_failed(self, message):
        self.running = False
        self.run_error = str(message)
        for uid in self.devices:
            entry = self.compile.setdefault(uid, {"baseline": {}, "hash": None, "errors": {}})
            entry["state"] = "run_failed"
        self._notify()
        self.save()

    # ---------- persistence ----------

    def set_plan(self, axes):
        self.plan = {"axes": deepcopy(axes)} if axes else {}
        self.save()

    def remove_axis(self, path):
        axes = [axis for axis in (self.plan.get("axes") or []) if axis.get("path") != path]
        self.set_plan(axes)

    def save(self):
        data = {"schema_version": self.schema_version,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "running": self.running, "devices": self.devices,
                "compile": self.compile, "stop": self.stop,
                "environment": self.environment, "expect": self.expect,
                "plan": self.plan}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.path)

    def export_document(self):
        expect = deepcopy(self.expect)
        expect.pop("points", None)
        expect.pop("repetitions", None)
        return {"schema_version": self.schema_version, "devices": deepcopy(self.devices),
                "compile": deepcopy(self.compile), "stop": deepcopy(self.stop),
                "environment": deepcopy(self.environment), "expect": expect,
                "plan": deepcopy(self.plan)}

    def import_document(self, document):
        if document.get("running"):
            raise ValueError("运行中的快照不能导入")
        if "snapshot" in document or "format" in document:
            self.devices = self._seed_document(document)
            self._read_meta(document)
            sid = document.get("snapshot", document).get("snapshot_id")
            self.compile = {uid: {"state": "compiled", "hash": sid,
                                  "baseline": deepcopy(config), "errors": {}}
                            for uid, config in self.devices.items()}
            compile = None
        else:
            if document.get("schema_version") != self.schema_version:
                raise ValueError("schema_version 不匹配")
            if not isinstance(document.get("devices"), dict):
                raise ValueError("当前快照缺少 devices")
            self.devices = deepcopy(document["devices"])
            compile = document.get("compile")
            self.compile = {uid: deepcopy(value) for uid, value in (compile or {}).items()
                            if isinstance(value, dict)}
        for uid in self.devices:
            self.compile.setdefault(uid, {"state": "dirty", "hash": None, "baseline": {}, "errors": {}})
        self.plan = {}
        for key in ("stop", "environment", "expect", "plan"):
            if key in document:
                setattr(self, key, deepcopy(document[key]))
        self.editing.clear()
        self.invalid.clear()
        self.run_error = ""
        self.save()
        self._notify()

    def archive(self, snapshot_id, document):
        """Write the submitted configuration, as the service recorded it."""
        directory = self.path.parent / "snapshots"
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        clean = str(snapshot_id).removeprefix("sha256:")[:16]
        target = directory / f"{stamp}-{clean}.json"
        target.write_text(json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8")
        return target


