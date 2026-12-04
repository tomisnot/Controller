# -*- coding: utf-8 -*-
"""
修改说明：
1. Add/Remove按钮改为水平排列
2. 缩小顶部操作栏与DO表之间的间距
"""

from PyQt5 import QtWidgets, QtCore
import numpy as np
from . import digit_table as DOPanel
from . import analog_table as AOPanel


class ControlDAO(QtWidgets.QWidget) :
    def __init__(self,parent,labelActionDOChart,labelStepDAOChart,timeInstructionDO,\
                invertDOChart,labelActionAOChart,timeInstructionAO,nbChannelsAO,\
                nbChannelsDO,nbSteps, tab) :
                    
        QtWidgets.QWidget.__init__(self,parent)
        self.parent = parent
        
        #DAO基础信息
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        self.nbChannelsDO = nbChannelsDO
        self.labelActionAOChart = labelActionAOChart
        self.timeInstructionAO = timeInstructionAO
        self.nbChannelsAO = nbChannelsAO
        self.nbSteps = nbSteps
        
        self.tab = tab
        self.compteurEdition = 0
        self.creationInterface()

    def creationInterface(self):
        # ---------- 总布局：垂直布局（顶部操作栏 + 下方DO/AO面板） ----------
        self.layout = QtWidgets.QVBoxLayout()
        self.layout.setContentsMargins(2, 2, 2, 2)
        self.layout.setSpacing(2)  # 缩小总布局的间距（减少顶部与DO表的空隙）
        
        # ---------- 顶部操作栏：水平布局（最小化高度） ----------
        topLayout = QtWidgets.QHBoxLayout()
        topLayout.setContentsMargins(2, 2, 2, 2)
        topLayout.setSpacing(5)  # 操作栏内组件间距
        
        # 1. 步骤数（Nb Steps）
        subsublayout1 = QtWidgets.QHBoxLayout()
        subsublayout1.setSpacing(3)
        self.labelStep = QtWidgets.QLabel("Nb Steps")
        subsublayout1.addWidget(self.labelStep)
        self.leStep = QtWidgets.QLineEdit(str(self.nbSteps))
        self.leStep.textChanged[str].connect(self.onChanged)
        self.leStep.setMaximumSize(60, 25)
        subsublayout1.addWidget(self.leStep)
        topLayout.addLayout(subsublayout1)
        
        # 2. Edit按钮
        self.editPanelButton = QtWidgets.QPushButton("Edit")
        self.editPanelButton.clicked.connect(self.editPanelEmpty)
        self.editPanelButton.setMaximumSize(50, 25)
        topLayout.addWidget(self.editPanelButton)
        
        # 3. 步骤操作（Step N°）
        subsublayout2 = QtWidgets.QHBoxLayout()
        subsublayout2.setSpacing(3)
        self.labelStepAR = QtWidgets.QLabel("Step N°")
        subsublayout2.addWidget(self.labelStepAR)
        self.leStepAR = QtWidgets.QLineEdit("")
        self.leStepAR.textChanged[str].connect(self.whichStep)
        self.leStepAR.setMaximumSize(60, 25)
        subsublayout2.addWidget(self.leStepAR)
        topLayout.addLayout(subsublayout2)
        
        # ---------- Add/Remove按钮改为水平排列 ----------
        subsublayout3 = QtWidgets.QHBoxLayout()  # 改为水平布局
        subsublayout3.setSpacing(3)  # 按钮间距
        self.AddStepButton = QtWidgets.QPushButton("Add")
        self.AddStepButton.clicked.connect(self.addStep)
        self.AddStepButton.setMaximumSize(50, 25)
        subsublayout3.addWidget(self.AddStepButton)
        
        self.RemoveStepButton = QtWidgets.QPushButton("Remove")
        self.RemoveStepButton.clicked.connect(self.removeStep)
        self.RemoveStepButton.setMaximumSize(50, 25)
        subsublayout3.addWidget(self.RemoveStepButton)
        topLayout.addLayout(subsublayout3)
        
        topLayout.addStretch(1)  # 操作栏组件挤在左侧
        
        # ---------- 总布局：顶部操作栏 + 下方DO/AO面板 ----------
        self.layout.addLayout(topLayout, stretch=0)
        
        self.sublayoutPanel = QtWidgets.QVBoxLayout()
        self.sublayoutPanel.setSpacing(2)  # 缩小DO/AO面板的内部间距
        self.editPanel()
        self.layout.addLayout(self.sublayoutPanel, stretch=1)
        
        self.tab.setLayout(self.layout)
     
    # 以下函数逻辑与之前一致（省略重复部分）
    def updateCharts(self,labelActionDOChart,labelStepDAOChart,timeInstructionDO,\
                invertDOChart,labelActionAOChart,timeInstructionAO,nbChannelsAO,\
                nbChannelsDO,nbSteps):
        # 原逻辑不变
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        self.nbChannelsDO = nbChannelsDO
        self.labelActionAOChart = labelActionAOChart
        self.timeInstructionAO = timeInstructionAO
        self.nbChannelsAO = nbChannelsAO
        self.nbSteps = nbSteps
        self.editPanel()

    def onChanged(self,text):
        # 原逻辑不变
        if text:
            try:
                self.nbSteps=int(text)
                self.leStep.setText(text)
            except ValueError:
                self.leStep.setText(str(self.nbSteps))
        else:
            self.leStep.setText(text)
        print("self.nbSteps in onChanged= ", self.nbSteps)
        print("id self.nbSteps in onChanged= ", id(self.nbSteps))

    def whichStep(self,text):
        # 原逻辑不变
        if text:
            try:
                self.nbStepAR=int(text)
                self.leStepAR.setText(text)
            except ValueError:
                self.leStepAR.setText("")
        else:
            self.leStepAR.setText(text)
            
    def addStep(self):
        # 原逻辑不变
        if not hasattr(self, 'nbStepAR') or self.nbStepAR < 1 or self.nbStepAR > self.nbSteps + 1:
            QtWidgets.QMessageBox.warning(self, "警告", f"请输入1~{self.nbSteps+1}之间的步骤号")
            return
        self.onChanged(str(self.nbSteps+1)) 
        
        temptIDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        templSDOC = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        temptIAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        
        j = 0
        while j<self.nbSteps:
            if j<(self.nbStepAR-1):
                temptIDO[0][j] = self.timeInstructionDO[0][j]
                templSDOC[0][j] = self.labelStepDAOChart[0][j]
            elif j==self.nbStepAR-1:
                temptIDO[0][j] = 0
                templSDOC[0][j] = "new"
            else :
                temptIDO[0][j] = self.timeInstructionDO[0][j-1]
                templSDOC[0][j] = self.labelStepDAOChart[0][j-1]
            j+=1
            
        i=0
        j=0
        while i<self.nbChannelsDO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j]
                elif j==self.nbStepAR-1:
                    temptIDO[i+1][j] = 0
                else :
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j-1]
                j+=1
            j=0
            i+=1
        
        i=0
        j=0
        while i<self.nbChannelsAO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIAO[i][j] = self.timeInstructionAO[i][j]
                elif j==self.nbStepAR-1:
                    temptIAO[i][j] = 0
                else :
                    temptIAO[i][j] = self.timeInstructionAO[i][j-1]
                j+=1
            j=0
            i+=1
            
        self.labelStepDAOChart.resize(templSDOC.shape, refcheck=False)
        self.labelStepDAOChart[:,:] = templSDOC
        self.timeInstructionDO.resize(temptIDO.shape, refcheck=False)
        self.timeInstructionDO[:,:] = temptIDO
        self.timeInstructionAO.resize(temptIAO.shape, refcheck=False)
        self.timeInstructionAO[:,:] = temptIAO
        
        self.editPanel()
       
    def removeStep(self):
        # 原逻辑不变
        if self.nbSteps <= 1:
            QtWidgets.QMessageBox.warning(self, "警告", "至少保留1个步骤！")
            return
        if not hasattr(self, 'nbStepAR') or self.nbStepAR < 1 or self.nbStepAR > self.nbSteps:
            QtWidgets.QMessageBox.warning(self, "警告", f"请输入1~{self.nbSteps}之间的步骤号")
            return
        
        self.onChanged(str(self.nbSteps-1)) 
        
        temptIDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        templSDOC = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        temptIAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        
        j = 0
        while j<self.nbSteps:
            if j<(self.nbStepAR-1):
                temptIDO[0][j] = self.timeInstructionDO[0][j]
                templSDOC[0][j] = self.labelStepDAOChart[0][j]
            elif j>=self.nbStepAR-1:                
                temptIDO[0][j] = self.timeInstructionDO[0][j+1]
                templSDOC[0][j] = self.labelStepDAOChart[0][j+1]
            j+=1
            
        i=0
        j=0
        while i<self.nbChannelsDO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j]
                elif j>=self.nbStepAR-1:
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j+1]
                j+=1
            j=0
            i+=1
        
        i=0
        j=0
        while i<self.nbChannelsAO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIAO[i][j] = self.timeInstructionAO[i][j]
                elif j>=self.nbStepAR-1:
                    temptIAO[i][j] = self.timeInstructionAO[i][j+1]
                j+=1
            j=0
            i+=1
            
        self.labelStepDAOChart.resize(templSDOC.shape, refcheck=False)
        self.labelStepDAOChart[:,:] = templSDOC
        self.timeInstructionDO.resize(temptIDO.shape, refcheck=False)
        self.timeInstructionDO[:,:] = temptIDO
        self.timeInstructionAO.resize(temptIAO.shape, refcheck=False)
        self.timeInstructionAO[:,:] = temptIAO
        
        self.editPanel()

        
    def editPanelEmpty(self):
        # 原逻辑不变
        self.labelActionDOChart = np.asarray([["Action"]*self.nbChannelsDO],dtype = (np.str_,25))
        self.labelActionAOChart = np.asarray([["Action"]*self.nbChannelsAO],dtype = (np.str_,25))
        self.labelStepDAOChart = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        self.timeInstructionDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        self.timeInstructionAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        self.invertDOChart = np.zeros((1,self.nbChannelsDO),dtype =int)
        self.editPanel()
        
    def editPanel(self):
        # 原逻辑不变
        if self.compteurEdition :
            self.sublayoutPanel.removeWidget(self.panelDO)
            self.panelDO.deleteLater()
            self.sublayoutPanel.removeWidget(self.panelAO)
            self.panelAO.deleteLater()
        else:
            self.compteurEdition=1

        self.panelDO = DOPanel.PanelDO(
            self,
            self.labelActionDOChart,
            self.labelStepDAOChart,
            self.timeInstructionDO,
            self.invertDOChart,
            self.nbChannelsDO,
            self.nbSteps
            )
        self.panelDO.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )
        self.sublayoutPanel.addWidget(self.panelDO, stretch=3)
        
        self.panelAO = AOPanel.PanelAO(
            self,
            self.labelActionAOChart,
            self.timeInstructionAO,
            self.nbChannelsAO,
            self.nbSteps
            )
        self.panelAO.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )
        self.sublayoutPanel.addWidget(self.panelAO, stretch=1)