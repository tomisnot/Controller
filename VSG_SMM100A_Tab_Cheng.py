# -*- coding: utf-8 -*-
"""
Created on Tue Sep  5 15:17:05 2017

@author: CHADOQ
"""

# import matplotlib.pyplot as plt
# from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
# from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
import sys
#import VSG_SMM100A_control_MW_v1 as AWG_control
# import VSG_SMM100A_control_MW_v2_Cheng as AWG_control
import VSG_SinolinkSLVS44A_control_MW_v1_Le as AWG_control
import pyvisa as visa
# import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
from PyQt5 import QtCore, QtWidgets, QtGui

import pyqtgraph.dockarea as dockarea

def save_dict(filename,dictionnary) : 
    with open(filename, 'w') as f :
        for key in dictionnary :
            msg = ''
            msg += key
            msg += '\t'
            msg += str(dictionnary[key])
            msg += '\n'
            f.write(msg)
    f.close()

def load_dict(filename):
    '''
    Load the data in the file into a dictionnary
    '''
    dictionnary = {}
    with open(filename,'r') as f:
        for line in f :
            #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
            line = line.strip().split('\t')
            key = line[0]
            word = float(line[1])
            dictionnary[key] = word
    f.close()

    return dictionnary
    
    
# class AWG_window(QtWidgets.QMainWindow):
class AWG_window(QtWidgets.QWidget):

    def __init__(self, parent, tab):
        QtWidgets.QWidget.__init__(self)
        self.parent = parent
        self.tab = tab
        self.initUI()

    def initUI(self):
        #AWG
        self.args = {}
        self.tableAWG = []
        self.P_normed = []
        self.P_normed_eff = []
        self.time_list = []    
        
#        rm = pyvisa.ResourceManager()
#        self.AWG_name_1 = 'USB0::0xF4EC::0x1101::SDG6XEBX5R0395::0::INSTR'   # new AWG siglent for the addressing
        # self.AWG_name_1 = 'USB0::0xF4EC::0x1101::SDG6XEBX5R0397::0::INSTR'   # new AWG siglent to replace the tabor one
        # self.AWG_name_1 = 'USB0::0x0AAD::0x0277::101586::0::INSTR'
        self.AWG_name_1 = 'TCPIP::192.168.1.27::HISLIP0::INSTR'
        # self.AWG_name_2 = "USB0::0x0957::0x2C07::MY52810696::0::INSTR"
        # self.AWG_name_3 = "USB0::0x0957::0x5407::MY53700323::0::INSTR"
        
        self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1,'1')
        # self.AWG_window_2 = AWG_control.OneAWG(self, self.AWG_name_1,'2')
        # self.AWG_window_3 = AWG_control.OneAWG(self, self.AWG_name_3,'1')
        
        #GUI
        # self.area = dockarea.DockArea()
        # self.setCentralWidget(self.area)
        # self.resize(100,100)
        # self.setWindowTitle('VSG MW Control')
        # self.createDocks()
        # self.show()
        
        self.area = dockarea.DockArea()
        self.layout = QtWidgets.QVBoxLayout()
        self.layout.addWidget(self.area)
        self.createDocks()
        self.tab.setLayout(self.layout)
        
    def createDocks(self):

        # self.d1 = self.AWG_window_1.d1
        # # self.d2 = self.AWG_window_2.d1
        # # self.d3 = self.AWG_window_3.d1
        
        # self.area.addDock(self.d1,'left')
        # # self.area.addDock(self.d2, 'right', self.d1)
        # # self.area.addDock(self.d3, 'right',self.d2)


        self.d1 = dockarea.Dock("VSG", size=(500,500))
        self.area.addDock(self.d1,'left')
        self.d1.addWidget(self.AWG_window_1.d1,row=0, col=0)

#################################单独打开一个窗口#######################################
# def main():
    
#     app=QtWidgets.QApplication(sys.argv)
#     fen=AWG_window()
    
#     try :
#         ret = app.exec_()
#     except Exception as err:
#         print('Error occurred',type(err))
#     finally :
#         #We have to clear the tasks when we close the program
#         #or we will have problems when we restart it (if the tasks are not cleared
#         #the program won't be able to create them again at the beginning) 
#         del fen
#         print('It has been great to work with you')
#     return ret

# if __name__ == '__main__':
#     main()
#################################单独打开一个窗口#######################################
