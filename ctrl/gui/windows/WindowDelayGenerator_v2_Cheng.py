# -*- coding: utf-8 -*-
"""
Created on Mon Dec 12 19:06:25 2016

@author: CHADOQ
"""

from PyQt5 import QtWidgets,QtCore
from PyQt5.QtCore import Qt
import matplotlib.pyplot as plt

# R31 G2: 继承 BaseWindow
from ctrl.gui.base import BaseWindow
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qt5 import NavigationToolbar2QT as NavigationToolbar

import numpy as np

color_list = ['blue','red','green','orange']

def square_pulse (timetable,begin,end,amplitude):
    result=[]
    for time in timetable:
        if time < begin or time > end:
            result.append(amplitude)
        else:
            result.append(amplitude + 0.75)
        
    return result
    
def get_delay_table(listeDG, offset = False):
    listeDelay = [0]*16
    for i in range(16):
        ref = int(listeDG[i//2][2*(i%2)+2])
        delay = int(listeDG[i//2][2*(i%2)+3])
        
        
        if ref==0:
            listeDelay[i] = delay
        else:
            while(ref!=0):
                delay += int(listeDG[(ref-1)//2][2*((ref-1)%2)+3])
                ref = int(listeDG[(ref-1)//2][2*((ref-1)%2)+2])
            listeDelay[i] = delay
        
        if offset : 
            offset = int(listeDG[i//2][1])
            listeDelay[i] -= offset
            
    return listeDelay
    
class DelayGenratorWindow(BaseWindow):

    editParamDGSignal = QtCore.pyqtSignal()

    def __init__(self,parent,tab):
        QtWidgets.QWidget.__init__(self)
        super().__init__(parent=parent, tab=tab)  # R31 G2

        self.parent = parent
        
        self.listeChannels = ["A","B","C","D","E","F","G","H"]
        self.paramDG = np.asarray([['0']*6]*8,dtype = (np.str_,25))
#        print(self.paramDG)
        self.list_LEDelay = []
        self.list_RefCombo = []
        self.list_LEPulse_name = []
        self.list_LE_offset = []
        self.axes = [0,0]
        
        self.tab = tab
        
        self.add_offset_check_ischecked = False
        
        self.creationInterface()
        
    def creationInterface(self):
        self.setWindowTitle("Delay Generator")
        
        self.meta_layout = QtWidgets.QVBoxLayout()
            
        #==============================================================================
        # 2 delay generator of 4 channel each
        #==============================================================================
        self.layout = QtWidgets.QVBoxLayout()
        for numero in [1,2]:
            self.sublayout = QtWidgets.QGridLayout()
            
            
            self.labelDG = QtWidgets.QLabel(self)
            self.labelDG.setText("Delay Generator "+str(numero)+" (in ns)")
            self.sublayout.addWidget(self.labelDG,0,0,1,6)
            
            self.labelPulseName = QtWidgets.QLabel(self)
            self.labelPulseName.setText("Name")
            self.labelOffset = QtWidgets.QLabel(self)
            self.labelOffset.setText("Offset")
            self.labelReference1 = QtWidgets.QLabel(self)
            self.labelReference1.setText("Ref.")
            self.labelReference2 = QtWidgets.QLabel(self)
            self.labelReference2.setText("Ref.")
            self.sublayout.addWidget(self.labelPulseName,1,0)
            self.sublayout.addWidget(self.labelOffset,1,1)
            self.sublayout.addWidget(self.labelReference1,1,3)
            self.sublayout.addWidget(self.labelReference2,1,6)
            
            self.labelDelay1 = QtWidgets.QLabel(self)
            self.labelDelay1.setText("Delay")
            self.labelDelay2 = QtWidgets.QLabel(self)
            self.labelDelay2.setText("Delay")
            self.sublayout.addWidget(self.labelDelay1,1,4)
            self.sublayout.addWidget(self.labelDelay2,1,7)
    
            for i in range(8):
                if i%2==0:
                    col = 0
                    lineEdit_pulse_name = PulseNameLineEdit(self,i,numero)
                    self.list_LEPulse_name.append(lineEdit_pulse_name)
                    self.sublayout.addWidget(lineEdit_pulse_name,2+(i//2),0)
                    
                    lineEdit_offset = OffsetLineEdit(self,i,numero)
                    self.list_LE_offset.append(lineEdit_offset)
                    self.sublayout.addWidget(lineEdit_offset,2+(i//2),1)
                    
                else:
                    col = 1
                    
                    
                self.labelChannel = QtWidgets.QLabel(self)
                self.labelChannel.setText(self.listeChannels[i]+str(numero)+":")
                
                self.RefComboBox = ComboReference(self,i,numero)
                
                self.LEDelay = DelayLineEdit(self,i,numero)
                                
                self.sublayout.addWidget(self.labelChannel,2+(i//2),3*col+2)
                self.sublayout.addWidget(self.RefComboBox,2+(i//2),3*col+3)
                self.sublayout.addWidget(self.LEDelay,2+(i//2),3*col+4)
                
                self.list_LEDelay += [self.LEDelay]
                self.list_RefCombo += [self.RefComboBox]
        
            self.layout.addLayout(self.sublayout)
                
        #==============================================================================
        # Figure plot
        #==============================================================================
        self.layout2 = QtWidgets.QVBoxLayout()
        self.fig = plt.figure(facecolor='white', frameon = True)
        self.canvas = FigureCanvas(self.fig)
        self.canvas.setParent(self)
        self.canvas.setFocusPolicy(Qt.StrongFocus)
        self.layout2.addWidget(self.canvas)
        self.layout2.addWidget(NavigationToolbar(self.canvas,self))
        
        self.sub_meta_layout = QtWidgets.QHBoxLayout()
        self.sub_meta_layout.addLayout(self.layout)
        self.sub_meta_layout.addLayout(self.layout2)
        
            
        self.meta_layout.addLayout(self.sub_meta_layout)
                
        #==============================================================================
        #Bottom button : time resolution / instrument offset delay ...     
        #==============================================================================
        self.layout3 = QtWidgets.QHBoxLayout()
        
        self.editParamDGPushButton = QtWidgets.QPushButton(self)
        self.editParamDGPushButton.setText("Edit")
        self.editParamDGPushButton.clicked.connect(self.sendParamDG)
        self.layout3.addWidget(self.editParamDGPushButton)
        
        self.add_offset_check = QtWidgets.QCheckBox('add offset')
        self.layout3.addWidget(self.add_offset_check)
        self.add_offset_check.clicked.connect(self.add_offset_check_update)
        
        self.resolution_label = QtWidgets.QLabel(self)
        self.resolution_label.setText("Resolution (ns):")
        self.layout3.addWidget(self.resolution_label)
        
        self.resolution_LE = QtWidgets.QLineEdit(self)
        self.resolution_LE.setText("1")
        self.resolution_LE.setFixedWidth(50)
        self.layout3.addWidget(self.resolution_LE)
        
        
        self.meta_layout.addLayout(self.layout3)
        
        self.tab.setLayout(self.meta_layout)
     
    def add_offset_check_update(self):
        if self.add_offset_check.isChecked():
            self.add_offset_check_ischecked = True
        else:
            self.add_offset_check_ischecked = False
    
    
    def sendParamDG(self):
        
#        print(self.paramDG)
        self.listeDelay = get_delay_table(self.paramDG)
#        print(self.listeDelay)
        self.editParamDGSignal.emit()

        self.plot_pulses()
        
    def plot_pulses(self):
        
        self.canvas.figure.clf()
        tmin = -0.05*max(self.listeDelay)
        tmax = 1.05*max(self.listeDelay)
        resolution = float(self.resolution_LE.text())
        num_samples = int((tmax - tmin) / resolution)
        timetable = np.linspace(tmin, tmax, num_samples, endpoint = True)
        
        for numero in [1,2]:
            
            
            self.axes[numero-1] = self.fig.add_subplot(2,1,numero)
            
            
            self.axes[numero-1].set_xlim(tmin, tmax)
            self.axes[numero-1].set_xlabel("Time (ns)")
            self.axes[numero-1].set_ylim(-0.25,4.)
            self.axes[numero-1].set_yticks([0.4,1.4,2.4,3.4])
            self.axes[numero-1].set_yticklabels(["GH"+str(numero),"EF"+str(numero),"CD"+str(numero),"AB"+str(numero)])
            self.axes[numero-1].tick_params(axis='y', width = 0, labelsize = 'large')
            self.axes[numero-1].grid(axis = 'x', linewidth = 1, linestyle = '--')
            
            self.axes[numero-1].plot([0,0],[-0.25,4.], color ='black', linewidth=1.5, linestyle="-")
            
            for i in range(4):
                s = np.asarray(square_pulse(timetable,self.listeDelay[8*(numero-1)+2*i],self.listeDelay[8*(numero-1)+2*i+1],3-i),dtype = float)
                self.axes[numero-1].plot(timetable,s, color = color_list[i], linewidth = 2.5, linestyle = '-')
    
        self.canvas.draw()
    
    def load_params_DG(self):
        
        memory = self.parent.paramDG
#        print(memory)
        for index,line_edit_pulse_name_widget in enumerate(self.list_LEPulse_name):
            pulse_name = str(memory[index][0])
            line_edit_pulse_name_widget.getName(pulse_name)
        
        for index,line_edit_pulse_name_widget in enumerate(self.list_LE_offset):
            offset = str(memory[index][1])
            line_edit_pulse_name_widget.getOffset(offset)
            
        for index,line_edit_widget in enumerate(self.list_LEDelay):
            delay = str(memory[index//2][2*(index%2)+3])
            line_edit_widget.getDelay(delay)
            
        for index,combo_ref_widget in enumerate(self.list_RefCombo):
            ref = str(memory[index//2][2*(index%2)+2])
            if ref == str(0):    
                combo_ref_widget.onActivatedReference("T0")
            else:
                letter = (int(ref)-1)%8 # ex : B
                DG_index = ((int(ref)-1)//8)+1 # ex : 2
                combo_ref_widget.onActivatedReference(self.listeChannels[letter]+str(DG_index)) #ex : B2
                
        self.add_offset_check_update()
        self.paramDG = memory
        self.sendParamDG()
        
class PulseNameLineEdit(QtWidgets.QLineEdit):
    
    def __init__(self,parent,indexChannel, indexDG):
        QtWidgets.QLineEdit.__init__(self)
        self.parent = parent
        self.setFixedWidth(100)

        self.indexChannel = indexChannel
        self.indexDG = indexDG
        
        #from channel index and DG index
        #to line and col in the 2d paramDG list
        self.line = 4*(self.indexDG-1) + self.indexChannel//2
        self.col = 0

        self.textChanged[str].connect(self.getName)
        self.returnPressed.connect(self.parent.sendParamDG)
        
    def getName(self,text):
        if text:    
            self.parent.paramDG[self.line][self.col] = str(text)
            self.setText(text)
            
class OffsetLineEdit(QtWidgets.QLineEdit):
    
    def __init__(self,parent,indexChannel, indexDG):
        QtWidgets.QLineEdit.__init__(self)
        self.parent = parent
        self.setFixedWidth(100)

        self.indexChannel = indexChannel
        self.indexDG = indexDG
        
        #from channel index and DG index
        #to line and col in the 2d paramDG list
        self.line = 4*(self.indexDG-1) + self.indexChannel//2
        self.col = 1

        self.textChanged[str].connect(self.getOffset)
        self.returnPressed.connect(self.parent.sendParamDG)
        
    def getOffset(self,text):
        if text:    
            self.parent.paramDG[self.line][self.col] = str(text)
            self.setText(text)
            
class DelayLineEdit(QtWidgets.QLineEdit):
    
    def __init__(self,parent,indexChannel,indexDG):
        QtWidgets.QLineEdit.__init__(self)
        self.parent = parent
        self.indexChannel = indexChannel
        self.indexDG = indexDG
        
        #from channel index and DG index
        #to line and col in the 2d paramDG list
        self.line = 4*(self.indexDG-1) + self.indexChannel//2
        self.col = 2*(self.indexChannel%2) + 3

        self.textChanged[str].connect(self.getDelay)
        self.returnPressed.connect(self.parent.sendParamDG)
        
    def getDelay(self,text):
        if text:    
            self.parent.paramDG[self.line][self.col] = int(text)
            self.setText(text)
                    
class ComboReference(QtWidgets.QComboBox):
    
    def __init__(self,parent,indexChannel,indexDG):
        QtWidgets.QComboBox.__init__(self)
        self.parent = parent
        self.indexChannel = indexChannel
        self.indexDG = indexDG
        
        #from channel index and DG index
        #to line and col in the 2d paramDG list
        self.line = 4*(self.indexDG-1) + self.indexChannel//2
        self.col = 2*(self.indexChannel%2) + 2
        
        self.addItem("T0")
        
        for j in range(2):
            for i in range(8):
                if i != self.indexChannel or j != self.indexDG-1:    
                    self.addItem(self.parent.listeChannels[i]+str(j+1))
                    
        self.activated[str].connect(self.referenceChanged)
        
        self.setCurrentIndex(0)
    
    def referenceChanged(self,text):
        self.onActivatedReference(text)
        self.parent.sendParamDG()
        
    def onActivatedReference(self,text):
        if text == "T0":
            self.parent.paramDG[self.line][self.col]=0
            self.setCurrentIndex(0)
            
        else:
            for j in range(2):    
                for i in range(8):
                    if text == self.parent.listeChannels[i]+str(j+1):
                        self.parent.paramDG[self.line][self.col]=1+8*j+i
                        if 8*j+i> 8 * (self.indexDG-1) + self.indexChannel:
                            self.setCurrentIndex(8*j+i)
                        else:                            
                            self.setCurrentIndex(8*j+i+1)