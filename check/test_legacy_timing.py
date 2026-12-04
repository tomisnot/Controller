# -*- coding: utf-8 -*-
"""对着搬过来的旧控件做的行为检查：证明"搬"没有搬坏。"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PyQt5 import QtCore, QtTest, QtWidgets

from ctrl.legacy_timing import analog_table, dao_page, delay_generator, digit_table
from ctrl.legacy_timing.delay_generator import get_delay_table

_APP = None


def app():
    global _APP
    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


def setUpModule():
    app()


def build_window():
    app()
    from ctrl.legacy_timing.demo import LegacyTimingDemo
    window = LegacyTimingDemo()
    window.resize(1500, 980)
    window.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
    window.show()
    app().processEvents()
    return window


def click_cell(table, row, column):
    index = table.model().index(row, column)
    QtTest.QTest.mouseClick(table.viewport(), QtCore.Qt.LeftButton,
                            QtCore.Qt.NoModifier, table.visualRect(index).center())
    app().processEvents()


class MovedPagesTest(unittest.TestCase):
    def setUp(self):
        self.window = build_window()
        self.host = self.window

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()

    # ---------------------------------------------------------------- tabs
    def test_two_legacy_tabs(self):
        self.assertEqual(self.window.tabs.count(), 2)
        self.assertEqual(self.window.tabs.tabText(0), "DAO Control")
        self.assertEqual(self.window.tabs.tabText(1), "Delay Generator")
        self.assertIsInstance(self.window.controlDAO, dao_page.ControlDAO)
        self.assertIsInstance(self.window.delayGeneratorWindow,
                              delay_generator.DelayGenratorWindow)

    def test_arrays_have_legacy_shapes(self):
        host = self.host
        self.assertEqual(host.timeInstructionDO.shape, (25, 21))
        self.assertEqual(host.invertDOChart.shape, (1, 24))
        self.assertEqual(host.timeInstructionAO.shape, (8, 21))
        self.assertEqual(host.paramDG.shape, (8, 6))
        self.assertEqual(host.labelActionDOChart.dtype.kind, "U")
        self.assertEqual(host.labelActionDOChart.dtype.itemsize, 100)  # <U25
        self.assertEqual(host.timeInstructionDO.dtype, np.dtype(int))
        self.assertEqual(host.timeInstructionAO.dtype, np.dtype(float))

    # ------------------------------------------------------------- DO panel
    def test_click_flips_digital_state(self):
        panel = self.host.controlDAO.panelDO
        before = int(self.host.timeInstructionDO[1][0])
        click_cell(panel.table, 4, 1)
        self.assertEqual(int(self.host.timeInstructionDO[1][0]), 1 - before)
        click_cell(panel.table, 4, 1)
        self.assertEqual(int(self.host.timeInstructionDO[1][0]), before)

    def test_duration_row_edits_first_row(self):
        panel = self.host.controlDAO.panelDO
        panel.table.item(3, 1).setText("37")
        app().processEvents()
        self.assertEqual(int(self.host.timeInstructionDO[0][0]), 37)

    def test_step_and_action_names_land_in_arrays(self):
        panel = self.host.controlDAO.panelDO
        panel.table.item(2, 1).setText("Load")
        app().processEvents()
        self.assertEqual(str(self.host.labelStepDAOChart[0][0]), "Load")
        panel.table.item(4, 0).setText("Cooling")
        app().processEvents()
        self.assertEqual(str(self.host.labelActionDOChart[0][0]), "Cooling")

    def test_invert_checkbox_writes_invert_chart(self):
        panel = self.host.controlDAO.panelDO
        checkbox = panel.table.cellWidget(4, 21 + 2)
        self.assertIsInstance(checkbox, QtWidgets.QCheckBox)
        checkbox.setChecked(True)
        app().processEvents()
        self.assertEqual(int(self.host.invertDOChart[0][0]), 1)
        checkbox.setChecked(False)
        app().processEvents()
        self.assertEqual(int(self.host.invertDOChart[0][0]), 0)

    def test_add_and_remove_step_rebuilds_arrays(self):
        container = self.host.controlDAO
        container.whichStep("3")
        container.addStep()
        app().processEvents()
        self.assertEqual(container.nbSteps, 22)
        self.assertEqual(self.host.timeInstructionDO.shape, (25, 22))
        self.assertEqual(str(self.host.labelStepDAOChart[0][2]), "new")
        container.whichStep("3")
        container.removeStep()
        app().processEvents()
        self.assertEqual(container.nbSteps, 21)
        self.assertEqual(self.host.timeInstructionDO.shape, (25, 21))

    def test_clear_button_wipes_arrays(self):
        panel = self.host.controlDAO.panelDO
        panel.table.item(4, 0).setText("x")
        app().processEvents()
        self.host.controlDAO.editPanelEmpty()
        app().processEvents()
        # 旧版 Edit 会在 ControlDAO 内部重建数组；宿主拿的旧引用就过期了（旧版同款行为）
        container = self.host.controlDAO
        self.assertEqual(int(container.timeInstructionDO[0][0]), 0)
        self.assertEqual(int(np.sum(container.timeInstructionDO[1:])), 0)
        self.assertEqual(str(container.labelActionDOChart[0][0]), "Action")

    # ------------------------------------------------------------- AO panel
    def test_analog_value_edit(self):
        panel = self.host.controlDAO.panelAO
        panel.table.item(1, 1).setText("2.5")
        app().processEvents()
        self.assertAlmostEqual(self.host.timeInstructionAO[0][0], 2.5)

    def test_analog_channel_labels(self):
        panel = self.host.controlDAO.panelAO
        self.assertEqual(panel.table.item(1, 21 + 1).text(), "AO0")
        self.assertEqual(panel.table.item(8, 21 + 1).text(), "AO7")

    # -------------------------------------------------------- delay generator
    def test_reference_chain_matches_legacy_helper(self):
        host = self.host
        rows = [["ch0", "0", "0", "0", "0", "100"],
                ["ch1", "0", "1", "20", "1", "60"],
                ["ch2", "0", "2", "15", "3", "50"],
                ["ch3", "0", "0", "300", "0", "400"]]
        for index, values in enumerate(rows):
            host.paramDG[index][:] = values
        # 旧版 ref 编号 = 1 + 8*(DG-1) + 通道序号：1=A1 2=B1 3=C1 … 9=A2
        self.assertEqual(get_delay_table(host.paramDG)[:8],
                         [0, 100, 20, 60, 115, 70, 300, 400])

    def test_load_example_fills_both_pages(self):
        self.host.load_example()
        app().processEvents()
        self.assertGreater(int(np.sum(self.host.timeInstructionDO[1:])), 0)
        self.assertAlmostEqual(float(self.host.timeInstructionAO[0][5]), 3.4)
        self.assertEqual(str(self.host.paramDG[1][2]), "1")
        window = self.host.delayGeneratorWindow
        self.assertEqual(int(window.listeDelay[0]), 0)
        self.assertEqual(int(window.listeDelay[1]), 100)
        self.assertGreater(len(window.fig.axes), 0)

    def test_add_offset_subtracts_row_offset(self):
        host = self.host
        host.paramDG[0][:] = ["ch0", "7", "0", "10", "0", "100"]
        host.paramDG[1][:] = ["ch1", "0", "0", "0", "0", "0"]
        plain = get_delay_table(host.paramDG)
        shifted = get_delay_table(host.paramDG, True)
        self.assertEqual(plain[0], 10)
        self.assertEqual(shifted[0], 3)

class MovedFilesTest(unittest.TestCase):
    def test_moved_files_are_the_legacy_ones(self):
        backup = (r"D:\code-nosync\实验室控制代码\参考备份"
                  r"\Controller_重构前_20261101_162447\01_接手前完整版本")
        pairs = [(digit_table.__file__, backup + r"\ctrl\gui\dao\DOPanel_1.py"),
                 (analog_table.__file__, backup + r"\ctrl\gui\dao\AOPanel_1.py")]
        for moved, original in pairs:
            if not os.path.exists(original):
                self.skipTest("参考备份不在本机")
            with open(moved, "rb") as left, open(original, "rb") as right:
                self.assertEqual(left.read(), right.read(), f"{moved} 与旧版不一致")


if __name__ == "__main__":
    unittest.main()
