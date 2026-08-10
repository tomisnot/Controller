
from PyQt4 import QtGui,QtCore
from PyQt4.QtCore import Qt
import matplotlib.pyplot as plt
#from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
#from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
#import pyqtgraph as pg
import visa
import numpy as np
import pyqtgraph.dockarea as dockarea
import newAWG_control_8 as AWG_control_tabor
import oneAWG_control_raman as AWG_control
#import newAWG_control_4 as AWG_control_new
#class AWG_window(QtGui.QWidget):
#    
#    def __init__(self,parent,tab):
#        QtGui.QWidget.__init__(self)
#        
#        self.parent = parent
#        self.tab = tab
#        
#        self.args = {}
#        self.tableAWG = []
#        self.P_normed = []
#        self.P_normed_eff = []
#        self.time_list = [] 
#        self.steady_state_freq = 30
#        self.steady_state_amp = 0.32
#        self.waveform_name = 'rap_microwave'
#      
##        self.AWG_name_1 = "USB0::0x0957::0x2307::MY50001393::0::INSTR"
###        self.AWG_name_2 = "USB0::0x0957::0x2C07::MY52810696::0::INSTR"
##        self.AWG_name_3 = "USB0::0x0957::0x5407::MY53700323::0::INSTR"
#        
#        
#            
#            
##        self.lock_thread = LockThread(self)
##        self.connect(self.lock_thread,QtCore.SIGNAL("finished()"),self.done)
##        self.lock_thread.new_value_signal.connect(self.new_value_loop)
##        self.perform_lock = False
##        self.bool_correct_lightshift = False
#
#        self.creationInterface()
        
class AWG_raman_window(QtGui.QWidget):
    
    def __init__(self, parent, tab):
        QtGui.QWidget.__init__(self)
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
        self.AWG_name_1 = "USB0::0xF4EC::0x1101::SDG6XEBX5R0557::0::INSTR"  # TO test
        
#        self.AWG_name_2 = "USB0::0x0957::0x2C07::MY52810696::0::INSTR"
#        self.AWG_name_3 = "USB0::5772::20610::0000217419::0::INSTR"   #NEW
#        self.AWG_name_3 = "USB0::0x0957::0x5407::MY53700323::0::INSTR"  #OLD
        
        self.AWG_window_raman_1 = AWG_control.OneAWG(self, self.AWG_name_1,'1')
        self.AWG_window_raman_2 = AWG_control.OneAWG(self, self.AWG_name_1,'2')
#        self.AWG_window_3 = AWG_control_tabor.OneAWG(self, self.AWG_name_3,'1')    #NEW
#        self.AWG_window_3 = AWG_control.OneAWG(self, self.AWG_name_3,'1')       #OLD

        #GUI
        self.area = dockarea.DockArea()
        self.layout = QtGui.QVBoxLayout()
        self.layout.addWidget(self.area)
        self.createDocks()
        self.tab.setLayout(self.layout)

    def createDocks(self):
        self.d1 = self.AWG_window_1.d1
        self.d2 = self.AWG_window_2.d1
#        self.d3 = self.AWG_window_3.d1
        
        self.area.addDock(self.d1,'left')
        self.area.addDock(self.d2, 'right', self.d1)
#        self.area.addDock(self.d3, 'right',self.d2)
    