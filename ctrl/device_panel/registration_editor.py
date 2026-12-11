"""Registration editor: every field is built from its key and filled from its value."""
from __future__ import annotations

from copy import deepcopy

from PyQt5 import QtCore, QtGui, QtWidgets

from ctrl.device_manager.addressing import transport_catalog
from ctrl.device_manager.catalog import PORT_KINDS

DEVICE_KINDS = (("simple", "简单"), ("complex", "复杂"),
                ("independent", "独立"), ("timing", "时序"))
UNIT_CHOICES = ("", "Hz", "s", "V", "A", "dBm", "rad", "×", "FS", "Vpp", "Sa/s")

PARAMETER_KINDS = ("number", "integer", "boolean", "string", "samples")
PARAMETER_WIDGETS = (("", "自动"), ("line", "单行"), ("scientific", "数值"),
                     ("combo", "下拉"), ("multiline", "多行"),
                     ("richtext", "富文本"), ("color", "颜色"))
DIRECTIONS = ("in", "out", "inout")
IDENTITIES = (("manual", "人工登记"), ("endpoint_only", "仅端点"), ("reported", "设备自报"))


def row_spec(row):
    """A demo row as a spec-shaped dict, so the editor has something to edit."""
    parameters = {}
    for item in row.get("parameters") or []:
        parameters[item["key"]] = {"label": item.get("label", item["key"]),
                                     "kind": "number", "unit": item.get("unit", ""),
                                     "minimum": item.get("minimum"),
                                     "maximum": item.get("maximum"), "writable": True}
    address = str(row.get("address", ""))
    transport = "sim" if address.startswith("demo://") else "none"
    name = address.split("://", 1)[1] if "://" in address else row["id"]
    return {"id": row["id"], "label": row.get("name", row["id"]),
            "category": row.get("category", "未分类"), "kind": row.get("kind", "simple"),
            "simulated": True, "identity": {"kind": "manual"},
            "endpoint": {"transport": transport, "name": name},
            "driver": row.get("driver", ""),
            "parameters": parameters, "channels": row.get("channels") or {},
            "actions": row.get("actions") or {}, "settings": row.get("settings") or {}}


def _number(text, integer=False):
    text = (text or "").strip()
    if not text:
        return None
    value = float(text)
    return int(value) if integer and value.is_integer() else value


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class ScalarEditor(QtWidgets.QWidget):
    """One key, one control: bool -> checkbox, number -> line edit, enum -> combo."""

    def __init__(self, value, *, key="", choices=(), integer=False, text=False, parent=None):
        super().__init__(parent)
        self.key, self.integer, self.text = key, integer, text
        self.choices_data = []
        box = QtWidgets.QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        if isinstance(value, bool):
            self.widget = QtWidgets.QCheckBox()
            self.widget.setChecked(value)
        elif choices:
            self.widget = QtWidgets.QComboBox()
            self.choices_data = [item for item, _ in choices]
            self.widget.addItems([label for _, label in choices])
            self.widget.setCurrentIndex(
                max(0, self.choices_data.index(value)) if value in self.choices_data else 0)
        else:
            self.widget = QtWidgets.QLineEdit(_text(value))
            if integer:
                self.widget.setValidator(QtGui.QIntValidator(-10 ** 9, 10 ** 9, self))
            elif not text and (isinstance(value, (int, float)) or value is None):
                self.widget.setValidator(QtGui.QDoubleValidator(-1e12, 1e12, 6, self))
        self.widget.setMinimumWidth(150)
        box.addWidget(self.widget)
        box.addStretch(1)

    def value(self):
        if isinstance(self.widget, QtWidgets.QCheckBox):
            return self.widget.isChecked()
        if isinstance(self.widget, QtWidgets.QComboBox):
            return (self.choices_data[self.widget.currentIndex()]
                    if self.choices_data else self.widget.currentText())
        raw = self.widget.text()
        if self.text:
            return raw.strip()
        if raw.strip() == "" and not isinstance(self.widget.validator(), QtGui.QIntValidator):
            return ""
        try:
            return _number(raw, self.integer)
        except ValueError:
            return raw


class DictEditor(QtWidgets.QWidget):
    """A dict is a group of rows; each row is built from the key and its value."""

    def __init__(self, value, *, enums=None, parent=None):
        super().__init__(parent)
        self.fields = {}
        self.enums = enums or {}
        box = QtWidgets.QFormLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        for key, item in value.items():
            editor = self._editor(key, item)
            box.addRow(key, editor)
            self.fields[key] = editor

    def _editor(self, key, item):
        choices = self.enums.get(key)
        if isinstance(item, dict):
            return DictEditor(item, enums=self.enums)
        return ScalarEditor(item, key=key, choices=choices or (), text=isinstance(item, str),
                           integer=isinstance(item, int) and not isinstance(item, bool))

    def value(self):
        return {key: editor.value() for key, editor in self.fields.items()}


class ParametersTable(QtWidgets.QWidget):
    """Parameters: key/label/kind/unit/range/writable, one row each."""

    COLUMNS = ("键", "名称", "类型", "单位", "下限", "上限", "可写", "控件")

    def __init__(self, parameters, parent=None):
        super().__init__(parent)
        self.table = QtWidgets.QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(110)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.table)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("＋ 参数")
        add.clicked.connect(lambda: self.add_row("", {}))
        remove = QtWidgets.QPushButton("－ 选中")
        remove.clicked.connect(self.remove_row)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        box.addLayout(row)
        for key, item in parameters.items():
            self.add_row(key, item)

    def add_row(self, key, item):
        row = self.table.rowCount()
        self.table.insertRow(row)
        cells = (key, item.get("label", ""), item.get("kind", "number"), item.get("unit", ""),
                 _text(item.get("minimum")), _text(item.get("maximum")),
                 "1" if item.get("writable", True) else "0")
        for column, value in enumerate(cells):
            self.table.setItem(row, column, QtWidgets.QTableWidgetItem(value))
        self.table.setCellWidget(row, 2, self._combo(PARAMETER_KINDS, cells[2]))
        unit_combo = self._combo(UNIT_CHOICES, cells[3])
        if cells[3] and unit_combo.currentText() != cells[3]:
            unit_combo.addItem(cells[3])
            unit_combo.setCurrentText(cells[3])
        unit_combo.currentTextChanged.connect(
            lambda text, row=row: self._set_cell(row, 3, text))
        self.table.setCellWidget(row, 3, unit_combo)
        widget_combo = QtWidgets.QComboBox()
        for value, caption in PARAMETER_WIDGETS:
            widget_combo.addItem(caption, value)
        saved = str(item.get("widget") or "")
        widget_combo.setCurrentIndex(max(0, [value for value, _ in PARAMETER_WIDGETS].index(saved)
                                         if saved in [value for value, _ in PARAMETER_WIDGETS] else 0))
        self.table.setCellWidget(row, 7, widget_combo)

    def _combo(self, choices, current):
        combo = QtWidgets.QComboBox()
        combo.addItems(list(choices))
        combo.setCurrentText(current)
        return combo

    def _set_cell(self, row, column, text):
        item = self.table.item(row, column)
        if item is None:
            self.table.setItem(row, column, QtWidgets.QTableWidgetItem(text))
        else:
            item.setText(text)

    def remove_row(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def value(self):
        result = {}
        for row in range(self.table.rowCount()):
            key = (self.table.item(row, 0).text() if self.table.item(row, 0) else "").strip()
            if not key:
                continue
            kind = self.table.cellWidget(row, 2).currentText()
            unit_widget = self.table.cellWidget(row, 3)
            unit = (unit_widget.currentText() if isinstance(unit_widget, QtWidgets.QComboBox)
                    else self.table.item(row, 3).text() if self.table.item(row, 3) else "")
            item = {"label": self.table.item(row, 1).text() if self.table.item(row, 1) else key,
                    "kind": kind,
                    "unit": unit,
                    "minimum": _number(self.table.item(row, 4).text() if self.table.item(row, 4) else ""),
                    "maximum": _number(self.table.item(row, 5).text() if self.table.item(row, 5) else ""),
                    "writable": (self.table.item(row, 6).text() if self.table.item(row, 6) else "1") not in ("0", "false", "")}
            widget = self.table.cellWidget(row, 7)
            chosen = (widget.currentData() or "") if widget is not None else ""
            if chosen:
                item["widget"] = chosen
            result[key] = item
        return result


class ChannelsTable(QtWidgets.QWidget):
    """Channels: key/kind/direction/number/unit/range/initial."""

    COLUMNS = ("键", "类型", "方向", "号", "单位", "下限", "上限", "初值")

    def __init__(self, channels, parent=None):
        super().__init__(parent)
        self.table = QtWidgets.QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(110)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.table)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("＋ 通道")
        add.clicked.connect(lambda: self.add_row("", {}))
        remove = QtWidgets.QPushButton("－ 选中")
        remove.clicked.connect(self.remove_row)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        box.addLayout(row)
        for key, item in channels.items():
            self.add_row(key, item)

    def add_row(self, key, item):
        row = self.table.rowCount()
        self.table.insertRow(row)
        cells = (key, item.get("kind", sorted(PORT_KINDS)[0]), item.get("direction", "out"),
                 _text(item.get("number")), item.get("unit", ""), _text(item.get("minimum")),
                 _text(item.get("maximum")), _text(item.get("initial")))
        for column, value in enumerate(cells):
            self.table.setItem(row, column, QtWidgets.QTableWidgetItem(value))
        self.table.setCellWidget(row, 1, self._combo(sorted(PORT_KINDS), cells[1]))
        self.table.setCellWidget(row, 2, self._combo(DIRECTIONS, cells[2]))

    def _combo(self, choices, current):
        combo = QtWidgets.QComboBox()
        combo.addItems(list(choices))
        combo.setCurrentText(current)
        return combo

    def _set_cell(self, row, column, text):
        item = self.table.item(row, column)
        if item is None:
            self.table.setItem(row, column, QtWidgets.QTableWidgetItem(text))
        else:
            item.setText(text)

    def remove_row(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def value(self):
        result = {}
        for row in range(self.table.rowCount()):
            key = (self.table.item(row, 0).text() if self.table.item(row, 0) else "").strip()
            if not key:
                continue
            item = {"kind": self.table.cellWidget(row, 1).currentText(),
                    "direction": self.table.cellWidget(row, 2).currentText(),
                    "number": _number(self.table.item(row, 3).text() if self.table.item(row, 3) else "", True),
                    "unit": self.table.item(row, 4).text() if self.table.item(row, 4) else "",
                    "minimum": _number(self.table.item(row, 5).text() if self.table.item(row, 5) else ""),
                    "maximum": _number(self.table.item(row, 6).text() if self.table.item(row, 6) else "")}
            initial = _number(self.table.item(row, 7).text() if self.table.item(row, 7) else "")
            if initial is not None:
                item["initial"] = initial
            result[key] = item
        return result


class RegistrationEditor(QtWidgets.QWidget):
    """The whole registration: identity, connection, parameters, channels, settings."""

    saved = QtCore.pyqtSignal(str, dict)
    closed = QtCore.pyqtSignal()

    def __init__(self, spec, categories=(), parent=None):
        super().__init__(parent)
        self.spec = deepcopy(spec)
        self.categories = list(categories)
        self._build()

    def _section(self, box, title):
        header = QtWidgets.QLabel(title)
        header.setStyleSheet("font-weight:600; color:#253d52; margin-top:6px;")
        box.addWidget(header)

    def _build(self):
        spec = self.spec
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        self._section(box, "身份")
        form = QtWidgets.QFormLayout()
        form.setSpacing(3)
        form.addRow("ID", QtWidgets.QLabel(spec.get("id", "")))
        self.label_edit = QtWidgets.QLineEdit(spec.get("label", ""))
        form.addRow("名称", self.label_edit)
        self.category_edit = QtWidgets.QComboBox()
        self.category_edit.addItems(self.categories)
        self.category_edit.setCurrentText(spec.get("category", ""))
        form.addRow("类别（标签）", self.category_edit)
        self.kind_edit = ScalarEditor(spec.get("kind", "simple"), choices=DEVICE_KINDS)
        form.addRow("设备类别", self.kind_edit)
        self.frontend_edit = QtWidgets.QLineEdit(spec.get("frontend") or "")
        self.frontend_edit.setPlaceholderText("ctrl/frontends/waveform_awg.py")
        form.addRow("前端块模块", self.frontend_edit)
        self.values_edit = QtWidgets.QLineEdit(spec.get("values") or "")
        self.values_edit.setPlaceholderText("ctrl/timing/document.py")
        form.addRow("地址解析模块", self.values_edit)
        self.identity_edit = ScalarEditor((spec.get("identity") or {}).get("kind", "manual"),
                                          choices=IDENTITIES)
        form.addRow("身份", self.identity_edit)
        self.simulated_edit = ScalarEditor(bool(spec.get("simulated", True)))
        form.addRow("模拟设备", self.simulated_edit)
        box.addLayout(form)

        self._section(box, "连接")
        self.endpoint_edit = DictEditor(spec.get("endpoint") or {"transport": "sim"},
                                        enums={"transport": [(key, key) for key in transport_catalog()]})
        box.addWidget(self.endpoint_edit)
        self.driver_edit = QtWidgets.QLineEdit(spec.get("driver") or "")
        self.driver_edit.setPlaceholderText("ctrl/device_manager/sim.py")
        box.addWidget(QtWidgets.QLabel("驱动模块路径"))
        box.addWidget(self.driver_edit)

        self._section(box, "参数")
        self.parameters_edit = ParametersTable(spec.get("parameters") or {})
        box.addWidget(self.parameters_edit)

        self._section(box, "通道")
        self.channels_edit = ChannelsTable(spec.get("channels") or {})
        box.addWidget(self.channels_edit)

        self._section(box, "设置")
        settings = deepcopy(spec.get("settings") or {})
        self.settings_edit = DictEditor(settings)
        box.addWidget(self.settings_edit)

        buttons = QtWidgets.QHBoxLayout()
        save = QtWidgets.QPushButton("保存注册信息")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        close = QtWidgets.QPushButton("关闭详情")
        close.clicked.connect(self.closed)
        buttons.addWidget(close)
        box.addLayout(buttons)

    def spec_out(self):
        spec = deepcopy(self.spec)
        spec.update(label=self.label_edit.text().strip(),
                    category=self.category_edit.currentText(),
                    kind=self.kind_edit.value(),
                    frontend=self.frontend_edit.text().strip(),
                    values=self.values_edit.text().strip(),
                    identity={"kind": self.identity_edit.value()},
                    simulated=bool(self.simulated_edit.value()),
                    endpoint=self.endpoint_edit.value(),
                    driver=self.driver_edit.text().strip(),
                    parameters=self.parameters_edit.value(),
                    channels=self.channels_edit.value(),
                    settings={key: value for key, value in self.settings_edit.value().items()
                              if not (isinstance(value, str) and value == "")})
        return spec

    def _save(self):
        self.saved.emit(self.spec.get("id", ""), self.spec_out())
