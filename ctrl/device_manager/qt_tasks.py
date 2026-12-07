"""Small Qt helpers shared by the panel and the service client (no window)."""
from __future__ import annotations

import json

from PyQt5 import QtCore


def text_value(value):
    if value is None:
        return "—"
    if type(value) is float:
        return f"{value:.8g}"
    return json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value


class Signals(QtCore.QObject):
    done = QtCore.pyqtSignal(str, object, object)


class Task(QtCore.QRunnable):
    def __init__(self, task_id, fn):
        super().__init__()
        self.task_id, self.fn, self.signals = task_id, fn, Signals()

    def run(self):
        try:
            value, error = self.fn(), None
        except Exception as exc:
            value, error = None, exc
        try:
            self.signals.done.emit(self.task_id, value, error)
        except RuntimeError:
            pass
