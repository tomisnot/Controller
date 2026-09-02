
from PyQt5 import QtGui,QtCore,QtWidgets
from PyQt5.QtCore import Qt
import matplotlib.pyplot as plt
#from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
#from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
#import pyqtgraph as pg
import numpy as np
import pyqtgraph.dockarea as dockarea
import Analog_pulese_Cheng
import Digital_pulese_v3_Cheng as Digital_pulese


# from pulse_streamer_jrpc import Start, Serial, Mode # import enum types
# the Start, Mode have been update to pulsestreamer/enums.py/TriggerStart & TriggerRearm
from pulsestreamer import enums


# from Sequence import Sequence
# from pulse_streamer_jrpc import PulseStreamer # import Pulse Streamer wrapper class
from pulsestreamer import PulseStreamer, Sequence

# R8 P1.2/P1.4: 仪器 IP 来自统一配置（环境变量可覆盖）
# t33 B: 加上 device_mode 路由
from ctrl.gui.config import cfg as _ps_cfg

# R31 G2: 继承 BaseWindow
from ctrl.gui.base import BaseWindow


class Schlag_window(BaseWindow):


    def __init__(self, parent, tab):
        QtWidgets.QWidget.__init__(self)
        super().__init__(parent=parent, tab=tab)  # R31 G2
        self.parent = parent
        self.tab = tab
        self.initUI()
 
    def initUI(self):
        #AWG
        # self.ip_hostname='10.117.48.117'
        # R8 P1.2/P1.4: 从 gui.config 读取，模拟调试可设 WINDOWSCHLAG_IP=127.0.0.1
        # t33 B: cfg.WINDOWSCHLAG_IP 含 ENV 覆盖 + config.json
        self.ip_hostname = _ps_cfg.WINDOWSCHLAG_IP
        self.ps_mode = _ps_cfg.device_mode("PulseStreamer")
        # R8 P1.4: 连接失败不崩，记日志/状态
        try:
            self.pulser = PulseStreamer(self.ip_hostname)
            respond = self.pulser.isStreaming()
            self.pulser_connected = True
        except Exception as e:
            print(f"[Schlag_window] WARNING: cannot connect to PulseStreamer at {self.ip_hostname}: {e}")
            self.pulser = None
            respond = None
            self.pulser_connected = False
        self.is_connected = self.pulser_connected  # 公开状态给外部查询

        # R8 P1.4: 仅连接成功才设置 trigger 模式；不成功则跳过
        if self.pulser is not None:
#        setting the trigger mode
            start = enums.TriggerStart.HARDWARE_RISING
            # mode = Mode.NORMAL #retrigger enable
            mode = enums.TriggerRearm.AUTO #retrigger enable
            try:
                self.pulser.setTrigger(start=start, rearm=mode)
            except Exception as e:
                print(f"[Schlag_window] WARNING: setTrigger failed: {e}")
                self.pulser_connected = False
                self.is_connected = False

        # t33 B: 设备级 mode 日志（PulseStreamer）
        print(f"[Schlag_window] PulseStreamer mode={self.ps_mode} @ {self.ip_hostname} "
              f"connected={self.pulser_connected}")

        self.seq = Sequence()

        self.analog_control_1 = Analog_pulese_Cheng.One_analog_channel(self, 0)
        self.analog_control_2 = Analog_pulese_Cheng.One_analog_channel(self, 1)
        self.digital_control = Digital_pulese.Digital_channel(self)
        
        #GUI
#        self.area = dockarea.DockArea()
#        self.setCentralWidget(self.area)
#        self.resize(100,100)
#        self.setWindowTitle('You are so Schlag')
#        self.createDocks()
#        self.show()
        
        
        self.area = dockarea.DockArea()
        self.layout = QtWidgets.QVBoxLayout()
        self.layout.addWidget(self.area)
        self.createDocks()
        self.tab.setLayout(self.layout)
        
    def createDocks(self):
        # self.d1 = self.analog_control_1.d1
        # self.d2 = self.analog_control_2.d1
        # self.d3 = self.digital_control.d1
        
        # self.area.addDock(self.d1,'left')
        # self.area.addDock(self.d2, 'right', self.d1)
        # self.area.addDock(self.d3, 'right', self.d2)

        self.d1 = dockarea.Dock("""-- Analog_0 --""", size=(250,500))
        self.area.addDock(self.d1,'left')
        self.d1.addWidget(self.analog_control_1.d1,row=0, col=0)
        
        self.d2 = dockarea.Dock("""-- Analog_1 --""", size=(250,500))
        self.area.addDock(self.d2,'right')
        self.d2.addWidget(self.analog_control_2.d1,row=0, col=0)

        self.d3 = dockarea.Dock("""-- Digital --""", size=(500,500))
        self.area.addDock(self.d3,'right')
        self.d3.addWidget(self.digital_control.d1,row=0, col=0)






##################################################   
#    def __init__(self, parent, tab):
#        QtWidgets.QWidget.__init__(self)
#        self.parent = parent
#        self.tab = tab
#        self.initUI()
#
#    def initUI(self):
#        #AWG
#        self.args = {}
#        self.tableAWG = []
#        self.P_normed = []
#        self.P_normed_eff = []
#        self.time_list = []    
#        
#        self.rm = visa.ResourceManager()
#        self.AWG_name_1 = "USB0::0x0957::0x2307::MY50001393::0::INSTR"
##        self.AWG_name_2 = "USB0::0x0957::0x2C07::MY52810696::0::INSTR"
#        self.AWG_name_3 = "USB0::0x0957::0x5407::MY53700323::0::INSTR"
#        
#        self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1,'1')
#        self.AWG_window_2 = AWG_control.OneAWG(self, self.AWG_name_1,'2')
#        self.AWG_window_3 = AWG_control.OneAWG(self, self.AWG_name_3,'1')
#        
#        #GUI
#        self.area = dockarea.DockArea()
#        self.layout = QtWidgets.QVBoxLayout()
#        self.layout.addWidget(self.area)
#        self.createDocks()
#        self.tab.setLayout(self.layout)
#
#    def createDocks(self):
#        self.d1 = self.AWG_window_1.d1
#        self.d2 = self.AWG_window_2.d1
#        self.d3 = self.AWG_window_3.d1
#        
#        self.area.addDock(self.d1,'left')
#        self.area.addDock(self.d2, 'right', self.d1)
#        self.area.addDock(self.d3, 'right',self.d2)
#    