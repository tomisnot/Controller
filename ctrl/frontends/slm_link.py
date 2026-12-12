"""The SLM host address: frontend/driver configuration, not a device parameter.

The console's SLM block and the ctrl-side driver both read this file; the block
is the only editor. It never enters the current snapshot: the snapshot describes
the experiment, this file says where the SLM program listens.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "slm_data"
LINK_PATH = DATA_DIR / "link.json"

DEFAULT_HOST = os.environ.get("SLM_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("SLM_PORT", "7600"))


def _path(path=None):
    return Path(path) if path is not None else LINK_PATH


def read_link(path=None):
    """Return {"host", "port"}; malformed or missing files fall back to defaults."""
    target = _path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        payload = {}
    host = str(payload.get("host") or DEFAULT_HOST).strip()
    try:
        port = int(payload.get("port", DEFAULT_PORT))
    except (TypeError, ValueError):
        port = DEFAULT_PORT
    if not 1 <= port <= 65535:
        port = DEFAULT_PORT
    return {"host": host, "port": port}


def write_link(host, port, path=None):
    """Persist the frontend's host/port fields atomically."""
    host = str(host or "").strip()
    if not host:
        raise ValueError("SLM 主机地址不能为空")
    try:
        port = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"SLM 端口不是整数：{port!r}") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"SLM 端口超出 1..65535：{port}")
    target = _path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps({"host": host, "port": port}, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    os.replace(temporary, target)
    return target
