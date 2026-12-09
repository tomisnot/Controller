"""Embeddable waveform editor. All generation is asynchronous and hardware-free."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import sys

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from .model import (DeviceProfile, SHAPES, WaveformResult, default_definition,
                    example_script, number, script_from_definition, validate_definition)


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
    """A self-contained block with a serializable definition and explicit adoption.

    definition_changed(dict): valid editable document changed (no device effect).
    waveform_ready(object): exact preview samples generated for the current revision.
    adopted(dict): user accepted {definition, result, revision} for a host to consume.
    generation_failed(str): validation, script, or worker failure.

    API calls belong on the Qt GUI thread. Hosts can call get_definition() and
    set_definition() to drive this same editor from an AI command adapter.
    """

    definition_changed = QtCore.pyqtSignal(dict)
    waveform_ready = QtCore.pyqtSignal(object)
    adopted = QtCore.pyqtSignal(dict)
    generation_failed = QtCore.pyqtSignal(str)

    def __init__(self, profile=None, parent=None):
        super().__init__(parent)
        self.profile = profile or DeviceProfile()
        self.setObjectName("WaveformEditor")
        self.setStyleSheet(STYLE)
        self._definition = default_definition(self.profile.kind)
        self._revision = 0
        self._result_revision = -1
        self._result = None
        self._process = None
        self._loading = False
        self._draft_error = ""
        self._pending_revision = -1
        self._last_visual_mode = "basic"
        self._closed = False
        self._worker_output = bytearray()
        self._worker_error = bytearray()
        self._worker_failure = ""
        self._debounce = QtCore.QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(350)
        self._debounce.timeout.connect(self.generate_preview)
        self._timeout = QtCore.QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(8000)
        self._timeout.timeout.connect(self._timed_out)
        self._build()
        self.set_definition(self._definition)
        QtCore.QTimer.singleShot(0, self.generate_preview)

    def _build(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(12)
        head = QtWidgets.QHBoxLayout()
        titles = QtWidgets.QVBoxLayout()
        titles.addWidget(label("WAVEFORM STUDIO  /  波形工作台", "eyebrow"))
        titles.addWidget(label(self.profile.name, "sectionTitle"))
        head.addLayout(titles)
        head.addStretch()
        for text, callback in (("打开方案", self._open), ("保存方案", self._save),
                               ("导出数据", self._export)):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(callback)
            head.addWidget(button)
            if text == "导出数据":
                self.export_button = button
        root.addLayout(head)

        common = QtWidgets.QFrame()
        common.setObjectName("card")
        grid = QtWidgets.QGridLayout(common)
        self.name_edit = QtWidgets.QLineEdit()
        self.name_edit.textChanged.connect(self._edited)
        self.rate_edit = self._number_edit()
        self.duration_edit = self._number_edit()
        for col, (title, field) in enumerate((("波形名称", self.name_edit),
                                              ("采样率 · MSa/s", self.rate_edit),
                                              ("持续时间 · µs", self.duration_edit))):
            grid.addWidget(label(title, "hint"), 0, col)
            grid.addWidget(field, 1, col)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        self.carrier_edit = self._number_edit()
        self.power_edit = self._number_edit()
        if self.profile.kind == "VSG":
            for col, (title, field) in enumerate((("RF 载波 · GHz", self.carrier_edit),
                                                 ("参考功率 · dBm", self.power_edit)), 3):
                grid.addWidget(label(title, "hint"), 0, col)
                grid.addWidget(field, 1, col)
        root.addWidget(common)

        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.splitter = split
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setMinimumWidth(320)
        self.tabs.addTab(self._basic_page(), "01  基础")
        self.tabs.addTab(self._segments_page(), "02  分段")
        self.tabs.addTab(self._script_page(), "03  脚本")
        self.tabs.currentChanged.connect(self._mode_changed)
        split.addWidget(self.tabs)
        split.addWidget(self._plot_panel())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([420, 650])
        root.addWidget(split, 1)

        action = QtWidgets.QHBoxLayout()
        self.auto = QtWidgets.QCheckBox("参数自动预览")
        self.auto.setChecked(True)
        self.auto.toggled.connect(self._auto_changed)
        action.addWidget(self.auto)
        self.preview_button = QtWidgets.QPushButton("生成预览")
        self.preview_button.clicked.connect(self.generate_preview)
        action.addWidget(self.preview_button)
        self.cancel_button = QtWidgets.QPushButton("取消生成")
        self.cancel_button.clicked.connect(self.cancel_generation)
        self.cancel_button.setEnabled(False)
        action.addWidget(self.cancel_button)
        action.addStretch()
        self.adopt_button = QtWidgets.QPushButton("采用此波形")
        self.adopt_button.setObjectName("primary")
        self.adopt_button.clicked.connect(self.adopt_current)
        action.addWidget(self.adopt_button)
        root.addLayout(action)
        self.status = label("等待生成", "hint")
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.PlainText)
        self.status.setMinimumHeight(28)
        root.addWidget(self.status)

    def _number_edit(self):
        edit = QtWidgets.QLineEdit()
        edit.setMaximumWidth(180)
        edit.textChanged.connect(self._edited)
        return edit

    def _basic_page(self):
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(15, 16, 15, 16)
        hint = label("选一个形状，调整参数即可生成。", "hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form = QtWidgets.QFormLayout()
        form.setVerticalSpacing(12)
        self.shape = QtWidgets.QComboBox()
        for key, title in SHAPES.items():
            self.shape.addItem(title, key)
        self.shape.currentIndexChanged.connect(self._edited)
        form.addRow("形状", self.shape)
        self.basic_fields = {}
        self.basic_labels = {}
        fields = [("amplitude", f"峰值幅度 · {self.profile.unit}"),
                  ("frequency_hz", "频率 · MHz" if self.profile.kind == "AWG" else "基带频偏 · MHz"),
                  ("end_frequency_hz", "终止频率 · MHz"),
                  ("phase_deg", "初始相位 · °"),
                  ("offset_v", "直流偏置 · V"), ("duty", "占空比 · %"),
                  ("sigma_fraction", "高斯 σ / 时长 · %")]
        for key, title in fields:
            field = self._number_edit()
            field_label = label(title)
            self.basic_fields[key] = field
            self.basic_labels[key] = field_label
            form.addRow(field_label, field)
        layout.addLayout(form)
        explanation = ("幅度为峰值；正弦峰峰值为 2 × 幅度。\n高斯脉冲使用高斯包络乘以余弦。"
                       if self.profile.kind == "AWG" else
                       "I = A cos φ，Q = A sin φ\nRF(t) = I cos(2πf₀t) − Q sin(2πf₀t)\n"
                       "单音为旋转矢量；方波、三角波调制其包络。\nFS 为归一化满量程，功率由设备端标定。")
        text = label(explanation, "hint")
        text.setWordWrap(True)
        layout.addWidget(text)
        layout.addStretch()
        self.promote_basic = QtWidgets.QPushButton("转为可编辑脚本 →")
        self.promote_basic.clicked.connect(self.promote_to_script)
        layout.addWidget(self.promote_basic)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        return scroll

    def _segments_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        hint = label("按顺序拼接脉冲与等待段。每段使用自己的初始相位。", "hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["形状", "时长 µs", f"幅度 {self.profile.unit}",
                                             "频率 MHz", "终频 MHz", "相位 °"])
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        for col, width in enumerate((112, 76, 75, 80, 80, 70)):
            self.table.setColumnWidth(col, width)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.itemChanged.connect(self._edited)
        layout.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        for text, callback in (("＋ 添加", self.add_segment), ("复制", self.duplicate_segment),
                               ("删除", self.remove_segment), ("↑", lambda: self.move_segment(-1)),
                               ("↓", lambda: self.move_segment(1))):
            button = QtWidgets.QPushButton(text)
            button.setMinimumWidth(30)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.segment_hint = label("", "hint")
        self.segment_hint.setWordWrap(True)
        layout.addWidget(self.segment_hint)
        button = QtWidgets.QPushButton("将分段设计转为脚本 →")
        button.clicked.connect(self.promote_to_script)
        layout.addWidget(button)
        return page

    def _script_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(12, 12, 12, 12)
        hint = label("NumPy Python · 设置 samples 输出\nt / fs / duration / params 已提供，点击生成执行。", "hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.code = QtWidgets.QPlainTextEdit()
        self.code.setObjectName("code")
        self.code.setFont(QtGui.QFont("Consolas", 11))
        self.code.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.code.setMinimumHeight(160)
        self.code.textChanged.connect(self._edited)
        layout.addWidget(self.code, 1)
        layout.addWidget(label("脚本参数 · JSON", "hint"))
        self.parameters = QtWidgets.QPlainTextEdit()
        self.parameters.setFont(QtGui.QFont("Consolas", 11))
        self.parameters.setMaximumHeight(100)
        self.parameters.textChanged.connect(self._edited)
        layout.addWidget(self.parameters)
        row = QtWidgets.QHBoxLayout()
        for text, callback in (("插入高斯模板", self._template), ("从可视设计转换", self.promote_to_script)):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    def _plot_panel(self):
        panel = QtWidgets.QFrame()
        panel.setObjectName("card")
        panel.setMinimumWidth(280)
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 10)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(label("波形预览", "sectionTitle"))
        row.addStretch()
        reset = QtWidgets.QPushButton("适应视图")
        reset.clicked.connect(self._reset_view)
        row.addWidget(reset)
        layout.addLayout(row)
        self.preview_note = label("生成后可拖动缩放，双击恢复视图。", "hint")
        self.preview_note.setWordWrap(True)
        layout.addWidget(self.preview_note)
        self.time_plot = pg.PlotWidget(background="w")
        self.spectrum_plot = pg.PlotWidget(background="w")
        for plot in (self.time_plot, self.spectrum_plot):
            plot.showGrid(x=True, y=True, alpha=0.15)
            plot.setMenuEnabled(False)
            plot.setMouseEnabled(x=True, y=True)
            plot.hideButtons()
            for axis in ("left", "bottom"):
                plot.getAxis(axis).setPen("#d6dfe9")
                plot.getAxis(axis).setTextPen("#6b7b90")
        self.time_plot.setLabel("bottom", "时间", units="s")
        self.time_plot.setLabel("left", "电压" if self.profile.kind == "AWG" else "I / Q / 包络",
                                units="V" if self.profile.kind == "AWG" else None)
        self.time_plot.addLegend(offset=(10, 10), labelTextColor="#53657b")
        self.spectrum_plot.setLabel("bottom", "频率" if self.profile.kind == "AWG" else "基带频偏", units="Hz")
        self.spectrum_plot.setLabel("left", "相对幅度", units="dB")
        self.spectrum_plot.setMaximumHeight(210)
        self.spectrum_plot.setMinimumHeight(110)
        layout.addWidget(self.time_plot, 3)
        layout.addWidget(label("频谱 · Hann 窗 · 峰值归一化", "hint"))
        layout.addWidget(self.spectrum_plot, 1)
        self.metrics = label("— 个样本    /    — 峰值    /    — RMS", "metric")
        self.metrics.setWordWrap(True)
        layout.addWidget(self.metrics)
        return panel

    def get_definition(self):
        if self._draft_error:
            raise ValueError(self._draft_error)
        return deepcopy(self._definition)

    def set_definition(self, definition):
        """Replace a document through the same state path used by human edits."""
        definition = validate_definition(definition, self.profile)
        self._loading = True
        try:
            self.name_edit.setText(definition["name"])
            self.rate_edit.setText(f"{definition['sample_rate_hz'] / 1e6:.12g}")
            self.duration_edit.setText(f"{definition['duration_s'] * 1e6:.12g}")
            self.carrier_edit.setText(f"{definition['carrier_hz'] / 1e9:.12g}")
            self.power_edit.setText(f"{definition['power_dbm']:.12g}")
            self.shape.setCurrentIndex(self.shape.findData(definition["basic"]["shape"]))
            for key, edit in self.basic_fields.items():
                scale = self._basic_scale(key)
                edit.setText(f"{float(definition['basic'][key]) / scale:.12g}")
            self._fill_segments(definition["segments"])
            self.code.setPlainText(definition["script"])
            self.parameters.setPlainText(json.dumps(definition["script_params"], ensure_ascii=False, indent=2))
            self.tabs.setCurrentIndex(("basic", "segments", "script").index(definition["mode"]))
            self._definition = deepcopy(definition)
            if definition["mode"] != "script":
                self._last_visual_mode = definition["mode"]
        finally:
            self._loading = False
        self._edited()

    @staticmethod
    def _basic_scale(key):
        if key in ("frequency_hz", "end_frequency_hz"):
            return 1e6
        if key in ("duty", "sigma_fraction"):
            return 0.01
        return 1.0

    def _fill_segments(self, segments):
        self.table.setRowCount(0)
        for segment in segments:
            row = self.table.rowCount()
            self.table.insertRow(row)
            combo = QtWidgets.QComboBox()
            for key, title in SHAPES.items():
                combo.addItem(title, key)
            combo.setCurrentIndex(combo.findData(segment["shape"]))
            combo.currentIndexChanged.connect(self._edited)
            self.table.setCellWidget(row, 0, combo)
            for col, (key, scale) in enumerate((("duration_s", 1e-6), ("amplitude", 1),
                                               ("frequency_hz", 1e6), ("end_frequency_hz", 1e6),
                                               ("phase_deg", 1)), 1):
                self.table.setItem(row, col, QtWidgets.QTableWidgetItem(f"{float(segment[key]) / scale:.12g}"))

    def _read_segments(self):
        segments = []
        for row in range(self.table.rowCount()):
            segment = {"shape": self.table.cellWidget(row, 0).currentData()}
            for col, (key, scale) in enumerate((("duration_s", 1e-6), ("amplitude", 1),
                                               ("frequency_hz", 1e6), ("end_frequency_hz", 1e6),
                                               ("phase_deg", 1)), 1):
                segment[key] = number(self.table.item(row, col).text(), f"第 {row + 1} 段 {key}") * scale
            segments.append(segment)
        return segments

    def _edited(self, *_):
        if self._loading:
            return
        self._revision += 1
        self._debounce.stop()
        self._set_result_actions(False)
        self.preview_note.setText(f"当前编辑 r{self._revision} · 图中保留上次生成结果，待重新生成")
        try:
            definition = deepcopy(self._definition)
            definition.update(name=self.name_edit.text().strip(),
                              sample_rate_hz=number(self.rate_edit.text(), "采样率") * 1e6,
                              duration_s=number(self.duration_edit.text(), "持续时间") * 1e-6,
                              carrier_hz=number(self.carrier_edit.text(), "载波") * 1e9,
                              power_dbm=number(self.power_edit.text(), "功率"),
                              mode=("basic", "segments", "script")[self.tabs.currentIndex()])
            definition["basic"]["shape"] = self.shape.currentData()
            for key, edit in self.basic_fields.items():
                definition["basic"][key] = number(edit.text(), key) * self._basic_scale(key)
            definition["segments"] = self._read_segments()
            definition["script"] = self.code.toPlainText()
            definition["script_params"] = json.loads(self.parameters.toPlainText())
            if definition["mode"] == "segments":
                definition["duration_s"] = sum(s["duration_s"] for s in definition["segments"])
                blocker = QtCore.QSignalBlocker(self.duration_edit)
                self.duration_edit.setText(f"{definition['duration_s'] * 1e6:.12g}")
                del blocker
            self._definition = validate_definition(definition, self.profile)
            self._draft_error = ""
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            self._draft_error = str(exc)
            self.status.setText(f"请检查输入 · {exc}")
            return
        mode = self._definition["mode"]
        self.duration_edit.setReadOnly(mode == "segments")
        self._update_fields()
        self.segment_hint.setText(f"{len(definition['segments'])} 段 · 每段独立相位 · 等待段使用零幅度恒定电平")
        self.definition_changed.emit(self.get_definition())
        self.status.setText("方案已修改 · 脚本请点击生成预览" if mode == "script" else "方案已修改 · 等待生成预览")
        if self.auto.isChecked() and mode != "script":
            self._debounce.start()

    def _update_fields(self):
        shape = self.shape.currentData()
        visibility = {"frequency_hz": shape != "dc", "end_frequency_hz": shape == "chirp",
                      "offset_v": self.profile.kind == "AWG", "duty": shape == "square",
                      "sigma_fraction": shape == "gaussian",
                      "phase_deg": self.profile.kind == "VSG" or shape != "dc"}
        for key, visible in visibility.items():
            self.basic_fields[key].setVisible(visible)
            self.basic_labels[key].setVisible(visible)

    def _mode_changed(self, index):
        if not self._loading and index < 2:
            self._last_visual_mode = ("basic", "segments")[index]
        if not self._loading and self.splitter.width() >= 1050:
            left = 570 if index == 1 else 420
            self.splitter.setSizes([left, self.splitter.width() - left])
        self._edited()

    def _auto_changed(self, enabled):
        if enabled and not self._draft_error and self._definition["mode"] != "script":
            self._debounce.start()
        else:
            self._debounce.stop()

    def _change_segments(self, action):
        try:
            segments = self._read_segments()
            selected = max(0, self.table.currentRow())
            selected = action(segments, selected)
            self._loading = True
            try:
                self._fill_segments(segments)
                self.table.selectRow(selected)
            finally:
                self._loading = False
            self._edited()
        except (ValueError, IndexError) as exc:
            self.status.setText(str(exc))

    def add_segment(self):
        def add(segments, index):
            if len(segments) >= 200:
                raise ValueError("最多 200 个分段")
            segments.append({"shape": "dc", "duration_s": 2e-6, "amplitude": 0.0,
                             "frequency_hz": 0.0, "end_frequency_hz": 0.0, "phase_deg": 0.0})
            return len(segments) - 1
        self._change_segments(add)

    def duplicate_segment(self):
        def duplicate(segments, index):
            if len(segments) >= 200:
                raise ValueError("最多 200 个分段")
            segments.insert(index + 1, deepcopy(segments[index]))
            return index + 1
        self._change_segments(duplicate)

    def remove_segment(self):
        def remove(segments, index):
            if len(segments) == 1:
                raise ValueError("至少保留一个分段")
            segments.pop(index)
            return max(0, index - 1)
        self._change_segments(remove)

    def move_segment(self, direction):
        def move(segments, index):
            target = min(max(index + direction, 0), len(segments) - 1)
            segments[index], segments[target] = segments[target], segments[index]
            return target
        self._change_segments(move)

    def promote_to_script(self):
        try:
            definition = self.get_definition()
            if definition["mode"] == "script":
                definition["mode"] = self._last_visual_mode
            if definition["mode"] == "segments":
                definition["duration_s"] = sum(s["duration_s"] for s in definition["segments"])
            code = script_from_definition(definition)
            definition.update(mode="script", script=code)
            self.set_definition(definition)
        except ValueError as exc:
            self.status.setText(str(exc))

    def _template(self):
        definition = deepcopy(self._definition)
        definition["mode"] = "script"
        definition.update(script=example_script(self.profile.kind),
                          script_params={"amplitude": 0.7, "frequency_mhz": 1.0, "width": 0.16})
        self.set_definition(definition)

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
        if self._process is not None:
            self.status.setText("正在生成 · 新修改会在本次结束后刷新")
            return
        self._pending_revision = self._revision
        self._result_revision = -1
        self._worker_output = bytearray()
        self._worker_error = bytearray()
        self._worker_failure = ""
        self._set_result_actions(False)
        process = QtCore.QProcess(self)
        self._process = process
        process.setWorkingDirectory(str(Path(__file__).resolve().parents[2]))
        executable = Path(sys.executable)
        if executable.name.lower() == "pythonw.exe":
            executable = executable.with_name("python.exe")
        process.setProgram(str(executable))
        process.setArguments(["-m", "ctrl.waveform_editor.worker"])
        payload = json.dumps({"definition": self.get_definition(), "profile": asdict(self.profile)},
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
        process.started.connect(lambda: (process.write(payload), process.closeWriteChannel()))
        process.readyReadStandardOutput.connect(self._read_worker)
        process.readyReadStandardError.connect(self._read_worker)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._process_error)
        self.status.setText(f"正在生成 r{self._pending_revision} …")
        self.preview_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self._timeout.start()
        process.start()

    def _read_worker(self):
        process = self._process
        if process is None:
            return
        self._worker_output.extend(bytes(process.readAllStandardOutput()))
        self._worker_error.extend(bytes(process.readAllStandardError()))
        if len(self._worker_output) + len(self._worker_error) > 64 * 1024 * 1024:
            self._worker_failure = "生成输出超过 64 MiB，请减少样本数或脚本输出"
            process.kill()

    def _process_error(self, error):
        if error == QtCore.QProcess.FailedToStart:
            self._worker_failure = "无法启动波形生成进程"
            self._finished(-1, QtCore.QProcess.CrashExit)

    def _timed_out(self):
        self._worker_failure = "生成超时（8 秒），请检查脚本循环或减少计算量"
        if self._process is not None:
            self._process.kill()

    def cancel_generation(self):
        self._debounce.stop()
        if self._process is not None:
            self._worker_failure = "已取消生成"
            self._process.kill()

    def _finished(self, exit_code, exit_status):
        if self._process is None:
            return
        self._timeout.stop()
        self._read_worker()
        process = self._process
        self._process = None
        process.deleteLater()
        self.preview_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        stale = self._pending_revision != self._revision
        if stale:
            self.status.setText("旧版本结果已跳过 · 当前方案有新修改")
            if (self.auto.isChecked() and self._definition["mode"] != "script"
                    and not self._draft_error and self._worker_failure != "已取消生成"):
                self._debounce.start()
            return
        try:
            if self._worker_failure:
                raise ValueError(self._worker_failure)
            if exit_code != 0:
                raise ValueError(bytes(self._worker_error).decode("utf-8", "replace")[-1500:] or "生成进程意外退出")
            response = json.loads(bytes(self._worker_output).decode("utf-8"))
            if not response["ok"]:
                raise ValueError(response["error"])
            payload = response["result"]
            arrays = {key: np.array(values, dtype=float) for key, values in payload["channels"].items()}
            count = len(next(iter(arrays.values())))
            t = np.arange(count) / payload["sample_rate_hz"]
            for values in [t, *arrays.values()]:
                values.setflags(write=False)
            self._result = WaveformResult(payload["sample_rate_hz"], t, arrays, tuple(payload["warnings"]))
            self._result_revision = self._revision
            self._draw()
            self._set_result_actions(True)
            warnings = " · ".join(self._result.warnings)
            self.status.setText(f"生成完成 · r{self._revision}" + (f" · {warnings}" if warnings else " · 可采用或导出"))
            self.waveform_ready.emit(self._result)
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            self._fail(str(exc))

    def _fail(self, message):
        self._result_revision = -1
        self._set_result_actions(False)
        self.status.setText("生成失败 · " + message.strip().splitlines()[-1])
        self.status.setToolTip(message)
        self.preview_note.setText("当前方案生成失败 · 图中为上次成功结果")
        self.generation_failed.emit(message)

    def _draw(self):
        result = self._result
        self.time_plot.clear()
        self.spectrum_plot.clear()
        colors = {"Y": "#148f82", "I": "#148f82", "Q": "#8660c5"}
        for key, values in result.channels.items():
            self.time_plot.plot(result.time_s, values, pen=pg.mkPen(colors[key], width=1.6),
                                name=key, autoDownsample=True)
        if self.profile.kind == "VSG":
            signal = result.channels["I"] + 1j * result.channels["Q"]
            self.time_plot.plot(result.time_s, abs(signal), pen=pg.mkPen("#d4a23b", width=1.4),
                                name="|I+jQ|", autoDownsample=True)
        else:
            signal = result.channels["Y"]
        window = np.hanning(len(signal)) if len(signal) > 2 else np.ones(len(signal))
        if self.profile.kind == "AWG":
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
        self.metrics.setText(f"{len(signal):,} 样本    /    峰值 {peak:.4g} {self.profile.unit}    /    RMS {rms:.4g} {self.profile.unit}")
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
        self.adopted.emit({"definition": self.get_definition(), "result": result, "revision": self._revision})
        self.status.setText(f"已采用 r{self._revision} · {self._definition['name']}")

    def save_definition(self, path):
        data = self.get_definition()
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

    def load_definition(self, path):
        if Path(path).stat().st_size > 2 * 1024 * 1024:
            raise ValueError("方案文件超过 2 MiB")
        definition = json.loads(Path(path).read_text(encoding="utf-8"))
        self.set_definition(definition)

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
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "保存波形方案", "waveform.json", "波形方案 (*.json)")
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
        self._timeout.stop()
        if self._process is not None:
            self._process.blockSignals(True)
            self._process.kill()
            self._process.waitForFinished(2000)
            self._process.deleteLater()
            self._process = None

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)
