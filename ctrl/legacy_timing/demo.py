# -*- coding: utf-8 -*-
"""旧版时序两页的独立演示宿主。

页面代码是原样搬运的（见 README），本文件只替代旧版主窗口 `ControlExp_v20.py`
里那两段 tab 装配（L1271-1298、L1353-1369、L1413-1421）与数组初始化（L870-892），
把设备、线程、NI 卡、GPIB 全部拿掉，只留"打开就能看、能点、能画图"。

原样保留的东西（不要"优化"）：
  * 数组形状/类型、列宽、行序、六色通道色、Invert 列、时长行位置；
  * 点击翻转、拖动框选、空格翻转/批量赋值、双击编辑；
  * 延时发生器的 8 行 × 2 沿、Ref. 链式引用、add offset、matplotlib 预览、
    "Resolution (ns)" 只影响绘图采样；
  * 旧版的中文/英文标签与弹窗文案。

演示宿主自己加的东西只有三件：工具条上的"载入示例 / 清空 / 说明"，状态栏摘要，
以及启动时不连接任何设备。
"""
from __future__ import annotations

import sys

import numpy as np
from PyQt5 import QtWidgets

from . import dao_page as DAOControl
from . import delay_generator as WindowDelayGenerator


class LegacyTimingDemo(QtWidgets.QMainWindow):
    """旧版 `ExpControl` 的最小替身：只保留两个时序 tab 需要的属性。"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("旧版时序两页 · 原样搬运演示（无设备后端）")
        self.resize(1520, 980)

        # ---- 以下初始化照抄 ControlExp_v20.py L870-892、L963 ----
        self.nbChannelsDO = 24
        self.nbSteps = 21
        self.nbChannelsAO = 8
        self.time_resolution = 1

        self.labelActionDOChart = np.asarray([["Action"] * self.nbChannelsDO], dtype=(np.str_, 25))
        self.labelStepDAOChart = np.asarray([["Step"] * self.nbSteps], dtype=(np.str_, 25))
        self.timeInstructionDO = np.zeros((self.nbChannelsDO + 1, self.nbSteps), dtype=int)
        self.invertDOChart = np.zeros((1, self.nbChannelsDO), dtype=int)
        self.labelActionAOChart = np.asarray([["Action"] * self.nbChannelsAO], dtype=(np.str_, 25))
        self.timeInstructionAO = np.zeros((self.nbChannelsAO, self.nbSteps), dtype=float)
        self.paramDG = np.asarray([["0"] * 6] * 8, dtype=(np.str_, 25))

        # ---- 以下 tab 装配照抄 ControlExp_v20.py L1274-1298 ----
        self.tabs = QtWidgets.QTabWidget()
        self.tab_DAOcontrol = QtWidgets.QWidget()
        self.tab_DelayGenerator = QtWidgets.QWidget()
        self.tabs.addTab(self.tab_DAOcontrol, "DAO Control")
        self.tabs.addTab(self.tab_DelayGenerator, "Delay Generator")
        self.setCentralWidget(self.tabs)

        self.initTab_DAOcontrol()
        self.initTab_DelayGenerator()

        self._build_demo_bar()
        self._sync_status()

    # ------------------------------------------------------------------ tabs
    def initTab_DAOcontrol(self):
        """照抄 ControlExp_v20.py L1353-1369。"""
        self.controlDAO = DAOControl.ControlDAO(
            parent=self,
            labelActionDOChart=self.labelActionDOChart,
            labelStepDAOChart=self.labelStepDAOChart,
            timeInstructionDO=self.timeInstructionDO,
            invertDOChart=self.invertDOChart,
            labelActionAOChart=self.labelActionAOChart,
            timeInstructionAO=self.timeInstructionAO,
            nbChannelsAO=self.nbChannelsAO,
            nbChannelsDO=self.nbChannelsDO,
            nbSteps=self.nbSteps,
            tab=self.tab_DAOcontrol,
        )

    def initTab_DelayGenerator(self):
        """照抄 ControlExp_v20.py L1413-1421。"""
        self.delayGeneratorWindow = WindowDelayGenerator.DelayGenratorWindow(
            parent=self,
            tab=self.tab_DelayGenerator,
        )
        self.delayGeneratorWindow.editParamDGSignal.connect(self.getParamDG)

    def getParamDG(self):
        """照抄 ControlExp_v20.py L1504-1508。"""
        self.paramDG = self.delayGeneratorWindow.paramDG

    # ------------------------------------------------------- demo-only parts
    def _build_demo_bar(self):
        bar = self.addToolBar("演示")
        bar.setMovable(False)
        for text, slot, tip in (
            ("载入示例", self.load_example, "填一份装载/MOT/斜坡的示例时序与延时表"),
            ("清空（旧版初始状态）", self.reset_all, "回到旧版刚启动时的全零 21 步"),
            ("说明", self.show_about, "这一页改了什么、没改什么"),
        ):
            action = QtWidgets.QAction(text, self)
            action.setToolTip(tip)
            action.triggered.connect(slot)
            bar.addAction(action)
        bar.addSeparator()
        info = QtWidgets.QLabel("演示宿主 · 不连接设备、不下发序列")
        info.setStyleSheet("color:#666; padding-left:6px;")
        bar.addWidget(info)

    def _sync_status(self):
        total = int(sum(int(value) for value in self.timeInstructionDO[0]))
        self.statusBar().showMessage(
            f"Nb Steps {self.nbSteps} · 总时长 {total} µs · "
            f"Time resolution {self.time_resolution} µs · paramDG {self.paramDG.shape}")

    def load_example(self):
        """就地写数组（面板持有的是同一份引用），再让两条页刷新。"""
        self.timeInstructionDO[:] = 0
        self.invertDOChart[:] = 0
        self.timeInstructionAO[:] = 0.0
        self.labelStepDAOChart[:] = "Step"
        self.labelActionDOChart[:] = "Action"
        self.labelActionAOChart[:] = "Action"

        durations = [10, 10, 20, 5, 5, 30, 40, 40, 100, 50, 50, 20, 20, 10, 10, 200, 100, 100, 50, 50, 50]
        self.timeInstructionDO[0, : len(durations)] = durations
        for column, name in enumerate(["Load", "MOT", "Ramp", "Excite", "Hold", "Deexc", "Read", "Repump"]):
            self.labelStepDAOChart[0][column] = name
        for channel, name in (
            (0, "Cooling"), (2, "MOT"), (3, "Ramp"), (4, "Excite"), (5, "Rydberg"),
            (6, "MW"), (7, "Readout"), (8, "Camera"), (9, "Trigger"), (21, "Dummy"),
        ):
            self.labelActionDOChart[0][channel] = name

        for channel, (start, stop) in {
            0: (0, 3), 2: (3, 4), 4: (4, 5), 6: (5, 7), 8: (7, 9),
            11: (8, 10), 13: (10, 12), 15: (12, 15), 18: (15, 17), 22: (17, 19),
        }.items():
            self.timeInstructionDO[channel + 1, start:stop] = 1
        self.timeInstructionDO[21, 0] = 1
        self.timeInstructionDO[21, 19] = 1
        self.invertDOChart[0][3] = 1
        self.invertDOChart[0][17] = 1

        analog = {
            0: [(2, 0.5), (3, 1.2), (5, 3.4), (7, 0.8), (9, -1.5), (15, 2.2)],
            1: [(1, 0.4), (3, 0.9), (4, 2.1)],
            2: [(5, -0.7), (7, -2.5), (10, 0.0)],
        }
        for channel, points in analog.items():
            for position, (column, value) in enumerate(points):
                stop = points[position + 1][0] if position + 1 < len(points) else self.nbSteps
                self.timeInstructionAO[channel, column:stop] = value
        for channel, name in ((0, "X electrode"), (1, "Y electrode"), (2, "Z electrode")):
            self.labelActionAOChart[0][channel] = name

        self.controlDAO.updateCharts(
            self.labelActionDOChart, self.labelStepDAOChart, self.timeInstructionDO,
            self.invertDOChart, self.labelActionAOChart, self.timeInstructionAO,
            self.nbChannelsAO, self.nbChannelsDO, self.nbSteps)

        rows = [["ch0", "0", "0", "0", "0", "100"],
                ["ch1", "0", "1", "20", "1", "60"],
                ["ch2", "0", "2", "15", "3", "50"],
                ["ch3", "0", "0", "300", "0", "400"],
                ["ch4", "0", "0", "40", "0", "120"],
                ["ch5", "0", "0", "80", "0", "160"],
                ["ch6", "0", "0", "120", "0", "200"],
                ["ch7", "0", "0", "160", "0", "240"]]
        for row, values in enumerate(rows):
            self.paramDG[row][: len(values)] = values
        self.delayGeneratorWindow.load_params_DG()
        self._sync_status()

    def reset_all(self):
        self.timeInstructionDO[:] = 0
        self.invertDOChart[:] = 0
        self.timeInstructionAO[:] = 0.0
        self.labelStepDAOChart[:] = "Step"
        self.labelActionDOChart[:] = "Action"
        self.labelActionAOChart[:] = "Action"
        self.controlDAO.updateCharts(
            self.labelActionDOChart, self.labelStepDAOChart, self.timeInstructionDO,
            self.invertDOChart, self.labelActionAOChart, self.timeInstructionAO,
            self.nbChannelsAO, self.nbChannelsDO, self.nbSteps)
        self.paramDG[:] = "0"
        self.delayGeneratorWindow.load_params_DG()
        self._sync_status()

    def show_about(self):
        QtWidgets.QMessageBox.information(
            self, "关于这一页",
            "两页控件是从参考备份原样搬过来的：\n"
            "  ctrl/gui/dao/DOPanel_1.py        → digit_table.py（逐字）\n"
            "  ctrl/gui/dao/AOPanel_1.py        → analog_table.py（逐字）\n"
            "  ctrl/gui/dao/DAOControl_1.py     → dao_page.py（只改 2 行 import）\n"
            "  gui/windows/WindowDelayGenerator_v2_Cheng.py → delay_generator.py（去掉 BaseWindow）\n\n"
            "去掉了：bridge、NI DAQ、GPIB、实验线程、Write/Start 下发。\n"
            "没有改：颜色、列宽、行序、快捷键、Invert、Ref. 链、matplotlib 预览。")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    smoke = "--smoke" in argv
    if smoke:
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    window = LegacyTimingDemo()
    window.show()
    if smoke:
        app.processEvents()
        print("legacy timing demo: tabs=%d steps=%d paramDG=%s"
              % (window.tabs.count(), window.nbSteps, window.paramDG.shape))
        window.close()
        return 0
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
