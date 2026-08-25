# -*- coding: utf-8 -*-
"""
Created on Fri Oct 31 19:28:37 2025

@author: AtomA
"""

import sys
import os
from PyQt5 import QtGui, QtCore, QtWidgets
from PyQt5.QtGui import QFont
import numpy as np

# 导入您的模块
import DAOControl_1 as DAOControl

class TestDAOControl(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DAO Control Test")
        self.setGeometry(100, 100, 1200, 800)
        
        # 初始化测试数据
        self.initTestData()
        self.setupUI()
        
        # 定时器用于定期检查变量状态
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.checkVariableState)
        self.timer.start(1000)  # 每秒检查一次
        
    def initTestData(self):
        """初始化测试用的数据"""
        self.nbSteps = 5
        self.nbChannelsDO = 8
        self.nbChannelsAO = 4
        
        # 初始化数组
        self.labelActionDOChart = np.asarray([["Action"] * self.nbChannelsDO], dtype=(np.str_, 25))
        self.labelStepDAOChart = np.asarray([["Step"] * self.nbSteps], dtype=(np.str_, 25))
        self.timeInstructionDO = np.zeros((self.nbChannelsDO + 1, self.nbSteps), dtype=int)
        self.invertDOChart = np.zeros((1, self.nbChannelsDO), dtype=int)
        self.labelActionAOChart = np.asarray([["Action"] * self.nbChannelsAO], dtype=(np.str_, 25))
        self.timeInstructionAO = np.zeros((self.nbChannelsAO, self.nbSteps), dtype=float)
        
        # 设置一些初始值用于测试
        self.timeInstructionDO[0] = [1000, 2000, 3000, 4000, 5000]  # 时间指令
        for i in range(self.nbChannelsDO):
            self.labelActionDOChart[0][i] = f"DO_Action_{i+1}"
        for j in range(self.nbSteps):
            self.labelStepDAOChart[0][j] = f"Step_{j+1}"
    
    def setupUI(self):
        """设置用户界面"""
        central_widget = QtWidgets.QWidget()
        self.setCentralWidget(central_widget)
        self.layout = QtWidgets.QVBoxLayout(central_widget)
        
        # 创建标签页
        self.tabs = QtWidgets.QTabWidget()                
        self.tab_DAOcontrol = QtWidgets.QWidget()
        self.tabs.addTab(self.tab_DAOcontrol, "DAO Control")
        self.layout.addWidget(self.tabs)
        
        # 初始化 DAO Control 标签页
        self.initTab_DAOcontrol()
        
        # 添加调试信息显示区域
        self.setupDebugArea()
    
    def initTab_DAOcontrol(self):
        """创建 Digital 和 Analog Control 面板"""
        # 创建控制面板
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
            tab=self.tab_DAOcontrol
        )
        
        # 设置布局
        layout = QtWidgets.QVBoxLayout(self.tab_DAOcontrol)
        layout.addWidget(self.controlDAO)
        
        # 初始化面板
        self.controlDAO.editPanel()
        
        # 保存引用
        self.timeInstructionDO = self.controlDAO.timeInstructionDO
    
    def setupDebugArea(self):
        """设置调试信息显示区域"""
        # 调试信息组
        debug_group = QtWidgets.QGroupBox("调试信息")
        debug_layout = QtWidgets.QVBoxLayout(debug_group)
        
        # 文本显示区域
        self.debug_text = QtWidgets.QTextEdit()
        self.debug_text.setMaximumHeight(200)
        self.debug_text.setFont(QFont("Courier", 8))
        debug_layout.addWidget(self.debug_text)
        
        # 手动检查按钮
        check_btn = QtWidgets.QPushButton("手动检查变量状态")
        check_btn.clicked.connect(self.checkVariableState)
        debug_layout.addWidget(check_btn)
        
        # 打印完整数组按钮
        full_array_btn = QtWidgets.QPushButton("打印完整 timeInstructionDO 数组")
        full_array_btn.clicked.connect(self.printFullArray)
        debug_layout.addWidget(full_array_btn)
        
        self.layout.addWidget(debug_group)
    
    def checkVariableState(self):
        """检查变量状态"""
        try:
            debug_info = []
            debug_info.append(f"=== 变量状态检查 - {time.strftime('%H:%M:%S')} ===")
            
            # 检查 timeInstructionDO 的状态
            debug_info.append("\n1. timeInstructionDO 状态:")
            debug_info.append(f"   数组形状: {self.timeInstructionDO.shape}")
            debug_info.append(f"   第一行(时间值): {self.timeInstructionDO[0]}")
            
            # 检查是否有变化
            if hasattr(self, 'last_time_values'):
                changes = np.any(self.last_time_values != self.timeInstructionDO[0])
                debug_info.append(f"   与上次比较是否有变化: {changes}")
            
            # 保存当前值用于下次比较
            self.last_time_values = self.timeInstructionDO[0].copy()
            
            # 检查 controlDAO 中的值
            if hasattr(self, 'controlDAO'):
                debug_info.append(f"\n2. controlDAO.timeInstructionDO 状态:")
                debug_info.append(f"   第一行(时间值): {self.controlDAO.timeInstructionDO[0]}")
                
                # 检查两个引用是否一致
                same_reference = self.timeInstructionDO is self.controlDAO.timeInstructionDO
                debug_info.append(f"   引用是否相同: {same_reference}")
                
                # 检查值是否一致
                values_equal = np.array_equal(self.timeInstructionDO, self.controlDAO.timeInstructionDO)
                debug_info.append(f"   值是否相等: {values_equal}")
            
            # 显示调试信息
            self.debug_text.append("\n".join(debug_info))
            
            # 自动滚动到底部
            self.debug_text.verticalScrollBar().setValue(
                self.debug_text.verticalScrollBar().maximum()
            )
            
        except Exception as e:
            self.debug_text.append(f"检查变量状态时出错: {str(e)}")
    
    def printFullArray(self):
        """打印完整的 timeInstructionDO 数组"""
        try:
            debug_info = []
            debug_info.append("\n=== 完整 timeInstructionDO 数组 ===")
            debug_info.append(f"数组形状: {self.timeInstructionDO.shape}")
            
            # 打印数组内容
            for i in range(self.timeInstructionDO.shape[0]):
                row_label = "时间行" if i == 0 else f"DO通道{i}"
                debug_info.append(f"{row_label}: {self.timeInstructionDO[i]}")
            
            self.debug_text.append("\n".join(debug_info))
            
        except Exception as e:
            self.debug_text.append(f"打印完整数组时出错: {str(e)}")

def main():
    app = QtWidgets.QApplication(sys.argv)
    
    # 测试窗口
    test_window = TestDAOControl()
    test_window.show()
    
    # 在控制台也打印一些信息
    print("DAO Control 测试程序已启动")
    print("请在GUI中修改时间值并观察变量更新情况")
    
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()