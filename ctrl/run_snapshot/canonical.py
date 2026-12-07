"""Canonical values for the versioned run snapshot contract."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re

from ctrl.device_manager.model import DeviceError


SCHEMA_VERSION = 1
_SHA256 = re.compile(r"[a-f0-9]{64}")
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


def fields(value, path, required=(), optional=()):
    value = mapping(value, path)
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        field = min(missing or extra)
        raise SnapshotError("invalid_snapshot", f"{path}.{field}", "缺少字段" if missing else "未知字段")
    return value


def array(value, path):
    check(isinstance(value, (list, tuple)), "invalid_snapshot", path, "需要数组")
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
    """Freeze generic JSON, without treating numeric-looking strings as numbers."""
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


def reference(value, path):
    check(isinstance(value, str) and _SHA256.fullmatch(value.removeprefix("sha256:")),
          "invalid_reference", path, "需要 SHA-256 内容地址")
    return "sha256:" + value.removeprefix("sha256:")


def decimal(value, path):
    check(type(value) in (str, int, float, Decimal), "invalid_number", path, "需要十进制数值")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise SnapshotError("invalid_number", path, "需要十进制数值") from exc
    check(result.is_finite() and abs(result.adjusted()) <= 308 and len(result.as_tuple().digits) <= 400,
          "invalid_number", path, "数值超出快照版本支持的有限精度")
    return result


def decimal_text(value):
    if not value:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


_UNITS = {
    "1": ("", 0), "Hz": ("Hz", 0), "kHz": ("Hz", 3), "MHz": ("Hz", 6), "GHz": ("Hz", 9),
    "mHz": ("Hz", -3), "V": ("V", 0), "mV": ("V", -3), "uV": ("V", -6), "kV": ("V", 3),
    "A": ("A", 0), "mA": ("A", -3), "uA": ("A", -6), "W": ("W", 0), "mW": ("W", -3),
    "s": ("s", 0), "ms": ("s", -3), "us": ("s", -6), "ns": ("s", -9), "ps": ("s", -12),
    "Sa/s": ("Sa/s", 0), "kSa/s": ("Sa/s", 3), "MSa/s": ("Sa/s", 6), "GSa/s": ("Sa/s", 9),
}


def unit_name(unit, path):
    check(isinstance(unit, str), "invalid_unit", path, "单位需要文本")
    return unit.strip().replace("µ", "u").replace("μ", "u")


def unit_info(unit, path):
    unit = unit_name(unit, path)
    return _UNITS.get(unit, (unit, 0))


def shift(value, exponent):
    sign, digits, power = value.as_tuple()
    return Decimal((sign, digits, power + exponent))


def quantity(value, unit, path, *, expected=None):
    if isinstance(value, dict):
        fields(value, path, ("value", "unit"))
        unit = value["unit"]
        value = value["value"]
    base, exponent = unit_info(unit, path)
    check(expected is None or base == expected, "invalid_unit", path, f"单位与 {expected or '无量纲'} 不兼容")
    return shift(decimal(value, path), exponent), base


def integer(value, path, *, minimum=None):
    value = decimal(value, path)
    check(value == value.to_integral_value() and (minimum is None or value >= minimum)
          and abs(value) <= 2**63 - 1, "invalid_integer", path, "需要范围内的整数")
    return int(value)


def nanoseconds(value, path, *, minimum=0):
    seconds, _ = quantity(value, "ns", path, expected="s")
    return integer(shift(seconds, 9), path, minimum=minimum)


def object_bytes(entry, path):
    encoding, data = entry["encoding"], entry["data"]
    if encoding == "json":
        return encode(data)
    if encoding == "utf-8":
        check(isinstance(data, str), "invalid_asset", path, "UTF-8 资产需要文本")
        return data.encode("utf-8")
    if encoding == "base64":
        try:
            return base64.b64decode(data, validate=True)
        except (TypeError, ValueError) as exc:
            raise SnapshotError("invalid_asset", path, "无效的 base64 资产") from exc
    raise SnapshotError("invalid_asset", path, "资产编码应为 json、utf-8 或 base64")


def object_entry(value, *, encoding="json"):
    """Return a content address and its serializable asset. UTF-8 uses the source's raw hash."""
    if encoding == "base64" and isinstance(value, bytes):
        value = base64.b64encode(value).decode("ascii")
    entry = {"encoding": encoding, "data": json_value(value)}
    raw = object_bytes(entry, "objects")
    if encoding == "base64":
        entry["data"] = base64.b64encode(raw).decode("ascii")
    return digest(raw), entry


def object_table(raw):
    objects = {}
    for key, value in mapping(raw, "objects").items():
        path = f"objects[{key}]"
        ref = reference(key, path)
        if isinstance(value, dict) and "encoding" in value:
            fields(value, path, ("encoding", "data"))
        else:
            value = {"encoding": "utf-8" if isinstance(value, str) else "json", "data": value}
        actual, entry = object_entry(value["data"], encoding=value["encoding"])
        check(actual == ref, "asset_digest_mismatch", path, f"资产内容哈希为 {actual}")
        check(ref not in objects or objects[ref] == entry, "invalid_asset", path, "同一资产有不同编码")
        objects[ref] = entry
    return objects


def asset(objects, value, path, *, encoding=None):
    key = reference(value, path)
    check(key in objects, "missing_asset", path, f"缺少资产 {key}")
    entry = objects[key]
    check(encoding is None or entry["encoding"] == encoding,
          "invalid_asset", path, f"需要 {encoding} 编码的资产")
    return key, entry["data"]


def add_object(objects, data, *, encoding="json"):
    ref, entry = object_entry(data, encoding=encoding)
    check(ref not in objects or objects[ref] == entry, "invalid_asset", "objects", "同一资产有不同编码")
    objects[ref] = entry
    return ref


@dataclass(frozen=True)
class CanonicalSnapshot:
    """Immutable UTF-8 bytes. Every read returns a detached JSON value."""

    payload: bytes

    @classmethod
    def freeze(cls, contents):
        return cls(encode(json_value(contents)))

    @property
    def hash(self):
        return digest(self.payload)

    def value(self):
        return json.loads(self.payload)
