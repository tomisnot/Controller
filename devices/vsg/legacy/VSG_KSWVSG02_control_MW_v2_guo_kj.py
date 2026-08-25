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


#sampling_rate = 2.4 GHz

USUAL_DIR = os.getcwd()
DIR_WAVEFORM = USUAL_DIR+'//waveforms//waveform_dir'
DIR_PARAMS = USUAL_DIR+'//params//params_dir'
#DUMMY_FILE = USUAL_DIR + '//..//20171213//Dummy//dummy.txt'
DUMMY_FILE = USUAL_DIR + '//params//Dummy//dummy.txt'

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
        elif self.awg_name == 'TCPIP0::192.168.1.27::inst0::INSTR' and self.index_channel == '1':
            self.awg_label = """--VSG KSWVSG02--"""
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
        self.tableAWG = []
        self.P_normed = []
        self.P_normed_eff = []
        self.time_list = []
            
        self.steady_state_freq = 100
        self.steady_state_amp = -10.0 #0.54
        self.waveform_name = 'VSG_microwave_four_pulses_ns_Cheng'      # microwave_four_pulses waveform
        self.lock_thread = LockThread(self)
        # self.connect(self.lock_thread,QtCore.SIGNAL("finished()"),self.done)
        self.lock_thread.finished.connect(self.done)
        self.lock_thread.new_value_signal.connect(self.new_value_loop)
        self.perform_lock = False
#        self.bool_correct_lightshift = False
        
        
        #Boolean for synchronization while updating dummy value
        self.is_ready = True
        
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
        
        self.power_label = QtWidgets.QLabel('P0')
        self.power_LE = QtWidgets.QLineEdit(str(0.02))
        
        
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
        self.w2.addWidget(self.power_label, row=8, col=0)
        self.w2.addWidget(self.power_LE, row=8, col=1)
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
        
        for index, param in enumerate(self.module.parameter_list) : 
            label = QtWidgets.QLabel(param)
            self.label_list.append(label)
            textBox = QtWidgets.QLineEdit(str(self.module.parameter_initial[index]))
            self.param_textBox_list.append(textBox)
            
            if index < 25: # if index < 22:
                self.w3.addWidget(self.label_list[index], row=index, col=0)
                self.w3.addWidget(self.param_textBox_list[index], row=index, col=1)
            else:
                self.w3.addWidget(self.label_list[index], row=index-25, col=2)
                self.w3.addWidget(self.param_textBox_list[index], row=index-25, col=3)
                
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
                    self.steady_state_freq = int(line[1])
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
                     
            
            
    # def save_params(self):
    #     '''saves the current parameters of the waveform in the directory DIR_PARAMS'''
    #     param_file = QtWidgets.QFileDialog.getSaveFileName(self, 'Save Params', DIR_PARAMS) 

    #     if param_file:
    #         with open(param_file, 'w') as f :
    #             msg = 'Steady_state_amp' + '\t' + str(self.steady_state_amp) + '\n'
    #             f.write(msg)
    #             msg = 'Steady_state_freq' + '\t' + str(self.steady_state_freq) + '\n'
    #             f.write(msg)
    #             f.write(str(self.waveform_name) + '\n')
    #             for index,textBox in enumerate(self.param_textBox_list):
    #                 msg = ''
    #                 msg += self.module.parameter_list[index]
    #                 msg += '\t'
    #                 msg += str(textBox.text())
    #                 msg += '\n'
    #                 f.write(msg)

    #             f.close()     
     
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
                
#    def get_freq(self,t,args):
#        
#        freq = self.module.freq_sweep(t,args)
#        return freq
    
        
#    def integrated_phase(self,t,args):
#        '''
#        Integrate the frequency and the correction for the lightshift
#        to obtain the phase of our signal
#        '''
#        phase = quad(self.get_freq,0,t,args)
#        return phase[0]
    
#    def get_phase (self,args,time_list):
#        phase = [0]
#        summing_phase = 0
##        incr_phase = []
##        if self.U_Turn_checkBox.isChecked():
##            for i,t in enumerate(time_list):
##                incr_phase.append(quad(self.freq_lightshift_corrected,t,t+1/self.sampling_rate,args)[0])
##                summing_phase += incr_phase[i]
##                phase.append(summing_phase)
##            for i,t in enumerate(time_list[:-1]):
##                summing_phase += incr_phase[-(i+1)]
##                phase.append(summing_phase)
##        else:
##            for t in time_list[:-1]:
##                summing_phase += quad(self.freq_lightshift_corrected,t,t+1/self.sampling_rate,args)[0]
##                phase.append(summing_phase)
#        for t in time_list[:-1]:
#            summing_phase += quad(self.get_freq,t,t+1/self.sampling_rate,args)[0]
#            phase.append(summing_phase)
#                
#                
#        if 'offset_phase' in self.module.parameter_list:
##            print("coucou")
#            offset_phase = np.asarray([self.module.offset_phase(t,args)  for t in time_list])
#            self.offset_phase = offset_phase
#            # print(phase)
#            # print(offset_phase)
#            phase = np.asarray(phase)
#            phase += offset_phase
##            for index,element in enumerate(phase):
##                element += offset_phase[index]
##            print(phase)
#        else:
#             self.offset_phase = np.zeros(len(phase))   
#                
#        return phase

#    def create_singlet_waveform(self,args):
#        '''creates a table with the voltage as a function of time'''
#        '''and save the result in a file'''
#        t_max = args['t_max'] # duration of the waveform
#        print('Period of the waveform pattern: t_max = ', t_max, ' mus')
##        frequency_AWG = 1/t_max # frequency of the waveform
##        if self.tmax_checkBox.isChecked():
##            t_max = args['t_max']
#        n_samples = int(max(192,np.round(t_max*self.sampling_rate/16)*16)) # ensure that the number of samples is >192 and a multiple of 16
#        print("Number of samples in one pattern: ", n_samples)
#        time_list = np.linspace(0,t_max,n_samples)
#        
#        P_normed = np.asarray([self.module.power_sweep(t,args)  for t in time_list])
#        P_normed_eff =  np.asarray([self.module.power_sweep_eff(t,args)  for t in time_list])
#        freq = np.asarray([self.get_freq(t,args)  for t in time_list])
##        freq_corrected = np.asarray([self.freq_lightshift_corrected(t,args)  for t in time_list])
#        #phase = np.asarray([self.integrated_phase(t,args) for t in time_list])
#        phase = self.get_phase(args,time_list)
#        
#        table_AWG_normed = np.asarray([P_normed[index] * (np.sin(2 * np.pi * phase[index])) for index in range(len(time_list))]) # normalized waveform (between -1 and 1)
##        max_value = np.max(table_AWG_normed)
##        min_value = np.min(table_AWG_normed)
##        amplitude_AWG = max_value - min_value
##        offset_AWG = (max_value + min_value) / 2
#        
##        table_AWG = (self.MSB - self.LSB) * (table_AWG_normed - offset_AWG) / amplitude_AWG # homothety of the wanted voltage to match the range of readable values of the AWG
#        table_AWG = (self.MSB - self.LSB) * table_AWG_normed / 2    # homothety of the wanted voltage to match the range of readable values of the AWG
#        table_AWG = np.round(table_AWG)                             # converting to integers
##        print("Max = ", np.max(table_AWG))
##        print("Min = ", np.min(table_AWG))
##        print("MSB = ", self.MSB)
##        print("LSB = ", self.LSB)
#        table_AWG = np.clip(table_AWG, self.LSB, self.MSB)          # making sure that the extreme values are MSB and LSB
#        table_AWG_hex = table_AWG.astype(np.uint16)                 # converting the waveform into a hexadecimal table (big-endian)
#                                                                    # /!!!\ the Singlet AWG requires an UNSIGNED hexadecimal table !!!
#        
#        # saving the waveform in a file
#        file_waveform = DIR_WAVEFORM + '//' + str(self.waveform_name) + '.bin'
#        f = open(file_waveform, "wb")
#        for a in table_AWG_hex:
#            b = hex(a)    # change decimal integer a to hexadecimal integer b
#            b = b[2:]    # removing the '0x' at the beginning of b
#            len_b = len(b)
#            if (0 == len_b):
#                b = '0000'
#            elif (1 == len_b):
#                b = '000' + b
#            elif (2 == len_b):
#                b = '00' + b
#            elif (3 == len_b):
#                b = '0' + b
#            b = b[2:4] + b[:2] # change big-endian to little-endian
#            c = binascii.unhexlify(b)    # change hexadecimal integer b to ASCii encoded string c
#            f.write(c)
#        f.close()
#        
##        return table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list
#        return table_AWG, P_normed, P_normed_eff, phase, freq, time_list
##        return table_AWG, P_normed, P_normed_eff, phase, freq, time_list, frequency_AWG, amplitude_AWG, offset_AWG

#    def create_waveform(self,args):
#        '''creates a table with the voltage as a function of time'''
#        low_level = 0
#        high_level = 2**12-1
#        t_max = 8.0 #args['t_max'] ##HARD CODED HACK TO ENSURE SEQUENCE WORKS!!!
##        if self.tmax_checkBox.isChecked():
##            t_max = args['t_max']
#        n_samples = int(max(192,np.round(t_max*self.sampling_rate/16)*16)) # ensure that the number of samples is >192 and a multiple of 16
#        time_list = np.linspace(0,t_max,n_samples)
#    
#        P_normed = np.asarray([self.module.power_sweep(t,args)  for t in time_list])
#        P_normed_eff =  np.asarray([self.module.power_sweep_eff(t,args)  for t in time_list])
#        freq = np.asarray([self.get_freq(t,args)  for t in time_list])
##        freq_corrected = np.asarray([self.freq_lightshift_corrected(t,args)  for t in time_list])
#        #phase = np.asarray([self.integrated_phase(t,args) for t in time_list])
#        phase = self.get_phase(args,time_list)
#        
#        zero_val = (low_level + high_level) / 2.0
#        amplitude = (high_level - low_level) / 2.0
#        y = [P_normed[index] * (np.sin(2 * np.pi * phase[index])) * amplitude + zero_val for index in range(len(time_list))]
#        y = np.round(y)
#        y = np.clip(y, low_level, high_level)
#        
#        table_AWG = y.astype(np.uint16)     # converting the waveform into a hexadecimal table
#                        
##        return table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list, 
#        return table_AWG, P_normed, P_normed_eff, phase, freq, time_list, 


    't_max(us)',



    # def create_VSG_waveform(self,args):
    #     '''creates the data of I and Q as a function of time'''
    #     '''and save the result in a file *.wv'''
    #     try:
    #         self.module.update_t_range(args)
    #         print("[Info] t_max updated successfully via module.update_t_max")
    #     except AttributeError:
    #         print("[Info] module has no update_t_max method, skip t_max update")
    #     except Exception as e:
    #         print(f"[Warning] Failed to update t_max: {str(e)}, use original t_max")
            
    #     t_max = args['t_max(us)'] # duration of the waveform
    #     print('Period of the waveform pattern: t_max = ', t_max, ' mus')
    #     carrier_frequency = args['f0(MHz)'] # in the unit of MHz
    #     Actual_Ext_Delay = args['Actual_Ext_Delay(us)'] # in the unit of µs
    #     amplitude = args['amplitude(dBm)'] # in the unit of dBm 
        
    #     clock = 3.2e9 # sampling rate in Hz
    #     dt_ns = 1.0e9/clock # time step in ns
    #     time_list = np.arange(0, t_max+dt_ns*1.0e-3, dt_ns*1.0e-3)
        
    #     if time_list[-1] > t_max:
    #         time_list = time_list[:-1]
    #     nSamples = len(time_list)
    #     print(f'Number of samples: {nSamples}')

    #     I = np.zeros(nSamples)
    #     Q = np.zeros(nSamples)
    #     for i, t in enumerate(time_list):
    #         I[i] = float(self.module.I_values(t, args))
    #         Q[i] = float(self.module.Q_values(t, args))
    #     print(I)
    #     print(Q)
        

    #     ts_ns = np.arange(nSamples) * dt_ns
    #     phase_factor = 2 * np.pi * carrier_frequency * 1e-3 * ts_ns
    #     S = I * np.cos(phase_factor) - Q * np.sin(phase_factor)

    #     file_name = 'D:/Controller/test_Cheng.wv' # should be the same file as defined in function send_VSG_waveform()
    #     named_tuple = time.localtime() # get struct time 
    #     time_string = time.strftime("%Y-%m-%d;%H:%M:%S", named_tuple) #generate time stamp 

    #     with open(file_name, 'w', encoding='utf-8') as fobj_1:
    #         fobj_1.write('{TYPE: SMU-WV,0}') 
    #         fobj_1.write('{DATE:' + time_string + '}') 
    #         fobj_1.write('{CLOCK:' + str(int(clock)) + '}') 
    #         # RMS, Peak 
    #         fobj_1.write('{LEVEL OFFS:0.0,0.0}') 
    #         fobj_1.write('{SAMPLES:' + str(nSamples) + '}') 
    # #        print(len(I))
    #         fobj_1.write('{WAVEFORM-'+ str(nSamples * 4 + 1) + ':#') 


    #     with open(file_name, 'ab') as fobj_2:
    #         for i in range(len(I)):  # Write bytes to *.wv file 
    #             if I[i] > 1 or Q[i] > 1:
    #                 print('I[i]>1 or Q[i]>1 problem !!!!!!!!!!!!!')
    # #                self.plot_waveform_VSG(I, Q, S, ts, args)
    #                 I[i] = 1
    #                 Q[i] = 1
    # #                break
                
    #             # Calculate and check I values
    #             value_I = math.floor(I[i] * 32767 + 0.5)
    #             if value_I > 32767:
    #                 print('Error: I[%d] * 32767 + 0.5 resulted in a value larger than 32767: %d' % (i, value_I))
    #             clamped_value_I = max(-32768, min(32767, value_I))
    #             little_end_hex_I = clamped_value_I.to_bytes(2, byteorder='little', signed=True)
    #             fobj_2.write(little_end_hex_I)
                
    #             # Calculate and check Q values
    #             value_Q = math.floor(Q[i] * 32767 + 0.5)
    #             if value_Q > 32767:
    #                 print('Error: Q[%d] * 32767 + 0.5 resulted in a value larger than 32767: %d' % (i, value_Q))
    #             clamped_value_Q = max(-32768, min(32767, value_Q))
    #             little_end_hex_Q = clamped_value_Q.to_bytes(2, byteorder='little', signed=True)
    #             fobj_2.write(little_end_hex_Q)            
    #         fobj_2.write(bytes('}'.encode())) 
    #     if os.path.isfile(file_name): #check if file was generated 
    #         print('File ' + file_name + ' successfully generated!')
    #     return I, Q, S, time_list
        



    def create_VSG_waveform(self,args):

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
        clock_MHz = -1
        connected = False
        # args.get('clock', -1)
        clock_MHz = args.get('sample_rate(MHz)',-1)
        if clock_MHz <= 0:
            clock = 1e9 # sampling rate in Hz
        else:
            clock = clock_MHz * 1e6
        
        # clock = 1e9 # sampling rate in Hz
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
        print(I)
        print(Q)
        
        ts_ns = np.arange(nSamples) * dt_ns
        phase_factor = 2 * np.pi * carrier_frequency * 1e-3 * ts_ns
        S = I * np.cos(phase_factor) - Q * np.sin(phase_factor)
        

    
        # 本地保存bin文件
        os.makedirs('D:/waveform', exist_ok=True)
        hardware_bin_path = 'D:/waveform/test_Cheng.bin'

        # 写入bin文件：I/Q均为16位有符号整数，大端格式
        
        
        #新加取半值，严格按照matlab！！
        N_bits = 15
        V_max = 2**(N_bits-1) - 1       
        
        
        with open(hardware_bin_path, 'wb') as f:
            for i_val, q_val in zip(I, Q):
                i16 = int(np.clip(np.round(i_val * V_max), -V_max, V_max))
                q16 = int(np.clip(np.round(q_val * V_max), -V_max, V_max))
                f.write(struct.pack('<h', i16))
                f.write(struct.pack('<h', q16))
                # print(struct.pack('<h', i16),'\n',struct.pack('<h', q16))`

        print(f"波形文件生成完成: {hardware_bin_path}")
        if os.path.isfile(hardware_bin_path):
            print('File ' + hardware_bin_path + ' successfully generated!')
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
    
#        ay = fig.add_subplot(222)
#        #frecuencia = np.asarray([self.freq_lightshift_corrected(t,args) for t in time_list])
#        ay.plot(
#            time_list,
#            freq_corrected
#            )
#        #ay.set_ylim(0,1)
#        ay.set_xlim(time_list[0],time_list[-1])
#        ay.set_ylabel('Frequency Corrected (MHz)')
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
        
#        ax = fig.add_subplot(333)
#        ax.plot(
#            time_list,
#            self.offset_phase
#            )        
#        #ay.set_ylim(0,1)
#        ax.set_xlim(time_list[0],time_list[-1])
#        ax.set_ylabel('Phase corrected')
#        plt.tight_layout()        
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
        # fig, ax = plt.subplots(3)
        # ax[0].plot(ts,I,'-b')
        # ax[1].plot(ts,Q,'-r')
        # ax[2].plot(ts,S,'black')
        # ax[0].set_ylabel("I-values",color='b')
        # ax[1].set_ylabel("Q-values",color='r')
        # ax[2].set_ylabel("S-values",color='black')
        # ax[2].set_xlabel("Time, ns")
        # ax[0].grid(color='Gray', linestyle='-', linewidth=1,alpha=0.5)
        # ax[1].grid(color='Gray', linestyle='-', linewidth=1,alpha=0.5)
        # ax[2].grid(color='Gray', linestyle='-', linewidth=1,alpha=0.5)
        # plt.subplots_adjust(wspace=0.4, hspace=0.4)
        # plt.show()
    
    def reset_AWG(self):
        '''resets the default parameters of the AWG'''
        #Get the address for the AWG from The OpenChoice Instrument Manager
#        rm = visa.ResourceManager()
#        AWG_name = rm.list_resources()[0]
#        # close session with instrument
#        #awg = rm.get_instrument(AWG_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
#        awg = rm.open_resource(AWG_name)
#        rm = pyvisa.ResourceManager()
#        AWG_name_1 = rm.list_resources()[-1]
        # close session with instrument
        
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
    
#    def set_AMP_AWG(self,args):
#        '''sets the amplitude of the AWG to the asked value in args'''
#        amplitude_AWG = 2 * args['amplitude']
#        rm = pyvisa.ResourceManager()
#        # awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
#        awg = rm.open_resource(self.awg_name)
#        awg.timeout = 5000
#        awg.write('C'+self.index_channel+':BSWV AMP, ' + str(amplitude_AWG))          # updates the amplitude of channel 1 to the wanted value (in V)
#        awg.close()
       
    def usual_setting_AWG(self):
        '''
        Set the AWG to the usual setting (steady state parameters)
        '''
       
        # rm = visa.ResourceManager()
        # awg = rm.get_instrument(self.awg_name)# awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
        # awg = rm.open_resource(self.awg_name)
        VSGIPAddress = '192.168.1.27'
        port = 5025
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # sock.connect((VSGIPAddress, port))
        sock.connect((VSGIPAddress, port))
        sock.settimeout(15)     
        
        
        def scpi_config(sock, cmd, wait_time=0.05):
            """
            发送配置指令
            """
            sock.sendall((cmd + '\r\n').encode('utf-8'))
            time.sleep(wait_time)
            print(f"📤 {cmd}")  
        self.steady_state_amp = float(self.steady_state_amp_LE.text())
        self.steady_state_freq = float(self.steady_state_frequency_LE.text())
        
        config_cmds = [
            f'SOURce1:BB:SWITCH False',
            f'SOURce1:FREQuency:CW {self.steady_state_freq*1.0e6}',
            f'SOURce1:POWer:VALue {self.steady_state_amp}',
            f'OUTPut1 on'
            ]
        for cmd in config_cmds:
            scpi_config(sock ,cmd, wait_time=0.1)
        if sock:
            sock.close()
        # self.scpi_config(sock,)
        # awg.timeout = 5000
        # awg.write('SOURce1:BB:SWITCH False')
        # # awg.write('SOURce:IQ:STATe 0')                                   # switches off Arbitrary IR modulation (if not done)
        # awg.write("SOURce1:FREQuency:CW "+str(self.steady_state_freq*1.0e6))                # update the frequency of the carrier MW to the wanted value (in Hz)
        # awg.write('SOURce1:POWer:VALue'+str(self.steady_state_amp))   
        # # awg.write('SOURce1:POWer:LEVel:IMMediate:AMPlitude '+str(self.steady_state_amp)) # update the amplitude of the carrier MW to the wanted value (in dBm)
        # # awg.write('SOURce1:BB:POFFset,0')
        # for cmd in config_cmds:
        #     scpi_config(cmd, wait_time=0.1)                                            # update the phase of the carrier MW to 0
        # awg.write('OUTPut1 on')                                                             # switches on output (if not done)
        # awg.close()
    
    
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
    
    def send_VSG_waveform(self,args):
        """send the waveform in the file 'file_waveform' to the AWG """
        '''using the wanted amplitude, offset and frequency'''

        print(1)
        TryAgain = True
        
        # ins_SinolinkSLVS44A = None
        # sock = None


        # UDP_PORT = 6025     # 文件传输端口
        channel_num = '1'
        
        USE_EXTERNAL_TRIGGER = True

        # tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # tcp_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        # tcp_sock.settimeout(15)
        clock_MHz = -1
        connected = False
        carrier_frequency = args['f0(MHz)'] # in the unit of MHz
        Actual_Ext_Delay = args['Actual_Ext_Delay(us)'] # in the unit of µs
        amplitude = args['amplitude(dBm)'] # in the unit of dBm
        carrier_phase = args['carrier_phase']
        # args.get('clock', -1)
        clock_MHz = args.get('sample_rate(MHz)',-1)
        if clock_MHz <= 0:
            clock = 1e9 # sampling rate in Hz
        else:
            clock = clock_MHz * 1e6

        dt = 1.0e9/clock # time step in ns
        while TryAgain:
            try:

                print('trying to connect VSG via TCP/IP')
                VSGIPAddress = '192.168.1.27'  # VSG IP
                port = 5025  # VSG的SCPI监听端口（通用5025/5555）
                udp_port = 6025 #文件传输端口
                
                file_name = 'test_Cheng.bin'  # 要传输的.wv文件名 
                file_name = 'D:/waveform/test_Cheng.bin'
                fullPath = file_name
                # currentPath = os.getcwd()
                # fullPath = os.path.join(currentPath, file_name)
                with open(fullPath, 'rb') as f:
                    rawData = f.read()
                fileSize = len(rawData)
                strLen = len(str(fileSize))
                
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                # sock.connect((VSGIPAddress, port))
                sock.connect((VSGIPAddress, port))
                sock.settimeout(15)
                
                print('TCP/IP connected to VSG')    
                
                
                sock.sendall(b'*IDN?\n')
                
                # response = sock.recv(1024).decode().strip()
                response = sock.recv(4096).decode('utf-8', errors='ignore').strip()
                
                print(f'VSG IDN response: {response}')
                
                # rm = visa.ResourceManager()
                
                
                
                # ins_SinolinkSLVS44A = rm.open_resource(self.awg_name)
                
                channelNumStr = '1'

                # 配置函数
                # -------------------------------------------------
                def scpi_config(cmd, wait_time=0.05):
                    """
                    发送配置指令
                    """
                    sock.sendall((cmd + '\r\n').encode('utf-8'))
                    # sock.sendall(b'*OPC?\n')
                    # response = sock.recv(1024).decode().strip()

                    # # 可选：打印确认
                    # print(f"指令完成: {cmd}, 回复: {response}")
                    time.sleep(wait_time)
                    # print(f"📤 {cmd}")        

                # scpi_config(f':MMEMory:DATA:START {file_name}', wait_time=0.03)
                def wait_device_ready(timeout_s=10):
                    """
                    用 *OPC? 判断设备是否空闲
                    返回1表示空闲，0表示繁忙
                    """
                    t0 = time.time()
                    while True:
                        resp = scpi_query('*OPC?', wait_time=0.01)
                        if resp == '1':
                            print("✅ 设备空闲，可以继续")
                            return
                        if time.time() - t0 > timeout_s:
                            raise TimeoutError("等待设备空闲超时")
                        time.sleep(0.2)
                # 查询函数
                # -------------------------------------------------
                def scpi_query(cmd, wait_time=0.05):
                    """
                    发送查询指令并读取返回
                    """
                    sock.sendall((cmd + '\r\n').encode('utf-8'))
                    time.sleep(wait_time)
                    resp = sock.recv(4096).decode('utf-8', errors='ignore').strip()
                    print(f"📥 {cmd} -> {resp}")
                    return resp
                
                # -------------------------------------------------
                # 查一次错误
                # -------------------------------------------------
                def check_error():
                    """
                    查询一条最新错误
                    """
                    try:
                        resp = scpi_query(':SYSTem:ERRor?', wait_time=0.02)
                        
                        print(f"⚠️ 错误队列返回: {resp}")
                    except Exception as e:
                        print(f"⚠️ 查询错误队列失败: {e}")

                
                
                # =================================================
                # 7. 初始化
                # =================================================
                scpi_config('*CLS', wait_time=0.02)          # 清空错误
                idn_resp = scpi_query('*IDN?', wait_time=0.05)
                print(f"📌 设备标识: {idn_resp}")


                # =================================================
                # 8. 上传波形文件到仪器
                # =================================================
                bin_path = 'D:/waveform/test_Cheng.bin'
                VSG_file_name = 'test_Cheng.bin'
                
                scpi_config(f':MMEMory:DATA:START {VSG_file_name}', wait_time=0.03)

                udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                with open(bin_path, 'rb') as f:
                    raw_data = f.read()

                for i in range(0, len(raw_data), 1024):
                    chunk = raw_data[i:i + 1024]
                    udp_sock.sendto(chunk, (VSGIPAddress, udp_port))
                    time.sleep(0.001)

                udp_sock.close()

                scpi_config(':MMEMory:DATA:END', wait_time=0.05)
                print("✅ 波形文件传输完成")


                # 文件传完后查一次是否有错误
                # check_error()

                # =================================================
                # 9. 配置仪器
                # =================================================
                # 注意：
                # 这里只保留最关键的配置，尽量简单
                # 文件名只写 test_Cheng.bin，让仪器从默认目录找
                # 这样比你手写绝对路径更稳
                # rm = visa.ResourceManager()
                # ins_KSWVSG02 = rm.open_resource(self.awg_name)
                
                # scpi_config(r'*RST' , wait_time=0.5)   
                config_cmds = [
                    # 先关输出
                    r'*RST',
                    # 1. 关闭RF输出（配置前先关闭，手册8.1.1节）
                    f':SOURce{channel_num}:IQMOD:OPTIMIZEFREQRESponse:SWITCH 1',
                    f':SOURce{channel_num}:IQMOD:EQUALIZERSTATe:SWITCH 1',


                    f':SOURce{channel_num}:RF:SWITCH 0',
                    # 2. 关闭ARB模块（配置前先关闭，手册4.7.1节）
                    f':SOURce{channel_num}:BB:ARB:SWITCH 0',
                    # f':SOURce{channel_num}:IQMOD: MOD: SOURce ExternalIQOutput'
                    

                    
                    # # 开基带
                    # # 3. 启用基带模块（ARB工作前置条件，手册4.1.1节）
                    f':SOURce{channel_num}:BB:SWITCH 1',
                    
                    f':SOURce{channel_num}:IQMOD:IQBW Auto',
                    # ARB设置
                    # 4. 设置ARB类型为单文件模式（手册4.7.2节）
                    f':SOURce{channel_num}:BB:ARB:TYPE Single',
                    # 修正指令（使用绝对路径，双斜杠分隔）
                    
                    
                    # 开基带
                    # 3. 启用基带模块（ARB工作前置条件，手册4.1.1节）
                    # f':SOURce{channel_num}:BB:SWITCH 1',
                    
                    f':SOURce{channel_num}:BB:ARB:SINgle:FILE D:\\VSG\\VSG_Data\\Custom\\test_Cheng.bin',
                    # f':SOURce{channel_num}:BB:ARB:SINgle:FILE D:\\VSG\\VSG_Data\\Custom\\test_Cheng.bin',
                    # 6. 设置ARB采样率（3.2GHz，手册4.7.4.1节，单位Hz）
                    f':SOURce{channel_num}:BB:ARB:SRATe:VALue {int(clock)}',
                    # RF设置
                    # 7. 设置载波频率（10MHz=10000000Hz，手册8.1.2节）
                    # f':SOURce{channel_num}:FREQuency:VALue 160000000',
                    f':SOURce{channel_num}:FREQuency:VALue {carrier_frequency * 1e6}',
                    
                    # 8. 设置输出功率（-5dBm，手册8.1.3节）
                    f':SOURce{channel_num}:POWer:VALue {amplitude}',
                    
                    # f':SOURce{channel_num}:BB:POFFset {carrier_phase}',
                    
                    
                    #开启ALC稳定功率
                    # f':SOURce{channel_num}:RF:ALC:SWITCH On',
                    
                    # f':SOURce1:RF:ALC:MODE SingleTrigger',
                    
                    
                    # f':SOURce1:RF:PULSEMODulator:WIDTH:VALue 5us',
                
                    
                    
                    
                    
        
                    
                    # 9. 设置触发模式为单次（手册4.11.1节）
                    f':SOURce{channel_num}:BB:TRIGger:MODE Single',
                    # 10. 设置触发源为外部（手册4.11.2节）
                    f':SOURce{channel_num}:BB:TRIGger:SOURce External',
                    # 11. 设置触发极性为正极性（修改点2：Positive→pos，解决7014错误）
                    f':SOURce{channel_num}:BB:TRIGger:EXTernal:POLARity pos',
                    # 12. 设置外部触发时延（100μs，手册4.11.6节）
                    f':SOURce{channel_num}:BB:TRIGger:EXTernal:DELAY:VALue {Actual_Ext_Delay*1e3}',

                    # f':SOURce{channel_num}:BB:TRIGger:SIGNALDURation:VALue 1',
                    # 14. 开启ARB模块（手册4.7.1节）
                    f':SOURce{channel_num}:BB:ARB:SWITCH 1',
                    
                    
                    # # 开基带
                    # # 3. 启用基带模块（ARB工作前置条件，手册4.1.1节）
                    # f':SOURce{channel_num}:BB:SWITCH 1',
                    
                    
                    
                    f':SOURce{channel_num}:BB:ARB:LOAD true',

                    
                    # 15. 开启RF输出（手册8.1.1节）
                    f':SOURce{channel_num}:RF:SWITCH 1',
                    
                    f':SOURce{channel_num}:BB:ARB:RMSLEVEL:VAlue 0dBFS'
                    # r':LOCK OFF '
                    
                ]


                # 用VISA批量发送指令（统一方式）
                # ins_KSWVSG02.write('*CLS')  # 清空设备错误队列
                # time.sleep(0.1)
                # for cmd in config_cmds:
                #     ins_KSWVSG02.write(cmd)
                #     time.sleep(0.1)  # 可选：加小延迟，避免指令发送过快
                    
                #执行配置
                for cmd in config_cmds:
                    scpi_config(cmd, wait_time=0.1)
                # time.sleep(5)
                # wait_device_ready(timeout_s=15)
                # cmd = f':SOURce{channel_num}:BB:ARB:RMSLEVEL:VAlue 0dBFS'
                # scpi_config(cmd, wait_time=0.1) 

                # 重点：ARB加载后等待设备空闲
                # wait_device_ready(timeout_s=15)

                # 再查一次错误
                # check_error()

                print("\n" + "=" * 60)
                
                        
                
                # cmds = [
                #     f':SOURce{channelNumStr}:ARBitrary:STATe 0'
                #     f':SOURce{channelNumStr}:IQ:STATe 0'
                # ]

                # # 用VISA批量发送指令（统一方式）
                # ins_SinolinkSLVS44A.write('*CLS')  # 清空设备错误队列
                # time.sleep(0.1)
                # for cmd in cmds:
                #     ins_SinolinkSLVS44A.write(cmd)
                #     time.sleep(0.1)  # 可选：加小延迟，避免指令发送过快

                # print('trying to upload')

                # vsg_file_path = 'D:/Controller/test_Cheng.wv'
                # vsg_file_path_1 = 'D:/Controller/test_Cheng.bin'
                # command = f':MMEMory{channelNumStr}:DATA "{vsg_file_path}", #{strLen}{fileSize}'
                # sock.sendall(command.encode())  # 发送指令（无换行）
                # sock.sendall(rawData)  # 发送二进制数据
                # time.sleep(0.5)  # 等待传输完成
                print(f'File {file_name} uploaded to VSG via TCP/IP successfully!')
                TryAgain = False

            except Exception as e:
                print('Error when uploading: ' + str(e))
                TryAgain = False

        # carrier_frequency = args['f0(MHz)'] # in the unit of MHz
        # Actual_Ext_Delay = args['Actual_Ext_Delay(us)'] # in the unit of µs
        # amplitude = args['amplitude(dBm)'] # in the unit of dBm
        # carrier_phase = args['carrier_phase']
        # clock = 3.2e9 # sampling rate in Hz
        # dt = 1.0e9/clock # time step in ns
        
        # # 统一用VISA发送所有配置指令
        # Actual_Ext_Delay_sec = Actual_Ext_Delay * 1e-6  # sinolink指令替代 其单位为秒
        
        # # channelNumStr = '1'
        # cmds = [
        #     f':SOURce{channelNumStr}:BB:ARBitrary:WAVeform:SELect {vsg_file_path_1}',#疑似同名文件选择无法更新，因此先选择其他文件，再选择需要更新的.wv文件
        #     f':SOURce{channelNumStr}:BB:ARBitrary:WAVeform:SELect {vsg_file_path}',
        #     f':SOURce{channelNumStr}:BB:ARBitrary:CLOCk {int(clock)}Hz',
        #     f':SOURce{channelNumStr}:FREQuency {carrier_frequency*10**6}Hz',
        #     f':SOURce{channelNumStr}:POWer:LEVel:IMMediate:AMPlitude {amplitude}',
        #     f':SOURce{channelNumStr}:BB:POFFset {carrier_phase}',
        #     f':SOURce{channelNumStr}:TRIGger:SEQuence Single',
        #     f':SOURce{channelNumStr}:TRIGger:SOURce External',
        #     f':SOURce{channelNumStr}:TRIGger:TRIGger:TDELay {Actual_Ext_Delay}us',
        #     f':SOURce{channelNumStr}:BB:ARBitrary:STATe 1',
        #     f':SOURce{channelNumStr}:IQ:STATe 1'
        #     f':OUTPut{channelNumStr}:ALL:STATe 1'
        # ]

        # # 用VISA批量发送指令（统一方式）
        # ins_SinolinkSLVS44A.write('*CLS')  # 清空设备错误队列
        # time.sleep(0.1)
        # for cmd in cmds:
        #     ins_SinolinkSLVS44A.write(cmd)
        #     time.sleep(0.1)  # 可选：加小延迟，避免指令发送过快
    
    
        if sock:
            sock.close()
        








        
    def change_waveform(self,args):
#        table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list = self.create_waveform(args)
        # table_AWG, P_normed, P_normed_eff, phase, freq, time_list = self.create_singlet_waveform(args)
        # I_values, Q_values, S_values, time_list = self.create_VSG_waveform(args)
        I_values, Q_values, S_values, time_list = self.create_VSG_waveform(args)

        
#        self.plot_waveform(table_AWG, P_normed, freq, freq_corrected, phase, time_list,args)
        # self.plot_waveform(table_AWG, P_normed, freq, phase, time_list, args)
        self.plot_waveform_VSG(I_values, Q_values, S_values, time_list, args)
        print('plot done')
#        self.send_tabor_waveform(table_AWG)
        # self.send_singlet_waveform()
        self.send_VSG_waveform(args)
#        return table_AWG, P_normed, P_normed_eff, freq, freq_corrected, time_list
        return I_values, Q_values, S_values, time_list
        #change_waveform(t_max,f0,f_init,df,light_shift,P0,sigma)
    
    def get_parameters(self):
        for index, param in enumerate(self.module.parameter_list) : 
            try:
                self.args[param] = float(self.param_textBox_list[index].text())
            except ValueError:
                self.args[param] = self.param_textBox_list[index].text()
    def set_parameters(self):
        for index, param in enumerate(self.module.parameter_list): 
            value = self.args[param]
            self.param_textBox_list[index].setText(str(value))    
    def updateAWG(self):
        '''loads the AWG with a waveform with the parameters specified in the GUI'''
        
        print("---------------- UPDATING IQ modulation ----------------")
        self.get_parameters()
#        os.chdir(DIR_WAVEFORM)
#        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
        # self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.time_list =  self.change_waveform(self.args)
        self.I, self.Q, self.S, self.ts =  self.change_waveform(self.args)
#        os.chdir(USUAL_DIR)
#        self.set_AMP_AWG(self.args)
        self.set_parameters()
        print("--------------------------------------------------------------------")
        print("")
        self.is_ready = True
    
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
        
    def stop_lock(self):
        
        self.perform_lock= False     
        
    def done(self):
        
        self.lock_from_ext_button.setEnabled(True)
        self.stop_lock_button.setEnabled(False)
        self.lock_thread.terminate()
        
    def new_value_loop(self,value):
        param = self.parameter_loop_comboBox.currentText()
        index = self.parameter_loop_comboBox.currentIndex() - 1 
        self.args[param] = float(value)
        self.param_textBox_list[index].setText(value)
        self.updateAWG()
        
            
        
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