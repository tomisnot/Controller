"""The one editable current snapshot.

Editing changes the device configuration in place. Enter commits one device;
Run submits the current snapshot plus the separate plan. A successful run copies
the snapshot to the backup directory.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PyQt5 import QtCore



class CurrentSnapshot(QtCore.QObject):

    schema_version = 1

    def __init__(self, directory, parent=None):
        super().__init__(parent)
        self.path = Path(directory) / "current_snapshot.json"
        self.devices = {}
        self.compile = {}
        self.compiled = []
        self.invalid = {}
        self.fresh = set()
        self.editing = set()
        self.running = False
        self.run_error = ""
        self.load_error = ""
        self.stop = {"intent": "sink", "on_abort": "sink"}
        self.environment = {"core": "2", "modules": {}, "machine": "controller"}
        self.expect = {"artifacts": [], "terminal_state": "completed"}
        if self.path.exists():
            self._load_current(self.path)
        else:
            self.load_error = "当前快照不存在"

    # ---------- loading ----------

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
                self.compile.setdefault(uid, {"state": "neutral", "hash": None,
                                              "baseline": {}, "errors": {}})
            self.compiled = deepcopy(data.get("compiled") or [])
            self.fresh.clear()
            self._read_meta(data)
            self.running = bool(data.get("running", False))
            if self.running:
                self.running = False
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

    # ---------- editing ----------

    @staticmethod
    def _device_id(device):
        return device if isinstance(device, str) else device["id"]

    def device_id(self, device):
        return self._device_id(device)

    # ---------- compile state ----------

    def commit_fragment(self, uid, fragment, keys=(), remove=()):
        """Merge one device's draft fragment into the snapshot and mark it committed.

        "parameters" merges per key, so a block can write one target without
        restating the others; keys in ``remove`` are dropped from it. Every
        other top-level key is the device's own structure and is replaced whole.
        """
        config = self.devices.setdefault(uid, {})
        for top, value in fragment.items():
            if top == "parameters" and isinstance(value, dict):
                current = config.setdefault("parameters", {})
                for key, entry in value.items():
                    if not isinstance(entry, dict) or "target" not in entry:
                        continue
                    merged = dict(current.get(key) or {})
                    merged.update(deepcopy(entry))
                    current[key] = merged
                for key in remove:
                    current.pop(str(key), None)
            else:
                config[top] = deepcopy(value)
        self.compile[uid] = {"state": "compiled", "hash": None,
                             "baseline": deepcopy(config), "errors": {}}
        self.invalid.pop(uid, None)
        for key in keys:
            self.fresh.add((uid, key))

    def mark_write_failed(self, uid, message):
        entry = self.compile.setdefault(uid, {"baseline": {}, "hash": None, "errors": {}})
        entry["state"] = "failed"
        entry["errors"] = {"device": str(message)}
        self.fresh = {item for item in self.fresh if item[0] != uid}

    def mark_all_compiled(self, spec, snapshot_id):
        for uid, config in (spec.get("devices") or {}).items():
            self.compile[uid] = {"state": "compiled", "hash": snapshot_id,
                                 "baseline": deepcopy(config), "errors": {}}
        self.running = False
        self.run_error = ""
        self.save()

    def set_running(self, value):
        self.running = bool(value)
        if not value:
            self.run_error = ""
        self.save()

    # ---------- derived views ----------

    def status(self, uid, key):
        entry = self.compile.get(uid, {})
        base_key = key.split("~", 1)[0]
        error = (self.invalid.get(uid, {}).get(key)
                 or self.invalid.get(uid, {}).get(base_key)
                 or entry.get("errors", {}).get(key)
                 or entry.get("errors", {}).get(base_key)
                 or entry.get("errors", {}).get("device"))
        if error:
            return "failed", error
        if entry.get("state") == "failed":
            return "failed", "写入快照失败"
        if (uid, key) in self.fresh:
            return "compiled", "已写入快照"
        return "neutral", "无变化"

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
        submission = {"devices": devices, "compiled": deepcopy(self.compiled),
                      "stop": deepcopy(self.stop),
                      "environment": deepcopy(self.environment), "expect": expect}
        return submission

    def validate_field(self, uid, key, error):
        if error:
            self.invalid.setdefault(uid, {})[key] = error
        else:
            self.invalid.get(uid, {}).pop(key, None)
            if uid in self.invalid and not self.invalid[uid]:
                del self.invalid[uid]

    def reconcile(self, definitions):
        notes = []
        for uid in definitions:
            if uid not in self.devices:
                self.devices[uid] = {}
                self.compile[uid] = {"state": "neutral", "hash": None,
                                     "baseline": {}, "errors": {}}
                notes.append(f"{uid}：补入基准设备")
        for uid in list(self.devices):
            if uid not in definitions:
                self.devices.pop(uid, None)
                self.compile.pop(uid, None)
                self.invalid.pop(uid, None)
                notes.append(f"{uid}：注册表已移除")
        return notes

    def mark_run_failed(self, message):
        """The run failed as a whole; individual fields keep their own state."""
        self.running = False
        self.run_error = str(message)
        self.save()

    def clear_fresh(self, uid=None):
        """A field's green light belongs to the last write, not to the device forever."""
        if uid is None:
            self.fresh.clear()
        else:
            self.fresh = {item for item in self.fresh if item[0] != uid}

    # ---------- persistence ----------

    def save(self):
        data = {"schema_version": self.schema_version,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "running": self.running, "devices": self.devices,
                "compile": self.compile, "compiled": self.compiled,
                "stop": self.stop, "environment": self.environment,
                "expect": self.expect}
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
                "compile": deepcopy(self.compile), "compiled": deepcopy(self.compiled),
                "stop": deepcopy(self.stop), "environment": deepcopy(self.environment),
                "expect": expect}

    def import_document(self, document):
        if document.get("running"):
            raise ValueError("运行中的快照不能导入")
        if document.get("schema_version") != self.schema_version:
            raise ValueError("schema_version 不匹配")
        if not isinstance(document.get("devices"), dict):
            raise ValueError("当前快照缺少 devices")
        self.devices = deepcopy(document["devices"])
        compile = document.get("compile")
        self.compile = {uid: deepcopy(value) for uid, value in (compile or {}).items()
                        if isinstance(value, dict)}
        for uid in self.devices:
            self.compile.setdefault(uid, {"state": "neutral", "hash": None, "baseline": {}, "errors": {}})
        self.compiled = deepcopy(document.get("compiled") or [])
        self.fresh.clear()
        for key in ("stop", "environment", "expect"):
            if key in document:
                setattr(self, key, deepcopy(document[key]))
        self.editing.clear()
        self.invalid.clear()
        self.run_error = ""
        self.save()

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


