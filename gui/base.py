# -*- coding: utf-8 -*-
"""
gui.base — GUI 窗口基类（R31 G2 抽象层）

目标：
- 统一 gui/windows/ 与 gui/common/ 主要窗口的构造签名
- 把"每个窗口一个 (parent, tab)"约定沉淀到基类
- 提供 save_params / load_params / creationInterface 骨架，子类按需覆写
- 不强制 __init__ 参数列表：BaseWindow(parent=None, tab=None) 用默认，子类可
  覆写为更复杂的签名（DAOControl_1 那种带图表数据参数的保持原样，**暂不**强行对齐）
- 最小侵入：仅替换 class 声明行 + __init__ 前两行；不动内部逻辑

已对齐（继承 BaseWindow）：
    gui/windows/WindowAddLoops11_Le_withelectrode.py: AddLoopsWindow
    gui/windows/WindowAddInstruments8_kj1_withelectrode.py: AddInstrumentsWindow
    gui/windows/WindowCalibrations_v2_Cheng.py: CalibrationWindow
    gui/windows/WindowDelayGenerator_v2_Cheng.py: DelayGenratorWindow
    gui/windows/WindowSchlag_Cheng.py: Schlag_window
    gui/common/CountIterations_Cheng.py: IterationsControl, IterationsSL

暂不对齐（构造签名复杂，签名差异过大）：
    gui/dao/DAOControl_1.py: ControlDAO          —— (parent, labelActionDOChart, labelStepDAOChart, timeInstructionDO, ...)
    gui/dao/AOPanel_1.py: PanelAO                —— (parent, labelActionAOChart, timeInstructionAO, nbChannelsAO, nbSteps)
    gui/dao/DOPanel_1.py: PanelDO                —— (parent, labelActionDOChart, labelStepDAOChart, timeInstructionDO, invertDOChart, ...)
    gui/common/DialogExpName_Cheng.py: TestDialog —— ()

替代方案：这些类若要 BaseWindow 化，可在子类 __init__ 头部显式
super().__init__(parent=parent, tab=tab) 完成 QWidget.__init__ 工作。
"""

from __future__ import annotations

from PyQt5 import QtWidgets


class BaseWindow(QtWidgets.QWidget):
    """
    GUI 窗口基类（R31 G2 引入）

    提供：
    - 统一属性 self.parent_window / self.tab（约定）
    - creationInterface() 抽象约定（子类构造时调此方法构建 UI）
    - save_params(dirname) / load_params(dirname) 骨架（默认 no-op）

    不强制 __init__ 签名——子类可覆写为 (parent, tab) / (parent) / () 等任意。
    默认 __init__(parent=None, tab=None) 满足最常见的 5+2=7 个已对齐窗口。
    """

    def __init__(self, parent=None, tab=None):
        # 不调 QWidget.__init__(self) 让子类自由选择 Qt 父类
        # （部分窗口实际继承 QDialog/QLineEdit 等——见 Dialog_window）
        # 见各子类 __init__ 显式 super().__init__() 或 QtWidgets.Xxx.__init__()
        self.parent_window = parent  # 约定：外部 parent（ExpControl）
        self.tab = tab              # 约定：所属 QTabWidget 页
        self.dirname = None         # 由 save_params/load_params 注入
        self._initialized = False

    # ------------------------------------------------------------------
    # 抽象约定
    # ------------------------------------------------------------------
    def creationInterface(self):
        """子类覆写：构建 UI。默认 no-op。"""
        self._initialized = True

    # ------------------------------------------------------------------
    # save_params / load_params 骨架
    # ------------------------------------------------------------------
    def save_params(self, dirname):
        """把当前窗口参数保存到 dirname/ 子目录。默认 no-op（子类覆写）。"""
        self.dirname = dirname
        return None

    def load_params(self, dirname):
        """从 dirname/ 加载参数到当前窗口。默认 no-op（子类覆写）。"""
        self.dirname = dirname
        return None

    # ------------------------------------------------------------------
    # 便利方法：暴露给 ExpControl 的统一状态查询
    # ------------------------------------------------------------------
    def is_ready(self) -> bool:
        """返回 True 表示窗口已就绪（参数齐/可执行实验）。默认 True，子类可覆写。"""
        return True

    def __repr__(self):
        return f"<{type(self).__name__} parent={self.parent_window!r} tab={self.tab!r}>"
