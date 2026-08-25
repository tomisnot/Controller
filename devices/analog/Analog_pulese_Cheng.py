# -*- coding: utf-8 -*-
"""
Created on Tue Aug 29 11:36:06 2017

@author: CHADOQ

We want to create linear sweeps in Rabi frequency and detuning with a constant slope and
different final detunings

Remember that the waveform will feed a DOUBLE-PASS AOM
So the frequency of the laser will be double the one of the
waveform.


update all 'setAnalogChannel' to 'setAnalog'
update all getSequence to getData
"""

import matplotlib.pyplot as plt
#from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas
#from matplotlib.backends.backend_qt4 import NavigationToolbar2QT as NavigationToolbar
import sys

import numpy as np
from scipy.integrate import quad #To integrate
import os
import importlib
#from linear_3steps_v3 import power_sweep, power_sweep_eff, freq_sweep, parameter_list, parameter_initial
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
import pyqtgraph.dockarea as dockarea
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas

import time
#from pulse_streamer_jrpc import Start, Serial, Mode # import enum types   
#from Sequence import Sequence        


sampling_rate = 1e3 #1 GHz

USUAL_DIR = os.getcwd()
DIR_WAVEFORM = USUAL_DIR+'//waveforms//waveform_dir'
DIR_PARAMS = USUAL_DIR+'//params//params_dir'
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
            
        
        
    
class One_analog_channel(QtWidgets.QMainWindow):

    def __init__(self, parent,index_channel):
        QtWidgets.QMainWindow.__init__(self)
        self.parentGui = parent
        self.index_channel = index_channel
        # self.sampling_rate = 250
        self.sampling_rate = 125
        self.initUI()

    def initUI(self):
        #AWG
        self.args = {}
        self.tableAWG = []
        self.P_normed = []
        self.P_normed_eff = []
        self.time_list = [] 
        self.steady_state_freq = 30
        self.steady_state_amp = 0.32
        self.t0 = 1
        self.delta_t = 0.4
        self.waveform_name = 'gaussian'
        self.amp_AWG = 0.3
        
        self.lock_thread = LockThread(self)
        # self.connect(self.lock_thread,QtCore.SIGNAL("finished()"),self.done)
        self.lock_thread.finished.connect(self.done)

        self.lock_thread.new_value_signal.connect(self.new_value_loop)
        self.perform_lock = False
        self.bool_correct_lightshift = False
        self.bool_gated_sine = False
        
        #Boolean for synchronization while updating dummy value
        self.is_ready = True
        
        #GUI
        self.area = dockarea.DockArea()
        self.setCentralWidget(self.area)
        self.resize(100,100)
        self.setWindowTitle('Adiabatic')
        self.more_than_one_waveform_loaded = False
        self.label_list = []
        self.param_textBox_list = []
        self.createDocks()


    def createDocks(self):
        self.d1 = dockarea.Dock("AWG", size=(300,200))
        self.d1.hideTitleBar()
        
        
        self.area.addDock(self.d1, 'left')
        
        #######################################################################
        ## w1: AWG Steady state settings
        #######################################################################

        self.w1 = pg.LayoutWidget()
        self.label_w1 = QtWidgets.QLabel('Analog Output '+str(self.index_channel))
        self.label_w1.setAlignment(QtCore.Qt.AlignCenter)
        
        self.info_AWG_label =  QtWidgets.QLabel("Info AWG:")
        self.info_AWG =  QtWidgets.QLabel()
        try:

            # rm = visa.ResourceManager()
            # awg = rm.get_instrument(self.awg_name)
            # awg.timeout = 5000
            # awg.write('*IDN?')
            # ID = awg.read()
            # awg.close()
            HOSTNAME = self.parentGui.pulser.getHostname()
            ID_Serial = self.parentGui.pulser.getSerial()
            self.info_AWG.setText(HOSTNAME + "-" + ID_Serial)
        except:
            pass
        
        
        
        self.usual_set_AWGBtn = QtWidgets.QPushButton('Steady State')
        self.usual_set_AWGBtn.clicked.connect(self.usual_setting_AWG)
        self.gated_checkBox = QtWidgets.QCheckBox('Gated')        
        self.gated_checkBox.stateChanged.connect(self.gate_sine)
        
        self.t0_label = QtWidgets.QLabel('Start:')
        self.t0_LE = QtWidgets.QLineEdit(str(self.t0))
        self.delta_t_label = QtWidgets.QLabel('Duration:')
        self.delta_t_LE = QtWidgets.QLineEdit(str(self.delta_t))
        
        self.steady_state_frequency_label = QtWidgets.QLabel('Freq (MHz)')
        self.steady_state_frequency_LE = QtWidgets.QLineEdit(str(self.steady_state_freq))
        self.steady_state_amp_label = QtWidgets.QLabel('Amp (Vpp)')
        self.steady_state_amp_LE = QtWidgets.QLineEdit(str(self.steady_state_amp))
        
        
        self.w1.addWidget(self.label_w1, row=0, col=0, colspan=2)
        self.w1.addWidget(self.info_AWG_label, row = 1, col = 0)
        self.w1.addWidget(self.info_AWG, row = 1, col = 1)
        self.w1.addWidget(self.usual_set_AWGBtn, row=2, col=0)
        self.w1.addWidget(self.gated_checkBox, row=2, col=1)
        self.w1.addWidget(self.t0_label,row = 3,col = 0)
        self.w1.addWidget(self.t0_LE,row = 3,col = 1)
        self.w1.addWidget(self.delta_t_label,row = 4,col = 0)
        self.w1.addWidget(self.delta_t_LE,row = 4,col = 1)

        self.w1.addWidget(self.steady_state_amp_label, row=5, col = 0)
        self.w1.addWidget(self.steady_state_amp_LE, row=5, col = 1)
        self.w1.addWidget(self.steady_state_frequency_label, row=6, col = 0)
        self.w1.addWidget(self.steady_state_frequency_LE, row=6, col = 1)
        
        self.t0_label.setVisible(False)
        self.t0_LE.setVisible(False)
        self.delta_t_label.setVisible(False)
        self.delta_t_LE.setVisible(False)
        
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
        
        self.U_Turn_checkBox = QtWidgets.QCheckBox("U Turn")
        self.lightshift_checkBox = QtWidgets.QCheckBox("Correct Lightshift")
        self.lightshift_checkBox.stateChanged.connect(self.correct_lightshift)
        
        self.lightshift_label = QtWidgets.QLabel('Lightshift')
        self.lightshift_LE = QtWidgets.QLineEdit(str(4.74))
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
        self.w2.addWidget(self.U_Turn_checkBox, row=6, col=0)
        self.w2.addWidget(self.lightshift_checkBox, row=6, col=1)
        self.w2.addWidget(self.lightshift_label, row=7, col=0)
        self.w2.addWidget(self.lightshift_LE, row=7, col=1)
        self.w2.addWidget(self.power_label, row=8, col=0)
        self.w2.addWidget(self.power_LE, row=8, col=1)
        self.lightshift_label.setVisible(False)
        self.lightshift_LE.setVisible(False)
        self.power_label.setVisible(False)
        self.power_LE.setVisible(False)
            
    
        
        
        #######################################################################
        ## w3: Arb waveform parameters
        #######################################################################

        self.w3 = pg.LayoutWidget()

        self.load_waveform()
        
        
        #######################################################################
        ## w4: plot for the pulse shape sent to AWG
        #######################################################################
        
        self.w4 = pg.LayoutWidget()
        self.fig_waveform = plt.figure(facecolor='white', frameon = True)
        self.canvas_waveform = FigureCanvas(self.fig_waveform)
        self.w4.addWidget(self.canvas_waveform, row=0, col=0)


        
        self.d1.addWidget(self.w1, row=0, col=0)
        self.d1.addWidget(self.w2, row=1, col=0)
        self.d1.addWidget(self.w3, row=2, col=0)
        self.d1.addWidget(self.w4, row=3, col=0)
        
    def get_name_waveform_to_load(self):
        raw_name = QtGui.QFileDialog.getOpenFileName(self, 'Open file',DIR_WAVEFORM)
        self.waveform_name = os.path.splitext(os.path.basename(raw_name))[0]
        self.load_waveform()

        
    def load_waveform(self):
        
        self.waveform_name_label.setText(self.waveform_name)
        os.chdir(DIR_WAVEFORM)
        self.module = importlib.import_module(self.waveform_name)
        os.chdir(USUAL_DIR)
        
        self.create_interface_for_waveform()
            
    def create_interface_for_waveform(self):
        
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

        for widget in reversed(self.param_textBox_list):
            widget.hide()
            self.parameter_loop_comboBox.removeItem(1)  
            
        for widget in reversed(self.label_list):
            widget.hide()

        self.label_list = []
        self.param_textBox_list = []
        
        
    def load_params(self):
        
        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_PARAMS)
        first = True
        param_value_list = []
        with open(param_file,'r') as f:
            for line in f :
                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                line = line.strip().split('\t')
                if first:
                    waveform_name_temp = line[0]
                    first = False
                else:
                    param_value_list.append(float(line[1]))
               
        f.close()
        
        if waveform_name_temp != self.waveform_name:
            self.waveform_name = waveform_name_temp
            self.load_waveform()
            
        for index,textBox in enumerate(self.param_textBox_list):
            textBox.setText(str(param_value_list[index]))

    def load_params_with_file(self,param_file):
        
        first = True
        param_value_list = []
        with open(param_file,'r') as f:
            for line in f :
                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                line = line.strip().split('\t')
                if first:
                    waveform_name_temp = line[0]
                    first = False
                else:
                    param_value_list.append(float(line[1]))
               
        f.close()
        
        if waveform_name_temp != self.waveform_name:
            self.waveform_name = waveform_name_temp
            self.load_waveform()
            
        for index,textBox in enumerate(self.param_textBox_list):
            textBox.setText(str(param_value_list[index]))



    def save_params(self):
    
        param_file = QtWidgets.QFileDialog.getSaveFileName(self, 'Save Params', DIR_PARAMS) 

        if param_file:
            with open(param_file, 'w') as f :
                f.write(str(self.waveform_name) + '\n')
                for index,textBox in enumerate(self.param_textBox_list):
                    msg = ''
                    msg += self.module.parameter_list[index]
                    msg += '\t'
                    msg += str(textBox.text())
                    msg += '\n'
                    f.write(msg)
                f.close()          
        
    def correct_lightshift(self):
        
        if self.lightshift_checkBox.isChecked():
            self.bool_correct_lightshift = True
            self.lightshift_label.setVisible(True)
            self.lightshift_LE.setVisible(True)
            self.power_label.setVisible(True)
            self.power_LE.setVisible(True)
            
            
        else:
            self.bool_correct_lightshift = False
            self.lightshift_label.hide()
            self.lightshift_LE.hide()
            self.power_label.hide()
            self.power_LE.hide()
            
    def gate_sine(self):

        if self.gated_checkBox.isChecked():
            self.gated_checkBox.setText('On va gater le coin')
            self.bool_gated_sine = True
            self.t0_label.setVisible(True)
            self.t0_LE.setVisible(True)
            self.delta_t_label.setVisible(True)
            self.delta_t_LE.setVisible(True)
            
            
        else:
            self.gated_checkBox.setText('Gated')
            self.bool_gated_sine = False
            self.t0_label.hide()
            self.t0_LE.hide()
            self.delta_t_label.hide()
            self.delta_t_LE.hide()
            
            
    def freq_lightshift_corrected(self,t,args):
        '''
        Substract the lighshift from the frequency ...
        '''
        
        freq = self.module.freq_sweep(t,args)
        if self.bool_correct_lightshift:
            P0 = float(self.power_LE.text())
            light_shift = float(self.lightshift_LE.text())
            freq_corrected = freq - P0*light_shift*self.module.power_sweep_eff(t,args)
            
        else:
            freq_corrected = freq
            
            
        return freq_corrected
        
    def get_freq(self,t,args):
        
        freq = self.module.freq_sweep(t,args)
        return freq
    
    def integrated_phase(self,t,args):
        '''
        Integrate the frequency and the correction for the lightshift
        to obtain the phase of our signal
        '''
        phase = quad(self.freq_lightshift_corrected,0,t,args)
        return phase[0]
    
    def get_phase (self,args,time_list):
        phase = [0]
        summing_phase = 0
        incr_phase = []
        if self.U_Turn_checkBox.isChecked():
            for i,t in enumerate(time_list):
                incr_phase.append(quad(self.freq_lightshift_corrected,t,t+1/self.sampling_rate,args)[0])
                summing_phase += incr_phase[i]
                phase.append(summing_phase)
            for i,t in enumerate(time_list[:-1]):
                summing_phase += incr_phase[-(i+1)]
                phase.append(summing_phase)
        else:
            for t in time_list[:-1]:
                summing_phase += quad(self.freq_lightshift_corrected,t,t+1/self.sampling_rate,args)[0]
                phase.append(summing_phase)
                
                
        if 'offset_phase' in self.module.parameter_list:
#            print("coucou")
            offset_phase = np.asarray([self.module.offset_phase(t,args)  for t in time_list])
#            print(phase)
#            print(offset_phase)
            phase = np.asarray(phase)
            phase += offset_phase
#            for index,element in enumerate(phase):
#                element += offset_phase[index]
#            print(phase)
            
                
        return phase
    
    def calculate_UTurn(self,args):
        
        slope_p_up = args['slope_p_up']
        slope_ramp = args['slope_ramp']
        slope_p_down = args['slope_p_down']
        df = args['df']
        Omega_final = args['Omega_final']
        t_wait = args['Wait'] 
        
        time_rise = 1/slope_p_up
        time_rise_freq = df/slope_ramp
        time_decrease = (1-Omega_final)/slope_p_down
        time = time_rise + time_rise_freq + time_decrease + t_wait
        return time

        
    def create_waveform(self,args):
        
      
        t_max = args['t_max']
        self.amp_AWG = args['amplitude']

            
        time_list = np.arange(0,t_max,1./self.sampling_rate)
    
        P_normed = np.asarray([self.module.power_sweep(t,args)  for t in time_list])
        P_normed_eff =  np.asarray([self.module.power_sweep_eff(t,args)  for t in time_list])
        freq = np.asarray([self.get_freq(t,args)  for t in time_list])
        freq_corrected = np.asarray([self.freq_lightshift_corrected(t,args)  for t in time_list])
        #phase = np.asarray([self.integrated_phase(t,args) for t in time_list])
        phase = self.get_phase(args,time_list)
        
        if self.U_Turn_checkBox.isChecked():
            P_normed = UTurnList(P_normed)
            P_normed_eff = UTurnList(P_normed_eff)
            freq = UTurnList(freq)
            freq_corrected = UTurnList(freq_corrected)
            time_list = np.arange(0,2*t_max,1./self.sampling_rate)
            
            
        table_AWG = [self.amp_AWG * P_normed[index] * np.sin(2 * np.pi * phase[index])  for index in range(len(time_list))]
        
#        if self.UTurnChkbx.isChecked():
#            P_normed = UTurnList(P_normed)
#            P_normed_eff = UTurnList(P_normed_eff)
#            freq_corrected = UTurnList(freq_corrected)
#            time_list = np.arange(0,2*t_max,1./self.sampling_rate)
#            table_AWG = UTurnList(table_AWG)
#            phase = UTurnList(phase)
            
        return table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list
    
    def plot_waveform(self,table_AWG, P_normed, freq, freq_corrected, time_list,args):
        fig = plt.figure()
        ax = fig.add_subplot(221)
        ax.plot(
            time_list,
            P_normed
            )
        ax.set_ylim(0,1.1)
        ax.set_xlim(time_list[0],time_list[-1])
        ax.set_ylabel('Power (normalized)')
    
        ay = fig.add_subplot(222)
        #frecuencia = np.asarray([self.freq_lightshift_corrected(t,args) for t in time_list])
        ay.plot(
            time_list,
            freq_corrected
            )
        #ay.set_ylim(0,1)
        ay.set_xlim(time_list[0],time_list[-1])
        ay.set_ylabel('Frequency Corrected (MHz)')
    
        ay = fig.add_subplot(223)
        ay.plot(
            time_list,
            freq
            )
        #ay.set_ylim(0,1)
        ay.set_xlim(time_list[0],time_list[-1])
        ay.set_ylabel('Frequency (MHz)')
    
        ay = fig.add_subplot(224)
        ay.plot(
            time_list,
            table_AWG
            )
        #ay.set_ylim(0,1)
        ay.set_xlim(time_list[0],time_list[-1])
        ay.set_ylabel('Amplitude (AWG)')
        plt.tight_layout()
        plt.show()


    def plot_waveform_onDockarea(self,table_AWG, P_normed, freq, freq_corrected, time_list,args):
        self.canvas_waveform.figure.clf()
        self.ax_waveform = self.fig_waveform.add_subplot(1,1,1)

        self.ax_waveform.plot(
            time_list,
            table_AWG,
            lw = 1,
            # color = color_list[i],
            )
        # print("time_list = :", time_list)
        # print("table_AWG = :", table_AWG)
        self.ax_waveform.set_xlim(time_list[0],time_list[-1])
        self.ax_waveform.set_xlabel("Time (μs)")
        self.ax_waveform.set_ylabel("Amplitude (AWG)")
        # self.ax_waveform.set_ylim(-0.2,8.)
        self.ax_waveform.tick_params(axis='y', width = 0, labelsize = 'large')
        self.ax_waveform.grid(axis = 'x', linewidth = 1, linestyle = '--')
        self.fig_waveform.tight_layout()
        self.canvas_waveform.draw()

 
    

        
    def usual_setting_AWG(self):
        '''
        Set the AWG to the usual setting for doing simple Rabi oscillation
        or checking the power
        '''
       
       
        self.steady_state_amp = float(self.steady_state_amp_LE.text())
        self.steady_state_freq = int(self.steady_state_frequency_LE.text())
        
        if self.bool_gated_sine:
            self.t0 = float(self.t0_LE.text())
            self.delta_t = float(self.delta_t_LE.text())
            t_max = self.t0 + 1.1*self.delta_t
            time_list = np.arange(0,t_max,1./self.sampling_rate)
            
            ampl_list = []            
            for t in time_list:
                
                if t < self.t0:
                    ampl_list.append(0)
                elif t < self.t0 + self.delta_t:
                    ampl_list.append(self.steady_state_amp)
                else:
                    ampl_list.append(0)
            table_AWG = []        
            for index in range(len(time_list)):
                table_AWG.append(ampl_list[index] * np.sin(2*np.pi * self.steady_state_freq * (time_list[index] - self.t0)))
                
            n_runs = 1
            
        else:
            time_list = np.arange(0,1.0,1./self.sampling_rate)
            table_AWG = []
            for t in time_list:
                table_AWG.append( self.steady_state_amp* np.sin(2*np.pi * self.steady_state_freq * t))
                
            n_runs = -1


        final = (0,[],0,0)
        final_1 = ([],0,0)  ###  第一位空列表[]不会改变digital最终状态（脉冲执行完的最终状态）。 最后两位为Analog0和Analog1最终状态, 可以设置在[-1.0, 1.0]之间
    
    
               
        #creating random sequence using class Sequence with its the methods setDigitalChannel() and setAnalogChannel()
        channel_seq = []
        
        n_ticks = len(table_AWG)

        for i in range(n_ticks):
            channel_seq.append((int(1000/self.sampling_rate), table_AWG[i]))

        # self.parentGui.seq.setAnalogChannel(self.index_channel, channel_seq)
        self.parentGui.seq.setAnalog(self.index_channel, channel_seq)

    
        self.parentGui.pulser.stream(self.parentGui.seq.getData(), n_runs, final_1)
        print('Pulse Streamer holds sequence in memory: '+ str(self.parentGui.pulser.hasSequence())+'\n')
    
        self.parentGui.pulser.startNow()
        print('Pulse Streamer has finished the sequence: '+str(self.parentGui.pulser.hasFinished())+'\n')
      
                

        

    def save_waveform(self,folder):
        folder = self.parentGui.experimentDirectory
        save_dict(os.path.join(folder,'parameters.dat'), self.args)
        np.save(os.path.join(folder,'table_AWG.npy'), self.table_AWG)
        np.save(os.path.join(folder,'P_normed.npy'), self.P_normed)
        np.save(os.path.join(folder,'P_normed_eff.npy'), self.P_normed_eff)
        np.save(os.path.join(folder,'freq.npy'),self.freq)
        np.save(os.path.join(folder,'freq_corrected.npy'),self.freq_corrected)
        np.save(os.path.join(folder,'time_list.npy'), self.time_list)
        
  
        
    def send_waveform(self,table_AWG):
    

        n_runs = 1
        final = (0,[],0,0)
        final_1 = ([],0,0)

              
        #creating random sequence using class Sequence with its the methods setDigitalChannel() and setAnalogChannel()
        channel_seq = []
        
        n_ticks = len(table_AWG)

        for i in range(n_ticks):
            channel_seq.append((int(1000/self.sampling_rate), table_AWG[i]))
            
        # self.parentGui.seq.setAnalogChannel(self.index_channel, channel_seq)
        self.parentGui.seq.setAnalog(self.index_channel, channel_seq)
        

    
        # self.parentGui.pulser.stream(self.parentGui.seq.getData(), n_runs, final)
        self.parentGui.pulser.stream(self.parentGui.seq.getData(), n_runs, final_1)
        print('Pulse Streamer holds sequence in memory: '+ str(self.parentGui.pulser.hasSequence())+'\n')
    
        self.parentGui.pulser.startNow()
        print('Pulse Streamer has finished the sequence: '+str(self.parentGui.pulser.hasFinished())+'\n')
      

    
    def change_waveform(self,args):
    
        table_AWG, P_normed, P_normed_eff, phase, freq, freq_corrected, time_list = self.create_waveform(args)
        self.plot_waveform(table_AWG, P_normed, freq, freq_corrected, time_list,args)
        self.send_waveform(table_AWG)
        self.plot_waveform_onDockarea(table_AWG, P_normed, freq, freq_corrected, time_list,args)
        return table_AWG, P_normed, P_normed_eff, freq, freq_corrected, time_list
        #change_waveform(t_max,f0,f_init,df,light_shift,P0,sigma)
        
    def get_parameters(self):
        for index, param in enumerate(self.module.parameter_list) : 
            self.args[param] = float(self.param_textBox_list[index].text())
        
    def updateAWG(self):
        #We load the AWG with a waveform with the parameters specified in the GUI
        self.get_parameters()
        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
        self.is_ready = True

    
    def updateAWG_superloop(self,new_value):
        'Update the AWG with the new parameter in a superloop'
        modo = self.combo_parameter_SL.currentText()
        self.args[modo] = new_value
        self.table_AWG, self.P_normed, self.P_normed_eff, self.freq, self.freq_corrected, self.time_list =  self.change_waveform(self.args)
        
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
    awg_gui = One_analog_channel()
    
    try :
        ret = app.exec_()
    except Exception as err:
        print('Error occurred',type(err))
    finally :
        #We have to clear the tasks when we close the program
        #or we will have problems when we restart it (if the tasks are not cleared
        #the program won't be able to create them again at the beginning) 
        del awg_gui
        print('It has been great to work with you guys')
    return ret

if __name__ == '__main__':
    main()