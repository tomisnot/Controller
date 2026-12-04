"""Explicit task publication and registry binding. No UI or device I/O."""
from copy import deepcopy
from pathlib import Path
import re

from .tasks import TaskDefinition


class RegistryTaskBindings:
    """Wrap a host registry with path/data/device/commit/reload; no polling.

    Sources are pinned by content hash beside the registry. Parameters belong to
    experiment configurations, not these device-to-task references.
    """
    def __init__(self, registry):
        self.registry = registry
        self.root = Path(registry.path).resolve().parent

    def bind(self, device_id, slot, task):
        if not isinstance(slot, str) or not slot.strip() or len(slot) > 96:
            raise ValueError("关联槽位需要 1–96 字符，例如 default 或 CH1")
        self.registry.device(device_id)
        task = TaskDefinition(task.source)
        directory = self.root / "waveform_tasks"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (task.sha256 + ".py")
        raw = task.source.encode("utf-8")
        try:
            with path.open("xb") as stream:
                stream.write(raw)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise ValueError("已发布任务文件被改动，拒绝覆盖或更新关联")
        reference = dict(id=task.meta["id"], version=task.meta["version"], sha256=task.sha256,
                         source_file=path.relative_to(self.root).as_posix())
        candidate = deepcopy(self.registry.data)
        device = next(d for d in candidate["devices"] if d["id"] == device_id)
        device.setdefault("waveform_tasks", {})[slot] = reference
        self.registry.commit(candidate)
        return deepcopy(reference)

    def load(self, device_id, slot="default", *, reload=False):
        if reload:
            self.registry.reload()
        reference = self.registry.device(device_id).get("waveform_tasks", {}).get(slot)
        if not isinstance(reference, dict) or not re.fullmatch(r"[0-9a-f]{64}", reference.get("sha256", "")):
            raise ValueError("该设备/槽位尚无有效任务关联")
        path = (self.root / reference["source_file"]).resolve()
        if self.root not in path.parents:
            raise ValueError("任务文件必须在注册表目录内")
        task = TaskDefinition.from_file(path)
        if any(reference.get(k) != v for k, v in (("sha256", task.sha256), ("id", task.meta["id"]), ("version", task.meta["version"]))):
            raise ValueError("关联任务文件已改变；应显式发布新版本，不能替换历史内容")
        return task
