"""The fixed base state: one registry file and one frozen snapshot, nothing dynamic."""
from __future__ import annotations

import json
from pathlib import Path


def open_store(data_root):
    from ctrl.run_snapshot import RunSnapshots
    return RunSnapshots(Path(data_root) / "runs")


def base_path(data_root):
    return Path(data_root) / "base_snapshot.json"


def registry_path(data_root):
    return Path(data_root) / "registry.json"


def load_base(data_root):
    """The frozen body written by make_base.py; the console just displays it."""
    from ctrl.timing_ui.snapshot import from_body
    path = base_path(data_root)
    if not path.exists():
        raise FileNotFoundError(
            f"缺少基础起始配置 {path}；运行 python ctrl/app/make_base.py 生成一次")
    data = json.loads(path.read_text(encoding="utf-8"))
    return from_body(data)
