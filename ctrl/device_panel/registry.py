"""Explicit-submit registry document for the Qt panel; no discovery or hardware I/O."""
from copy import deepcopy
import hashlib
import json
import math
import re
from pathlib import Path
from PyQt5 import QtCore


def validate(data):
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("注册表必须为 version=1 的对象")
    cats, devices = data.get("categories"), data.get("devices")
    if not isinstance(cats, list) or not cats or any(not isinstance(c, str) or not c.strip() for c in cats):
        raise ValueError("类别必须是非空名称列表")
    if len(set(cats)) != len(cats) or not isinstance(devices, list):
        raise ValueError("类别重复或设备列表格式错误")
    ids = set()
    for d in devices:
        if not isinstance(d, dict):
            raise ValueError("设备记录必须是对象")
        for key in ("id", "name", "driver", "address", "category", "kind"):
            if not isinstance(d.get(key), str) or not d[key].strip():
                raise ValueError(f"设备缺少 {key}")
        if d["id"] in ids or d["category"] not in cats:
            raise ValueError("设备 ID 重复或类别不存在")
        ids.add(d["id"])
        if d["kind"] not in ("simple", "complex", "independent", "timing"):
            raise ValueError("设备类别只能是简单、复杂、独立或时序")
        bindings = d.get("waveform_tasks", {})
        if not isinstance(bindings, dict):
            raise ValueError("waveform_tasks 必须是按任务槽位索引的对象")
        for slot, ref in bindings.items():
            if not isinstance(slot, str) or not slot.strip() or len(slot) > 96 or not isinstance(ref, dict):
                raise ValueError("波形任务关联槽位无效")
            if any(not isinstance(ref.get(k), str) or not ref[k].strip() for k in ("id", "version", "sha256", "source_file")):
                raise ValueError("波形任务关联缺少 ID、版本、摘要或文件位置")
            if not re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]):
                raise ValueError("波形任务代码摘要无效")
            source = Path(ref["source_file"])
            if source.is_absolute() or ".." in source.parts:
                raise ValueError("波形任务文件应位于注册表目录内")
        params = d.get("parameters")
        if not isinstance(params, list):
            raise ValueError("parameters 必须为列表")
        keys = set()
        for p in params:
            if not isinstance(p, dict) or not all(k in p for k in ("key", "label", "initial", "unit", "minimum", "maximum")):
                raise ValueError("参数声明不完整")
            if not all(isinstance(p[k], str) for k in ("key", "label", "unit")) or not p["key"] or p["key"] in keys:
                raise ValueError("参数名称无效或重复")
            keys.add(p["key"])
            if not all(type(p[k]) in (int, float) and math.isfinite(p[k]) for k in ("initial", "minimum", "maximum")):
                raise ValueError("参数量值必须为有限数值")
            if not p["minimum"] <= p["initial"] <= p["maximum"]:
                raise ValueError("初值超出量程")


class RegistryDocument(QtCore.QObject):
    changed = QtCore.pyqtSignal()

    def __init__(self, path, *, initial=None):
        super().__init__()
        self.path = Path(path)
        self.data, self.digest = None, None
        if not self.path.exists():
            if initial is None:
                raise FileNotFoundError(self.path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.commit(initial)
        else:
            self.reload()

    def device(self, uid):
        return next(d for d in self.data["devices"] if d["id"] == uid)

    def reload(self):
        raw = self.path.read_bytes()
        candidate = json.loads(raw.decode("utf-8-sig"))
        validate(candidate)
        self.data = candidate
        self.digest = hashlib.sha256(raw).digest()
        self.changed.emit()

    def commit(self, candidate):
        validate(candidate)
        # Explicit submissions only. Check for external edits before overwriting.
        current = hashlib.sha256(self.path.read_bytes()).digest() if self.path.exists() else None
        if current != self.digest:
            raise ValueError("文件已被外部修改；请先点击「载入文件修改」，再继续编辑。")
        raw = (json.dumps(candidate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        output = QtCore.QSaveFile(str(self.path))
        if not output.open(QtCore.QIODevice.WriteOnly):
            raise OSError(output.errorString())
        if output.write(raw) != len(raw) or not output.commit():
            raise OSError(output.errorString())
        self.data, self.digest = deepcopy(candidate), hashlib.sha256(raw).digest()
        self.changed.emit()

    def apply_spec(self, uid, spec):
        """Write an edited registration back into the document."""
        data = deepcopy(self.data)
        device = next(d for d in data["devices"] if d["id"] == uid)
        device["name"] = spec.get("label", device["name"]).strip()
        device["category"] = spec.get("category", device["category"])
        device["kind"] = spec.get("kind", device.get("kind", "simple"))
        driver = spec.get("driver")
        if isinstance(driver, dict) and driver.get("entry"):
            device["driver"] = driver["entry"]
        parameters = spec.get("parameters") or {}
        device["parameters"] = [dict(item, key=key) for key, item in parameters.items()]
        if "channels" in spec:
            device["channels"] = spec["channels"]
        if "settings" in spec:
            device["settings"] = spec["settings"]
        self.commit(data)

    def edit(self, uid, name, category, before=None, move=False, fields=None):
        data = deepcopy(self.data)
        device = next(d for d in data["devices"] if d["id"] == uid)
        device["name"] = name.strip()
        device["category"] = category
        for key, value in (fields or {}).items():
            if key == "kind" and value:
                device["kind"] = value
            elif key == "block":
                if value:
                    device.setdefault("settings", {})["block"] = value
                else:
                    device.get("settings", {}).pop("block", None)
        if move and before != uid:
            data["devices"].remove(device)
            index = next((i for i, d in enumerate(data["devices"]) if d["id"] == before), len(data["devices"]))
            data["devices"].insert(index, device)
        self.commit(data)


