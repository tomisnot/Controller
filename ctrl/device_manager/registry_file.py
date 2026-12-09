"""Read or atomically replace the single editable registry document."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .model import require

MAX_REGISTRY_BYTES = 7_000_000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_draft(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_REGISTRY_BYTES + 1)
    require(len(raw) <= MAX_REGISTRY_BYTES, "invalid_registry", "注册文件过大")
    return json.loads(raw.decode("utf-8-sig")), digest(raw)


def file_digest(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_REGISTRY_BYTES + 1)
    except FileNotFoundError:
        return None
    require(len(raw) <= MAX_REGISTRY_BYTES, "invalid_registry", "注册文件过大")
    return digest(raw)


def mirror(path, document, *, safe_digests=()):
    """Refresh the editable copy only while it matches a known base."""
    if path is None:
        return {"state": "unconfigured", "path": None}
    result = {"path": str(path)}
    temporary = None
    try:
        data = (json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
        data_digest = digest(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = None
        if path.exists():
            with path.open("rb") as stream:
                raw = stream.read(MAX_REGISTRY_BYTES + 1)
            if len(raw) > MAX_REGISTRY_BYTES:
                return {**result, "state": "edited", "message": "文件过大；已保留本地草稿"}
            existing = digest(raw)
            if existing == data_digest:
                return {**result, "state": "synced", "digest": existing}
            if existing not in safe_digests:
                return {**result, "state": "edited", "message": "文件有本地编辑；请核对后显式提交"}
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".registry-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            with path.open("rb") as stream:
                current = digest(stream.read(MAX_REGISTRY_BYTES + 1))
        else:
            current = None
        if current != existing:
            return {**result, "state": "edited", "message": "文件在保存期间发生变化；已保留本地草稿"}
        os.replace(temporary, path)
        return {**result, "state": "synced", "digest": data_digest}
    except (OSError, ValueError) as exc:
        return {**result, "state": "error", "message": str(exc)}
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
