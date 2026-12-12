"""GUI-independent QObject session for dedicated task drafts and worker results."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import numpy as np
from PyQt5 import QtCore

from .model import WaveformResult
from .tasks import TaskDefinition, validate_instance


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
        self.process = None
        self._closed = False
        self.timeout = QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.setInterval(8000)
        self.timeout.timeout.connect(lambda: self.cancel("生成超时（8 秒）"))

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
        self._out, self._err = bytearray(), bytearray()
        process = self.process = QtCore.QProcess(self)
        executable = Path(sys.executable)
        if executable.name.lower() == "pythonw.exe":
            executable = executable.with_name("python.exe")
        process.setWorkingDirectory(str(Path(__file__).resolve().parents[2]))
        process.setProgram(str(executable))
        process.setArguments(["-m", "ctrl.waveform_editor.worker"])
        payload = json.dumps(dict(definition=definition, kind=self.kind), ensure_ascii=False).encode("utf-8")
        process.started.connect(lambda: (process.write(payload), process.closeWriteChannel()))
        process.readyReadStandardOutput.connect(self._read)
        process.readyReadStandardError.connect(self._read)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._process_error)
        self.timeout.start()
        process.start()
        self.changed.emit()

    def _process_error(self, error):
        if error == QtCore.QProcess.FailedToStart:
            self.cancel("无法启动波形生成进程")

    def _read(self):
        if self.process is None:
            return
        self._out.extend(bytes(self.process.readAllStandardOutput()))
        self._err.extend(bytes(self.process.readAllStandardError()))
        if len(self._out) + len(self._err) > 64 * 1024 * 1024:
            self.cancel("任务输出超过 64 MiB")

    def _finished(self, code, status):
        if self.process is None:
            return
        self.timeout.stop()
        self._read()
        if self.process is None:
            return
        process, self.process = self.process, None
        process.deleteLater()
        if self._pending_revision != self.revision:
            self.changed.emit()
            return
        try:
            if code:
                raise ValueError(bytes(self._err).decode("utf-8", "replace")[-1500:] or "任务进程退出")
            response = json.loads(bytes(self._out).decode("utf-8"))
            if not response["ok"]:
                raise ValueError(response["error"])
            payload = response["result"]
            channels = {k: np.array(v, dtype=float) for k, v in payload["channels"].items()}
            t = np.arange(len(next(iter(channels.values())))) / payload["sample_rate_hz"]
            for values in (t, *channels.values()):
                values.setflags(write=False)
            self.result = WaveformResult(payload["sample_rate_hz"], t, channels, tuple(payload["warnings"]))
            self.resolved = response["resolved"]
            self.result_revision = self.revision
            self.error = ""
            self.ready.emit(self.result)
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            self.error = str(exc)
            self.failed.emit(self.error)
        self.changed.emit()

    def cancel(self, message=""):
        self.timeout.stop()
        if self.process is not None:
            process, self.process = self.process, None
            process.blockSignals(True)
            process.kill()
            process.waitForFinished(2000)
            process.deleteLater()
        if message:
            self.result_revision = -1
            self.error = message
            self.failed.emit(message)
        self.changed.emit()

    def expanded_definition(self):
        self.current_result()
        result = deepcopy(self.resolved)
        result["task_origin"] = self.definition()
        return result

    def shutdown(self):
        self._closed = True
        self.cancel()
