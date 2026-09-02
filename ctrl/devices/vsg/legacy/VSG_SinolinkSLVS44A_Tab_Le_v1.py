# -*- coding: utf-8 -*-
"""
Created on Tue Sep  5 15:17:05 2017

@author: CHADOQ
"""

# import matplotlib.pyplot as plt
# from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
# from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
import sys
import os
#import VSG_SMM100A_control_MW_v1 as AWG_control
# import VSG_SMM100A_control_MW_v2_Cheng as AWG_control

import pyvisa as visa
# import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
from PyQt5 import QtCore, QtWidgets, QtGui

import pyqtgraph.dockarea as dockarea

import matplotlib
import matplotlib.pyplot as plt  # 这会使用 Spyder 的 inline 后端
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT as NavigationToolbar

# import VSG_SinolinkSLVS44A_control_MW_v2_Le as AWG_control
import VSG_SinolinkSLVS44A_control_MW_v6_Le as AWG_control
import matplotlib.pyplot as plt

USUAL_DIR = os.getcwd()
DIR_WAVEFORM = os.path.join(USUAL_DIR, 'waveforms', 'waveform_dir')
DIR_PARAMS = os.path.join(USUAL_DIR, 'params', 'params_dir')
os.makedirs(DIR_WAVEFORM, exist_ok=True)
os.makedirs(DIR_PARAMS, exist_ok=True)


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
        #create layout
        self.main_layout = QtWidgets.QVBoxLayout(self)  # 垂直布局容纳splitter
        self.main_layout.setSpacing(0)
        self.main_layout.setContentsMargins(10, 10, 10, 10)
        
        # 创建水平分割器（左右分割）
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal, self)
        self.splitter.setHandleWidth(5)  # 设置分割条宽度
        self.splitter.setStyleSheet("QSplitter::handle { background-color: #cccccc; }")
        self.create_vsg_panel()
        self.create_plot_panel()
        self.splitter.addWidget(self.area)
        self.splitter.addWidget(self.plot_widget)
        self.splitter.setSizes([300, 600])
        self.main_layout.addWidget(self.splitter)

        if self.tab:
            self.tab.setLayout(self.main_layout)
            
            
        # self.area = dockarea.DockArea()
        # self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1,'1')
        # self.AWG_window_1.waveform_data_signal.connect(self.update_waveform_plot)
        # # self.AWG_window_2 = AWG_control.OneAWG(self, self.AWG_name_1,'2')
        # # self.AWG_window_3 = AWG_control.OneAWG(self, self.AWG_name_3,'1')
        
        # #GUI
        # # self.area = dockarea.DockArea()
        # # self.setCentralWidget(self.area)
        # # self.resize(100,100)
        # # self.setWindowTitle('VSG MW Control')
        # # self.createDocks()
        # # self.show()
        
        # self.plot_widget = self.create_plot_widget()
        # self.createDocks()
        # # self.area = dockarea.DockArea()
        # # self.layout = QtWidgets.QVBoxLayout()
        # # self.layout.addWidget(self.area)
        # self.main_layout.addWidget(self.area, stretch=1)
        # self.main_layout.addWidget(self.plot_widget, stretch=2)
        
        # if self.tab:
        #     self.tab.setLayout(self.main_layout)
        
    # def createDocks(self):

    #     # self.d1 = self.AWG_window_1.d1
    #     # # self.d2 = self.AWG_window_2.d1
    #     # # self.d3 = self.AWG_window_3.d1
        
    #     # self.area.addDock(self.d1,'left')
    #     # # self.area.addDock(self.d2, 'right', self.d1)
    #     # # self.area.addDock(self.d3, 'right',self.d2)


    #     self.d1 = dockarea.Dock("VSG", size=(500,500))
    #     self.area.addDock(self.d1,'left')
    #     self.d1.addWidget(self.AWG_window_1.d1,row=0, col=0)
    
    
    def create_vsg_panel(self):
        self.area = dockarea.DockArea()
        self.AWG_window_1 = AWG_control.OneAWG(self, self.AWG_name_1, '1')
        self.AWG_window_1.waveform_data_signal.connect(self.update_waveform_plot)
    
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)  
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)  
        scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)    
    

        scroll.setWidget(self.AWG_window_1.d1)

        self.d1 = dockarea.Dock("VSG", size=(300, 500))
        self.area.addDock(self.d1, 'left')
        self.d1.addWidget(scroll, row=0, col=0) 
        
    # def create_plot_widget(self):
    #            # create matplotlib Widget"""
    #         plot_container = QtWidgets.QWidget()
    #         plot_layout = QtWidgets.QVBoxLayout(plot_container)
            
    #         self.fig = Figure(figsize=(8, 6), dpi=100)
    #         self.canvas = FigureCanvas(self.fig)
    #         # 添加matplotlib的导航工具栏（可选）
    #         # self.toolbar = NavigationToolbar(self.canvas, plot_container)
            
    #         # plot_layout.addWidget(self.toolbar)
    #         plot_layout.addWidget(self.canvas)
            
    #         return plot_container
    def create_plot_panel(self):
        # create matplotlib Widget
        self.plot_widget = QtWidgets.QWidget()
        plot_layout = QtWidgets.QVBoxLayout(self.plot_widget)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        
        # 创建matplotlib图表
        self.fig = Figure(figsize=(8, 6), dpi=100)
        self.canvas = FigureCanvas(self.fig)
        
        # # 可选：添加matplotlib导航工具栏
        # self.toolbar = NavigationToolbar(self.canvas, self.plot_widget)
        # plot_layout.addWidget(self.toolbar)
        plot_layout.addWidget(self.canvas)   
        
    def update_waveform_plot(self, I, Q, S, ts, args):
            """更新波形图表的方法，接收从OneAWG发送的数据"""
            # 清空之前的绘图
            self.fig.clear()
            
            ax = self.fig.subplots(3)

            ax[0].plot(ts, I, '-b')
            ax[1].plot(ts, Q, '-r')
            ax[2].plot(ts, S, 'black')
            ax[0].set_ylabel("I-values", color='b')
            ax[1].set_ylabel("Q-values", color='r')
            ax[2].set_ylabel("S-values", color='black')
            ax[2].set_xlabel("Time, us")
            ax[0].grid(color='Gray', linestyle='-', linewidth=1, alpha=0.5)
            ax[1].grid(color='Gray', linestyle='-', linewidth=1, alpha=0.5)
            ax[2].grid(color='Gray', linestyle='-', linewidth=1, alpha=0.5)
            
            self.fig.subplots_adjust(wspace=0.4, hspace=0.4)
            
            
            # 更新画布显示
            self.canvas.draw()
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
