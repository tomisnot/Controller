"""GUI-independent QObject session for dedicated task drafts and worker results."""
from copy import deepcopy

import numpy as np
from PyQt5 import QtCore

from .model import WaveformResult
from .tasks import TaskDefinition, validate_instance
from .worker_bridge import WorkerBridge


class TaskSession(QtCore.QObject):
    changed = QtCore.pyqtSignal()
    ready = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, kind="AWG", parent=None, channel=None):
        super().__init__(parent)
        self.kind = kind
        self.channel = channel
        self.task = None
        self.parameters = {}
        self.revision = 0
        self.result_revision = -1
        self.result = self.resolved = None
        self.error = ""
        self.draft_error = ""
        self._pending_revision = -1
        self._closed = False
        self._bridge = WorkerBridge(self)
        self._bridge.result.connect(self._generated)
        self._bridge.failure.connect(self._failed)

    @property
    def process(self):
        return self._bridge.process

    @property
    def timeout(self):
        return self._bridge.timeout

    def set_source(self, source, parameters=None):
        task = TaskDefinition(source)
        instance = task.instance(parameters)
        if self.channel is not None:
            instance["task"]["channel"] = str(self.channel)
        instance = validate_instance(instance, self.kind)
        self.task = task
        self.parameters = instance["parameters"]
        self._touch()

    def set_parameters(self, parameters):
        if self.task is None:
            raise ValueError("请先加载任务定义")
        values = self.task.validate_parameters(parameters)
        if values == self.parameters:
            return
        self.parameters = values
        self._touch()

    def invalidate(self, message):
        self.revision += 1
        self.error = str(message)
        self.draft_error = self.error
        self.changed.emit()

    def _touch(self):
        self.revision += 1
        self.error = ""
        self.draft_error = ""
        self.changed.emit()

    def definition(self):
        if self.task is None or self.draft_error:
            raise ValueError(self.draft_error or "请先加载任务定义")
        instance = self.task.instance(self.parameters)
        if self.channel is not None:
            instance["task"]["channel"] = str(self.channel)
        if self.result_revision == self.revision and self.resolved is not None:
            instance["resolved"] = deepcopy(self.resolved)
        return instance

    def current_result(self):
        if self.error or self.result is None or self.result_revision != self.revision:
            raise ValueError(self.error or "请先生成当前版本")
        return self.result

    def generate(self):
        if self._closed:
            raise ValueError("生成会话已关闭")
        definition = self.definition()
        self.cancel()
        self.error = ""
        self.result_revision = -1
        self._pending_revision = self.revision
        if not self._bridge.start(definition, self.kind):
            self.cancel("无法启动波形生成进程")
            return
        self.changed.emit()

    def cancel(self, message=""):
        self._bridge.cancel()
        if message:
            self.result_revision = -1
            self.error = message
            self.failed.emit(message)
        self.changed.emit()

    def _generated(self, response):
        if self._pending_revision != self.revision:
            self.changed.emit()
            return
        try:
            payload = response["result"]
            channels = {key: np.array(values, dtype=float)
                        for key, values in payload["channels"].items()}
            time_s = np.arange(len(next(iter(channels.values())))) / payload["sample_rate_hz"]
            for values in (time_s, *channels.values()):
                values.setflags(write=False)
            self.result = WaveformResult(payload["sample_rate_hz"], time_s, channels,
                                         tuple(payload["warnings"]))
            self.resolved = response.get("resolved")
            self.result_revision = self.revision
            self.error = ""
            self.ready.emit(self.result)
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            self.error = str(exc)
            self.failed.emit(self.error)
        self.changed.emit()

    def _failed(self, message):
        if self._pending_revision != self.revision:
            self.changed.emit()
            return
        self.error = str(message)
        self.failed.emit(self.error)
        self.changed.emit()

    def expanded_definition(self):
        self.current_result()
        result = deepcopy(self.resolved)
        result["task_origin"] = self.definition()
        return result

    def shutdown(self):
        self._closed = True
        self._bridge.shutdown()
