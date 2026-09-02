# -*- coding: utf-8 -*-
# ============================================================
# R8 路径引导（必须放在所有 import 之前，含 sim_bootstrap）
# 把项目根与所有分类目录注册进 sys.path，
# 使裸名 import（DAOControl_1 / generalFunc / sim_bootstrap …）继续生效
#
# P3（t13）：本文件已从 main/ 移至项目根，取代 run.py 作为唯一入口
# （默认模拟模式 SIM_MODE=1；真机显式 SIM_MODE=0）：
#     python ControlExp_v20.py
# R8 _ROOT 修正：文件在根 → 只需一级 dirname（原来是 main/ 下的两级）。
# ============================================================
import sys, os
_ROOT = os.path.dirname(os.path.abspath(__file__))  # P3: 根目录（单级）
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import path_setup  # noqa: E402  注册所有分类目录（ctrl/ 下）
# ============================================================

"""
Created on Fri Oct 15 15:08:54 2021

@author: CHADOQ

A new version of the control software of Chadoq, containing:
    - a Digital and Analog Controller (DAO Control) with the NI Card
    - 2 Delay Generators
    - a Pulse Controller (Schlag Box)
    - the 2 AWG for the Rydberg excitation
    - one AWG for the Rydberg addressing
    - two AWG for the microwave excitations
    - 1 AWG for the single Addressing AOM (optional)
    - the Vector Signal Generator (VSG) (coded by Cheng Chen).

In v9:
- add option to load and update all parameters at once.
- add button for "Ok + Stop + Write + Start".
- add a name and an offset value for all channels of the Schlag Box.
(by Bastien Gely and Gabriel Emperauger)

Added option: scan selected ROIs (by Mu Qiao and Gabriel Emperauger), NOT CHECKED YET.

Cheng: there are some comments marked by "TO COME BACK" need to be checked in the future when we have the device.
实验参数保存位置为硬编码路径'D:/Control_exp/expParams'
"""

from PyQt5 import QtGui, QtCore, QtWidgets
from PyQt5.QtGui import QFont

# ============================================================
# sim-mode bootstrap（t2 v5：enable_all 一次开全）
# 覆盖范围：ControlExp_v20.py line 88 + ThreadRunExperiment16
# line 10/12/16 三个 import 点（其他 50+ import pyvisa/serial 的
# 模块因 v20 顶部注释未启用，无需覆盖）
# ============================================================
_SIM_MODE = os.environ.get("SIM_MODE", "1") == "1"  # 默认模拟模式（上线时改回 "0" 或显式 SIM_MODE=0）
if _SIM_MODE:
    from ctrl.sim.sim_bootstrap import enable_all
    enable_all(force=True)
    # t45 C6: DeviceWindow 仅在 sim 模式下加载（真机零影响）
    from ctrl.gui.device_window import DeviceOverviewWindow
    # t53 P4a: DevicePage 设备块页（P1-P3 肢体块体系）——sim 加载，与表格视图可切换
    from ctrl.gui.device_page import DevicePage
    # t76 W2: VSG 独立页完整 UI（老面板布局搬运 + 动作全走 bridge）——sim 分支装配，
    # 真机 tab_VSG 维持现状（旧直连面板路径不实例化，真机零影响）
    from ctrl.gui.widgets.vsg_page_ui import VSGPageUI
    # t88 S4: AWG 独立页完整 UI（VSG 同构）——sim 分支装配，真机零影响
    from ctrl.gui.widgets.awg_page_ui import AWGPageUI
import PyDAQmx  # 统一符号：sim 模式 = fake, 硬件模式 = nidaqmx 兼容层
# import nidaqmx as PyDAQmx  # 保留作 fallback 注释

import numpy as np
import time
import socket
import json
import pickle

# import DAOControl
# import WindowAddLoops8 as WindowAddLoops 
# import WindowAddInstruments6 as WindowAddInstruments
# import WindowCalibrations_v2 as WindowCalibrations
# import ThreadRunExperiment10 as ThreadRunExperiment
# import CountIterations
# import DialogExpName

# import DAOControl_Cheng as DAOControl
import DAOControl_1 as DAOControl
import WindowDelayGenerator_v2_Cheng as WindowDelayGenerator
# import WindowAddLoops9_kj as WindowAddLoops 
# import WindowAddLoops10_Le as WindowAddLoops 
# import WindowAddLoops11_Le_withelectrode as WindowAddLoops 
# import WindowAddInstruments7_kj1 as WindowAddInstruments
# import WindowAddInstruments8_kj1_withelectrode as WindowAddInstruments
# import WindowCalibrations_v2_Cheng as WindowCalibrations
# import ThreadRunExperiment11_Cheng as ThreadRunExperiment
# import ThreadRunExperiment14_Le_KJ_Chen as ThreadRunExperiment
# import ThreadRunExperiment15_Le as ThreadRunExperiment
# import ThreadRunExperiment16_Le_withelectrode as ThreadRunExperiment
import CountIterations_Cheng as CountIterations
import DialogExpName_Cheng as DialogExpName

#import WindowAWG as WindowAWG
# import WindowAWG_with_Siglent_Cheng as WindowAWG
# import AWG_AOM_Addressing_Cheng as AWG_AOM_Addressing
# import AWG_AOM_Addressing_Cheng_1 as AWG_AOM_Addressing
# import AWG_singleAddressing_Cheng as AWG_singleAddressing
# import AWG_singleAddressing_250MHz_Cheng as AWG_singleAddressing_250MHz
# import AWG_SP_MW_Cheng as AWG_SP_MW
# import AWG_SP_MW_DC_Cheng as AWG_SP_MW_DC
# import AWG_PD_MW_Cheng as AWG_PD_MW
#import AWG_ionization as AWG_ionization
# import VSG_SMM100A_Widget_Cheng as VSG_SMM100A_Widget
# import VSG_SMM100A_Tab_Cheng as VSG_SMM100A_Tab
# import VSG_SinolinkSLVS44A_Tab_Le as VSG_SinolinkSLVS44A_Tab
# import VSG_SinolinkSLVS44A_Tab_Le_v1 as VSG_Tab
# import VSG_KSWVSG02_Tab_guo_kj as VSG_Tab
# import WindowSchlag_Cheng as WindowSchlag

import generalFunc
import pandas as pd
import platform
if platform.system() == 'Windows':
    import win32file
    import win32con
import serial

# t33 B: 框架常量从 gui.config 读取（config.json + ENV 覆盖 + 默认值兜底）
from ctrl.gui.config import cfg as _cfg

#Directory where the sequences are stored
DIR_SEQUENCES = _cfg.path("dir_sequences")
#Directory where the information (number of iterations, SuperLoop parameters) are stored
#in the Exp Control computer, and where the Detektor program will look for them
DIR_INFO_EXCHANGE = _cfg.DIR_INFO_EXCHANGE
# 实验数据网络存储根（GUI DialogExpName 用）
NETWORK_STORAGE_ROOT = _cfg.NETWORK_STORAGE_ROOT
CRAB_DIR = 'D://CondeTrol/CondeTrol_Desktop/RedCRAB_Client_v1.1.3_CNRS/pulse_fom'  # [HW-ONLY] 外部绝对路径，不迁移

# Characteristics of the Arduino for synchronization of the experimental sequence with Detektor
ARDUINO_PORT = _cfg.ARDUINO_PORT  # from config.json / GUI_DIR_ARDUINO_PORT env
ARDUINO_BAUD_RATE = _cfg.ARDUINO_BAUD_RATE
TIME_OUT = 0 # maximal time for reading (in s)


def savefile2D(filename,data):
    '''
    Save the data list as
        data[0][0]  data[0][1]   data[0][2] ...
        data[1][0]  data[1][1]   data[1][2] ...

     all tab-separated
    '''
    filename += '.txt'
    with open(filename, 'w') as f :
        for line in data :
            msg = ''
            firstWord = True
            for word in line :
                if firstWord :
                    msg += str(word)
                    firstWord = False
                else :
                    msg += '\t' + str(word)
            msg += '\n'
            f.write(msg)
    f.close()
        
def loadfile2D(filename):
    '''
    Load the data which are in a 2D array in the file into a list
    '''
    filename += '.txt'
    data_list = []
    with open(filename,'r') as f:
        #Get the datas
        for line in f :
            #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
            data_list.append(line.strip().split('\t'))
    f.close()

    return data_list
    
def loadfile1D(filename):
    '''
    Load the data which are in a 1D array in the file into a list
    '''
    filename += '.txt'
    data_list = []
    with open(filename,'r') as f:
        line = f.readline()
        data_list.append(line.split('\t')) 
    f.close()

    return data_list

def writeDigitalData (nlines, nsteps, time_instruction,invertchart,samp_per_step_table):
    '''
    Create a 1d-array to be send to the digital NI card.

        [DIO A0_t0, DIO A0_t1, ... DIO A0_tf, DIO A1_t0, ..., DIO A1_tf, ..., DIO C7_tf]

    Each time step correspond to 1 us. 
    '''
    #Create the 1d-lists
    data=[]    

    for line in range(nlines):
        for step in range(nsteps):
            #Get the invert boolean (=1 if the invert box is checked in GUI)
            invert_bool = invertchart[0][line]
            
            #Get the digital booelan (=1 is the digital box is high = colored in GUI)
            digital_bool = time_instruction[line+1][step]
            
            #Invert the logic if invert_bool=True=1
            digital_bool = (digital_bool + invert_bool)%2      
            
            #Write the digital bool as many time as microsecond in the step
            data += [digital_bool]*samp_per_step_table[step]
        
    return data
    
def writeAnalogData(nbChannelsAO, nbSteps, timeInstructionAO, samp_per_step_table):
    '''
    Create a 1d-array to be send to the analog NI card.

        [AO0_t0, AO0_t1, ... AO0_tf, AO1_t0, ..., AO1_tf, ..., AO7_tf]

    Each time step correspond to 2 us !
    The rate of the analog card is half the one of the digital card
    
    For each channel :
        a) We first create a dataIntermediate based on a 1us timebase (digital timebase)
        b) Then take only half the values (the even index ones) to have a 2us timebase
    '''
    data = []   

    for i in range(nbChannelsAO):
        #a) first create the 1us timebase dataIntermediate line for one channel       
        
        for j in range(nbSteps):
            #We have to distiguish two cases:
            
            # 1) The analog value has not changed compared to the previous step.
            # The output is then constant
            if timeInstructionAO[i][j]==timeInstructionAO[i][(j-1)%nbSteps]:#modulo nbSteps for the edge case j=0          
                data+= [timeInstructionAO[i][j]]*samp_per_step_table[j]
                
            # 2) The value has changed, then the output evolves linearly from the previous
            # value to the actual one.
            else:                
                for k in range(samp_per_step_table[j]):
                    time = float(k) / float(samp_per_step_table[j])
                    init_value = timeInstructionAO[i][(j-1)%nbSteps]
                    final_value = timeInstructionAO[i][j]
                    data += [init_value + (final_value-init_value)* time]
        
       
    return data



class AnaconThread(QtCore.QThread):   
    value_signal = QtCore.pyqtSignal(str)
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        #ExpControl window is the parent
        self.parent = parent
#        self.memory = '2.0'
        self.filename = DIR_INFO_EXCHANGE + '/Done.dat'
       
    def __del__(self):
        try:
            if self.f:
                self.f.close()
            self.wait()
        except RuntimeError:
            # 解释器退出时 Qt/C++ 对象可能已销毁（无害噪音）
            pass
        
    def run(self):
        while self.parent.perform_AnaconThread == True :
            time.sleep(0.5)
            with open(self.filename,'r') as self.f:
                for line in self.f :
#                    print('OKThread')
#                    print(line)
                    line = line.strip().split('\t')
                    value = line[0]
#                    print(value)
                    if int(value) == 1:
#                        print('OKone')
                        self.value_signal.emit(value)
#                        self.memory = value
                self.f.close()
#        self.terminate()        



class ExternalComDetektor(QtCore.QThread):
    '''
    Communicate with Controller python programs
    Composed of two sockets allowing communication in the two directions (receiver/sender)
    '''    
    messageFromDetektorSignal = QtCore.pyqtSignal(str)
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        self.parent = parent
        self.run_thread = True
        self.receiver_initialized = False
        self.sender_initialized = False
        self.slicing = 4080
        self.message = ""
        
        self.init_sockets()
        
        self.parent.writeToDetektorSignal.connect(self.send_message)
        
        
    def __del__(self):
        self.wait()

    def init_sockets(self):
        #Receiver part
        self.receiver_socket = socket.socket()
        self.receiver_socket.settimeout(1)
        self.HOST_r = _cfg.network("contexp_receiver_host")  # t33 B: from config
        self.PORT_r = 10025
        self.receiver_socket.bind((self.HOST_r,self.PORT_r))
        self.receiver_socket.listen()
        
        #Sender part
        self.sender_socket = socket.socket()
        self.HOST_s = _cfg.network("contexp_sender_host")   # t33 B: from config
        self.PORT_s = 10013
        

    def try_connect_receiver(self):
        # print("Try receiver connection")
        try:
            self.client, addr = self.receiver_socket.accept()
            self.receiver_socket.setblocking(0)
            self.client.settimeout(0.5)
            print ("Detektor connected",addr)
            self.receiver_initialized = True
        except:
            pass
    
    def try_connect_sender(self):
        # print("Try sender connection")
        try:
            self.sender_socket.connect((self.HOST_s,self.PORT_s))
            self.sender_initialized = True
        except:
            pass
    
    def send_message(self,content):
        """
        Send a sliced message to keep the size of packets smaller enough to be read
        """
        if self.sender_initialized:
            N = int(np.ceil(len(content)/self.slicing))
            for i in range(N):
                content_slice = content[i*self.slicing:(i+1)*self.slicing]
                if i != N-1:
                    content_slice += "sliced"
                self.sender_socket.send(content_slice.encode())
                time.sleep(0.04)
        else:
            print("Socket not connected")
    
    def run(self):
        
        while self.run_thread:
            if not self.receiver_initialized: #If receiver not connected, try to connect
                time.sleep(0.1)
                self.try_connect_receiver()
                
            else:
                time.sleep(0.001)
                try:
                    content = self.client.recv(4096).decode()
                    if content[-6:] == "sliced":
                        self.message += content[:-6]
                    else:
                        self.message += content
                        self.messageFromDetektorSignal.emit(self.message)
                        self.message = ""
                except Exception as e:
                    if str(e) != "timed out":
                        self.receiver_initialized = False
                        self.sender_initialized = False
                        self.init_sockets()
                        print ("Detektor disconnected")

            if not self.sender_initialized: #If sender not connected, try to connect
                time.sleep(0.1)
                self.try_connect_sender()




class CalibrationThread(QtCore.QThread):   
    calibration_start_signal = QtCore.pyqtSignal(str)
    calibration_load_signal = QtCore.pyqtSignal(str)
    calibration_stop_signal = QtCore.pyqtSignal(str)    

    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        #ExpControl window is the parent
        self.parent = parent
        self.filename = DIR_INFO_EXCHANGE + '/TalkToCondeTrol.dat'
        generalFunc.save(self.filename,[[0]], header = None) #Init the text file at 0 (do nothing)
       
    def __del__(self):
        try:
            if self.f:
                self.f.close()
            self.wait()
        except RuntimeError:
            # 解释器退出时 Qt/C++ 对象可能已销毁（无害噪音）
            pass
        
    def run(self):
        while True:
            time.sleep(0.5)
            with open(self.filename,'r') as self.f:
                for line in self.f :
                    line = line.strip().split('\t')
                    value = line[0]
                    
                    if int(value) == 4: #Detektor is asking to start loading a calibration sequence
                        print("Successfully read: value "+str(value)+" in "+self.filename)
                        exp_current_step = line[1]                        
                        self.calibration_start_signal.emit(exp_current_step)
                        generalFunc.save(self.filename,[[0]], header = None)
                        
                    if int(value) == 2: #Detektor has finished a calibration and is asking for loading the next one
                        print("Successfully read: value "+str(value)+" in "+self.filename)
                        exp_current_step = line[1]
                        self.calibration_load_signal.emit(exp_current_step)
                        generalFunc.save(self.filename,[[0]], header = None)
                        
                    if int(value) == 3: #Detektor is asking to stop the curent calibration and to reload the main sequence
                        print("Successfully read: value "+str(value)+" in "+self.filename)
                        exp_current_step = line[1]
                        self.calibration_stop_signal.emit(exp_current_step)
                        generalFunc.save(self.filename,[[0]], header = None)
                    
                self.f.close()
#        self.terminate()    



#class CrabThread(QtCore.QThread):
#    
#    new_crab_signal = QtCore.pyqtSignal(str)
#    def __init__(self,parent):
#        QtCore.QThread.__init__(self)
#        #ExpControl window is the parent
#        self.parent = parent
#        self.memory = '2.0'
#       
#    def __del__(self):
#        self.wait()
#        
#    def run(self):
#
#        while self.parent.perform_CrabThread == True :
#            data_list = []
##            print('threadlaunch')
#            time.sleep(0.5)
#            with open(CRAB_DIR + '/pulse_1.txt','r') as f:
##                print('OK open')
#                for line in f :
#                    data_list.append(line.strip().split('\t'))
##                    print(line)
#                    value = line[0]
##                    print(value)
#                if data_list != self.memory:
#                    print('OK if')
#                    print(data_list)
#                    self.new_crab_signal.emit(value)
#                    print('signal')
#                    self.memory = data_list
#                    print('memory')
                        

class CrabThread(QtCore.QThread):
    '''
    Monitors a chosen file for changes and returns a signal with the new text added to the file
    '''
    new_crab_signal = QtCore.pyqtSignal(str)
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        self.file_to_watch = os.path.normpath(CRAB_DIR + '/pulse_1.txt')
        self.path_to_watch = os.path.normpath(CRAB_DIR)
        self.data_file = None
        self.buffer=""
        self.parent = parent

    def __del__(self):
        try:
            if self.data_file:
                self.data_file.close()
            self.wait()
        except RuntimeError:
            # 解释器退出时 Qt/C++ 对象可能已销毁（无害噪音）
            pass


    def setting(self):
        '''
        self.path_to_watch : look at the current directory
        file_to_watch : look for changes to a file
        '''
        FILE_LIST_DIRECTORY = 0x0001
        self.hDir = win32file.CreateFile (
          self.path_to_watch,
          FILE_LIST_DIRECTORY,
          win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
          None,
          win32con.OPEN_EXISTING,
          win32con.FILE_FLAG_BACKUP_SEMANTICS,
          None
        )

    def run(self):

        self.setting()
        self.is_running = True
        

        with open(self.file_to_watch, "r") as self.data_file:
            # Throw away any existing log data
            self.data_file.read()

            #WE ENTER HERE OUR THREAD INFINITE LOOP
            # Wait for new data and call ProcessNewData for each new chunk that's written
            while self.is_running:
                # Wait for a change to occur
                results = win32file.ReadDirectoryChangesW(
                  self.hDir,
                  1024,
                  False,
                  win32con.FILE_NOTIFY_CHANGE_LAST_WRITE,
                  None,
                  None
                 )

                # For each change, check to see if it's updating the file we're interested in
                for action, file in results:
                  full_filename = os.path.normpath(os.path.join(self.path_to_watch, file))
                  
                  #if the updating file is the one we are watching
                  #update the data 
                  if full_filename == self.file_to_watch:
                      value = 1
                      self.new_crab_signal.emit(str(value))
#                      try : 
#                          changedText = self.data_file.read()
#                          changedText = self.buffer + changedText
#                      except : 
#                          pass
#                      self.buffer = ""
#                      if changedText != "":
#                         listText=changedText.splitlines(True)
#                         for element in listText:
#                             #send the data as soon as a full line has been received
#                             if element[-1]=="\n":
#                                 ### send signal to main thread that data was acquired
#                                 self.emit( QtCore.SIGNAL('packetReceived(PyQt_PyObject)'), element[:-1])
#                             else:
#                                 self.buffer += element
                         

        self.data_file.close()
        self.data_file = []
        self.terminate()





class ExternalComPixelPerfect(QtCore.QThread):
    '''
    Communicate with PixelPerfect python programs
    Composed of two sockets allowing communication in the two directions (receiver/sender)
    '''    
    messageFromPixelPerfectSignal = QtCore.pyqtSignal(str)
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        self.parent = parent
        self.run_thread = True
        self.receiver_initialized = False
        self.sender_initialized = False
        self.slicing = 4080
        self.message = ""
        
        self.init_sockets()
        
        self.parent.writeToPixelPerfectSignal.connect(self.send_message)
        
        
    def __del__(self):
        self.wait()

    def init_sockets(self):
        #Receiver part
        self.receiver_socket = socket.socket()
        self.receiver_socket.settimeout(1)
        self.HOST_r = _cfg.network("contexp_receiver_host")  # t33 B: from config
        self.PORT_r = 10085
        self.receiver_socket.bind((self.HOST_r,self.PORT_r))
        self.receiver_socket.listen()
        
        #Sender part
        self.sender_socket = socket.socket()
        self.HOST_s = _cfg.network("contexp_sender_host")   # t33 B: from config
        self.PORT_s = 10080
        

    def try_connect_receiver(self):
        # print("Try receiver connection")
        try:
            self.client, addr = self.receiver_socket.accept()
            self.receiver_socket.setblocking(0)
            self.client.settimeout(0.5)
            print ("Pixel Perfect connected",addr)
            self.receiver_initialized = True
        except:
            pass
    
    def try_connect_sender(self):
        # print("Try sender connection")
        try:
            self.sender_socket.connect((self.HOST_s,self.PORT_s))
            self.sender_initialized = True
        except:
            pass
    
    def send_message(self,content):
        """
        Send a sliced message to keep the size of packets smaller enough to be read
        """
        if self.sender_initialized:
            N = int(np.ceil(len(content)/self.slicing))
            for i in range(N):
                content_slice = content[i*self.slicing:(i+1)*self.slicing]
                if i != N-1:
                    content_slice += "sliced"
                self.sender_socket.send(content_slice.encode())
                time.sleep(0.04)
        else:
            print("Socket not connected")
    
    def run(self):
        
        while self.run_thread:
            if not self.receiver_initialized: #If receiver not connected, try to connect
                time.sleep(0.1)
                self.try_connect_receiver()
                
            else:
                time.sleep(0.001)
                try:
                    content = self.client.recv(4096).decode()
                    if content[-6:] == "sliced":
                        self.message += content[:-6]
                    else:
                        self.message += content
                        self.messageFromPixelPerfectSignal.emit(self.message)
                        self.message = ""
                except Exception as e:
                    if str(e) != "timed out":
                        self.receiver_initialized = False
                        self.sender_initialized = False
                        self.init_sockets()
                        print ("Pixel Perfect disconnected")

            if not self.sender_initialized: #If sender not connected, try to connect
                time.sleep(0.1)
                self.try_connect_sender()





# =============================================================================
# R30 Null Object 模式（紧急模拟模式 GUI 加固）
# -----------------------------------------------------------------------------
# 用户在 py310 下 SIM_MODE=1 打开主界面后点按钮连续撞崩
# (`AttributeError: 'ExpControl' object has no attribute 'schlagWindow'` 等等)，
# 因为 sim 模式注释了 initTab_Schlag/Loops/Instruments/AWG/Calibrations/VSG，
# self.xxxWindow* 这 ~250 处引用大多数会 AttributeError。
#
# 队长已在 baf3ddd 给 restartExperiment 加 hasattr 守卫，**但全文件 250 处引用
# 不可能逐个加守卫**。本处用 Null Object 模式一劳永逸：
#   1) _NullWindow 任何属性/方法调用都安全 no-op
#   2) ExpControl.__getattr__ 在 sim 模式下对白名单内的名字返回 _NullWindow
#   3) L832-836 的 None 占位（runningThread / taskDO*/calibrationsWindow）
#      保持不动——它们是"显式 None"且有 is not None 守卫，__getattr__ 不接管
#   4) hasattr 语义变化：hasattr(self,'schlagWindow') 在 sim 模式返回 True
#      → 队长热修的 hasattr 守卫会走"存在"分支 → 调 _NullWindow 方法 → no-op，
#      与原意图（跳过）不同但同样安全
# =============================================================================
class _NullWindow:
    """sim 模式占位：任何属性访问/方法调用都安全 no-op。"""

    def __getattr__(self, name):  # noqa: D401  任何属性链
        if name.startswith("_") and name not in ("__bool__", "__call__", "__iter__", "__len__"):
            # dunder/单下划线属性抛 AttributeError，避免干扰 pickle / copy 等
            raise AttributeError(name)
        return _NullWindow()

    def __call__(self, *a, **kw):  # 任何方法调用
        return None

    def __bool__(self):  # if window: 类守卫 → False
        return False

    def __iter__(self):  # for x in window: → 空迭代
        return iter(())

    def __len__(self):  # len(window) → 0
        return 0

    def __getitem__(self, key):  # window[0] → _NullWindow
        return _NullWindow()

    def __setitem__(self, key, value):  # window[0]=x → no-op
        return None

    def __contains__(self, item):  # x in window → False
        return False

    def __eq__(self, other):  # window == None → True（兼容 None 比较）
        return other is None or isinstance(other, _NullWindow)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):  # 可哈希（与 None 同 hash）
        return hash(None)

    def __repr__(self):
        return "<_NullWindow (sim-mode placeholder)>"

    def __str__(self):
        return ""


# sim 模式占位的属性白名单（被 __getattr__ 接管 → _NullWindow）
_SIM_WINDOW_ATTRS = frozenset({
    # initTab_* 注释掉的窗口（按报告 P1.1 配对注释，sim 模式不创建）
    "schlagWindow",
    "addLoopsWindow",
    "addInstrumentsWindow",
    "calibrationsWindow",
    "awgWindow",
    "awgWindow_addressing",
    "awgWindow_ionization",
    "awgWindow_PD",
    "awgWindow_singleAddressing",
    "awgWindow_singleAddressing_250MHz",
    "awgWindow_SP",
    "awgWindow_SP_DC",
    "awgWindow_VSG",
    "delayGeneratorWindow",
    # 线程类（sim 模式不启动）
    "Calibration_Thread",
    # 下面这些在 L832-836 显式置 None（hasattr False），__getattr__ 不会触发；
    # 为求稳健仍加进白名单——以防未来删占位行时 sim 模式不崩
    "runningThread",
    "taskDO1",
    "taskDO2",
    "taskAO",
})

_NULL = _NullWindow()  # 共享单例（无状态，安全）


class ExpControl(QtWidgets.QWidget):
    '''
    Main Class of the GUI. It contents the save and load buttons,
    the thread to run experiments, the counters for iterations and superLoops
    and the ControlDAO class
    '''
    
    #signal which is sent to the ExperimentThread to trigger a "stop clock"
    #and know how long an experiment is
    start_time_signal = QtCore.pyqtSignal(float)
    writeToDetektorSignal = QtCore.pyqtSignal(str)
    writeToPixelPerfectSignal = QtCore.pyqtSignal(str)

    def __getattr__(self, name):
        """R30: sim 模式 Null Object 兜底（仅白名单内名字 → _NullWindow）。

        - dunder 抛 AttributeError，避免干扰 pickle / copy / Qt 内部。
        - 硬件模式（_SIM_MODE=False）按原行为抛 AttributeError。
        - 白名单外的属性也抛 AttributeError（保持原有报错语义）。
        - L832-836 显式置 None 的属性（runningThread/taskDO*/calibrationsWindow）
          不走 __getattr__：__dict__ 直接命中 None，is not None 守卫照常工作。
        """
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        if _SIM_MODE and name in _SIM_WINDOW_ATTRS:
            return _NULL
        raise AttributeError(
            f"{type(self).__name__!r} object has no attribute {name!r}"
        )

    def __init__(self,parent) :

        self.parent = parent

        QtWidgets.QWidget.__init__(self)
        #We define here some variables. Some of them will be modified in the 
        #other parts of the program
        
        
        #self.setFixedSize(2000, 800)#fixed size for checking the bug

        # 设置主窗口最小尺寸
        '''
        20250817阮乐：设置画布最小尺寸之后，其大小即稳定下来了
        '''
        self.setMinimumSize(1200, 800)  # 宽1200px，高800px
        # 可选：设置最大尺寸（限制窗口不能无限放大）
        # self.setMaximumSize(1600, 1000)
        


        self.AnaconFlag = False
        self.perform_AnaconThread = False
        self.Anacontek_thread = AnaconThread(self)        
        # self.connect(self.Anacontek_thread,QtCore.SIGNAL("finished()"),self.AnaconDone)
        self.Anacontek_thread.finished.connect(self.AnaconDone)
        
        self.Anacontek_thread.value_signal.connect(self.Anaconpretek)  
        self.perform_CrabThread = False
        self.Crab_thread = CrabThread(self)
        # self.connect(self.Crab_thread,QtCore.SIGNAL("finished()"),self.CrabDone)
        self.Crab_thread.finished.connect(self.CrabDone)
        self.Crab_thread.new_crab_signal.connect(self.Anacontek)
        
        # hardware-specific worker startup disabled for this non-lab host
        # Init calibration thread
        # self.Calibration_Thread = CalibrationThread(self)
        # self.Calibration_Thread.start()
        
        # Init communication with Detektor
        # self.externalcomDetektor = ExternalComDetektor(self)
        # self.externalcomDetektor.start()
        # self.externalcomDetektor.messageFromDetektorSignal.connect(self.messageFromDetektorReceived)
        
        # Init communication with Pixel perfect
        # self.externalcomPixelPerfect = ExternalComPixelPerfect(self)
        # self.externalcomPixelPerfect.start()
        # self.externalcomPixelPerfect.messageFromPixelPerfectSignal.connect(self.messageFromPixelPerfectReceived)
        
        self.coeff_feedback_amplitude_addressing_PhotoDiode = 1.0
        self.bool_feedback_amplitude_addressing_PhotoDiode = False

        self.coeff_feedback_amplitude_singleaddressing_PhotoDiode = 1.0
        self.bool_feedback_amplitude_singleaddressing_PhotoDiode = False

        self.nbChannelsDO = 24 #Number of Digital output channels (fixed)
        self.nbSteps = 21 #Number of Steps
        self.nbChannelsAO = 8 #Number of Analog output channels (fixed)
        self.time_resolution = 1
        
        #Array containing the actions names operated by DO channnels
        self.labelActionDOChart = np.asarray([["Action"]*self.nbChannelsDO],dtype = (np.str_,25))
        
        #Array containing the steps names
        self.labelStepDAOChart = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        
        #The first row of this array contains the duration in µs of the steps
        #The other rows (one for each DO Channel) contain the state (up or down,
        #which is 1 or 0) of the DO Channel for each step 
        self.timeInstructionDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        
        #For each DO channel, if the value of this array is 1, the logic is inverted
        #which means 1 in timeInstructionDO would correspond to the down state
        self.invertDOChart = np.zeros((1,self.nbChannelsDO),dtype = int)
        
        #Array containing the actions names operated by AO channnels
        self.labelActionAOChart = np.asarray([["Action"]*self.nbChannelsAO],dtype = (np.str_,25))
        
        #This array contains for each AO channel (rows) the output analog value
        #for each step (columns)
        self.timeInstructionAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        
        #To check if any array has changed, to rewrite tasks on NI Cards if needed
        # These memory arrays will be compared to the regular ones in the function
        # get_task_changes
        self.nbSteps_memory = 0
        self.duration_steps_memory = np.zeros((1,self.nbSteps), dtype = int)
        self.digital_value_memory = np.zeros((self.nbChannelsDO,self.nbSteps), dtype = int)
        self.analog_value_memory = np.zeros((self.nbChannelsAO,self.nbSteps), dtype = float)
        self.inversion_memory = np.zeros((1,self.nbChannelsDO), dtype = int)
        self.time_resolution_memory = self.time_resolution

        
        
        #==============================================================================
        #  Loops
        #==============================================================================
        # variables linked to the SuperLoop operation
        # paramSL is a list of lists, each list for one SuperLoop (possibility to do
        # nested SuperLoops). One list contains eigth varaiables:
        # 1) the key_parameter (a string to define which parameter changes)
        # 2) the step index
        # 3) the channel index
        # 4) the scale (type = string)
        # 5) the direction (unless the scale is "at will" hence the 5th is the list
        #   of values taken by the parameter during its loop)
        # 6) the start value
        # 7) the step value
        # 8) the number of steps
        # paramSL is created in the AddLoopsWindow, while filling the GUI
        self.paramSL = []
        self.despacito_list = []
        #list_params_SL is also a list of lists, each list for one SuperLoop
        # one list contains five variables. 
        # 1) the key_parameter
        # 2) the step index
        # 3) the channel index
        # 4) the number of steps
        # 5) the list of values the parameter is going to take during the loop.
        # list_params_SL is created in the AddLoopsWindow, function create_list_params_SL
        self.list_params_SL = []
        #SLUsed is a boolean to say if we are using SuperLoops or not
        self.SLUsed = False
        #SLPanelCreatedFlag is a boolean to know if the SLPanel (widget that counts 
        #SL Iterations, from CountIterations.py) has been created (allow a better
        # GUI management)
        self.SLPanelCreatedFlag = 0
        
        #==============================================================================
        #   Instruments
        #==============================================================================
        # variables linked to the use of instruments (Microwave Generator, EOM blue frequency etc.) 
        # paramInstru is a list of list, each list for one instrument.
        #Each list contains two parameters
        # 1) the key_instrument, type = str, which describes the instrument controlled.
        # 2) the frequency we want to set for the instrument. 
        self.paramInstru = []
        
        
        
        
        #==============================================================================
        #   Delay Generator
        #==============================================================================
        
        #FAUX!!!
        # paramDG contains 32 elements, for each of the 16 channels of the Delay
        # Generator, we have to precise the reference (even index) and the delay (odd index) 
        self.paramDG = np.asarray([['0']*6]*8,dtype = (np.str_,25))    
        
        
        # sim-mode 下恢复正式版中心线程链路（hardware mode 跳过）
        if not _SIM_MODE:
            self.creationThread()
        self.creationInterface()
        # self.show()
        self.showMaximized()
        if not _SIM_MODE:
            self.initialize_NIcards()### TO COME BACK
        # sim-mode 占位（R30：显式置 _NullWindow 而非 None，
        # 避免 self.xxx.method() 在 init 占位 None 上 .method 崩溃。
        # 原 L943-947 用 None 让 hasattr 兜底永远 False，但 .method() 仍崩。
        # 改为 _NullWindow 后 hasattr 永远 True，.method() 走 Null Object 链
        # 安全 no-op。注意：L2842 `if not _SIM_MODE and self.runningThread
        # is not None` 在 sim 模式被 `not _SIM_MODE` 短路，安全性不受影响；
        # L3116 finally 也有 `if not _SIM_MODE:` 守卫，亦安全。）
        if _SIM_MODE:
            self.runningThread = _NULL
            self.taskDO1 = _NULL
            self.taskDO2 = _NULL
            self.taskAO = _NULL
            self.calibrationsWindow = _NULL
            # R30: dirname 类路径属性也设占位——原代码 L948 注释了
            # self.open_latest_sequence()，导致 sim 模式无 dirname，
            # saveSequence/loadSequence/writeSequence 即崩。给个临时目录占位
            # 让方法能继续走（与用户已点开目录的状态一致；smoke/真机均可
            # 后续被真实 dirname 覆盖）。
            import tempfile as _tf
            _sim_tmpdir = _tf.mkdtemp(prefix="expcontrol_sim_")
            self.dirname = _sim_tmpdir
            self.dirnameforAWG = _sim_tmpdir
            self.dirnameforCalib = _sim_tmpdir
#        self.open_latest_sequence()
        
        
    
#TO COME BACK
#######################################################################################################################################################
        #==============================================================================
        # Open the Arduino for synchronization of the experimental sequence with Detektor program
        #==============================================================================
        try:
            # connect to the Arduino
            self.synchroArduino = serial.Serial(ARDUINO_PORT, ARDUINO_BAUD_RATE, timeout=TIME_OUT)
            time.sleep(1) # let a bit of time for initialization of the Arduino (reset and setup function)
            
            #Ensure the serial port to arduino is empty of messages to keep synchronisation OK
            self.synchroArduino.reset_input_buffer() # self.synchroArduino.flushInput() # old version
            self.synchroArduino.reset_output_buffer() # self.synchroArduino.flushOutput() # old version
        except:
            print("COULD NOT OPEN THE SYNCHRONIZATION ARDUINO ON THE SERIAL PORT: "+ARDUINO_PORT+" !!!\n")
            # raise
            pass
        # t2: sim-mode / Arduino 未连 — synchroArduino 可能是 None 或无此属性
        # 占位确保 hasattr 永远成立
        if not hasattr(self, 'synchroArduino') or self.synchroArduino is None:
            self.synchroArduino = None
        
        '''
        //Arduino with the code in Synchronization_trigger_Arduino.ino
        //located in \\Dropbox\\CHADOQ\\CondeTrol\\2020\\Synchronization_trigger_Arduino
        
        // A program for the Arduino in the box "SYNCHRONIZATION OF EXPERIMENTAL SEQUENCE"
        // The role of this Arduino is to make the link between Condetrol and Detektor.
        // It receives a message from Condetrol at the end of each iteration and sends a trigger pulse to another Arduino (the one in the "CAMERA TRIGGER" box),
        // which sends a message to Detektor to inform that Condetrol has finished its iteration.
        
        int command;
        
        void setup() {
          // put your setup code here, to run once:
          // initialize serial communication
          Serial.begin(115200);
          pinMode(5, OUTPUT);  // the output of a dummy trigger signal
        }
        
        
        void loop() {
          // put your main code here, to run repeatedly:
        
          while (Serial.available() > 0) {
            // read the incoming byte:
            command = Serial.read();
        
            switch (command) {
              case 114 : // 'r' ascii code
                // send a TTL signal with duration 10ms on port 5
                digitalWrite(5, HIGH);
                delayMicroseconds(10000);
                digitalWrite(5, LOW);
            }
          }
        }
        '''
#######################################################################################################################################################



    def creationThread(self):
        '''
        Thread : 
        
        the runningThread is the thread to perform experiments (set the instruments 
        to the right values, change the experimental settings or rewrite the 
        experimental sequence on the NI if needed at each SuperLoop Iterations..)
        while the GUI is still active (not freezing)
        
        The running thread is counting each experimental Iterations and SL Iterations. To
        update the value of the progress bar on the GUI, we cannot do it from the thread
        that is why the thread is sending signals to the GUI to make it modify the
        progress bars it contains. The signals are created in the thread (before the
        __init__ method), and we connect them here with the GUI functions
        '''
        # t2 v5: sim-mode 下恢复正式版中心线程链路；
        # hardware-mode 保留 sim-mode 占位即可（self.runningThread = None）
        if _SIM_MODE:
            return  # sim-mode：A2 段已设置 self.runningThread = None，跳过 signal connect
        # creation of the thread (hardware mode)
        self.runningThread = ThreadRunExperiment.runExperimentThread(self)

        # signal to update the GUI (change the values printed on the DAO Control board)
        self.runningThread.updateGUISignal.connect(self.updateInterface)

        # signal to manage the progress bars
        self.runningThread.updateCompteurSLSignal.connect(self.updateCompteurSL)
        self.runningThread.resetCompteurSLSignal.connect(self.resetCompteurSL)
        self.runningThread.completeCompteurSLSignal.connect(self.completeCompteurSL)
        self.runningThread.resetCompteurIterationsSignal.connect(self.resetCompteurIterations)
        self.runningThread.updateCompteurIterationsSignal.connect(self.updateCompteurIterations)

        self.runningThread.is_ready_signal.connect(self.is_ready_label_update)

        self.runningThread.updateInstruTab_signal.connect(self.updateInstruTab)
        # signal for the end of the thread ()
        # self.connect(self.runningThread,QtCore.SIGNAL("finished()"),self.done)
        self.runningThread.finished.connect(self.done)

        self.runningThread.updateAmplitudeAddressingAWG_signal.connect(self.updateAmplitudeAddressingAWG)

        self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG)

#        self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG250MHz)
        
        
    def updateAmplitudeAddressingAWG(self):
        self.awgWindow_addressing.AWG_window_1.updateAmplitudeAWG()
        
    def updateAmplitudesingleAddressingAWG(self):
        self.awgWindow_singleAddressing.AWG_window_1.updateAmplitudeAWG()

    def updateAmplitudesingleAddressingAWG250MHz(self):
        self.awgWindow_singleAddressing_250MHz.AWG_window_1.updateAmplitudeAWG()

    def creationInterface(self):
        self.setWindowTitle("Experiment Control HW")
                
        self.layout = QtWidgets.QVBoxLayout(self)
        self.layout.setObjectName("layoutExpControl")
        
        self.sublayout = QtWidgets.QHBoxLayout()
        self.sublayout.addStretch()

        #==============================================================================
        #        Anacontek control
        #==============================================================================
        
        
        subsublayout0=QtWidgets.QVBoxLayout()
        self.ACTcheck = QtWidgets.QCheckBox('Enable Anacontek')
        self.AnaconloopButton = QtWidgets.QPushButton("Enter loop",self)

        self.AnaconloopButton.clicked.connect(self.AnaconLoop)
        
        subsublayout0.addWidget(self.ACTcheck)
        subsublayout0.addWidget(self.AnaconloopButton)

        self.sublayout.addLayout(subsublayout0)
        self.sublayout.addStretch()       
        #==============================================================================
        #        Save / Load button
        #==============================================================================
        subsublayout1=QtWidgets.QVBoxLayout()
        subsublayout1.setAlignment(QtCore.Qt.AlignLeft)
        # 固定布局内控件间距，避免自动调整
        #subsublayout1.setSpacing(8)
        
        #Save and Load Buttons
        self.saveButton= QtWidgets.QPushButton("Save in...",self)
        self.loadButton = QtWidgets.QPushButton("Load from...",self)
        self.loadallButton = QtWidgets.QPushButton("\nLoad all from...\n",self)
        #the load_and_save_label is updated to indicate the name of the
        # saved\loaded sequence
        self.loadandsavelabel = QtWidgets.QLabel(self)
        self.loadandsavelabel.setAlignment(QtCore.Qt.AlignCenter)  
 #       self.loadandsavelabel.setMaximumWidth(500)  # 左右不超过500px（根据你的按钮区域宽度调整）
 #       self.loadandsavelabel.setWordWrap(True)  # 到达最大宽度自动换行
        self.loadandsavelabel.setSizePolicy(
            QtWidgets.QSizePolicy.Fixed,  # 宽度固定（不超过500px）
            QtWidgets.QSizePolicy.Preferred  # 高度随换行自动适应（不挤压按钮）
        )

        
        self.saveButton.clicked.connect(self.saveSequence)
        self.loadButton.clicked.connect(self.select_load_sequence)
        self.loadallButton.clicked.connect(self.loadall_sequence)
        
        subsubsublayout1 = QtWidgets.QHBoxLayout()        
        subsubsublayout1.addWidget(self.saveButton)
        subsubsublayout1.addWidget(self.loadButton)
        subsublayout1.addLayout(subsubsublayout1)
        subsublayout1.addWidget(self.loadallButton)
        subsublayout1.addWidget(self.loadandsavelabel)

        self.sublayout.addLayout(subsublayout1)
        self.sublayout.addStretch()
        
        #==============================================================================
        # Write / Start / Stop / Counters
        #==============================================================================
        #Here we create the three buttons to perform experiments:
        #The write button writes sequences on the card
        # The start button launches the experimental thread
        # The stop button stops the thread
        subsublayout2 = QtWidgets.QVBoxLayout()
        
        self.writeButton = QtWidgets.QPushButton("Write",self) 
        self.startButton = QtWidgets.QPushButton("Start",self)
        #If the sequence is not written on cards, we cannot start the experiment!
        #So the button is not yet available
        self.startButton.setEnabled(False)
        self.stopButton = QtWidgets.QPushButton("Stop",self)
        # If the sequence did not start, we cannot stop it!
        self.stopButton.setEnabled(False)
        
        
        subsublayout2bis = QtWidgets.QVBoxLayout()
        self.OKrestartButton = QtWidgets.QPushButton("OK loops and Instru \n + \n Stop \n + \n Write all \n + \n Start",self)
        
        
        '''
        20250817阮乐：ready文本长度的变化是导致窗口改变的原因，固定控件尺寸，使其不被挤压改变
        '''
        subsublayout3 = QtWidgets.QVBoxLayout()
        

        subsublayout3.setAlignment(QtCore.Qt.AlignLeft)
        subsublayout3.setSpacing(5)

        self.isreadylabel = QtWidgets.QLabel("not ready :(")
        self.isreadylabel.setAlignment(QtCore.Qt.AlignLeft)
        self.isreadylabel.setFont(QtGui.QFont("Times font", 12))
        self.isreadylabel.setStyleSheet('QLabel {color: red; font: bold}')
        self.isreadylabel.setFixedSize(120, 30)
        subsublayout3.addWidget(self.isreadylabel, alignment=QtCore.Qt.AlignLeft)
#        self.saveExpButton = QtWidgets.QPushButton("Save auto",self)
        
        subsublayout4 = QtWidgets.QHBoxLayout()
        
        self.time_resolution_label = QtWidgets.QLabel("Time resolution (us)")
        self.time_resolution_LE = QtWidgets.QLineEdit(str(self.time_resolution))
        
      

        self.controlIterations = CountIterations.IterationsControl(self)
        
        self.writeButton.clicked.connect(self.writeSequence)
        self.startButton.clicked.connect(self.runExperiment)
        self.stopButton.clicked.connect(self.stopExperiment)
        self.OKrestartButton.clicked.connect(self.restartExperiment)
#        self.saveExpButton.clicked.connect(self.saveExpSequence)
        

#       添加子布局到父布局
        subsublayout2.addWidget(self.writeButton)
        subsublayout2.addWidget(self.startButton)
        subsublayout2.addWidget(self.stopButton)
        self.sublayout.addLayout(subsublayout2)
        self.sublayout.addStretch()
        subsublayout2bis.addWidget(self.OKrestartButton) 
        self.sublayout.addLayout(subsublayout2bis)
        self.sublayout.addStretch()
        subsublayout3.addWidget(self.isreadylabel)
#        subsublayout3.addWidget(self.saveExpButton)
        self.sublayout.addLayout(subsublayout3)
        self.sublayout.addStretch()
        
        subsublayout4.addWidget(self.time_resolution_label)
        subsublayout4.addWidget(self.time_resolution_LE)
        self.sublayout.addLayout(subsublayout4)
        self.sublayout.addStretch()
        self.sublayout.addWidget(self.controlIterations)
        self.sublayout.addStretch()
         
        
        
        
        
        #==============================================================================
        # Tabs 
        #==============================================================================
        self.tabs = QtWidgets.QTabWidget()                
        
        self.tab_DAOcontrol = QtWidgets.QWidget()
        self.tab_DelayGenerator = QtWidgets.QWidget()
        self.tab_Instruments = QtWidgets.QWidget()
        self.tab_Loops = QtWidgets.QWidget()
        self.tab_AWG = QtWidgets.QWidget()
        self.tab_VSG = QtWidgets.QWidget()
        self.tab_Schlag = QtWidgets.QWidget()
        self.tab_Calibrations = QtWidgets.QWidget()
 		
        self.tabs.addTab(self.tab_DAOcontrol,"DAO Control")
        self.tabs.addTab(self.tab_DelayGenerator,"Delay Generator")
        self.tabs.addTab(self.tab_Instruments,"Instruments")
        self.tabs.addTab(self.tab_Loops,"Loops")
        self.tabs.addTab(self.tab_AWG,"AWG")
        self.tabs.addTab(self.tab_VSG,"VSG")
        self.tabs.addTab(self.tab_Schlag,"Schlag Box")
        self.tabs.addTab(self.tab_Calibrations,"Calibrations")

        # these tabs pull in hardware/middleware that this host does not have
        self.initTab_DAOcontrol()
        self.initTab_DelayGenerator()
        # self.initTab_Instruments()
        # self.initTab_Loops()
        # self.initTab_AWG()
        # self.initTab_VSG()
        # self.initTab_Schlag()
        # self.initTab_Calibrations()

        # t45 C6/t116: 设备页内容放进 Instruments tab（旧版习惯——旧 Instruments 页
        # 停用，用新版设备页替换；移除独立 Devices tab）
        if _SIM_MODE:
            self.tab_DeviceOverview = self.tab_Instruments   # 复用 Instruments tab 作设备页
            self.initTab_DeviceOverview()
            # t76 W2/t116: tab_VSG 装配 VSG 独立页（统一路由 complex_devices("vsg")，
            # 多 VSG 设备每台一子页；老 initTab_VSG 直连面板已停用 L1278）
            from ctrl.bridge.core import get_bridge   # 函数域导入：不扰动模块启动序
            from ctrl.bridge.device_discovery import complex_devices
            _vsg_devices = complex_devices("vsg")
            self.vsg_pages: Dict[str, VSGPageUI] = {}
            if _vsg_devices:
                _vsg_tabs = QtWidgets.QTabWidget()
                for _vd in _vsg_devices:
                    _p = VSGPageUI(device_name=_vd, bridge=get_bridge(sim_mode=True),
                                   parent=self.tab_VSG)
                    self.vsg_pages[_vd] = _p
                    _vsg_tabs.addTab(_p, _vd)
                self.vsg_page = self.vsg_pages.get("VSG_SinolinkSLVS44A",
                                                   list(self.vsg_pages.values())[0])
                _vlay = QtWidgets.QVBoxLayout(self.tab_VSG)
                _vlay.setContentsMargins(0, 0, 0, 0)
                _vlay.addWidget(_vsg_tabs)
            else:
                self.vsg_page = VSGPageUI(
                    device_name="VSG_SinolinkSLVS44A",
                    bridge=get_bridge(sim_mode=True),
                    parent=self.tab_VSG,
                )
                _vlay = QtWidgets.QVBoxLayout(self.tab_VSG)
                _vlay.setContentsMargins(0, 0, 0, 0)
                _vlay.addWidget(self.vsg_page)

            # t88 S4: tab_AWG 装配 AWG 独立页（VSG 同构，sim 分支）——真机零影响
            self.awg_page = AWGPageUI(
                device_name="AWGGenerator",
                bridge=get_bridge(sim_mode=True),
                parent=self.tab_AWG,
            )
            _alay = QtWidgets.QVBoxLayout(self.tab_AWG)
            _alay.setContentsMargins(0, 0, 0, 0)
            _alay.addWidget(self.awg_page)
        
        self.layout.addLayout(self.sublayout)        
        self.layout.addWidget(self.tabs)
        
        
        self.setLayout(self.layout)
                
    def initTab_DAOcontrol(self):
        '''
        Create the Digital and Analog Control panel
        '''
        self.controlDAO=DAOControl.ControlDAO(
            parent = self,
            labelActionDOChart = self.labelActionDOChart,
            labelStepDAOChart = self.labelStepDAOChart,
            timeInstructionDO = self.timeInstructionDO,
            invertDOChart = self.invertDOChart,
            labelActionAOChart = self.labelActionAOChart,
            timeInstructionAO = self.timeInstructionAO,
            nbChannelsAO = self.nbChannelsAO,
            nbChannelsDO = self.nbChannelsDO,
            nbSteps = self.nbSteps,
            tab = self.tab_DAOcontrol
            )
                
    def initTab_Instruments(self):
        '''
        Create the instrument panel 
        '''
        self.addInstrumentsWindow = WindowAddInstruments.AddInstrumentsWindow(
            parent = self,
            tab = self.tab_Instruments
            )
        #this signal creates the list paramInstru for the ExpControl window
        self.addInstrumentsWindow.setInstruParamSignal.connect(self.createParamInstru)

    def initTab_Calibrations(self):
        '''
        Create the calibration panel 
        '''
        self.calibrationsWindow = WindowCalibrations.CalibrationWindow(
            parent = self,
            tab = self.tab_Calibrations
            )
        
        self.Calibration_Thread.calibration_start_signal.connect(self.calibrationsWindow.calibrationStart) # This signal trigger the start of calibrations 
        self.Calibration_Thread.calibration_load_signal.connect(self.calibrationsWindow.loadCalibration)  # This signal trigger the load of parameters of a new calibration      
        self.Calibration_Thread.calibration_stop_signal.connect(self.calibrationsWindow.stopCalibration)  # This signal trigger the stop of calibration and load of main sequence parameters     
        # t2: sim-mode 守卫（calibrationsWindow / runningThread 在 sim-mode 都为 None）
        if not _SIM_MODE and getattr(self, 'runningThread', None) is not None:
            self.runningThread.calibration_start_signal_running.connect(self.calibrationsWindow.calibrationStart) # This signal also triggers the start of calibrations (from ThreadRunExperiment)
    
    def initTab_Loops(self):
        '''
        Create the loops panel
        '''
        self.addLoopsWindow = WindowAddLoops.AddLoopsWindow(
            parent = self,
            tab = self.tab_Loops
            )
        #this signal creates the lists paramSL and list_params_SL for the ExpControl window,
        #and the SL progressBars in the GUI
        self.addLoopsWindow.setSLParamSignal.connect(self.createSLPanel)
        
        #this signal allows to erase the SL porgressBars if there were any
        self.addLoopsWindow.eraseSLSignal.connect(self.eraseSLPanel)
    
    def initTab_DelayGenerator(self):
        '''
        Create the delay generator panel
        '''
        self.delayGeneratorWindow = WindowDelayGenerator.DelayGenratorWindow(
            parent = self,
            tab = self.tab_DelayGenerator
            )
            
        #this signal creates the list paramDG for the ExpControl window
        self.delayGeneratorWindow.editParamDGSignal.connect(self.getParamDG)
        
        
    def initTab_AWG(self):
        '''
        Create AWG panel
        '''
        self.awgWindow = WindowAWG.AWG_window(
        parent = self,
        tab = self.tab_AWG
        )
        
        # OPEN THE WINDOW FOR THE ADDRESSING AWG
        self.awgWindow_addressing = AWG_AOM_Addressing.AWG_window(parentGUI = self)
        
#        # OPEN THE WINDOW FOR THE singleAddressing AWG
        self.awgWindow_singleAddressing = AWG_singleAddressing.AWG_window(parentGUI = self)
        
        #        # OPEN THE WINDOW FOR THE singleAddressing AWG 250MHz
        self.awgWindow_singleAddressing_250MHz = AWG_singleAddressing_250MHz.AWG_window(parentGUI = self)

        # OPEN THE WINDOW FOR THE SP AWG
        self.awgWindow_SP = AWG_SP_MW.AWG_window()
        
                # OPEN THE WINDOW FOR THE SP AWG DC
        self.awgWindow_SP_DC = AWG_SP_MW_DC.AWG_window()

        # OPEN THE WINDOW FOR THE PD AWG
        self.awgWindow_PD = AWG_PD_MW.AWG_window()

#        # OPEN THE WINDOW FOR THE IONIZATION AWG
#        self.awgWindow_ionization = AWG_ionization.AWG_window()

        # self.awgWindow_VSG = VSG_SMM100A_Widget.AWG_window()        

    def initTab_VSG(self):
        '''
        Create VSG panel
        '''
        # OPEN THE WINDOW FOR THE VSG_SMM100A
        # self.awgWindow_VSG = VSG_SMM100A_Tab.AWG_window(
        # parent = self,
        # tab = self.tab_VSG
        # )

        # self.awgWindow_VSG = VSG_SinolinkSLVS44A_Tab.AWG_window(
        # parent = self,
        # tab = self.tab_VSG
        # )
        self.awgWindow_VSG = VSG_Tab.AWG_window(
        parent = self,
        tab = self.tab_VSG
        )
             
        
    def initTab_Schlag(self):
        '''
        Create AWG panel
        '''
        self.schlagWindow = WindowSchlag.Schlag_window(
        parent = self,
        tab = self.tab_Schlag
        ) 

    def initTab_DeviceOverview(self):
        '''
        Create the Devices tab (t53 P4a):
        - DevicePage 设备块页（肢体块体系，默认视图）
        - DeviceOverviewWindow 表格（P3-5 退出路径，网格/表格视图切换）
        '''
        # DeviceOverviewWindow / DevicePage imported at module level inside `if _SIM_MODE:` block
        self.deviceOverviewWindow = DeviceOverviewWindow(
            parent=self,
            tab=self.tab_DeviceOverview
        )
        self.device_page = DevicePage(parent=self)
        # t90 U-FIX：launcher 块「前往独立页」→ 切到本设备独立页 tab（sim 真实生效）
        self.device_page.tabSwitchRequested.connect(
            self._on_device_tab_switch_requested)

        # 网格（块）/ 表格双视图堆叠（设计 §4.1 视图切换；保留旧表格 = P3 退出路径）
        self._device_view_stack = QtWidgets.QStackedWidget(self.tab_DeviceOverview)
        self._device_view_stack.addWidget(self.device_page)              # 0: 块视图（默认）
        self._device_view_stack.addWidget(self.deviceOverviewWindow)     # 1: 表格视图
        self._device_view_stack.setCurrentIndex(0)

        self.btn_device_view_toggle = QtWidgets.QPushButton("表格视图")
        self.btn_device_view_toggle.setMaximumWidth(110)
        self.btn_device_view_toggle.clicked.connect(self._toggle_device_view)

        _lay = QtWidgets.QVBoxLayout(self.tab_DeviceOverview)
        _lay.setContentsMargins(0, 0, 0, 0)
        _bar = QtWidgets.QHBoxLayout()
        _bar.addWidget(self.btn_device_view_toggle)
        _bar.addStretch()
        _lay.addLayout(_bar)
        _lay.addWidget(self._device_view_stack)

    def _toggle_device_view(self):
        """网格（块）/ 表格视图切换（P3-5 退出路径）。"""
        idx = 1 - self._device_view_stack.currentIndex()
        self._device_view_stack.setCurrentIndex(idx)
        self.btn_device_view_toggle.setText("块视图" if idx == 1 else "表格视图")

    def _on_device_tab_switch_requested(self, device: str) -> None:
        """t90 U-FIX：launcher 块按钮 → 切到本设备独立页 tab（AWG/VSG）。

        VSG_* → tab_VSG；其余（AWGGenerator/AWG_*/AddressingAWG/SPMW/PDM）→ tab_AWG。
        sim 下两 tab 均已装配（t76/t88），切换真实生效（不再"sim 跳过"）。
        """
        tab_name = "VSG" if str(device).startswith("VSG_") else "AWG"
        tab = getattr(self, f"tab_{tab_name}", None)
        if tab is None:
            print(f"[ExpControl] 设备 {device}: 无 {tab_name} tab（sim 分支未装配）")
            return
        idx = self.tabs.indexOf(tab)
        if idx >= 0:
            self.tabs.setCurrentIndex(idx)
            print(f"[ExpControl] 已切换到 {tab_name} tab（设备 {device} 独立页）")

    def _sync_device_page_experiment_lock(self):
        """P4a: performMeasurement → DevicePage 实验守卫/菜单锁同步。"""
        dp = getattr(self, "device_page", None)
        if dp is not None:
            dp.set_experiment_running(bool(self.performMeasurement))

    def are_alldevices_ready(self):
        '''
        Function to check if all devices are updated and ready to run experiment (Lock from Dummy)
        '''
        is_schlagDO_ready = self.schlagWindow.digital_control.is_ready
        is_schlagAO1_ready = self.schlagWindow.analog_control_1.is_ready
        is_schlagAO2_ready = self.schlagWindow.analog_control_2.is_ready
        is_blueAWG_ready = self.awgWindow.AWG_window_1.is_ready
        is_redAWG_ready = self.awgWindow.AWG_window_2.is_ready
        is_SPAWG_ready = self.awgWindow_SP.AWG_window_1.is_ready
        is_SPAWG_DC_ready = self.awgWindow_SP_DC.AWG_window_1.is_ready
        is_PDAWG_ready = self.awgWindow_PD.AWG_window_1.is_ready
        is_addressingAWG_ready = self.awgWindow_addressing.AWG_window_1.is_ready
        is_singleaddressingAWG_ready = self.awgWindow_singleAddressing.AWG_window_1.is_ready
        is_singleaddressingAWG_250MHz_ready = self.awgWindow_singleAddressing_250MHz.AWG_window_1.is_ready
#        is_ionizationAWG_ready = self.awgWindow_ionization.AWG_window_1.is_ready
        is_VSGAWG_ready = self.awgWindow_VSG.AWG_window_1.is_ready
        
        return is_schlagDO_ready and is_schlagAO1_ready and is_schlagAO2_ready and is_blueAWG_ready and is_redAWG_ready \
            and is_SPAWG_ready and is_PDAWG_ready and is_addressingAWG_ready and is_VSGAWG_ready and is_singleaddressingAWG_ready and is_SPAWG_DC_ready and is_singleaddressingAWG_250MHz_ready# and is_ionizationAWG_ready #
        
        
    def messageFromDetektorReceived(self,message):
#        print(message)
        
        
        line = message.split('\t')
        value = line[0]
        
        if type(value) == int or type(value) == float:
    
            if int(value) == 4: #Detektor is asking to start loading a calibration sequence
                print("Successfully read: value "+str(value))
                exp_current_step = line[1]                        
                self.calibrationsWindow.calibrationStart(exp_current_step)
                            
            if int(value) == 2: #Detektor has finished a calibration and is asking for loading the next one
                print("Successfully read: value "+str(value))
                exp_current_step = line[1]
                self.calibrationsWindow.loadCalibration(exp_current_step)
    
            if int(value) == 3: #Detektor is asking to stop the curent calibration and to reload the main sequence
                print("Successfully read: value "+str(value))
                exp_current_step = line[1]
                self.calibrationsWindow.stopCalibration(exp_current_step)            
            

#    self.writeToPixelPerfectSignal.emit("message test")
    def messageFromPixelPerfectReceived(self,message):
        print("Message received from PixelPerfect: ", message)
        if message[:30] == "feedbackAmplitudeAddressingAWG": # PixelPerfect ius asking for doing a feedback
            try:
                self.coeff_feedback_amplitude_addressing_PhotoDiode = float(message[30:])
                self.bool_feedback_amplitude_addressing_PhotoDiode = True
            except:
                print("Wrong format of message received from PixelPerfect")
            
#            self.awgWindow_addressing.AWG_window_1.updateAmplitudeAWG()
        if message[:36] == "feedbackAmplitudesingleAddressingAWG": # PixelPerfect ius asking for doing a feedback
            try:
                self.coeff_feedback_amplitude_singleaddressing_PhotoDiode = float(message[36:])
                self.bool_feedback_amplitude_singleaddressing_PhotoDiode = True
            except:
                print("Wrong format of message received from PixelPerfect")
            
#            self.awgWindow_singleAddressing.AWG_window_1.updateAmplitudeAWG()
   
    def getParamDG(self):
        """
        creates the list paramDG for the ExpControl window
        """
        self.paramDG = self.delayGeneratorWindow.paramDG
        
    def createParamInstru(self):
        """
        creates the list paramInstru for the ExpControl window
        """
        
        print("InstruWindowParam：", self.addInstrumentsWindow.paramInstru)
        self.paramInstru = self.addInstrumentsWindow.paramInstru
        print("Main Function ready, paramInstru：", self.paramInstru)
        
    def createSLPanel(self):
        """
        1) creates the lists paramSL and list_params_SL for the ExpControl window
        2) creates the SL progressBars in the GUI
        """
        
        #1) creates the lists paramSL and list_params_SL for the ExpControl window
        self.paramSL =self.addLoopsWindow.paramSL
        self.list_params_SL = self.addLoopsWindow.list_params_SL
        self.despacito_list = self.addLoopsWindow.despacito_list
        
        #2) creates the SL progressBars in the GUI (SLPanel)
        # SLPanel is created in CountIterations, from the data in list_params_SL
        
        self.SLUsed = True
        self.nbLoops = len(self.list_params_SL)
        
        # We have to know before adding the SLPanel in the GUI if there was one previously
        if self.SLPanelCreatedFlag == 0:
            self.SLPanelCreatedFlag = 1
            self.SLPanel = CountIterations.IterationsSL(self)
            self.sublayout.addWidget(self.SLPanel)  
        else:
            self.sublayout.removeWidget(self.SLPanel)
            self.SLPanel.hide()
            self.SLPanel = CountIterations.IterationsSL(self)
            self.sublayout.addWidget(self.SLPanel)
            
    def eraseSLPanel (self):
        """
        erases the lists and SL porgressBars if there were any
        """
        self.paramSL = []
        self.list_params_SL = []
        self.SLUsed = False
        if self.SLPanelCreatedFlag == 1:
            self.sublayout.removeWidget(self.SLPanel)
            self.SLPanel.hide()
            self.SLPanelCreatedFlag = 0
            
    def select_load_sequence(self):
        """
        To know in which directory we have to load the different files that define a sequence,
        we use a QFileDialog. Be careful, you have to select a folder and not a file!
        """
        #dirname is DIR_SEQUENCE+/folder_name
        self.dirname = QtWidgets.QFileDialog.getExistingDirectory(self, 'Load Sequence',DIR_SEQUENCES)
        self.loadSequence()
        self.showMaximized()


    def saveSequenceAuto(self):
        '''
        Allows to save the sequence (in the format of several files) in a folder.
        You may want to create a new folder if you want to save the sequence with
        a new name. If you choose an existing folder, the sequence will be stored under the name of the 
        folder, and the sequence previously stored under that name will be erased!!
        '''
        savefile2D(self.dirname+"\\labelActionDOChart",self.controlDAO.labelActionDOChart)
        savefile2D(self.dirname+"\\labelStepDAOChart",self.controlDAO.labelStepDAOChart)
        savefile2D(self.dirname+"\\timeInstructionDO",self.controlDAO.timeInstructionDO)
        savefile2D(self.dirname+"\\nbSteps",np.array([[self.controlDAO.nbSteps]]))
        savefile2D(self.dirname+"\\invertDOChart",self.controlDAO.invertDOChart)
        savefile2D(self.dirname+"\\labelActionAOChart",self.controlDAO.labelActionAOChart)
        savefile2D(self.dirname+"\\timeInstructionAO",self.controlDAO.timeInstructionAO)
        savefile2D(self.dirname+"\\nbIterations",np.array([[self.controlIterations.nbIterations]]))
        savefile2D(self.dirname+"\\paramDG",np.array(self.paramDG))
        savefile2D(self.dirname+"\\paramInstru",self.paramInstru)
       
        if self.SLUsed:
            savefile2D(self.dirname+"\\paramSL",self.paramSL)
        
        if self.SLUsed:
            savefile2D(self.dirname+"\\paramSL",self.paramSL)
        # As dirname is DIR_SEQUENCE+/folder_name, the folder_name (which is the sequence
        # name) is dirname[len(DIR_SEQUENCES)+1:]
            
        self.dirnameforAWG = self.dirname + "\\waveform1.txt"
        self.awgWindow.AWG_window_1.save_params_auto()
        self.dirnameforAWG = self.dirname + "\\waveform2.txt"
        self.awgWindow.AWG_window_2.save_params_auto()        
#        self.dirnameforAWG = self.dirname + "\\waveform3.txt"
#        self.awgWindow.AWG_window_3.save_params_auto()   
        self.dirnameforSchlag = self.dirname + "\\schlagBox.txt"
        self.schlagWindow.digital_control.save_gui_values()
        
        # SAVE THE WAVEFORM OF THE ADDRESSING AWG
        self.dirnameforAWG = self.dirname + "\\waveform_addressing.txt"
        self.awgWindow_addressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE singleADDRESSING AWG
        self.dirnameforAWG = self.dirname + "\\waveform_singleAddressing.txt"
        self.awgWindow_singleAddressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE singleADDRESSING AWG 250MHz
        self.dirnameforAWG = self.dirname + "\\waveform_singleAddressing_250MHz.txt"
        self.awgWindow_singleAddressing_250MHz.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)        
        
        # SAVE THE WAVEFORM OF THE SP AWG
        self.dirnameforAWG = self.dirname + "\\waveform_SP.txt"
        self.awgWindow_SP.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)

        # SAVE THE WAVEFORM OF THE SP AWG DC
        self.dirnameforAWG = self.dirname + "\\waveform_SP_DC.txt"
        self.awgWindow_SP_DC.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)

        # SAVE THE WAVEFORM OF THE PD AWG
        self.dirnameforAWG = self.dirname + "\\waveform_PD.txt"
        self.awgWindow_PD.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
#        # SAVE THE WAVEFORM OF THE IONIZATION AWG
#        self.dirnameforAWG = self.dirname + "\\waveform_ionization.txt"
#        self.awgWindow_ionization.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE VSG
        self.dirnameforAWG = self.dirname + "\\waveform_VSG.txt"
        self.awgWindow_VSG.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE CALIBRATION TAB
        self.dirnameforCalib = self.dirname + "\\calibrations_list.txt"
        self.calibrationsWindow.savetab_calibration(self.dirnameforCalib)
        
        # SAVE THE "LOCK FROM DUMMY" BUTTON
        self.dirnameforDummyLock = self.dirname + "\\dummy_lock.txt"
        self.save_lock_from_dummy(self.dirnameforDummyLock)

        

    def saveSequence_with_folder(self,local_dirname):
        '''
        Allows to save the sequence (in the format of several files) in a chosen folder local_dirname.
        You may want to create a new folder if you want to save the sequence with
        a new name. If you choose an existing folder, the sequence will be stored under the name of the 
        folder, and the sequence previously stored under that name will be erased!!
        '''
        if not os.path.exists(local_dirname):
                os.makedirs(local_dirname)        
        
        savefile2D(local_dirname+"\\labelActionDOChart",self.controlDAO.labelActionDOChart)
        savefile2D(local_dirname+"\\labelStepDAOChart",self.controlDAO.labelStepDAOChart)
        savefile2D(local_dirname+"\\timeInstructionDO",self.controlDAO.timeInstructionDO)
        savefile2D(local_dirname+"\\nbSteps",np.array([[self.controlDAO.nbSteps]]))
        savefile2D(local_dirname+"\\invertDOChart",self.controlDAO.invertDOChart)
        savefile2D(local_dirname+"\\labelActionAOChart",self.controlDAO.labelActionAOChart)
        savefile2D(local_dirname+"\\timeInstructionAO",self.controlDAO.timeInstructionAO)
        savefile2D(local_dirname+"\\nbIterations",np.array([[self.controlIterations.nbIterations]]))
        savefile2D(local_dirname+"\\paramDG",np.array(self.paramDG))
        savefile2D(local_dirname+"\\paramInstru",self.paramInstru)
        
        
        if self.SLUsed:
            savefile2D(local_dirname+"\\paramSL",self.paramSL)
        # As dirname is DIR_SEQUENCE+/folder_name, the folder_name (which is the sequence
        # name) is dirname[len(DIR_SEQUENCES)+1:]
            
        self.dirnameforAWG = local_dirname + "\\waveform1.txt"
        self.awgWindow.AWG_window_1.save_params_auto()
        self.dirnameforAWG = local_dirname + "\\waveform2.txt"
        self.awgWindow.AWG_window_2.save_params_auto()        
#        self.dirnameforAWG = local_dirname + "\\waveform3.txt"
#        self.awgWindow.AWG_window_3.save_params_auto()   
        self.dirnameforSchlag = local_dirname + "\\schlagBox.txt"
        self.schlagWindow.digital_control.save_gui_values()
        
        # SAVE THE WAVEFORM OF THE ADDRESSING AWG
        self.dirnameforAWG = local_dirname + "\\waveform_addressing.txt"
        self.awgWindow_addressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE singleADDRESSING AWG
        self.dirnameforAWG = local_dirname + "\\waveform_singleAddressing.txt"
        self.awgWindow_singleAddressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE singleADDRESSING AWG 250MHz
        self.dirnameforAWG = local_dirname + "\\waveform_singleAddressing_250MHz.txt"
        self.awgWindow_singleAddressing_250MHz.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)        
        
        # SAVE THE WAVEFORM OF THE SP AWG
        self.dirnameforAWG = local_dirname + "\\waveform_SP.txt"
        self.awgWindow_SP.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
                # SAVE THE WAVEFORM OF THE SP AWG DC
        self.dirnameforAWG = local_dirname + "\\waveform_SP_DC.txt"
        self.awgWindow_SP_DC.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)

        # SAVE THE WAVEFORM OF THE PD AWG
        self.dirnameforAWG = local_dirname + "\\waveform_PD.txt"
        self.awgWindow_PD.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
#        # SAVE THE WAVEFORM OF THE IONIZATION AWG
#        self.dirnameforAWG = local_dirname + "\\waveform_ionization.txt"
#        self.awgWindow_ionization.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE VSG
        self.dirnameforAWG = local_dirname + "\\waveform_VSG.txt"
        self.awgWindow_VSG.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE CALIBRATION TAB
        self.dirnameforCalib = local_dirname + "\\calibrations_list.txt"
        self.calibrationsWindow.savetab_calibration(self.dirnameforCalib)
        
        # SAVE THE "LOCK FROM DUMMY" BUTTON
        self.dirnameforDummyLock = local_dirname + "\\dummy_lock.txt"
        self.save_lock_from_dummy(self.dirnameforDummyLock)


        
    def saveSequence(self):
        '''
        Allows to save the sequence (in the format of several files) in a folder.
        You may want to create a new folder if you want to save the sequence with
        a new name. If you choose an existing folder, the sequence will be stored under the name of the 
        folder, and the sequence previously stored under that name will be erased!!
        '''
        dirname_ini = self.dirname # remember the initial dirname to be able to change it back at the end of saveSequence
        
        self.dirname = QtWidgets.QFileDialog.getExistingDirectory(self, 'Save Sequence',DIR_SEQUENCES)
        savefile2D(self.dirname+"/labelActionDOChart",self.controlDAO.labelActionDOChart)
        savefile2D(self.dirname+"/labelStepDAOChart",self.controlDAO.labelStepDAOChart)
        savefile2D(self.dirname+"/timeInstructionDO",self.controlDAO.timeInstructionDO)
        savefile2D(self.dirname+"/nbSteps",np.array([[self.controlDAO.nbSteps]]))
        savefile2D(self.dirname+"/invertDOChart",self.controlDAO.invertDOChart)
        savefile2D(self.dirname+"/labelActionAOChart",self.controlDAO.labelActionAOChart)
        savefile2D(self.dirname+"/timeInstructionAO",self.controlDAO.timeInstructionAO)
        savefile2D(self.dirname+"/nbIterations",np.array([[self.controlIterations.nbIterations]]))
        savefile2D(self.dirname+"/paramDG",np.array(self.paramDG))
        savefile2D(self.dirname+"/paramInstru",self.paramInstru)
        
        
        
        if self.SLUsed:
            savefile2D(self.dirname+"/paramSL",self.paramSL)
        # As dirname is DIR_SEQUENCE+/folder_name, the folder_name (which is the sequence
        # name) is dirname[len(DIR_SEQUENCES)+1:]
        self.loadandsavelabel.setText("Sequence saved as: "+self.dirname[len(DIR_SEQUENCES)+1:])
            
        self.dirnameforAWG = self.dirname + "\\waveform1.txt"
        self.awgWindow.AWG_window_1.save_params_auto()
        self.dirnameforAWG = self.dirname + "\\waveform2.txt"
        self.awgWindow.AWG_window_2.save_params_auto()        
#        self.dirnameforAWG = self.dirname + "\\waveform3.txt"
#        self.awgWindow.AWG_window_3.save_params_auto()   
        self.dirnameforSchlag = self.dirname + "\\schlagBox.txt"
        self.schlagWindow.digital_control.save_gui_values()
        
        # SAVE THE WAVEFORM OF THE ADDRESSING AWG
        self.dirnameforAWG = self.dirname + "\\waveform_addressing.txt"
        self.awgWindow_addressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE singleADDRESSING AWG
        self.dirnameforAWG = self.dirname + "\\waveform_singleAddressing.txt"
        self.awgWindow_singleAddressing.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE singleADDRESSING AWG
        self.dirnameforAWG = self.dirname + "\\waveform_singleAddressing_250MHz.txt"
        self.awgWindow_singleAddressing_250MHz.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE SP AWG
        self.dirnameforAWG = self.dirname + "\\waveform_SP.txt"
        self.awgWindow_SP.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE SP AWG
        self.dirnameforAWG = self.dirname + "\\waveform_SP_DC.txt"
        self.awgWindow_SP_DC.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)

        # SAVE THE WAVEFORM OF THE PD AWG
        self.dirnameforAWG = self.dirname + "\\waveform_PD.txt"
        self.awgWindow_PD.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
#        # SAVE THE WAVEFORM OF THE IONIZATION AWG
#        self.dirnameforAWG = self.dirname + "\\waveform_ionization.txt"
#        self.awgWindow_ionization.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE WAVEFORM OF THE VSG
        self.dirnameforAWG = self.dirname + "\\waveform_VSG.txt"
        self.awgWindow_VSG.AWG_window_1.save_params_auto_bis(self.dirnameforAWG)
        
        # SAVE THE CALIBRATION TAB
        self.dirnameforCalib = self.dirname + "\\calibrations_list.txt"
        self.calibrationsWindow.savetab_calibration(self.dirnameforCalib)
        
        # SAVE THE "LOCK FROM DUMMY" BUTTON
        self.dirnameforDummyLock = self.dirname + "\\dummy_lock.txt"
        self.save_lock_from_dummy(self.dirnameforDummyLock)
        
        # back to the previous dirnames (in case some other changes are made after)
        self.dirname = dirname_ini
        self.dirnameforSchlag = self.dirname + "\\schlagBox.txt"
        self.dirnameforAWG = self.dirname + "\\waveform_addressing.txt"
        
        
    def save_lock_from_dummy(self, dirname_local):
        '''
        a function to save the parameters of the "Lock from Dummy" option in the txt file given by dirname_local
        '''
        data_list = [] # list of information (in str type) to save in the file dirname_local
        
        # Schlag Box (Digital control)
        line = ["Schlag Box Digital", str(self.schlagWindow.digital_control.perform_lock)]
        if self.schlagWindow.digital_control.perform_lock: # the lock button is activated
            index_lock = self.schlagWindow.digital_control.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # Schlag Box (Analog control 1)
        line = ["Schlag Box Analog 1", str(self.schlagWindow.analog_control_1.perform_lock)]
        if self.schlagWindow.analog_control_1.perform_lock: # the lock button is activated
            index_lock = self.schlagWindow.analog_control_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # Schlag Box (Analog control 2)
        line = ["Schlag Box Analog 2", str(self.schlagWindow.analog_control_2.perform_lock)]
        if self.schlagWindow.analog_control_2.perform_lock: # the lock button is activated
            index_lock = self.schlagWindow.analog_control_2.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # Blue AWG (1)
        line = ["Blue AWG", str(self.awgWindow.AWG_window_1.perform_lock)]
        if self.awgWindow.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # Red AWG (2)
        line = ["Red AWG", str(self.awgWindow.AWG_window_2.perform_lock)]
        if self.awgWindow.AWG_window_2.perform_lock: # the lock button is activated
            index_lock = self.awgWindow.AWG_window_2.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # VSG
        line = ["VSG", str(self.awgWindow_VSG.AWG_window_1.perform_lock)]
        if self.awgWindow_VSG.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_VSG.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # SP AWG
        line = ["SP AWG", str(self.awgWindow_SP.AWG_window_1.perform_lock)]
        if self.awgWindow_SP.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_SP.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # SP AWG DC
        line = ["SP AWG DC", str(self.awgWindow_SP_DC.AWG_window_1.perform_lock)]
        if self.awgWindow_SP_DC.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_SP_DC.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # PD AWG
        line = ["PD AWG", str(self.awgWindow_PD.AWG_window_1.perform_lock)]
        if self.awgWindow_PD.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_PD.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
#        # IONIZATION AWG
#        line = ["IONIZATION AWG", str(self.awgWindow_ionization.AWG_window_1.perform_lock)]
#        if self.awgWindow_ionization.AWG_window_1.perform_lock: # the lock button is activated
#            index_lock = self.awgWindow_ionization.AWG_window_1.parameter_loop_comboBox.currentIndex()
#            line.append(str(index_lock))
#        data_list.append(line)
        
        # Addressing AWG
        line = ["Addressing AWG", str(self.awgWindow_addressing.AWG_window_1.perform_lock)]
        if self.awgWindow_addressing.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_addressing.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # Single addressing AWG
        line = ["Single addressing AWG", str(self.awgWindow_singleAddressing.AWG_window_1.perform_lock)]
        if self.awgWindow_singleAddressing.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_singleAddressing.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        # Single addressing AWG 250MHz
        line = ["Single addressing AWG 250MHz", str(self.awgWindow_singleAddressing_250MHz.AWG_window_1.perform_lock)]
        if self.awgWindow_singleAddressing_250MHz.AWG_window_1.perform_lock: # the lock button is activated
            index_lock = self.awgWindow_singleAddressing_250MHz.AWG_window_1.parameter_loop_comboBox.currentIndex()
            line.append(str(index_lock))
        data_list.append(line)
        
        generalFunc.save(dirname_local, data_list, header=False)


    def load_lock_from_dummy(self, dirname_local):
        '''
        a function to load the parameters of the "Lock from Dummy" option from the txt file given by dirname_local
        '''
        data_list = generalFunc.load_without_header(dirname_local)
                
        self.schlagWindow.digital_control.stop_lock() # remove previous lock if there was any
        self.schlagWindow.analog_control_1.stop_lock() # remove previous lock if there was any
        self.schlagWindow.analog_control_2.stop_lock() # remove previous lock if there was any
        self.awgWindow.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow.AWG_window_2.stop_lock() # remove previous lock if there was any
        self.awgWindow_VSG.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow_SP.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow_SP_DC.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow_PD.AWG_window_1.stop_lock() # remove previous lock if there was any
#        self.awgWindow_ionization.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow_addressing.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow_singleAddressing.AWG_window_1.stop_lock() # remove previous lock if there was any
        self.awgWindow_singleAddressing_250MHz.AWG_window_1.stop_lock() # remove previous lock if there was any
            
        for i in range(len(data_list)): # loop on the possible windows to lock
            line = data_list[i]
            
            is_locked = eval(line[1]) # True if the window is locked, False otherwise
            if is_locked:
                index_lock = int(line[2]) # index of the variable to lock on
            
            
            
            
            # Schlag Box (Digital control)
            if line[0] == "Schlag Box Digital" and is_locked:
                self.schlagWindow.digital_control.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.schlagWindow.digital_control.launch_lock_thread()
                
            
            # Schlag Box (Analog control 1)
            elif line[0] == "Schlag Box Analog 1" and is_locked:
                self.schlagWindow.analog_control_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.schlagWindow.analog_control_1.launch_lock_thread()
            
            # Schlag Box (Analog control 2)
            elif line[0] == "Schlag Box Analog 2" and is_locked:
                self.schlagWindow.analog_control_2.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.schlagWindow.analog_control_2.launch_lock_thread()
            
            # Blue AWG (1)
            elif line[0] == "Blue AWG" and is_locked:
                self.awgWindow.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow.AWG_window_1.launch_lock_thread()
            
            # Red AWG (2)
            elif line[0] == "Red AWG" and is_locked:
                self.awgWindow.AWG_window_2.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow.AWG_window_2.launch_lock_thread()
            
            # VSG
            elif line[0] == "VSG" and is_locked:
                self.awgWindow_VSG.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_VSG.AWG_window_1.launch_lock_thread()
            
            # SP AWG
            elif line[0] == "SP AWG" and is_locked:
                self.awgWindow_SP.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_SP.AWG_window_1.launch_lock_thread()
                
            # SP AWG DC
            elif line[0] == "SP AWG DC" and is_locked:
                self.awgWindow_SP_DC.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_SP_DC.AWG_window_1.launch_lock_thread()
            
            # PD AWG
            elif line[0] == "PD AWG" and is_locked:
                self.awgWindow_PD.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_PD.AWG_window_1.launch_lock_thread()
            
#            # IONIZATION AWG
#            elif line[0] == "IONIZATION AWG" and is_locked:
#                self.awgWindow_ionization.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
#                self.awgWindow_ionization.AWG_window_1.launch_lock_thread()
            
            # Addressing AWG
            elif line[0] == "Addressing AWG" and is_locked:
                self.awgWindow_addressing.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_addressing.AWG_window_1.launch_lock_thread()
            
            # Single addressing AWG
            elif line[0] == "Single addressing AWG" and is_locked:
                self.awgWindow_singleAddressing.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_singleAddressing.AWG_window_1.launch_lock_thread()
            
            # Single addressing AWG 250MHz
            elif line[0] == "Single addressing AWG 250MHz" and is_locked:
                self.awgWindow_singleAddressing_250MHz.AWG_window_1.parameter_loop_comboBox.setCurrentIndex(index_lock)
                self.awgWindow_singleAddressing_250MHz.AWG_window_1.launch_lock_thread()

    def loadSequence(self):
        '''
        Allows to load the sequence (DAO Control, Delay Generator, Instruments, Loops) (we have to load in fact an entire folder)
        This function then create the entire GUI with this new sequence
        20250909何千蛟：优化文件加载代码格式
        '''
        
        # 1) load the arrays stored in different files
        self.labelActionDOChart = np.asarray(loadfile1D(self.dirname+"/labelActionDOChart"),dtype = (np.str_,25))
        self.labelActionAOChart = np.asarray(loadfile1D(self.dirname+"/labelActionAOChart"),dtype = (np.str_,25))        
        self.labelStepDAOChart = np.asarray(loadfile1D(self.dirname+"/labelStepDAOChart"),dtype = (np.str_,25))
        self.timeInstructionDO = np.asarray(loadfile2D(self.dirname+"/timeInstructionDO"), dtype = int)
        self.timeInstructionAO = np.asarray(loadfile2D(self.dirname+"/timeInstructionAO"), dtype = float)
        self.invertDOChart = np.asarray(loadfile1D(self.dirname+"/invertDOChart"),dtype = int)
        self.paramDG = np.asarray(loadfile2D(self.dirname+"/paramDG"),dtype = (np.str_,25))
        
        result = np.asarray(loadfile2D(self.dirname+"/nbSteps"), dtype = int)
        self.nbSteps = result[0][0]
        
        result = np.asarray(loadfile2D(self.dirname+"/nbIterations"), dtype = int)
        
        # 2) update the total number of iterations (modify the progressBar)
        self.controlIterations.nbIterations = result[0][0]
        self.controlIterations.onChanged(str(self.controlIterations.nbIterations))
        self.controlIterations.progressBarIterations.setValue(0)
        
        # 3) complete the last column of the Digital Outputs and Analog Outputs Panels
        # The value in this colum must be the same as in the first column, and the
        # duration of this last step must be such as the total duration of the sequence
        # in us is a multiple of 4
        self.complete_last_column()
        # 4) We compare the new timeInstruction arrays and compare them to the previous ones.
        # If there is any change, we modify the tasks written in the NI cards
        self.get_task_changes()
        # 5) Once we modified the tasks written on the NI Cards, we create memory arrays
        # to know for next time if we have made any change in the tasks.
        self.create_memory_tables()
 
#        self.loadandsavelabel.setText("Sequence loaded: "+self.dirname[len(DIR_SEQUENCES)+1:])

        #Update the DAO control
        self.controlDAO.updateCharts(
            self.labelActionDOChart,
            self.labelStepDAOChart,
            self.timeInstructionDO,
            self.invertDOChart,
            self.labelActionAOChart,
            self.timeInstructionAO,
            self.nbChannelsAO,
            self.nbChannelsDO,
            self.nbSteps
            )
        
        #Update the delay generator
        self.delayGeneratorWindow.load_params_DG()
        
        #Update superloop and instruments only if in the loading sequence there
        # are some information stored about Superloop and instruments
        for file_name in os.listdir(self.dirname):
            print("check here")
            if file_name == "paramSL.txt":
                self.SLUsed = True
                self.paramSL = np.asarray(loadfile2D(self.dirname+"/paramSL"))
                print("self.paramSL = ",self.paramSL)
                for j in range(len(self.paramSL)):
                    if self.paramSL[j][3] == "at will":
                        self.paramSL = loadfile2D(self.dirname+"/paramSL")
#                       local_paramSL4 = self.paramSL[j][4][1:-1].split(",")
#                       for i in range(len(local_paramSL4)):
#                           local_paramSL4[i] = local_paramSL4[i].replace("'","")
#                           local_paramSL4[i] = local_paramSL4[i].replace(" ","")
                        local_paramSL4 = self.paramSL[j][4][2:-2].split("', '")
                        self.paramSL[j][4] = local_paramSL4
                        
                    if self.paramSL[j][3] == "at will better":
                        self.paramSL = loadfile2D(self.dirname+"/paramSL")
                        text_code = self.paramSL[j][4]
                        parts = [p for p in text_code.split('"') if p.strip()]
                        # 去除每个部分末尾的逗号
                        lines = [part.rstrip(',') for part in parts]
                        # 用换行符连接恢复原始格式
                        code_to_run = '\n'.join(lines)
                        self.paramSL[j][4] = code_to_run
                        
#                if self.paramSL[0][3] == "at will":
#                    self.paramSL = loadfile2D(self.dirname+"/paramSL")
##                    local_paramSL4 = self.paramSL[0][4][1:-1].split(",")
##                    for i in range(len(local_paramSL4)):
##                        local_paramSL4[i] = local_paramSL4[i].replace("'","")
##                        local_paramSL4[i] = local_paramSL4[i].replace(" ","")
#                    local_paramSL4 = self.paramSL[0][4][2:-2].split("', '")
#                    self.paramSL[0][4] = local_paramSL4

                    # if self.paramSL[j][3] == "at will better":
                    #     self.paramSL = loadfile2D(self.dirname+"/paramSL")
                        
                self.addLoopsWindow.create_SL_window()
                
            if file_name == "paramInstru.txt":
                self.paramInstru = np.asarray(loadfile2D(self.dirname+"/paramInstru"))
                self.addInstrumentsWindow.create_instru_window()


    def loadall_sequence(self, with_file=False, dirname_param="", load_calibrations=True):
        '''
        加载所有实验参数（DAO控制、延迟发生器、仪器、循环、 Schlag Box、AWGs和VSG）
        并更新所有值。
        
        末尾不执行"STOP, WRITE, START"（避免发送错误的同步信号）
        '''
        print("Loading all")
        
        # 选择要加载的保存文件夹
        if with_file:
            self.dirname = dirname_param
        else:
            self.dirname = QtWidgets.QFileDialog.getExistingDirectory(self, 'Load Sequence', DIR_SEQUENCES)      
        self.dirname_local = self.dirname
        
        if not self.dirname:  # 检查路径是否为空
            return
        
        # 更新UI状态
        self.loadandsavelabel.setText("Loading sequence...")
        self.loadandsavelabel.setStyleSheet('QLabel {color: red; font: bold}')
        self.is_ready_label_update(False)
        self.parent.processEvents()

        # 定义所有需要加载的任务
        load_tasks = [
            # 基本序列加载
            (self.loadSequence, [], "loadSequence failed"),
            
            # 仪器参数设置
            (self.addInstrumentsWindow.setInstruParam, [], "setInstruParam failed"),
            (self.writeSequence, [], "writeSequence failed"),
            
            # Schlag Box 相关加载
            (self.schlagWindow.analog_control_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform3.txt")], 
             "schlagBox analog0 load failed"),
            (self.schlagWindow.analog_control_1.updateAWG, [], "analog0 update failed"),
            
            (self.schlagWindow.analog_control_2.load_params, 
             [os.path.join(self.dirname_local, "waveform3.txt")], 
             "schlagBox analog1 load failed"),
            (self.schlagWindow.analog_control_2.updateAWG, [], "analog1 update failed"),
            
            (self.schlagWindow.digital_control.load_gui_values_with_file, 
             [os.path.join(self.dirname_local, "schlagBox.txt")], 
             "schlagBox digital load failed"),
            (self.schlagWindow.digital_control.write_values, [], "digital write failed"),
            
            #schlag box load twice trying
            (self.schlagWindow.digital_control.load_gui_values_with_file, 
             [os.path.join(self.dirname_local, "schlagBox.txt")], 
             "schlagBox digital load failed"),
            (self.schlagWindow.digital_control.write_values, [], "digital write failed"),
            
            # AWG 窗口相关加载
            (self.awgWindow.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform1.txt")], 
             "waveform1 load failed"),
            (self.awgWindow.AWG_window_1.updateAWG, [], "waveform1 update failed"),
            
            (self.awgWindow.AWG_window_2.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform2.txt")], 
             "waveform2 load failed"),
            (self.awgWindow.AWG_window_2.updateAWG, [], "waveform2 update failed"),
            
            (self.awgWindow_addressing.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_addressing.txt")], 
             "waveform_addressing load failed"),
            (self.awgWindow_addressing.AWG_window_1.updateAWG, [], "addressing update failed"),
            
            (self.awgWindow_singleAddressing.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_singleAddressing.txt")], 
             "waveform_singleAddressing load failed"),
            (self.awgWindow_singleAddressing.AWG_window_1.updateAWG, [], "singleAddressing update failed"),
            
            (self.awgWindow_singleAddressing_250MHz.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_singleAddressing_250MHz.txt")], 
             "waveform_singleAddressing_250MHz load failed"),
            (self.awgWindow_singleAddressing_250MHz.AWG_window_1.updateAWG, [], "250MHz update failed"),
            
            (self.awgWindow_SP.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_SP.txt")], 
             "waveform_SP load failed"),
            (self.awgWindow_SP.AWG_window_1.updateAWG, [], "SP update failed"),
            
            (self.awgWindow_SP_DC.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_SP_DC.txt")], 
             "waveform_SP_DC load failed"),
            (self.awgWindow_SP_DC.AWG_window_1.updateAWG, [], "SP_DC update failed"),
            
            (self.awgWindow_PD.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_PD.txt")], 
             "waveform_PD load failed"),
            (self.awgWindow_PD.AWG_window_1.updateAWG, [], "PD update failed"),
            
            (self.awgWindow_VSG.AWG_window_1.load_params_with_file, 
             [os.path.join(self.dirname_local, "waveform_VSG.txt")], 
             "waveform_VSG load failed"),
            (self.awgWindow_VSG.AWG_window_1.updateAWG, [], "VSG update failed"),
        ]
        
        def execute_load_task(task):
            func, args, error_msg = task
            try:
                self.parent.processEvents()
                func(*args)
                return True
            except Exception as e:
                print(f"{error_msg}: {str(e)}")
                return False
        
        # 执行所有加载任务
        for task in load_tasks:
            execute_load_task(task)
        
        # 加载校准数据
        if load_calibrations:
            calib_file = os.path.join(self.dirname_local, "calibrations_list.txt")
            if os.path.isfile(calib_file):
                try:
                    self.parent.processEvents()
                    self.calibrationsWindow.loadtab_calibration(calib_file)
                except Exception as e:
                    print(f'calibrations_list load failed: {str(e)}')
        
        # 加载dummy lock
        dummy_lock_file = os.path.join(self.dirname_local, "dummy_lock.txt")
        if os.path.isfile(dummy_lock_file):
            try:
                self.load_lock_from_dummy(dummy_lock_file)
            except Exception as e:
                print(f'dummy_lock load failed: {str(e)}')
        
        # 尝试重启实验（当前注释掉）
        try:
            self.parent.processEvents()    
            # self.restartExperiment()
        except Exception as e:
            print(f'stop, write and start failed: {str(e)}')
        
        # 完成加载，更新UI
        try:
            print("Loading of the full sequence is finished!")        
            print(f"Loaded sequence is from\n\t{self.dirname_local}")        
                
            self.loadandsavelabel.setText(f"Sequence loaded:\n{self.dirname_local}")
            self.loadandsavelabel.setStyleSheet('QLabel {color: green; font: regular}')
        except Exception as e:
            print(f'Error updating UI after load: {str(e)}')




    def open_latest_sequence(self):
        """
        Load the latest sequence
        """        
        # 1) We first find the latest sequence in the DIR_SEQUENCES directory
        search_dir = os.path.join(DIR_SEQUENCES)
        max_mtime = 0
        for dir_seq_name,subdirs,files in os.walk(search_dir):
            for fname in files:
                full_name = os.path.join(dir_seq_name,fname)
                mtime     = os.stat(full_name).st_mtime
                if (mtime > max_mtime):
                    max_mtime = mtime
                    max_dir   = dir_seq_name
                   
        self.dirname = max_dir
        
        # 2) dirname is the folder to load
        if self.dirname:
            print('Loading : ',self.dirname)
            self.loadSequence()
            
    def initialize_NIcards(self):
        """
        At the beginning of teh sequence, we initialized the tasks on the NI cards
        We use the task object from the module PyDAQmx.
        
        For each task, we define some channels, and configure the trigger
        We have 24 Digital Outputs, but we can only join 16 within the same task.
        So taskDO1 corresponds to the first 16 DO channels, taskDO2 to the 8 following,
        and taskAO for the 8 Analogic Outputs channels.
        
        Dev1 is the NI card for digital outputs pci 6534. The port0 contains the 8 A outputs,
        port1 the 8 B outputs and port2 the 8 C outputs. Within the ports there are 8 lines,
        which are 8 DO Channels.
        
        ###Dev3 is the NI card for analogic outputs pci 6713.
        Dev2is the NI card for analogic outputs pci 6713.

        """
        
        #First task
        self.taskDO1 = PyDAQmx.Task()
        # to create the DO Channels, we have to precise in which device there are. 
        # /Dev1/port0/line0:7 are the 8 channels in the A port of pci 6534.
        # the constant DAQmx_Val_ChanPerLine means we encode in timeInstructions
        # all the digital values for all the time steps channel by channel,
        # and not all the digital values for all the channels time step by time step.
        self.taskDO1.CreateDOChan('/Dev1/port0/line0:7',"",PyDAQmx.DAQmx_Val_ChanPerLine)
        self.taskDO1.CreateDOChan('/Dev1/port1/line0:7',"",PyDAQmx.DAQmx_Val_ChanPerLine)
        # The trigger has to be sent on the PFI6 port of the NI card
        # the constant DAQmx_Val_Rising means the sequence will be trigged on
        # the rising edge of the triggering signal
        self.taskDO1.CfgDigEdgeStartTrig('/Dev1/PFI6',PyDAQmx.DAQmx_Val_Rising)
        
        # Second task
        self.taskDO2 = PyDAQmx.Task()
        self.taskDO2.CreateDOChan('/Dev1/port2/line0:7',"",PyDAQmx.DAQmx_Val_ChanPerLine)
        self.taskDO2.CfgDigEdgeStartTrig('/Dev1/PFI7',PyDAQmx.DAQmx_Val_Rising)
        
        # Third task
        self.taskAO = PyDAQmx.Task()
        # to create the AO Channels, we precise in which device these channels are.
        # We also precise the minimum and maximum values of the outputs (-10 and 10 here).
        # the constant DAQmx_Val_Volts means the unit is Volt.
        # self.taskAO.CreateAOVoltageChan('/Dev3/ao0:7',"",-10.,10.,PyDAQmx.DAQmx_Val_Volts,None)
        self.taskAO.CreateAOVoltageChan('/Dev2/ao0:7',"",-10.,10.,PyDAQmx.DAQmx_Val_Volts,None)
        # The trigger has to be sent on the PFI0 prot af the anaolgic card PCI 6713
        # self.taskAO.CfgDigEdgeStartTrig('/Dev3/PFI0',PyDAQmx.DAQmx_Val_Rising)   
        self.taskAO.CfgDigEdgeStartTrig('/Dev2/PFI0',PyDAQmx.DAQmx_Val_Rising)   
        
    def configure_timing_tasks (self):
        """
        Once the total duration of the sequence is set, we have to configure it on the NI cards.
        We have to tell how many samples correspond to the sequence for one channel (in the 
        CfgSampClkTiming function) and the total number of samples for all the channels in
        the CfgOutputBuffer function.
        Check on the NI website the definitions of the DAQmx functions used  
        """
        self.durationSequence = self.sampPerSeqDO * self.time_resolution #Duration of a sequence in µs
        # We inform the user on the GUI about the duration of the sequence (in ms)
        self.controlIterations.durationSeqLabel.setText("Duration of one cycle: "+str(self.durationSequence/1000)+" ms")
        
        self.rateDO = int(np.rint(1000000/self.time_resolution))  #sample rate in MHz for Digital Outputs
#        print(self.sampPerSeqDO) #Number of samples per sequence
        # to know the total number of samples for all of the channels for each task
        # we multiply sampPerSeqDO by the number of DO channels. There are 16 channels
        # for taskDO1 and 8 for taskDO2
        self.totSampPerSeqDO1 = int(16*self.sampPerSeqDO)
        self.totSampPerSeqDO2 = int(8*self.sampPerSeqDO)
        
        # In CfgSampClkTiming, we precise:
        # 1) the source for the sampling clock, here default value ""
        # 2) the number of samples per second, here 1000000 corresponding to 1 MHz (rateDO)
        # 3) the activeEdge, here Rising
        # 4) the sample mode, here DAQmx_Val_FiniteSamps, means we know the finite number of samples
        # we have to write for one channel for one sequence
        # 5) The number of samples for one channel, which is sampPerSeqDO
        # In CfgOutputBuffer, we precise the total number of samples for all the channels
        self.taskDO1.CfgSampClkTiming("",self.rateDO,PyDAQmx.DAQmx_Val_Rising,PyDAQmx.DAQmx_Val_FiniteSamps,self.sampPerSeqDO)
        self.taskDO1.CfgOutputBuffer(self.totSampPerSeqDO1)
        self.taskDO2.CfgSampClkTiming("",self.rateDO,PyDAQmx.DAQmx_Val_Rising,PyDAQmx.DAQmx_Val_FiniteSamps,self.sampPerSeqDO)
        self.taskDO2.CfgOutputBuffer(self.totSampPerSeqDO2)
        
        self.rateAO = int(np.rint(500000/self.time_resolution))  #sample rate in MHz for Analogic Outputs
        # For the AO channels, we write a value for each 2us, so we have to distinguish
        # between two cases, as a function of the parity of durationSequence                
     
        # to know the total number of samples for all the channels for taskAO
        # we multiply sampPerSeqAO by the number of AO channels.
        self.totSampPerSeqAO = self.nbChannelsAO*self.sampPerSeqAO
        
        # be careful, here, the number of samples per second is 500000, as rateAO is 500 kHz
        self.taskAO.CfgSampClkTiming("",self.rateAO,PyDAQmx.DAQmx_Val_Rising,PyDAQmx.DAQmx_Val_FiniteSamps,self.sampPerSeqAO)
        self.taskAO.CfgOutputBuffer(self.totSampPerSeqAO)
        
    def configure_digital_value(self):
        """
        From the information written in the GUI, we create a data nparray
        that will be written on the NI Card.        
        """
        # 1) Create a data array from the information on the GUI (DO Panel and invertDO).
        # Shape of this data array: 
        # [DIO A0_t0, DIO A0_t1, ... DIO A0_tf, DIO A1_t0, ..., DIO A1_tf, ..., DIO C7_tf]
        # There are sampPerSeqDO elements from DIO A0_t0 to DIO A0_tf 
        self.dataDO = writeDigitalData(self.nbChannelsDO, self.nbSteps, self.timeInstructionDO, self.invertDOChart, self.sample_per_step_table_DO)
        # print("self.nbChannelsDO = ",self.nbChannelsDO)
        print("self.nbSteps in configure_digital_value = ",self.nbSteps)
        print("id of self.nbSteps in configure_digital_value = ",id(self.nbSteps))
        # print("self.timeInstructionDO = ",self.timeInstructionDO)
        # print("self.timeInstructionDO.shape = ",self.timeInstructionDO.shape)
        # print("self.invertDOChart = ",self.invertDOChart)
        # print("self.sample_per_step_table_DO = ",self.sample_per_step_table_DO)
        # We have to split the dataDO into two parts, one for the first 16 DO channels, 
        # for taskDO1, and the other part for the other 8 DO channels for taskDO2
        self.dataDO1 = np.asarray(self.dataDO[:16*self.sampPerSeqDO],dtype = np.uint8)
        self.dataDO2 = np.asarray(self.dataDO[16*self.sampPerSeqDO:],dtype = np.uint8)
        
        

        # print('self.dataDO1:', np.array(self.dataDO1))
        # print('self.dataDO2:', np.array(self.dataDO2))
        print('self.dataDO1:', np.array(self.dataDO1).size)
        print('self.dataDO2:', np.array(self.dataDO2).size)
        

        # 2) write the data array on the NI card.
        # In the WriteDigitalLines function, we have to precise:
        # a) number of samples per channel, which is sampPerSeqDO here
        # b) autoStart bool, here it is 0 because the card is triggered
        # c) the timeout, maximum time you can wait until the data is written on the card, here 10 seconds.
        # d) the dataLayout, here DAQmx_Val_GroupByChannel, which means we write all the digital values for
        # one channel time step by time step (non interleaved mode)
        # e) the array to write on the card
        # the two last values have to be None
        self.taskDO1.WriteDigitalLines(self.sampPerSeqDO,0,10.0,PyDAQmx.DAQmx_Val_GroupByChannel,self.dataDO1,None,None)
        self.taskDO2.WriteDigitalLines(self.sampPerSeqDO,0,10.0,PyDAQmx.DAQmx_Val_GroupByChannel,self.dataDO2,None,None)
       
    def configure_analog_value(self):
        """
        From the information written in the GUI, we create a data nparray
        that will be written on the NI Card.  
        Same logic as in configure_digital_value
        """

        self.dataAO = writeAnalogData(self.nbChannelsAO,self.nbSteps,self.timeInstructionAO,self.sample_per_step_table_AO)
        self.dataAO1 = np.asarray(self.dataAO,dtype = np.float64)
        self.taskAO.WriteAnalogF64(self.sampPerSeqAO,0,-1.,PyDAQmx.DAQmx_Val_GroupByChannel,self.dataAO1,None,None)

    # def updateInstruTab(self,instru,param):
    #     if instru ==  "Blue Frequency":
    #         #self.addInstrumentsWindow.paramInstru[3][1] = param
    #         self.addInstrumentsWindow.list_widgets_per_instru[3][-1].setText(str(param))
    
    #     elif instru ==  "MW Generator 1":
    #         self.addInstrumentsWindow.list_widgets_per_instru[5][-1].setText(str(param))
            
    #     elif instru ==  "MW Generator 2":
    #         self.addInstrumentsWindow.list_widgets_per_instru[7][-1].setText(str(param))
            
    #     elif instru ==  "Red Frequency":
    #         self.addInstrumentsWindow.list_widgets_per_instru[4][-1].setText(str(param))
            
    #     elif instru ==  "MW Carrier":
    #         self.addInstrumentsWindow.list_widgets_per_instru[6][-1].setText(str(param))
            
    #     elif instru ==  "Raman frequency":
    #         self.addInstrumentsWindow.list_widgets_per_instru[9][-1].setText(str(param))
            
    #     elif instru ==  "AWG Raman mod":
    #         self.addInstrumentsWindow.list_widgets_per_instru[8][-1].setText(str(param))
            
    #     elif instru ==  "Vx":
    #         self.addInstrumentsWindow.list_widgets_per_instru[0][-1].setText(str(param))
            
    #     elif instru ==  "Vy":
    #         self.addInstrumentsWindow.list_widgets_per_instru[1][-1].setText(str(param))
            
    #     elif instru ==  "Vz":
    #         self.addInstrumentsWindow.list_widgets_per_instru[2][-1].setText(str(param))
    #     elif instru ==  "Raman":
    #         self.addInstrumentsWindow.list_widgets_per_instru[10][-1].setText(str(param))
    #功能添加，取消硬编码仪器位置
    def get_instru_index_by_name(self, target_instru_name):
        """
        根据仪器名称，查找paramInstru中对应的索引
        :param target_instru_name: 目标仪器名称（如"Blue Frequency"、"Raman"）
        :return: 找到的索引（int）；未找到返回-1（无异常抛出，便于后续判断）
        """
        try:
            # 1. 获取paramInstru列表（从层级结构中安全获取，避免属性不存在报错）
            add_instru_window = self.addInstrumentsWindow
            param_instru = getattr(add_instru_window, "paramInstru", [])
            #print(param_instru)
            # 2. 遍历列表，匹配仪器名称（忽略大小写，提高兼容性；处理单/双参数格式）
            for idx, instru_info in enumerate(param_instru):
                # instru_info[0] 是仪器名称（如["Blue Frequency", 11.0]中的第0项）
                if isinstance(instru_info, list) and len(instru_info) > 0:
                    current_name = str(instru_info[0]).strip()  # 去空格，避免格式差异
                    if current_name.lower() == target_instru_name.lower():
                        return idx  # 找到匹配，返回索引
            
            # 3. 未找到匹配的仪器名称
            print(f"未找到仪器：{target_instru_name}control（paramInstru共{len(param_instru)}项）")
            return -1
    
        except Exception as e:
            # 捕获层级调用、属性不存在等异常，确保代码稳定不崩溃
            print(f"查找仪器索引失败：{str(e)}")
            return -1 
        
    def updateInstruTab(self,instru,param):
        if instru ==  "Blue Frequency":
            #self.addInstrumentsWindow.paramInstru[3][1] = param
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            #self.addInstrumentsWindow.list_widgets_per_instru[3][-1].setText(str(param))
    
        elif instru ==  "MW Generator 1":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "MW Generator 2":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "Red Frequency":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "MW Carrier":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "Raman frequency":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "AWG Raman mod":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "Vx":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "Vy":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
            
        elif instru ==  "Vz":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")
        elif instru ==  "Raman":
            instru_index = self.get_instru_index_by_name(instru)
            if instru_index >= 0:
                self.addInstrumentsWindow.list_widgets_per_instru[instru_index][-1].setText(str(param))
            else:
                print(f"无法操作仪器：{instru}")




    def create_memory_tables(self):
        """
        We store here on some memory variables the values of the different arrays
        we use to configure the tasks on the NI cards. This way, we will know
        the next time we want to write the sequence on the cards what has changed, not 
        to have to reconfigure completely the cards (which can take some time, about 1s,
        for nothing if there was no change in the sequence)
        """
        self.nbSteps_memory = self.nbSteps
        self.time_resolution_memory = self.time_resolution
        
        self.duration_steps_memory = np.zeros((1,self.nbSteps), dtype = int)
        for j in range(self.nbSteps):
            self.duration_steps_memory[0][j] = self.timeInstructionDO[0][j] 
            
        self.digital_value_memory = np.zeros((self.nbChannelsDO,self.nbSteps), dtype = int)
        for i in range(self.nbChannelsDO):
            for j in range(self.nbSteps):
                self.digital_value_memory[i][j] = self.timeInstructionDO[i+1][j]
                
                
        self.analog_value_memory = np.zeros((self.nbChannelsAO,self.nbSteps), dtype = float)
        for i in range(self.nbChannelsAO):
            for j in range(self.nbSteps):
                self.analog_value_memory[i][j] = self.timeInstructionAO[i][j]
                
        self.inversion_memory = np.zeros((1,self.nbChannelsDO), dtype = int)
        for i in range(self.nbChannelsDO):
            self.inversion_memory[0][i] = self.invertDOChart[0][i]        

    def writeSequence (self):
        """
        Once we configure the sequence as we want with the GUI we:
        1) Initialize all counting variables and progress bars to 0
        2) Share the information of the sequence with the Detektor program
        3) Get the information in the GUI (controlDAO variables) to the ExpControl main window
        4) Complete last column
        5) Get changes in the tasks to write the new sequence in the NI cards if needed
        6) create the memory tables
        """
        
        # 1) Initialize all counting variables and progress bars to 0
        self.controlIterations.compteurIterations=0
        self.controlIterations.progressBarIterations.setValue(self.controlIterations.compteurIterations)

        # initialize the SL counting variables if they exist (boolean SLPanelCreatedFlag)
        if self.SLPanelCreatedFlag==1:
            for i in range(len(self.paramSL)):
                self.SLPanel.compteurSL[i] = 0
                self.SLPanel.progressBarSL[i].setValue(self.SLPanel.compteurSL[i])
                self.SLPanel.progress_SL_label[i].setText(str(self.SLPanel.compteurSL[i])+"/"+str(self.list_params_SL[i][3]))

#        TO DO: We want to define the name of the experiment from the CondeTrol program
#        instead of from the Detektor program
#        self.appear_dialog_exp_name()
        
        # 2) Share the information of the sequence with the Detektor program and save exp sequence to temporary folder
        self.write_info_exchange()
        self.saveExpSequence()        
       
        # 3) Get the information in the GUI (controlDAO variables) to the ExpControl main window
        self.timeInstructionDO = self.controlDAO.timeInstructionDO
        self.timeInstructionAO = self.controlDAO.timeInstructionAO
        self.invertDOChart = self.controlDAO.invertDOChart
        print("INwriteSequence--self.timeInstructionDO[0] = ", self.timeInstructionDO[0])
        # print("INwriteSequence--self.timeInstructionAO = ", self.timeInstructionAO)
        # print("INwriteSequence--self.invertDOChart = ", self.invertDOChart)
        print("INwriteSequence--self.nbSteps = ", self.nbSteps)

        self.nbSteps = self.controlDAO.nbSteps
        
        print("self.nbSteps in writeSequence= ", self.controlDAO.nbSteps)
        print("id self.nbSteps in writeSequence= ", id(self.controlDAO.nbSteps))
        
        
        # self.nbSteps = int(self.controlDAO.leStep.text())
        self.time_resolution = int(self.time_resolution_LE.text())
        
        # 4) Complete last column
        self.complete_last_column()
        # 5) Get changes in the tasks to write the new sequence in the NI cards if needed
        
        self.get_task_changes()
        # 6) create the memory tables
        self.create_memory_tables()
        
#        print("SL in use: "+str(self.SLUsed))

        
        self.startButton.setEnabled(True)
               
        
        
    def complete_last_column(self):
        """
        Complete the last column of the Digital Outputs and Analog Outputs Panels
        1) The value in this colum must be the same as in the first column
        2) the duration of this last step must be such as the total duration of the sequence
           in us is a multiple of 4
        """
        
        # 1) The value in this colum must be the same as in the first column
        for i in range(self.nbChannelsDO):
            if self.timeInstructionDO[i+1][self.nbSteps-1] != self.timeInstructionDO[i+1][0]:
                self.timeInstructionDO[i+1][self.nbSteps-1] = self.timeInstructionDO[i+1][0]
                
        for i in range(self.nbChannelsAO):
            if self.timeInstructionAO[i][self.nbSteps-1] != self.timeInstructionAO[i][0]:
                self.timeInstructionAO[i][self.nbSteps-1] = self.timeInstructionAO[i][0]
                
                
        # 2) the duration of this last step must be such as the number of samples in the sequence
        #    in us is a multiple of 4  
        self.sample_per_step_table_DO = []
        self.sample_per_step_table_AO = []       
        for duration in self.timeInstructionDO[0]:
            self.sample_per_step_table_DO.append(duration//self.time_resolution)
            self.sample_per_step_table_AO.append(duration//(2*self.time_resolution))
            
            
            
        self.sampPerSeqDO = sum(self.sample_per_step_table_DO)
        self.sampPerSeqAO = sum(self.sample_per_step_table_AO)
        self.sample_per_step_table_DO[self.nbSteps-1] += 4-self.sampPerSeqDO%4
        self.sample_per_step_table_AO[self.nbSteps-1] += 2 - self.sampPerSeqAO%2
        
        self.sampPerSeqDO = sum(self.sample_per_step_table_DO)
        self.sampPerSeqAO = sum(self.sample_per_step_table_AO)
                
    def get_task_changes(self):
        """
        As we don't want to reconfigure all the NI cards every time we write a sequence,
        we compare our current configuring arrays to the ones we used before to write
        the sequence (so called memory arrays).
        As a function of the nature of the changes, we will have to reconfigure the cards
        more deeply. We work with five configuring arrays:
        a) the number of steps (we will have to reconfigure all the cards again if it has changed)
        b) the duration step array (which is timeInstructionDO[0]). We will have
           to reconfigure all the cards again if it has changed.
        c) the digital values. We only have to rewrite the digital data if changed 
        d) the invert_logic_array. We only have to rewrite the digital data if changed 
        e) the analogical values. We only have to rewrite the analogical data if changed 
        
        In this function:
        1) We compare the configuring arrays to the memory ones
        2) We configure the cards if needed
        """
        
        # 1) We compare the configuring arrays to the memory ones
        # These five booleans allows to know if there was any change in the 
        # five configuring arrays
        self.nbSteps_changes_flag = False
        self.duration_changes_flag = False
        self.time_resolution_changes_flag = False
        self.inversion_changes_flag = False
        self.digital_changes_flag = False
        self.analog_changes_flag = False
        
        if self.nbSteps != self.nbSteps_memory:
            self.nbSteps_changes_flag = True
            
        if self.time_resolution != self.time_resolution_memory:
            self.time_resolution_changes_flag = True
        
        # print('INget_task_changes--self.timeInstructionDO[0] = ', self.timeInstructionDO[0])
        # print('INget_task_changes--self.duration_steps_memory = ', self.duration_steps_memory)
        # if np.any(self.timeInstructionDO[0]!=self.duration_steps_memory):   
        if not np.array_equal(self.timeInstructionDO[0], self.duration_steps_memory):   
            self.duration_changes_flag = True
            # print("self.duration_changes_flag = ", self.duration_changes_flag)

        # print('self.timeInstructionDO[1:] = ', self.timeInstructionDO[1:])
        # print('self.digital_value_memory = ', self.digital_value_memory)
        # if np.any(self.timeInstructionDO[1:]!=self.digital_value_memory):
        if not np.array_equal(self.timeInstructionDO[1:], self.digital_value_memory):
            self.digital_changes_flag = True

        # print('self.invertDOChart = ', self.invertDOChart)
        # print('self.inversion_memory = ', self.inversion_memory)
        # if np.any(self.invertDOChart != self.inversion_memory):
        if not np.array_equal(self.invertDOChart, self.inversion_memory):
            self.inversion_changes_flag = True

        # print('self.timeInstructionAO = ', self.timeInstructionAO)
        # print('self.analog_value_memory = ', self.analog_value_memory)
        # if np.any(self.timeInstructionAO != self.analog_value_memory):
        if not np.array_equal(self.timeInstructionAO, self.analog_value_memory):
            self.analog_changes_flag = True
            
#        print(self.nbSteps_changes_flag,self.duration_changes_flag,self.time_resolution_changes_flag,self.digital_changes_flag,self.inversion_changes_flag,self.analog_changes_flag)
        
        print("self.nbSteps in get_task_changes = ",self.nbSteps)
        print("id of self.nbSteps in get_task_changes = ",id(self.nbSteps))
        
        
        # 2) We configure the cards if needed
        # case a) or b)    
        if self.nbSteps_changes_flag or self.duration_changes_flag or self.time_resolution_changes_flag:
            self.configure_timing_tasks()
            self.configure_digital_value()
            self.configure_analog_value()
#            print("Changement total")
        else:
            # case c) or d)
            if self.digital_changes_flag or self.inversion_changes_flag:
                self.configure_digital_value()
#                print("Changement digital")
            # case e)
            if self.analog_changes_flag:
                self.configure_analog_value()
#                print("Changement analogique")
    
    def appear_dialog_exp_name(self):
        """
        Not in use for now
        It will be for choosing the name of the experiment from this program.
        """
        self.dialog_window = DialogExpName.Dialog_window(self)
        self.list_exp_names = []
        if self.dialog_window.accepted:
            self.list_exp_names.append(self.dialog_window.exp_name_LE.text())
#            if self.SLUsed:
#                for lineEdit in self.dialog_window.list_name_LE:
#                    self.list_exp_names.append(lineEdit.text())
            
#            print(self.list_exp_names)
            self.dirname = self.dialog_window.experimentDirectory + '\\expParams'
            if not os.path.exists(self.dirname):
                os.makedirs(self.dirname)
            self.saveSequenceAuto()
            
    def write_info_exchange(self):
        """
        Share info with Detektor program. 
        We have to tell it (line by line):
        1) the total number of iterations (controlIterations.nbIterations)
        2) the nb of nested SuperLoops
        3) the nb of SuperLoop iterations for each nested SuperLoop
        4) all the values the parameter on which we are doing a SuperLoop will have
        (one line per SuperLoop)
        
        If we are not doing any SuperLoop, the nb of nested SuperLoop is 0
        and the nb of SuperLoop iterations is 1
        """
        # 目标目录探针：D:/Controller_Share 不可写（开发机/无该共享盘）时退回项目内
        try:
            os.makedirs(DIR_INFO_EXCHANGE, exist_ok=True)
            probe = os.path.join(DIR_INFO_EXCHANGE, '.probe')
            with open(probe, 'w') as _pf:
                _pf.write('ok')
            os.remove(probe)
            _dir_info = DIR_INFO_EXCHANGE
        except OSError:
            _dir_info = os.path.join(_ROOT, 'params', 'InfoExchange')
            os.makedirs(_dir_info, exist_ok=True)
            print(f"[write_info_exchange] 警告: {DIR_INFO_EXCHANGE} 不可写，信息文件退回 {_dir_info}")
        with open(_dir_info + '/InfoCounter1.dat', 'w') as f:
#            share the Name of the experiment (not in use for now)
#            f.write('Name of experiment'+'\t'+str(self.list_exp_names[0])+'\n')
            # 1) the total number of iterations (controlIterations.nbIterations)
            f.write('Accumulations'+'\t'+str(self.controlIterations.nbIterations)+'\n')
            
            # if we are doing some SuperLoop
            if self.SLUsed:
                
                
                # 2) the nb of nested SuperLoops
                self.nbLoops = len(self.list_params_SL)
                f.write('Nb of Loops'+'\t'+str(self.nbLoops)+'\n')
                
                # 3) the nb of SuperLoop iterations for each nested SuperLoop
                # which is list_params_SL[index_SuperLoop][3]
                f.write('SuperLoop Iterations')
                for i in range(self.nbLoops):                    
                    f.write('\t'+str(self.list_params_SL[i][3]))
                f.write('\n')
                
                # 4) all the values the parameter on which we are doing a SuperLoop will have
                #    (one line per SuperLoop),
                #    which is the list of values in list_params_SL[index_SuperLoop][4]
                for i in range(self.nbLoops):
#                    we want to precise a name of experiment for each nested SuperLoop
#                    not in use for now
#                    f.write('Parameter values SL'+str(i+1)+'\t'+str(self.list_exp_names[i+1]))
                    f.write('Parameter values SL'+str(i+1))                    
                    for values in self.list_params_SL[i][4]:                        
                        if self.list_params_SL[i][0] == 'Selected rois':
                            f.write('\t'+json.dumps(values.tolist()))
                        else:
                            f.write('\t'+str(values))
                    f.write('\n')
                    
                
                for i in range(self.nbLoops):
                    if self.list_params_SL[i][0] == 'Duration Step':
                        f.write('Duration of one cycle SL'+str(i+1))
                        # print("self.list_params_SL[i][4]:",self.list_params_SL[i][4])
                        # print("self.durationSequence:",self.durationSequence)
                        for values in self.list_params_SL[i][4]:                        
                                f.write('\t'+str(self.durationSequence+values-self.list_params_SL[i][4][0]))
                        f.write('\n')
                    
                
            # if we are not doing any SuperLoop    
            else:
                f.write('Nb of Loops'+'\t'+str(0)+'\n')
                f.write('SuperLoop Iterations'+'\t'+str(1)+'\n')
                
        f.close()

    def runExperiment(self):
        
        """
        Once the start button is clicked, we launch the thread. It will be active
        until all the experiments are performed (nbIterations experiments per SL iterations)
        and while performMeasurement (boolean) is True. The boolean performMeasurment
        is changed to False with the stopExperiment function, connected to the stopButton
        """

        self.writeButton.setEnabled(False)
        self.stopButton.setEnabled(True)
        self.startButton.setEnabled(False)
        self.performMeasurement = True
        self.startButton.setText("Running")
        # t53 P4a: 实验运行 → 设备页指示灯菜单锁/守卫（P3b 接线）
        self._sync_device_page_experiment_lock()

        #we start the "stop clock" to know how log it takes to start the runExperiment thread
        self.start_time = time.time()
        if not _SIM_MODE and self.runningThread is not None:
            self.runningThread.start()
        else:
            # sim-mode 下无 runningThread；100ms 后模拟"实验完成"以恢复按钮
            # t3 验证装置可连续测多轮
            QtCore.QTimer.singleShot(100, self._sim_experiment_done)
        self.start_time_signal.emit(self.start_time)

    def _sim_experiment_done(self):
        """sim-mode 专用：无 thread 跑循环，模拟'立即完成'实验。"""
        print("[SIM] Experiment simulated complete (no runningThread in sim mode)")
        # R30: 原 self.is_ready_signal.emit(False) 是 typo（ExpControl 没有
        # is_ready_signal 属性——那是 runningThread 的属性，sim 模式无 thread）。
        # 改调真实存在的方法 is_ready_label_update(False)（L3117）。
        self.is_ready_label_update(False)
        self.done()

        

    def restartExperiment(self):
        self.stopExperiment()#Button STOP
        if hasattr(self, 'schlagWindow') and self.schlagWindow is not None:
            self.schlagWindow.digital_control.write_values() #Button Write Schlag        
        if hasattr(self, 'addLoopsWindow') and self.addLoopsWindow is not None:
            self.addLoopsWindow.setSLParameters() #Button OK in Loops
        if hasattr(self, 'addInstrumentsWindow') and self.addInstrumentsWindow is not None:
            self.addInstrumentsWindow.setInstruParam() #Button OK in Instruments tab
        self.writeSequence() #Button WRITE
        self.parent.processEvents() # refresh the whole windows
        
        #todo:
        if hasattr(self, 'awgWindow_addressing') and self.awgWindow_addressing is not None:
            self.awgWindow_addressing.AWG_window_1.updateAWG()
        
        self.runExperiment() #Button START

        

       
     
        

    def saveExpSequence(self):
#        self.dirname = 'C:/Users/CHADOQ/Dropbox/CHADOQ/Andor-python/Detektor/expParams'
        target = os.environ.get("EXP_PARAMS_DIR", "D:/Control_exp/expParams")
        try:
            os.makedirs(target, exist_ok=True)
            # 探针：确认目标盘可写（无 D: 盘的开发机会在这里失败）
            probe = os.path.join(target, ".write_probe")
            with open(probe, "w") as _f:
                _f.write("ok")
            os.remove(probe)
            self.dirname = target
        except OSError:
            # 目标盘不可用 → 退回项目 params/（模拟/开发机也保证可存）
            fallback = os.path.join(_ROOT, "params", "expParams")
            os.makedirs(fallback, exist_ok=True)
            self.dirname = fallback
            print(f"[saveExpSequence] 警告: {target} 不可写，实验参数退回保存到 {fallback}")
        self.saveSequenceAuto()
        
        
        
    
    def updateInterface(self,x):                   # A travailler, il faut faire une update plus maligne是法语，意为 “待优化，需要更灵活的更新方式”，说明当前代码是临时方案，后续需改进
        print("update interface a travailler")
        self.durationSequence = sum(self.timeInstructionDO[0])
        self.controlIterations.durationSeqLabel.setText("Duration of one cycle: "+str(self.durationSequence/1000)+" ms")
        self.layout.removeWidget(self.controlDAO)        
        self.controlDAO.hide()
        #print("")
        ### ! Someone did bullshit! Here the self.controlDAO is recreated, all the varibles will not be updated since the pointers are different.
        ###   We need to comment the Following code! and it works. 20251116
        # self.controlDAO=DAOControl.ControlDAO(self,
        #                                       self.labelActionDOChart,
        #                                       self.labelStepDAOChart,
        #                                       self.timeInstructionDO,
        #                                       self.invertDOChart,
        #                                       self.labelActionAOChart,
        #                                       self.timeInstructionAO,
        #                                       self.nbChannelsAO,
        #                                       self.nbChannelsDO,
        #                                       self.nbSteps,
        #                                       self.tab_DAOcontrol)   ### 
        print("INupdateInterface: self.controlDAO.nbSteps = ", self.controlDAO.nbSteps)
        print("INupdateInterface: id self.controlDAO.nbSteps = ", id(self.controlDAO.nbSteps))
        self.layout.addWidget(self.controlDAO)
        self.controlDAO.editPanel()

    def uncontrolCondetrol(self):
        filename = DIR_INFO_EXCHANGE + '/Done.dat'
        print('control')
        generalFunc.save(filename,[[2]], header = None)

    def controlCondetrol(self):
        filename = DIR_INFO_EXCHANGE + '/Done.dat'
        print('control')
        generalFunc.save(filename,[[1]], header = None)
        
    def controlDetektor(self):
        filename = DIR_INFO_EXCHANGE + '/DoExperiment.dat'
        print('control')
        generalFunc.save(filename,[[1]], header = None)        
        

    def Anaconpretek(self):
        anaconpath = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
        if self.writeButton.isEnabled() == True:
            if os.path.exists(anaconpath):
                print('launch FOM')
                self.AnaconFOM()
                self.AnaconDelete()
#        self.AnaconFlag = True
                
    def Anacontek(self):
        """
        Main function of Anacontek, triggered by AnaconThread.
        This function analyse the data experiment, wait for RedCrab, send the new pulses 
        and launch a new experiment on Detektor.
        """
#        anaconpath = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
#        if self.writeButton.isEnabled() == True:
#            if os.path.exists(anaconpath):
#                print('launch FOM')
#                self.AnaconFOM()
#                self.AnaconDelete()
#            while self.AnaconFlag == False:
#                print('waitFlag')
#                time.sleep(0.2)
        if self.writeButton.isEnabled() == True:
            self.AnaconPulse()
            time.sleep(1.5)
            self.writeSequence()
            time.sleep(1.5)
            self.runExperiment()
            print('launched!')
            if self.ACTcheck.isChecked():
                self.controlDetektor()
            self.uncontrolCondetrol()
#            self.AnaconFlag = False


    def AnaconLoop(self):
        if self.ACTcheck.isChecked():
            self.AnaconDelete()
            self.AnaconLaunch()

    def AnaconLaunch(self):
        """
        This function creates a Thread that look at Detektor and see when the experiment is finished to do an automatic re-trigger.
        """
        self.controlCondetrol()
        self.perform_AnaconThread = True
        self.perform_CrabThread = True
        self.Anacontek_thread.start()
        self.Crab_thread.start()
        print('AnaconLaunch')

        
    def AnaconDone(self):
        
#        self.lock_from_ext_button.setEnabled(True)
#        self.stop_lock_button.setEnabled(False)
        self.Anacontek_thread.terminate()

#    def AnaconCrab(self):
#        print('DONE anacrab')
#        self.AnaconFlag = True        


        
    def CrabDone(self):
        
#        self.lock_from_ext_button.setEnabled(True)
#        self.stop_lock_button.setEnabled(False)
        self.Crab_thread.terminate()
        
    def AnaconData(self):
        """
        This function is a sum up of the useful Analiza functions to create the booleans.
        """
        filename = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
        filepath = DIR_INFO_EXCHANGE + '/anacondata'

#        with open(filename) as f:
#            ncols = len(f.readline().split('\t'))
#
#        red=[i for i in range(1,ncols)]
#        data = pd.read_csv(filename, header=None, delimiter = '\t',usecols = red)
        data = np.loadtxt(filename, delimiter = '\t', usecols = (1,2,3,4,5))
        self.data = data
#        self.data = pd.DataFrame.as_matrix(data)
#        f.close()
        
        self.initial_fluo  = data[:,2::5] - data[:,1::5]
        self.assembled_fluo = data[:,3::5] - data[:,1::5]
        self.recap_fluo = data[:,4::5] - data[:,1::5]  
        
        initial_bool = self.initial_fluo > 0
        assembled_bool = self.assembled_fluo > 0
        recapture_bool = self.recap_fluo > 0  
        
        self.initial_bool = initial_bool.astype(int)
        self.assembled_bool = assembled_bool.astype(int)
        self.recapture_bool = recapture_bool.astype(int)
        self.x_column = self.data[:,0]
        np.save(os.path.join(filepath, 'x_values.npy'), self.data[:,0])
        np.save(os.path.join(filepath, 'initial_bool.npy'), self.initial_bool)
        np.save(os.path.join(filepath, 'assembled_bool.npy'), self.assembled_bool)
        np.save(os.path.join(filepath, 'recap_bools.npy'), self.recapture_bool)

    def AnaconFOM(self):
        """
        This function creates and saves the FOM sent to RedCRAB.
        """
        
        self.AnaconData()
        self.FOM = self.calculate_mean_recapture(2,3)
        print(self.FOM)
        outfile1 = CRAB_DIR + '/fom/fom.txt'
        outfile2 = CRAB_DIR + '/fom/std.txt'
        generalFunc.save(outfile1,[[self.FOM[0]]], header = None)
        generalFunc.save(outfile2,[[self.y_error[0]]], header = None)
        print('FOM saved')

    def AnaconDelete(self):
        """
        After creating the FOM, this function delete the file in order to let Detektor create another one.
        """
        anaconpath = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
        if os.path.exists(anaconpath):
            os.remove(anaconpath)
        
    def AnaconPulse(self):
        filename = DIR_INFO_EXCHANGE + '/UpdatePulse.dat'
        generalFunc.save(filename,[[1]], header = None)
        print('Pulse supdate')
        
    def calculate_mean_recapture(self, start=1, stop=2):
        '''
        Calculate the recapture probability averaged over all ROIs between two images.

        Code for the images :
            1 -> initial image
            2 -> assembled image
            3 -> recapture image
        '''
        if start == 1 :
            start_bool = np.asarray(self.initial_bool).astype(float)
        elif start == 2 :
            start_bool = np.asarray(self.assembled_bool).astype(float)
        elif start == 3 :
            start_bool = np.asarray(self.recapture_bool).astype(float)

        if stop == 1 :
            stop_bool = np.asarray(self.initial_bool).astype(float)
        elif stop == 2 :
            stop_bool = np.asarray(self.assembled_bool).astype(float)
        elif stop == 3:
            stop_bool = np.asarray(self.recapture_bool).astype(float)

        x_list= np.unique(self.x_column)
        mean_list = np.zeros(len(x_list))
        N_list = np.zeros(len(x_list))

        for i, x in enumerate(x_list) :
            indices = np.where(self.x_column ==x)
            start_bool_i = start_bool[indices]
            stop_bool_i = stop_bool[indices]
            #For each atom, calculate the mean recapture and the number N of valid run (atoms is present in the fail image)
            #by summing over all runs i such that self.x_column[i] = x.
            number_atoms = len(start_bool[0])
            mean_list[i] = 0
            N_list[i] = 0
            
            for atom in range(number_atoms):
                good_experiment = np.where(start_bool_i[:,atom])
                N_list[i] += np.sum(start_bool_i[:,atom])
                mean_list[i] += np.sum(stop_bool_i[good_experiment,atom])
            
            mean_list[i] *= 1./N_list[i]
            
        self.y_error = np.sqrt((mean_list * (1-mean_list)) / N_list)
        self.x_data = x_list
        self.number_of_points = N_list

        return mean_list

        
    def is_ready_label_update(self,boolean):
        if boolean:
            self.isreadylabel.setText("ready :)")
            self.isreadylabel.setStyleSheet('QLabel {color: green; font: bold}')          
        else:
            self.isreadylabel.setText("not ready :(")
            self.isreadylabel.setStyleSheet('QLabel {color: red; font: bold}')
        self.parent.processEvents()
        
        
    def updateCompteurSL(self,x):
        """
        In the thread, we have changed the value of the compteurSL (index x because we are
        updating the x SuperLoop). Now we asked the GUI to update the value on
        the progressBar
        """
        self.SLPanel.progressBarSL[x].setValue(self.SLPanel.compteurSL[x])
        self.SLPanel.progress_SL_label[x].setText(str(self.SLPanel.compteurSL[x])+"/"+str(self.list_params_SL[x][3]))
        
    def resetCompteurSL(self,x):
        """
        In the thread, we have changed the value of the compteurSL (index x because we are
        updating the x SuperLoop). Now we asked the GUI to update the value on
        the progressBar
        """
        self.SLPanel.progressBarSL[x].setValue(self.SLPanel.compteurSL[x])
        self.SLPanel.progress_SL_label[x].setText(str(self.SLPanel.compteurSL[x])+"/"+str(self.list_params_SL[x][3]))
        
    def completeCompteurSL(self):
        """
        At the end of the sequence, we make all the SLprogressBars complete
        """
        for i in range(len(self.paramSL)):
            self.SLPanel.progressBarSL[i].setValue(self.list_params_SL[i][3])
            self.SLPanel.progress_SL_label[i].setText(str(self.list_params_SL[i][3])+"/"+str(self.list_params_SL[i][3]))

    def resetCompteurIterations(self):
        """
        In the thread, we have changed the value of the compteurIterations.
        Now we asked the GUI to update the value on the progressBar
        """
        self.controlIterations.progressBarIterations.setValue(self.controlIterations.compteurIterations)
        self.controlIterations.progress_iterations_label.setText(str(self.controlIterations.compteurIterations)+"/"+str(self.controlIterations.nbIterations))

    def updateCompteurIterations(self):
        """
        In the thread, we have changed the value of the compteurIterations.
        Now we asked the GUI to update the value on the progressBar
        """
        self.controlIterations.progressBarIterations.setValue(self.controlIterations.compteurIterations)
        self.controlIterations.progress_iterations_label.setText(str(self.controlIterations.compteurIterations)+"/"+str(self.controlIterations.nbIterations))
             
    def stopExperiment(self):
        """
        The boolean performMeasurement is evaulated at each step in the runExperimentThread.
        If it is False, the tread will go out its loop, and finish.
        """
        self.performMeasurement = False
        # t53 P4a: 实验停止 → 设备页解锁（菜单恢复）
        self._sync_device_page_experiment_lock()
        
    def done(self):
        """
        Once the runExperimentThread is finished, we make the write and start buttons
        clickable again 2.8
        """
        self.startButton.setText("Start")
        self.stopButton.setEnabled(False)
        self.writeButton.setEnabled(True)
        if not _SIM_MODE and getattr(self, 'runningThread', None) is not None:
            self.runningThread.terminate()
            
def main():        
    
    app=QtWidgets.QApplication(sys.argv)   

    font = QFont()
    font.setFamily('Arial')  # 设置字体类型
    font.setPointSize(10)   # 设置字体大小
    
    # 设置应用程序的默认字体
    app.setFont(font)
    fen=ExpControl(app)
    
    try :
        ret = app.exec_()
    except Exception as err:
        print('Error occurred',type(err))
    finally :
        #We have to clear the tasks when we close the program
        #or we will have problems when we restart it (if the tasks are not cleared
        #the program won't be able to create them again at the beginning)
        # t2: sim-mode 下 taskDO*/taskAO 为 None（见 A2 占位），加 hasattr 守卫
        if not _SIM_MODE:
            for attr in ('taskDO1', 'taskDO2', 'taskAO'):
                t = getattr(fen, attr, None)
                if t is not None:
                    t.ClearTask()
        print('It has been great to work with you guys')
        print("Tasks cleared")
    return ret

if __name__ == '__main__':
    main()