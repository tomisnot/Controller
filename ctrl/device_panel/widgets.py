"""Small panel views. They display supplied state and emit intent; no device I/O."""
from PyQt5 import QtCore, QtGui, QtWidgets as W


class DeviceEntry(W.QWidget):
    """Host-owned page/program entry, optionally displaying external status."""
    openRequested = QtCore.pyqtSignal(str)

    def __init__(self, device_id, *, external=False, parent=None):
        super().__init__(parent)
        box = W.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        self.status_label = W.QLabel(self)
        self.status_label.setTextFormat(QtCore.Qt.PlainText)
        self.status_label.setStyleSheet("color:#666;")
        self.status_label.setVisible(external)
        box.addWidget(self.status_label)
        self.open_button = W.QPushButton("🪟 打开程序" if external else "🪟 前往独立页")
        self.open_button.setToolTip("请求宿主打开独立程序" if external else "请求宿主打开设备专用页")
        self.open_button.clicked.connect(lambda: self.openRequested.emit(device_id))
        box.addWidget(self.open_button)
        box.addStretch(1)

    def set_status_text(self, text):
        self.status_label.setText(text)


class ConnectionIndicator(W.QToolButton):
    """Connection state projection; the host remains responsible for action guards."""
    actionRequested = QtCore.pyqtSignal(str)
    # Color, caption, menu label, intent. No implicit deletion action.
    _STATES = {
        "unknown": ("#9E9E9E", "未装配", "重试加载", "retry"),
        "connecting": ("#FFC107", "连接中…", "", ""),
        "connected": ("#4CAF50", "已连接", "断连", "disconnect"),
        "failed": ("#F44336", "错误", "重连", "reconnect"),
        "disconnected": ("#9E9E9E", "已断连", "重连", "reconnect"),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._actions_locked = False
        self.setFixedSize(22, 22)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonIconOnly)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.set_device_state("unknown")
        self.clicked.connect(self._on_clicked)

    def set_device_state(self, state, last_error=""):
        self._state = state if state in self._STATES else "unknown"
        text = "设备状态：" + self._STATES[self._state][1]
        if self._state == "failed" and last_error:
            text += "\n最近错误：" + last_error
        self.setToolTip(text)
        self.update()

    def state(self):
        return self._state

    def set_actions_locked(self, locked):
        self._actions_locked = bool(locked)

    def actions_locked(self):
        return self._actions_locked

    def _on_clicked(self):
        state = self._state
        _, _, label, intent = self._STATES[state]
        if not intent or not self.isEnabled():
            return
        menu = W.QMenu(self)
        action = menu.addAction(label)
        action.setEnabled(not self._actions_locked)

        def request():
            # A nested menu event loop can receive state/lock updates.
            if self.isEnabled() and not self._actions_locked and self._state == state:
                self.actionRequested.emit(intent)

        action.triggered.connect(request)
        try:
            menu.exec_(self.mapToGlobal(self.rect().bottomLeft()))
        finally:
            menu.deleteLater()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(self._STATES[self._state][0]))
        painter.drawEllipse(QtCore.QRectF((self.width()-12)/2, (self.height()-12)/2, 12, 12))
