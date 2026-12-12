"""One QProcess bridge for waveform generation, shared by editor and tasks.

The worker protocol is JSON on stdin/stdout: {"definition", "kind"} in,
{"ok", "result", "resolved"} out. Everything else — pythonw, timeouts, output
caps, cancellation, parsing — lives here so callers only react to two signals.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

from PyQt5 import QtCore


class WorkerBridge(QtCore.QObject):
    result = QtCore.pyqtSignal(dict)
    failure = QtCore.pyqtSignal(str)

    def __init__(self, parent=None, timeout_ms=8000):
        super().__init__(parent)
        self.timeout_ms = timeout_ms
        self._process = None
        self._out = bytearray()
        self._err = bytearray()
        self._closed = False
        self.timeout = QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.setInterval(timeout_ms)
        self.timeout.timeout.connect(self._expired)

    @property
    def process(self):
        return self._process

    @property
    def running(self):
        return self._process is not None

    def start(self, definition, kind):
        if self._closed or self._process is not None:
            return False
        self._out, self._err = bytearray(), bytearray()
        process = QtCore.QProcess(self)
        self._process = process
        process.setWorkingDirectory(str(Path(__file__).resolve().parents[2]))
        executable = Path(sys.executable)
        if executable.name.lower() == "pythonw.exe":
            executable = executable.with_name("python.exe")
        process.setProgram(str(executable))
        process.setArguments(["-m", "ctrl.waveform_editor.worker"])
        payload = json.dumps({"definition": definition, "kind": kind},
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
        process.started.connect(lambda: (process.write(payload), process.closeWriteChannel()))
        process.readyReadStandardOutput.connect(self._read)
        process.readyReadStandardError.connect(self._read)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._error)
        self.timeout.start()
        process.start()
        return True

    def cancel(self, message=""):
        self.timeout.stop()
        if self._process is not None:
            process, self._process = self._process, None
            process.blockSignals(True)
            process.kill()
            process.waitForFinished(2000)
            process.deleteLater()
        if message:
            self.failure.emit(str(message))

    def shutdown(self):
        self._closed = True
        self.cancel()

    def _expired(self):
        self.cancel(f"生成超时（{self.timeout_ms // 1000} 秒），请检查脚本循环或减少计算量")

    def _error(self, error):
        if error == QtCore.QProcess.FailedToStart:
            self.cancel("无法启动波形生成进程")

    def _read(self):
        if self._process is None:
            return
        self._out.extend(bytes(self._process.readAllStandardOutput()))
        self._err.extend(bytes(self._process.readAllStandardError()))
        if len(self._out) + len(self._err) > 64 * 1024 * 1024:
            self.cancel("生成输出超过 64 MiB，请减少样本数或脚本输出")

    def _finished(self, code, status):
        if self._process is None:
            return
        self.timeout.stop()
        self._read()
        process, self._process = self._process, None
        process.deleteLater()
        try:
            if code != 0:
                detail = bytes(self._err).decode("utf-8", "replace")[-1500:]
                raise ValueError(detail or "生成进程意外退出")
            response = json.loads(bytes(self._out).decode("utf-8"))
            if not response.get("ok"):
                raise ValueError(response.get("error", "生成失败"))
            self.result.emit(response)
        except (ValueError, KeyError, TypeError) as exc:
            self.failure.emit(str(exc))
