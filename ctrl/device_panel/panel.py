"""Compact category tree + live cards, independent of the existing device UI."""
from copy import deepcopy

from PyQt5 import QtCore, QtGui, QtWidgets as W

from .contracts import RegistryPort, StatePort
from .widgets import DeviceEntry, ConnectionIndicator

MIME = "application/x-controller-device"
CARD_WIDTH = 250
STYLE = """
QWidget#DevicePanel, QDialog {background:#edf1f5;}
QWidget {color:#263b50; font-size:14px;}
QLabel#heading {font-size:17px; font-weight:600;}
QLabel#muted {color:#748396; font-size:12px;}
QFrame#card {background:white; border:1px solid #cbd5df; border-radius:4px;}
QFrame#card[selected="true"] {border:2px solid #168575;}
QPushButton#deviceBlockLink {border:none; background:transparent; color:#2f6fd0;
    text-align:left; font-weight:600; padding:0;}
QPushButton#deviceBlockLink:hover {color:#1c4f9c;}
QLabel {background:transparent; border:0;}
QLineEdit, QComboBox, QSpinBox {background:white; border:1px solid #cbd5df; border-radius:3px; padding:1px 4px; min-height:20px;}
QLineEdit:focus {border-color:#168575;}
QLineEdit[state="draft"] {background:#fff3cf; border-color:#d8ad4c;}
QLineEdit[state="pending"] {background:#e5f1ff; border-color:#7eb1dc;}
QLineEdit[state="confirmed"] {background:#e7f5ee; border-color:#a2cdbb;}
QLineEdit[state="error"] {background:#fff0ee; border-color:#da9292;}
QLineEdit[state="offline"] {background:#f1f3f6; color:#65788c;}
QPushButton, QToolButton {background:white; border:1px solid #cbd5df; border-radius:3px; padding:2px 7px; min-height:19px;}
QPushButton:hover, QToolButton:hover {background:#e4f2ef; border-color:#56a797;}
QPushButton:disabled {color:#9ba7b4; background:#f1f3f6;}
QPushButton#primary {background:#168575; color:white; border-color:#168575;}
QPushButton#primary:disabled {background:#b6c8c6; border-color:#b6c8c6;}
QTreeWidget {background:#f6f8fa; border:0; outline:0;}
QTreeWidget::item {height:25px;}
QTreeWidget::item:selected {background:#dcefe9; color:#126c5d;}
QScrollArea {border:0; background:transparent;}
QSplitter::handle {background:#d4dde5;}
QToolTip {background:#fff; color:#263b50; border:1px solid #bccbd5;}
"""


def label(text, muted=False):
    item = W.QLabel(text)
    item.setTextFormat(QtCore.Qt.PlainText)
    if muted:
        item.setObjectName("muted")
    return item


def button(text, callback, layout=None, primary=False):
    item = W.QPushButton(text)
    item.clicked.connect(callback)
    if primary:
        item.setObjectName("primary")
    if layout is not None:
        layout.addWidget(item)
    return item


def layout(widget=None, horizontal=False):
    item = W.QHBoxLayout(widget) if horizontal else W.QVBoxLayout(widget)
    item.setContentsMargins(6, 5, 6, 5)
    item.setSpacing(4)
    return item


class ElideLabel(W.QLabel):
    """Keep long paths/commands available without widening a device card."""
    def __init__(self, text=""):
        super().__init__()
        self.full = text
        self.setMinimumWidth(0)
        self.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        self.setFixedHeight(18)
        self.setToolTip(text)

    def setText(self, text):
        self.full = text
        self.setToolTip(text)
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setPen(QtGui.QColor("#65788c"))
        painter.drawText(self.rect(), QtCore.Qt.AlignVCenter,
                         self.fontMetrics().elidedText(self.full, QtCore.Qt.ElideMiddle, self.width()))


class DragTitle(W.QLabel):
    clicked = QtCore.pyqtSignal()

    def __init__(self, uid, title):
        super().__init__(title)
        self.uid, self.origin, self.dragged = uid, None, False
        self.setTextFormat(QtCore.Qt.PlainText)
        self.setStyleSheet("font-weight:600; color:#253d52;")
        self.setCursor(QtCore.Qt.OpenHandCursor)
        self.setToolTip("拖到左侧类别调整归属；拖到同类设备前调整顺序")

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.origin = event.pos()
            self.dragged = False

    def mouseMoveEvent(self, event):
        if self.origin is not None and event.buttons() & QtCore.Qt.LeftButton and (event.pos()-self.origin).manhattanLength() >= W.QApplication.startDragDistance():
            mime = QtCore.QMimeData()
            mime.setData(MIME, self.uid.encode())
            drag = QtGui.QDrag(self)
            drag.setMimeData(mime)
            drag.exec_(QtCore.Qt.MoveAction)
            self.dragged = True
            self.origin = None

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and not self.dragged:
            self.clicked.emit()
        self.origin = None


class CategoryTree(W.QTreeWidget):
    moved = QtCore.pyqtSignal(str, str, object)

    def __init__(self):
        super().__init__()
        self.setHeaderHidden(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(W.QAbstractItemView.DragDrop)
        self.setDefaultDropAction(QtCore.Qt.MoveAction)

    def startDrag(self, actions):
        item = self.currentItem()
        if item and item.data(0, QtCore.Qt.UserRole)[0] == "device":
            mime = QtCore.QMimeData()
            mime.setData(MIME, item.data(0, QtCore.Qt.UserRole)[1].encode())
            drag = QtGui.QDrag(self)
            drag.setMimeData(mime)
            drag.exec_(QtCore.Qt.MoveAction)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        item = self.itemAt(event.pos())
        if event.mimeData().hasFormat(MIME) and item and item.data(0, QtCore.Qt.UserRole)[0] != "all":
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        item = self.itemAt(event.pos())
        if not item or not event.mimeData().hasFormat(MIME):
            event.ignore()
            return
        kind, value = item.data(0, QtCore.Qt.UserRole)
        if kind == "all":
            event.ignore()
            return
        category = value if kind == "category" else item.parent().data(0, QtCore.Qt.UserRole)[1]
        uid = bytes(event.mimeData().data(MIME)).decode()
        # Defer rebuilding the tree until the drop event returns.
        QtCore.QTimer.singleShot(0, lambda: self.moved.emit(uid, category, value if kind == "device" else None))
        event.acceptProposedAction()


class DeviceCard(W.QFrame):
    """Legacy block arrangement; inputs project the independent draft model."""
    def __init__(self, window, device):
        super().__init__()
        self.window, self.uid = window, device["id"]
        self._disposed = False
        self.setObjectName("card")
        self.setFixedWidth(CARD_WIDTH)
        self.setSizePolicy(W.QSizePolicy.Fixed, W.QSizePolicy.Maximum)
        box = layout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        header = W.QWidget()
        header.setFixedHeight(36)
        head = layout(header, horizontal=True)
        title = DragTitle(self.uid, device["name"])
        title.clicked.connect(lambda: window.select(self.uid))
        title.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        head.addWidget(title, 1)
        self.indicator = ConnectionIndicator()
        self.indicator.setStyleSheet("QToolButton {padding:0; min-height:0;}")
        self.indicator.actionRequested.connect(lambda action: window.connection_action(self.uid, action))
        head.addWidget(self.indicator)
        box.addWidget(header)
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.context_menu)
        self.content = W.QWidget()
        content = layout(self.content)
        content.setContentsMargins(6, 3, 6, 3)
        content.setSpacing(2)
        self.inputs, self.rows, self.summary = {}, {}, {}
        custom = window.body_factory(device, window.state, self.content) if window.body_factory else None
        if custom is not None:
            if not isinstance(custom, W.QWidget):
                raise TypeError("body_factory must return QWidget or None")
            self.body = custom
            content.addWidget(custom)
        elif device["kind"] == "simple":
            for spec in device["parameters"]:
                key = spec["key"]
                row = W.QWidget()
                row.setObjectName("parameterRow")
                fields = layout(row, horizontal=True)
                fields.setContentsMargins(4, 2, 4, 2)
                fields.addWidget(label(spec["label"]))
                edit = W.QLineEdit()
                edit.setMinimumWidth(45)
                edit.setAlignment(QtCore.Qt.AlignRight)
                edit.textEdited.connect(lambda text, k=key: window.state.stage(self.uid, k, text))
                edit.editingFinished.connect(lambda k=key: window.submit_parameter(self.uid, k))
                fields.addWidget(edit, 1)
                fields.addWidget(label(spec["unit"]))
                content.addWidget(row)
                self.inputs[key], self.rows[key] = edit, row
        elif device["kind"] in ("complex", "timing"):
            for spec in device["parameters"]:
                value = ElideLabel()
                content.addWidget(value)
                self.summary[spec["key"]] = (value, spec["label"], spec["unit"])
        else:
            self.body = DeviceEntry(self.uid, external=True)
            self.body.set_status_text("未配置状态源")
            self.body.openRequested.connect(window.special)
            content.addWidget(self.body)
        self.command = ElideLabel()
        content.addWidget(self.command)
        driver = ElideLabel("驱动  " + device["driver"])
        driver.setToolTip("驱动文件位置\n" + device["driver"])
        content.addWidget(driver)
        box.addWidget(self.content)
        self.refresh()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == QtCore.Qt.LeftButton:
            self.window.select(self.uid)

    def shutdown(self):
        if self._disposed:
            return
        self._disposed = True
        for edit in self.inputs.values():
            edit.blockSignals(True)
        callback = getattr(getattr(self, "body", None), "shutdown", None)
        if callback:
            callback()

    def context_menu(self, point):
        menu = W.QMenu(self)
        action = menu.addAction("注册信息…")
        action.triggered.connect(lambda: self.window.inspect(self.uid))
        action = menu.addAction("设备配置")
        action.triggered.connect(lambda: self.window.special(self.uid))
        menu.exec_(self.mapToGlobal(point))

    def refresh(self):
        state, uid = self.window.state, self.uid
        kind, message = state.status(uid)
        independent = state.is_independent(uid)
        service_online = getattr(state, "service_online", True)
        connection = state.connections[uid] if service_online else "unknown"
        self.indicator.set_device_state(connection, state.connection_errors.get(uid, ""))
        records = getattr(state, "records", None)
        card = records[uid]["card"] if records is not None else None
        locked = state.actions_locked or uid in state.pending or uid in state.connection_jobs
        if card is not None:
            action = "disconnect" if connection == "connected" else "connect"
            locked = locked or not card["commands"].get(action, {}).get("available", False)
        self.indicator.set_actions_locked(locked)
        self.indicator.setEnabled(service_online and not independent and connection != "connecting")
        if independent:
            if card is None:
                self.indicator.setToolTip("未配置外部程序状态源；不提供本地设备重连")
            else:
                fact = card["state"]["external_status"]
                text = {"unknown": "状态未知", "unconfigured": "未配置状态源", "running": "运行中",
                        "stopped": "已停止", "failed": "状态读取失败"}[fact["state"]]
                if fact.get("observed_at") and (fact.get("stale") or not service_online):
                    text = "上次观测 · " + text
                self.indicator.setToolTip(f"无命令通道\n{text}")
                if isinstance(getattr(self, "body", None), DeviceEntry):
                    self.body.set_status_text(text)
        elif not service_online:
            self.indicator.setToolTip("设备服务失联 · 当前连接状态未知")
        else:
            self.indicator.setToolTip(self.indicator.toolTip() + ("\n模拟连接 · 点击操作" if self.window.is_simulation else "\n点击操作"))
        backgrounds = dict(draft="#fff3cf", pending="#e5f1ff", confirmed="#e7f5ee", error="#fff0ee", offline="#f1f3f6")
        display = getattr(state, "display_value", None)
        field_status = getattr(state, "field_status", None)
        writable = getattr(state, "field_writable", None)
        for key, (widget, name, unit) in self.summary.items():
            current = display(uid, key) if display else str(state.values[uid][key])
            widget.setText(f"{name}  {current} {unit}".rstrip())
        for key, edit in self.inputs.items():
            current = display(uid, key) if display else f"{state.values[uid][key]:g}"
            value = state.drafts[uid].get(key, current)
            if edit.text() != value:
                edit.setText(value)
            edit.setReadOnly(uid in state.pending or uid in state.connection_jobs or state.actions_locked
                             or (writable is not None and not writable(uid, key)))
            if field_status:
                field_kind, field_message = field_status(uid, key)
            else:
                field_kind = kind if key in state.drafts[uid] or kind == "confirmed" else "normal"
                field_message = message
            edit.setProperty("state", field_kind)
            edit.style().unpolish(edit)
            edit.style().polish(edit)
            self.rows[key].setStyleSheet("QWidget#parameterRow {background:" + backgrounds.get(field_kind, "transparent") + ";}")
            edit.setToolTip(f"{field_message}\n当前{'旧' if uid in state.offline else ''}快照：{current}\n回车或失焦提交此参数")
        self.command.setText("上条  " + state.commands[uid])


class DevicePanel(W.QWidget):
    """Embeddable page. The host owns the registry, state, service and dedicated editors."""
    openDeviceRequested = QtCore.pyqtSignal(str)
    messageRaised = QtCore.pyqtSignal(str)

    def __init__(self, registry: RegistryPort, state: StatePort, parent=None, *, body_factory=None):
        super().__init__(parent)
        self.registry, self.state = registry, state
        self.body_factory = body_factory
        self._closed = False
        self.is_simulation = state.is_simulation
        self.setObjectName("DevicePanel")
        self.category = None
        self.selected = None
        self.cards = {}
        self.setStyleSheet(STYLE)
        outer = layout(self)
        top = W.QHBoxLayout()
        heading = label("设备管理")
        heading.setObjectName("heading")
        top.addWidget(heading)
        self.count = label("", True)
        top.addWidget(self.count)
        top.addStretch()
        self.search = W.QLineEdit()
        self.search.setPlaceholderText("搜索名称 / 类别 / 驱动")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(240)
        top.addWidget(self.search)
        self.attention = W.QCheckBox("仅待处理")
        top.addWidget(self.attention)
        outer.addLayout(top)
        tools = W.QHBoxLayout()
        tools.addWidget(label("模拟后端 · 不连接真实设备" if self.is_simulation else "设备管理", True))
        tools.addStretch()
        button("打开注册表", self.open_registry, tools)
        button("载入文件修改", self.reload, tools)
        if hasattr(state, "records"):
            button("发现候选", self.open_candidates, tools)
            button("人工接管", lambda: state.command("set_mode", {"mode": "human"}), tools)
            state.messageRaised.connect(self._notify)
        outer.addLayout(tools)
        split = W.QSplitter()
        side = W.QWidget()
        left = layout(side)
        left.setContentsMargins(0, 0, 0, 0)
        row = W.QHBoxLayout()
        row.addWidget(label("能力类别"))
        row.addStretch()
        button("＋", self.add_category, row).setToolTip("新增能力类别")
        left.addLayout(row)
        self.tree = CategoryTree()
        left.addWidget(self.tree, 1)
        hint = label("拖动设备 → 更改类别 / 顺序\n双击设备 → 编辑注册信息\n名称、分类即时保存到注册表", True)
        left.addWidget(hint)
        split.addWidget(side)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.canvas = W.QWidget()
        self.canvas.setStyleSheet("background:transparent;")
        self.grid = W.QGridLayout(self.canvas)
        self.grid.setContentsMargins(3, 0, 2, 0)
        self.grid.setSpacing(5)
        self.grid.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        self.scroll.setWidget(self.canvas)
        self.scroll.viewport().installEventFilter(self)
        split.addWidget(self.scroll)
        split.setSizes([212, 1050])
        split.setCollapsible(0, False)
        outer.addWidget(split, 1)
        legend = label("黄：草稿未提交    蓝：提交中    绿：回读一致    红：错误    灰：离线 / 旧快照     ｜     回车 / 失焦提交；悬停查看当前快照", True)
        outer.addWidget(legend)
        self.message = label("", True)
        self.message.setWordWrap(True)
        outer.addWidget(self.message)
        self.details = W.QScrollArea()
        self.details.setWidgetResizable(True)
        self.details.setMinimumWidth(270)
        split.addWidget(self.details)
        self.details.hide()
        self.tree.itemClicked.connect(self.navigate)
        self.tree.itemDoubleClicked.connect(self.tree_edit)
        self.tree.moved.connect(self.move_device)
        self.search.textChanged.connect(self.reflow)
        self.attention.toggled.connect(self.reflow)
        self.registry.changed.connect(self.rebuild)
        self.state.changed.connect(self.refresh)
        self.rebuild()
        self._notify("注册表已载入 · 文件修改须主动载入")

    def _notify(self, text):
        self.message.setText(text)
        self.messageRaised.emit(text)

    def report(self, fn):
        try:
            fn()
            return True
        except (ValueError, OSError, KeyError, TypeError) as exc:
            W.QMessageBox.warning(self, "操作未应用", str(exc))
            return False

    def eventFilter(self, obj, event):
        if obj is self.scroll.viewport() and event.type() == QtCore.QEvent.Resize:
            QtCore.QTimer.singleShot(0, self.reflow)
        return super().eventFilter(obj, event)

    def rebuild(self):
        if self._closed:
            return
        self.is_simulation = self.state.is_simulation
        self.tree.clear()
        all_item = W.QTreeWidgetItem([f"全部设备  {len(self.registry.data['devices'])}"])
        all_item.setData(0, QtCore.Qt.UserRole, ("all", ""))
        self.tree.addTopLevelItem(all_item)
        for category in self.registry.data["categories"]:
            devices = [d for d in self.registry.data["devices"] if d["category"] == category]
            parent = W.QTreeWidgetItem([f"{category}  {len(devices)}"])
            parent.setData(0, QtCore.Qt.UserRole, ("category", category))
            self.tree.addTopLevelItem(parent)
            for d in devices:
                item = W.QTreeWidgetItem([d["name"]])
                item.setData(0, QtCore.Qt.UserRole, ("device", d["id"]))
                item.setToolTip(0, d["driver"])
                parent.addChild(item)
        self.tree.expandAll()
        for card in self.cards.values():
            self.grid.removeWidget(card)
            card.shutdown()
            card.deleteLater()
        self.cards = {d["id"]: DeviceCard(self, d) for d in self.registry.data["devices"]}
        if self.category not in self.registry.data["categories"]:
            self.category = None
        if self.selected not in self.cards:
            self.selected = None
        self.details.hide()
        self.reflow()

    def reflow(self, *_):
        if self._closed:
            return
        for card in self.cards.values():
            self.grid.removeWidget(card)
            card.hide()
        query = self.search.text().casefold().strip()
        visible = []
        for category in self.registry.data["categories"]:
            for d in self.registry.data["devices"]:
                if d["category"] != category or self.category not in (None, category):
                    continue
                if query not in " ".join([d["name"], category, d["driver"], d["id"]]).casefold():
                    continue
                if self.attention.isChecked() and self.state.status(d["id"])[0] not in ("draft", "pending", "error", "offline"):
                    continue
                visible.append(d["id"])
        columns = max(1, self.scroll.viewport().width() // (CARD_WIDTH + self.grid.spacing()))
        for i, uid in enumerate(visible):
            card = self.cards[uid]
            self.grid.addWidget(card, i // columns, i % columns, QtCore.Qt.AlignTop)
            card.show()
        self.count.setText(f"{self.category or '全部类别'} · {len(visible)} / {len(self.cards)} 台")

    def refresh(self, uid):
        if self._closed:
            return
        if uid in self.cards:
            self.cards[uid].refresh()
        if self.attention.isChecked():
            self.reflow()
        if self.selected == uid and self.details.isVisible():
            self.update_evidence(uid)

    def connection_action(self, uid, action):
        if self.report(lambda: self.state.connection_action(uid, action)):
            self._notify(self.state.commands[uid])

    def select(self, uid):
        """Pick a device from the main view, exactly like the left list does."""
        if uid not in self.cards:
            return
        self.category = None
        self.reflow()
        self.inspect(uid)
        self.scroll.ensureWidgetVisible(self.cards[uid])
        self._mark_tree(uid)

    def _mark_tree(self, uid):
        self.tree.blockSignals(True)
        try:
            stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
            while stack:
                item = stack.pop()
                data = item.data(0, QtCore.Qt.UserRole) or ()
                if tuple(data[:2]) == ("device", uid):
                    self.tree.setCurrentItem(item)
                    break
                stack.extend(item.child(i) for i in range(item.childCount()))
        finally:
            self.tree.blockSignals(False)

    def navigate(self, item, column):
        kind, value = item.data(0, QtCore.Qt.UserRole)
        if kind in ("all", "category"):
            self.category = value if kind == "category" else None
            self.reflow()
        else:
            self.category = None
            self.reflow()
            self.inspect(value)
            self.scroll.ensureWidgetVisible(self.cards[value])

    def tree_edit(self, item, column):
        kind, value = item.data(0, QtCore.Qt.UserRole)
        if kind == "device":
            self.inspect(value)
            self.name_input.setFocus()
            self.name_input.selectAll()
        elif kind == "category":
            name, ok = W.QInputDialog.getText(self, "类别名称", "能力类别", text=value)
            if ok and name.strip() != value:
                data = deepcopy(self.registry.data)
                data["categories"][data["categories"].index(value)] = name.strip()
                for d in data["devices"]:
                    if d["category"] == value:
                        d["category"] = name.strip()
                self.report(lambda: self.registry.commit(data))

    def move_device(self, uid, category, before):
        if uid not in self.cards:
            return
        if self.report(lambda: self.registry.edit(uid, self.registry.device(uid)["name"], category, before, move=True)):
            if not hasattr(self.state, "records"):
                self._notify("分类 / 顺序已保存到示例注册表")

    def inspect(self, uid):
        self.selected = uid
        d = self.registry.device(uid)
        for key, card in self.cards.items():
            card.setProperty("selected", key == uid)
            card.style().unpolish(card)
            card.style().polish(card)
        panel = W.QWidget()
        box = layout(panel)
        box.addWidget(label(f"注册信息 · {d['id']}"))
        from .registration_editor import RegistrationEditor, row_spec
        spec = None
        if hasattr(self.state, "records") and uid in self.state.records:
            spec = self.state.records[uid].get("spec")
        self.editor = RegistrationEditor(spec or row_spec(d), self.registry.data["categories"])
        self.editor.saved.connect(self.save_spec)
        self.editor.closed.connect(self.details.hide)
        self.name_input = self.editor.label_edit
        self.category_input = self.editor.category_edit
        box.addWidget(self.editor)
        if hasattr(self.state, "records"):
            card = self.state.records[uid]["card"]
            evidence = card["identity"]["evidence"]
            identity = {"manual": "人工登记", "endpoint_only": "仅端点", "reported": "设备自报"}[evidence["kind"]]
            value = evidence.get("asset_id") or evidence.get("value")
            box.addWidget(label("身份 · " + identity + (f" · {value}" if value else ""), True))
            actions = W.QHBoxLayout()
            button("改址", lambda: self.edit_endpoint(uid), actions)
            if card["commands"].get("read", {}).get("available"):
                button("回读", lambda: self.state.command("read", {"device": uid}), actions)
            if card["commands"].get("identify", {}).get("available"):
                button("识别", lambda: self.state.command("identify", {"device": uid}), actions)
            if card["commands"].get("read_status", {}).get("available"):
                button("读取状态", lambda: self.state.command("read_status", {"device": uid}), actions)
            box.addLayout(actions)
        box.addWidget(label("设备 ID 不随名称改变。", True))
        box.addWidget(label("运行证据（模拟）" if self.is_simulation else "运行证据"))
        self.evidence = W.QPlainTextEdit()
        self.evidence.setReadOnly(True)
        box.addWidget(self.evidence, 1)
        button("关闭详情", self.details.hide, box)
        self.details.setWidget(panel)
        self.details.setMinimumWidth(270)
        self.details.show()
        self.update_evidence(uid)

    def update_evidence(self, uid):
        text = [self.cards[uid].indicator.toolTip(), self.state.status(uid)[1], "", "当前快照："]
        display = getattr(self.state, "display_value", None)
        for p in self.registry.device(uid)["parameters"]:
            value = display(uid, p["key"]) if display else f"{self.state.values[uid][p['key']]:g}"
            text.append(f"{p['label']} = {value} {p['unit']}")
        if hasattr(self.state, "records"):
            card = self.state.records[uid]["card"]
            observed = card["state"]["observed_identity"]
            if observed:
                text.append(f"最近自报：{observed['evidence']['value']} · {observed['at']}"
                            + (" · 已过期" if observed["stale"] else ""))
            source = card["description"]["status_source"]
            if self.state.is_independent(uid):
                fact = card["state"]["external_status"]
                text.append(f"状态源：{source} · {fact['state']}" if source else "状态源：未配置")
        text.extend(["", "编辑草稿：", str(self.state.drafts[uid]) if self.state.drafts[uid] else "无", "", "上一条指令：", self.state.commands[uid]])
        self.evidence.setPlainText("\n".join(text))

    def save_spec(self, uid, spec):
        self.report(lambda: self.registry.apply_spec(uid, spec))

    def save_properties(self, uid):
        name, category = self.name_input.text(), self.category_input.currentText()
        self.report(lambda: self.registry.edit(uid, name, category))

    def add_category(self):
        name, ok = W.QInputDialog.getText(self, "新增能力类别", "例如：延时发生器、采集卡")
        if ok:
            data = deepcopy(self.registry.data)
            data["categories"].append(name.strip())
            self.report(lambda: self.registry.commit(data))

    def open_registry(self):
        path = self.registry.path
        if path is None:
            self._notify("服务尚未提供可编辑注册表")
        elif not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path.resolve()))):
            self._notify("请用文本编辑器打开：" + str(path.resolve()))

    def reload(self):
        if self.state.pending or self.state.connection_jobs:
            W.QMessageBox.information(self, "等待提交结束", "当前有操作在途，请待其结束后再载入注册表。")
            return
        if hasattr(self.state, "records"):
            from .registration_ui import preview_file
            preview_file(self, self.state)
        else:
            self.report(self.registry.reload)

    def edit_endpoint(self, uid):
        from .registration_ui import edit_endpoint
        edit_endpoint(self, self.state, uid)

    def open_candidates(self):
        from .registration_ui import CandidatesDialog
        dialog = CandidatesDialog(self.state, self)
        dialog.correctRequested.connect(self.inspect)
        dialog.exec_()

    def special(self, uid):
        self.openDeviceRequested.emit(uid)

    def submit_parameter(self, uid, key):
        if not self._closed:
            self.report(lambda: self.state.submit(uid, key))

    def shutdown(self):
        """Detach this view only; never stop the host's backend or disconnect devices."""
        if self._closed:
            return
        self._closed = True
        self.registry.changed.disconnect(self.rebuild)
        self.state.changed.disconnect(self.refresh)
        if hasattr(self.state, "records"):
            self.state.messageRaised.disconnect(self._notify)
        self.scroll.viewport().removeEventFilter(self)
        for card in self.cards.values():
            card.shutdown()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)
