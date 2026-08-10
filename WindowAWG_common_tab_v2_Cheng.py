
from PyQt5 import QtWidgets,QtCore,QtGui
from PyQt5.QtCore import Qt
import matplotlib.pyplot as plt
#from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
#from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
#import pyqtgraph as pg
import pyvisa as visa
import numpy as np
import pyqtgraph.dockarea as dockarea
import newAWG_control_Rydberg_Cheng as AWG_control
import AWGpanel_v9_Cheng as AWGpanel
import json

AWG_PARAMS_FOLDER = "C:/Users/OMEDOQ/Dropbox/OMEDOQ/AWG/AWG_params/"


class TabAWG(QtWidgets.QTabWidget):
    '''
    GUI of the tab Camera
    '''
    
    def __init__(self,parent, tab):
        '''
        Initialize the Camera GUI.

        Parameters:
        - parent (QWidget): The parent widget.
        '''
        QtWidgets.QTabWidget.__init__(self)
        self.parent = parent
        self.tab = tab
        
        self.layout = QtWidgets.QVBoxLayout()
        self.layout.addWidget(self)
        self.tab.setLayout(self.layout)        
        
        self.initUI()
        self.creation_interface()
        

    def initUI(self):
        '''
        Initialize the user interface elements and set initial values.
        '''
        self.onlyInt = CustomIntValidator()
        self.onlyFloat = CustomDoubleValidator()
        self.AWG_list = dict()
        
        pass
        
        

    def creation_interface(self):
        '''
        Create the interface
        '''
        
        # =============================================================================
        # VSG        
        # =============================================================================
        self.dockarea_1 = dockarea.DockArea(self)
        self.addTab(self.dockarea_1, "VSG")

        self.d1 = dockarea.Dock("VSG", size=(500,500))
        self.dockarea_1.addDock(self.d1)
        
        name = 'VSG'
        self.VSG = AWGpanel.AWGPanel(parent = self,
                                     name = name,
                                     AWG_params_path = 'AWG_params/AWG_params_VSG.py',
                                     visa_address =  "USB0::0x0AAD::0x0277::101586::0::INSTR",
                                     index_channel = 1, 
                                     is_VSG = True)
        self.AWG_list[name] = self.VSG
        self.d1.addWidget(self.VSG,row=0, col=0)
        
    
        
        # =============================================================================
        # Rydberg lasers        
        # =============================================================================
        # Blue
        self.dockarea_2 = dockarea.DockArea(self)
        self.addTab(self.dockarea_2, "Rydberg lasers")
        
        
        self.d2_1 = dockarea.Dock("Blue laser", size=(500,500))
        self.dockarea_2.addDock(self.d2_1,"left")
        
        name = 'rydberg_blue'
        self.Blue_laser_AWG = AWGpanel.AWGPanel(parent = self,
                                                name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  "USB0::0xF4EC::0x1101::SDG6XFCQ6R0437::0::INSTR",
                                                    index_channel = 1, 
                                                    )
        self.AWG_list[name] = self.Blue_laser_AWG
        self.d2_1.addWidget(self.Blue_laser_AWG,row=0, col=0)
        
        # Red
        self.d2_2 = dockarea.Dock("Red laser", size=(500,500))
        self.dockarea_2.addDock(self.d2_2,"right")
        
        name = 'rydberg_red'
        self.Red_laser_AWG = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  "USB0::0xF4EC::0x1101::SDG6XFCQ6R0437::0::INSTR",
                                                    index_channel = 2, 
                                                    )
        self.AWG_list[name] = self.Red_laser_AWG         
        self.d2_2.addWidget(self.Red_laser_AWG,row=0, col=0)
        
        
        # =============================================================================
        # Raman cooling AWG
        # =============================================================================
        # Channel 1
        self.dockarea_3 = dockarea.DockArea(self)
        self.addTab(self.dockarea_3, "Raman cooling")
        
        
        self.d3_1 = dockarea.Dock("Beam 1", size=(500,500))
        self.dockarea_3.addDock(self.d3_1,"left")
        
        name = 'raman_cooling_1'
        self.Raman_cooling_1 = AWGpanel.AWGPanel(parent = self,
                                                name = name,
#                                                    AWG_params_path = 'AWG_params/AWG_params_v2_qm.py', 
                                                    AWG_params_path = 'AWG_params/AWG_params_v2_qm.py', 
                                                    visa_address =  "USB0::0xF4EC::0x1101::SDG6XEBQ5R0557::0::INSTR",
                                                    index_channel = 1, 
                                                    )
        self.AWG_list[name] = self.Raman_cooling_1
        self.d3_1.addWidget(self.Raman_cooling_1,row=0, col=0)
        
        # Channel 2
        self.d3_2 = dockarea.Dock("Beam 2", size=(500,500))
        self.dockarea_3.addDock(self.d3_2,"right")
        
        name = 'raman_cooling_2'
        self.Raman_cooling_2 = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  "USB0::0xF4EC::0x1101::SDG6XEBQ5R0557::0::INSTR",
                                                    index_channel = 2, 
                                                    )
        self.AWG_list[name] = self.Raman_cooling_2      
        self.d3_2.addWidget(self.Raman_cooling_2,row=0, col=0)
        
        # Keysight AWG RB3
        self.d3_3 = dockarea.Dock("Beam 3", size=(500,500))
        self.dockarea_3.addDock(self.d3_3,"right")
        
        name = 'raman_cooling_3'
        self.Raman_cooling_3 = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
#                                                    visa_address =  "USB0::2391::21511::MY53700323::0::INSTR",
                                                    visa_address =  "USB0::0x0957::0x5407::MY53700323::0::INSTR",
                                                    index_channel = 1, 
                                                    brand = "keysight",
                                                    )
        self.AWG_list[name] = self.Raman_cooling_3   
        self.d3_3.addWidget(self.Raman_cooling_3,row=0, col=0)
        
        # =============================================================================
        # Raman spectroscopy AWG
        # =============================================================================
        # Channel 1
        self.dockarea_4 = dockarea.DockArea(self)
        self.addTab(self.dockarea_4, "Raman spectroscopy")
        
        
        self.d4_1 = dockarea.Dock("Channel 1", size=(500,500))
        self.dockarea_4.addDock(self.d4_1,"left")
        
        name = 'raman_spectroscopy_1'
        self.Raman_spectroscopy_1 = AWGpanel.AWGPanel(parent = self,
                                                name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params_v2_qm.py',
                                                    visa_address =  "USB0::0xF4EC::0x1101::SDG6XFCQ6R0607::0::INSTR",
                                                    index_channel = 1, 
                                                    )
        self.AWG_list[name] = self.Raman_spectroscopy_1
        self.d4_1.addWidget(self.Raman_spectroscopy_1,row=0, col=0)
        
        # Channel 2
        self.d4_2 = dockarea.Dock("Channel 2", size=(500,500))
        self.dockarea_4.addDock(self.d4_2,"right")
        
        name = 'raman_spectroscopy_2'
        self.Raman_spectroscopy_2 = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  "USB0::0xF4EC::0x1101::SDG6XFCQ6R0607::0::INSTR",
                                                    index_channel = 2, 
                                                    )
        self.AWG_list[name] = self.Raman_spectroscopy_2             
        self.d4_2.addWidget(self.Raman_spectroscopy_2,row=0, col=0)

        # =============================================================================
        # Addressing AWG
        # =============================================================================
        # Global addressing
        self.dockarea_5 = dockarea.DockArea(self)
        self.addTab(self.dockarea_5, "Addressing")
        
        
        self.d5_1 = dockarea.Dock("Global addressing", size=(500,500))
        self.dockarea_5.addDock(self.d5_1,"left")
        
        name = 'global_addressing'
        self.global_addressing = AWGpanel.AWGPanel(parent = self,
                                                name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params_AOM_response.py',
                                                    visa_address =  'USB0::0xF4EC::0x1101::SDG6XEBX5R0395::0::INSTR',
                                                    index_channel = 1, 
                                                    )
        self.AWG_list[name] = self.global_addressing      
        self.d5_1.addWidget(self.global_addressing,row=0, col=0)
        
        # single addressing Channel 2
        self.d5_2 = dockarea.Dock("Single addressing", size=(500,500))
        self.dockarea_5.addDock(self.d5_2,"right")
            
        name = 'single_addressing'
        self.single_addressing = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params_AOM_response.py',
                                                    visa_address =  'USB0::0xF4EC::0x1101::SDG6XEBX5R0395::0::INSTR',
                                                    index_channel = 2, 
                                                    )
        self.AWG_list[name] = self.single_addressing            
        self.d5_2.addWidget(self.single_addressing,row=0, col=0)

        
        # =============================================================================
        # Freezing AWG
        # =============================================================================
        # Channel 1
        self.dockarea_6 = dockarea.DockArea(self)
        self.addTab(self.dockarea_6, "Freezing")
        
        
        self.d6_1 = dockarea.Dock("Channel 1", size=(500,500))
        self.dockarea_6.addDock(self.d6_1,"left")
        
        name = 'freezing_1'
        self.freezing_1 = AWGpanel.AWGPanel(parent = self,
                                                name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  'USB0::0xF4EC::0x1101::SDG6XEBX5R0397::0::INSTR',
                                                    index_channel = 1, 
                                                    )
        self.AWG_list[name] = self.freezing_1             
        self.d6_1.addWidget(self.freezing_1,row=0, col=0)
        
        # Channel 2
        self.d6_2 = dockarea.Dock("Channel 2", size=(500,500))
        self.dockarea_6.addDock(self.d6_2,"right")
        
        name = 'freezing_2'
        self.freezing_2 = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  'USB0::0xF4EC::0x1101::SDG6XEBX5R0397::0::INSTR',
                                                    index_channel = 2, 
                                                    )
        self.AWG_list[name] = self.freezing_2              
        self.d6_2.addWidget(self.freezing_2,row=0, col=0)


        # =============================================================================
        # AWG SDG6032X
        # =============================================================================
        # Channel 1
        self.dockarea_7 = dockarea.DockArea(self)
        self.addTab(self.dockarea_7, "SDG6032X")
        
        
        self.d7_1 = dockarea.Dock("Channel 1", size=(500,500))
        self.dockarea_7.addDock(self.d7_1,"left")
        
        name = 'SDG6032X_CH1'
        self.SDG6032X_CH1 = AWGpanel.AWGPanel(parent = self,
                                                name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  'TCPIP0::192.168.1.254::inst0::INSTR',
                                                    index_channel = 1, 
                                                    )
        self.AWG_list[name] = self.SDG6032X_CH1             
        self.d7_1.addWidget(self.SDG6032X_CH1,row=0, col=0)
        
        # Channel 2
        self.d7_2 = dockarea.Dock("Channel 2", size=(500,500))
        self.dockarea_7.addDock(self.d7_2,"right")
        
        name = 'SDG6032X_CH2'
        self.SDG6032X_CH2 = AWGpanel.AWGPanel(parent = self,
                                               name = name,
                                                    AWG_params_path = 'AWG_params/AWG_params.py',
                                                    visa_address =  'TCPIP0::192.168.1.254::inst0::INSTR',
                                                    index_channel = 2, 
                                                    )
        self.AWG_list[name] = self.SDG6032X_CH2              
        self.d7_2.addWidget(self.SDG6032X_CH2,row=0, col=0)

        
        
        
    def get_args(self):
        args = dict()
        for key in self.AWG_list:
            args[key] = self.AWG_list[key].get_args()
        return args
            
    def load_params(self, args):
        for key in self.AWG_list:
            self.AWG_list[key].load_tabAWG(args[key])
            
    def load_params_with_file(self, file_name):
        with open(file_name, 'r') as file:
            args = json.load(file)
        self.load_params(args)
            
    def save_params(self, file_name):
        args = self.get_args()
        with open(file_name, 'w+') as file:
            json.dump(args, file, indent=4)
            
    def write_all_AWG(self):
        
#        Set not ready
        for key in self.AWG_list:
            self.AWG_list[key].is_ready = False
            
#        Write
        for key in self.AWG_list:
            self.AWG_list[key].writeAWG()
            
    def are_ready(self):
        for key in self.AWG_list:
            if not self.AWG_list[key].is_ready:
                return False
        return True
        
    

class CustomDoubleValidator(QtGui.QDoubleValidator):
    def __init__(self, parent=None, bottom=-float('inf'), top=float('inf'), decimal=-1):
        super().__init__(bottom, top, decimal, parent)
        self.parent = parent

    def validate(self, s, pos):
        res = super().validate(s,pos)
        validated = res[0]
        
        if validated == self.Invalid or validated == self.Intermediate:
            return validated, s, pos
        elif validated == self.Acceptable:
            if "," in s:
                return self.Invalid, s, pos
            elif "+" in s:
                return self.Invalid, s, pos
            return validated, s, pos


class CustomIntValidator(QtGui.QIntValidator):
    def __init__(self, parent=None, bottom=-2147483648, top=2147483647):
        super().__init__(bottom, top, parent)
        self.parent = parent

    def validate(self, s, pos):
        res = super().validate(s,pos)
        validated = res[0]
        
        if validated == self.Invalid or validated == self.Intermediate:
            return validated, s, pos
        elif validated == self.Acceptable:
            if "," in s:
                return self.Invalid, s, pos
            elif "+" in s:
                return self.Invalid, s, pos
            return validated, s, pos

# class AWG_window(QtWidgets.QWidget):
    
#     def __init__(self, parent, tab):
#         QtWidgets.QWidget.__init__(self)
#         self.parent = parent
#         self.tab = tab
#         self.initUI()

#     def initUI(self):
#         #AWG
#         self.args = {}
#         self.tableAWG = []
#         self.P_normed = []
#         self.P_normed_eff = []
#         self.time_list = []
        
#         self.rm = visa.ResourceManager()
#         self.AWG_name_1 = "USB0::0xF4EC::0x1101::SDG6XFCQ6R0437::0::INSTR" #"USB0::0x0957::0x2307::MY50001393::0::INSTR"
        
#         self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1,'1') #for the blue laser (420nm)
#         self.AWG_window_2 = AWG_control.OneAWG(self, self.AWG_name_1,'2') #for the red laser (1013nm)

#         #GUI
#         self.area = dockarea.DockArea()
#         self.layout = QtWidgets.QVBoxLayout()
#         self.layout.addWidget(self.area)
#         self.createDocks()
#         self.tab.setLayout(self.layout)

#     def createDocks(self):
#         self.d1 = self.AWG_window_1.d1
#         self.d2 = self.AWG_window_2.d1
# #        self.d3 = self.AWG_window_3.d1
        
#         self.area.addDock(self.d1,'left')
#         self.area.addDock(self.d2, 'right', self.d1)
# #        self.area.addDock(self.d3, 'right',self.d2)
    