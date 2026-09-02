# -*- coding: utf-8 -*-
"""
Created on Thu Jan 26 18:00:28 2017

@author: CHADOQ
"""

from PyQt5 import QtWidgets, QtCore
import os
import sys
import time

# R8 P1.2: 网络盘根从 gui.config 读取（环境变量 GUI_NETWORK_STORAGE_ROOT 可覆盖）
try:
    from ctrl.gui.config import NETWORK_STORAGE_ROOT as _NET_ROOT
except Exception:  # pragma: no cover  兜底：保留 S:/
    _NET_ROOT = "S:/"

class TestDialog(QtWidgets.QWidget):
    
    
    def __init__(self):
        QtWidgets.QWidget.__init__(self)
        self.creationInterface()
        self.show()
    
    def creationInterface(self):
        self.setWindowTitle("Test")
        self.layout = QtWidgets.QVBoxLayout()
        self.label = QtWidgets.QLabel(self)
        self.layout.addWidget(self.label)
        self.dialog_button = QtWidgets.QPushButton(self)
        self.dialog_button.setText("dialog")
        self.layout.addWidget(self.dialog_button)
        self.dialog_button.clicked.connect(self.appear_dialog)
        
        self.setLayout(self.layout)
        
    def appear_dialog(self):
        self.label.setText("coucou")
        self.list_params_SL = [["Blue Frequency",0,0,3,[1000.0,1010.0,1020.0]],["Delay Generator",1,2,5,[100,200,300,400,500]]]
        self.SLUsed = True
        self.nbLoops = len(self.list_params_SL)
        self.dialog_window = Dialog_window(self)
        self.list_exp_names = []
        if self.dialog_window.accepted:
            self.label.setText(self.dialog_window.exp_name_LE.text())
            self.list_exp_names.append(self.dialog_window.exp_name_LE.text())
            if self.SLUsed:
                for lineEdit in self.dialog_window.list_name_LE:
                    self.list_exp_names.append(lineEdit.text())
            
#            print(self.list_exp_names)
                    
                
            
        
    
class Dialog_window(QtWidgets.QDialog):
    
    
    def __init__ (self,parent):
        QtWidgets.QDialog.__init__(self)
        self.parent = parent
        self.experimentName = "test"
#        self.dateDirectory = os.path.expanduser(os.path.join("~", "Desktop", "Experiments", time.strftime("%Y").lstrip("0"),time.strftime("%m"),time.strftime("%d")))
        # R8 P1.2: 网络盘根从 gui.config.NETWORK_STORAGE_ROOT 读（默认 S:/）
        self.dateDirectory = os.path.join(_NET_ROOT, time.strftime("%Y"), time.strftime("%m"), time.strftime("%d"))
        self.creationInterface()
        self.exec_()
        
    def creationInterface (self):
        self.layout = QtWidgets.QVBoxLayout()
        
        
        sublayout_exp_name = QtWidgets.QHBoxLayout()
        self.exp_name_label = QtWidgets.QLabel(self)
        self.exp_name_label.setText("Name of experiment:")
        sublayout_exp_name.addWidget(self.exp_name_label)
        self.exp_name_LE = QtWidgets.QLineEdit(self)
        self.exp_name_LE.textChanged.connect(self.expNameChanged)
        sublayout_exp_name.addWidget(self.exp_name_LE)
        self.layout.addLayout(sublayout_exp_name)
        
#        if self.parent.SLUsed:
#            self.list_name_LE = [0]*(self.parent.nbLoops)           
#            for indexloop in range(self.parent.nbLoops-1):
#                sublayout = QtWidgets.QHBoxLayout()
#                self.subdir_name_label = QtWidgets.QLabel(self)
#                self.subdir_name_label.setText("Name of subdir (SL"+str(indexloop+1)+"):")
#                sublayout.addWidget(self.subdir_name_label)
#                self.list_name_LE[indexloop] = QtWidgets.QLineEdit(self)
#                sublayout.addWidget(self.list_name_LE[indexloop])
#                self.layout.addLayout(sublayout)
#                
#            sublayout = QtWidgets.QHBoxLayout()
#            self.parameter_name_label = QtWidgets.QLabel(self)
#            self.parameter_name_label.setText("Name of nested looping parameter (SL"+str(self.parent.nbLoops)+"):")
#            sublayout.addWidget(self.parameter_name_label)
#            self.list_name_LE[-1] = QtWidgets.QLineEdit(self)
#            sublayout.addWidget(self.list_name_LE[-1])
#            self.layout.addLayout(sublayout)               
        
        sublayout_button = QtWidgets.QHBoxLayout()
        self.ok_button = QtWidgets.QPushButton(self)
        self.ok_button.setText("OK")
        self.ok_button.clicked.connect(self.applyExpName)
        self.ok_button.setDefault(True)
        sublayout_button.addWidget(self.ok_button)
        self.cancel_button = QtWidgets.QPushButton(self)
        self.cancel_button.setText("Cancel")
        sublayout_button.addWidget(self.cancel_button)
        self.layout.addLayout(sublayout_button)
        self.setLayout(self.layout)
        
    def expNameChanged(self):
        if (self.exp_name_LE.text() == self.experimentName) and (os.path.exists(os.path.join(self.dateDirectory, self.exp_name_LE.text()))):
            self.exp_name_LE.setStyleSheet('QLineEdit {color: darkGreen; font: bold}')
        elif os.path.exists(os.path.join(self.dateDirectory, self.exp_name_LE.text())):
            self.exp_name_LE.setStyleSheet('QLineEdit {color: blue; font: bold}')
        else:
            self.exp_name_LE.setStyleSheet('QLineEdit {color: red; font: bold}')    

    def applyExpName(self):
        # R8 P1.2: 同上，改为从 _NET_ROOT 拼
        self.dateDirectory = os.path.join(_NET_ROOT, time.strftime("%Y"), time.strftime("%m"), time.strftime("%d"))
        self.experimentName = self.exp_name_LE.text()  ## read the name for the experiment from the textbox
        self.experimentDirectory = os.path.join(self.dateDirectory, self.experimentName)
        if not os.path.exists(self.experimentDirectory):
            os.makedirs(self.experimentDirectory)
        self.expNameChanged()
        self.accept()
        
def main():        
    
    app=QtWidgets.QApplication(sys.argv)
    fen=TestDialog()
    
    try :
        ret = app.exec_()
    except Exception as err:
        print('Error occurred',type(err))
    finally :
        
        print('It has been great to work with you guys')
    return ret

if __name__ == '__main__':
    main()