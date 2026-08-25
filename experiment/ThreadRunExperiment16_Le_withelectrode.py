# -*- coding: utf-8 -*-
"""
Created on Wed Nov 23 10:07:55 2016

this version add dummy next, make it possible to compute previously
@author: CHADOQ
"""
import time
import numpy as np
import PyDAQmx
from PyQt5 import QtCore
import pyvisa as visa
import os
import socket
import sys
import serial
from bridge.core import get_bridge  # t43: DeviceBridge for configInstru migration
from bridge._migrate import get_migrator  # t43: migration helper

USUAL_DIR = os.getcwd()
DUMMY_FILE = USUAL_DIR + '//params//Dummy//dummy.txt'
DUMMY_NEXT_FILE = USUAL_DIR + '//params//Dummy//dummy_next.txt'
DIR_INFO_EXCHANGE = 'D:/Controller_Share/InfoExchange'  # 通信目录
import generalFunc


def oneSLIteration(x, list_params_SL, compteurSL, timeInstructionDO, timeInstructionAO, paramInstru, paramDG, nbSteps):
    """
    处理SuperLoop迭代中的参数更新，新增Raman双参数支持   
    """
    """
    This function is called in the main loop of the runExperimentThread once
    the counting iteration element of the SuperLoop x has been updated.
    The function knows in which SuperLoop we are (index of SuperLoop is x),
    and in which iteration within this SuperLoop we are (the compteurSL[x]
    iteration).
    As this function also knows list_params_SL, it knows what kind of parameter 
    we are varying, (the key_parameter is list_params_SL[x][0]), and the value 
    the parameter is supposed to take at this SuperLoop Iteration 
    (list_params_SL[x][4][compteurSL[x]]) 
    The aim of this function is then, once compteurSL[x] is changed, to write
    accordingly the new value of the changed parameter in one of the different 
    configuring arrays (timeInstructionDO, timeInstructionAO, paramInstru or paramDG).
    
    Matching Table between key_parameter and configuring arrays:
    
    key_parameter              configuring array
    Duration Step              timeInstructionDO[0][:]
    State DO                   timeInstructionDO[1:][:]
    Value AO                   timeInstructionAO[:][:]
    Delay Generator            paramDG[:][:]
    Blue Frequency             paramInstru[index Blue Frequency][1]
    MW Generator               paramInstru[index MW Generator][1]
    Freq AWG                   paramInstru[index Freq AWG][1]
    
    
    The new value of the parameter is paramChanged = list_params_SL[x][4][compteurSL[x]]
    To know where we have to write the new value in the configuring array, we look at
    list_params_SL[x][1] (gives in a list the different steps (so the columns indexes)
    where we have to modify the array) and list_params_SL[x][2] (gives in a list the 
    different channels (so the lines indexes) where we have to modify the array).
    BE CAREFUL, in Python indexes start at 0 so we have to DECREASE BY 1 all the indexes
    we read in list_params_SL.
    This is valid for key_parameter Duration Step, State DO or Value AO. For Delay Generator
    is not as straight forward (see paramDG structure). The step_index is the numero 
    of the Delay generator (1 or 2), the channel_index is ranging from 1 to 8 
    (A to H). We have from these numbers to create a line index (ranging from 0 to 7), and
    a column index (3 or 5 depending on the parity of the channel index) (see the 
    paramDG structure). The column index is then col = 2*((int(channel_index)-1)%2) +3.
    The four first lines in paramDG are for the first Delay Generator, the four after
    for the second one. There are two channels by line (so we will use a floor division by two).
    Finally the line index is line =  4*(int(step_index)-1)+(int(channel_index)-1)//2
    For the instruments, we don't know in advance which sublist of paramInstru concerns
    the instrument modified in the SuperLoop x. So we read all the instruments in paramInstru,
    and modify the frequency of the instrument for whom the key_parameter match.
    
    """
    nbInstru = len(paramInstru)
    key_parameter = list_params_SL[x][0]
    
    # 处理步骤索引
    if list_params_SL[x][1] == 'all':
        list_step_index = range(nbSteps)
    else:
        list_step_index = list_params_SL[x][1].split(",")
    
    # 处理通道索引
    list_channel_index = list_params_SL[x][2].split(",")
    
    #get current value and next value    
    current_index = compteurSL[x]
    value_list = list_params_SL[x][4]
    paramChanged = value_list[current_index]
    if current_index + 1 < len(value_list):
        next_paramChanged = value_list[current_index + 1]
    else:
        next_paramChanged = None  

    # -------------------------- 原有参数更新逻辑 --------------------------
    if key_parameter == "Duration Step":
        for step_index in list_step_index:
            timeInstructionDO[0][int(step_index)-1] = int(paramChanged)
    elif key_parameter == "State DO":
        for step_index in list_step_index:
            for channel_index in list_channel_index:
                timeInstructionDO[int(channel_index)-1][int(step_index)-1] = paramChanged
    elif key_parameter == "Value AO":
        for step_index in list_step_index:
            for channel_index in list_channel_index:
                timeInstructionAO[int(channel_index)-1][int(step_index)-1] = float(paramChanged)
    elif key_parameter == "Blue Frequency":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Blue Frequency":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Red Frequency":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Red Frequency":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "MW Generator 1":
        for j in range(nbInstru):
            if paramInstru[j][0] == "MW Generator 1":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "MW Generator 2":
        for j in range(nbInstru):
            if paramInstru[j][0] == "MW Generator 2":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Delay Generator":
        for step_index in list_step_index:
            for channel_index in list_channel_index:
                line = 4*(int(step_index)-1) + (int(channel_index)-1)//2
                col = 2*((int(channel_index)-1)%2) + 3                  
                paramDG[line][col] = int(paramChanged)
    elif key_parameter == "Freq AWG":
        for j in range(nbInstru):
            if paramInstru[j][0] == "AWG Generator":                    
                paramInstru[j][1] = float(paramChanged) 
    elif key_parameter == "MW Carrier":
        for j in range(nbInstru):
            if paramInstru[j][0] == "MW Carrier":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Raman frequency":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Raman frequency":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Raman modulation":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Raman modulation":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Vx":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Vx":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Vy":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Vy":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Vz":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Vz":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V1offset(V001)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V1offset(V001)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V2offset(V011)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V2offset(V011)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V3offset(V000)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V3offset(V000)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V4offset(V010)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V4offset(V010)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V5offset(V100)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V5offset(V100)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V6offset(V110)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V6offset(V110)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V7offset(V101)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V7offset(V101)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "V8offset(V111)":
        for j in range(nbInstru):
            if paramInstru[j][0] == "V8offset(V111)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter == "Raman amplitude":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Raman amplitude":                    
                paramInstru[j][1] = float(paramChanged)
                
    #todo delete the space
    # elif key_parameter==" 840 trap AOM(amp)":
    elif key_parameter=="840 trap AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="840 trap AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="840 trap FRE":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="840 trap FRE":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="moving tweezer FRE":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="moving tweezer FRE":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="moving tweezer AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="moving tweezer AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="Blue amplitude":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Blue amplitude":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="Red amplitude":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Red amplitude":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="coolmot AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="coolmot AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="coolpush AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="coolpush AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    
    elif key_parameter=="coolpush FRE":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="coolpush FRE":                    
                paramInstru[j][1] = float(paramChanged)
    
    elif key_parameter=="coolmot FRE":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="coolmot FRE":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="repump FRE":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="repump FRE":                    
                paramInstru[j][1] = float(paramChanged)
    
    elif key_parameter=="repump AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="repump AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    
    elif key_parameter=="raman_repump FRE":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="raman_repump FRE":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="raman_repump AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="raman_repump AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="Push for OP fre":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Push for OP fre":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="Push for OP amp":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Push for OP amp":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="Optical Pumping amp":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Optical Pumping amp":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="Optical Pumping fre":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Optical Pumping fre":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="RB1 fre":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB1 fre":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="RB1 amp":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB1 amp":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="RB1 FSK carrier":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB1 FSK carrier":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="RB1 FSK hop":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB1 FSK hop":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="RB2 amp":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB2 amp":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="RB2 fre":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB2 fre":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="RB3 amp":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB3 amp":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="RB3 fre":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="RB3 fre":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="Rydberg Blue fre":
        for j in range(nbInstru):
            if paramInstru[j][0]=="Rydberg Blue fre":                    
                paramInstru[j][1] = float(paramChanged)            
    elif key_parameter=="Rydberg Blue amp":
        for j in range(nbInstru):
            if paramInstru[j][0]=="Rydberg Blue amp":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="Rydberg Red fre":
        for j in range(nbInstru):
            if paramInstru[j][0]=="Rydberg Red fre":                    
                paramInstru[j][1] = float(paramChanged)            
    elif key_parameter=="Rydberg Red amp":
        for j in range(nbInstru):
            if paramInstru[j][0]=="Rydberg Red amp":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="Addressing offset_x":
        for j in range(nbInstru):
            if paramInstru[j][0]=="Addressing offset_x":                    
                paramInstru[j][1] = float(paramChanged)              
    elif key_parameter=="Addressing offset_y":
        for j in range(nbInstru):
            if paramInstru[j][0]=="Addressing offset_y":                    
                paramInstru[j][1] = float(paramChanged)
                
                
    elif key_parameter=="freezing pulse freq":
        for j in range(nbInstru):
            if paramInstru[j][0]=="freezing pulse freq":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter=="freezing pulse amp":
        for j in range(nbInstru):
            if paramInstru[j][0]=="freezing pulse amp":                    
                paramInstru[j][1] = float(paramChanged)                
      
    elif key_parameter == "Dummy":
        with open(DUMMY_FILE, 'w') as f:
            f.write(str(paramChanged))
        f.close()
        
        with open(DUMMY_NEXT_FILE, 'w') as f:
            f.write(str(next_paramChanged))
        f.close()

    #-------------------------- 新增：Raman双参数更新逻辑(暂时取消参数统一更新，loop时分别更新) --------------------------
    # 更新Raman的FRE（频率）参数
    elif key_parameter == "Raman Fre":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Raman":
                #print("aaaaaaaa"+paramChanged)
                # param_list = paramInstru[j][1].strip('[]').split(',')  
                if len(paramInstru[j][1]) < 2:
                    paramInstru[j][1] = [None, None]
                paramInstru[j][1][0] = float(paramChanged)  # 第1位存储幅度值
                # paramChanged = float(param_list[0].strip())  # 第0位存储频率值

    # 更新Raman的AMP（幅度）参数
    elif key_parameter == "Raman Amp":
        for j in range(nbInstru):
            if paramInstru[j][0] == "Raman":
                if len(paramInstru[j][1]) < 2:
                    paramInstru[j][1] = [None, None]
                paramInstru[j][1][1] = float(paramChanged)  # 第1位存储幅度值


def get_delay_table(listeDG, add_offset=False):
    """计算延迟发生器的绝对延迟时间"""
    """
    Compute from paramDG (called listeDG here) the delays from the absolute
    reference T0 of all the channels (16 channels, 8 for each delay generator).
    Two consecutive channels define a pulse, the even ones (A, C, E or G) define 
    the beginning of the pulse, the odd ones (B, D, F or H) the end of the pulse.
    
    Structure of listeDG: 8 lines * 6 colums. Each line give the parameter for
    one pulse.
    
    name_pulse_AB1     offset_pulseAB1    ref_channelA1    delay_channelA1    ref_channelB1    delay_channelB1
    name_pulse_CD1     offset_pulseCD1    ref_channelC1    delay_channelC1    ref_channelD1    delay_channelD1
    ...
    name_pulse_AB2     offset_pulseAB2    ref_channelA1    delay_channelA1    ref_channelB1    delay_channelB1
    ...
    
    i is the index of the channel, ranging from 0 to 15 (16 channels)
    the Floor division of i by 2, i//2, gives the index of the pulse
    defined by channel i (ranging from 0 to 7). It thus gives 
    the line index in listeDG where the parameters of the channel are 
    stored. This why the line index  of listeDG in the function below
    are i//2.
    
    About the columns indexes now. Index 0 is the name of the pulse
    (not in use here). Index 1 is the offset delay we add on the pulse
    (so on both channels defining the pulse). Indexes 2 and 3 are reference
    and delay for even channel, indexes 4 and 5 for odd channel. As it depends
    on the parity of the channel index, we use the modulo 2 operator to get the
    correct columns indexes: column index for reference is then given by 2*(i%2)+2
    and column index for delay by 2*(i%2)+3.
    
    For each channel, we precise a delay and a reference (time origin for the delay).
    If the reference is equal to 0, it means the reference is T0, the absolute reference,
    consequently, the delay in listeDG is the absolute delay we want to compute. If the
    reference differs from 0, the reference is the channel whose index is reference-1.
    
    To compute the absolute_delay from the reference T0 for all the channels, we:
    
    1) Evaluate the delay and the reference for the channel.
    2) Two cases:
        a) if the reference is T0, absolute_delay = delay
        b) if not, we evaluate the delay of the reference channel (be careful,
           the index of the reference channel is reference-1), and we add it to
           the absolute_delay. We evaluate the proper reference of the reference
           channel. If it is T0, we stop the process here, otherwise, we go to
           the next reference channel. This is why we enter for case b) in a while
           loop. We go on this process the reference is T0
           
    3) Finally, we add offset if needed (the user has to check the add_offset_check
       CheckBox if he wants to add offset)
    
    

    """
    listeDelay = [0] * 16
    for i in range(16):
        ref = int(listeDG[i//2][2*(i%2)+2])
        absolute_delay = int(listeDG[i//2][2*(i%2)+3])
        
        if ref == 0:
            listeDelay[i] = absolute_delay
        else:
            while ref != 0:
                absolute_delay += int(listeDG[(ref-1)//2][2*((ref-1)%2)+3])
                ref = int(listeDG[(ref-1)//2][2*((ref-1)%2)+2])
            listeDelay[i] = absolute_delay
            
        if add_offset:
            offset = int(listeDG[i//2][1])
            listeDelay[i] -= offset
            
    return listeDelay


class runExperimentThread(QtCore.QThread):
    """实验运行线程，支持Raman双参数配置"""
    """
    This thread allows to run the exprerimental sequence we wrote thanks to the
    GUI. It consists on multiple nested loops, that we run in a thread not to
    freeze the GUI. The GUI, the ExpControl window, is the parent of this thread.
    
    The inner core loop is performed in the runOneMeasurement function. It consists
    in repeating the exact same sequence a nbIterations times (nb Iterations is defined
    in controlIterations, a child of the parent ExpControl window). We update the
    iteration progress Bar thanks to a signal the thread emits to the GUI at each 
    iteration.
    
    We can also with this thread change one experimental parameter, and redo 
    the inner core loop with this new value of the parameter. This is a SuperLoop.
    It is possible to change several parameters, giving nested SuperLoops (indexing
    by the int x). It is necessary to change the experimental settings at each SuperLoop iteration, 
    it is done with the function oneSLIteration. Like in the inner core loop case,
    the SuperLoop progress Bars are updated thanks to signals the thread emits
    to the GUI.
    
    We cannot modify the progressBars from the thread, because the thread is not allowed 
    to modify the GUI. This is why we use signals, received by the ExpControl window,
    which will modify the GUI itself.
    """
    
    # 信号定义
    updateGUISignal = QtCore.pyqtSignal(int)
    updateCompteurSLSignal = QtCore.pyqtSignal(int)
    resetCompteurSLSignal = QtCore.pyqtSignal(int) 
    completeCompteurSLSignal = QtCore.pyqtSignal()    
    updateCompteurIterationsSignal = QtCore.pyqtSignal()    
    resetCompteurIterationsSignal = QtCore.pyqtSignal()
    calibration_start_signal_running = QtCore.pyqtSignal(str)
    is_ready_signal = QtCore.pyqtSignal(bool)
    updateInstruTab_signal = QtCore.pyqtSignal(str, float)
    updateAmplitudeAddressingAWG_signal = QtCore.pyqtSignal()
    updateAmplitudesingleAddressingAWG_signal = QtCore.pyqtSignal()


    def __init__(self, parent):
        QtCore.QThread.__init__(self)
        self.parent = parent
        self.parent.start_time_signal.connect(self.get_start_time)
        # t2: sim-mode 下 sim_bootstrap.enable_all 已注入 StubResourceManager；
        # 真硬件未装 NI-VISA 时降级到 no-op
        self._visa_available = True
        try:
            self.rm = visa.ResourceManager()  # 仪器资源管理器
        except Exception as e:
            print(f"[SIM] visa.ResourceManager() failed: {e}, all GPIB/USB instruments will be skipped")
            self.rm = None
            self._visa_available = False
        self.start_time_flag = False  # 启动时间标记

        # === 3D电极: 8×SDG2042X 映射表 ===
        # V8=V111(x+y+z+)  V7=V101(x+y-z+)  V6=V110(x+y+z-)  V5=V100(x+y-z-)
        # V4=V010(x-y+z-)  V3=V000(x-y-z-)  V2=V011(x-y+z+)  V1=V001(x-y-z+)
        self.electrode_config = {
            "V111": ("192.168.1.35", "C2"),   # V8  x+ y+ z+
            "V110": ("192.168.1.34", "C2"),   # V6  x+ y+ z-
            "V101": ("192.168.1.35", "C1"),   # V7  x+ y- z+
            "V100": ("192.168.1.34", "C1"),   # V5  x+ y- z-
            "V011": ("192.168.1.32", "C2"),   # V2  x- y+ z+
            "V010": ("192.168.1.33", "C2"),   # V4  x- y+ z-
            "V001": ("192.168.1.32", "C1"),   # V1  x- y- z+
            "V000": ("192.168.1.33", "C1"),   # V3  x- y- z-
        }
        self._V = [0.0, 0.0, 0.0]            # [Vx, Vy, Vz] (mV)
        self._V_offset = {                    # 各电极独立偏置 (mV)
            "V111": 0.0, "V110": 0.0,
            "V101": 0.0, "V100": 0.0,
            "V011": 0.0, "V010": 0.0,
            "V001": 0.0, "V000": 0.0,
        }

        # t43: DeviceBridge 单例（mode-aware：从父窗口读取 SIM_MODE）
        _sim_mode = getattr(self.parent, '_SIM_MODE', True)
        self._bridge = get_bridge(sim_mode=_sim_mode)
        self._migrator = get_migrator()  # t43: bridge migration helper


    def __del__(self):
        self.wait()


    def run(self):
        """线程主运行函数"""
        if self.parent.SLPanelCreatedFlag == 1:
            # 处理SuperLoop逻辑
            self.between_loop_flag = False
            self.list_params_SL = self.parent.list_params_SL
            length = len(self.list_params_SL)
            indexLoopMax = length - 1
            self.endLoop = False
            self.parent.SLPanel.compteurSL[indexLoopMax] = -1

            while True:
                if not self.parent.performMeasurement:
                    break
                    
                for x in range(indexLoopMax, -1, -1):
                    if not self.parent.performMeasurement:
                        break
                    
                    self.parent.SLPanel.compteurSL[x] += 1 
                    self.updateCompteurSLSignal.emit(x)
                    
                    current_step = self.parent.SLPanel.compteurSL[x]
                    number_steps = self.list_params_SL[x][3]
                    
                    if current_step >= number_steps:
                        if x == 0:
                            self.endLoop = True
                            break
                        else: 
                            self.parent.SLPanel.compteurSL[x] = 0
                            self.resetCompteurSLSignal.emit(x)
                            oneSLIteration(
                                x, self.list_params_SL, self.parent.SLPanel.compteurSL,
                                self.parent.timeInstructionDO, self.parent.timeInstructionAO,
                                self.parent.paramInstru, self.parent.paramDG, self.parent.nbSteps
                            )
                            self.updateInstruTab_signal.emit(
                                self.list_params_SL[x][0], 
                                self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]]
                            )
                            self.updateGUISignal.emit(x)
                            self.rewrite_tasks(x)
                    else:
                        break
                
                if self.endLoop:
                    print("SuperLoop正常结束")
                    break
                
                if not self.parent.performMeasurement:
                    break
                
                # 执行参数更新
                oneSLIteration(
                    x, self.list_params_SL, self.parent.SLPanel.compteurSL,
                    self.parent.timeInstructionDO, self.parent.timeInstructionAO,
                    self.parent.paramInstru, self.parent.paramDG, self.parent.nbSteps
                )
                self.updateGUISignal.emit(x)
                self.updateInstruTab_signal.emit(
                    self.list_params_SL[x][0], 
                    self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]]
                )
                self.rewrite_tasks(x)

                # 配置仪器（包含Raman双参数）
                try:
                    self.configInstru()
                except Exception as e:
                    print(f"仪器配置失败: {str(e)}"+"Configure instruments failed: We have to come back to check")
                    import traceback
                    print("错误堆栈：")
                    print(traceback.format_exc())
                
                # 配置延迟发生器
                try:
                    # todo by RL 20251210
                    self.configDelayGenerator()
                except:
                    print("Configure DelayGenerator failed: We have to come back to check")
                    print("延迟发生器配置失败")
                
                # 执行单次测量
                self.runOneMeasurement()
                self.between_loop_start = time.time()
                self.between_loop_flag = True
            
            if self.parent.performMeasurement:
                self.completeCompteurSLSignal.emit()

        else:
            # 无SuperLoop时直接运行
            # t2 B3.1: sim 模式几乎必然走这条；包 try/except 避免单仪器失败阻断主链路
            self.between_loop_flag = False
            try:
                self.configInstru()
            except Exception as e:
                print(f"[SIM] configInstru (no-SL path) failed: {e}")
            try:
                self.configDelayGenerator()
            except Exception as e:
                print(f"[SIM] configDelayGenerator (no-SL path) failed: {e}")
            self.runOneMeasurement()


    def get_start_time(self, time_val):
        """记录启动时间"""
        self.start_time = time_val
        self.start_time_flag = True


    def rewrite_tasks(self, x):        
        """根据参数类型重写任务配置"""
        key_parameter = self.parent.list_params_SL[x][0]
        
        if key_parameter == "Duration Step":
            self.parent.complete_last_column()
            self.parent.configure_timing_tasks()
            self.parent.configure_digital_value()
            self.parent.configure_analog_value()
        elif key_parameter == "State DO":
            self.parent.complete_last_column()
            self.parent.configure_digital_value()
        elif key_parameter == "Value AO":
            self.parent.complete_last_column()
            self.parent.configure_analog_value()


    def configInstru(self):
        """配置所有仪器，新增Raman双参数支持"""
        self.nbInstru = len(self.parent.paramInstru)
        print(f"仪器总数: {self.nbInstru}")
        self._electrode_update_flag = False          # Vx/Vy/Vz changed → update all 8 AWGs
        self._offset_update_labels = set()     # individual Vxxx_offset changed → update only that AWG

        for j in range(self.nbInstru):
            instru_name = self.parent.paramInstru[j][0]

            # 原有仪器配置
            if instru_name == "Red Frequency":
                self.configRedEOM(j)

            elif instru_name == "Blue Frequency":
                self.configBlueEOM(j)

            elif instru_name == "Blue amplitude":
                self.configBlueamp(j)

            elif instru_name == "Red amplitude":
                self.configRedamp(j)

            elif instru_name == "MW Generator 1": # [MIGRATE] → bridge MWGenerator_1
                self._migrator.config("MW Generator 1", self.parent.paramInstru[j][1])
            elif instru_name == "MW Generator 2": # [MIGRATE] → bridge MWGenerator_2
                self._migrator.config("MW Generator 2", self.parent.paramInstru[j][1])
            elif instru_name == "AWG Generator": # [MIGRATE] → bridge AWGGenerator
                self._migrator.config("AWG Generator", self.parent.paramInstru[j][1])
            elif instru_name == "MW Carrier": # [MIGRATE] → bridge MWCarrier
                self._migrator.config("MW Carrier", self.parent.paramInstru[j][1])
            elif instru_name == "Raman frequency": # [MIGRATE] → bridge RamanEOM freq
                # [FIX-BUG] 旧函数 connect 192.168.1.16:5025（预存 bug）；bridge 用 2000（registry 正确）
                self._migrator.config("Raman frequency", self.parent.paramInstru[j][1])
            elif instru_name == "Raman modulation":
                self.configRamanEOMmodulation(j)
            elif instru_name == "Vx":
                new_val = self.parent.paramInstru[j][1]
                if self._V[0] != new_val:
                    self._V[0] = new_val
                    self._electrode_update_flag = True
            elif instru_name == "Vy":
                new_val = self.parent.paramInstru[j][1]
                if self._V[1] != new_val:
                    self._V[1] = new_val
                    self._electrode_update_flag = True
            elif instru_name == "Vz":
                new_val = self.parent.paramInstru[j][1]
                if self._V[2] != new_val:
                    self._V[2] = new_val
                    self._electrode_update_flag = True
            elif instru_name == "V1offset(V001)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V001"] != new_val:
                    self._V_offset["V001"] = new_val
                    self._offset_update_labels.add("V001")
            elif instru_name == "V2offset(V011)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V011"] != new_val:
                    self._V_offset["V011"] = new_val
                    self._offset_update_labels.add("V011")
            elif instru_name == "V3offset(V000)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V000"] != new_val:
                    self._V_offset["V000"] = new_val
                    self._offset_update_labels.add("V000")
            elif instru_name == "V4offset(V010)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V010"] != new_val:
                    self._V_offset["V010"] = new_val
                    self._offset_update_labels.add("V010")
            elif instru_name == "V5offset(V100)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V100"] != new_val:
                    self._V_offset["V100"] = new_val
                    self._offset_update_labels.add("V100")
            elif instru_name == "V6offset(V110)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V110"] != new_val:
                    self._V_offset["V110"] = new_val
                    self._offset_update_labels.add("V110")
            elif instru_name == "V7offset(V101)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V101"] != new_val:
                    self._V_offset["V101"] = new_val
                    self._offset_update_labels.add("V101")
            elif instru_name == "V8offset(V111)":
                new_val = self.parent.paramInstru[j][1]
                if self._V_offset["V111"] != new_val:
                    self._V_offset["V111"] = new_val
                    self._offset_update_labels.add("V111")
            elif self.parent.paramInstru[j][0]== "Raman amplitude": #we read the key parameter
                self.configRamanamp(j)
                
            elif self.parent.paramInstru[j][0]== "840 trap AOM(amp)": # [MIGRATE] → bridge TrapRF
                self._migrator.config("840 trap AOM(amp)", self.parent.paramInstru[j][1])
                # self.configTrapAmpMod(j)   ###  This is the option for EXT modulation from AUX in port
            elif self.parent.paramInstru[j][0]== "840 trap FRE": # [MIGRATE] → bridge TrapRF
                self._migrator.config("840 trap FRE", self.parent.paramInstru[j][1])
                # self.configtrapfre_with_DSBAM(j)
                
            elif self.parent.paramInstru[j][0]== "moving tweezer AOM(amp)": # [MIGRATE] → bridge MovingTweezer
                self._migrator.config("moving tweezer AOM(amp)", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "moving tweezer FRE": # [MIGRATE] → bridge MovingTweezer
                self._migrator.config("moving tweezer FRE", self.parent.paramInstru[j][1])
                
            elif self.parent.paramInstru[j][0]== "coolmot AOM(amp)": # [MIGRATE] → bridge CoolmotAOM
                self._migrator.config("coolmot AOM(amp)", self.parent.paramInstru[j][1])
                # self.configCoolmotAmpMod(j)   ###  This is the option for EXT modulation from AUX in port
            elif self.parent.paramInstru[j][0]== "coolmot FRE": # [MIGRATE] → bridge CoolmotAOM
                self._migrator.config("coolmot FRE", self.parent.paramInstru[j][1])
                # self.configCoolmotFre_with_DSBAM(j)
                
            elif self.parent.paramInstru[j][0]== "coolpush AOM(amp)": # [MIGRATE] → bridge CoolpushAOM
                self._migrator.config("coolpush AOM(amp)", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "coolpush FRE": # [MIGRATE] → bridge CoolpushAOM
                self._migrator.config("coolpush FRE", self.parent.paramInstru[j][1])

            elif self.parent.paramInstru[j][0]== "repump FRE": # [MIGRATE] → bridge Repump
                self._migrator.config("repump FRE", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "repump AOM(amp)": # [MIGRATE] → bridge Repump
                self._migrator.config("repump AOM(amp)", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "raman_repump FRE": # [MIGRATE] → bridge RamanRepump
                self._migrator.config("raman_repump FRE", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "raman_repump AOM(amp)": # [MIGRATE] → bridge RamanRepump
                self._migrator.config("raman_repump AOM(amp)", self.parent.paramInstru[j][1])
                
            #here is Optical Pumping related AOM
            elif self.parent.paramInstru[j][0]== "Push for OP fre": # [MIGRATE] → bridge PushOP
                self._migrator.config("Push for OP fre", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "Push for OP amp": # [MIGRATE] → bridge PushOP
                self._migrator.config("Push for OP amp", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "Optical Pumping fre": # [MIGRATE] → bridge OpticalPumpingRF
                self._migrator.config("Optical Pumping fre", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "Optical Pumping amp": # [MIGRATE] → bridge OpticalPumpingRF
                self._migrator.config("Optical Pumping amp", self.parent.paramInstru[j][1])
            #here is Raman Sideband Cooling related AOM
            elif self.parent.paramInstru[j][0]== "RB1 fre": # [MIGRATE] → bridge RB1 freq
                self._migrator.config("RB1 fre", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "RB1 amp": # [MIGRATE] → bridge RB1 power
                self._migrator.config("RB1 amp", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "RB2 fre": # [MIGRATE] → bridge RB2 freq
                self._migrator.config("RB2 fre", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "RB2 amp": # [MIGRATE] → bridge RB2 power
                self._migrator.config("RB2 amp", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "RB3 fre": # [MIGRATE] → bridge RB3 freq
                self._migrator.config("RB3 fre", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "RB3 amp": # [MIGRATE] → bridge RB3 power
                self._migrator.config("RB3 amp", self.parent.paramInstru[j][1])
                
            elif self.parent.paramInstru[j][0]== "RB1 FSK carrier": # [MIGRATE-LATER] full FSK sequence → keep old
                self.configRB1FSK_fre1(j)
            elif self.parent.paramInstru[j][0]== "RB1 FSK hop": # [MIGRATE-LATER] hop → keep old
                self.configRB1FSK_fre2(j)
                     
            elif self.parent.paramInstru[j][0]== "Rydberg Blue fre": #we read the key parameter
                self.configRydbergBluefre1(j)
            elif self.parent.paramInstru[j][0]== "Rydberg Blue amp": #we read the key parameter
                self.configRydbergBlueamp1(j)
            elif self.parent.paramInstru[j][0]== "Rydberg Red fre": #we read the key parameter
                self.configRydbergRedfre2(j)
            elif self.parent.paramInstru[j][0]== "Rydberg Redg amp": #we read the key parameter
                self.configRydbergRedamp2(j)
                
            elif self.parent.paramInstru[j][0]== "Addressing fre": #we read the key parameter
                self.configAddressingfre(j)
            elif self.parent.paramInstru[j][0]== "Addressing amp": #we read the key parameter
                self.configAddressingamp(j)
                
            elif self.parent.paramInstru[j][0]== "Addressing offset_x": # [MIGRATE] → bridge AddressingXY
                self._migrator.config("Addressing offset_x", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "Addressing offset_y": # [MIGRATE] → bridge AddressingXY
                self._migrator.config("Addressing offset_y", self.parent.paramInstru[j][1])
                
                
            elif self.parent.paramInstru[j][0]== "freezing pulse freq": # [MIGRATE] → bridge FreezingPulse
                self._migrator.config("freezing pulse freq", self.parent.paramInstru[j][1])
            elif self.parent.paramInstru[j][0]== "freezing pulse amp": # [MIGRATE] → bridge FreezingPulse
                self._migrator.config("freezing pulse amp", self.parent.paramInstru[j][1])                

                     
            # 新增：Raman双参数配置
            elif instru_name == "Raman":
                self.configRaman(j)

        if self._electrode_update_flag:
            # Vx/Vy/Vz变化 → 全部8个电极均受影响，批量更新
            self._write_electrodes(
                self._compute_electrode_voltages(*self._V))
            print(f"3D电极已更新: Vx={self._V[0]} Vy={self._V[1]} Vz={self._V[2]} mV")
        elif self._offset_update_labels:
            # 仅Voffset变化 → 仅更新受影响的电极
            all_voltages = self._compute_electrode_voltages(*self._V)
            update_voltages = {k: all_voltages[k] for k in self._offset_update_labels}
            self._write_electrodes(update_voltages)
            print(f"电极偏置已更新: {self._offset_update_labels}")


    # -------------------------- 仪器配置函数 --------------------------
    def configBlueEOM(self, indexInstru):
        """20250910何千蛟：配置蓝光"""
        # 仪器连接配置
        IP = "192.168.1.19"
        PORT = 5025
        freq_value = self.parent.paramInstru[indexInstru][1]
        # 调用通用配置函数，启用despacito渐进式调整（参数类型为"Blue Frequency"）
        self._common_socket_config(
            ip=IP,
            port=PORT,
            param_value=freq_value,
            param_type="frequency",  # 标识参数类型为频率
            instru_name="蓝光",
            despacito_param="Blue Frequency",  # 用于判断despacito是否生效的参数名
            indexInstru=indexInstru
        )
        # self.blue = self.rm.open_resource("GPIB::1", read_termination='\n')
        # self.freq = str(self.parent.paramInstru[indexInstru][1])
        # despacito = any(element[0] == "Blue Frequency" and element[1] for element in self.parent.despacito_list)
        
        # # 读取当前频率
        # freq_current = float(self.blue.query(":FREQ:CW?")) / 1e6
        # freq_step = 1
        # freq_diff = float(self.freq) - freq_current
        
        # if freq_diff == 0.0:
        #     freq_diff = 1
            
        # # 渐进式调整（如果需要）
        # if despacito:
        #     for freq_intermediate in np.arange(
        #         freq_current + freq_step * np.sign(freq_diff), 
        #         float(self.freq), 
        #         freq_step * np.sign(freq_diff)
        #     ):
        #         self.blue.write(f'FREQ {freq_intermediate} MHz')
        
        # # 设置目标频率
        # self.blue.write(f'FREQ {self.freq} MHz') 
        # self.blue.close()
    
    
    def configRedEOM(self, indexInstru):
        """20250910何千蛟：配置红光"""
        # 仪器连接配置
        IP = "192.168.1.45"
        PORT = 5025
        freq_value = self.parent.paramInstru[indexInstru][1]
        # 调用通用配置函数，启用despacito渐进式调整（参数类型为"Red Frequency"）
        self._common_socket_config(
            ip=IP,
            port=PORT,
            param_value=freq_value,
            param_type="frequency",  # 标识参数类型为频率
            instru_name="红光",
            despacito_param="Red Frequency",  # 用于判断despacito是否生效的参数名
            indexInstru=indexInstru
            
        )
        
    def configRedamp(self, indexInstru):
        """20250910何千蛟：配置红光振幅"""
        # 仪器连接配置
        IP = "192.168.1.45"
        PORT = 5025
        freq_value = self.parent.paramInstru[indexInstru][1]
        # 调用通用配置函数，启用despacito渐进式调整（参数类型为"Red Frequency"）
        self._common_socket_config(
            ip=IP,
            port=PORT,
            param_value=freq_value,
            param_type="amplitude",  # 标识参数类型为频率
            instru_name="红光",
            despacito_param="Red amplitude",  # 用于判断despacito是否生效的参数名
            indexInstru=indexInstru
            )
        
    def configBlueamp(self, indexInstru):
        """20250910何千蛟：配置蓝光振幅"""
        # 仪器连接配置
        IP = "192.168.1.19"
        PORT = 5025
        freq_value = self.parent.paramInstru[indexInstru][1]
        # 调用通用配置函数，启用despacito渐进式调整（参数类型为"Red Frequency"）
        self._common_socket_config(
            ip=IP,
            port=PORT,
            param_value=freq_value,
            param_type="amplitude",  # 标识参数类型为频率
            instru_name="蓝光",
            despacito_param="Blue amplitude",  # 用于判断despacito是否生效的参数名
            indexInstru=indexInstru
            )
        # self.red = self.rm.open_resource("GPIB::7", read_termination='\n')
        # self.freq = str(self.parent.paramInstru[indexInstru][1])
        # despacito = any(element[0] == "Red Frequency" and element[1] for element in self.parent.despacito_list)
        
        # freq_current = float(self.red.query(":FREQ:CW?")) / 1e6
        # freq_step = 1
        # freq_diff = float(self.freq) - freq_current
        
        # if freq_diff == 0.0:
        #     freq_diff = 1
            
        # if despacito:
        #     for freq_intermediate in np.arange(
        #         freq_current + freq_step * np.sign(freq_diff), 
        #         float(self.freq), 
        #         freq_step * np.sign(freq_diff)
        #     ):
        #         self.red.write(f'FREQ {freq_intermediate} MHz')
        
        # self.red.write(f'FREQ {self.freq} MHz') 
        # self.red.close()
    
 
    def configRaman(self, indexInstru):
        """
        新增：配置Raman仪器双参数
        同时设置频率(FRE)和幅度(AMP)
        """
        # 从参数列表获取双参数值
        raman_params = self.parent.paramInstru[indexInstru][1]
        if not raman_params or len(raman_params) < 2:
            print("Raman参数不完整，使用默认值")
            return
              
        # 1. 配置频率（复用原有频率配置逻辑）
        self.configRamanEOM(indexInstru)
        
        # 2. 配置幅度（复用原有幅度配置逻辑）
        self.configRamanamp(indexInstru)
    
    
    def configRamanEOM(self, indexInstru):
        """
        配置拉曼EOM频率（适配KEYSIGHT SCPI命令格式）
        供单独调用或双参数复用，保持原函数参数和返回逻辑
        20250924阮乐
        """
        # 获取频率参数（兼容单参数和双参数模式，保留原逻辑）
        if self.parent.paramInstru[indexInstru][0] == "Raman":
            # 双参数模式：从列表获取FRE值（假设单位为MHz）
            freq_value = self.parent.paramInstru[indexInstru][1][0]
        else:
            # 单参数模式：直接获取值（假设单位为MHz）
            freq_value = self.parent.paramInstru[indexInstru][1]
            
        if freq_value is None:
            print("Raman频率未设置，跳过配置")
            return
    
        # 仪器连接配置（KEYSIGHT设备常用5025端口，根据实际设备修改）
        IP = "192.168.1.16"
        PORT = 2000  # 设备实际端口为2000
        self.sock = None  # 初始化socket变量
        
        try:
            # 建立TCP连接
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到KEYSIGHT设备 {IP}:{PORT}")
        except Exception as e:
            print(f"KEYSIGHT设备连接失败: {e}")
            return

        try:
            # 构造KEYSIGHT SCPI命令（设置频率，单位使用MHz，与参数单位一致）
            set_fre_cmd = f":SOUR:FREQ {freq_value} MHz\r\n"  # SCPI标准命令，带\r\n结束符
            # 发送设置命令
            self.sock.sendall(set_fre_cmd.encode())
            time.sleep(0.1)  # 延长延迟确保设备处理（KEYSIGHT建议≥100ms）
            print(f"📤 已发送频率设置命令：{set_fre_cmd.strip()}")
            
            # 构造查询命令（KEYSIGHT SCPI格式）
            que_fre_cmd = f":SOUR:FREQ?\r\n"
            self.sock.sendall(que_fre_cmd.encode())
            time.sleep(0.1)
            print(f"📤 已发送查询频率命令：{que_fre_cmd.strip()}")
            
            # 接收并解析响应（修复原逻辑错误：用recv获取响应）
            response = self.sock.recv(4096).decode("utf-8", errors="ignore").strip()
            print(f"📥 当前频率为：{response}")  # KEYSIGHT响应通常包含值和单位（如"6.8 MHz"）
            
        except Exception as e:
            print(f"命令执行失败: {e}")
        finally:
            # 确保连接关闭（无论执行成功与否）
            if self.sock:
                self.sock.close()
                print("连接已关闭")
    
    
    def configRamanamp(self, indexInstru):
        """配置Raman幅度（供单独调用或双参数复用）"""
        # 获取幅度参数（兼容单参数和双参数模式）
        if self.parent.paramInstru[indexInstru][0] == "Raman":
            # 双参数模式：从列表获取AMP值
            amp_value = self.parent.paramInstru[indexInstru][1][1]
        else:
            # 单参数模式：直接获取值
            amp_value = self.parent.paramInstru[indexInstru][1]
            
        if amp_value is None:
            print("Raman幅度未设置，跳过配置")
            return
    
        # 仪器连接配置
        IP = "192.168.1.16"
        PORT = 5025
        # 调用通用配置函数，不启用despacito（无渐进式调整，参数类型为幅度）
        self._common_socket_config(
            ip=IP,
            port=PORT,
            param_value=amp_value,
            param_type="amplitude",  # 标识参数类型为幅度
            instru_name="拉曼",
            despacito_param=None,  # 设为None表示不启用despacito
            indexInstru=indexInstru
        )


    def configRamanEOMmodulation(self, indexInstru):
        """配置 Raman EOM 调制模式。

        paramInstru key: "Raman modulation"
        adapter: RamanEOMAdapter（devices/adapters/eom.py），参数 "modulation" ON/OFF。

        [HW-ONLY] 真机验证：RamanEOM 端口 2000（旧代码 5025 从未被调用），
        modulation 命令是否实际生效需在硬件上确认。
        """
        mod_value = self.parent.paramInstru[indexInstru][1]
        # 转换为 ON/OFF（兼容 1/0/on/off/true/false）
        val_str = str(mod_value).strip().lower()
        if val_str in {"on", "1", "true", "yes"}:
            normalized = "ON"
        elif val_str in {"off", "0", "false", "no"}:
            normalized = "OFF"
        else:
            print(f"[Raman modulation] 无法解析值 {mod_value!r}，跳过")
            return
        try:
            self._migrator.config("Raman modulation", normalized)
            print(f"[Raman modulation] 已设置: {normalized}")
        except Exception as exc:
            print(f"[Raman modulation] 设置失败（{type(exc).__name__}: {exc}），跳过")
            # guard: 不崩溃，继续执行


    def configAddressingfre(self, indexInstru):
        """[MIGRATE-LATER] Addressing RF 频率 — stub (never called in practice).

        paramInstru key: "Addressing fre"
        NOTE: this key is never in paramInstru (commented out / not used).
        """
        fre = self.parent.paramInstru[indexInstru][1]
        print(f"[MIGRATE-LATER] configAddressingfre: {fre} MHz — stub (never called)")


    def configRydbergBluefre1(self, indexInstru):
        """[MIGRATE-LATER] Rydberg Blue 频率 — stub (Rydberg section is fully commented out).

        paramInstru key: "Rydberg Blue fre"
        NOTE: all Rydberg keys are commented out in paramInstru; this is never called.
        """
        fre = self.parent.paramInstru[indexInstru][1]
        print(f"[MIGRATE-LATER] configRydbergBluefre1: {fre} MHz — stub (Rydberg commented out)")


    def configRydbergRedfre2(self, indexInstru):
        """[MIGRATE-LATER] Rydberg Red 频率 — stub (Rydberg section is fully commented out).

        paramInstru key: "Rydberg Red fre"
        NOTE: all Rydberg keys are commented out in paramInstru; this is never called.
        """
        fre = self.parent.paramInstru[indexInstru][1]
        print(f"[MIGRATE-LATER] configRydbergRedfre2: {fre} MHz — stub (Rydberg commented out)")


    def  configtrapfre2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接trap射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤trap 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")    
    
    def configtrapamp2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250826何千蛟: 连接trap射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"trap射频连接失败: {e}")
            return
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")
    
    def configOPfre2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接trap射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.31"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到Optical pumping射频{IP}:{PORT}")
        except Exception as e:
            print(f"Optical pumping射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤Optical pumping 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")   
    
    def set_trap_x_offset(self, indexInstru):
        """
        通过 TCP 远程设置原程序的 x_adjust_LE 值，自动添加 e-06 单位
        """
        IP = "192.168.1.7"   # 被控制电脑的 IP
        PORT = 5025
    
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接 {IP}:{PORT}")
        except Exception as e:
            print(f"连接失败: {e}")
            return
    
        # ✅ 核心修改：自动给输入的数乘 1e-6，生成和界面一致的科学计数法格式
        x_value = str(self.parent.paramInstru[indexInstru][1]* 1e-6)
        cmd = f"XADJUST,{x_value}"
        self.sock.sendall((cmd + "\n").encode())
        time.sleep(0.5)
        print(f"已发送: {cmd}")
    
        self.sock.close()

    def set_trap_y_offset(self, indexInstru):
        """
        通过 TCP 远程设置原程序的 x_adjust_LE 值，自动添加 e-06 单位
        """
        IP = "192.168.1.7"   # 被控制电脑的 IP
        PORT = 5025
    
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接 {IP}:{PORT}")
        except Exception as e:
            print(f"连接失败: {e}")
            return
    
        # ✅ 核心修改：自动给输入的数乘 1e-6，生成和界面一致的科学计数法格式
        y_value = str(self.parent.paramInstru[indexInstru][1]* 1e-6)
        # y_value = indexInstru * 1e-6
        cmd = f"YADJUST,{y_value}"
        self.sock.sendall((cmd + "\n").encode())
        time.sleep(0.5)
        print(f"已发送: {cmd}")
    
        self.sock.close()
        
    def configOPamp2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250826何千蛟: 连接trap射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.31"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到Optical pumping射频{IP}:{PORT}")
        except Exception as e:
            print(f"Optical pumping射频连接失败: {e}")
            return
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 Optical pumping已发送幅度设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")
    
    def  configPushOPfre1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接trap射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.31"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到Optical pumping射频{IP}:{PORT}")
        except Exception as e:
            print(f"Optical pumping射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤Optical pumping 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")   
    
    def configPushOPamp1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250826何千蛟: 连接trap射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.31"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到Optical pumping射频{IP}:{PORT}")
        except Exception as e:
            print(f"Optical pumping射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 Optical pumping push 已发送幅度设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")
        
        
    def  configRB1fre(self, indexInstru):
        """
        Set the RB1 to the right freq (RF output level), which is paramInstru[indexInstru][1]
        RB1 is channel 1
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.23"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB1射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB1射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤RB1 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")
        
    def configRB1FSK_fre1(self,indexInstru):
        """
        Set the RB1 to the right freq (RF output level), which is paramInstru[indexInstru][1]
        RB1 is channel 1
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.23"
        PORT = 5025
        hop_freq = 100*1000000 # set a default value of 100MHz
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB1射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB1射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤RB1 已发送频率设置命令：{set_cmd}")
        set_cmd = f"C1:MDWV FSK"
        self.sock.sendall((set_cmd + "\n").encode())
        print(f"📤RB1 进入FSK菜单：{set_cmd}")
        set_cmd = f"C1:MDWV HFRQ,{hop_freq}"
        self.sock.sendall((set_cmd + "\n").encode())
        print(f"📤RB1 已设置FSK hop频率：{set_cmd}")
        self.sock.sendall("C1:MDWV FSK_SRC,EXT\n".encode())
        self.sock.sendall("C1:MDWV STATE,ON\n".encode())
        print(f"📤RB1 已设置运行FSK")
        self.sock.close()
        print("连接已关闭")
        
    def configRB1FSK_fre2(self,indexInstru):
        """
        Set the RB1 to the right freq (RF output level), which is paramInstru[indexInstru][1]
        RB1 is channel 1
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.23"
        PORT = 5025
        hop_freq = 100*1000000 # set a default value of 100MHz
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB1射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB1射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_cmd = f"C1:MDWV HFRQ,{fre}"
        self.sock.sendall((set_cmd + "\n").encode())
        print(f"📤RB1 已设置FSK hop频率：{set_cmd}")
        self.sock.sendall("C1:MDWV FSK_SRC,EXT\n".encode())
        self.sock.sendall("C1:MDWV STATE,ON\n".encode())
        print(f"📤RB1 已设置运行FSK")
        self.sock.close()
        print("连接已关闭")        

    
    def configRB1amp(self, indexInstru):
        """
        Set the RB1 to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        RB1 is channel 1
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.23"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB1射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB1射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 RB1已发送幅度设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")
        
    def  configRB2fre(self, indexInstru):
        """
        Set the RB2 to the right freq (RF output level), which is paramInstru[indexInstru][1]
        RB2 is channel 2
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.23"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB1射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB2射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤RB2 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")   
    
    def configRB2amp(self, indexInstru):
        """
        Set the RB2 to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        RB2 is channel 2
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.23"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB2射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB2射频连接失败: {e}")
            return
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 RB2已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
       
    def  configRB3fre(self, indexInstru):
        """
        Set the RB2 to the right freq (RF output level), which is paramInstru[indexInstru][1]
        RB2 is channel 2
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.24"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB3射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB2射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤RB2 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")   
    
    def configRB3amp(self, indexInstru):
        """
        Set the RB2 to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        RB2 is channel 2
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.24"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到RB3射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB2射频连接失败: {e}")
            return
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 RB3已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
        
    def  configAddressingfre(self, indexInstru):
        """
        Set the RB2 to the right freq (RF output level), which is paramInstru[indexInstru][1]
        RB2 is channel 2
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.24"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到Addressing射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB2射频连接失败: {e}")
            return
        
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤Addressing 已发送频率设置命令：{set_amp_cmd}")
        
        self.sock.close()
        print("连接已关闭")   
    
    def configAddressingamp(self, indexInstru):
        """
        Set the RB2 to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        RB2 is channel 2
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.24"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到Addressing射频{IP}:{PORT}")
        except Exception as e:
            print(f"RB2射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 Addressing已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")


    def  set_freezing_pulse_freq(self, indexInstru):
        """
        set KDT259420 freq
        """
        # 仪器配置
        port = "COM5"
        baudrate = 115200
        timeout = 5
        try:
            self.ser = serial.Serial(port,baudrate,timeout = timeout)
            time.sleep(0.3)
            if self.ser.is_open:
                print(f"已连接到freezing_pulse KDT259420  {port} ")
        except Exception as e:
            self.ser = None
            print(f"freezing_pulse KDT259420连接失败: {e}")
            return
        
        frequency_kHz = str(self.parent.paramInstru[indexInstru][1]*1000)
        cmd_str = ":FREQ " + frequency_kHz + "\r\n"
        self.ser.reset_input_buffer()
        self.ser.write(cmd_str.encode("utf-8"))
        print(f"已连接到freezing_pulse 已发送频率设置命令：{cmd_str}")
        self.ser.close()
        self.sock.close()
        print("连接已关闭")
        
    def  set_freezing_pulse_amp(self, indexInstru):
        """
        set KDT259420 freq
        """
        # 仪器配置
        port = "COM5"
        baudrate = 115200
        timeout = 5
        try:
            self.ser = serial.Serial(port,baudrate,timeout = timeout)
            time.sleep(0.3)
            if self.ser.is_open:
                print(f"已连接到freezing_pulse KDT259420  {port} ")
        except Exception as e:
            self.ser = None
            print(f"freezing_pulse KDT259420连接失败: {e}")
            return
        
        amplitude = str(self.parent.paramInstru[indexInstru][1])
        cmd_str = ":POW " + amplitude + "\r\n"
        self.ser.reset_input_buffer()
        self.ser.write(cmd_str.encode("utf-8"))
        print(f"已连接到freezing_pulse 已发送幅度设置命令：{cmd_str}")
        self.ser.close()
        self.sock.close()
        print("连接已关闭")        
        #todo 20251210
    # def  configRydbergBluefre1(self, indexInstru):
    #     """
    #     Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
    #     20250909何千蛟: 连接trap射频，调节频率
    #     """
    #     # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
    #     IP = "192.168.1.22"
    #     PORT = 5025
    #     try:
    #         self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    #         self.sock.connect((IP, PORT))
    #         print(f"已连接到RydbergBlue射频{IP}:{PORT}")
    #     except Exception as e:
    #         print(f"RydbergBlue射频连接失败: {e}")
    #         return
        
    #     # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
    #     fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
    #     set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
    #     self.sock.sendall((set_amp_cmd + "\n").encode())
    #     time.sleep(0.01)
    #     print(f"📤RydbergBlue 已发送频率设置命令：{set_amp_cmd}")
        
    #     self.sock.close()
    #     print("连接已关闭")   
    
    # def configRydbergBlueamp1(self, indexInstru):
        
    #     # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
    #     IP = "192.168.1.22"
    #     PORT = 5025
    #     try:
    #         self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    #         self.sock.connect((IP, PORT))
    #         print(f"已连接到RydbergBlue射频{IP}:{PORT}")
    #     except Exception as e:
    #         print(f"RydbergBlue射频连接失败: {e}")
    #         return
    #     set_load_cmd = "C1:OUTPut LOAD,50\n"
    #     self.sock.sendall(set_load_cmd.encode('utf-8'))
    #     print(f"已发送负载设置命令：{set_load_cmd.strip()}")
    #     # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
    #     amp = str(self.parent.paramInstru[indexInstru][1]/1000)
    #     set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
    #     self.sock.sendall((set_amp_cmd + "\n").encode())
    #     time.sleep(0.01)
    #     print(f"📤 RydbergBlue 已发送幅度设置命令：{set_amp_cmd}")
        
    #     self.sock.close()
    #     print("连接已关闭")
        
    # def  configRydbergRedfre2(self, indexInstru):
    #     """
    #     Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
    #     20250909何千蛟: 连接trap射频，调节频率
    #     """
    #     # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
    #     IP = "192.168.1.22"
    #     PORT = 5025
    #     try:
    #         self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    #         self.sock.connect((IP, PORT))
    #         print(f"已连接到RydbergRed射频{IP}:{PORT}")
    #     except Exception as e:
    #         print(f"RydbergRed射频连接失败: {e}")
    #         return
        
    #     # 4. 调整C2通道频率（手册3.6节命令：<通道>:BSWV AMP,<值>）
    #     fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
    #     set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
    #     self.sock.sendall((set_amp_cmd + "\n").encode())
    #     time.sleep(0.01)
    #     print(f"📤RydbergRed 已发送频率设置命令：{set_amp_cmd}")
        
    #     self.sock.close()
    #     print("连接已关闭")   
    
    # def configRydbergRedamp2(self, indexInstru):
        
    #     # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
    #     IP = "192.168.1.22"
    #     PORT = 5025
    #     try:
    #         self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    #         self.sock.connect((IP, PORT))
    #         print(f"已连接到RydbergRed射频{IP}:{PORT}")
    #     except Exception as e:
    #         print(f"RydbergRed射频连接失败: {e}")
    #         return
    #     set_load_cmd = "C2:OUTPut LOAD,50\n"
    #     self.sock.sendall(set_load_cmd.encode('utf-8'))
    #     print(f"已发送负载设置命令：{set_load_cmd.strip()}")
    #     # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
    #     amp = str(self.parent.paramInstru[indexInstru][1]/1000)
    #     set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
    #     self.sock.sendall((set_amp_cmd + "\n").encode())
    #     time.sleep(0.01)
    #     print(f"📤 RydbergRed 已发送幅度设置命令：{set_amp_cmd}")
        
    #     self.sock.close()
    #     print("连接已关闭")
        
    def  configtrapfre_with_DSBAM(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接trap射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤trap 已发送频率设置命令：{set_amp_cmd}")
        
        set_load_cmd = "C2:MDWV STATE,ON\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation On {set_load_cmd.strip()}")

        # Set the modulation type as DSBAM
        set_am_dsb_cmd = "C2:MDWV DSBAM\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Mode as DSBAM：{set_am_dsb_cmd.strip()}")

        # 2.2 设置调制源为外部输入（EXT表示外部）MDWV AM,MDSP,SINE 
        set_am_dsb_cmd = "C2:MDWV DSBAM,SRC,EXT\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Source to be External：{set_am_dsb_cmd.strip()}")
        
        
        self.sock.close()
        print("连接已关闭")    
    
    
    def configTrapAmpMod(self, indexInstru):
        """
        Set the EOM to DSB-AM mode with external modulation source, and set RF output level (paramInstru[indexInstru][1])
        20250826何千蛟: 连接trap射频，调节振幅，新增DSB-AM模式及外部调制源配置
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"trap射频连接失败: {e}")
            return
        
        # 3. 调整C2通道载波幅度（原振幅设置，此处为AM载波的幅度）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)  # 转换为Vpp单位
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"  # 设置载波幅度（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送载波幅度设置命令：{set_amp_cmd}")
        
        set_load_cmd = "C2:MDWV STATE,ON\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation On {set_load_cmd.strip()}")

        # Set the modulation type as DSBAM
        set_am_dsb_cmd = "C2:MDWV DSBAM\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Mode as DSBAM：{set_am_dsb_cmd.strip()}")

        # 2.2 设置调制源为外部输入（EXT表示外部）MDWV AM,MDSP,SINE 
        set_am_dsb_cmd = "C2:MDWV DSBAM,SRC,EXT\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Source to be External：{set_am_dsb_cmd.strip()}")
        
        # 关闭连接
        self.sock.close()
        print("连接已关闭")
        
        
    def configmov_tweamp1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250826何千蛟: 连接trap射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"trap射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        # set_freq_cmd = "C1:BSWV FRQ,2000Hz"  # 示例：设置为2000Hz（支持Hz/kHz/MHz）
        # sock.sendall((set_freq_cmd + "\n").encode("utf-8"))
        # time.sleep(0.01)
        # print(f"📤 已发送频率设置命令：{set_freq_cmd}")
        self.sock.close()
        print("连接已关闭")
    
    def  configmov_twefre1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接trap射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤trap 已发送频率设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
    
    
    
    def configcoolmotamp1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接coolingmot射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.11"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到cool射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")

    def  configcoolmotfre1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接coolingpush射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.11"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到cool射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤coolpush 已发送频率设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")

        

    def configCoolmotAmpMod(self, indexInstru):

        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.11"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"trap射频连接失败: {e}")
            return
        
        # 3. 调整C1通道载波幅度（原振幅设置，此处为AM载波的幅度）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)  # 转换为Vpp单位
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"  # 设置载波幅度（支持Vpp/Vrms/dBm）
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送载波幅度设置命令：{set_amp_cmd}")
        
        set_load_cmd = "C1:MDWV STATE,ON\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation On {set_load_cmd.strip()}")

        # Set the modulation type as DSBAM
        set_am_dsb_cmd = "C1:MDWV DSBAM\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Mode as DSBAM：{set_am_dsb_cmd.strip()}")

        # 2.2 设置调制源为外部输入（EXT表示外部）MDWV AM,MDSP,SINE 
        set_am_dsb_cmd = "C1:MDWV DSBAM,SRC,EXT\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Source to be External：{set_am_dsb_cmd.strip()}")
        
        # 关闭连接
        self.sock.close()
        print("连接已关闭")    
        
    def  configCoolmotFre_with_DSBAM(self, indexInstru):

        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.11"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤trap 已发送频率设置命令：{set_amp_cmd}")
        
        set_load_cmd = "C1:MDWV STATE,ON\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation On {set_load_cmd.strip()}")

        # Set the modulation type as DSBAM
        set_am_dsb_cmd = "C1:MDWV DSBAM\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Mode as DSBAM：{set_am_dsb_cmd.strip()}")

        # 2.2 设置调制源为外部输入（EXT表示外部）MDWV AM,MDSP,SINE 
        set_am_dsb_cmd = "C1:MDWV DSBAM,SRC,EXT\n"  
        self.sock.sendall(set_am_dsb_cmd.encode('utf-8'))
        time.sleep(0.01)
        print(f"set the Modulation Source to be External：{set_am_dsb_cmd.strip()}")
        
        
        self.sock.close()
        print("连接已关闭")    


    def configcoolpushamp2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接coolingpush射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.11"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到cool射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤coolpush 已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
        
    def  configcoolpushfre2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接coolingpush射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.11"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到cool射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤coolpush 已发送频率设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
    

        
    def  configrepumpfre1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接repump射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.2"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到repump射频{IP}:{PORT}")
        except Exception as e:
            print(f"repump射频连接失败: {e}")
            return
        

        
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C1:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤repump 已发送频率设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
    
    def configrepumpamp1(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接repump射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.2"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到repump射频{IP}:{PORT}")
        except Exception as e:
            print(f"repump射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
    
    def  configramanrepumpfre2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接ramanrepump射频，调节频率
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.2"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到ramanrepump射频{IP}:{PORT}")
        except Exception as e:
            print(f"ramanrepump射频连接失败: {e}")
            return
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        fre = str(self.parent.paramInstru[indexInstru][1]*1000000)
        set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤repump 已发送频率设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
    
    def configramanrepumpamp2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250909何千蛟: 连接ramanrepump射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.2"
        PORT = 5025
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((IP, PORT))
            print(f"已连接到ramanrepump射频{IP}:{PORT}")
        except Exception as e:
            print(f"ramanrepump射频连接失败: {e}")
            return
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        self.sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"
        self.sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        self.sock.close()
        print("连接已关闭")
    
    def _common_socket_config(self, ip, port, param_value, param_type, instru_name, despacito_param, indexInstru):
        """
        通用Socket配置函数：复用频率/幅度的连接、设置、验证逻辑
        :param ip: 仪器IP地址
        :param port: 仪器端口（默认5025）
        :param param_value: 待设置的参数值（频率/MHz 或 幅度/dBm）
        :param param_type: 参数类型（"frequency"=频率，"amplitude"=幅度）
        :param instru_name: 仪器名称（用于打印日志，如"蓝光"、"拉曼"）
        :param despacito_param: 启用despacito的参数名（如"Blue Frequency"，None表示不启用）
        :param indexInstru: 参数索引（用于兼容despacito判断）
        """
        try:
            # 1. 建立Socket连接（新增：设置连接超时5秒，避免无限阻塞）
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(0.1)  # 新增：设置Socket总超时（连接+接收）
            self.sock.connect((ip, port))
            print(f"已连接到{instru_name}射频 {ip}:{port}")
    
            # 2. 处理despacito渐进式调整（仅频率参数且despacito_param不为None时生效）
            if param_type == "frequency" and despacito_param is not None:
                # 判断despacito是否启用（复用原有逻辑）
                #print(1)
                despacito = any(element[0] == despacito_param and element[1] for element in self.parent.despacito_list)
                #print(2)
                if despacito:
                    #print(3)
                    # 读取当前频率（单位：MHz）
                    self.sock.sendall(b':SOUR:FREQ?\n')
                    time.sleep(0.01)
                    # 新增：接收当前频率时捕获超时与解码错误
                    try:
                        freq_current_raw = self.sock.recv(1024)  # 接收原始字节数据
                        if not freq_current_raw:  # 若接收为空（连接断开）
                            raise ConnectionAbortedError(f"{instru_name}射频连接已断开，无法读取当前频率")
                        freq_current = float(freq_current_raw.decode().strip()) / 1e6
                    except socket.timeout:
                        raise TimeoutError(f"{instru_name}射频读取当前频率超时（>0.01秒）")
                    except (UnicodeDecodeError, ValueError) as e:
                        raise ValueError(f"{instru_name}射频频率数据解析失败：{e}，原始数据：{freq_current_raw}")
                    
                    freq_step = 1  # 固定步长1MHz（与原逻辑一致）
                    freq_diff = float(param_value) - freq_current
    
                    # 避免频率差为0导致np.arange无输出（与原逻辑一致）
                    if freq_diff == 0.0:
                        freq_diff = 1
    
                    # 渐进式调整频率
                    for freq_intermediate in np.arange(
                        freq_current + freq_step * np.sign(freq_diff),
                        float(param_value),
                        freq_step * np.sign(freq_diff)
                    ):
                        set_cmd_des = f':SOUR:FREQ {freq_intermediate} MHz'.encode()
                        self.sock.sendall(set_cmd_des + b'\n')
                        time.sleep(0.01)
    
            # 3. 设置目标参数（频率或幅度）
            if param_type == "frequency":
                # 频率设置命令（单位：MHz）
                set_cmd = f':SOUR:FREQ {param_value} MHz'.encode()
               #print(4)
                # 频率验证命令
                verify_cmd = b':SOUR:FREQ?'
                unit = "MHz"
            else:  # param_type == "amplitude"
                # 幅度设置命令（单位：dBm，与原Raman幅度逻辑一致）
                set_cmd = f':SOUR:POW {param_value} DBM'.encode()
                # 幅度验证命令
                verify_cmd = b':SOUR:POW?'
                unit = "DBM"
    
            # 发送设置命令
            self.sock.sendall(set_cmd + b'\n')
            #print(5)
    
            # 4. 验证设置结果（与原逻辑一致，频率验证等待0.01s）
            self.sock.sendall(verify_cmd + b'\n')
            time.sleep(0.01)  # 频率验证等待更长时间
            # 新增：接收验证结果时捕获超时、连接断开、数据解析错误
            try:
                new_param_raw = self.sock.recv(1024)  # 接收原始字节数据
                if not new_param_raw:  # 若接收为空（连接被仪器主动断开）
                    raise ConnectionAbortedError(f"{instru_name}射频连接已断开，无法接收验证结果")
                new_param = float(new_param_raw.decode().strip())  # 解码并转换为数值
            except socket.timeout:
                # 明确抛出超时错误，包含仪器与参数类型信息
                raise TimeoutError(f"{instru_name}{'频率' if param_type == 'frequency' else '幅度'}验证超时（>0.01秒），请检查仪器响应")
            except UnicodeDecodeError as e:
                # 解码失败（如仪器返回非UTF-8格式数据）
                raise ValueError(f"{instru_name}{'频率' if param_type == 'frequency' else '幅度'}数据解码失败：{e}，原始字节：{new_param_raw}")
            except ValueError as e:
                # 转换为float失败（如仪器返回非数值字符串）
                raise ValueError(f"{instru_name}{'频率' if param_type == 'frequency' else '幅度'}数值转换失败：{e}，原始数据：{new_param_raw.decode('utf-8', errors='replace')}")
            #print(6)
    
            # 转换单位并打印结果（频率转MHz，幅度保持dBm）
            if param_type == "frequency":
                new_param = new_param / 1e6
                print(f"{instru_name}频率设置完成: {new_param:.6f} {unit}")
            else:
                print(f"{instru_name}幅度设置完成: {new_param:.2f} {unit}")
    
        except Exception as e:
            # 打印带仪器名称的错误日志
            print(f"{instru_name}{'频率' if param_type == 'frequency' else '幅度'}配置失败: {e}")
        finally:
            # 确保连接关闭（与原逻辑一致）
            if 'sock' in locals():
                self.sock.close()
                print(f"{instru_name}射频连接已关闭")


    def configMWGenerator_1(self, indexInstru):
        """配置微波发生器1"""
        try:
            self.mw_gen = self.rm.open_resource("GPIB::23", read_termination='\n')
            self.freq = str(self.parent.paramInstru[indexInstru][1])
            self.mw_gen.write(f'FREQ {self.freq}e6') 
            self.mw_gen.close()
        except:
            print("无法连接到MW Generator 1")


    def configMWGenerator_2(self, indexInstru):
        """配置微波发生器2（sim-safe）"""
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] configMWGenerator_2 skipped (no visa / stub)")
            return
        try:
            self.mw_gen = self.rm.open_resource("GPIB::24", read_termination='\n')
            self.freq = str(self.parent.paramInstru[indexInstru][1])
            self.mw_gen.write(f'FREQ {self.freq}e6')
            self.mw_gen.close()
        except Exception as e:
            print(f"[SIM] configMWGenerator_2 failed: {e}")


    def config_AWG_Vy(self, indexInstru):
        """配置AWG的Vy电压（sim-safe）"""
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] config_AWG_Vy skipped (no visa / stub)")
            return
        try:
            self.awg = self.rm.open_resource('USB0::0x0957::0x2C07::MY52810696::0::INSTR', read_termination='\n')
            Vy = str(self.parent.paramInstru[indexInstru][1])
            self.awg.write('SOUR1:FUNC DC')
            self.awg.write(f'SOUR1:VOLTage:OFFSet {Vy} mV')
            self.awg.close()
        except Exception as e:
            print(f"[SIM] config_AWG_Vy failed: {e}")


    def config_AWG_Vz(self, indexInstru):
        """配置AWG的Vz电压（sim-safe）"""
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] config_AWG_Vz skipped (no visa / stub)")
            return
        try:
            self.awg = self.rm.open_resource('USB0::0x0957::0x2C07::MY52810696::0::INSTR', read_termination='\n')
            Vz = str(self.parent.paramInstru[indexInstru][1])
            self.awg.write('SOUR2:FUNC DC')
            self.awg.write(f'SOUR2:VOLTage:OFFSet {Vz} mV')
            self.awg.close()
        except Exception as e:
            print(f"[SIM] config_AWG_Vz failed: {e}")


    def config_AWG_Vx(self, indexInstru):
        """配置AWG的Vx电压（sim-safe）"""
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] config_AWG_Vx skipped (no visa / stub)")
            return
        try:
            self.awg = self.rm.open_resource('GPIB0::10::INSTR', read_termination='\n')
            Vx = str(self.parent.paramInstru[indexInstru][1])
            self.awg.write('SOUR1:FUNC DC')
            self.awg.write(f'SOUR1:VOLTage:OFFSet {Vx} mV')
            self.awg.close()
        except Exception as e:
            print(f"[SIM] config_AWG_Vx failed: {e}")


    def configMWCarrier(self, indexInstru):
        """配置微波载波（sim-safe）"""
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] configMWCarrier skipped (no visa / stub)")
            return
        try:
            self.mw_carr = self.rm.open_resource("GPIB::19", read_termination='\n')
            self.freq = str(self.parent.paramInstru[indexInstru][1])
            self.mw_carr.write(f'FREQ {self.freq} MHz')
            self.mw_carr.close()
        except Exception as e:
            print(f"[SIM] configMWCarrier failed: {e}")


    # def configtrapamp2(self, indexInstru):
    #     """配置陷阱幅度"""
    #     IP = "192.168.1.18"
    #     PORT = 5025
        
    #     try:
    #         sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    #         sock.connect((IP, PORT))
    #         print(f"已连接到trap射频 {IP}:{PORT}")
            
    #         amp = str(self.parent.paramInstru[indexInstru][1]/1000)
    #         set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"
    #         sock.sendall((set_amp_cmd + "\n").encode())
    #         time.sleep(0.01)
    #         print(f"陷阱幅度设置命令: {set_amp_cmd}")
            
    #     except Exception as e:
    #         print(f"trap射频连接失败: {e}")
    #     finally:
    #         if 'sock' in locals():
    #             sock.close()
    #             print("trap射频连接已关闭")


    def configAWGGenerator(self, indexInstru):
        """配置AWG发生器（sim-safe）"""
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] configAWGGenerator skipped (no visa / stub)")
            return
        try:
            self.awg_gen = self.rm.open_resource("USB0::0x0957::0x5407::MY53700323::0::INSTR", read_termination='\n')
            self.freq = str(self.parent.paramInstru[indexInstru][1])
            self.awg_gen.write(f':SOURce:FREQ {self.freq}e6')
            self.awg_gen.close()
        except Exception as e:
            print(f"[SIM] configAWGGenerator failed: {e}")


    # ================================================================
    # 3D电极电势控制函数 (Vx,Vy,Vz + 8×offset → 8×SDG2042X AWG)
    # ================================================================

    def _get_electrode_config(self, label):
        """电极标签 "Vijk" → (ip, channel)"""
        return self.electrode_config[label]

    def _compute_electrode_voltages(self, Vx, Vy, Vz):
        """
        Vx, Vy, Vz (mV) + 各电极offset → {"V111": val, ...}
        Vijk = sign(i)*Vx + sign(j)*Vy + sign(k)*Vz + Vijk_offset
        """
        off = self._V_offset
        return {
            "V111": +Vx + Vy + Vz + off["V111"],
            "V110": +Vx + Vy - Vz + off["V110"],
            "V101": +Vx - Vy + Vz + off["V101"],
            "V100": +Vx - Vy - Vz + off["V100"],
            "V011": -Vx + Vy + Vz + off["V011"],
            "V010": -Vx + Vy - Vz + off["V010"],
            "V001": -Vx - Vy + Vz + off["V001"],
            "V000": -Vx - Vy - Vz + off["V000"],
        }

    def _write_electrodes(self, voltages, dry_run=False):
        """将电压字典写入SDG2042X (TCP:5025 SCPI)，独立异常隔离
        BSWV OFST 默认单位V，mV值除以1000传输；
        每次TCP连接前等待0.1s确保前一个连接彻底释放。"""
        PORT, MAX_V = 5025, 10000  # ±10V Hi-Z

        for label, v in voltages.items():
            ip, ch = self._get_electrode_config(label)

            if abs(v) > MAX_V:
                print(f"⚠ {label} {v}mV 超范围, 钳位至 ±{MAX_V}mV")
                v = max(-MAX_V, min(MAX_V, v))

            v_volt = v / 1000.0  # SDG2042X BSWV OFST 默认单位 V

            if dry_run:
                print(f"[DRY] {label}({ip}:{ch}): OFF,LOAD,HZ → BSWV DC,OFST,{v_volt} → ON")
                continue

            try:
                time.sleep(0.1)  # 等前一个连接彻底释放，避免C1/C2冲突
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(3)
                s.connect((ip, PORT))
                s.sendall(f"{ch}:OUTP OFF,LOAD,HZ\n".encode())           # ① 关输出 + 设 Hi-Z
                time.sleep(0.05)
                s.sendall(f"{ch}:BSWV WVTP,DC,OFST,{v_volt}\n".encode())  # ② 设 DC 电压
                time.sleep(0.05)
                s.sendall(f"{ch}:OUTP ON\n".encode())              # ③ 开输出
                s.close()
                print(f"✓ {label}({ip}:{ch}) DC {v_volt} V ({v} mV)")
            except Exception as e:
                print(f"✗ {label}({ip}:{ch}) 失败: {e}")

    def set_V(self, Vx, Vy=None, Vz=None):
        """
        设置三轴电势 (mV) + 现有offset → 更新全部8个电极。
        set_V(Vx, Vy, Vz)  — 全部设置
        set_V(Vx, Vy)      — 仅设Vx,Vy (Vz不变)
        set_V(Vx)          — 仅设Vx (Vy,Vz不变)
        """
        if Vy is None:
            Vy = self._V[1]
        if Vz is None:
            Vz = self._V[2]
        self._V = [Vx, Vy, Vz]
        self._write_electrodes(self._compute_electrode_voltages(Vx, Vy, Vz))
        print(f"Vx={Vx} Vy={Vy} Vz={Vz} mV")

    def set_V_offset(self, label, val_mV):
        """
        设置单个电极偏置 (mV) — 仅更新该电极对应的AWG。
        label: "V111"..."V000"
        """
        if self._V_offset[label] == val_mV:
            return  # 数值未变，跳过
        self._V_offset[label] = val_mV
        all_voltages = self._compute_electrode_voltages(*self._V)
        self._write_electrodes({label: all_voltages[label]})
        print(f"{label}_offset = {val_mV} mV")

    def get_V(self, read_hardware=False):
        """返回 (Vx, Vy, Vz) mV。read_hardware=True 从AWG回读并反算。"""
        if not read_hardware:
            return tuple(self._V)

        PORT = 5025
        readings = {}
        for label in ["V111","V110","V101","V100","V011","V010","V001","V000"]:
            ip, ch = self._get_electrode_config(label)
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(3)
                s.connect((ip, PORT))
                s.sendall(f"{ch}:BSWV?\n".encode())
                time.sleep(0.05)
                resp = s.recv(4096).decode().strip()
                s.close()

                import re
                m = re.search(r'OFST,([-\d.]+)', resp)
                if not m:
                    print(f"解析失败 {label}({ip}:{ch}): {resp}")
                    return None
                v = float(m.group(1))
                if 'MV' not in resp.upper():
                    v *= 1000
                readings[label] = v
            except Exception as e:
                print(f"读取失败 {label}({ip}:{ch}): {e}")
                return None

        # 回读的是总电压 = Vijk_base + offset，反算时先减offset再求Vx/Vy/Vz
        off = self._V_offset
        raw = {}
        for label in readings:
            raw[label] = readings[label] - off[label]

        Vx = (raw["V111"] + raw["V110"] + raw["V101"] + raw["V100"]) / 4
        Vy = (raw["V111"] + raw["V110"] + raw["V011"] + raw["V010"]) / 4
        Vz = (raw["V111"] + raw["V101"] + raw["V011"] + raw["V001"]) / 4
        self._V = [Vx, Vy, Vz]
        return Vx, Vy, Vz

    def init_electrodes(self):
        """初始化全部8个电极: DC模式, 0mV, Hi-Z"""
        if not hasattr(self, '_V'):
            self._V = [0.0, 0.0, 0.0]
        if not hasattr(self, '_V_offset'):
            self._V_offset = {f"V{i}{j}{k}": 0.0
                              for i in "01" for j in "01" for k in "01"}
        self._write_electrodes(self._compute_electrode_voltages(*self._V))
        print(f"电极初始化完成 V={self._V} mV  offset={self._V_offset}")


    def configDelayGenerator(self):
        """配置延迟发生器（sim-safe）"""
        print('configuring delay generator')
        print('配置延迟发生器')
        if not getattr(self, '_visa_available', False) or self.rm is None:
            print("[SIM] configDelayGenerator skipped (no visa / stub)")
            return
        try:
            listeDG = self.parent.paramDG
            add_offset = self.parent.delayGeneratorWindow.add_offset_check_ischecked
            listeDelay = get_delay_table(listeDG, add_offset)

            # 配置第一个延迟发生器
            self.DG1 = self.rm.open_resource("GPIB::2", read_termination='\n')
            self.DG1.write('tsrc 1')
            for i in range(8):
                self.DG1.write(f'dlay {i+2},0,{listeDelay[i]}e-9')
            self.DG1.close()

            # 配置第二个延迟发生器
            self.DG2 = self.rm.open_resource("GPIB::5", read_termination='\n')
            self.DG2.write('tsrc 1')
            for i in range(8):
                self.DG2.write(f'dlay {i+2},0,{listeDelay[8+i]}e-9')
            print("延迟发生器配置完成")
            self.DG2.close()
        except Exception as e:
            print(f"[SIM] configDelayGenerator failed: {e}")


    def runOneMeasurement(self):
        """执行单次测量循环"""
        print(f"步骤 # {self.parent.SLPanel.compteurSL[0]}")
        
        # 重置迭代计数器
        self.parent.controlIterations.compteurIterations = 0
        self.resetCompteurIterationsSignal.emit()

        # 执行测量循环
        while self.parent.controlIterations.compteurIterations < self.parent.controlIterations.nbIterations:
            # 启动任务
            self.parent.taskDO1.StartTask()
            self.parent.taskDO2.StartTask()
            self.parent.taskAO.StartTask()
            
            # 测量启动时间
            if self.start_time_flag:
                self.start_time_end = time.time()
                print(f"启动时间: {np.round((self.start_time_end - self.start_time)*1000, 1)} ms")
                self.start_time_flag = False
                
            if self.between_loop_flag:
                self.between_loop_end = time.time()
                print(f"循环间隔时间: {np.round((self.between_loop_end - self.between_loop_start)*1000, 1)} ms")
                self.between_loop_flag = False

            # 等待所有设备就绪
            while not self.parent.are_alldevices_ready():
                self.parent.parent.processEvents()
            
            print(f"\t迭代 # {self.parent.controlIterations.compteurIterations} / {self.parent.controlIterations.nbIterations}")
            print(f"\t步骤 # {self.parent.SLPanel.compteurSL[0]}")
            
            # 发送触发信号给Detektor
            msg = 'r'
            # t2: sim-mode 下 synchroArduino 可能是 None（见 ControlExp_v20 A8a 占位）
            if getattr(self.parent, 'synchroArduino', None) is not None:
                try:
                    self.parent.synchroArduino.write(bytearray(msg, 'ascii'))
                except Exception as e:
                    print(f"[SIM] synchroArduino.write failed: {e}")
            print("\t\t准备就绪")
            self.is_ready_signal.emit(True)
   
            # 等待任务完成
            time_begin = time.time()
            while self.parent.performMeasurement:
                doneFlag1 = PyDAQmx.bool32()
                doneFlag2 = PyDAQmx.bool32()
                doneFlag3 = PyDAQmx.bool32()
                
                self.parent.taskDO1.IsTaskDone(PyDAQmx.byref(doneFlag1))
                self.parent.taskDO2.IsTaskDone(PyDAQmx.byref(doneFlag2))
                self.parent.taskAO.IsTaskDone(PyDAQmx.byref(doneFlag3))

                if doneFlag1 and doneFlag2 and doneFlag3:
                    break
            
            time_now = time.time() - time_begin
            print(f"\t\t迭代持续时间: {np.round(time_now*1000, 1)} ms\n")

            # 停止任务
            self.parent.taskDO1.StopTask()
            self.parent.taskDO2.StopTask()
            self.parent.taskAO.StopTask()
            
            if not self.parent.performMeasurement:
                break

            # 更新迭代计数器
            if doneFlag1 and doneFlag2 and doneFlag3:
                self.parent.controlIterations.compteurIterations += 1
                self.updateCompteurIterationsSignal.emit()
        
        # 更新GUI状态
        self.is_ready_signal.emit(False)
        print(f"步骤 # {self.parent.SLPanel.compteurSL[0]} 完成\n")

        # 检查校准请求
        filename_infoexchange = DIR_INFO_EXCHANGE + '/TalkToCondeTrol.dat'
        try:
            with open(filename_infoexchange, 'r') as f:
                for line in f:
                    line = line.strip().split('\t')
                    if len(line) > 0 and int(line[0]) == 1:
                        print("收到校准请求，终止当前线程")
                        exp_current_step = line[1] if len(line) > 1 else ""
                        self.calibration_start_signal_running.emit(exp_current_step)
                        generalFunc.save(filename_infoexchange, [[0]], header=None)
                        self.parent.performMeasurement = False
        except Exception as e:
            print(f"读取校准请求失败: {e}")
