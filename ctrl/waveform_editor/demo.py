"""Standalone host demonstrating two independent, embeddable editor instances."""
from pathlib import Path
from PyQt5 import QtCore, QtGui, QtWidgets

from .model import DeviceProfile
from .workbench import WaveformWorkbench as WaveformEditor


class DemoWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("波形工作台 · AWG / VSG")
        self.resize(600, 480)
        #self.setMinimumSize(800, 480)
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QtWidgets.QWidget()
        header.setStyleSheet("background: #172b45; color: white;")
        row = QtWidgets.QHBoxLayout(header)
        row.setContentsMargins(4, 1, 4, 1)
        row.setSpacing(3)
        title = QtWidgets.QLabel("实验控制  /  波形组件预览")
        title.setFont(QtGui.QFont("Microsoft YaHei UI", 9, QtGui.QFont.DemiBold))
        row.addWidget(title)
        row.addStretch()
        row.addWidget(QtWidgets.QLabel("通用离线配置"))
        self.selector = QtWidgets.QComboBox()
        self.selector.addItems(["AWG · 电压波形", "VSG · I/Q 基带"])
        self.selector.setMinimumWidth(180)
        self.selector.setStyleSheet("QComboBox {background: #29445f; padding: 3px; border: 0; color: white;}"
                                    "QAbstractItemView {background: #29445f; color: white;}")
        row.addWidget(self.selector)
        layout.addWidget(header)
        self.stack = QtWidgets.QStackedWidget()
        self.editors = [WaveformEditor(DeviceProfile()),
                        WaveformEditor(DeviceProfile(kind="VSG", name="VSG · I/Q 基带与载波"))]
        for editor in self.editors:
            self.stack.addWidget(editor)
            editor.adopted.connect(self._adopted)
        self.selector.currentIndexChanged.connect(self.stack.setCurrentIndex)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(body)
        examples = self.menuBar().addMenu("专用模式示例")
        for label, filename in (("AOM · 频率与幅度", "aom_tone.py"),
                                ("修正高斯 · 幅度与宽度", "corrected_gaussian.py")):
            examples.addAction(label, lambda checked=False, name=filename: self._load_example(name))
        self.statusBar().showMessage("独立组件演示 · 当前配置上限为 1 V / 1 FS · 采用后由宿主接收波形")
        self.statusBar().setStyleSheet("background: #e8eef5; color: #52647c; padding: 0px;")

    def _load_example(self, filename):
        path = Path(__file__).resolve().parents[2] / "examples" / "waveform_tasks" / filename
        try:
            self.editors[0].load_task_file(path)
            self.selector.setCurrentIndex(0)
        except (ValueError, OSError) as exc:
            self.statusBar().showMessage(str(exc))

    def _adopted(self, bundle):
        definition = bundle["definition"]
        result = bundle["result"]
        self.statusBar().showMessage(
            f"宿主已收到 {definition['kind']} / {definition['name']} · "
            f"r{bundle['revision']} · {len(result.time_s):,} 样本 · 可嵌入实验快照")

    def closeEvent(self, event):
        for editor in self.editors:
            editor.shutdown()
        super().closeEvent(event)


def main():
    import sys

    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QtGui.QFont("Microsoft YaHei UI", 9))
    window = DemoWindow()
    app.aboutToQuit.connect(lambda: [editor.shutdown() for editor in window.editors])
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
