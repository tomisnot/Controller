# -*- coding: utf-8 -*-
"""
Created on Tue Aug 29 11:36:06 2017

@author: CHADOQ

A program to create a GUI for the "Schlag Box" (Pulse Streamer 8/2) and generate the pulses.
There are 8 channels, each one corresponding to 1 output of the Schlag Box.

Added in v2 (by Bastien Gely and Gabriel Emperauger, 03/2023): name and time offset for each channel.

Added in v3: ability to change the order in which the parameters are loaded

update all 'setDigitalChannel' to 'setDigital'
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
color_list = [(0.,0.4,0.4),(1,0.2,0.2),(0.5,0,0.5),(0.2,0.2,1),(0.2,0.2,0.2),(1,0.6,0.),(0,0.6,0),(0.2,0.2,0),(0.4,0.4,1),(0.5,0.7,0.5),(0.3,0.1,0.1),(0.1,0.1,0.1),(0.4,0.4,0.4)]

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
            
        
        
    
class Digital_channel(QtWidgets.QMainWindow):

    def __init__(self, parent):
        QtWidgets.QMainWindow.__init__(self)
        self.parentGui = parent
        # self.sampling_rate = 250
        self.sampling_rate = 1000   #digital sampling rate 1 GHz
        self.initUI()

    def initUI(self):
        #AWG
        self.t_max = 1000
        self.time_resolution = 1
        self.table_pulses = np.zeros((8,self.t_max))
#        self.P_normed = []
#        self.P_normed_eff = []
        self.time_list = [] 
        self.time_edge_array = []
        self.widget_per_channel = []
        self.layout_per_channel = []
        self.nb_pulses_list = [1,1,1,1,1,1,1,1]
        self.label_channel_list = ['A','B','C','D','E','F','G','H']

        
        self.lock_thread = LockThread(self)
        # self.connect(self.lock_thread,QtCore.SIGNAL("finished()"),self.done)
        self.lock_thread.finished.connect(self.done)

        self.lock_thread.new_value_signal.connect(self.new_value_loop)
        self.perform_lock = False
        
        #Boolean for synchronization while updating dummy value
        self.is_ready = True
        
        #GUI
        self.area = dockarea.DockArea()
        self.setCentralWidget(self.area)
        self.resize(100,100)
        self.setWindowTitle('Adiabatic')
        self.createDocks()


    def createDocks(self):
        self.d1 = dockarea.Dock("AWG", size=(300,200))
        self.d1.hideTitleBar()
        
        
        self.area.addDock(self.d1, 'left')
        
        #######################################################################
        ## w1: AWG Steady state settings
        #######################################################################

        self.w1 = pg.LayoutWidget()
        self.label_w1 = QtWidgets.QLabel('Digital Output (in ns)')
        self.label_w1.setAlignment(QtCore.Qt.AlignCenter)

        
        
        
        self.write_values_btn = QtWidgets.QPushButton('Write')
        self.write_values_btn.clicked.connect(self.write_values)
        self.load_values_btn = QtWidgets.QPushButton('Load Parameters')
        self.load_values_btn.clicked.connect(self.load_gui_values)
        self.time_resolution_label = QtWidgets.QLabel('Plot time resolution:')
        self.time_resolution_LE = QtWidgets.QLineEdit(str(self.time_resolution))
        
                
        self.loop_label = QtWidgets.QLabel("Loop")
        self.parameter_loop_comboBox = QtWidgets.QComboBox()
        self.parameter_loop_comboBox.addItem("Choose")
        self.lock_from_ext_button = QtWidgets.QPushButton("Lock from Dummy")
        self.lock_from_ext_button.setEnabled(True)
        self.stop_lock_button  = QtWidgets.QPushButton("Stop")
        self.stop_lock_button.setEnabled(False)
        self.lock_from_ext_button.clicked.connect(self.launch_lock_thread)
        self.stop_lock_button.clicked.connect(self.stop_lock)


        
        self.w1.addWidget(self.label_w1, row=0, col=0,colspan = 2)

        self.w1.addWidget(self.write_values_btn, row=1, col=1,colspan = 1)
        self.w1.addWidget(self.load_values_btn, row=1, col=0,colspan = 1)
        self.w1.addWidget(self.time_resolution_label, row = 2, col = 0)
        self.w1.addWidget(self.time_resolution_LE, row = 2, col = 1)
        self.w1.addWidget(self.loop_label, row = 3, col = 0)
        self.w1.addWidget(self.parameter_loop_comboBox, row = 3, col = 1)        
        self.w1.addWidget(self.lock_from_ext_button, row = 4, col = 0)        
        self.w1.addWidget(self.stop_lock_button, row = 4, col = 1)        

        
        #######################################################################
        ## w2: Arb waveform options
        #######################################################################
        self.w2 = QtWidgets.QWidget()
        meta_layout = QtWidgets.QVBoxLayout()

        for index_channel in range(8):
            layout = QtWidgets.QHBoxLayout()
            
            label_channel = QtWidgets.QLabel(self.label_channel_list[index_channel])
            name_channel = QtWidgets.QLineEdit()
#            name_channel = QtWidgets.QLabel("Name")
            offset_channel_label = QtWidgets.QLabel("Offset:")
            offset_channel = QtWidgets.QLineEdit()
#            offset_channel = QtWidgets.QLabel("0")
            invert_chbox = QtWidgets.QCheckBox("Invert")
            label_nb_pulse = QtWidgets.QLabel("Nb Pulses:")
            LE_nb_pulse = Nb_pulses_LE(self,index_channel)
            
            layout.addWidget(label_channel)
            layout.addWidget(name_channel)
            layout.addWidget(offset_channel_label)
            layout.addWidget(offset_channel)
            layout.addWidget(invert_chbox)                        
            layout.addWidget(label_nb_pulse)
            layout.addWidget(LE_nb_pulse)
            layout.addStretch(1)
            
            # initial values and sizes
            name_channel.setText("Name channel")
            name_channel.setFixedWidth(100)
            offset_channel.setText("0")
            offset_channel.setFixedWidth(40)
            
            self.widget_per_channel.append([name_channel,offset_channel,label_channel,invert_chbox,label_nb_pulse,LE_nb_pulse])
#            self.widget_per_channel.append([label_channel,invert_chbox,label_nb_pulse,LE_nb_pulse])
            self.layout_per_channel.append(layout)
            meta_layout.addLayout(layout)
            self.change_layout_one_channel(index_channel)
            
#            if index_channel == 2: # hard code that channel C is not invertable (to avoid overheating of the setup)
#                invert_chbox.setEnabled(False)

        self.reset_combo_ref()
        self.w2.setLayout(meta_layout)
        
        #######################################################################
        ## w3: Arb waveform parameters
        #######################################################################

        self.w3 = pg.LayoutWidget()

        self.fig_pulses = plt.figure(facecolor='white', frameon = True)
        self.canvas_pulses = FigureCanvas(self.fig_pulses)
#        self.ax_pulses = self.fig_pulses.add_subplot(1,1,1)
#
#        self.ax_pulses.plot(10,10,s=200,c='g',alpha=.8)

        self.w3.addWidget(self.canvas_pulses, row=0, col=0)

        self.d1.addWidget(self.w1, row=0, col=0)
        self.d1.addWidget(self.w2, row=1, col=0)

        self.d1.addWidget(self.w3, row=2, col=0)
        self.plot_pulses()



    def save_gui_values(self):

         param_file = self.parentGui.parent.dirnameforSchlag
#        param_file = USUAL_DIR + '\\test.txt'
         if param_file:
            with open(param_file, 'w') as f :
                for index_channel in range(8):
                    msg = ''
                    msg += self.label_channel_list[index_channel]
                    msg += '\t'
                    if self.widget_per_channel[index_channel][3].isChecked():
                        msg += str(1)
                    else:
                        msg += '0'
                    msg += '\t'
                    msg += str(self.nb_pulses_list[index_channel]) 
                    msg += '\t'
                    for index_edge in range(2*self.nb_pulses_list[index_channel]):
                        combo_box = self.widget_per_channel[index_channel][6+2*index_edge]
                        delay_LE = self.widget_per_channel[index_channel][7+2*index_edge]
                
                        msg += combo_box.currentText()
                        msg += '\t'
                        msg += delay_LE.text()
                        msg += '\t'
                        
                    name = self.widget_per_channel[index_channel][0]
                    offset = self.widget_per_channel[index_channel][1]
                    
                    msg += name.text()
                    msg += '\t'
                    msg += offset.text()
                        
                    msg += '\n'
                    f.write(msg)
                    # print(msg)
                f.close()
                
                
                

#    def load_gui_values(self):
##        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_PARAMS)
#        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',USUAL_DIR)
#        # print(param_file)
#        with open(param_file,'r') as f:
#            for channel,line in enumerate(f) :
#                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
#                line = line.strip().split('\t')
#                
#                #### setting invert checkbox
#                if int(line[1]) == 1:
#                    self.widget_per_channel[channel][3].setChecked(True)
#                    # print(str(line[1]),'invert')
#                else:
#                    self.widget_per_channel[channel][3].setChecked(False)
#                    # print(str(line[1]),'normal')
#                    
#                ### Set number of pulses
#                self.widget_per_channel[channel][5].setText(line[2])
#                ### update the pulse data
#                for i in range(2*int(line[2])):
#                    j = 3
##                    self.widget_per_channel[channel][j+3+i*2].addItem(line[j + i*2]) ##This adds the saved reference to the drop-down menu instead of updating it...
#                    combo_box = self.widget_per_channel[channel][j+3+i*2] ##These 3 lines should fix the updating of the schlag timing reference boxes!!!
#                    index_to_put = combo_box.findText(line[j + i*2])
#                    combo_box.setCurrentIndex(index_to_put)
#                    self.widget_per_channel[channel][j+4 + i*2].setText(line[j + 1 + i*2])
#                
#                ### Set name and offset (if they were saved in the waveform)
#                if len(line) > 3 + 4*int(line[2]):
#                    self.widget_per_channel[channel][0].setText(line[-2])
#                    self.widget_per_channel[channel][1].setText(line[-1])
#                        
#        f.close()
 
    def load_gui_values(self):
#        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_PARAMS)
        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',USUAL_DIR)[0]
        # print(param_file)
        with open(param_file,'r') as f:
            lines = f.readlines()
            
#            order_channels_to_load = [1,0,2,3,4,5,6,7] # HARD-CODED ORDER FOR LOADING THE CHANNELS. The first channel to update should be the one where there is the first reference to T0.
            order_channels_to_load = [1,3,0,2,4,5,6,7] # HARD-CODED ORDER FOR LOADING THE CHANNELS. The first channel to update should be the one where there is the first reference to T0.

            for ind_channel in range(8):
                channel = order_channels_to_load[ind_channel]
                print(str(ind_channel) + ") Loading channel " + str(channel))

                line = lines[channel]
                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                line = line.strip().split('\t')
                print("line = ", line)
                print("")
                
                #### setting invert checkbox
                if int(line[1]) == 1:
                    self.widget_per_channel[channel][3].setChecked(True)
                    # print(str(line[1]),'invert')
                else:
                    self.widget_per_channel[channel][3].setChecked(False)
                    # print(str(line[1]),'normal')
                    
                ### Set number of pulses
                self.widget_per_channel[channel][5].setText(line[2])
                ### update the pulse data
                for i in range(2*int(line[2])):
                    j = 3
#                    self.widget_per_channel[channel][j+3+i*2].addItem(line[j + i*2]) ##This adds the saved reference to the drop-down menu instead of updating it...
                    combo_box = self.widget_per_channel[channel][j+3+i*2] ##These 3 lines should fix the updating of the schlag timing reference boxes!!!
                    index_to_put = combo_box.findText(line[j + i*2])
                    combo_box.setCurrentIndex(index_to_put)
                    self.widget_per_channel[channel][j+4 + i*2].setText(line[j + 1 + i*2])
                
                ### Set name and offset (if they were saved in the waveform)
                if len(line) > 3 + 4*int(line[2]):
                    self.widget_per_channel[channel][0].setText(line[-2])
                    self.widget_per_channel[channel][1].setText(line[-1])
                        
        f.close()
        

    def load_gui_values_with_file(self,param_file):
#        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',DIR_PARAMS)
#        param_file = QtWidgets.QFileDialog.getOpenFileName(self, 'Open file',USUAL_DIR)
#        print(param_file)
        with open(param_file,'r') as f:
            lines = f.readlines()
            
            order_channels_to_load = [1,0,2,3,4,5,6,7]
            order_channels_to_load = [1,3,0,2,4,5,6,7] # HARD-CODED ORDER FOR LOADING THE CHANNELS. The first channel to update should be the one where there is the first reference to T0.

#            for channel,line in enumerate(f) :
            for ind_channel in range(8):
                channel = order_channels_to_load[ind_channel]
                print(str(ind_channel) + ") Loading channel " + str(channel))
                
                line = lines[channel]
                #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                line = line.strip().split('\t')
                print("line = ", line)
                print("")

                #### setting invert checkbox 
                if int(line[1]) == 1:
                    self.widget_per_channel[channel][3].setChecked(True)
                    # print(str(line[1]),'invert')
                else:
                    self.widget_per_channel[channel][3].setChecked(False)
                    # print(str(line[1]),'normal')
                ### Set number of pulses
                self.widget_per_channel[channel][5].setText(line[2])
                ### update the pulse data
                for i in range(2*int(line[2])):
                    j = 3
#                    self.widget_per_channel[channel][j+3+i*2].addItem(line[j + i*2]) ##This adds the saved reference to the drop-down menu instead of updating it...
                    combo_box = self.widget_per_channel[channel][j+3+i*2] ##These 3 lines should fix the updating of the schlag timing reference boxes!!!
                    index_to_put = combo_box.findText(line[j + i*2])
                    combo_box.setCurrentIndex(index_to_put)
                    self.widget_per_channel[channel][j+4 + i*2].setText(line[j + 1 + i*2])
                
                ### Set name and offset (if they were saved in the waveform)
                if len(line) >= 4 + 4*int(line[2]):
                    self.widget_per_channel[channel][0].setText(line[-2])
                    self.widget_per_channel[channel][1].setText(line[-1])
                
                # print(len(line))
        
        
        f.close()
         
        # print(param_value_list)
        



    def send_waveform(self):
    

        n_runs = 1
        final_state = []
    
#        n_ticks = len(self.table_pulses[0])
#              
#        #creating random sequence using class Sequence with its the methods setDigital() and setAnalogChannel()
#              
#        for index_channel in range(8):
#            channel_seq = []
# 
#            if self.widget_per_channel[index_channel][3].isChecked():
#                final_state.append(1)
#            else:
#                final_state.append(0)
#
#            for i_time in range(n_ticks):
#                channel_seq.append((1, int(self.table_pulses[index_channel][i_time])))
#                
#            self.parentGui.seq.setDigital(index_channel, channel_seq)
#            


              
        #creating random sequence using class Sequence with its the methods setDigital() and setAnalogChannel()
              
        for index_channel in range(8):
            channel_seq = []
            if self.widget_per_channel[index_channel][3].isChecked():
                final_state.append(index_channel)
                steady = 1
                pulsed = 0
            else:
                steady = 0
                pulsed = 1      


            time_edge_before = 0
            for index_edge,time_edge in enumerate(self.time_edge_array[index_channel]):
                if time_edge!=0:
#                    print(time_edge)
                    if index_edge%2:
                        channel_seq.append((time_edge - time_edge_before, pulsed))
                    else:
                        channel_seq.append((time_edge - time_edge_before, steady))
                        
                time_edge_before = time_edge
                
            channel_seq.append((10,steady))
#            print(channel_seq)
                        
                
            self.parentGui.seq.setDigital(index_channel, channel_seq)
            

#        final_state = []
        final = (0,final_state,1,1)
        final_1 = (final_state, 0.0, 0.0)   ###  最后两位为Analog0和Analog1最终状态, 可以设置在[-1.0, 1.0]之间
        print(final_state)
        self.parentGui.pulser.stream(self.parentGui.seq.getData(), n_runs, final_1)
        print('Pulse Streamer holds sequence in memory: '+ str(self.parentGui.pulser.hasSequence())+'\n')
    
        self.parentGui.pulser.startNow()
        print('Pulse Streamer has finished the sequence: '+str(self.parentGui.pulser.hasFinished())+'\n')

    def write_values(self):
        
        self.table_pulses = self.compute_table_from_gui()
        self.send_waveform()
#        self.save_gui_values()
        self.plot_pulses()
        self.is_ready = True
        
    def compute_table_from_gui(self):
        self.time_edge_array = []

        for index_channel in range(8):
            time_edge_line = []
            for index_edge in range(2*self.nb_pulses_list[index_channel]):
                combo_box = self.widget_per_channel[index_channel][6+2*index_edge]
                delay_LE = self.widget_per_channel[index_channel][7+2*index_edge]
                offset_box = self.widget_per_channel[index_channel][1]
                
                ref = combo_box.currentText()
                delay = int(delay_LE.text())
                offset = int(offset_box.text())
                
                if ref == 'T0':
                    time_edge_line.append(delay+offset)
                else:
                    while ref != 'T0':
                        index_channel_bis = self.label_channel_list.index(ref[0])
                        index_edge_bis = int(ref[1:])
                        combo_box_bis = self.widget_per_channel[index_channel_bis][6+2*index_edge_bis]
                        delay_LE_bis = self.widget_per_channel[index_channel_bis][7+2*index_edge_bis]
                        delay += int(delay_LE_bis.text())
                        ref = combo_box_bis.currentText()
                    time_edge_line.append(delay+offset)
                    
            self.time_edge_array.append(time_edge_line)
        
#        self.time_edge_array = np.asarray(self.time_edge_array)
#        print(self.time_edge_array)
        
        
        flat_list = [item for sublist in self.time_edge_array for item in sublist]
        self.t_max = np.amax(flat_list)+1
#        print(self.t_max)
        self.table_pulses = []        
        for index_channel in range(8):  
            pulse_line = np.zeros(self.time_edge_array[index_channel][0])
            for index_edge in range(2*self.nb_pulses_list[index_channel]-1):
                if (index_edge+1)%2:
#                    print(self.time_edge_array)
#                    print(self.time_edge_array[index_channel][index_edge+1]-self.time_edge_array[index_channel][index_edge])
                    pulse_line = np.append(pulse_line,np.ones(self.time_edge_array[index_channel][index_edge+1]-self.time_edge_array[index_channel][index_edge]))
                else:
                    pulse_line = np.append(pulse_line,np.zeros(self.time_edge_array[index_channel][index_edge+1]-self.time_edge_array[index_channel][index_edge]))
                                    
                    
            pulse_line = np.append(pulse_line,np.zeros(self.t_max - self.time_edge_array[index_channel][index_edge+1]))
            
            if self.widget_per_channel[index_channel][3].isChecked():
                pulse_line = np.logical_not(pulse_line).astype(float)
            self.table_pulses.append(pulse_line)
#            
        self.table_pulses = np.asarray(self.table_pulses)
#        print(self.table_pulses)
        return self.table_pulses

    def change_layout_one_channel(self,index_channel):
        
        for widget in reversed(self.widget_per_channel[index_channel][6:]):
            self.layout_per_channel[index_channel].removeWidget(widget)
            widget.hide()
        self.widget_per_channel[index_channel] = self.widget_per_channel[index_channel][:6]
        
        for index_edge in range(2*self.nb_pulses_list[index_channel]):
            ref_combo_box = combo_ref(self,index_channel,index_edge)
            LE_delay = delay_LE(self,index_channel,index_edge)
            self.layout_per_channel[index_channel].addWidget(ref_combo_box)
            self.layout_per_channel[index_channel].addWidget(LE_delay)
            self.widget_per_channel[index_channel].append(ref_combo_box)
            self.widget_per_channel[index_channel].append(LE_delay)
            
            if index_edge%2:
                self.layout_per_channel[index_channel].addStretch(1)
                
#        self.reset_combo_ref()
                
            
    def reset_combo_ref(self):
        
        self.parameter_loop_comboBox.clear()
        for index_channel in range(8):
            for index_edge in range(2*self.nb_pulses_list[index_channel]):
                self.parameter_loop_comboBox.addItem(self.label_channel_list[index_channel]+str(index_edge))
            self.parameter_loop_comboBox.addItem(self.label_channel_list[index_channel]+" offset")
        
        for index_channel in range(8):
            
            for index_edge in range(2*self.nb_pulses_list[index_channel]):
                combo_box = self.widget_per_channel[index_channel][6+2*index_edge]
                current_text_memory = combo_box.currentText()
                combo_box.clear()
                
                combo_box.addItem("T0")

                
                for index_channel_bis in range(8):
                    for index_edge_bis in range(2*self.nb_pulses_list[index_channel_bis]):
                        combo_box.addItem(self.label_channel_list[index_channel_bis]+str(index_edge_bis))
                        
                index_to_put = combo_box.findText(current_text_memory)
                combo_box.setCurrentIndex(index_to_put)
            
        
    def plot_pulses(self):
        self.canvas_pulses.figure.clf()
        self.time_resolution = int(self.time_resolution_LE.text())
        add_time = 0.05 * self.t_max
        self.ax_pulses = self.fig_pulses.add_subplot(1,1,1)

        
        for i in range(8):
            if self.widget_per_channel[i][3].isChecked():
                pulse_channel = np.ones(int(add_time//self.time_resolution))
                pulse_channel = np.append(pulse_channel,self.table_pulses[i,::self.time_resolution])
                pulse_channel = np.append(pulse_channel,np.ones(int(add_time//self.time_resolution)))
            else:
                pulse_channel = np.zeros(int(add_time//self.time_resolution))
                pulse_channel = np.append(pulse_channel,self.table_pulses[i,::self.time_resolution])
                pulse_channel = np.append(pulse_channel,np.zeros(int(add_time//self.time_resolution)))                
                
            offset_box = self.widget_per_channel[i][1]
            offset = int(offset_box.text())

            time_list_for_plot = np.linspace(-add_time,1.05*self.t_max,len(pulse_channel))
            self.ax_pulses.plot(
                time_list_for_plot - offset,
                i + 0.8*pulse_channel,
                lw = 2,
                color = color_list[i],
                )
                
        self.ax_pulses.set_xlim(-add_time,1.05*self.t_max)
        self.ax_pulses.set_xlabel("Time (ns) without offset")
        self.ax_pulses.set_ylim(-0.2,8.)
        self.ax_pulses.set_yticks([0.5,1.5,2.5,3.5,4.5,5.5,6.5,7.5])
        self.ax_pulses.set_yticklabels(self.label_channel_list)
        self.ax_pulses.tick_params(axis='y', width = 0, labelsize = 'large')
        self.ax_pulses.grid(axis = 'x', linewidth = 1, linestyle = '--')
        
        self.canvas_pulses.draw()
        
        
        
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
        index_gen = self.parameter_loop_comboBox.currentText()
        index_channel = self.label_channel_list.index(index_gen[0])
        index_edge = index_gen[1:]
        float_value = float(value)
        
        if index_edge == " offset":
            self.widget_per_channel[index_channel][1].setText(str(int(float_value)))
        else:
            index_edge = int(index_edge)
            self.widget_per_channel[index_channel][7+2*index_edge].setText(str(int(float_value)))
        self.write_values()
        
        
        
class Nb_pulses_LE(QtWidgets.QLineEdit):
    
    def __init__(self,parent,index_channel):
        QtWidgets.QLineEdit.__init__(self)
        self.parent = parent
        self.index_channel = index_channel
        self.setFixedWidth(25)
        
        self.setText(str(self.parent.nb_pulses_list[self.index_channel]))
        self.textChanged[str].connect(self.change_nb_pulses)
        
    def change_nb_pulses(self,text):
        
        if text:  
            if int(text)!= self.parent.nb_pulses_list[self.index_channel] and int(text)<5:
                self.parent.nb_pulses_list[self.index_channel] = int(text)
                
                self.parent.change_layout_one_channel(self.index_channel)
                self.parent.reset_combo_ref()

class combo_ref(QtWidgets.QComboBox):
    
    def __init__(self,parent,index_channel,index_edge):
        QtWidgets.QComboBox.__init__(self)
        self.parent = parent
        self.index_channel = index_channel
        self.index_edge = index_edge
        

        self.addItem("T0")
        
                    
#        self.activated[str].connect(self.referenceChanged)
        
        self.setCurrentIndex(0)
#    
#    def referenceChanged(self,text):
#        self.onActivatedReference(text)
#        self.parent.sendParamDG()
#        
#    def onActivatedReference(self,text):
#        if text == "T0":
#            self.parent.paramDG[self.line][self.col]=0
#            self.setCurrentIndex(0)
#            
#        else:
#            for j in range(2):    
#                for i in range(8):
#                    if text == self.parent.listeChannels[i]+str(j+1):
#                        self.parent.paramDG[self.line][self.col]=1+8*j+i
#                        if 8*j+i> 8 * (self.indexDG-1) + self.indexChannel:
#                            self.setCurrentIndex(8*j+i)
#                        else:                            
#                            self.setCurrentIndex(8*j+i+1)
                            

class delay_LE(QtWidgets.QLineEdit):
    
    def __init__(self,parent,index_channel,index_edge):
        QtWidgets.QLineEdit.__init__(self)
        self.parent = parent
        self.index_channel = index_channel
        self.index_edge = index_edge
        self.setFixedWidth(75)

        
        self.setText(str(0))
#        self.textChanged[str].connect(self.change_nb_pulses)
#        
#    def change_nb_pulses(self,text):
#        
#        if text:  
#            if int(text)!= self.parent.nb_pulses_list[self.index_channel]:
#                self.parent.nb_pulses_list[self.index_channel] = int(text)
#                
#                self.parent.change_layout_one_channel(index_channel)
#            
#
#                          
            
            
def main():        
    
    app = QtWidgets.QApplication(sys.argv)
    awg_gui = Digital_channel()
    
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