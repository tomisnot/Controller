# -*- coding: utf-8 -*-
"""
Created on Mon Nov 21 13:06:04 2016

@author: CHADOQ
"""


# from PyQt5 import QtGui, QtCore
from PyQt5 import QtWidgets, QtCore
from PyQt5.QtCore import pyqtSignal

# rgb Code of the different colors used in the GUI
noCol = [224,224,224] 
blue = [102,178,255]
orange = [255,178,102]
yellow = [255,255,102]
purple = [178,140,255]
green = [152,255,152]
red = [255,102,102]
colorChart = [red,orange,yellow,green,blue,purple]



class PanelDO(QtWidgets.QWidget) :
    '''
    Panel to control the digital outputs. Contains ButtonDO, CheckBoxDO,
    LabelActionDO, LabelChannelDO, LabelStepDO, LabelTimeStepDO
    '''
    
    def __init__(self,parent,labelActionDOChart,labelStepDAOChart,timeInstructionDO,invertDOChart,nbChannelsDO,nbSteps) :
        QtWidgets.QWidget.__init__(self,parent)
        self.parent = parent
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        self.nbChannelsDO = nbChannelsDO
        self.nbSteps = nbSteps
        self.creationInterface()
        
    def creationInterface(self):
        
#        self.scroller = QtWidgets.QScrollArea()
#        self.scroller.setWidgetResizable(True)
#        self.scroller.setWidget(self)
        
        grid = QtWidgets.QGridLayout()
        
        #Color Button that indicates the state of the output
        i = 0
        j = 0       
        while i<self.nbChannelsDO :
            while j<self.nbSteps:                
                self.bouton=ButtonDO(self,i,j,self.timeInstructionDO)
                grid.addWidget(self.bouton, i+4, j+1)
                j+=1
                
            j = 0
            i+=1
        
        #Name of the action operated by the DO Channel
        i=0
        while i<self.nbChannelsDO :
            
            self.label= LabelActionDO(self,i,self.labelActionDOChart)
            grid.addWidget(self.label,i+4,0)
            i+=1
        
        #Name of the DO Channel
        i=0
        while i<self.nbChannelsDO :
            self.label = LabelChannelDO(self,i)
            grid.addWidget(self.label,i+4,self.nbSteps+1)
            i+=1
        
        #Check Box to know if the logic is inverted
        i = 0
        while i < self.nbChannelsDO :
            self.checkbox = CheckBoxDO(self,i,self.invertDOChart)
            grid.addWidget(self.checkbox,i+4,self.nbSteps+2)
            i+=1
        
        #Number of the step
        j=0
        while j<self.nbSteps:
            self.label = QtWidgets.QLabel(self)
            self.label.setText(str(j+1))
            self.label.setAlignment(QtCore.Qt.AlignCenter)
            grid.addWidget(self.label,1,j+1)
            j+=1
        
        #Name of the step
        j=0
        while j<self.nbSteps:
            self.label = LabelStepDO(self,j,self.labelStepDAOChart)
            grid.addWidget(self.label,2,j+1)
            j+=1
                
        #Duration of the step
        j=0
        while j<self.nbSteps:
            self.label = LabelTimeStepDO(self,j,self.timeInstructionDO)
            grid.addWidget(self.label,3,j+1)
            j+=1            
        
        self.labelInversion = QtWidgets.QLabel(self)
        self.labelInversion.setText("Inverted Channels")
        self.labelInversion.setAlignment(QtCore.Qt.AlignCenter)
        grid.addWidget(self.labelInversion,3,self.nbSteps+1,1,2)        
        
        self.labelPanel = QtWidgets.QLabel(self)
        self.labelPanel.setText("Digital Outputs Controller (in μs)")
        self.labelPanel.setAlignment(QtCore.Qt.AlignCenter)
        grid.addWidget(self.labelPanel,0,0,1,self.nbSteps+3)
        
        self.setLayout(grid)
        
class ButtonDO (QtWidgets.QPushButton):
    '''
    Color button class. If clicked, the color changes, and the state of the output
    also (via timeInstructionDO). Color corresponds to state 1, unless inverted
    '''
    def __init__(self,parent,lineIndex,columnIndex,timeInstructionDO) :
        QtWidgets.QPushButton.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.columnIndex = columnIndex
        self.timeInstructionDO = timeInstructionDO
        
        #We define the state of the button as a function of timeInstructionDO value
        self.state = bool(self.timeInstructionDO[self.lineIndex+1][self.columnIndex])
        self.parent = parent
        
        self.paramButton()
        
    def paramButton(self):
        if self.state == False:
            rgbCode = noCol
        else:
            rgbCode = colorChart[self.lineIndex%6]
            
        self.setStyleSheet("""QWidget {
                                background-color: rgb(%s,%s,%s);
                                border-style: outset;
                                border-width: 1px;
                                border-color: rgb(200,200,200)                               
                                }""" %(rgbCode[0],rgbCode[1],rgbCode[2]))                            
                                
        self.setCheckable(True)
        self.clicked.connect(self.changeStatus)
        
        
    def changeStatus(self) :
        #Change the state of the button and the array timeInstructionDO
        if self.state==False:
            rgbCode = colorChart[self.lineIndex%6]
            self.state = True
            self.timeInstructionDO[self.lineIndex+1][self.columnIndex] = 1
        else:
            rgbCode = noCol
            self.state = False               
            self.timeInstructionDO[self.lineIndex+1][self.columnIndex] = 0

        self.setStyleSheet("""QWidget {
                                background-color: rgb(%s,%s,%s);
                                border-style: outset;
                                border-width: 1px;
                                border-color: rgb(200,200,200)
                                }""" %(rgbCode[0],rgbCode[1],rgbCode[2]))

                             
class CheckBoxDO (QtWidgets.QCheckBox):
    '''
    CheckBox class. Check a box modifies the invertDOChart, a box checked
    corresponds to inverted logic  
    '''
    
    def __init__(self,parent,lineIndex,invertDOChart):
        QtWidgets.QCheckBox.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.invertDOChart = invertDOChart
        self.state = bool(self.invertDOChart[0][self.lineIndex])
        self.parent = parent
        self.configBox()
        
    def configBox(self):
        if self.state == False:
            self.setChecked(True)
        else :
            self.setChecked(False)
        
        self.toggle()
        self.stateChanged.connect(self.changeStatus)
        
    def changeStatus(self,status):
        if status == QtCore.Qt.Checked:
            self.invertDOChart[0][self.lineIndex] = 1
        else :
            self.invertDOChart[0][self.lineIndex] = 0

                        
class LabelActionDO (QtWidgets.QLineEdit):
    '''
    Name of the action operated by the DO Channel. To modify it modifies
    labelActionDOChart   
    '''
    
    def __init__(self,parent,lineIndex,labelActionDOChart):
        QtWidgets.QLineEdit.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.parent = parent
        self.labelActionDOChart = labelActionDOChart
        self.setText(str(self.labelActionDOChart[0][self.lineIndex]))
        # # 强固定大小：宽度120px，高度25px（可根据需求调整数值）
        # self.setFixedSize(60, 25)
        self.textChanged[str].connect(self.onChanged)
        
    def onChanged(self,text):
        self.labelActionDOChart[0][self.lineIndex]=text


        
class LabelChannelDO (QtWidgets.QLabel):
    '''
    Name of the DO Channel
    '''
    def __init__(self,parent,lineIndex):
        QtWidgets.QLabel.__init__(self,"",parent)
        self.lineIndex = lineIndex
        self.parent = parent
        self.writeLabel()
        
    def writeLabel(self):
        if self.lineIndex//8 == 0:
            text = "DIO A"+str(self.lineIndex%8)
        elif self.lineIndex//8 == 1:
            text = "DIO B"+str(self.lineIndex%8)
        else:
            text = "DIO C"+str(self.lineIndex%8)
        
        self.setText(text)
        
      

            
class LabelStepDO (QtWidgets.QLineEdit):
    '''
    Name of the step. To modify it modifies labelSteoDAOChart 
    '''
    def __init__(self,parent,columnIndex,labelStepDAOChart):
        QtWidgets.QLineEdit.__init__(self,"",parent)
        self.columnIndex = columnIndex
        self.parent = parent
        self.labelStepDAOChart = labelStepDAOChart
        self.setText(str(self.labelStepDAOChart[0][self.columnIndex]))
        self.textChanged[str].connect(self.onChanged)
        
    def onChanged(self,text):
        self.labelStepDAOChart[0][self.columnIndex]=text

#Duration of the step. To modify it modifies the first row of
#timeInstructionDO        
class LabelTimeStepDO (QtWidgets.QLineEdit):
    '''
    Duration of the step. To modify it modifies the first row of timeInstructionDO 
    '''
    def __init__(self,parent,columnIndex,timeInstructionDO):
        QtWidgets.QLineEdit.__init__(self,"",parent)
        self.columnIndex = columnIndex
        self.parent = parent
        self.timeInstructionDO = timeInstructionDO
        self.setText(str(self.timeInstructionDO[0][self.columnIndex]))
        self.textChanged[str].connect(self.onChanged)
        
    def onChanged(self,text):
        if text:
            self.timeInstructionDO[0][self.columnIndex]=int(text)
            # print("INonChanged, timeInstructionDO[0] = ",self.timeInstructionDO[0])