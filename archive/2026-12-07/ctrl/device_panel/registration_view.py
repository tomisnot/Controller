"""The sidebar editor: a one-to-one map from a registration record to controls."""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

KINDS = (("simple", "简单"), ("complex", "复杂"),
         ("independent", "独立"), ("timing", "时序"))


def row_spec(row):
    """A demo row as a spec-shaped dict, so the editor has something to edit."""
    parameters = {}
    for item in row.get("parameters") or []:
        parameters[item["key"]] = {"label": item.get("label", item["key"]),
                                     "kind": "number", "unit": item.get("unit", ""),
                                     "minimum": item.get("minimum"),
                                     "maximum": item.get("maximum"),
                                     "initial": item.get("initial"), "writable": True}
    address = str(row.get("address", ""))
    transport = "sim" if address.startswith("demo://") else "none"
    name = address.split("://", 1)[1] if "://" in address else row["id"]
    return {"id": row["id"], "label": row.get("name", row["id"]),
            "category": row.get("category", "未分类"), "kind": row.get("kind", "simple"),
            "simulated": True, "identity": {"kind": "manual"},
            "endpoint": {"transport": transport, "name": name},
            "driver": {"entry": row.get("driver", ""), "version": ""},
            "parameters": parameters, "channels": row.get("channels") or {},
            "actions": row.get("actions") or {}, "settings": row.get("settings") or {}}


def registration_record(row, spec=None):
    """Normalize a panel row plus (optionally) the kernel spec into sections."""
    spec = spec or {}
    settings = spec.get("settings") or row.get("settings") or {}
    parameters = spec.get("parameters")
    if parameters is None:
        parameters = row.get("parameters") or {}
    if isinstance(parameters, list):
        parameters = {item.get("key", ""): item for item in parameters}
    channels = spec.get("channels") or {}
    actions = spec.get("actions") or {}
    endpoint = spec.get("endpoint") or {}
    identity = spec.get("identity") or {}
    driver = spec.get("driver")
    if isinstance(driver, dict):
        driver_entry = driver.get("entry", "")
        driver_version = driver.get("version", "")
    else:
        driver_entry = driver or row.get("driver", "")
        driver_version = ""
    return {
        "id": row.get("id") or spec.get("id", ""),
        "label": row.get("name") or spec.get("label", ""),
        "category": row.get("category") or spec.get("category", ""),
        "kind": row.get("kind") or spec.get("kind", "simple"),
        "simulated": spec.get("simulated", True),
        "identity": identity,
        "resource_id": spec.get("resource_id", ""),
        "status_source": spec.get("status_source"),
        "transport": endpoint.get("transport", ""),
        "endpoint": endpoint,
        "address": row.get("address") or "",
        "driver_entry": driver_entry,
        "driver_version": driver_version,
        "parameters": parameters,
        "channels": channels,
        "actions": actions,
        "settings": settings,
    }


def _table(headers, rows):
    table = QtWidgets.QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
    table.setShowGrid(False)
    table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
    for index, row in enumerate(rows):
        for column, value in enumerate(row):
            cell = QtWidgets.QTableWidgetItem(str(value))
            table.setItem(index, column, cell)
    height = 26 + 22 * max(1, min(len(rows), 6))
    table.setMinimumHeight(height)
    table.setMaximumHeight(height)
    return table


def _range(item):
    low, high = item.get("minimum"), item.get("maximum")
    if low is None and high is None:
        return "—"
    return f"{'' if low is None else low} … {'' if high is None else high}"


def parameter_rows(parameters):
    rows = []
    for key, item in parameters.items():
        rw = ("读写" if item.get("writable", True) else "只读")
        rows.append((key, item.get("label", ""), item.get("kind", ""),
                     item.get("unit", ""), _range(item), item.get("initial"), rw))
    return rows


def channel_rows(channels):
    rows = []
    for key, item in channels.items():
        rows.append((key, item.get("kind", ""), item.get("direction", ""),
                     item.get("number", ""), item.get("unit", ""),
                     _range(item), item.get("initial", "")))
    return rows


def action_rows(actions):
    rows = []
    for key, item in actions.items():
        rows.append((key, item.get("label", ""), len(item.get("parameters") or {}),
                     "变更" if item.get("mutates", True) else "只读"))
    return rows


def setting_rows(settings):
    rows = []
    timing = settings.get("timing")
    if isinstance(timing, dict):
        rows.append(("timing", ", ".join(f"{k}={v}" for k, v in timing.items())))
    if settings.get("timed_by"):
        rows.append(("timed_by", settings["timed_by"]))
    if settings.get("block"):
        rows.append(("block", settings["block"]))
    if settings.get("waveform_profile"):
        rows.append(("waveform_profile", settings["waveform_profile"]))
    initial = settings.get("initial")
    if isinstance(initial, dict) and initial:
        rows.append(("initial", ", ".join(f"{k}={v}" for k, v in initial.items())))
    return rows


class RegistrationSidebar(QtWidgets.QWidget):
    """Every registration field has exactly one place here: read-only or editable."""

    saved = QtCore.pyqtSignal(str, str, str, dict)
    endpointRequested = QtCore.pyqtSignal()
    closed = QtCore.pyqtSignal()

    def __init__(self, record, parent=None):
        super().__init__(parent)
        self.record = record
        self._build()

    def _section(self, box, title):
        header = QtWidgets.QLabel(title)
        header.setObjectName("sectionTitle")
        header.setStyleSheet("font-weight:600; color:#253d52; margin-top:6px;")
        box.addWidget(header)

    def _lines(self, box, lines, empty):
        if not lines:
            box.addWidget(QtWidgets.QLabel(empty))
            return
        for line in lines:
            item = QtWidgets.QLabel(line)
            item.setWordWrap(True)
            item.setStyleSheet("color:#3c4654;")
            box.addWidget(item)

    def _build(self):
        record = self.record
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        self._section(box, "身份")
        form = QtWidgets.QFormLayout()
        form.setSpacing(4)
        identity_id = QtWidgets.QLabel(record["id"])
        identity_id.setTextFormat(QtCore.Qt.PlainText)
        form.addRow("ID", identity_id)
        self.name_input = QtWidgets.QLineEdit(record["label"])
        form.addRow("名称", self.name_input)
        self.category_input = QtWidgets.QComboBox()
        form.addRow("类别（标签）", self.category_input)
        self.kind_input = QtWidgets.QComboBox()
        for key, label in KINDS:
            self.kind_input.addItem(label, key)
        index = self.kind_input.findData(record["kind"])
        self.kind_input.setCurrentIndex(max(0, index))
        form.addRow("设备类别", self.kind_input)
        form.addRow("模拟设备", QtWidgets.QLabel("是" if record["simulated"] else "否"))
        evidence = record["identity"].get("kind", "manual")
        form.addRow("身份", QtWidgets.QLabel({"manual": "人工登记", "endpoint_only": "仅端点",
                                                     "reported": "设备自报"}.get(evidence, evidence)))
        if record["resource_id"]:
            form.addRow("物理资源", QtWidgets.QLabel(record["resource_id"]))
        box.addLayout(form)

        self._section(box, "连接")
        transport = record["transport"] or "unconfigured"
        box.addWidget(QtWidgets.QLabel(f"端点 · {transport} {record['endpoint'].get('name', '')}"
                                       if record["endpoint"] else f"端点 · {transport}"))
        address = QtWidgets.QLabel(record["address"] or "—")
        address.setTextFormat(QtCore.Qt.PlainText)
        box.addWidget(address)
        driver = record["driver_entry"] + (f" · v{record['driver_version']}" if record["driver_version"] else "")
        box.addWidget(QtWidgets.QLabel(f"驱动 · {driver}"))

        self._section(box, f"参数 · {len(record['parameters'])}")
        lines = [" · ".join(part for part in (key, label, kind, unit, span,
                                                   f"初值 {initial}", rw) if part)
                 for key, label, kind, unit, span, initial, rw in parameter_rows(record["parameters"])]
        self._lines(box, lines, "未声明参数")

        self._section(box, f"通道 · {len(record['channels'])}")
        lines = [" · ".join(part for part in (key, f"{kind}/{direction} #{number}", unit, span,
                                                   f"初值 {initial}") if part)
                 for key, kind, direction, number, unit, span, initial
                 in channel_rows(record["channels"])]
        self._lines(box, lines, "未声明通道")

        if record["actions"]:
            self._section(box, f"动作 · {len(record['actions'])}")
            lines = [f"{key} · {label} · {count} 个参数 · {effect}"
                     for key, label, count, effect in action_rows(record["actions"])]
            self._lines(box, lines, "未声明动作")

        self._section(box, "类别声明（settings）")
        rows = setting_rows(record["settings"])
        if rows:
            for key, value in rows:
                box.addWidget(QtWidgets.QLabel(f"{key} · {value}"))
        else:
            box.addWidget(QtWidgets.QLabel("无额外声明"))
        self.block_input = QtWidgets.QLineEdit(record["settings"].get("block", ""))
        self.block_input.setPlaceholderText("复杂设备的块入口，如 module:build_block")
        block_form = QtWidgets.QFormLayout()
        block_form.addRow("块入口", self.block_input)
        box.addLayout(block_form)

        buttons = QtWidgets.QHBoxLayout()
        save = QtWidgets.QPushButton("保存注册信息")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        change = QtWidgets.QPushButton("改址…")
        change.clicked.connect(self.endpointRequested)
        buttons.addWidget(change)
        close = QtWidgets.QPushButton("关闭详情")
        close.clicked.connect(self.closed)
        buttons.addWidget(close)
        box.addLayout(buttons)
        note = QtWidgets.QLabel("名称、类别、设备类别与块入口可改；参数/通道/动作以注册表为准。")
        note.setWordWrap(True)
        box.addWidget(note)
        box.addStretch(1)

    def set_categories(self, categories):
        current = self.record["category"]
        self.category_input.addItems(list(categories))
        self.category_input.setCurrentText(current)

    def changes(self):
        fields = {"kind": self.kind_input.currentData(),
                  "block": self.block_input.text().strip()}
        return self.name_input.text().strip(), self.category_input.currentText(), fields

    def _save(self):
        name, category, fields = self.changes()
        self.saved.emit(self.record["id"], name, category, fields)
