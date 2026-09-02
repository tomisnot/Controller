# -*- coding: utf-8 -*-
"""
Created on Wed Nov 23 13:08:05 2016

@author: CHADOQ
"""
from PyQt5 import QtWidgets

# R31 G2: 继承 BaseWindow
from ctrl.gui.base import BaseWindow

noCol2 = [200,200,200]
blue = [102,178,255]
orange = [255,178,102]
yellow = [255,255,102]
purple = [178,140,255]
green = [152,255,152]
red = [255,102,102]
colorChart = [red,orange,yellow,green,blue,purple]

class IterationsControl(BaseWindow):
    def __init__(self,parent):
        QtWidgets.QWidget.__init__(self,parent)
        super().__init__(parent=parent, tab=None)  # R31 G2
        self.parent=parent
        self.compteurIterations = 0
        self.nbIterations = 5
        self.creationInterface()

    def creationInterface(self):
        layout = QtWidgets.QVBoxLayout()
        
        self.durationSeqLabel =QtWidgets.QLabel(self)
        self.durationSeqLabel.setText("Duration of one cycle: "+str(0)+" ms") 
        layout.addWidget(self.durationSeqLabel)
        
        sublayout = QtWidgets.QHBoxLayout()        
        self.nbIterationLabel = QtWidgets.QLabel(self)
        self.nbIterationLabel.setText("Nb of iterations:")
        sublayout.addWidget(self.nbIterationLabel)
        self.nbIterationLineEdit = QtWidgets.QLineEdit(self)
        self.nbIterationLineEdit.setText(str(self.nbIterations))
        self.nbIterationLineEdit.textChanged[str].connect(self.onChanged)
        sublayout.addWidget(self.nbIterationLineEdit)
        layout.addLayout(sublayout)
        
        sublayout2 = QtWidgets.QHBoxLayout()        
        self.progressBarIterations = QtWidgets.QProgressBar(self)
        rgbCode = noCol2
        self.progressBarIterations.setStyleSheet("""QProgressBar {
                                                    border: 2px solid grey;
                                                    border-radius: 5px;
                                                    text-align: center;
                                                    }
                                                QProgressBar::chunk {
                                                    background: rgb(%s,%s,%s);}"""%(rgbCode[0],rgbCode[1],rgbCode[2]))
        self.progressBarIterations.setMinimum(0)
        self.progressBarIterations.setMaximum(self.nbIterations)
        self.progressBarIterations.setValue(self.compteurIterations)
        sublayout2.addWidget(self.progressBarIterations)
        self.progress_iterations_label = QtWidgets.QLabel(self)
        self.progress_iterations_label.setText(str(self.compteurIterations)+"/"+str(self.nbIterations))
        sublayout2.addWidget(self.progress_iterations_label)
        
        layout.addLayout(sublayout2)
        
        self.calibrationLabel = QtWidgets.QLabel(self)
        self.calibrationLabel.setText("No calibration running now")
        self.calibrationLabel.setStyleSheet('QLabel {color: black; font: regular}')
        
        layout.addWidget(self.calibrationLabel)
        
        self.setLayout(layout)
        
    def onChanged(self,text):
        if text:
            self.nbIterations=int(text)
            self.nbIterationLineEdit.setText(str(self.nbIterations))
            self.progressBarIterations.setMaximum(self.nbIterations)
            self.progressBarIterations.setValue(self.compteurIterations)
            self.progress_iterations_label.setText(str(self.compteurIterations)+"/"+str(self.nbIterations))
            
class IterationsSL (BaseWindow):
    def __init__(self,parent):
        QtWidgets.QWidget.__init__(self,parent)
        super().__init__(parent=parent, tab=None)  # R31 G2
        self.parent = parent
        self.list_params_SL = self.parent.list_params_SL
        self.length = len(self.list_params_SL)
        self.compteurSL = [0]*self.length
        self.creationInterface()
        
    def creationInterface(self):
        layout = QtWidgets.QVBoxLayout()
        self.progressBarSL = [0]*self.length
        self.progress_SL_label = [0]*self.length
        
        for i in range (self.length):            
            sublayout = QtWidgets.QHBoxLayout()
            self.labelSL = QtWidgets.QLabel(self)
            self.labelSL.setText("SL "+str(i+1))
            sublayout.addWidget(self.labelSL)
            self.progressBarSL[i]=QtWidgets.QProgressBar(self)
            rgbCode = colorChart[i%6]            
            self.progressBarSL[i].setStyleSheet("""QProgressBar {
                                                        border: 2px solid grey;
                                                        border-radius: 5px;
                                                        text-align: center;
                                                        }
                                                    QProgressBar::chunk {
                                                        background: rgb(%s,%s,%s);}"""%(rgbCode[0],rgbCode[1],rgbCode[2]))
            self.progressBarSL[i].setMinimum(0)
            self.progressBarSL[i].setMaximum(self.list_params_SL[i][3])
            self.progressBarSL[i].setValue(self.compteurSL[i])
            sublayout.addWidget(self.progressBarSL[i])
            self.progress_SL_label[i] = QtWidgets.QLabel(self)
            self.progress_SL_label[i].setText(str(self.compteurSL[i])+"/"+str(self.list_params_SL[i][3]))
            sublayout.addWidget(self.progress_SL_label[i])
            layout.addLayout(sublayout)
            
        self.setLayout(layout)
        
            