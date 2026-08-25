# -*- coding: utf-8 -*-
"""
Created on Sat 15 October 2022

@authors: CHADOQ

Cheng: 
A script to talk to the Rohde&Schwarz SMM100A Vector Signal Generator.
 (base on 'talk to SMM100A with USB.py' from Thierry and the Old AWG control code)
The basic idea is:
    (1) generate the waveform file (*.wv) of the I and Q data
    (2) transfer the file(*.wv) to the instrument SMM100A by ftp through the LAN port
        Here the IP Address and FTP shuould be the same, e.g., IPADdress "10.117.53.222".
    (3) send command by SCPI USB connection to load the waveform and set the parameters
"""

import matplotlib.pyplot as plt
import sys
import numpy as np
from scipy.integrate import quad #To integrate
import os
import pyvisa as visa
import importlib
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
from PyQt5 import QtCore, QtWidgets, QtGui
from PyQt5.QtCore import pyqtSignal
import pyqtgraph.dockarea as dockarea
import time
import binascii
import math
import ftplib
import os
import socket
import struct
from PyQt5.QtNetwork import QTcpServer, QHostAddress
import json

#sampling_rate = 2.4 GHz

USUAL_DIR = os.getcwd()
DIR_WAVEFORM = USUAL_DIR+'//waveforms//waveform_dir'
DIR_PARAMS = USUAL_DIR+'//params//params_dir'
#DUMMY_FILE = USUAL_DIR + '//..//20171213//Dummy//dummy.txt'
DUMMY_FILE = USUAL_DIR + '//params//Dummy//dummy.txt'
DUMMY_NEXT_FILE = USUAL_DIR + '//params//Dummy//dummy_next.txt'
VSG_WV_file_path = 'D:/Controller/test_Cheng.wv'
VSG_WV_REF_file_path = 'D:/Controller/multisegment_reference.wv'

FILE_NAME_WV_REF = 'D:/Controller/multisegment_reference.wv'
FILE_NAME_WV = 'D:/Controller/test_Cheng.wv'
FILE_NAME_WV_NEXT = 'D:/Controller/test_Cheng_next.wv'
DATA_LOAD_FILE = "D:/Controller/waveform_data.npz"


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


    
def UTurnList(table):
    if type(table) == np.ndarray :
        table = table.tolist()
        
    table_OneWay = table
    table_ReturnWay = np.flipud(table_OneWay).tolist()
    table = table_OneWay + table_ReturnWay
    
    return table
    
class LockThread(QtCore.QThread):
    
    new_value_signal = QtCore.pyqtSignal(str)
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        #ExpControl window is the parent
        self.parent = parent
        self.memory = '2.0'
       
    def __del__(self):
        self.wait()
        
    def run(self):
        while self.parent.perform_lock :
            time.sleep(0.1)
            with open(DUMMY_FILE,'r') as f:
                for line in f :
                    line = line.strip().split('\t')
                    value = line[0]
                    if value != self.memory:
                        self.new_value_signal.emit(value)
                        self.memory = value
                        self.parent.is_ready = False


class Lock_nextThread(QtCore.QThread):
    
    new_next_value_signal = QtCore.pyqtSignal(str)
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        #ExpControl window is the parent
        self.parent = parent
        self.memory_next = '2.0'
       
    def __del__(self):
        self.wait()
        
    def run(self):
        while self.parent.perform_compute_previously:
            time.sleep(0.1)
            with open(DUMMY_NEXT_FILE,'r') as f:
                for line in f :
                    line = line.strip().split('\t')
                    value = line[0]
                    if value == self.memory_next and self.parent.first_flag == True:
                        self.parent.compute_done = True
                        self.parent.status_label.setText(f"compute done with {value}, waiting")
                        self.parent.first_flag = False
                        
                    if value != self.memory_next:
                        time.sleep(1.0)
                        print("next value",value)
                        self.new_next_value_signal.emit(value)
                        self.memory_next = value
                        self.parent.first_flag = False

                        
class ComputeThread(QtCore.QThread):
    finished_signal = QtCore.pyqtSignal()

    def __init__(self, parent, compute_func):
        super().__init__(parent)
        self.compute_func = compute_func

    def run(self):
        self.compute_func()

        self.finished_signal.emit()     
        
        

class OneAWG(QtWidgets.QWidget):
    '''a class for the control of the AWG'''
    waveform_data_signal = pyqtSignal(object, object, object, object, object)
    def __init__(self, parent,awg_name,index_channel):
        '''initializes the class with the main parameters of the AWG'''
        
        QtWidgets.QWidget.__init__(self)
        self.parentGui = parent
        self.awg_name = awg_name
        self.index_channel = index_channel
        if self.awg_name == 'USB0::0x0AAD::0x0277::101586::0::INSTR' and self.index_channel == '1':
            self.awg_label = """--VSG SMM100A--"""
            self.sampling_rate = 2400 # sampling rate of the AWG (in MSa/s)
#            self.encoding_byte_range = 32500
            self.nb_encoding_bits = 16 # number of bits for the encoding
            self.LSB = -2**(self.nb_encoding_bits-1) # Least Significant Bit
            self.MSB = 2**(self.nb_encoding_bits-1)-1 # Most Significant Bit    
        elif self.awg_name == 'TCPIP::192.168.1.27::HISLIP0::INSTR' and self.index_channel == '1':
            self.awg_label = """--VSG SinolinkSLVS44A--"""
            self.sampling_rate = 2400 # sampling rate of the AWG (in MSa/s)
#            self.encoding_byte_range = 32500
            self.nb_encoding_bits = 16 # number of bits for the encoding
            self.LSB = -2**(self.nb_encoding_bits-1) # Least Significant Bit
            self.MSB = 2**(self.nb_encoding_bits-1)-1 # Most Significant Bit
        self.initUI()

    def initUI(self):
        '''initializes the main parameters of the AWG and creates the GUI (graphical user interface)'''
        '''using the python module pyqtgraph'''
        #AWG
        self.args = {}
        self.args_next = {}
        self.tableAWG = []
        self.P_normed = []
        self.P_normed_eff = []
        self.time_list = []
            
        self.steady_state_freq = 100
        self.steady_state_amp = -10.0 #0.54
        self.memory = '2.0'
        self.memory_next = '2.0'
        self.waveform_name = 'VSG_microwave_four_pulses_ns_Cheng'      # microwave_four_pulses waveform
        self.current_compute_value = None 
        self.lock_thread = LockThread(self)
        # self.connect(self.lock_thread,QtCore.SIGNAL("finished()"),self.done)
        self.lock_thread.finished.connect(self.done)
        self.lock_thread.new_value_signal.connect(self.new_value_loop)
        self.perform_lock = False
#        self.bool_correct_lightshift = False
        
        self.lock_next_thread = Lock_nextThread(self)
        self.lock_next_thread.finished.connect(self.done_next)
        self.lock_next_thread.new_next_value_signal.connect(self.new_next_value_loop)
        self.perform_compute_previously = False
        self.compute_done = False
        self.first_flag = False
        #Boolean for synchronization while updating dummy value
        self.is_ready = True
        self._last_vsg_send_ok = True   # VSG 发送结果标志（供 is_ready 判断）
        
        self.tcp_server = QTcpServer()
        self.tcp_server.listen(QHostAddress.LocalHost, 9999)  # 本地端口9999
        self.tcp_server.newConnection.connect(self.on_client_connected)
        self.tcp_socket = None

        # ── VSG 持久连接 ──
        self.vsg_sock = None          # 持久 TCP socket（连 VSG 192.168.1.27:5025）
        self.vsg_visa = None          # 持久 VISA instrument handle
        self.vsg_rm   = None          # 持久 VISA ResourceManager

        #GUI
        self.area = dockarea.DockArea()
        # self.setCentralWidget(self.area)
        self.resize(100,100)
        self.setWindowTitle('VSG MW control')
        self.more_than_one_waveform_loaded = False
        self.label_list = []
        self.param_textBox_list = []
        self.createDocks()


    def createDocks(self):
        '''creates the docks of the GUI (this function is called by initUI)'''
        
        '''The GUI is divided into three parts:'''
        '''- w1: AWG Steady state settings'''
        '''- w2: Arbitrary waveform options'''
        '''- w3: Arbitrary waveform parameters'''
        
        
        self.d1 = dockarea.Dock("AWG", size=(300,200))
        self.d1.hideTitleBar()
        
        
        self.area.addDock(self.d1, 'left')
        
        #######################################################################
        ## w1: AWG Steady state settings
        #######################################################################

        self.w1 = pg.LayoutWidget()
        self.label_w1 = QtWidgets.QLabel(self.awg_label)
        self.label_w1.setAlignment(QtCore.Qt.AlignCenter)
        
        self.info_AWG_label =  QtWidgets.QLabel("Info VSG:")
        self.info_AWG =  QtWidgets.QLabel()
        rm = visa.ResourceManager()
        
        try:
            # awg = rm.get_instrument(self.awg_name) #for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
            awg = rm.open_resource(self.awg_name)
            awg.clear()
    #        awg.timeout = 100000
            
            awg.write('*IDN?')
            ID = awg.read()
            self.info_AWG.setText(ID)
            awg.close()
        except:
            pass
        
        
        
        self.usual_set_AWGBtn = QtWidgets.QPushButton('Steady State')
        self.usual_set_AWGBtn.clicked.connect(self.usual_setting_AWG)
        self.steady_state_frequency_label = QtWidgets.QLabel('Freq (MHz)')
        self.steady_state_frequency_LE = QtWidgets.QLineEdit(str(self.steady_state_freq))
        self.steady_state_amp_label = QtWidgets.QLabel('Amp (dBm)')
        self.steady_state_amp_LE = QtWidgets.QLineEdit(str(self.steady_state_amp))
        
        
        self.w1.addWidget(self.label_w1, row=0, col=0, colspan=2)
        self.w1.addWidget(self.info_AWG_label, row = 1, col = 0)
        self.w1.addWidget(self.info_AWG, row = 1, col = 1)
        self.w1.addWidget(self.usual_set_AWGBtn, row=2, col=0)
        self.w1.addWidget(self.steady_state_amp_label, row=3, col = 0)
        self.w1.addWidget(self.steady_state_amp_LE, row=3, col = 1)
        self.w1.addWidget(self.steady_state_frequency_label, row=4, col = 0)
        self.w1.addWidget(self.steady_state_frequency_LE, row=4, col = 1)
        
        #######################################################################
        ## w2: Arb waveform options
        #######################################################################

        self.w2 = pg.LayoutWidget()
        
        self.label_arb = QtWidgets.QLabel("Arb Options:")
        
        self.load_waveform_button = QtWidgets.QPushButton('Load Waveform:')
        self.waveform_name_label = QtWidgets.QLabel(str(self.waveform_name))
        self.load_waveform_button.clicked.connect(self.get_name_waveform_to_load)
        

        self.update_AWG_btn = QtWidgets.QPushButton('Update values')
        self.update_AWG_btn.clicked.connect(self.updateAWG)
        
        self.save_params_btn = QtWidgets.QPushButton('Save values')
        self.save_params_btn.clicked.connect(self.save_params)
        
        self.load_params_btn = QtWidgets.QPushButton('Load values')
        self.load_params_btn.clicked.connect(self.load_params)
        
        
        self.loop_label = QtWidgets.QLabel("Loop")
        self.parameter_loop_comboBox = QtWidgets.QComboBox()
        self.parameter_loop_comboBox.addItem("Choose")
        self.lock_from_ext_button = QtWidgets.QPushButton("Lock from Dummy")
        self.lock_from_ext_button.setEnabled(True)
        self.stop_lock_button  = QtWidgets.QPushButton("Stop")
        self.stop_lock_button.setEnabled(False)
        self.lock_from_ext_button.clicked.connect(self.launch_lock_thread)
        self.stop_lock_button.clicked.connect(self.stop_lock)
        
        
        self.lock_compute_previously_button = QtWidgets.QPushButton("compute previously")
        self.lock_compute_previously_button.setEnabled(True)
        self.lock_compute_previously_button.clicked.connect(self.toggle_lock_next_thread)
        
        self.status_label = QtWidgets.QLabel("no compute previously")  # 默认显示
        self.status_label.setStyleSheet("font-size: 12px; color: gray;")

        self.power_label = QtWidgets.QLabel('P0')
        self.power_LE = QtWidgets.QLineEdit(str(0.02))

        # ── VSG 连接管理 ──
        self.vsg_connect_btn = QtWidgets.QPushButton('Connect VSG')
        self.vsg_connect_btn.clicked.connect(self.connect_vsg)
        self.vsg_disconnect_btn = QtWidgets.QPushButton('Disconnect')
        self.vsg_disconnect_btn.setEnabled(False)
        self.vsg_disconnect_btn.clicked.connect(self.disconnect_vsg)
        self.vsg_status_label = QtWidgets.QLabel('VSG: Disconnected')
        self.vsg_status_label.setStyleSheet("font-size: 12px; color: red;")

        
        self.w2.addWidget(self.label_arb, row = 0, col = 0,colspan = 2)
        self.w2.addWidget(self.load_waveform_button, row = 1, col = 0)
        self.w2.addWidget(self.waveform_name_label, row = 1, col = 1)
        self.w2.addWidget(self.update_AWG_btn, row=2, col=0, colspan=2)
        self.w2.addWidget(self.save_params_btn, row=3, col=0)
        self.w2.addWidget(self.load_params_btn, row=3, col=1)
        self.w2.addWidget(self.loop_label, row =4, col=0 )
        self.w2.addWidget(self.parameter_loop_comboBox, row =4, col=1 )
        self.w2.addWidget(self.lock_from_ext_button, row =5, col=0 )
        self.w2.addWidget(self.stop_lock_button, row =5, col=1 )
        self.w2.addWidget(self.lock_compute_previously_button, row =6, col=0 )
        self.w2.addWidget(self.status_label, row =6, col=1 )
        self.w2.addWidget(self.vsg_connect_btn, row=7, col=0)
        self.w2.addWidget(self.vsg_disconnect_btn, row=7, col=1)
        self.w2.addWidget(self.vsg_status_label, row=9, col=0, colspan=2)
        self.w2.addWidget(self.power_label, row=10, col=0)
        self.w2.addWidget(self.power_LE, row=10, col=1)
        self.power_label.setVisible(False)
        self.power_LE.setVisible(False)
            
    
        
        
        #######################################################################
        ## w3: Arb waveform parameters
        #######################################################################

        self.w3 = pg.LayoutWidget()

        
        self.load_waveform()
        
        
        self.d1.addWidget(self.w1, row=0, col=0)
        self.d1.addWidget(self.w2, row=1, col=0)
        self.d1.addWidget(self.w3, row=2, col=0)
        
        
        
#    def get_name_waveform_to_load(self):
#        raw_name = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_WAVEFORM)
#        print(raw_name)
#        print('jsuisla')
#        print(os.path.basename(raw_name[0]))
#        self.waveform_name = os.path.splitext(os.path.basename(raw_name[0]))[0]
#        print(self.waveform_name)
#        self.load_waveform()
    def on_client_connected(self):
        self.tcp_socket = self.tcp_server.nextPendingConnection()     
        self.tcp_socket.readyRead.connect(self.on_tcp_received)
        self.tcp_socket.disconnected.connect(self.tcp_socket.deleteLater)
        print("connected to calculator!")
        
    def on_tcp_received(self):
        try:
            # msg = self.tcp_socket.readAll().data().decode()
            data = self.tcp_socket.readAll()
            msg = data.data().decode('utf-8', errors='ignore').strip()
            data_json = json.loads(msg)
            if data_json.get("status") == "done":

                data = np.load(DATA_LOAD_FILE)
                self.I_next = data["I"]
                self.Q_next = data["Q"]
                self.S_next = data["S"]
                self.ts_next = data["tlist"]  
                    
                received_value = data_json["dummy_next_value"]
                print(f"compute done with value {received_value}")
                
                self.compute_done = True
                self.status_label.setText(f"compute done with value {received_value}")
                
        except Exception as e:
            print("接收数据错误：", e)
            
    def get_name_waveform_to_load(self):
        raw_name = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_WAVEFORM)
        # print(raw_name)
        # print(os.path.basename(raw_name))
        self.waveform_name = os.path.splitext(os.path.basename(raw_name[0]))[0]#todo
        self.load_waveform()

        
    def load_waveform(self):
        '''loads the file where the waveform is defined (in the directory DIR_WAVEFORM)'''
        '''and creates the interface with the parameters of the waveform'''
        self.waveform_name_label.setText(self.waveform_name)
        os.chdir(DIR_WAVEFORM)
#        print('waveform name = ',self.waveform_name)
        self.module = importlib.import_module(self.waveform_name) # self.module is the python file that contains the definition of the waveform
        os.chdir(USUAL_DIR)
        
        self.create_interface_for_waveform()
        
        
    def create_interface_for_waveform(self):
        '''creates the interface with the parameters of the waveform (called w3 in createDocks)'''
        if self.more_than_one_waveform_loaded:
            self.clean_layout_waveform()
        
        param_count = len(self.module.parameter_list)
        rows_per_col = (param_count + 1) // 2  # 自动等分两列

        for index, param in enumerate(self.module.parameter_list) : 
            label = QtWidgets.QLabel(param)
            self.label_list.append(label)
            textBox = QtWidgets.QLineEdit(str(self.module.parameter_initial[index]))
            self.param_textBox_list.append(textBox)
            
            if index < rows_per_col:
                self.w3.addWidget(self.label_list[index], row=index, col=0)
                self.w3.addWidget(self.param_textBox_list[index], row=index, col=1)
            else:
                self.w3.addWidget(self.label_list[index], row=index - rows_per_col, col=2)
                self.w3.addWidget(self.param_textBox_list[index], row=index - rows_per_col, col=3)
                
            self.parameter_loop_comboBox.addItem(param)
            
        self.more_than_one_waveform_loaded = True
        
        
    def clean_layout_waveform(self):
        '''clears the interface of the waveform parameters'''
        for widget in reversed(self.param_textBox_list):
            widget.hide()
            self.parameter_loop_comboBox.removeItem(1)  
            
        for widget in reversed(self.label_list):
            widget.hide()

        self.label_list = []
        self.param_textBox_list = []
        
        
    def load_params(self):
        '''loads the parameters of the waveform from already saved parameters'''
        param_file_tuple = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_PARAMS)
        print(param_file_tuple)
        param_file = param_file_tuple[0]
        first = True
        second = False
        third = False
        param_value_list = []
        with open(param_file,'r') as f:
            for line in f :
                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                line = line.strip().split('\t')
                if first:
                    self.steady_state_amp = float(line[1])
                    self.steady_state_amp_LE.setText(str(self.steady_state_amp))
                    first = False
                    second = True
                elif second:
                    self.steady_state_freq = float(line[1])
                    self.steady_state_frequency_LE.setText(str(self.steady_state_freq))
                    second = False
                    third = True                    
                    
                elif third:
                    waveform_name_temp = line[0]
                    third = False
                else:
                    param_value_list.append(float(line[1]))

        f.close()
        
        if waveform_name_temp != self.waveform_name:
            self.waveform_name = waveform_name_temp
            self.load_waveform()
            
        for index,textBox in enumerate(self.param_textBox_list):
            textBox.setText(str(param_value_list[index]))
            
            
    def load_params_with_file(self,param_file):
        '''loads the parameters of the waveform from already saved parameters'''
        print(param_file)
        first = True
        second = False
        third = False
        param_value_list = []
        with open(param_file,'r') as f:
            for line in f :
                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                line = line.strip().split('\t')
                if first:
                    self.steady_state_amp = float(line[1])
                    self.steady_state_amp_LE.setText(str(self.steady_state_amp))
                    first = False
                    second = True
                elif second:
                    self.steady_state_freq = float(line[1])
                    self.steady_state_frequency_LE.setText(str(self.steady_state_freq))
                    second = False
                    third = True                    
                    
                elif third:
                    waveform_name_temp = line[0]
                    third = False
                else:
                    if type(line[1]) == str:
                        param_value_list.append(line[1])
                    else:
                        param_value_list.append(float(line[1]))

        f.close()
        
        if waveform_name_temp != self.waveform_name:
            self.waveform_name = waveform_name_temp
            self.load_waveform()
            
        for index,textBox in enumerate(self.param_textBox_list):
            textBox.setText(str(param_value_list[index]))            

     
    def save_params(self):
        '''saves the current parameters of the waveform in the directory DIR_PARAMS'''
        param_file_tuple = QtWidgets.QFileDialog.getSaveFileName(self, 'Save Params', DIR_PARAMS) 
        param_file = param_file_tuple[0]
        if param_file:
            with open(param_file, 'w', encoding='utf-8') as f :
                msg = 'Steady_state_amp' + '\t' + str(self.steady_state_amp) + '\n'
                f.write(msg)
                msg = 'Steady_state_freq' + '\t' + str(self.steady_state_freq) + '\n'
                f.write(msg)
                f.write(str(self.waveform_name) + '\n')
                for index,textBox in enumerate(self.param_textBox_list):
                    msg = ''
                    msg += self.module.parameter_list[index]
                    msg += '\t'
                    msg += str(textBox.text())
                    msg += '\n'
                    f.write(msg)
            
    def save_params_auto(self):
    
        param_file = self.parentGui.parent.dirnameforAWG

        if param_file:
            with open(param_file, 'w') as f :
                msg = 'Steady_state_amp' + '\t' + str(self.steady_state_amp) + '\n'
                f.write(msg)
                msg = 'Steady_state_freq' + '\t' + str(self.steady_state_freq) + '\n'
                f.write(msg)
                f.write(str(self.waveform_name) + '\n')
                for index,textBox in enumerate(self.param_textBox_list):
                    msg = ''
                    msg += self.module.parameter_list[index]
                    msg += '\t'
                    msg += str(textBox.text())
                    msg += '\n'
                    f.write(msg)

                f.close()
                
    def save_params_auto_bis(self, param_file):
        '''same function as above, but takes as an argument the name of the file were the parameters are saved: param_file'''
        
        if param_file:
            with open(param_file, 'w') as f :
                msg = 'Steady_state_amp' + '\t' + str(self.steady_state_amp) + '\n'
                f.write(msg)
                msg = 'Steady_state_freq' + '\t' + str(self.steady_state_freq) + '\n'
                f.write(msg)
                f.write(str(self.waveform_name) + '\n')
                for index,textBox in enumerate(self.param_textBox_list):
                    msg = ''
                    msg += self.module.parameter_list[index]
                    msg += '\t'
                    msg += str(textBox.text())
                    msg += '\n'
                    f.write(msg)

                f.close()                
                



    def create_VSG_waveform(self,args,file_name):
        '''creates the data of I and Q as a function of time'''
        '''and save the result in a file *.wv'''
        try:
            self.module.update_t_range(args)
            print("[Info] t_max updated successfully via module.update_t_max")
        except AttributeError:
            print("[Info] module has no update_t_max method, skip t_max update")
        except Exception as e:
            print(f"[Warning] Failed to update t_max: {str(e)}, use original t_max")
        t_max = args['t_max(us)'] # duration of the waveform
        print('Period of the waveform pattern: t_max = ', t_max, ' mus')
        carrier_frequency = args['f0(MHz)'] # in the unit of MHz
        Actual_Ext_Delay = args['Actual_Ext_Delay(us)'] # in the unit of µs
        amplitude = args['amplitude(dBm)'] # in the unit of dBm 
        
        clock = 3.2e9 # sampling rate in Hz
        dt_ns = 1.0e9/clock # time step in ns
        time_list = np.arange(0, t_max+dt_ns*1.0e-3, dt_ns*1.0e-3)
        
        if time_list[-1] > t_max:
            time_list = time_list[:-1]
        nSamples = len(time_list)
        print(f'Number of samples: {nSamples}')

        I = np.zeros(nSamples)
        Q = np.zeros(nSamples)
        for i, t in enumerate(time_list):
            I[i] = float(self.module.I_values(t, args))
            Q[i] = float(self.module.Q_values(t, args))
        # print(I)
        # print(Q)
        

        # ts = [i*dt for i in range(len(I))]
        # S = [I[i]*np.cos(2*np.pi*carrier_frequency*1.0e-3*ts[i])-Q[i]*np.sin(2*np.pi*carrier_frequency*1.0e-3*ts[i]) for i in range(len(I))]
        ts_ns = np.arange(nSamples) * dt_ns
        phase_factor = 2 * np.pi * carrier_frequency * 1e-3 * ts_ns
        S = I * np.cos(phase_factor) - Q * np.sin(phase_factor)
        
        # prepare for the .wv file
        # file_name = 'D:/Controller/test_Cheng.wv' # should be the same file as defined in function send_VSG_waveform()
        named_tuple = time.localtime() # get struct time 
        time_string = time.strftime("%Y-%m-%d;%H:%M:%S", named_tuple) #generate time stamp 


        with open(file_name, 'w', encoding='utf-8') as fobj_1:
            fobj_1.write('{TYPE: SMU-WV,0}') 
            fobj_1.write('{DATE:' + time_string + '}') 
            fobj_1.write('{CLOCK:' + str(int(clock)) + '}') 
            # RMS, Peak 
            fobj_1.write('{LEVEL OFFS:0.0,0.0}') 
            fobj_1.write('{SAMPLES:' + str(nSamples) + '}') 
    #        print(len(I))
            fobj_1.write('{WAVEFORM-'+ str(nSamples * 4 + 1) + ':#') 


        with open(file_name, 'ab') as fobj_2:
            for i in range(len(I)):  # Write bytes to *.wv file 
                if I[i] > 1 or Q[i] > 1:
                    print('I[i]>1 or Q[i]>1 problem !!!!!!!!!!!!!')
    #                self.plot_waveform_VSG(I, Q, S, ts, args)
                    I[i] = 1
                    Q[i] = 1
    #                break
                
                # Calculate and check I values
                value_I = math.floor(I[i] * 32767 + 0.5)
                if value_I > 32767:
                    print('Error: I[%d] * 32767 + 0.5 resulted in a value larger than 32767: %d' % (i, value_I))
                clamped_value_I = max(-32768, min(32767, value_I))
                little_end_hex_I = clamped_value_I.to_bytes(2, byteorder='little', signed=True)
                fobj_2.write(little_end_hex_I)
                
                # Calculate and check Q values
                value_Q = math.floor(Q[i] * 32767 + 0.5)
                if value_Q > 32767:
                    print('Error: Q[%d] * 32767 + 0.5 resulted in a value larger than 32767: %d' % (i, value_Q))
                clamped_value_Q = max(-32768, min(32767, value_Q))
                little_end_hex_Q = clamped_value_Q.to_bytes(2, byteorder='little', signed=True)
                fobj_2.write(little_end_hex_Q)            
            fobj_2.write(bytes('}'.encode())) 
        if os.path.isfile(file_name): #check if file was generated 
            print('File ' + file_name + ' successfully generated!')
        return I, Q, S, time_list
        


    

    
    def plot_waveform(self,table_AWG, P_normed, freq, phase, time_list,args):
        np.save('timeGenerator.npy',time_list)
        np.save('PowerGenerator.npy',P_normed)
        np.save('FrequencyGenerator.npy',freq)
#        np.save('CorrectedFrequencyGenerator.npy',freq_corrected)
        np.save('WaveGenerator.npy',table_AWG)
        
        fig = plt.figure(figsize = (10,10))
        ax = fig.add_subplot(331)
        ax.plot(
            time_list,
            P_normed
            )
        ax.set_ylim(0,1.1)
        ax.set_xlim(time_list[0],time_list[-1])
        ax.set_ylabel('Power (normalized)')

#    
        ay = fig.add_subplot(335)
        ay.plot(
            time_list,
            freq
            )
        #ay.set_ylim(0,1)
        ay.set_xlim(time_list[0],time_list[-1])
        ay.set_ylabel('Frequency (MHz)')
    
        ay = fig.add_subplot(334)
        ay.plot(
            time_list,
            table_AWG
            )
        ay.set_xlim(time_list[0],time_list[-1])
        ay.set_ylabel('Amplitude (AWG)')
        
        ax = fig.add_subplot(332)
        ax.plot(
            time_list,
            phase
            )
        ax.set_xlim(time_list[0],time_list[-1])
        ax.set_ylabel('Phase (degrees)')

        plt.subplots_adjust(
                    wspace=0.4, 
                    hspace=0.2)
        plt.show()

    def plot_waveform_VSG(self, I, Q, S, ts, args):
        self.waveform_data_signal.emit(I, Q, S, ts, args)
        np.save(DIR_WAVEFORM+'//timeGenerator.npy',ts)
        np.save(DIR_WAVEFORM+'//Q.npy',Q)
        np.save(DIR_WAVEFORM+'//I.npy',I)
        np.save(DIR_WAVEFORM+'//WaveGenerator.npy',S)

    
    def reset_AWG(self):
        '''resets the default parameters of the AWG'''

        
        rm = visa.ResourceManager()
        # awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
        awg = rm.open_resource(self.awg_name)
        
    
#        awg.timeout = 5000
    
        #reset instrument
        awg.write('*RST')                                       # resets the parameters to the default mode
        awg.write('*CLS')                                       # clears the data in memory
        # awg.write('C'+self.index_channel+':OUTP ON')                                 # switches on channel 1 (if not done)
        awg.write('C'+self.index_channel+':OUTP ON')    

        # awg.write('*IDN?')
        # print(awg.read())
        awg.close()
    

        
    def usual_setting_AWG(self):
        '''
        Set the AWG to the usual setting (steady state parameters).
        Uses persistent VISA connection if available; falls back to a temporary one.
        '''

        self.steady_state_amp = float(self.steady_state_amp_LE.text())
        self.steady_state_freq = float(self.steady_state_frequency_LE.text())

        # 优先使用持久 VISA 连接
        if self.vsg_visa is not None:
            awg = self.vsg_visa
            close_after = False
        else:
            rm = visa.ResourceManager()
            awg = rm.open_resource(self.awg_name)
            close_after = True

        awg.timeout = 5000
        awg.write('SOURce:BB:ARBitrary:STATe OFF')
        awg.write('SOURce:IQ:STATe 0')
        awg.write("SOURce1:FREQuency:CW "+str(self.steady_state_freq*1.0e6))
        awg.write('SOURce1:POWer:LEVel:IMMediate:AMPlitude '+str(self.steady_state_amp))
        awg.write('SOURce1:BB:POFFset,0')
        awg.write('OUTPut1 on')

        if close_after:
            awg.close()
    
    
    def save_waveform(self,folder):
        '''saves the current waveform'''
        folder = self.parentGui.experimentDirectory
        save_dict(os.path.join(folder,'parameters.dat'), self.args)
        np.save(os.path.join(folder,'table_AWG.npy'), self.table_AWG)
        np.save(os.path.join(folder,'P_normed.npy'), self.P_normed)
        np.save(os.path.join(folder,'P_normed_eff.npy'), self.P_normed_eff)
        np.save(os.path.join(folder,'freq.npy'),self.freq)
#        np.save(os.path.join(folder,'freq_corrected.npy'),self.freq_corrected)
        np.save(os.path.join(folder,'time_list.npy'), self.time_list)
        

    def send_singlet_waveform(self):
        """send the waveform in the file 'file_waveform' to the AWG """
        '''using the wanted amplitude, offset and frequency'''
        
        rm = visa.ResourceManager()
        # awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
        awg = rm.open_resource(self.awg_name)

#        awg.timeout = 5000
        
        t_max = self.args['t_max'] # global duration of the waveform
        frequency_AWG = 1e6 / t_max # global frequency of the waveform (in Hz)
#        print('frequency_AWG = ', frequency_AWG * 1e-6, ' MHz')
        
        amplitude_AWG = 2 * self.args['amplitude'] # global peak to peak amplitude of the waveform (in V)
#        print('amplitude_AWG = ', amplitude_AWG, ' V')
        
        file_waveform = DIR_WAVEFORM + '//' + str(self.waveform_name) + '.bin' # file containing the waveform to be sent
        f = open(file_waveform, "rb")
        data = f.read().decode("latin1")
    #    print('write class:', type(data))
    #    print('data:',data)
    #    print('write bytes:',len(data))
        
        awg.write('C'+self.index_channel+':BursTWaVe STATE,ON') # puts the AWG in 'Burst' mode
        awg.write('C'+self.index_channel+':BursTWaVe TRSR,EXT') # puts the trigger in external mode (trig by a TTL signal on the 'AUX IN/OUT' port)

        awg.write_termination = ''
#        awg.write("C'+self.index_channel+':WVDT WVNM,wave1,FREQ,%s,AMPL,%s,OFST,0.0,PHASE,0.0,WAVEDATA,%s" %(frequency_AWG, amplitude_AWG, data),encoding='latin1')    #"X" series (SDG1000X/SDG2000X/SDG6000X/X-E)
#        awg.write("C'+self.index_channel+':ARWV NAME,wave1")
        awg.write("C"+self.index_channel+":WVDT WVNM,"+self.waveform_name+",FREQ,%s,AMPL,%s,OFST,0.0,PHASE,0.0,WAVEDATA,%s" %(frequency_AWG, amplitude_AWG, data),encoding='latin1')    #"X" series (SDG1000X/SDG2000X/SDG6000X/X-E)
        awg.write("C"+self.index_channel+":ARWV NAME,"+self.waveform_name)
        f.close()
        return data

    # ═══════════════════════════════════════════════════════════
    #  VSG 持久连接管理
    # ═══════════════════════════════════════════════════════════

    def connect_vsg(self):
        try:
            self.vsg_status_label.setText('VSG: Connecting...')
            self.vsg_status_label.setStyleSheet("font-size: 12px; color: orange;")

            # 建立 VISA 连接
            self.vsg_rm = visa.ResourceManager()
            self.vsg_visa = self.vsg_rm.open_resource(self.awg_name)
            self.vsg_visa.timeout = 10000

            # 建立 TCP socket 连接
            VSGIPAddress = '192.168.1.27'
            port = 5025
            self.vsg_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.vsg_sock.settimeout(10)
            self.vsg_sock.connect((VSGIPAddress, port))

            # 验证连接
            self.vsg_sock.sendall(b'*IDN?\n')
            response = self.vsg_sock.recv(1024).decode().strip()
            print(f'VSG connected. IDN: {response}')

            self.vsg_status_label.setText(f'VSG: Connected ({response[:30]}...)')
            self.vsg_status_label.setStyleSheet("font-size: 12px; color: green;")
            self.vsg_connect_btn.setEnabled(False)
            self.vsg_disconnect_btn.setEnabled(True)
        except Exception as e:
            self.vsg_status_label.setText(f'VSG: Connect failed')
            self.vsg_status_label.setStyleSheet("font-size: 12px; color: red;")
            print(f'VSG connect error: {e}')
            # 清理失败的连接
            self._close_vsg_connections()

    def disconnect_vsg(self):
        self._close_vsg_connections()
        self.vsg_status_label.setText('VSG: Disconnected')
        self.vsg_status_label.setStyleSheet("font-size: 12px; color: red;")
        self.vsg_connect_btn.setEnabled(True)
        self.vsg_disconnect_btn.setEnabled(False)
        print('VSG disconnected.')

    def _close_vsg_connections(self):
        if self.vsg_sock:
            try:
                self.vsg_sock.close()
            except:
                pass
            self.vsg_sock = None
        if self.vsg_visa:
            try:
                self.vsg_visa.close()
            except:
                pass
            self.vsg_visa = None

    def _ensure_vsg_connected(self):
        if self.vsg_sock is None or self.vsg_visa is None:
            print('[VSG] Not connected, attempting auto-connect...')
            self.connect_vsg()
            if self.vsg_sock is None:
                print('[VSG] Auto-connect failed, skipping send.')
                return False
        return True

    def send_VSG_waveform_ref(self,args,file_name,vsg_file_path):
        if not self._ensure_vsg_connected():
            self._last_vsg_send_ok = False
            return False

        channelNumStr = '1'
        try:
            # 读取波形文件
            with open(file_name, 'rb') as f:
                rawData = f.read()
            fileSize = len(rawData)
            strLen = len(str(fileSize))

            # # 关闭 IQ 调制（安全操作）
            # cmds = [
            #     f':SOURce{channelNumStr}:ARBitrary:STATe 0'
            #     f':SOURce{channelNumStr}:IQ:STATe 0'
            # ]
            # self.vsg_visa.write('*CLS')
            # time.sleep(0.1)
            # for cmd in cmds:
            #     self.vsg_visa.write(cmd)
                # time.sleep(0.1)

            print('trying to upload (ref)')
            command = f':MMEMory{channelNumStr}:DATA "{vsg_file_path}", #{strLen}{fileSize}'
            self.vsg_sock.sendall(command.encode())
            self.vsg_sock.sendall(rawData)
            time.sleep(0.5)
            print(f'File {file_name} uploaded to VSG via TCP/IP successfully!')
            self._last_vsg_send_ok = True
            return True
        except Exception as e:
            print('Error when uploading ref: ' + str(e))
            self._last_vsg_send_ok = False
            return False
                
    def send_VSG_waveform(self,args,file_name,vsg_file_path):
        """send the waveform in the file 'file_waveform' to the VSG (uses persistent connection)"""

        if not self._ensure_vsg_connected():
            self._last_vsg_send_ok = False
            return False

        channelNumStr = '1'
        try:
            # 读取波形文件
            with open(file_name, 'rb') as f:
                rawData = f.read()
            fileSize = len(rawData)
            strLen = len(str(fileSize))

            # # 关闭 IQ 调制（安全操作）
            # cmds_pre = [
            #     f':SOURce{channelNumStr}:ARBitrary:STATe 0'
            #     f':SOURce{channelNumStr}:IQ:STATe 0'
            # ]
            # self.vsg_visa.write('*CLS')
            # time.sleep(0.1)
            # for cmd in cmds_pre:
            #     self.vsg_visa.write(cmd)
            #     time.sleep(0.1)

            # 上传波形文件
            print('trying to upload')
            command = f':MMEMory{channelNumStr}:DATA "{vsg_file_path}", #{strLen}{fileSize}'
            self.vsg_sock.sendall(command.encode())
            self.vsg_sock.sendall(rawData)
            time.sleep(0.5)
            print(f'File {file_name} uploaded to VSG via TCP/IP successfully!')
        except Exception as e:
            print('Error when uploading: ' + str(e))
            self._last_vsg_send_ok = False
            return False

        # 配置载波参数
        carrier_frequency = args['f0(MHz)']
        amplitude = args['amplitude(dBm)']
        carrier_phase = args['carrier_phase']
        clock = 3.2e9

        list_path = 'D:/VectorSignalGenerator/test_111.inf_mswv'
        list_bin_path = 'D:/VectorSignalGenerator/test_111.bin'

        cmds = [
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:OFILe {list_bin_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:STATe 0',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:NEW {list_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend {vsg_file_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend {VSG_WV_REF_file_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:FS 0,{int(clock)}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:FS 1,{int(clock)}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:LEVel:MODEUNCH',
            f':SOURce{channelNumStr}:BB:ARBitrary:TRIGger:SMODe SAME',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:NEXT: 1',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:NEXT:SOURce NSEGM',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:STATe 1',
            f':SOURce{channelNumStr}:FREQuency {carrier_frequency*10**6}Hz',
            f':SOURce{channelNumStr}:POWer:LEVel:IMMediate:AMPlitude {amplitude}',
            f':SOURce{channelNumStr}:BB:POFFset {carrier_phase}',
            f':OUTPut{channelNumStr}:OUTPut:STATe 1'
        ]

        self.vsg_visa.write('*CLS')
        time.sleep(0.1)
        for cmd in cmds:
            self.vsg_visa.write(cmd)
            time.sleep(0.1)

        self._last_vsg_send_ok = True
        return True
        
    def change_waveform_withoutsend(self,args):    
        I_values, Q_values, S_values, time_list = self.create_VSG_waveform(args,FILE_NAME_WV_NEXT)

        return I_values, Q_values, S_values, time_list
        
    def change_waveform(self,args):
#        table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list = self.create_waveform(args)
        # table_AWG, P_normed, P_normed_eff, phase, freq, time_list = self.create_singlet_waveform(args)
        # I_values, Q_values, S_values, time_list = self.create_VSG_waveform(args)
        I_values, Q_values, S_values, time_list = self.create_VSG_waveform(args,FILE_NAME_WV)

        
#        self.plot_waveform(table_AWG, P_normed, freq, freq_corrected, phase, time_list,args)
        # self.plot_waveform(table_AWG, P_normed, freq, phase, time_list, args)
        self.plot_waveform_VSG(I_values, Q_values, S_values, time_list, args)
        print('plot done')
#        self.send_tabor_waveform(table_AWG)
        # self.send_singlet_waveform()
        self.send_VSG_waveform(args,FILE_NAME_WV,VSG_WV_file_path)
#        return table_AWG, P_normed, P_normed_eff, freq, freq_corrected, time_list
        return I_values, Q_values, S_values, time_list
        #change_waveform(t_max,f0,f_init,df,light_shift,P0,sigma)
    
    def get_parameters(self,args):
        for index, param in enumerate(self.module.parameter_list) : 
            try:
                args[param] = float(self.param_textBox_list[index].text())
            except ValueError:
                args[param] = self.param_textBox_list[index].text()
    def set_parameters(self,args):
        for index, param in enumerate(self.module.parameter_list): 
            value = args[param]
            self.param_textBox_list[index].setText(str(value))   
    def isarguments_same(self, dict1, dict2):
        if dict1.keys() != dict2.keys():
            return False
    
        for key in dict1:
            if abs(float(dict1[key]) - float(dict2[key])) > 1e-9:
                return False
    
        return True

        
    def updateAWG(self):
        '''loads the AWG with a waveform with the parameters specified in the GUI'''
        'check file exsist'

        
        self.get_parameters(self.args)
        dict_same_flag = self.isarguments_same(self.args,self.args_next)
        print("dict_same_flag",dict_same_flag)
        
        # 发送参考波形文件
        ref_ok = True
        if os.path.exists(FILE_NAME_WV_REF):
            ref_ok = self.send_VSG_waveform_ref(self.args,FILE_NAME_WV_REF,VSG_WV_REF_file_path)
        else:
            print(f"参考波形文件不存在：{FILE_NAME_WV_REF}，请先生成参考波形文件！")
        
        print("---------------- UPDATING IQ modulation ----------------")
        main_ok = False
        if self.perform_compute_previously == True and self.compute_done == True and dict_same_flag == True:
            print("updating previous! send file",FILE_NAME_WV_NEXT)
            self.get_parameters(self.args_next)
            self.set_parameters(self.args)
            self.plot_waveform_VSG(self.I_next, self.Q_next, self.S_next, self.ts_next, self.args)
            print('plot done')
            main_ok = self.send_VSG_waveform(self.args,FILE_NAME_WV_NEXT,VSG_WV_file_path)
        else:
            print("updating normally! send file",FILE_NAME_WV)
            self.get_parameters(self.args)
    #        os.chdir(DIR_WAVEFORM)
    #        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
            # self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.time_list =  self.change_waveform(self.args)
            self.I, self.Q, self.S, self.ts =  self.change_waveform(self.args)
    #        os.chdir(USUAL_DIR)
    #        self.set_AMP_AWG(self.args)
            self.set_parameters(self.args)
            main_ok = self._last_vsg_send_ok  # change_waveform 内部调 send_VSG_waveform 时会设置此标志
        
        print("--------------------------------------------------------------------")
        print("")
        self.is_ready = (ref_ok and main_ok)
        if not self.is_ready:
            print("[WARNING] VSG send failed, is_ready remains False")
    def update_compute_previous(self):
        # self.get_parameters(self.args_next)
        print("compute previous trigger")
        self.I_next, self.Q_next, self.S_next, self.ts_next =  self.change_waveform_withoutsend(self.args_next)
        
        
        
    def updateAWG_superloop(self,new_value):
        'Update the AWG with the new parameter in a superloop'
        modo = self.combo_parameter_SL.currentText()
        self.args[modo] = new_value
#        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.time_list =  self.change_waveform(self.args)
        self.set_AMP_AWG(self.args)
        
    def launch_lock_thread(self):
        self.lock_thread.start()
        self.lock_from_ext_button.setEnabled(False)
        self.stop_lock_button.setEnabled(True)
        self.perform_lock = True
        
    def toggle_lock_next_thread(self):
        if self.lock_compute_previously_button.text() == "compute previously":
            self.first_flag = True
            self.perform_compute_previously = True
            self.compute_done = False
            self.lock_next_thread.start()
            self.lock_compute_previously_button.setText("stop previously")
            self.status_label.setText("start thread, waiting")
            self.status_label.setStyleSheet("color: blue;")
    
        else:
            self.perform_compute_previously = False
            self.first_flag = False

        
    def stop_lock(self):
        self.perform_lock= False       
        
    def done(self):
        self.lock_from_ext_button.setEnabled(True)
        self.stop_lock_button.setEnabled(False)
        self.lock_thread.terminate()
    def done_next(self):      
        self.lock_compute_previously_button.setText("compute previously")
        self.status_label.setText("no compute previously")
        self.lock_next_thread.terminate()

    def new_value_loop(self,value):
        print("self.compute_done before dummy",self.compute_done)
        param = self.parameter_loop_comboBox.currentText()
        index = self.parameter_loop_comboBox.currentIndex() - 1 
        self.args[param] = float(value)
        self.param_textBox_list[index].setText(value)
        self.updateAWG()
        
        dict_same_flag = self.isarguments_same(self.args,self.args_next)
        print("dict_same_flag after dummy",dict_same_flag)
        
    # def new_next_value_loop(self,value):
    #     self.compute_done = False
    #     self.status_label.setText("computing")
    #     param_next = self.parameter_loop_comboBox.currentText()
    #     index_next = self.parameter_loop_comboBox.currentIndex() - 1 
    #     self.args_next = self.args
    #     self.args_next[param_next] = float(value)
    #     # self.param_textBox_list[index].setText(value)
    #     self.update_compute_previous()
    #     self.compute_done = True
    #     self.status_label.setText("computing done, updated wv file")
    def new_next_value_loop(self, value):
        
        self.compute_done = False
        print("self.compute_done before computing",self.compute_done)
        self.status_label.setText(f"computing, value {value}")
        self.current_calc_value = value 
        param_next = self.parameter_loop_comboBox.currentText()
        self.args_next = self.args.copy()
        self.args_next[param_next] = float(value)
        
        if self.tcp_socket:
            send_data = {
                "args_next": self.args_next,
                "dummy_next_value": value,  # 把当前计算的value一起发过去
                "waveform_name": self.waveform_name  
            }
            data = json.dumps(send_data)
            self.tcp_socket.write(data.encode())
            
    def _on_compute_finished(self,value):
        self.compute_done = True
        self.status_label.setText(f"compute done with {value}, waiting")
        print("compute previously successfully")
        print("self.compute_done after computing",self.compute_done)
            
        
def main():        
    
    app = QtWidgets.QApplication(sys.argv)
    awg_gui = OneAWG()
    
    try :
        ret = app.exec_()
    except Exception as err:
        print('Error occurred',type(err))
    finally :
        #We have to clear the tasks when we close the program
        #or we will have problems when we restart it (if the tasks are not cleared
        #the program won't be able to create them again at the beginning) 
        del awg_gui
        print('It has been great to work with you')
    return ret

if __name__ == '__main__':
    main()