"""The orchestration plan: variables, value tables, and no snapshot payload."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime
from pathlib import Path


class PlanFile:
    schema_version = 1

    def __init__(self, directory):
        self.path = Path(directory) / "plan.json"
        self.variables = []
        self.axes = []
        self.load_error = ""
        if self.path.exists():
            self._load(self.path)
        else:
            self.save()

    def _load(self, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if data.get("schema_version") != self.schema_version:
                raise ValueError("plan schema_version 不匹配")
            variables = data.get("variables") or []
            axes = data.get("axes") or []
            if not isinstance(variables, list) or not isinstance(axes, list):
                raise ValueError("plan variables/axes 必须是列表")
            self.variables = [deepcopy(row) for row in variables if isinstance(row, dict)]
            self.axes = [deepcopy(row) for row in axes if isinstance(row, dict)]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.load_error = str(exc)

    def save(self):
        data = {"schema_version": self.schema_version,
                "snapshot": {"path": "current_snapshot.json"},
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "variables": self.variables, "axes": self.axes}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.path)

    def add_variable(self, slot):
        path = slot.get("path")
        if not path or any(row.get("path") == path for row in self.variables):
            return False
        self.variables.append(deepcopy(slot))
        self.axes = [axis for axis in self.axes if axis.get("path") != path]
        self.save()
        return True

    def remove_path(self, path):
        self.variables = [row for row in self.variables if row.get("path") != path]
        self.axes = [axis for axis in self.axes if axis.get("path") != path]
        self.save()

    def set_axes(self, axes):
        self.axes = [deepcopy(axis) for axis in (axes or []) if isinstance(axis, dict)]
        self.save()

    def document(self):
        return {"schema_version": self.schema_version, "variables": deepcopy(self.variables),
                "axes": deepcopy(self.axes)}
