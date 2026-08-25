# -*- coding: utf-8 -*-
"""
Created on Wed Jan 10 13:43:59 2024

@author: OMEDOQ
"""

#System
import sys
import socket
import time
import numpy as np
#import lmfit
from scipy.optimize import curve_fit, minimize
import os
from matplotlib import cm
import pandas as pd
import glob
from datetime import datetime
import importlib
from importlib import util
import yaml
import pyvisa
import binascii
import json
import pyvisa as visa
import ftplib
import barbutils




#GUI
#from PyQt4 import QtCore, QtWidgets, QtWidgets
from PyQt5 import QtCore, QtWidgets, QtGui
from PyQt5.QtWidgets import QMainWindow, QApplication
# from PyQt5.Qt import Qt
# import pyqtgraph as pg
# from pyqtgraph.Qt import QtCore, QtWidgets, QtWidgets
# from pyqtgraph.Qt.QtWidgets import QMainWindow,QApplication
# import pyqtgraph.dockarea as dockarea
# import matplotlib.pyplot as plt
# import matplotlib as mpl
# from PyQt5.QtCore import QTimer


import matplotlib.pyplot as plt
import matplotlib.lines as li
from matplotlib.figure import Figure
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qt5 import NavigationToolbar2QT as NavigationToolbar

# WAVEFORM_FOLDER = "C:/Users/CHADOQ/Dropbox/CHADOQ/CondeTrol/2020/AWG_params/waveforms"
WAVEFORM_FOLDER = "D:/CondeTrol/2020/AWG_params/waveforms"


USUAL_DIR = os.getcwd()
DIR_SAVED_WAVEFORM = USUAL_DIR+'//waveforms//waveform_dir//VSG_saved_waveforms'
DUMMY_FILE = USUAL_DIR + '//params//Dummy//dummy.txt'

class AWGPanel(QtWidgets.QWidget):
    '''
    This class represents the graphical user interface (GUI) for the "Loops" tab.
    '''
    
    def __init__(self,parent, name, AWG_params_path, is_VSG = False, visa_address = None, index_channel = None, brand = "siglent"):
        '''
        Initialize the TabLoops object.

        Args:
            parent: The parent widget.
        '''
        QMainWindow.__init__(self)
        self.parent = parent
        self.name = name
        self.is_VSG = is_VSG
        self.AWG_params_path = AWG_params_path
        self.visa_address = visa_address
        self.index_channel = index_channel
        self.brand = brand

        self.volatile_memory = dict()  # variable used to copy paste pulses
        self.copy_flag = False  # flag to know if the copy button has been pressed
        
        self.initUI()
        self.creation_interface()
        
        self.update_lock_dummy_combobox()

    def initUI(self):
        
        # For Siglent AWGs
        self.AWG_dict = dict()
        self.AWG_dict_memory = dict()
        self.nb_encoding_bits = 16 # number of bits for the encoding
        self.LSB = -2**(self.nb_encoding_bits-1) # Least Significant Bit
        self.MSB = 2**(self.nb_encoding_bits-1)-1 # Most Significant Bit
        
        self.is_ready = False
#        self.is_in_steady_state = False
#        self.is_steady_state_locked = False
#        self.ste = False
        
        self.mode = "steady_state"
        
        
        self.lock_thread = LockThread(self)
        # self.connect(self.lock_thread,QtCore.SIGNAL("finished()"),self.done)
        self.lock_thread.finished.connect(self.done)
        self.lock_thread.new_value_signal.connect(self.new_value_loop)
        self.perform_lock = False
        

    def creation_interface(self):
        self.layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.layout)
        
        plt.rcParams.update({'font.size': 10})
        
        self.figure_layout = QtWidgets.QHBoxLayout()
        self.layout.addLayout(self.figure_layout, 2)
        # =============================================================================
        # Figure        
        # =============================================================================
        self.fig, self.ax = plt.subplots()#layout='constrained'
        self.canvas = FigureCanvas(self.fig)
        self.ax.set_ylabel('Voltage (V)')
        self.ax.grid(True)
        
        if self.is_VSG:
            self.ax.set_xlabel('Time (ns)')
            self.line_I, = self.ax.plot([], [], "-b", label="I")
            self.line_Q, = self.ax.plot([], [], "-g", label="Q")
            self.line_sumIQ, = self.ax.plot([], [], "--",color = "black", label=r'$\sqrt{I^2 + Q^2}$')
            self.ax.legend(loc = 'upper left')
            
        else:
            self.ax.set_xlabel('Time (µs)')
            self.line, = self.ax.plot([], [], "-r")
        
        self.figure_layout.addWidget(self.canvas,2)
        
        self.general_table = GeneralParamsTable(self)
        
        self.general_table_layout = QtWidgets.QVBoxLayout()
        self.figure_layout.addLayout(self.general_table_layout,1)
        
#        Lock from dummy 
        self.lock_dummy_layout = QtWidgets.QGridLayout()
        self.general_table_layout.addLayout(self.lock_dummy_layout)        
        
        self.lock_dummy_label = QtWidgets.QLabel("Loop")
        self.lock_dummy_combobox = QtWidgets.QComboBox()
        self.lock_dummy_do_btn = QtWidgets.QPushButton("Lock from dummy")
        self.lock_dummy_stop_btn = QtWidgets.QPushButton("Stop")
        
        self.lock_dummy_layout.addWidget(self.lock_dummy_label, 0,0)
        self.lock_dummy_layout.addWidget(self.lock_dummy_combobox, 0,1)
        self.lock_dummy_layout.addWidget(self.lock_dummy_do_btn, 1,0)
        self.lock_dummy_layout.addWidget(self.lock_dummy_stop_btn, 1,1)
        self.lock_dummy_stop_btn.setEnabled(False)
        
        self.lock_dummy_do_btn.clicked.connect(self.lock_dummy_do_btn_clicked)
        self.lock_dummy_stop_btn.clicked.connect(self.lock_dummy_stop_btn_clicked)
                
        
        
        
        
        
        if not self.is_VSG:
#            self.steadyState_Btn = QtWidgets.QPushButton("Steady State")
#            self.steadyState_Btn.setMaximumWidth(200)
#            self.steadyState_Btn.setStyleSheet("background-color: lightgrey;")  # Set lightgrey background
#            self.steadyState_Btn.clicked.connect(self.steadyStateTrigger)
#            self.steadyState_Btn_layout = QtWidgets.QHBoxLayout()
#            self.steadyState_Btn_layout.addWidget(self.steadyState_Btn)
#            self.steadyState_Btn_layout.setAlignment(QtCore.Qt.AlignCenter)
#            
#            
#            
#            self.steadyState_Box = QtWidgets.QCheckBox("Lock Steady State")
#            self.steadyState_Box.setMaximumWidth(200)
#            self.steadyState_Btn_layout.addWidget(self.steadyState_Box)
#            self.steadyState_Box.clicked.connect(self.steadyStateLock)
            
            self.AWG_dict_modes = {0:'steady_state', 1:'sweep', 2:'pulse'}
            self.AWG_mode_label = QtWidgets.QLabel("Mode")
            self.AWG_mode_combobox = QtWidgets.QComboBox()
            for index, (key, value) in enumerate(self.AWG_dict_modes.items()):
                 self.AWG_mode_combobox.addItem(value)
            self.AWG_mode_combobox.currentIndexChanged.connect(self.AWG_mode_comboBox_change)
            
            
            self.AWG_mode_combobox_Layout = QtWidgets.QGridLayout()
            self.general_table_layout.addLayout(self.AWG_mode_combobox_Layout)

            self.AWG_mode_combobox_Layout.addWidget(self.AWG_mode_label, 0,0)
            self.AWG_mode_combobox_Layout.addWidget(self.AWG_mode_combobox, 0,1)


        
        self.general_table_layout.addWidget(self.general_table)
        # self.figure_layout.addWidget(self.general_table,1)
        
#       update the waveform
        self.lock_dummy_layout = QtWidgets.QGridLayout()
        self.general_table_layout.addLayout(self.lock_dummy_layout)        
        
        self.lock_dummy_label = QtWidgets.QLabel("Loop")
        self.lock_dummy_combobox = QtWidgets.QComboBox()
        self.lock_dummy_do_btn = QtWidgets.QPushButton("Lock from dummy")
        self.lock_dummy_stop_btn = QtWidgets.QPushButton("Stop")
        
        self.lock_dummy_layout.addWidget(self.lock_dummy_label, 0,0)
        self.lock_dummy_layout.addWidget(self.lock_dummy_combobox, 0,1)
        self.lock_dummy_layout.addWidget(self.lock_dummy_do_btn, 1,0)
        self.lock_dummy_layout.addWidget(self.lock_dummy_stop_btn, 1,1)
        self.lock_dummy_stop_btn.setEnabled(False)
        
        self.lock_dummy_do_btn.clicked.connect(self.lock_dummy_do_btn_clicked)
        self.lock_dummy_stop_btn.clicked.connect(self.lock_dummy_stop_btn_clicked)
        
        
        # =============================================================================
        # Arrow and tables        
        # =============================================================================
        if self.is_VSG:
            self.arrow_widget = ArrowWidget(self,10000)
        else:
            self.arrow_widget = ArrowWidget(self,10)
        self.layout.addWidget(self.arrow_widget,3)
        
        
        self.update_plot()
        
    def get_args(self):
        params = self.arrow_widget.get_params()
        params["General"] = self.general_table.get_params()
        return params
    
    def load_tabAWG(self, params):
        self.clean_sequence()
        self.general_table.load_params(params["General"])
        self.arrow_widget.load_params(params)
        self.update_plot()

        
    def clean_sequence(self):
        for i in range(len(self.arrow_widget.table_list)):
            self.remove_pulse(0)
        self.arrow_widget.paintEvent(None)
    
    def lock_dummy_do_btn_clicked(self):
        self.lock_thread.start()
        self.lock_dummy_do_btn.setEnabled(False)
        self.lock_dummy_stop_btn.setEnabled(True)
        self.lock_dummy_combobox.setEnabled(False)
        self.perform_lock = True
    
    def lock_dummy_stop_btn_clicked(self):
        self.perform_lock= False     
        
    def done(self):
        self.lock_dummy_do_btn.setEnabled(True)
        self.lock_dummy_stop_btn.setEnabled(False)
        self.lock_dummy_combobox.setEnabled(True)
        self.lock_thread.terminate()
    
    def new_value_loop(self, value_str):
        args = self.get_args()
        param_scanned = self.lock_dummy_combobox.currentText()
        set_nested_value(args, param_scanned, float(value_str))
        self.load_tabAWG(args)    
        self.parent.parent.parent.processEvents()#
        self.writeAWG()
        
    def update_lock_dummy_combobox(self):
        args = self.get_args()
        param_list = get_all_paths(args)
        # param_list = clear_param_list(param_list)
        
        self.lock_dummy_combobox.clear()
        self.lock_dummy_combobox.addItems(param_list) # should remove no looping parameters

        
    def AWG_mode_comboBox_change(self, index):
        new_mode = self.AWG_dict_modes[index]
        self.mode = new_mode
        self.change_mode_AWG(new_mode)

    def change_mode_AWG(self, new_mode):
        if new_mode == 'steady_state':
            self.steadyStateTrigger()
        elif new_mode == 'sweep':
            self.sweepTrigger()
        elif new_mode == 'pulse':
            print(self.name)
            self.configure_AWG()


    # When combox is changed or when OK stop restart
    def steadyStateTrigger(self):
        
        general_params = self.general_table.get_params()
        steadyAmplitude = general_params["Steady Amplitude (Vpp)"]
        steadyFrequency = general_params["Steady Frequency (MHz)"]
        
        self.write_steady_state(steadyAmplitude, steadyFrequency)

    def write_steady_state(self, steadyAmplitude, steadyFrequency):
        if self.brand == "keysight":
            self.write_steady_state_keysight(steadyAmplitude, steadyFrequency)
        elif self.brand == "siglent":
            self.write_steady_state_siglent(steadyAmplitude, steadyFrequency)
        else:
            print("!! No function defined for this AWG brand !!")
            

    def write_steady_state_siglent(self, steadyAmplitude, steadyFrequency):
        try:
            # PUT AWG in steady state
            rm = pyvisa.ResourceManager()
            visa_address = self.visa_address
            index_channel = str(self.index_channel)  # put same name in local_network and expParams
            
            awg = rm.open_resource(visa_address)
            awg.read_termination = "\n"
            awg.write_termination = "\n"
            
            awg.timeout = 5000
            
            awg.write('C'+index_channel+':OUTP ON')                                         # switches on channel 1 (if not done)
            awg.write('C'+index_channel+':BSWV OFST, 0')                                    # updates the offset of channel 1 to 0 V
            awg.write('C'+index_channel+':BSWV PHSE, 0')                                    # updates the phase of channel 1 to 0 degrees
            awg.write('C'+index_channel+':BSWV WVTP, SINE')                                 # puts the wavetype to a sine
            awg.write('C'+index_channel+':BSWV AMP, ' +str(steadyAmplitude))          # updates the amplitude of channel 1 to the wanted value (in V)
            awg.write('C'+index_channel+':BSWV FRQ, '+str(steadyFrequency)+'e6')     # updates the frequency of channel 1 to the wanted value (in Hz)
            awg.close()        
        except:
            pass
    def write_steady_state_keysight(self, steadyAmplitude, steadyFrequency):
        try:
            # PUT AWG in steady state
            rm = pyvisa.ResourceManager()
            visa_address = self.visa_address
            index_channel = str(self.index_channel)  # put same name in local_network and expParams
            
            awg = rm.open_resource(visa_address)
            awg.read_termination = "\n"
            awg.write_termination = "\n"
            
            awg.timeout = 5000
            awg.write('output%s OFF'%index_channel)
            #Clear the volatile memory in case the waveform already exist
            awg.write('source%s:data:volatile:clear'%index_channel)
            awg.write(':SOURce:SWEep:STATe OFF')
            if steadyAmplitude > 0:
                awg.write('source%s:voltage:high %e'%(index_channel, steadyAmplitude))
                awg.write('source%s:voltage:low %e'%(index_channel, -steadyAmplitude))

            awg.write(':SOURce'+index_channel+':FUNCtion SIN')
            awg.write(':SOURce'+index_channel+':FREQuency '+str(steadyFrequency*1e6))
            awg.write(':SOURce'+index_channel+':VOLTage:LEVel:IMMediate:AMPLitude ' + str(steadyAmplitude))
            awg.write(':SOURce'+index_channel+':VOLTage:LEVel:IMMediate:OFFSet 0')
            awg.write(':SOURce'+index_channel+':PHASe 0')
            awg.write(':OUTPut'+index_channel+':STATe ON')
            
            awg.close()        
        except:
            pass
        
    # When steady state button is pushed
    def sweepTrigger(self):
        
        general_params = self.general_table.get_params()
        amplitude = general_params["Steady Amplitude (Vpp)"]
        start_freq = general_params["Start Frequency (MHz)"]
        stop_freq = general_params["Stop Frequency (MHz)"]
        sweep_time = general_params["Sweep time (µs)"]
        
        self.write_sweep(amplitude, start_freq, stop_freq, sweep_time)
        
    def write_sweep(self, amplitude, start_freq, stop_freq, sweep_time):
        if self.brand == "keysight":
            self.write_sweep_keysight(amplitude, start_freq, stop_freq, sweep_time)
        elif self.brand == "siglent":
            self.write_sweep_siglent(amplitude, start_freq, stop_freq, sweep_time)
        else:
            print("!! No function defined for this AWG brand !!")

        
    def write_sweep_siglent(self, amplitude, start_freq, stop_freq, sweep_time):
        try:
            # PUT AWG in steady state
            rm = pyvisa.ResourceManager()
            visa_address = self.visa_address
            index_channel = str(self.index_channel)  # put same name in local_network and expParams
            
            awg = rm.open_resource(visa_address)
            awg.read_termination = "\n"
            awg.write_termination = "\n"
            
            awg.timeout = 5000
            
            awg.write('C'+index_channel+':OUTP ON')                                         # switches on channel 1 (if not done)
            awg.write('C'+index_channel+':BSWV OFST, 0')                                    # updates the offset of channel 1 to 0 V
            awg.write('C'+index_channel+':BSWV PHSE, 0')                                    # updates the phase of channel 1 to 0 degrees
            awg.write('C'+index_channel+':BSWV AMP, ' +str(amplitude))          # updates the amplitude of channel 1 to the wanted value (in V)
            awg.write('C'+index_channel+':SWWV TRST, EXT')
            awg.write('C'+index_channel+':SWWV EDGE, RISE')
            awg.write('C'+index_channel+':SWWV WVTP, SINE')
            awg.write('C'+index_channel+':SWWV STATE,ON')  
            awg.write('C'+index_channel+':SWWV TIME,'+str(sweep_time)+'e-6')  
            awg.write('C'+index_channel+':SWWV START,' +str(start_freq)+'e6')  
            awg.write('C'+index_channel+':SWWV STOP,' +str(stop_freq)+'e6')  
            awg.write('C'+index_channel+':SWWV SWMD, SWMD')  
            awg.write('C'+index_channel+':SWWV DIR, UP')
            awg.close()        
        except:
            pass
    
    def write_sweep_keysight(self, amplitude, start_freq, stop_freq, sweep_time):
        try:
            # PUT AWG in sweep mode
            rm = pyvisa.ResourceManager()
            visa_address = self.visa_address
            index_channel = str(self.index_channel)  # put same name in local_network and expParams
            
            awg = rm.open_resource(visa_address)
            awg.read_termination = "\n"
            awg.write_termination = "\n"
            awg.write('output%s OFF'%index_channel)
            awg.write('source%s:data:volatile:clear'%index_channel)
            awg.write(':SOURce:SWEep:STATe OFF')
            if amplitude > 0:
                awg.write('source%s:voltage:high %e'%(index_channel, amplitude))
                awg.write('source%s:voltage:low %e'%(index_channel, -amplitude))

            #Clear the volatile memory in case the waveform already exist
            
            awg.timeout = 5000
            
            awg.write(':SOURce'+index_channel+':FUNCtion SIN')
            # Switches on the specified channel
            awg.write('OUTPut' + index_channel + ' ON')
            # Updates the offset of the specified channel to 0 V
            awg.write('SOURce' + index_channel + ':VOLT:OFFS 0')
            # Updates the phase of the specified channel to 0 degrees
            awg.write('SOURce' + index_channel + ':PHAS 0')
            # Updates the amplitude of the specified channel to the wanted value (in V)
            awg.write('SOURce' + index_channel + ':VOLT:LEV:IMM:AMPL ' + str(amplitude))
            # Configures the sweep mode
            awg.write('SOURce' + index_channel + ':SWEep:STATe ON')
            awg.write('SOURce' + index_channel + ':SWEep:TIME ' + str(sweep_time) + 'E-6')
            awg.write(':SOURce' + index_channel + ':FREQuency:STARt ' + str(start_freq) + 'e6')  # 1 MHz
            awg.write(':SOURce' + index_channel + ':FREQuency:STOP ' + str(stop_freq) + 'e6')     
            awg.write('output%s ON'%index_channel)       
            awg.close()        
        except:
            pass


    def writeAWG(self):
        self.AWG_dict = self.get_args()   
        
#        self.is_steady_state_locked = self.AWG_dict["is_steady_state_locked"]        
        self.get_task_changes_AWG()   
        self.create_memory_tables_AWG()
        
        self.is_ready = True
        print(self.name, 'is ready')
        
        
    def get_task_changes_AWG(self):
        try:
            AWG_dict_changes_flag = (self.AWG_dict != self.AWG_dict_memory)
        except:
            AWG_dict_changes_flag = True
        
        if AWG_dict_changes_flag:
            if self.is_VSG:
                self.configure_VSG()
            else:
                index = self.AWG_mode_combobox.currentIndex()
                self.change_mode_AWG(self.AWG_dict_modes[index])
    
        
    def create_memory_tables_AWG(self):
        self.AWG_dict_memory = self.AWG_dict.copy() 
    
    def configure_AWG(self):
        if self.brand == "keysight":
            self.configure_AWG_keysight()
        elif self.brand == "siglent":
            self.configure_AWG_siglent()
        else:
            print("!! No function defined for this AWG brand !!")

        
    def configure_AWG_siglent(self):
        rm = pyvisa.ResourceManager()
        visa_address = self.visa_address
        channel = str(self.index_channel)  # put same name in local_network and expParams
        
        awg = rm.open_resource(visa_address)
        awg.read_termination = "\n"
        awg.write_termination = "\n"
        
        # Load the AWG_params class
        spec = util.spec_from_file_location("AWG_Pulse_parameters", self.AWG_params_path)
        loader_ = util.module_from_spec(spec)
        spec.loader.exec_module(loader_)
        
        AWG_params = loader_.AWG_Pulse_parameters()
        
        
        # Load waveform parameters
        Nb_pulses = self.AWG_dict.get("Nb_pulses", 0)
        time_intervals = self.AWG_dict.get("time_intervals", 1)
        t_end = np.sum(time_intervals)
        
        General = self.AWG_dict.get("General", {"Stop Frequency (MHz)": 150.0, "Sample rate (MHz)": 2400.0, "Steady Amplitude (Vpp)": 1.0, "AOM V max (V)": 0.4, "Steady Frequency (MHz)": 100.0, "Sweep time (\u00b5s)": 0, "Start Frequency (MHz)": 100.0 })
#        general_params = [General[key] for key in General]
        general_params = [General[key] for key in AWG_params.general_params]
        
        
        # Calculate waveform
        time_ = AWG_params.generate_time(t_end, general_params)
        AWG_waveform = time_*0
        if Nb_pulses > 0:
            
            current_time = 0
            accum_phase = 0
            for i in range(Nb_pulses):
                current_time += time_intervals[i]
                pulse_shape = self.AWG_dict["Pulse "+str(i)]["Pulse_shape"]
#                params = [self.AWG_dict["Pulse "+str(i)][key] for key in self.AWG_dict["Pulse "+str(i)] if key!="Pulse_shape"]
                params = [self.AWG_dict["Pulse "+str(i)][key] for key in AWG_params.params[pulse_shape]]
                pulse_duration = time_intervals[i+1]
                voltage_local, accum_phase = AWG_params.generate_waveform(time_, current_time, pulse_shape, params, general_params, accum_phase, pulse_duration)
                AWG_waveform += voltage_local
        
        
        min_waveform = np.min(AWG_waveform)
        max_waveform = np.max(AWG_waveform)
        amplitude_AWG = max_waveform-min_waveform
        offset_AWG = (max_waveform+min_waveform)/2
        frequency_AWG = 1e6 / t_end #Hz
        phase_AWG = 0.0 #degree Useless DO NOT CHANGE
        
        if amplitude_AWG == 0:
            AWG_table = AWG_waveform*0
        else:
            AWG_table = (AWG_waveform*(self.MSB-self.LSB) + max_waveform*self.LSB - min_waveform*self.MSB)/(max_waveform-min_waveform) 
        AWG_table = np.round(AWG_table) # converting to integers
        AWG_table = np.clip(AWG_table, self.LSB, self.MSB) # making sure that the extreme values are MSB and LSB
        AWG_table_hex = AWG_table.astype(np.uint16) # converting the waveform into a hexadecimal table (big-endian)
        # /!!!\ the Siglent AWG requires an UNSIGNED hexadecimal table !!!
        
        
        # saving the waveform in a file
        waveform_binfile = os.path.join(WAVEFORM_FOLDER, self.name + '.bin')
        f = open(waveform_binfile, "wb")
        for a in AWG_table_hex:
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
        
        
        f = open(waveform_binfile, "rb")
        data = f.read().decode("latin1")
        
        awg.write('C'+channel+':BursTWaVe STATE,ON') # puts the AWG in 'Burst' mode
        awg.write('C'+channel+':BursTWaVe TRSR,EXT') # puts the trigger in external mode (trig by a TTL signal on the 'AUX IN/OUT' port)

        awg.write_termination = ''
        awg.write("C"+channel+":WVDT WVNM,"+self.name+",FREQ,%s,AMPL,%s,OFST,%s,PHASE,%s,WAVEDATA,%s" %(frequency_AWG, amplitude_AWG, offset_AWG, phase_AWG, data),encoding='latin1')
        awg.write("C"+channel+":ARWV NAME,"+self.name)
        f.close()
        awg.close()

    def configure_AWG_keysight(self):
        rm = pyvisa.ResourceManager()
        visa_address = self.visa_address
        channel = str(self.index_channel)  # put same name in local_network and expParams
        
        awg = rm.open_resource(visa_address)
        awg.read_termination = "\n"
        awg.write_termination = "\n"
        awg.write('output%s OFF'%channel)
        awg.write(':SOURce:SWEep:STATe OFF')
        #Clear the volatile memory in case the waveform already exist
        awg.write('source%s:data:volatile:clear'%channel)
        
        # Load the AWG_params class
        spec = util.spec_from_file_location("AWG_Pulse_parameters", self.AWG_params_path)
        loader_ = util.module_from_spec(spec)
        spec.loader.exec_module(loader_)
        
        AWG_params = loader_.AWG_Pulse_parameters()
        
        
        # Load waveform parameters
        Nb_pulses = self.AWG_dict.get("Nb_pulses", 0)
        time_intervals = self.AWG_dict.get("time_intervals", 1)
        t_end = np.sum(time_intervals)
        
        General = self.AWG_dict.get("General", {"Stop Frequency (MHz)": 150.0, "Sample rate (MHz)": 2400.0, "Steady Amplitude (Vpp)": 1.0, "AOM V max (V)": 0.4, "Steady Frequency (MHz)": 100.0, "Sweep time (\u00b5s)": 0, "Start Frequency (MHz)": 100.0 })
#        general_params = [General[key] for key in General]
        general_params = [General[key] for key in AWG_params.general_params]
        sampling_rate = General['Sample rate (MHz)'] * 1e6
        
        
        # Calculate waveform
        time_ = AWG_params.generate_time(t_end, general_params)
        AWG_waveform = time_*0
        if Nb_pulses > 0:
            
            current_time = 0
            accum_phase = 0
            for i in range(Nb_pulses):
                current_time += time_intervals[i]
                pulse_shape = self.AWG_dict["Pulse "+str(i)]["Pulse_shape"]
#                params = [self.AWG_dict["Pulse "+str(i)][key] for key in self.AWG_dict["Pulse "+str(i)] if key!="Pulse_shape"]
                params = [self.AWG_dict["Pulse "+str(i)][key] for key in AWG_params.params[pulse_shape]]
                pulse_duration = time_intervals[i+1]
                voltage_local, accum_phase = AWG_params.generate_waveform(time_, current_time, pulse_shape, params, general_params, accum_phase, pulse_duration)
                AWG_waveform += voltage_local
        
        min_waveform = np.min(AWG_waveform)
        max_waveform = np.max(AWG_waveform)

        seq_name = 'keysight_wvf'
        # seq = '"' + seq_name + '_sequence",'
        seq = '"%s_sequence",'%seq_name

        memory_file = './AWG_params/keysight_wfm/'
        wfm_list = [(self.name, AWG_waveform)]

        for k, wfm in enumerate(wfm_list):
            wfm_name, arb_wfm = wfm

            try:
                arb_memory = np.load(memory_file + wfm_name + '.npy')
            except:
                print('no existing arb...')
                arb_memory = np.array([0])
            
            same_arb = False 
            if arb_memory.shape == arb_wfm.shape:
                same_arb = np.all(arb_memory == arb_wfm)
            # print(k, same_arb)
            if not(same_arb):

                barb = barbutils.generate_barb(arb_wfm,sampling_rate,max_waveform)

                #Make the binary block into a IEEE block -> preceded with a header indicated the size of the binary block
                header = '%d'%len(barb) #size of the binary block
                header = '#%d%s'%(len(header),header) #the header starts with an integer indicating the size of the header...
                barbh = header.encode('ascii') + barb    
                
                # specifies file name for downloading data from the computer to instrument's Mass Memory
                awg.write(r"mmemory:download:fname 'INT:\%s.barb'"%wfm_name)
                
                #Downloads data from the host computer to a file in the instrument's Mass Memory
                awg.write_raw('mmemory:download:data '.encode('ascii')+barbh)
                # inst.write_binary_values('mmemory:download:data ', arb_wfm)

                # put arb in memory to save time
                np.save(memory_file + wfm_name + '.npy',arb_wfm)


            #loads arbitrary waveform from file into the volatile memory
            awg.write(r"mmemory:load:data%s 'INT:\%s.barb'"%(channel,wfm_name))

            seq += r'"INT:\%s.barb",0,onceWaitTrig,lowAtStart,10,'%wfm_name
            # seq += f'"INT:{wfm_name}.barb",0,repeatTilTrig,lowAtStart,10,'

        # seq = seq.encode('ascii')  # if we eant to send the seq in binary
        header = '%d'%len(seq)#size of the binary block
        header = '#%d%s'%(len(header),header)#the header starts with an integer indicating the size of the header...
        # header = header.encode('ascii')  # if we eant to send the seq in binary
        seqh = header + seq    

        # awg.write_raw('source%s:data:sequence '%channel.encode('ascii')+seqh)  # if we eant to send the seq in binary
        awg.write('source%s:data:sequence '%channel + seqh)

        # =============================================================================
        # Set the sequence to run
        # =============================================================================
        awg.write('trigger%s:source external'%channel)
        
        #AM waveform on source 1
        awg.write('source%s:function:arbitrary "%s_sequence"'%(channel, seq_name))
        awg.write('source%s:func arb'%channel)
        awg.write('source%s:function:arbitrary:srate %e'%(channel, sampling_rate))

        #adjust the output amplitude to the input impedance of the modulation port
    
        awg.write('source%s:voltage:high %e'%(channel, max_waveform))
        awg.write('source%s:voltage:low %e'%(channel, min_waveform))
        # print(f'max data {max_data:e}')
        # print(f'min data {min_data:e}')
            
        awg.write('output%s ON'%channel)
        time.sleep(0.2)
        awg.close()   



    def configure_VSG(self):
        
        # Load the AWG_params class
        spec = util.spec_from_file_location("AWG_Pulse_parameters", self.AWG_params_path)
        loader_ = util.module_from_spec(spec)
        spec.loader.exec_module(loader_)
        
        AWG_params = loader_.AWG_Pulse_parameters()
        
        self.create_VSG_waveform_file(AWG_params)
        
        self.send_VSG_waveforn(AWG_params)
        
    def save_VSG_waveform(self, I, Q, ts):
        np.save(DIR_SAVED_WAVEFORM+'//timeGenerator.npy',ts)
        np.save(DIR_SAVED_WAVEFORM+'//Q.npy',Q)
        np.save(DIR_SAVED_WAVEFORM+'//I.npy',I)
#        np.save(DIR_SAVED_WAVEFORM+'//WaveGenerator.npy',S)
        
    def create_VSG_waveform_file(self, AWG_params): 
        
        # Load waveform parameters
        Nb_pulses = self.AWG_dict["Nb_pulses"]
        time_intervals = self.AWG_dict["time_intervals"]
        t_end = np.sum(time_intervals)
        
        General = self.AWG_dict["General"]
#        general_params = [General[key] for key in General]
        general_params = [General[key] for key in AWG_params.general_params]
        
        
        # Calculate waveform
        time_ = AWG_params.generate_time(t_end, general_params)
        I = np.zeros(len(time_))
        Q = np.zeros(len(time_))
        if Nb_pulses > 0:
            
            current_time = 0
            accum_phase = 0
            for i in range(Nb_pulses):
                current_time += time_intervals[i]
                pulse_shape = self.AWG_dict["Pulse "+str(i)]["Pulse_shape"]
#                params = [self.AWG_dict["Pulse "+str(i)][key] for key in self.AWG_dict["Pulse "+str(i)] if key!="Pulse_shape"]
                params = [self.AWG_dict["Pulse "+str(i)][key] for key in AWG_params.params[pulse_shape]]
                pulse_duration = time_intervals[i+1]
                I_local, Q_local, accum_phase = AWG_params.generate_waveform(time_, current_time, pulse_shape, params, general_params, accum_phase, pulse_duration)
                I += I_local
                Q += Q_local
        self.save_VSG_waveform(I, Q, time_)

        
        absolute_max = np.max([np.abs(I), np.abs(Q)]) # Check if I and Q are lower than 1
        if absolute_max>1:
            print('I[i]>1 or Q[i]>1 problem !!!!!!!!!!!!!')
            I = I / absolute_max
            Q = Q / absolute_max

        
        file_name = 'test_Cheng.wv' # should be the same file as defined in function send_VSG_waveform()
        named_tuple = time.localtime() # get struct time 
        time_string = time.strftime("%Y-%m-%d;%H:%M:%S", named_tuple) #generate time stamp 

        fobj_1 = open(file_name, 'w') #Write header info to file 
        fobj_1.write('{TYPE: SMU-WV,0}') 
        fobj_1.write('{DATE:' + time_string + '}') 
        fobj_1.write('{CLOCK:' + str(General['Sample rate (GHz)']*1e9) + '}') 
        # RMS, Peak 
        fobj_1.write('{LEVEL OFFS:0.0,0.0}') 
        fobj_1.write('{SAMPLES:' + str(len(I)) + '}') 
#        print(len(I))
        fobj_1.write('{WAVEFORM-'+ str((len(I) * 4) + 1) + ':#') 
        fobj_1.close() 

        fobj_2 = open(file_name, 'ab') #open created *.wv file to append I and Q bytes

        for i in range(len(I)):  # Write bytes to *.wv file 
#            if I[i] > 1 or Q[i] > 1:
#                print('I[i]>1 or Q[i]>1 problem !!!!!!!!!!!!!')
##                self.plot_waveform_VSG(I, Q, S, ts, args)
#                I[i] = 1
#                Q[i] = 1
##                break
                
            # Calculate and check I values
            value_I = int(np.floor(I[i] * 32767 + 0.5))
            if value_I > 32767:
                print('Error: I[%d] * 32767 + 0.5 resulted in a value larger than 32767: %d' % (i, value_I))
            clamped_value_I = max(-32768, min(32767, value_I))
            little_end_hex_I = clamped_value_I.to_bytes(2, byteorder='little', signed=True)
            fobj_2.write(little_end_hex_I)
            
            # Calculate and check Q values
            value_Q = int(np.floor(Q[i] * 32767 + 0.5))
            if value_Q > 32767:
                print('Error: Q[%d] * 32767 + 0.5 resulted in a value larger than 32767: %d' % (i, value_Q))
            clamped_value_Q = max(-32768, min(32767, value_Q))
            little_end_hex_Q = clamped_value_Q.to_bytes(2, byteorder='little', signed=True)
            fobj_2.write(little_end_hex_Q)
            
        fobj_2.write(bytes('}'.encode())) 
        fobj_2.close() 
        if os.path.isfile(file_name): #check if file was generated 
            print('File ' + file_name + ' successfully generated!')
            
            
    
    def send_VSG_waveforn(self, AWG_params):
        """send the waveform in the file 'file_waveform' to the AWG """
        '''using the wanted amplitude, offset and frequency'''
        General = self.AWG_dict["General"]

        TryAgain = True
        while TryAgain:
            try:
                print('trying to send 897')
                rm = visa.ResourceManager()
                print('connection')
                # awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
                ins_SMM100A = rm.open_resource(self.visa_address)
                ins_SMM100A.write('SYSTem:COMMunicate:NETWork:IPADdress "10.117.53.222"')
                ftp = ftplib.FTP("10.117.53.222", timeout = 1600)  # in t-J evolution, 80s timeout can only support 1700ns evolution, then we change the timeout to 800s
                ftp.login("instrument", "instrument")
                print('login')
                ftp.cwd("/user/CHADOQ/")
                # os.chdir(r"\\windows\folder\which\has\file")
                file_name = 'test_Cheng.wv' # should be the same file as defined in function create_VSG_waveform()
        #        myfile = open(file_name, 'rb')
                print('trying to upload')
        #        ftp.voidcmd('TYPE I')
        #        rest_pos = ftp.size(file_name)
        #        print(rest_pos)
        #        myfile.seek(rest_pos,0)
                
        #        try: 
                    # ftp.storlines('STOR ' + file_name, myfile)
        #        ftpResponseMessage = ftp.storbinary('STOR ' + file_name, myfile)
        

                with open(file_name, 'rb') as myfile:
                    ftpResponseMessage = ftp.storbinary('STOR ' + file_name, myfile)
                    print(ftpResponseMessage + " Upload *.wv to SMM100A VSG successfully.")
                myfile.close()
                TryAgain = False
            except Exception as e:
                print('Error when uploading: ' + str(e))
                TryAgain = True
#                if myfile:
#                    myfile.close()
        
#        ftpResponseMessage = ftp.storbinary('STOR ' + file_name, myfile, rest=rest_pos)    
        
        
            # time.sleep(5)
#        except:
#            print("Error: unable to upload *.wv to SMM100A VSG.")

        carrier_frequency = General['Carrier frequency (GHz)'] # in the unit of GHz
        Actual_Ext_Delay = General['External delay (us)'] # in the unit of µs
        amplitude = General['Amplitude (dBm)'] # in the unit of dBm
        carrier_phase = General['Carrier phase (deg)']
        clock = General['Sample rate (GHz)'] # sampling rate in GHz
        dt = 1/clock # time step in ns
        
        ins_SMM100A.write("SOURce1:FREQuency:CW "+str(carrier_frequency*1e9))
        ins_SMM100A.write('SOURce1:POWer:LEVel:IMMediate:AMPlitude '+str(amplitude))
        ins_SMM100A.write('SOURce1:PHASe '+str(carrier_phase)+' DEG')

        ins_SMM100A.write('SOURce:BB:ARBitrary:WAVeform:SELect "/var/user/CHADOQ/test_Cheng"') 

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:SEQuence SINGle')

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:SLENgth 1')

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:SOURce EGT1')#  choose External Global Trigger 1

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:EXTernal:SYNChronize:OUTPut ON')

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:EXTernal:DELay '+str(Actual_Ext_Delay*1e3/dt))

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:EXTernal:INHibit 0')

        ins_SMM100A.write('SOURce:BB:ARBitrary:STATe ON')

        ins_SMM100A.write('SOURce:BB:ARBitrary:TRIGger:PTIMe?')#      processing time
        text = ins_SMM100A.read(encoding="unicode_escape")
        print('Actual_Ext_Delay'+text)
    
    
    def update_plot(self):
        """
        Update the plot to show the configured sequence.
        
        """
        t_end = self.arrow_widget.get_total_duration()
        duration_list = self.arrow_widget.get_duration_list()
        general_params = self.general_table.params.memory_general
        
        if len(self.arrow_widget.table_list) <= 0:
            time_, voltage, I, Q = [0, t_end], [0,0], [0,0], [0,0]
        else:
            time_ = self.arrow_widget.table_list[0].params.generate_time(t_end, general_params)
        
            if len(time_) > 10000:
                time_= np.linspace(0,t_end, 10000)

                
            if self.is_VSG:
                current_time = 0
                I = np.zeros(len(time_))
                Q = np.zeros(len(time_))
                accum_phase = 0
                for i in range(len(self.arrow_widget.table_list)):
                    current_time += duration_list[i]
                    pulse_shape = self.arrow_widget.table_list[i].params.current_pulse_shape
                    params = self.arrow_widget.table_list[i].params.memory_values[pulse_shape]
                    pulse_duration = duration_list[i+1]
                    I_local, Q_local, accum_phase = self.arrow_widget.table_list[i].params.generate_waveform(time_, current_time, pulse_shape, params, general_params, accum_phase, pulse_duration)
                    I += I_local
                    Q += Q_local
                    
                absolute_max = np.max([np.abs(I), np.abs(Q)])  # Check if I and Q are lower than 1
                if absolute_max>1:
                    I = I / absolute_max
                    Q = Q / absolute_max
            
            else:
                current_time = 0
                accum_phase = 0
                voltage = np.zeros(len(time_))
                for i in range(len(self.arrow_widget.table_list)):
                    current_time += duration_list[i]
                    pulse_shape = self.arrow_widget.table_list[i].params.current_pulse_shape
                    params = self.arrow_widget.table_list[i].params.memory_values[pulse_shape]
                    pulse_duration = duration_list[i+1]
                    voltage_local, accum_phase = self.arrow_widget.table_list[i].params.generate_waveform(time_, current_time, pulse_shape, params, general_params, accum_phase, pulse_duration)
                    voltage += voltage_local
            
        if self.is_VSG:
            self.line_I.set_data(time_, I)
            self.line_Q.set_data(time_, Q)
            self.line_sumIQ.set_data(time_, np.sqrt(np.array(I)**2 + np.array(Q)**2))
            
            
        else:
            self.line.set_data(time_, voltage)
            
        self.ax.set_xlim(0, max(time_))
        # self.ax.set_ylim(min(voltage) - 1, max(voltage) + 1)  # Ensure enough space below the plot
        self.ax.relim()
        self.ax.autoscale_view()
        self.canvas.draw()
        

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fig.tight_layout()
        self.canvas.draw()
        

    def showEvent(self, event):
        super().showEvent(event)
        # self.fig.tight_layout()
        self.canvas.draw()
        

    def contextMenuEvent(self, event):
        """
        Menu for the right-click
            - adding a pulse
            - removing a pulse
        """
        context_menu = QtWidgets.QMenu(self)

        add_pulse_action = context_menu.addAction("Add pulse")
        if self.copy_flag:
            paste_pulse_action = context_menu.addAction("Paste pulse")
        
        click_is_in_table = self.arrow_widget.is_in_table(pos_click = event.pos())
        click_is_in_graph = self.is_in_graph(pos_click = event.pos())
        if click_is_in_table != None:
            remove_pulse_action = context_menu.addAction("Remove pulse")
            copy_pulse_action = context_menu.addAction("Copy pulse")
        if click_is_in_graph:
            tight_layout_action = context_menu.addAction("Tight layout")
        
        action = context_menu.exec_(self.mapToGlobal(event.pos()))

        if action == add_pulse_action:
            self.add_pulse(event)
        if self.copy_flag:
            if action == paste_pulse_action:
                self.paste_pulse(event)
        if click_is_in_table != None:
            if action == remove_pulse_action:
                self.remove_pulse(click_is_in_table)
            if action == copy_pulse_action:
                self.volatile_memory = self.copy_pulse(click_is_in_table)
        if click_is_in_graph:
            if action == tight_layout_action:
                self.fig.tight_layout()
                self.canvas.draw()

    def add_pulse(self, event):
        """
        Add a pulse in the sequence
        """
        self.arrow_widget.add_pulse(x_pos_event = event.x())
        self.update_plot()

    def remove_pulse(self, index_pulse):
        """
        Remove the selected pulse from the sequence
        """
        self.arrow_widget.remove_pulse(index_pulse)
        self.update_plot()

    def copy_pulse(self, index_pulse):
        """
        Copy the selected pulse in a volatile memory 
        """
        self.copy_flag = True
        return self.arrow_widget.copy_pulse(index_pulse) # should return the parameters of the pulse as a dictionary

    def paste_pulse(self, event):
        """
        Paste the pulse from the volatile memory
        """
        index = self.arrow_widget.add_pulse(x_pos_event = event.x())
        self.arrow_widget.table_list[index].load_params(self.volatile_memory)
        # self.arrow_widget.paste_pulse(x_pos_event = event.x(), pulse_params = self.volatile_memory)
        self.update_plot()
        
    def is_in_graph(self, pos_click):
        
        
        top_left = self.canvas.rect().topLeft()
        bottom_right = self.canvas.rect().bottomRight()
        
        graph_geometry_global = QtCore.QRect(top_left, bottom_right)
        
        return graph_geometry_global.contains(pos_click)
        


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
            



class ArrowWidget(QtWidgets.QWidget):
    """
    Widget containing the arrows and tables for configuring the sequence.
    Arrows represent durations of pulses, and tables hold the detailed parameters of each pulse.
    """
    def __init__(self, parent, duration):
        super().__init__(parent)
        self.parent = parent

        self.arrows_list = []
        self.table_list = []
        
        self.initUI(duration)

    def initUI(self, duration):
        
        self.space_margin_arrows, self.min_width = 10,70
        self.widget_width_memory = None
        self.duration_list_memory = None
        self.total_width_memory = None
        self.width_list_memory = None
        
        self.layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.layout)
        
        # =============================================================================
        # Arrow layout        
        # =============================================================================
        self.arrows_widget = QtWidgets.QWidget()
        self.layout.addWidget(self.arrows_widget)
        self.arrows_widget.setFixedHeight(60)
        
        self.labels_layout = QtWidgets.QHBoxLayout()
        self.arrows_widget.setLayout(self.labels_layout)
        
        arrow_label = EditableArrowLabelWidget(self, duration)
        
        self.labels_layout.addStretch(1)
        self.labels_layout.addWidget(arrow_label)
        self.labels_layout.addStretch(1)
        self.arrows_list.append(arrow_label)
        
        self.layout.addStretch()
        
        
        
        # =============================================================================
        # Table layout        
        # =============================================================================        
        self.table_layout = QtWidgets.QHBoxLayout()
        self.layout.addLayout(self.table_layout, 1000)
        
        self.table_maximumWidth = 300
        
        self.paintEvent(None)
        
    def get_params(self):
        params = dict()
        
#        params["Steady"]
        
        params["Nb_pulses"] = len(self.table_list)
#        params["is_steady_state_locked"] = self.parent.is_steady_state_locked
        params["time_intervals"] = self.get_duration_list()
        params["dummy_lock"] = self.parent.lock_dummy_combobox.currentText()
        params["is_locked"] = self.parent.perform_lock
        params["mode"] = self.parent.mode
        
        for i in range(len(self.table_list)):
            params["Pulse "+str(i)] = self.table_list[i].get_params()
        
        return params
    

    
    def load_params(self, params):
        window_width = self.width()

        Nb_pulses = params["Nb_pulses"]
        duration_list = params["time_intervals"]
#        self.parent.is_steady_state_locked = params["is_steady_state_locked"]
#        self.perform_lock = params["is_locked"]
        
#        index_scanned = self.lock_dummy_combobox.currentIndex()
#        if index_scanned != 1:
#        param_scanned = self.parent.lock_dummy_combobox.currentText()
        param_scanned= params["dummy_lock"]     
        
        
        
        if not self.parent.is_VSG:
            mode = params["mode"]
            mode_index = self.parent.AWG_mode_combobox.findText(mode)
            self.parent.AWG_mode_combobox.setCurrentIndex(mode_index)
            if mode != "pulse":
                self.parent.change_mode_AWG(mode)
            

        for i in range(Nb_pulses):
            self.add_pulse(window_width//(Nb_pulses+1)*(i+1))
            self.paintEvent(None)

        for i in range(len(duration_list)):
            self.arrows_list[i].set_duration(duration_list[i])

        for i in range(Nb_pulses):
            pulse_params = params["Pulse "+str(i)]
            self.table_list[i].load_params(pulse_params)
        
        
        args = self.parent.get_args()
        param_list = get_all_paths(args)
        if param_scanned in param_list:
            index_scanned = np.argmax(np.array(param_list) == param_scanned)
        else:
            index_scanned = 0
        self.parent.lock_dummy_combobox.setCurrentIndex(index_scanned)

            
        is_locked = params["is_locked"]
        if is_locked:
            self.parent.lock_dummy_do_btn_clicked()
            
        self.paintEvent(None)

        
        
        
    def paintEvent(self, event):
        """
        Handles the painting of arrows and positions tables according to the arrows' widths.
        Also draws the grey triangles connecting arrows to their tables.
        """
                
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        
        
        self.duration_list = self.get_duration_list()
        
        self.calculate_width_list()
        
        self.calculate_table_x_list()
        
        y_pos_arrow,y_pos_labels = 40, -10
        arrow_pos = 0
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor("lightgrey"))
        for i in range(len(self.table_list)):
            arrow_pos += self.width_list[i]
            
            if self.table_list[i].pos() != QtCore.QPoint(self.table_x_list[i], self.table_list[i].y()):
                self.table_list[i].move(self.table_x_list[i], self.table_list[i].y())
            
            table_geometry = self.table_list[i].view.frameGeometry() #QRect
            margins = self.table_list[i].layout.getContentsMargins()
            
            topLeft = self.table_list[i].view.mapTo(self, table_geometry.topLeft()) - QtCore.QPoint(margins[0], margins[1])#QPoint
            topRight = self.table_list[i].view.mapTo(self, table_geometry.topRight()) - QtCore.QPoint(margins[0], margins[1]) #QPoint
            arrowPoint = QtCore.QPoint(arrow_pos, y_pos_arrow)
            
            # Create a polygon from the three points
            triangle = QtGui.QPolygon([topLeft, topRight, arrowPoint])
            painter.drawPolygon(triangle)
        
        
        pen = QtGui.QPen(QtGui.QColor(0, 0, 0), 2)
        painter.setPen(pen)
        
        current_x = self.space_margin_arrows
        for i in range(len(self.duration_list)):
            self.drawArrow(painter, current_x, y_pos_arrow, self.width_list[i] - 2*self.space_margin_arrows)
            
            if self.arrows_list[i].pos() != QtCore.QPoint(current_x + (self.width_list[i] - 2*self.space_margin_arrows) // 2 - self.arrows_list[i].width() // 2, y_pos_labels):
                self.arrows_list[i].move(current_x + (self.width_list[i] - 2*self.space_margin_arrows) // 2 - self.arrows_list[i].width() // 2, y_pos_labels)  # Adjust this to fix the distance
            
            current_x += self.width_list[i]
        
            
        
        
        
    def drawArrow(self, painter, x, y, length):
        painter.drawLine(x, y, x + length, y)
        # Draw arrowhead on the left side
        painter.drawLine(x, y, x + 10, y - 5)
        painter.drawLine(x, y, x + 10, y + 5)
        # Draw arrowhead on the right side
        painter.drawLine(x + length, y, x + length - 10, y - 5)
        painter.drawLine(x + length, y, x + length - 10, y + 5)
        
    
    def get_total_duration(self):
        total_duration = 0
        for arrow in self.arrows_list:
            total_duration += arrow.duration
        return total_duration
    
    def get_duration_list(self):
        duration_list = []
        for arrow in self.arrows_list:
            duration_list.append(arrow.duration)
        return duration_list
    
    def calculate_width_list(self):
        """
        
        Calculate the widths of arrows based on the durations of the pulses.
        Arrows are scaled proportionally to their durations, but each arrow has a minimum width.
        Each arrow has a minimum value : 70
        
        The first step is to calculate width to be proportional to durations. 
        If a width is too small, it is increased to the minimum value and the others are adjusted.
        """
        
        widget_width = self.width()
        
        if (widget_width != self.widget_width_memory) or (self.duration_list != self.duration_list_memory):
            
            
            total_duration = np.sum(self.duration_list)
            
            # Raw calculation
            width_list = []
            for duration in self.duration_list:
                width = duration/total_duration*widget_width
                width_list.append(width)
            
            # =============================================================================
            #         # To make sure that there is not any too small arrow
            # =============================================================================
            security_counter = 0
            while np.sum([width < self.min_width for width in width_list]) > 0 and security_counter < 10:
                security_counter += 1
                
                total_width_without_small = 0
                widget_width_without_small = widget_width
                for width in width_list:
                    if width > self.min_width:
                        total_width_without_small += width
                    else:
                        widget_width_without_small -= self.min_width
                
                final_width_list = []
                for i in range(len(width_list)):
                    if width_list[i] > self.min_width:
                        final_width_list.append(width_list[i]*widget_width_without_small/total_width_without_small)
                    else:
                        final_width_list.append(self.min_width)
                
                width_list = final_width_list.copy()
                
            self.widget_width_memory = widget_width
            self.duration_list_memory = self.duration_list.copy()
            self.width_list = np.array(width_list, dtype=int)
        
    
    
    
    def calculate_table_x_list(self):
        """
        Calculate the position of the tables according to their number.
        If possible, we place the tables under their position in the arrow.
        
        """
        contentsMargin = self.layout.getContentsMargins()
        self.total_width = self.width() + contentsMargin[0] + contentsMargin[2]
        
        # if (self.total_width != self.total_width_memory) or np.all(self.width_list != self.width_list_memory):
        if (self.total_width != self.total_width_memory) or not np.array_equal(self.width_list, self.width_list_memory):

            
            
            N_tables = len(self.table_list)
            if N_tables == 0: #Case no table
                self.table_x_list = np.array([], dtype=int)
                
            else:
                table_x_list = []
                
                if self.total_width//N_tables < self.table_maximumWidth: #Case too many tables for the window
                    self.table_width = self.total_width//N_tables
                    table_x_list = np.array([self.table_width//2 + i*self.table_width for i in range(N_tables)])
                
                else: #Case with a few tables
                    self.table_width = self.table_maximumWidth
                    self.target_table_x_list = []
                    current_x = 0
                    for i in range(N_tables):
                        current_x += self.width_list[i]
                        self.target_table_x_list.append(current_x)
                    self.target_table_x_list = np.array(self.target_table_x_list)
                    
                    init_table_x_list = np.array([self.table_width//2 + i*self.table_width for i in range(N_tables)])
                    
                    constraints = [
                                {'type': 'ineq', 'fun': self.constraint1},
                                {'type': 'ineq', 'fun': self.constraint2},
                                {'type': 'ineq', 'fun': self.constraint3}
                            ]
                    
                    result = minimize(self.cost_function, init_table_x_list, constraints=constraints, method='SLSQP')
                    table_x_list = result.x
                
                
                
                
                self.table_x_list = np.array(table_x_list, dtype=int) - self.table_width//2
            
            self.total_width_memory = self.total_width
            self.width_list_memory = np.copy(self.width_list)

    
    
    def cost_function(self, x):
        """
        Cost function for tables positionning.
        """
        return np.sum((x - self.target_table_x_list) ** 2)
    
    def constraint1(self, x):
        """
        Constraints for tables positionning : left limit
        """
        return x[0] - self.table_width / 2
    
    def constraint2(self, x):
        """
        Constraints for tables positionning : right limit
        """
        return self.total_width - self.table_width / 2 - x[-1]
    
    def constraint3(self, x):
        """
        Constraints for tables positionning : inter-table distance limit
        """
        if len(x) > 1:
            return np.min(np.diff(x)) - self.table_width
        else:
            return 1
    # prob, it resets the window
    def add_pulse(self, x_pos_event):
        """
        Split the arrow and add a table at the position of the click when adding a table.
        """
        pulse_index = 0
        current_x = 0
        for i in range(len(self.width_list)):
            if x_pos_event < current_x + self.width_list[i] or i == len(self.arrows_list) - 1:
                duration_new = (x_pos_event-current_x)/self.width_list[i]*self.arrows_list[i].duration
                duration_old = (1-(x_pos_event-current_x)/self.width_list[i])*self.arrows_list[i].duration
                
                if self.parent.is_VSG:
                    self.arrows_list[i].set_duration(np.round(duration_old,1))
                    arrow_label = EditableArrowLabelWidget(self, np.round(duration_new,1))
                else:                
                    self.arrows_list[i].set_duration(np.round(duration_old,3))
                    arrow_label = EditableArrowLabelWidget(self, np.round(duration_new,3))
                self.arrows_list.insert(i, arrow_label)
                
                self.labels_layout.addStretch(1)
                self.labels_layout.addWidget(arrow_label)
                self.labels_layout.addStretch(1)
                
                
                table = PulseTable(self)
                self.table_list.insert(i, table)
                pulse_index = i
                
                self.table_layout.addStretch()
                self.table_layout.insertWidget(i, table)
                self.table_layout.addStretch()
                
                table.setMaximumWidth(self.table_maximumWidth)
                
                self.paintEvent(None)
                self.parent.update_lock_dummy_combobox()
#                self.parent.parent.parent.generate_expParams_scanable()
                break
                
            else:
                current_x += self.width_list[i]
        return pulse_index
        
    def is_in_table(self,pos_click):
        """
        Check if the click is in a table or not for removing a pulse.
        """
        
        for i in range(len(self.table_list)):
            table_geometry = self.table_list[i].view.geometry()
            
            top_left = self.table_list[i].mapTo(self.parent, table_geometry.topLeft())
            bottom_right = self.table_list[i].mapTo(self.parent, table_geometry.bottomRight())
            
            table_geometry_global = QtCore.QRect(top_left, bottom_right)
            
            if table_geometry_global.contains(pos_click):
                return i
        
        return None
        
    def remove_pulse(self, index_pulse):
        """
        Remove the selected pulse.
        """
        arrow_label = self.arrows_list.pop(index_pulse)
        self.arrows_list[index_pulse].set_duration(self.arrows_list[index_pulse].duration + arrow_label.duration)
        self.labels_layout.removeWidget(arrow_label)
        arrow_label.deleteLater()
        arrow_label = None
        
        pulse_table = self.table_list.pop(index_pulse)
        self.table_layout.removeWidget(pulse_table)
        pulse_table.deleteLater()
        pulse_table = None

    def copy_pulse(self, index_pulse):
        """
        Copy the selected pulse in a volatile memory.
        """
        pulse_table = self.table_list[index_pulse]        
        return pulse_table.get_params()  # return the parameters of the pulse as a dictionary
        
        
        
        
class EditableArrowLabelWidget(QtWidgets.QWidget):
    """
    Widget of editable labels for the arrows durations.
    """
    def __init__(self, parent, duration):
        super().__init__(parent)
        self.duration = duration
        self.parent = parent
        
        self.initUI()

    def initUI(self):
        self.layout = QtWidgets.QHBoxLayout()
        self.setLayout(self.layout)
        
        self.label = QtWidgets.QLabel(self)
        self.layout.addWidget(self.label)
        if self.parent.parent.is_VSG:
            self.label.setText(str(self.duration) + " ns")
        else:
            self.label.setText(str(self.duration) + " µs")
        self.label.setAlignment(QtCore.Qt.AlignCenter | QtCore.Qt.AlignVCenter)
        
        self.line_edit = QtWidgets.QLineEdit(self)
        self.layout.addWidget(self.line_edit)
        
        self.line_edit.setText(str(self.duration))
        self.line_edit.setValidator(self.parent.parent.parent.onlyFloat)
        self.line_edit.editingFinished.connect(self.finish_editing)
        self.line_edit.setAlignment(QtCore.Qt.AlignCenter | QtCore.Qt.AlignVCenter)
        self.line_edit.setFixedWidth(60)
        self.line_edit.setVisible(False)
        
    def mouseDoubleClickEvent(self, event):
        super().mouseDoubleClickEvent(event)
        
        self.label.setVisible(False)
        self.line_edit.setText(str(self.duration))
        self.line_edit.setVisible(True)        
        self.line_edit.setFocus()
        self.line_edit.selectAll()
        

    def finish_editing(self):
        text = self.line_edit.text()
        
        if self.parent.parent.is_VSG:
            if text !="" and text != "-":
                self.duration = np.round(float(text),1)
                self.label.setText(str(self.duration) + " ns")
        else:
            if text !="" and text != "-":
                self.duration = np.round(float(text),3)
                self.label.setText(str(self.duration) + " µs")
            
        self.line_edit.setVisible(False)
        self.label.setVisible(True)
        
        self.parent.parent.update_plot()

    def set_duration(self, duration):
        self.duration = duration
        if self.parent.parent.is_VSG:
            self.label.setText(str(self.duration) + " ns")
        else:
            self.label.setText(str(self.duration) + " µs")
        self.line_edit.setText(str(self.duration))




class PulseTable(QtWidgets.QWidget):
    """
    Widget containing a pulse table. Where we can change the parameters of the pulse.
    """
    def __init__(self, parent):
        super().__init__()
        self.parent = parent
        
        self.initUI()
        
    def initUI(self):
        
        self.load_AWG_params()
        # self.params = AWG_Pulse_parameters()
        
        self.model = CustomTableModel(self)
        self.view = CustomTableView(self)
        self.view.setModel(self.model)
        self.model.dataChanged.connect(self.parent.parent.update_plot)
        
        # Set custom delegate
        self.delegate = CustomDelegate(self)
        self.view.setItemDelegate(self.delegate)
        
        self.layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.layout)
        self.layout.addWidget(self.view)
        
    
    def load_AWG_params(self):
        
        spec = util.spec_from_file_location("AWG_Pulse_parameters", self.parent.parent.AWG_params_path)
        loader_ = util.module_from_spec(spec)
        spec.loader.exec_module(loader_)
        
        self.params = loader_.AWG_Pulse_parameters()
    
    
    def get_params(self):
        return self.params.get_params()
    
    def load_params(self, params):
        
        pulse_shape = params["Pulse_shape"]
        self.model.setData(self.model.index(0, 0), pulse_shape) #set the pulse shape
        self.model.update_pulse_shape(pulse_shape) # Update the table
        
        for i in range(len(self.params.params[pulse_shape])):
            param_val = params.get(self.params.params[pulse_shape][i],0)
            self.model.setData(self.model.index(i+1, 0), param_val)
        

class GeneralParamsTable(QtWidgets.QWidget):
    """
    Widget containing a pulse table. Where we can change the parameters of the pulse.
    """
    def __init__(self, parent):
        super().__init__()
        self.parent = parent
        
        self.initUI()
        
    def initUI(self):
        
        self.load_AWG_params()
        # self.params = AWG_Pulse_parameters()
        
        self.model = CustomGeneralParamsTableModel(self)
        self.view = CustomGeneralParamsTableView(self)
        self.view.setModel(self.model)
        self.model.dataChanged.connect(self.parent.update_plot)
        
        # Set custom delegate
        self.delegate = CustomGeneralParamsDelegate(self)
        self.view.setItemDelegate(self.delegate)
        
        self.layout = QtWidgets.QVBoxLayout()
        self.setLayout(self.layout)
        self.layout.addWidget(self.view)
        
        self.table_maximumWidth = 300
        self.setMaximumWidth(self.table_maximumWidth)
    
    def load_AWG_params(self):
        
        spec = util.spec_from_file_location("AWG_Pulse_parameters", self.parent.AWG_params_path)
        loader_ = util.module_from_spec(spec)
        spec.loader.exec_module(loader_)
        
        self.params = loader_.AWG_Pulse_parameters()
    
    
    def get_params(self):
        return self.params.get_general_params()
    
    def get_scanable(self):
        return self.params.get_general_scanable()
    
    def load_params(self, params):
        for i in range(len(self.params.general_params)):
            key = self.params.general_params[i]
            value = params.get(key, 0)
#            self.model.setData(self.model.index(i, 0), params[self.params.general_params[i]])
            self.model.setData(self.model.index(i, 0), value)

        
        



# Custom Table Model
class CustomTableModel(QtCore.QAbstractTableModel):
    """
    Model for the pulse table. Contains the data.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self._data = [["--choose--"]]
        self.headers = ["Pulse_shape"]
        self.pulse_shape = "--choose--"
        
        self.dataChanged.connect(self.dataChangedFunction)
        
    def rowCount(self, parent=None):
        return len(self._data)

    def columnCount(self, parent=None):
        return len(self._data[0])

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        
        if role == QtCore.Qt.DisplayRole or role == QtCore.Qt.EditRole:
            value = self._data[index.row()][index.column()]
            if isinstance(value, float):
                # Display with full precision or specify a custom format
                return "{:.16g}".format(value)  # Use .16g for significant digits
            return value
        
        return None

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        if not index.isValid():
            return False
        
        
        if role == QtCore.Qt.EditRole:
            self._data[index.row()][index.column()] = value
            self.dataChanged.emit(index, index)
#            self.dataChanged.emit(index, index, [role])
            return True
        
        return False
    
    
    def flags(self, index):
        if not index.isValid():
            return QtCore.Qt.ItemIsEnabled

        if index.column() == 0:  # Assuming first column has QComboBox
            return QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        elif index.column() == 1:  # Assuming second column is float editable
            return QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        
        return QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
    
    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Vertical and role == QtCore.Qt.DisplayRole:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return None
    
    
    def dataChangedFunction(self):
        self.parent.params.memory_values[self.pulse_shape] = [self._data[i][0] for i in range(1,len(self._data))]

    
    def update_pulse_shape(self, pulse_shape):
        if self.pulse_shape != pulse_shape:
            # Memory of old pulse_shape
            self.parent.params.memory_values[self.pulse_shape] = [self._data[i][0] for i in range(1,len(self._data))]
             
            
            # Set new pulse_shape
            self.pulse_shape = pulse_shape
            for pulseShape in self.parent.params.pulse_shapes:
                if self.pulse_shape == pulseShape:
                    self.headers = ["Pulse_shape"] + self.parent.params.params[self.pulse_shape]
                    self._data = [[self.pulse_shape]] + [[x] for x in self.parent.params.memory_values[self.pulse_shape]]
            
            self.parent.params.current_pulse_shape = self.pulse_shape
            
            self.layoutChanged.emit()
            
            self.parent.parent.parent.update_lock_dummy_combobox()
#            self.parent.parent.parent.parent.parent.generate_expParams_scanable()
    

class CustomGeneralParamsTableModel(QtCore.QAbstractTableModel):
    """
    Model for the pulse table. Contains the data.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self._data = [[x] for x in self.parent.params.init_general]
        self.headers = self.parent.params.general_params
        
        self.dataChanged.connect(self.dataChangedFunction)
        
    def rowCount(self, parent=None):
        return len(self._data)

    def columnCount(self, parent=None):
        return len(self._data[0])

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        
        if role == QtCore.Qt.DisplayRole or role == QtCore.Qt.EditRole:
            value = self._data[index.row()][index.column()]
            if isinstance(value, float):
                # Display with full precision or specify a custom format
                return "{:.16g}".format(value)  # Use .16g for significant digits
            return value
        
        return None

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        if not index.isValid():
            return False
        
        
        if role == QtCore.Qt.EditRole:
            self._data[index.row()][index.column()] = value
            self.dataChanged.emit(index, index)
            return True
        
        return False
    
    
    def flags(self, index):
        if not index.isValid():
            return QtCore.Qt.ItemIsEnabled

        if index.column() == 0:  # Assuming first column has QComboBox
            return QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        elif index.column() == 1:  # Assuming second column is float editable
            return QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        
        return QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
    
    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Vertical and role == QtCore.Qt.DisplayRole:
            if 0 <= section < len(self.headers):
                return self.headers[section]
        return None
    
    
    def dataChangedFunction(self):
        self.parent.params.memory_general = [self._data[i][0] for i in range(len(self._data))]
        
        # self.parent.parent.steadyStateTrigger()
        
        


class CustomTableView(QtWidgets.QTableView):
    """
    View for the pulse table. Contains the graphical details.
    """
    def __init__(self, parent):
        super().__init__(None)
        self.parent = parent
        
        self.horizontalHeader().setVisible(False)
        
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        
        
        # Use the custom vertical header
        custom_header = CustomVerticalHeader(self)
        self.setVerticalHeader(custom_header)
        
        self.setStyleSheet("""
            QHeaderView::section {
                background-color: lightgrey;
                border: none;                  /* Remove border */
                border-left: 0px solid #dcdcdc; /* Optional: Light border for visual separation */
                border-right: 0px solid #dcdcdc; /* Optional: Light border for visual separation */
                padding: 4px;                  
            }
        """)

    
class CustomVerticalHeader(QtWidgets.QHeaderView):
    """
    Vertical HeaderView for the pulse table. 
    """
    def __init__(self, parent=None):
        super().__init__(QtCore.Qt.Vertical, parent)

    def paintSection(self, painter, rect, logicalIndex):
        # Apply bold font only to the first row
        if logicalIndex == 0:
            
            bold_font = painter.font()
            bold_font.setBold(True)
            painter.setFont(bold_font)
            
        
        # Call the base class's method to handle the actual painting
        super().paintSection(painter, rect, logicalIndex)


class CustomGeneralParamsTableView(QtWidgets.QTableView):
    """
    View for the pulse table. Contains the graphical details.
    """
    def __init__(self, parent):
        super().__init__(None)
        self.parent = parent
        
        self.horizontalHeader().setVisible(False)
        
        # self.horizontalHeader().setResizeMode(QtWidgets.QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)

        
        # # Use the custom vertical header
        # vert_header = QtWidgets.QHeaderView(self)
        # self.setVerticalHeader(vert_header)
        
        self.setStyleSheet("""
            QHeaderView::section {
                background-color: lightgrey;
                border: none;                  /* Remove border */
                border-left: 0px solid #dcdcdc; /* Optional: Light border for visual separation */
                border-right: 0px solid #dcdcdc; /* Optional: Light border for visual separation */
                padding: 4px;                  
            }
        """)


# Custom Delegate
class CustomDelegate(QtWidgets.QStyledItemDelegate):
    """
    Delegate for the pulse table. Set the combobox and lineedit settings in the table.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent

    def createEditor(self, parent, option, index):
        if index.row() == 0:  # QComboBox for the first column
            editor = QtWidgets.QComboBox(parent)
            editor.addItems(self.parent.params.pulse_shapes)
            editor.currentIndexChanged.connect(self.onComboBoxChanged)
            return editor
        elif index.row() >= 1:  # QLineEdit with QDoubleValidator for the second column
            editor = QtWidgets.QLineEdit(parent)
            # validator = CustomDoubleValidator(editor)
            validator = self.parent.parent.parent.parent.onlyFloat
            editor.setValidator(validator)
            return editor
        
        return super().createEditor(parent, option, index)

    def setEditorData(self, editor, index):
        value = index.model().data(index, QtCore.Qt.EditRole)
        if isinstance(editor, QtWidgets.QComboBox):
            print(value)
            # Find the index of the value in the combobox items
            index_in_combo = editor.findText(str(value))
            if index_in_combo >= 0:
                editor.setCurrentIndex(index_in_combo)
        elif isinstance(editor, QtWidgets.QLineEdit):
            editor.setText(str(value))
        else:
            super().setEditorData(editor, index)
            
    def setModelData(self, editor, model, index):
        if isinstance(editor, QtWidgets.QComboBox):
            new_shape = editor.currentText()
            model.update_pulse_shape(new_shape)  # Update headers and row count
            model.setData(index, editor.currentText(), QtCore.Qt.EditRole)
        elif isinstance(editor, QtWidgets.QLineEdit):
            # Convert text to float
            try:
                float_value = float(editor.text())
                model.setData(index, float_value, QtCore.Qt.EditRole)
            except ValueError:
                pass  # Handle invalid float values if needed
        else:
            super().setModelData(editor, model, index)
    
    def paint(self, painter, option, index):
        # Apply a light grey background only to the first row
        if index.row() == 0:
            painter.save()
            painter.fillRect(option.rect, QtGui.QColor("lightgrey"))
            painter.restore()
        
        # Call the base class method to draw the cell
        super().paint(painter, option, index)
    
    def onComboBoxChanged(self, index):
        editor = self.sender()
        if isinstance(editor, QtWidgets.QComboBox):
            new_shape = editor.currentText()
            # Update the model with the new pulse shape
            self.parent.model.update_pulse_shape(new_shape)


class CustomGeneralParamsDelegate(QtWidgets.QStyledItemDelegate):
    """
    Delegate for the pulse table. Set the combobox and lineedit settings in the table.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent

    def createEditor(self, parent, option, index):
        if index.row() >= 0:  # QLineEdit with QDoubleValidator
            editor = QtWidgets.QLineEdit(parent)
            # validator = CustomDoubleValidator(editor)
            validator = self.parent.parent.parent.onlyFloat
            editor.setValidator(validator)
            return editor
        
        return super().createEditor(parent, option, index)

    def setEditorData(self, editor, index):
        value = index.model().data(index, QtCore.Qt.EditRole)

        if isinstance(editor, QtWidgets.QLineEdit):
            editor.setText(str(value))
        else:
            super().setEditorData(editor, index)

    def setModelData(self, editor, model, index):
        if isinstance(editor, QtWidgets.QLineEdit):
            # Convert text to float
            try:
                float_value = float(editor.text())
                model.setData(index, float_value, QtCore.Qt.EditRole)
            except ValueError:
                pass  # Handle invalid float values if needed
        else:
            super().setModelData(editor, model, index)
            


def set_nested_value(d, key, value, separator="/"):
    keys = key.split(separator)
    current = d
    for i, k in enumerate(keys[:-1]):  # Traverse through keys, except for the last one
        try:
            # If the key is an integer, treat it as a list index
            k = int(k)
            # If current is not a list, initialize it as a list if necessary
            if not isinstance(current, list):
                raise TypeError("Expected a list for list index access")
            # Expand the list if the index doesn't exist
            while len(current) <= k:
                current.append({})
            current = current[k]
        except ValueError:
            # If it's not an integer, treat it as a dictionary key
            if k not in current or not isinstance(current[k], (dict, list)):
                current[k] = {}
            current = current[k]
    # Set the value at the final key
    last_key = keys[-1]
    try:
        last_key = int(last_key)
        if not isinstance(current, list):
            raise TypeError("Expected a list for list index access")
        while len(current) <= last_key:
            current.append(None)
        current[last_key] = value
    except ValueError:
        current[last_key] = value



def get_all_paths(d, separator="/"):
    paths = []
    
    def recursive_search(current, current_path):
        if isinstance(current, dict):
            for key, value in current.items():
                recursive_search(value, current_path + [str(key)])
        elif isinstance(current, list):
            for index, item in enumerate(current):
                recursive_search(item, current_path + [str(index)])
        else:
            paths.append(separator.join(current_path))
    
    recursive_search(d, [])
    return paths

def clear_param_list(param_list):
    # Take a param list as an input and otputs a list with only scannable parameters to put in the combobox of dummy
    clean_param_list = np.array(param_list.copy())
    items_to_remove = ['mode', 'is_locked','Nb_pulses','General/Sample rate (MHz)', 'General/External delay (us)', 'General/Sample rate (GHz)', 'dummy_lock', 'General/Amplitude (dBm)', ]
    clean_param_list = clean_param_list[~np.isin(clean_param_list, items_to_remove)]
    
    return np.sort(clean_param_list) 
    