"""Canonical JSON values for run records."""
from __future__ import annotations

import hashlib
import json
import math
import re

from ctrl.device_manager.model import DeviceError

_IDENTIFIER = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,95}")


class SnapshotError(DeviceError):
    def __init__(self, code, path, message):
        super().__init__(code, message, path=path)
        self.path = path

    def diagnostic(self):
        return {"severity": "error", "code": self.code, "path": self.path, "message": str(self)}


def check(condition, code, path, message):
    if not condition:
        raise SnapshotError(code, path, message)


def mapping(value, path):
    check(isinstance(value, dict) and all(isinstance(key, str) for key in value),
          "invalid_snapshot", path, "需要键为字符串的对象")
    return value


def string(value, path):
    check(isinstance(value, str) and bool(value.strip()),
          "invalid_snapshot", path, "需要非空文本")
    return value


def identifier(value, path):
    check(isinstance(value, str) and _IDENTIFIER.fullmatch(value),
          "invalid_snapshot", path, "标识应为 1–96 个字母、数字、点、下划线或连字符")
    return value


def json_value(value, path="$", depth=0):
    """Normalize generic JSON, without treating numeric-looking strings as numbers."""
    check(depth <= 64, "invalid_snapshot", path, "JSON 嵌套过深")
    if isinstance(value, dict):
        return {key: json_value(item, f"{path}.{key}", depth + 1)
                for key, item in mapping(value, path).items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item, f"{path}[{i}]", depth + 1) for i, item in enumerate(value)]
    if type(value) is float:
        check(math.isfinite(value), "invalid_number", path, "数值必须有限")
        return int(value) if value.is_integer() else value
    check(value is None or type(value) in (str, int, bool), "invalid_snapshot", path, "需要 JSON 值")
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeError as exc:
            raise SnapshotError("invalid_snapshot", path, "文本需要有效 UTF-8") from exc
    return value


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()
