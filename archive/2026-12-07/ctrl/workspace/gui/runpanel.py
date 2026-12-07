"""The run panel: one plan, resolved, plus what the run reports back.

The panel is a reader. It shows the points a policy will produce, which devices must
be reconfigured and which of them can report readiness, what the run costs as far as
anyone knows, and what each device reported when a stop was asked for. It never
decides any of that.
"""

from __future__ import annotations

from PyQt5 import QtCore, QtGui, QtWidgets

from ..contracts import GATE_SILENT, OUTCOME_NOT_OURS, OUTCOME_UNCONFIRMED
from . import theme


def _item(text, colour=None, tooltip=""):
    item = QtWidgets.QTableWidgetItem(text)
    item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
    if colour:
        item.setForeground(QtGui.QColor(colour))
    if tooltip:
        item.setToolTip(tooltip)
    return item


def _value_text(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _table(headers, widths=None):
    table = QtWidgets.QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    table.setAlternatingRowColors(False)
    table.horizontalHeader().setStretchLastSection(True)
    if widths:
        for index, width in enumerate(widths):
            table.setColumnWidth(index, width)
    return table


class RunPanel(QtWidgets.QWidget):
    """Plan on the left of the story, run facts on the right."""

    submitRequested = QtCore.pyqtSignal()
    stopRequested = QtCore.pyqtSignal(str)
    advanceRequested = QtCore.pyqtSignal()
    finishRequested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(5)

        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("运行编排")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        self.name = QtWidgets.QLabel("")
        head.addWidget(self.name)
        self.origin = QtWidgets.QLabel("")
        self.origin.setObjectName("faint")
        head.addWidget(self.origin)
        head.addStretch(1)
        self.submit = QtWidgets.QPushButton("提交运行")
        self.submit.setObjectName("primary")
        self.submit.setToolTip("冻结当前方案修订，按这份编排跑；运行期面板锁定")
        self.submit.clicked.connect(self.submitRequested.emit)
        head.addWidget(self.submit)
        self.advance = QtWidgets.QPushButton("模拟推进")
        self.advance.setToolTip("界面原型用：按执行层会报的状态推进一格，不驱动任何设备")
        self.advance.clicked.connect(self.advanceRequested.emit)
        head.addWidget(self.advance)
        self.finish = QtWidgets.QPushButton("结束并解锁")
        self.finish.setToolTip("运行层回报结束时使用；原型里也可手动解锁")
        self.finish.clicked.connect(self.finishRequested.emit)
        head.addWidget(self.finish)
        layout.addLayout(head)

        self.summary = QtWidgets.QLabel("")
        self.summary.setObjectName("faint")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        top = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        left = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.axes = _table(["目标", "取值", "物理量"], [300, 150, 240])
        self.axes.setMinimumHeight(112)
        left.addWidget(self.axes)
        self.preview = _table(["点"], [60])
        self.preview.setMinimumHeight(140)
        left.addWidget(self.preview)
        left.setSizes([100, 180])
        top.addWidget(left)
        self.gate = _table(["门控设备", "为什么在门控", "能否上报就绪", "说明"],
                           [170, 200, 150, 250])
        self.gate.setMinimumHeight(140)
        top.addWidget(self.gate)
        top.setSizes([560, 900])
        self.splitter.addWidget(top)

        bottom = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.outcomes = _table(["设备", "结局", "时刻", "证据"], [220, 120, 120, 320])
        bottom.addWidget(self.outcomes)
        self.diagnostics = QtWidgets.QListWidget()
        self.diagnostics.setWordWrap(True)
        bottom.addWidget(self.diagnostics)
        bottom.setSizes([700, 480])
        self.splitter.addWidget(bottom)
        self.splitter.setSizes([340, 200])
        layout.addWidget(self.splitter, 1)

    # ------------------------------------------------------------------ plan
    def show_plan(self, resolved, state=None):
        self.name.setText(resolved["name"])
        self.origin.setText(f"出处：{resolved['origin']}" if resolved["origin"]
                            else "出处：未指定")
        cost = resolved["cost"]
        self.summary.setText(self._summary_text(resolved, cost))
        self.summary.setToolTip(self._preview_tooltip(resolved))

        self.axes.setRowCount(len(resolved["axes"]))
        for row, axis in enumerate(resolved["axes"]):
            self.axes.setItem(row, 0, _item(axis["path"],
                                            None if axis["ok"] else theme.SEVERITY_COLOR["error"]))
            self.axes.setItem(row, 1, _item(axis["values_text"]))
            self.axes.setItem(row, 2, _item(axis["label"] if axis["ok"] else axis["note"],
                                            None if axis["ok"] else theme.MUTED))

        self.gate.setRowCount(len(resolved["gate"]))
        for row, item in enumerate(resolved["gate"]):
            if item["state"] == GATE_SILENT:
                colour = theme.SEVERITY_COLOR["warning"]
                can = "不能（没有状态源）"
            elif item["state"] == "reports":
                colour = theme.MUTED
                can = "能"
            else:
                colour = theme.MUTED
                can = "未知"
            self.gate.setItem(row, 0, _item(item["name"], colour, item["device"]))
            self.gate.setItem(row, 1, _item(item["reason"]))
            self.gate.setItem(row, 2, _item(can, colour))
            self.gate.setItem(row, 3, _item(item["note"], colour))

        self._show_diagnostics(resolved["diagnostics"])
        self._show_preview(resolved)
        self.show_run(state)
        self._fill_outcomes(state)

    def _show_preview(self, resolved):
        """The first points, one column per axis: what "第 37 点" would actually be."""
        paths = [axis["path"] for axis in resolved["axes"] if axis["ok"]]
        labels = [axis["label"] for axis in resolved["axes"] if axis["ok"]]
        headers = ["点"] + labels
        self.preview.setColumnCount(len(headers))
        self.preview.setHorizontalHeaderLabels(headers)
        self.preview.horizontalHeader().setStretchLastSection(False)
        self.preview.setColumnWidth(0, 50)
        for column in range(1, len(headers)):
            self.preview.setColumnWidth(column, 140)
        rows = resolved["preview"]
        self.preview.setRowCount(len(rows))
        for row, entry in enumerate(rows):
            values = dict(entry["values"])
            self.preview.setItem(row, 0, _item(str(entry["index"])))
            for column, path in enumerate(paths, start=1):
                self.preview.setItem(row, column, _item(_value_text(values.get(path))))
        if not rows:
            self.preview.setRowCount(1)
            self.preview.setItem(0, 0, _item("点数不定，没有预览"))

    @staticmethod
    def _summary_text(resolved, cost):
        parts = [resolved["point_text"]]
        play = f"播放 {cost['playback_text']} / 次"
        if cost["iterations"] > 1:
            play += f" × {cost['iterations']} = {cost['play_total_text']}"
        parts.append(play)
        prepare = f"准备 {cost['prepare_text']}"
        if cost["prepare_source"] not in ("未知",):
            prepare += f"（{cost['prepare_source']}）"
        parts.append(prepare)
        parts.append(f"每点 {cost['per_point_text']}")
        if cost["total_ns"] is None:
            text = "总时长 未知"
            if cost["lower_text"]:
                text += f"（下界 {cost['lower_text']}，只算播放）"
        else:
            text = f"总时长 {cost['total_text']}"
        parts.append(text)
        parts.append(f"中断处置：{resolved['preempt_text']}")
        return " · ".join(parts)

    @staticmethod
    def _preview_tooltip(resolved):
        if not resolved["preview"]:
            return "点数不定，没有点预览"
        labels = {item["path"]: item["label"] for item in resolved["targets"]}
        lines = ["前几个点："]
        for entry in resolved["preview"]:
            cells = "，".join(f"{labels.get(path, path)}={value}"
                             for path, value in entry["values"])
            lines.append(f"  第 {entry['index']} 点：{cells}")
        return "\n".join(lines)

    def _show_diagnostics(self, items):
        self.diagnostics.clear()
        if not items:
            entry = QtWidgets.QListWidgetItem("没有诊断项")
            entry.setForeground(QtGui.QColor(theme.FAINT))
            self.diagnostics.addItem(entry)
            return
        for item in items:
            label = {"error": "错误", "warning": "警告", "info": "提示"}.get(
                item["severity"], item["severity"])
            entry = QtWidgets.QListWidgetItem(f"[{label}] {item['message']}")
            entry.setToolTip(item.get("path", ""))
            entry.setForeground(QtGui.QColor(
                theme.SEVERITY_COLOR.get(item["severity"], theme.MUTED)))
            self.diagnostics.addItem(entry)

    # ------------------------------------------------------------------- run
    def show_run(self, state=None):
        running = bool(state and state.locked)
        finished = bool(state and state.phase == "finished")
        self.submit.setEnabled(not running)
        self.advance.setEnabled(running)
        self.finish.setEnabled(running or finished)
        if state is None:
            return
        if running:
            self.name.setToolTip(state.lock_reason())
        else:
            self.name.setToolTip("")

    def _fill_outcomes(self, state):
        outcomes = list(state.outcomes) if state else []
        self.outcomes.setRowCount(len(outcomes))
        for row, item in enumerate(outcomes):
            colour = {OUTCOME_NOT_OURS: theme.SEVERITY_COLOR["info"],
                      OUTCOME_UNCONFIRMED: theme.FAINT}.get(item.result, theme.MUTED)
            self.outcomes.setItem(row, 0, _item(item.device))
            self.outcomes.setItem(row, 1, _item(item.text, colour))
            self.outcomes.setItem(row, 2, _item(item.at or "—"))
            self.outcomes.setItem(row, 3, _item(item.evidence or
                                                ("尚未回报" if not item.confirmed else "")))
