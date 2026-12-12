"""Shared base for the waveform editor: state, generation and file IO.

The widget tree belongs to the subclass (``WaveformWorkbench``); this base only
keeps the serializable definition, the one generation pipeline and the file
actions. All generation is asynchronous and hardware-free.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import numpy as np
from PyQt5 import QtCore, QtWidgets
import pyqtgraph as pg

from .model import WaveformResult, default_definition, unit_of
from .worker_bridge import WorkerBridge


STYLE = """
QWidget#WaveformEditor { background: #f4f7fb; color: #22324a; }
QLabel { color: #344660; }
QLabel#eyebrow { color: #168779; font-size: 12px; font-weight: 700; }
QLabel#sectionTitle { color: #172b45; font-size: 19px; font-weight: 600; }
QLabel#hint { color: #728097; font-size: 12px; }
QLabel#metric { color: #1a354e; font-size: 15px; font-weight: 600; padding: 8px; }
QFrame#card { background: white; border: 1px solid #e1e7ef; border-radius: 8px; }
QLineEdit, QComboBox, QTableWidget, QPlainTextEdit {
    color: #263b54; background: white; border: 1px solid #d4deea;
    border-radius: 4px; padding: 5px; selection-background-color: #c6eee7;
}
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid #168779; }
QLineEdit:read-only { background: #eff3f8; color: #728097; }
QPushButton { color: #314761; background: white; border: 1px solid #d4deea;
    border-radius: 5px; padding: 7px 12px; }
QPushButton:hover { background: #eaf5f3; border-color: #64b4a8; }
QPushButton:disabled { color: #a5afbd; background: #f1f4f8; }
QPushButton#primary { background: #148577; color: white; border-color: #148577; font-weight: 600; }
QPushButton#primary:hover { background: #106e63; }
QPushButton#primary:disabled { background: #b7d8d2; border-color: #b7d8d2; }
QTabWidget::pane { background: white; border: 1px solid #e1e7ef; border-radius: 6px; }
QTabBar::tab { background: #eaf0f6; color: #67768b; padding: 10px 15px; }
QTabBar::tab:selected { background: white; color: #117f72; border-bottom: 2px solid #168779; }
QHeaderView::section { background: #eef3f8; color: #51647b; border: 0; padding: 7px; }
QTableWidget { gridline-color: #e6ebf2; }
QScrollArea { background: transparent; border: 0; }
QSplitter::handle { background: #e4eaf2; width: 2px; height: 2px; }
QPlainTextEdit#code { background: #17283d; color: #d3e9e8; border: 0; padding: 10px; }
QToolTip { color: #22324a; background: white; border: 1px solid #d4deea; }
"""


def label(text, name=None):
    widget = QtWidgets.QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


class WaveformEditor(QtWidgets.QWidget):
    """Serializable definition, generation and adoption; the view is a subclass job.

    definition_changed(dict): valid editable document changed (no device effect).
    waveform_ready(object): exact preview samples generated for the current revision.
    adopted(dict): user accepted {definition, result, revision} for a host to consume.
    generation_failed(str): validation, script, or worker failure.
    """

    definition_changed = QtCore.pyqtSignal(dict)
    waveform_ready = QtCore.pyqtSignal(object)
    adopted = QtCore.pyqtSignal(dict)
    generation_failed = QtCore.pyqtSignal(str)

    def __init__(self, kind="AWG", parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setObjectName("WaveformEditor")
        self.setStyleSheet(STYLE)
        self._definition = default_definition(self.kind)
        self._revision = 0
        self._result_revision = -1
        self._result = None
        self._pending_revision = -1
        self._loading = False
        self._draft_error = ""
        self._closed = False
        self._bridge = WorkerBridge(self)
        self._bridge.result.connect(self._generated)
        self._bridge.failure.connect(self._failed)
        self._debounce = QtCore.QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(350)
        self._debounce.timeout.connect(self.generate_preview)
        self._build()
        self.set_definition(self._definition)
        QtCore.QTimer.singleShot(0, self.generate_preview)

    @property
    def _process(self):
        return self._bridge.process

    def _build(self):
        raise NotImplementedError

    def get_definition(self):
        if self._draft_error:
            raise ValueError(self._draft_error)
        return deepcopy(self._definition)

    def _set_result_actions(self, enabled):
        self.adopt_button.setEnabled(enabled)
        self.export_button.setEnabled(enabled)

    def generate_preview(self):
        if self._closed:
            return
        self._debounce.stop()
        if self._draft_error:
            self._fail(self._draft_error)
            return
        if self._bridge.running:
            self.status.setText("正在生成 · 新修改会在本次结束后刷新")
            return
        self._pending_revision = self._revision
        self._result_revision = -1
        self._set_result_actions(False)
        self.status.setText(f"正在生成 r{self._pending_revision} …")
        self.preview_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        if not self._bridge.start(self.get_definition(), self.kind):
            self._fail("无法启动波形生成进程")

    def cancel_generation(self):
        self._debounce.stop()
        if self._bridge.running:
            self._bridge.cancel("已取消生成")

    def _stale(self):
        if self._pending_revision == self._revision:
            return False
        self.status.setText("旧版本结果已跳过 · 当前方案有新修改")
        if (self.auto.isChecked() and self._definition["mode"] != "script"
                and not self._draft_error):
            self._debounce.start()
        return True

    def _generated(self, response):
        self.preview_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        if self._stale():
            return
        try:
            payload = response["result"]
            arrays = {key: np.array(values, dtype=float) for key, values in payload["channels"].items()}
            count = len(next(iter(arrays.values())))
            time_s = np.arange(count) / payload["sample_rate_hz"]
            for values in [time_s, *arrays.values()]:
                values.setflags(write=False)
            self._result = WaveformResult(payload["sample_rate_hz"], time_s, arrays,
                                          tuple(payload["warnings"]))
            self._result_revision = self._revision
            self._draw()
            self._set_result_actions(True)
            warnings = " · ".join(self._result.warnings)
            self.status.setText(f"生成完成 · r{self._revision}"
                                + (f" · {warnings}" if warnings else " · 可采用或导出"))
            self.waveform_ready.emit(self._result)
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            self._fail(str(exc))

    def _failed(self, message):
        self.preview_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        if self._stale():
            return
        self._fail(message)

    def _fail(self, message):
        self._result_revision = -1
        self._set_result_actions(False)
        self.status.setText("生成失败 · " + message.strip().splitlines()[-1])
        self.status.setToolTip(message)
        self.preview_note.setText("当前方案生成失败 · 图中为上次成功结果")
        self.generation_failed.emit(message)

    def _auto_changed(self, enabled):
        if enabled and not self._draft_error and self._definition["mode"] != "script":
            self._debounce.start()
        else:
            self._debounce.stop()

    def _draw(self):
        result = self._result
        self.time_plot.clear()
        self.spectrum_plot.clear()
        colors = {"Y": "#148f82", "I": "#148f82", "Q": "#8660c5"}
        for key, values in result.channels.items():
            self.time_plot.plot(result.time_s, values, pen=pg.mkPen(colors[key], width=1.6),
                                name=key, autoDownsample=True)
        if self.kind == "VSG":
            signal = result.channels["I"] + 1j * result.channels["Q"]
            self.time_plot.plot(result.time_s, abs(signal), pen=pg.mkPen("#d4a23b", width=1.4),
                                name="|I+jQ|", autoDownsample=True)
        else:
            signal = result.channels["Y"]
        window = np.hanning(len(signal)) if len(signal) > 2 else np.ones(len(signal))
        if self.kind == "AWG":
            spectrum = np.abs(np.fft.rfft(signal * window))
            frequency = np.fft.rfftfreq(len(signal), 1 / result.sample_rate_hz)
        else:
            spectrum = np.fft.fftshift(np.abs(np.fft.fft(signal * window)))
            frequency = np.fft.fftshift(np.fft.fftfreq(len(signal), 1 / result.sample_rate_hz))
        maximum = np.max(spectrum)
        db = 20 * np.log10(np.maximum(spectrum / maximum, 1e-6)) if maximum > 0 else np.full(len(spectrum), -120.)
        self.spectrum_plot.plot(frequency, db, pen=pg.mkPen("#5485b8", width=1.3),
                                autoDownsample=True)
        self.spectrum_plot.setYRange(-100, 3)
        peak = float(np.max(np.abs(signal)))
        rms = float(np.sqrt(np.mean(np.abs(signal) ** 2)))
        unit = unit_of(self.kind)
        self.metrics.setText(f"{len(signal):,} 样本    /    峰值 {peak:.4g} {unit}    /    RMS {rms:.4g} {unit}")
        self.preview_note.setText(f"当前方案 r{self._revision} · {result.duration_s * 1e6:.6g} µs · {result.sample_rate_hz / 1e6:g} MSa/s")
        self._reset_view()

    def _reset_view(self):
        self.time_plot.enableAutoRange()
        self.spectrum_plot.enableAutoRange(axis="x")

    def current_result(self):
        if self._result is None or self._result_revision != self._revision or self._draft_error:
            raise ValueError("请先生成当前版本的波形")
        return self._result

    def adopt_current(self):
        result = self.current_result()
        self.adopted.emit({"definition": self.get_definition(), "result": result,
                           "revision": self._revision})
        self.status.setText(f"已采用 r{self._revision} · {self._definition['name']}")

    def save_definition(self, path):
        data = self.get_definition()
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False),
                              encoding="utf-8")

    def load_definition(self, path):
        if Path(path).stat().st_size > 2 * 1024 * 1024:
            raise ValueError("方案文件超过 2 MiB")
        self.set_definition(json.loads(Path(path).read_text(encoding="utf-8")))

    def export_samples(self, path):
        result = self.current_result().to_waveform(self.get_definition())
        path = Path(path)
        if path.suffix.lower() == ".npz":
            np.savez_compressed(path, time_s=result.time_s, **result.channels,
                                sample_rate_hz=result.sample_rate_hz,
                                definition_json=result.definition_json)
        elif path.suffix.lower() == ".csv":
            keys = list(result.channels)
            np.savetxt(path, np.column_stack([result.time_s] + [result.channels[key] for key in keys]),
                       delimiter=",", header=",".join(["time_s"] + keys), comments="", fmt="%.17g")
        else:
            raise ValueError("数据文件扩展名应为 .csv 或 .npz")

    def _file_action(self, action):
        try:
            action()
        except (ValueError, OSError, TypeError, KeyError) as exc:
            self.status.setText(str(exc))

    def _open(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "打开波形方案", "", "波形方案 (*.json)")
        if path:
            self._file_action(lambda: self.load_definition(path))

    def _save(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "保存波形方案", "waveform.json",
                                                        "波形方案 (*.json)")
        if path:
            self._file_action(lambda: self.save_definition(path))

    def _export(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "导出当前采样数据", "waveform.npz",
                                                        "NumPy 数据 (*.npz);;CSV 数据 (*.csv)")
        if path:
            self._file_action(lambda: self.export_samples(path))

    def shutdown(self):
        self._closed = True
        self._debounce.stop()
        self._bridge.shutdown()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)
