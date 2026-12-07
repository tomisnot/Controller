"""Demo block for the console's complex devices (the device owns what is inside)."""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from ctrl.device_blocks import ComplexBlock, device_id, device_label


class WaveformBlock(ComplexBlock):
    """A compact task block: the device decides what to show and what it submits."""

    def __init__(self, device, ports=None, parent=None):
        super().__init__(device, None, parent, placeholder=False)
        self.ports = ports
        box = self.layout()
        task = QtWidgets.QPushButton("任务 example.aom_tone · v1")
        task.setObjectName("deviceBlockLink")
        task.setCursor(QtCore.Qt.PointingHandCursor)
        task.setFlat(True)
        task.clicked.connect(lambda: self.editRequested.emit(device_id(self.device)))
        box.addWidget(task)
        row = QtWidgets.QHBoxLayout()
        self.fields = {}
        for key, label, unit, value in (("amplitude", "幅度", "V", "0.6"),
                                        ("frequency", "频率", "MHz", "1.0")):
            row.addWidget(QtWidgets.QLabel(label))
            field = QtWidgets.QLineEdit(value)
            field.setObjectName("deviceBlockField")
            field.setFixedWidth(58)
            field.textEdited.connect(
                lambda text, key=key: self.draftChanged.emit(device_id(self.device), key, text))
            field.editingFinished.connect(
                lambda key=key, box=field: self._commit(key, box))
            row.addWidget(field)
            row.addWidget(QtWidgets.QLabel(unit))
            self.fields[key] = field
        box.addLayout(row)

    def _commit(self, key, field):
        try:
            value = float(field.text())
        except ValueError:
            return
        self.values[key] = value
        self.changed.emit(device_id(self.device), key, value)


def build_block(device, ports=None, parent=None):
    """The entry the registry points at; the host calls it with the device record."""
    block = WaveformBlock(device, ports, parent)
    block.setToolTip(device_label(device))
    return block
