# -*- coding: utf-8 -*-
"""
完整的数字输出（DO）控制面板代码
包含：单个点击改色、鼠标滑动批量改色、通道动作标签固定大小、反向逻辑配置等功能
依赖：PyQt5、numpy
"""
from PyQt5 import QtWidgets, QtCore
import sys
import numpy as np

# -------------------------- 全局颜色定义（RGB值，0-255） --------------------------
noCol = [224, 224, 224]    # 默认灰色（通道关闭状态）
blue = [102, 178, 255]     # 通道开启颜色1
orange = [255, 178, 102]   # 通道开启颜色2
yellow = [255, 255, 102]   # 通道开启颜色3
purple = [178, 140, 255]   # 通道开启颜色4
green = [152, 255, 152]    # 通道开启颜色5
red = [255, 102, 102]      # 通道开启颜色6
colorChart = [red, orange, yellow, green, blue, purple]  # 颜色循环列表
# ----------------------------------------------------------------------------------


class ButtonDO(QtWidgets.QPushButton):
    '''
    颜色按钮：表示DO通道在某一步骤的状态（点击切换，支持批量拖动修改）
    '''
    def __init__(self, parent, lineIndex, columnIndex, timeInstructionDO):
        QtWidgets.QPushButton.__init__(self, "", parent)
        self.lineIndex = lineIndex  # 通道索引（行）
        self.columnIndex = columnIndex  # 步骤索引（列）
        self.timeInstructionDO = timeInstructionDO  # 状态数据数组（关联底层数据）
        
        # 从数据数组读取初始状态（0=关，1=开）
        self.state = bool(self.timeInstructionDO[self.lineIndex + 1][self.columnIndex])
        self.parent = parent
        
        # 初始化按钮样式和交互
        self.paramButton()

    def paramButton(self):
        '''设置按钮初始样式（颜色、边框）'''
        # 状态→颜色映射
        rgbCode = noCol if not self.state else colorChart[self.lineIndex % 6]
        
        # 通过QSS设置样式
        self.setStyleSheet(f"""
            QWidget {{
                background-color: rgb({rgbCode[0]}, {rgbCode[1]}, {rgbCode[2]});
                border-style: outset;
                border-width: 1px;
                border-color: rgb(200, 200, 200);
            }}
            QWidget:hover {{  # 鼠标悬浮时边框高亮
                border-color: rgb(0, 128, 255);
                border-width: 2px;
            }}
        """)
        
        self.setCheckable(True)  # 支持勾选状态（视觉反馈）
        self.clicked.connect(self.changeStatus)  # 单个点击事件绑定

    def changeStatus(self):
        '''单个点击切换状态和颜色'''
        self.state = not self.state
        # 同步更新底层数据数组
        self.timeInstructionDO[self.lineIndex + 1][self.columnIndex] = 1 if self.state else 0
        
        # 更新颜色
        rgbCode = colorChart[self.lineIndex % 6] if self.state else noCol
        self.setStyleSheet(f"""
            QWidget {{
                background-color: rgb({rgbCode[0]}, {rgbCode[1]}, {rgbCode[2]});
                border-style: outset;
                border-width: 1px;
                border-color: rgb(200, 200, 200);
            }}
            QWidget:hover {{
                border-color: rgb(0, 128, 255);
                border-width: 2px;
            }}
        """)


class CheckBoxDO(QtWidgets.QCheckBox):
    '''
    复选框：控制DO通道是否反向输出（勾选=反向）
    '''
    def __init__(self, parent, lineIndex, invertDOChart):
        QtWidgets.QCheckBox.__init__(self, "", parent)
        self.lineIndex = lineIndex  # 通道索引
        self.invertDOChart = invertDOChart  # 反向状态数据数组
        self.state = bool(self.invertDOChart[0][self.lineIndex])  # 初始状态
        self.parent = parent
        
        self.configBox()

    def configBox(self):
        '''初始化复选框状态'''
        self.setChecked(self.state)
        self.stateChanged.connect(self.changeStatus)  # 状态变化事件绑定

    def changeStatus(self, status):
        '''同步反向状态到底层数据数组'''
        self.invertDOChart[0][self.lineIndex] = 1 if status == QtCore.Qt.Checked else 0


class LabelActionDO(QtWidgets.QLineEdit):
    '''
    输入框：DO通道动作标签（固定大小，文本变化同步到底层数组）
    '''
    def __init__(self, parent, lineIndex, labelActionDOChart):
        QtWidgets.QLineEdit.__init__(self, "", parent)
        self.lineIndex = lineIndex  # 通道索引
        self.parent = parent
        self.labelActionDOChart = labelActionDOChart  # 动作标签数据数组
        
        # 初始化文本和固定大小（核心修改：列0大小不变）
        self.setText(str(self.labelActionDOChart[0][self.lineIndex]))
        #self.setFixedSize(120, 25)  # 固定宽120px，高25px（可按需调整）
        
        # 文本变化事件绑定（同步数据）
        self.textChanged[str].connect(self.onChanged)

    def onChanged(self, text):
        '''文本变化时更新底层数据数组'''
        self.labelActionDOChart[0][self.lineIndex] = text


class LabelChannelDO(QtWidgets.QLabel):
    '''
    标签：DO通道名称（固定格式：DIO A0/A1...B0/B1...）
    '''
    def __init__(self, parent, lineIndex):
        QtWidgets.QLabel.__init__(self, "", parent)
        self.lineIndex = lineIndex  # 通道索引
        self.parent = parent
        self.writeLabel()

    def writeLabel(self):
        '''按工业规范生成通道名称'''
        group = self.lineIndex // 8  # 8个通道一组（A/B/C...）
        num = self.lineIndex % 8     # 组内序号（0-7）
        if group == 0:
            text = f"DIO A{num}"
        elif group == 1:
            text = f"DIO B{num}"
        elif group == 2:
            text = f"DIO C{num}"
        else:
            text = f"DIO D{num}"  # 支持更多组扩展
        self.setText(text)


class LabelStepDO(QtWidgets.QLineEdit):
    '''
    输入框：步骤名称（文本变化同步到底层数组）
    '''
    def __init__(self, parent, columnIndex, labelStepDAOChart):
        QtWidgets.QLineEdit.__init__(self, "", parent)
        self.columnIndex = columnIndex  # 步骤索引
        self.parent = parent
        self.labelStepDAOChart = labelStepDAOChart  # 步骤标签数据数组
        
        # 初始化文本
        self.setText(str(self.labelStepDAOChart[0][self.columnIndex]))
        # 文本变化事件绑定（同步数据）
        self.textChanged[str].connect(self.onChanged)

    def onChanged(self, text):
        '''文本变化时更新底层数据数组'''
        self.labelStepDAOChart[0][self.columnIndex] = text


class LabelTimeStepDO(QtWidgets.QLineEdit):
    '''
    输入框：步骤时长（单位μs，文本变化同步到底层数组）
    '''
    def __init__(self, parent, columnIndex, timeInstructionDO):
        QtWidgets.QLineEdit.__init__(self, "", parent)
        self.columnIndex = columnIndex  # 步骤索引
        self.parent = parent
        self.timeInstructionDO = timeInstructionDO  # 时长数据数组（第0行）
        
        # 初始化文本
        self.setText(str(self.timeInstructionDO[0][self.columnIndex]))
        # 文本变化事件绑定（同步数据）
        self.textChanged[str].connect(self.onChanged)

    def onChanged(self, text):
        '''文本变化时更新底层数据数组（确保为整数）'''
        if text:
            self.timeInstructionDO[0][self.columnIndex] = int(text)


class PanelDO(QtWidgets.QWidget):
    '''
    DO面板主类：整合所有控件，支持单个点击改色、鼠标滑动批量改色
    '''
    def __init__(self, parent, labelActionDOChart, labelStepDAOChart, timeInstructionDO, invertDOChart, nbChannelsDO, nbSteps):
        QtWidgets.QWidget.__init__(self, parent)
        self.parent = parent
        # 底层数据数组（与上层ControlDAO关联）
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        # 配置参数
        self.nbChannelsDO = nbChannelsDO  # DO通道数
        self.nbSteps = nbSteps            # 控制步骤数
        
        # -------------------------- 拖动批量控制相关变量 --------------------------
        self.is_dragging = False  # 是否处于拖动批量模式
        self.target_state = True  # 批量修改的目标状态（True=开启，False=关闭）
        # --------------------------------------------------------------------------
        
        # 构建UI布局
        self.creationInterface()

    def creationInterface(self):
        '''构建网格布局，添加所有控件'''
        grid = QtWidgets.QGridLayout()

        # 1. 添加DO状态按钮（核心控件：行=通道+4，列=步骤+1）
        i = 0  # 通道索引（行）
        j = 0  # 步骤索引（列）
        while i < self.nbChannelsDO:
            while j < self.nbSteps:
                btn = ButtonDO(self, i, j, self.timeInstructionDO)
                # 给按钮设置唯一名称（用于查找）
                btn.setObjectName(f"btn_do_{i}_{j}")
                # 启用鼠标跟踪（拖动时检测鼠标经过）
                btn.setMouseTracking(True)
                grid.addWidget(btn, i + 4, j + 1)  # 行从4开始（预留步骤信息行）
                j += 1
            j = 0
            i += 1

        # 2. 添加通道动作标签（列0，行=通道+4）
        i = 0
        while i < self.nbChannelsDO:
            label = LabelActionDO(self, i, self.labelActionDOChart)
            grid.addWidget(label, i + 4, 0)
            i += 1

        # 3. 添加通道名称标签（列=步骤数+1，行=通道+4）
        i = 0
        while i < self.nbChannelsDO:
            label = LabelChannelDO(self, i)
            grid.addWidget(label, i + 4, self.nbSteps + 1)
            i += 1

        # 4. 添加反向输出复选框（列=步骤数+2，行=通道+4）
        i = 0
        while i < self.nbChannelsDO:
            checkbox = CheckBoxDO(self, i, self.invertDOChart)
            grid.addWidget(checkbox, i + 4, self.nbSteps + 2)
            i += 1

        # 5. 添加步骤序号（行1，列=步骤+1）
        j = 0
        while j < self.nbSteps:
            label = QtWidgets.QLabel(str(j + 1), self)
            label.setAlignment(QtCore.Qt.AlignCenter)
            grid.addWidget(label, 1, j + 1)
            j += 1

        # 6. 添加步骤名称输入框（行2，列=步骤+1）
        j = 0
        while j < self.nbSteps:
            label = LabelStepDO(self, j, self.labelStepDAOChart)
            grid.addWidget(label, 2, j + 1)
            j += 1

        # 7. 添加步骤时长输入框（行3，列=步骤+1）
        j = 0
        while j < self.nbSteps:
            label = LabelTimeStepDO(self, j, self.timeInstructionDO)
            grid.addWidget(label, 3, j + 1)
            j += 1

        # 8. 添加反向通道标题（行3，列=步骤数+1~+2，跨列居中）
        label_inversion = QtWidgets.QLabel("Inverted Channels", self)
        label_inversion.setAlignment(QtCore.Qt.AlignCenter)
        grid.addWidget(label_inversion, 3, self.nbSteps + 1, 1, 2)

        # 9. 添加面板标题（行0，跨所有列居中）
        label_panel = QtWidgets.QLabel("Digital Outputs Controller (in μs)", self)
        label_panel.setAlignment(QtCore.Qt.AlignCenter)
        grid.addWidget(label_panel, 0, 0, 1, self.nbSteps + 3)

        # 设置面板布局
        self.setLayout(grid)

    # -------------------------- 鼠标事件：拖动批量改色 --------------------------
    def mousePressEvent(self, event):
        '''鼠标按下：开启批量拖动模式'''
        if event.button() == QtCore.Qt.LeftButton:
            # 查找鼠标位置下的ButtonDO控件
            clicked_btn = self.childAt(event.pos())
            if isinstance(clicked_btn, ButtonDO):
                self.is_dragging = True
                # 目标状态：初始点击按钮的反向（点击关闭→批量开启，点击开启→批量关闭）
                self.target_state = not clicked_btn.state
                # 先修改当前点击的按钮状态
                self._update_button_state(clicked_btn)
                # 鼠标样式改为十字（提示批量模式）
                self.setCursor(QtCore.Qt.CrossCursor)

    def mouseMoveEvent(self, event):
        '''鼠标拖动：批量修改经过的按钮状态'''
        if self.is_dragging:
            # 查找鼠标位置下的ButtonDO控件
            hovered_btn = self.childAt(event.pos())
            if isinstance(hovered_btn, ButtonDO):
                self._update_button_state(hovered_btn)

    def mouseReleaseEvent(self, event):
        '''鼠标释放：关闭批量拖动模式'''
        if event.button() == QtCore.Qt.LeftButton and self.is_dragging:
            self.is_dragging = False
            # 恢复默认鼠标样式
            self.setCursor(QtCore.Qt.ArrowCursor)

    def _update_button_state(self, btn):
        '''内部方法：统一更新按钮状态、颜色和底层数据'''
        # 更新按钮状态
        btn.state = self.target_state
        # 同步底层数据数组
        btn.timeInstructionDO[btn.lineIndex + 1][btn.columnIndex] = 1 if self.target_state else 0
        # 更新按钮颜色
        rgbCode = colorChart[btn.lineIndex % 6] if self.target_state else noCol
        # 应用新样式
        btn.setStyleSheet(f"""
            QWidget {{
                background-color: rgb({rgbCode[0]}, {rgbCode[1]}, {rgbCode[2]});
                border-style: outset;
                border-width: 1px;
                border-color: rgb(200, 200, 200);
            }}
            QWidget:hover {{
                border-color: rgb(0, 128, 255);
                border-width: 2px;
            }}
        """)


# -------------------------- 测试代码（可独立运行验证功能） --------------------------
if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    
    # 初始化测试数据（模拟上层ControlDAO传入的参数）
    nbChannelsDO = 8    # 8个DO通道
    nbSteps = 6         # 6个控制步骤
    labelActionDOChart = np.asarray([["Action"] * nbChannelsDO], dtype=(np.str_, 25))
    labelStepDAOChart = np.asarray([["Step"] * nbSteps], dtype=(np.str_, 25))
    timeInstructionDO = np.zeros((nbChannelsDO + 1, nbSteps), dtype=int)  # 第0行=时长，其余=状态
    invertDOChart = np.zeros((1, nbChannelsDO), dtype=int)                # 反向状态
    
    # 创建DO面板并显示
    window = PanelDO(
        parent=None,
        labelActionDOChart=labelActionDOChart,
        labelStepDAOChart=labelStepDAOChart,
        timeInstructionDO=timeInstructionDO,
        invertDOChart=invertDOChart,
        nbChannelsDO=nbChannelsDO,
        nbSteps=nbSteps
    )
    window.resize(800, 400)  # 设置窗口大小
    window.setWindowTitle("DO Controller Test")
    window.show()
    
    sys.exit(app.exec_())