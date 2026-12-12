"""The minimal page: one frame per task, rendered from the device definitions.

A task owns one parameter set and produces waveforms for its channels; channels
are outputs, not parameter owners. The visual code is the tuned device-block
presentation; keep it as is.
"""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from .fields import field_row, make_field

CHANNEL_COLORS = ("#2f6fd0", "#e07b39", "#2f9e6b", "#a855f7", "#d9467a", "#0f9aa8")


class ClickLabel(QtWidgets.QLabel):
    """A task name that is the only way into the task dialog."""

    clicked = QtCore.pyqtSignal()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class TaskFrame(QtWidgets.QFrame):
    """One task instance: dashed border, channel badges, one parameter set."""

    clicked = QtCore.pyqtSignal()
    edited = QtCore.pyqtSignal(bool)   # commit now

    def __init__(self, channels, task, parameters, colors, parent=None):
        super().__init__(parent)
        color = colors.get(channels[0], CHANNEL_COLORS[0])
        self.setObjectName("waveformGroupCard")
        self.setCursor(QtCore.Qt.ArrowCursor)
        self.setStyleSheet(
            f"QFrame#waveformGroupCard {{ border: 2px dashed {color}; border-radius: 6px;"
            f" background: #ffffff; }}")
        self.channels = list(channels)
        self.task = task
        self.fields = {}
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(9, 6, 9, 7)
        root.setSpacing(4)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        badges = QtWidgets.QHBoxLayout()
        badges.setSpacing(2)
        self.badges = []
        for channel in channels:
            badge = QtWidgets.QLabel(str(channel))
            badge.setObjectName("waveformChannelCount")
            badge.setStyleSheet(
                f"background: {colors.get(channel, CHANNEL_COLORS[0])}; color: white;"
                f" border-radius: 3px; padding: 1px 5px;")
            badge.setFixedSize(22, 18)
            badge.setAlignment(QtCore.Qt.AlignCenter)
            badge.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
            badges.addWidget(badge)
            self.badges.append(badge)
        head.addLayout(badges)
        name = ClickLabel(task.meta.get("name") or "任务")
        name.setObjectName("waveformTaskName")
        name.setStyleSheet("color:#2f6fd0; font-weight:600; font-size:14px;")
        name.setCursor(QtCore.Qt.PointingHandCursor)
        name.clicked.connect(self.clicked.emit)
        self.name = name
        head.addWidget(name, 1, QtCore.Qt.AlignVCenter)
        head.addStretch(0)
        root.addLayout(head)
        column = QtWidgets.QVBoxLayout()
        column.setSpacing(1)
        for field in task.meta.get("parameters") or []:
            key = field["key"]
            widget = make_field(field, parameters.get(key, field.get("default")))
            if isinstance(widget, QtWidgets.QCheckBox):
                widget.toggled.connect(lambda *_a: self.edited.emit(True))
            elif isinstance(widget, QtWidgets.QComboBox):
                widget.currentIndexChanged.connect(lambda *_a: self.edited.emit(True))
            else:
                widget.setMaximumWidth(90)
                widget.textEdited.connect(lambda *_a: self.edited.emit(False))
                widget.returnPressed.connect(lambda: self.edited.emit(True))
            widget.installEventFilter(parent)
            column.addLayout(field_row(field, widget, transparent=True))
            self.fields[key] = widget
        root.addLayout(column)


class MinimalPage(QtWidgets.QWidget):
    """The task frames of one device; the host renders and owns the data."""

    taskRequested = QtCore.pyqtSignal(list)

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self.owner = owner
        self.cards = []
        self.fields = {}
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.groups_layout = layout

    def refresh(self):
        while self.groups_layout.count():
            item = self.groups_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.cards = []
        self.fields = {}
        groups = self.owner._groups()
        for _group, channels in groups:
            definition = self.owner._definitions.get(channels[0]) or {}
            task = self.owner._task((definition.get("task") or {}).get("source"))
            if task is None:
                continue
            card = TaskFrame(channels, task, self.owner._group_parameters(channels),
                             self.owner._colors, self.owner)
            card.clicked.connect(lambda members=tuple(channels): self.taskRequested.emit(list(members)))
            card.edited.connect(self.owner._task_edited)
            self.groups_layout.addWidget(card)
            self.cards.append(card)
        if not groups:
            placeholder = QtWidgets.QLabel("点击上方空通道选择任务")
            placeholder.setStyleSheet("color:#8b93a1; padding:4px;")
            self.groups_layout.addWidget(placeholder)
