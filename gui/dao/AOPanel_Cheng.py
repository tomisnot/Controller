# -*- coding: utf-8 -*-
"""
Created on Mon Nov 21 13:09:55 2016

@author: CHADOQ
"""

from PyQt5 import QtGui, QtCore
from PyQt5 import QtWidgets, QtCore


            
class LabelValueAO (QtWidgets.QLineEdit):
    '''
    Value of the analog output. To modify it modifies timeInstructionAO
    '''
    def __init__(self,parent,lineIndex,columnIndex,timeInstructionAO):
        QtWidgets.QLineEdit.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.columnIndex = columnIndex
        self.parent = parent
        self.timeInstructionAO = timeInstructionAO
        self.setText(str(self.timeInstructionAO[self.lineIndex][self.columnIndex]))
        self.textChanged[str].connect(self.onChanged)
        
    def onChanged(self,text):
        if text:
            self.timeInstructionAO[self.lineIndex][self.columnIndex]=float(text)
            
class PanelAO (QtWidgets.QWidget):
    '''
    Contains all the line edits to control the value of the analogic outputs 
    (LabelValueAO)
    Contains also LabelActionAO and LabelChannelAO
    '''
    def __init__(self,parent,labelActionAOChart,timeInstructionAO,nbChannelsAO,nbSteps) :
        QtWidgets.QWidget.__init__(self,parent)
        self.parent = parent
        self.labelActionAOChart = labelActionAOChart
        self.timeInstructionAO = timeInstructionAO
        self.nbChannelsAO = nbChannelsAO
        self.nbSteps = nbSteps
        self.creationInterface()
        
    def creationInterface(self):
        grid = QtWidgets.QGridLayout()
        
        
        i = 0
        j = 0       
        while i<self.nbChannelsAO :
            while j<self.nbSteps:                
                self.levalue=LabelValueAO(self,i,j,self.timeInstructionAO)
                grid.addWidget(self.levalue, i+1, j+1)
                j+=1
                
            j = 0
            i+=1
        
        i=0
        while i<self.nbChannelsAO :
            
            self.label= LabelActionAO(self,i,self.labelActionAOChart)
            grid.addWidget(self.label,i+1,0)
            i+=1
        
        i=0
        while i<self.nbChannelsAO :
            self.label = LabelChannelAO(self,i)
            grid.addWidget(self.label,i+1,self.nbSteps+1,1,2)
            i+=1
        
        self.labelPanel = QtWidgets.QLabel(self)
        self.labelPanel.setText("Analog Outputs Controller (in V)")
        self.labelPanel.setAlignment(QtCore.Qt.AlignCenter)
        grid.addWidget(self.labelPanel,0,0,1,self.nbSteps+3)
        
        self.setLayout(grid)
         
class LabelActionAO (QtWidgets.QLineEdit):
    '''
    Name of the action operated by the AO Channel. To modify it modifies labelActionAOChart
    '''
    def __init__(self,parent,lineIndex,labelActionAOChart):
        QtWidgets.QLineEdit.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.parent = parent
        self.labelActionAOChart = labelActionAOChart
        self.setText(str(self.labelActionAOChart[0][self.lineIndex]))
        # # 强固定大小：宽度120px，高度25px（可根据需求调整数值）
        # self.setFixedSize(60, 25)
        self.textChanged[str].connect(self.onChanged)
        
    def onChanged(self,text):
        self.labelActionAOChart[0][self.lineIndex]=text


#Name of the AO Channel          
class LabelChannelAO (QtWidgets.QLabel):
    '''
    Name of the AO Channel
    '''
    
    def __init__(self,parent,lineIndex):
        QtWidgets.QLabel.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.parent = parent
        text = "AO"+str(self.lineIndex)      
        self.setText(text)
        self.setFixedSize(88,10)
        self.setAlignment(QtCore.Qt.AlignCenter)