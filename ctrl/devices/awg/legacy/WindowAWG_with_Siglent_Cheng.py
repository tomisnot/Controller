
from PyQt5 import QtGui,QtCore,QtWidgets
from PyQt5.QtCore import Qt
import matplotlib.pyplot as plt
#from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
#from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
#import pyqtgraph as pg
import pyvisa as visa
import numpy as np
import pyqtgraph.dockarea as dockarea
import newAWG_control_Rydberg_Cheng as AWG_control
        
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
        
        self.rm = visa.ResourceManager()
        # self.AWG_name_1 = "USB0::0xF4EC::0x1101::SDG6XFCQ6R0437::0::INSTR" #"USB0::0x0957::0x2307::MY50001393::0::INSTR"
        self.AWG_name_1 = 'TCPIP0::192.168.1.22::inst0::INSTR' 
        
        self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1,'1') #for the blue laser (420nm)
        self.AWG_window_2 = AWG_control.OneAWG(self, self.AWG_name_1,'2') #for the red laser (1013nm)

        #GUI
        self.area = dockarea.DockArea()
        self.layout = QtWidgets.QVBoxLayout()
        self.layout.addWidget(self.area)
        self.createDocks()
        self.tab.setLayout(self.layout)

    def createDocks(self):
#         self.d1 = self.AWG_window_1.d1
#         self.d2 = self.AWG_window_2.d1
# #        self.d3 = self.AWG_window_3.d1
        
#         self.area.addDock(self.d1,'left')
#         self.area.addDock(self.d2, 'right', self.d1)
# #        self.area.addDock(self.d3, 'right',self.d2)


        self.d1 = dockarea.Dock("""--Blue laser (420nm) --""", size=(500,500))
        self.area.addDock(self.d1,'top')
        self.d1.addWidget(self.AWG_window_1.d1,row=0, col=0)
        
        self.d2 = dockarea.Dock("""--Red laser (1013nm) --""", size=(500,500))
        self.area.addDock(self.d2,'bottom')
        self.d2.addWidget(self.AWG_window_2.d1,row=0, col=0)