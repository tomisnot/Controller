# -*- coding: utf-8 -*-
"""
Created on Wed 29 September 2021

@authors: CHADOQ

A script to talk to the Singlet AWG used for the AOM of the addressing (borrowed from Heidelberg and from 
th website https://siglentna.com/application-note/programming-example-create-a-stair-step-waveform-using-python-and-pyvisa-using-lan-sdg1000x-sdg2000x-sdg6000x/).
Name of the AWG: Siglent SDG6022X.
Uses one of the C2 channels (C2).

Encoding of the Siglent AWG: Little endian, n-bit 2's complement
with n = 16 bit for SDG6000X and SDG2000X, and n = 14 bit data for SDG1000X

"""

import matplotlib.pyplot as plt
#from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
#from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
import sys

import numpy as np
from scipy.integrate import quad #To integrate
import os
import pyvisa as visa
import importlib
#from linear_3steps_v3 import power_sweep, power_sweep_eff, freq_sweep, parameter_list, parameter_initial
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
import pyqtgraph.dockarea as dockarea
import time
import binascii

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
        
        
    
class OneAWG(QtWidgets.QMainWindow):
    '''a class for the control of the AWG'''

    def __init__(self, parent,awg_name,index_channel):
        '''initializes the class with the main parameters of the AWG'''
        
        QtWidgets.QMainWindow.__init__(self)
        self.parentGui = parent
        self.awg_name = awg_name
        self.index_channel = index_channel
#        if self.awg_name == 'USB0::0x0957::0x2307::MY50001393::0::INSTR' and self.index_channel == '1':
#            self.awg_label = """--AWG 1 (Blue)--"""
#            self.sampling_rate = 250
#            self.encoding_byte_range = 32500
#        elif self.awg_name == 'USB0::0x0957::0x2307::MY50001393::0::INSTR' and self.index_channel == '2':
#            self.awg_label = """--AWG 2 (Red)--"""
#            self.sampling_rate = 250
#            self.encoding_byte_range = 32500
#        elif self.awg_name == 'USB0::5772::20610::0000217419::0::INSTR'and self.index_channel == '1':   #NEW
#        # elif self.awg_name == 'USB0::0x0957::0x5407::MY53700323::0::INSTR':   #OLD
#            self.awg_label = """--AWG 3 (MW)--"""
#            self.sampling_rate = 5000 #NEW
#            self.encoding_byte_range = 32500
        if self.awg_name == 'USB0::0xF4EC::0x1101::SDG6XFCQ6R0607::0::INSTR' and self.index_channel == '2':
            self.awg_label = """--AWG 6 (single Addressing 250MHz)--"""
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
        self.steady_state_freq = 250
        self.steady_state_amp = 0.002 #0.54
        self.waveform_name = 'microwave_four_pulses_v2'
        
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
        self.setCentralWidget(self.area)
        self.resize(100,100)
        self.setWindowTitle('Control AWG 5 (AOM PD MW)')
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
        
        self.info_AWG_label =  QtWidgets.QLabel("Info AWG:")
        self.info_AWG =  QtWidgets.QLabel()
        rm = visa.ResourceManager()
        
        try:
            awg = rm.open_resource(self.awg_name) # awg is an USBInstrument object that is used to talk to the AWG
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
        self.steady_state_amp_label = QtWidgets.QLabel('Amp (Vpp)')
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
        
        
        
    def get_name_waveform_to_load(self):
        raw_name = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_WAVEFORM)
        self.waveform_name = os.path.splitext(os.path.basename(raw_name))[0]
        self.load_waveform()

        
    def load_waveform(self):
        '''loads the file where the waveform is defined (in the directory DIR_WAVEFORM)'''
        '''and creates the interface with the parameters of the waveform'''
        self.waveform_name_label.setText(self.waveform_name)
        os.chdir(DIR_WAVEFORM)
        self.module = importlib.import_module(self.waveform_name) # self.module is the python file that contains the definition of the waveform
        os.chdir(USUAL_DIR)
                
        if self.usual_set_AWGBtn.isEnabled() == False:
            self.usual_set_AWGBtn.setEnabled(True)
            self.steady_state_status = False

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
            
            self.w3.addWidget(self.label_list[index], row=index, col=0)
            self.w3.addWidget(self.param_textBox_list[index], row=index, col=1)
            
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
        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_PARAMS)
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
            for param_num, line in enumerate(f) :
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
                    if param_num == 20:# line of the steady state
                        self.steady_state_status = eval(line[1])
                    else:
                        param_value_list.append(float(line[1]))



        f.close()
        
        if waveform_name_temp != self.waveform_name:
            self.waveform_name = waveform_name_temp
            self.load_waveform()
            
        for index,textBox in enumerate(self.param_textBox_list):
            textBox.setText(str(param_value_list[index]))
            
        # Chekc operation mode: steady state or not
        if self.steady_state_status:
            self.usual_setting_AWG()     
            
    def save_params(self):
        '''saves the current parameters of the waveform in the directory DIR_PARAMS'''
        param_file = QtWidgets.QFileDialog.getSaveFileName(self, 'Save Params', DIR_PARAMS) 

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
                    
                    
                 # Write the steady state status. Chew.
                self.steady_state_status = not(self.usual_set_AWGBtn.isEnabled())
#                msg = 'steady_state_status' + '\t'
#                msg += str(self.steady_state_status) + '\n'
                f.write(msg)

                f.close()          

            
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
                    
                # Write the steady state status. Chew.
                self.steady_state_status = not(self.usual_set_AWGBtn.isEnabled())
#                msg = 'steady_state_status' + '\t'
#                msg += str(self.steady_state_status) + '\n'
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

                # Write the steady state status. Chew.
                self.steady_state_status = not(self.usual_set_AWGBtn.isEnabled())
#                msg = 'steady_state_status' + '\t'
#                msg += str(self.steady_state_status) + '\n'
                f.write(msg)

                f.close()                
                
    def get_freq(self,t,args):
        
        freq = self.module.freq_sweep(t,args)
        return freq
    
        
    def integrated_phase(self,t,args):
        '''
        Integrate the frequency and the correction for the lightshift
        to obtain the phase of our signal
        '''
        phase = quad(self.get_freq,0,t,args)
        return phase[0]
    
    def get_phase (self,args,time_list):
        phase = [0]
        summing_phase = 0
#        incr_phase = []
#        if self.U_Turn_checkBox.isChecked():
#            for i,t in enumerate(time_list):
#                incr_phase.append(quad(self.freq_lightshift_corrected,t,t+1/self.sampling_rate,args)[0])
#                summing_phase += incr_phase[i]
#                phase.append(summing_phase)
#            for i,t in enumerate(time_list[:-1]):
#                summing_phase += incr_phase[-(i+1)]
#                phase.append(summing_phase)
#        else:
#            for t in time_list[:-1]:
#                summing_phase += quad(self.freq_lightshift_corrected,t,t+1/self.sampling_rate,args)[0]
#                phase.append(summing_phase)
        for t in time_list[:-1]:
            summing_phase += quad(self.get_freq,t,t+1/self.sampling_rate,args)[0]
            phase.append(summing_phase)
                
                
        if 'offset_phase' in self.module.parameter_list:
            print("coucou")
            offset_phase = np.asarray([self.module.offset_phase(t,args)  for t in time_list])
            self.offset_phase = offset_phase
            # print(phase)
            # print(offset_phase)
            phase = np.asarray(phase)
            phase += offset_phase
#            for index,element in enumerate(phase):
#                element += offset_phase[index]
#            print(phase)
        else:
             self.offset_phase = np.zeros(len(phase))   
                
        return phase

    def create_singlet_waveform(self,args):
        '''creates a table with the voltage as a function of time'''
        '''and save the result in a file'''
        t_max = args['t_max'] # duration of the waveform
        print('Period of the waveform pattern: t_max = ', t_max, ' mus')
#        frequency_AWG = 1/t_max # frequency of the waveform
#        if self.tmax_checkBox.isChecked():
#            t_max = args['t_max']
        n_samples = int(max(192,np.round(t_max*self.sampling_rate/16)*16)) # ensure that the number of samples is >192 and a multiple of 16
        print("Number of samples in one pattern: ", n_samples)
        time_list = np.linspace(0,t_max,n_samples)
        
        P_normed = np.asarray([self.module.power_sweep(t,args)  for t in time_list])
        P_normed_eff =  np.asarray([self.module.power_sweep_eff(t,args)  for t in time_list])
        freq = np.asarray([self.get_freq(t,args)  for t in time_list])
#        freq_corrected = np.asarray([self.freq_lightshift_corrected(t,args)  for t in time_list])
        #phase = np.asarray([self.integrated_phase(t,args) for t in time_list])
        phase = self.get_phase(args,time_list)
        
        table_AWG_normed = np.asarray([P_normed[index] * (np.sin(2 * np.pi * phase[index])) for index in range(len(time_list))]) # normalized waveform (between -1 and 1)
#        max_value = np.max(table_AWG_normed)
#        min_value = np.min(table_AWG_normed)
#        amplitude_AWG = max_value - min_value
#        offset_AWG = (max_value + min_value) / 2
        
#        table_AWG = (self.MSB - self.LSB) * (table_AWG_normed - offset_AWG) / amplitude_AWG # homothety of the wanted voltage to match the range of readable values of the AWG
        table_AWG = (self.MSB - self.LSB) * table_AWG_normed / 2    # homothety of the wanted voltage to match the range of readable values of the AWG
        table_AWG = np.round(table_AWG)                             # converting to integers
#        print("Max = ", np.max(table_AWG))
#        print("Min = ", np.min(table_AWG))
#        print("MSB = ", self.MSB)
#        print("LSB = ", self.LSB)
        table_AWG = np.clip(table_AWG, self.LSB, self.MSB)          # making sure that the extreme values are MSB and LSB
        table_AWG = table_AWG.astype(np.uint16)                     # converting the waveform into a hexadecimal table (big-endian)
        
        # saving the waveform in a file
        file_waveform = DIR_WAVEFORM + '//' + str(self.waveform_name) + '.bin'
        f = open(file_waveform, "wb")
        for a in table_AWG:
            b = hex(a)    # change decimal integer a to hexadecimal integer b
            b = b[2:]    # removing the '0x' at the beginning of b
            len_b = len(b)
            if (0 == len_b):
                b = '0000'
            elif (1 == len_b):
                b = '000' + b
            elif (2 == len_b):
                b = '00' + b
            elif (3 == len_b):
                b = '0' + b
            b = b[2:4] + b[:2] # change big-endian to little-endian
            c = binascii.unhexlify(b)    # change hexadecimal integer b to ASCii encoded string c
            f.write(c)
        f.close()
        
#        return table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list
        return table_AWG, P_normed, P_normed_eff, phase, freq, time_list
#        return table_AWG, P_normed, P_normed_eff, phase, freq, time_list, frequency_AWG, amplitude_AWG, offset_AWG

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
        
    
    def reset_AWG(self):
        '''resets the default parameters of the AWG'''
        #Get the address for the AWG from The OpenChoice Instrument Manager
#        rm = visa.ResourceManager()
#        AWG_name = rm.list_resources()[0]
#        # close session with instrument
#        awg = rm.get_instrument(AWG_name)
#        rm = visa.ResourceManager()
#        AWG_name_1 = rm.list_resources()[-1]
        # close session with instrument
        
        rm = visa.ResourceManager()
        awg = rm.get_instrument(self.awg_name)
    
#        awg.timeout = 5000
    
        #reset instrument
        awg.write('*RST')                                       # resets the parameters to the default mode
        awg.write('*CLS')                                       # clears the data in memory
        awg.write('C2:OUTP ON')                                 # switches on channel 1 (if not done)

        # awg.write('*IDN?')
        # print(awg.read())
        awg.close()
    
#    def set_AMP_AWG(self,args):
#        '''sets the amplitude of the AWG to the asked value in args'''
#        amplitude_AWG = 2 * args['amplitude']
#        rm = visa.ResourceManager()
#        awg = rm.get_instrument(self.awg_name)
#        awg.timeout = 5000
#        awg.write('C2:BSWV AMP, ' + str(amplitude_AWG))          # updates the amplitude of channel 1 to the wanted value (in V)
#        awg.close()
        
    def usual_setting_AWG(self):
        '''
        Set the AWG to the usual setting (steady state parameters)
        '''
       
        rm = visa.ResourceManager()
        awg = rm.get_instrument(self.awg_name)
        
        self.steady_state_amp = float(self.steady_state_amp_LE.text())
        self.steady_state_freq = int(self.steady_state_frequency_LE.text())

        awg.timeout = 5000
        
        awg.write('C2:OUTP ON')                                         # switches on channel 1 (if not done)
        awg.write('C2:BSWV OFST, 0')                                    # updates the offset of channel 1 to 0 V
        awg.write('C2:BSWV PHSE, 0')                                    # updates the phase of channel 1 to 0 degrees
        awg.write('C2:BSWV WVTP, SINE')                                 # puts the wavetype to a sine
        awg.write('C2:BSWV AMP, ' +str(self.steady_state_amp))          # updates the amplitude of channel 1 to the wanted value (in V)
        awg.write('C2:BSWV FRQ, '+str(self.steady_state_freq)+'e6')     # updates the frequency of channel 1 to the wanted value (in Hz)
       
        awg.close()

        # steady state status
        self.usual_set_AWGBtn.setEnabled(True)
        self.steady_state_status = True
    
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
        awg = rm.get_instrument(self.awg_name)

#        awg.timeout = 5000
        
        t_max = self.args['t_max'] # global duration of the waveform
        frequency_AWG = 1e6 / t_max # global frequency of the waveform (in Hz)
#        print('frequency_AWG = ', frequency_AWG * 1e-6, ' MHz')
        
        amplitude_AWG = 2 * self.args['amplitude'] # global peak to peak amplitude of the waveform (in V)
#        print('amplitude_AWG = ', amplitude_AWG, ' V')
        
        file_waveform = DIR_WAVEFORM + '//' + str(self.waveform_name) + '.bin' # file containing the waveform to be sent
        f = open(file_waveform, "rb")
        data = f.read().decode("latin1")
        self.data = data
    #    print('write class:', type(data))
    #    print('data:',data)
    #    print('write bytes:',len(data))
        
        awg.write('C2:BursTWaVe STATE,ON') # puts the AWG in 'Burst' mode
        awg.write('C2:BursTWaVe TRSR,EXT') # puts the trigger in external mode (trig by a TTL signal on the 'AUX IN/OUT' port)

        awg.write_termination = ''
#        awg.write("C2:WVDT WVNM,wave1,FREQ,%s,AMPL,%s,OFST,0.0,PHASE,0.0,WAVEDATA,%s" %(frequency_AWG, amplitude_AWG, data),encoding='latin1')    #"X" series (SDG1000X/SDG2000X/SDG6000X/X-E)
#        awg.write("C2:ARWV NAME,wave1")
        awg.write("C2:WVDT WVNM,"+self.waveform_name+",FREQ,%s,AMPL,%s,OFST,0.0,PHASE,0.0,WAVEDATA,%s" %(frequency_AWG, amplitude_AWG, data),encoding='latin1')    #"X" series (SDG1000X/SDG2000X/SDG6000X/X-E)
        awg.write("C2:ARWV NAME,"+self.waveform_name)
        f.close()
        return data
    
    def change_waveform(self,args):
#        table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list = self.create_waveform(args)
        table_AWG, P_normed, P_normed_eff, phase, freq, time_list = self.create_singlet_waveform(args)
        
#        self.plot_waveform(table_AWG, P_normed, freq, freq_corrected, phase, time_list,args)
        self.plot_waveform(table_AWG, P_normed, freq, phase, time_list, args)
#        self.send_tabor_waveform(table_AWG)
        self.send_singlet_waveform()
#        return table_AWG, P_normed, P_normed_eff, freq, freq_corrected, time_list
        
        # Steady state control
        self.usual_set_AWGBtn.setEnabled(True)
        self.steady_state_status = not(self.usual_set_AWGBtn.isEnabled())             
        
        return table_AWG, P_normed, P_normed_eff, freq, time_list
        #change_waveform(t_max,f0,f_init,df,light_shift,P0,sigma)
    
    def get_parameters(self):
        for index, param in enumerate(self.module.parameter_list) : 
            self.args[param] = float(self.param_textBox_list[index].text())
    
    def updateAWG(self):
        '''loads the AWG with a waveform with the parameters specified in the GUI'''
        
        print("---------------- UPDATING THE WAVEFORM FOR SP PULSE ----------------")
        print("Name of the waveform: ", self.waveform_name)
        self.get_parameters()
#        os.chdir(DIR_WAVEFORM)
#        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.time_list =  self.change_waveform(self.args)
#        os.chdir(USUAL_DIR)
#        self.set_AMP_AWG(self.args)
        print("--------------------------------------------------------------------")
        print("")
        self.is_ready = True
    
    def updateAmplitudeAWG(self):
        '''
        to update only the amplitude of the AWG to the value changed in the grand-parent class (self.parentGui.parentGui.coeff_feedback_amplitude_singleaddressing_PhotoDiode)
        '''
        
        self.is_ready = False
        
#        if self.parentGui.parentGui.bool_feedback_amplitude_singleaddressing_PhotoDiode:
        self.coeff_feedback_amplitude_singleaddressing_AWG_recalculated = self.parentGui.parentGui.coeff_feedback_amplitude_singleaddressing_PhotoDiode
        amplitude_AWG = 2 * min(self.args['amplitude'] * self.coeff_feedback_amplitude_singleaddressing_AWG_recalculated ,0.35) # Security not to burn the RF ampli
        
        # update the new amplitude in the GUI
        self.args['amplitude'] = amplitude_AWG / 2
        self.param_textBox_list[2].setText("%.3f" %(self.args['amplitude']))
        print("Updating amplitude of addressing AWG to %.3f V" %(self.args['amplitude']))
                
        # send the new waveform to the AWG
        rm = visa.ResourceManager()
        awg = rm.get_instrument(self.awg_name)
        awg.write("C2:WVDT AMPL,%s,WAVEDATA,%s"%(amplitude_AWG, self.data),encoding='latin1')
        awg.close()
        
        self.parentGui.parentGui.bool_feedback_amplitude_singleaddressing_PhotoDiode = False
        
        self.is_ready = True


    def updateAWG_superloop(self,new_value):
        'Update the AWG with the new parameter in a superloop'
        modo = self.combo_parameter_SL.currentText()
        self.args[modo] = new_value
#        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.time_list =  self.change_waveform(self.args)
        self.set_AMP_AWG(self.args)
        
    def launch_lock_thread(self):

        # update the steaady state status
        self.usual_set_AWGBtn.setEnabled(True)
        self.steady_state_status = not(self.usual_set_AWGBtn.isEnabled())        
        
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