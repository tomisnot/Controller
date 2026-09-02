# -*- coding: utf-8 -*-
"""
Created on Wed Nov 23 10:07:55 2016

@author: CHADOQ
"""
import time
import numpy as np
import PyDAQmx
# import nidaqmx

from PyQt5 import QtCore
# import visa
import pyvisa as visa
import os

import socket
import sys

USUAL_DIR = os.getcwd()
DUMMY_FILE = USUAL_DIR + '//params//Dummy//dummy.txt'
# DIR_INFO_EXCHANGE = 'C:/Users/CHADOQ/Desktop/InfoExchange' # communication folder between Detektor and Condetrol
DIR_INFO_EXCHANGE = 'D:/Controller_Share/InfoExchange' # communication folder between Detektor and Condetrol
import generalFunc


def oneSLIteration(x,list_params_SL,compteurSL,timeInstructionDO,timeInstructionAO,paramInstru,paramDG,nbSteps):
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
    # Get the key_parameter (what kind of paramter we are varying in the SuperLoop x) 
    key_parameter = list_params_SL[x][0]
    # Get the list of step indexes (column index). 
    # BE CAREFUL list_step_index is a list that can contain only one element!!
    # (most general case to code it under a list)
    if list_params_SL[x][1] == 'all':
        list_step_index = range(nbSteps)
    else:
        list_step_index = list_params_SL[x][1].split(",")
    # Get the list of channel indexes (line index). 
    # BE CAREFUL list_channel_index is a list that can contain only one element!!
    # (most general case to code it under a list)
    list_channel_index = list_params_SL[x][2].split(",")
    # The new value of the changed parameter   
    paramChanged = list_params_SL[x][4][compteurSL[x]]
    
    
    # We change the configuring array as a function of the key_parameter we read 
    if key_parameter == "Duration Step":
        for step_index in list_step_index:
            timeInstructionDO[0][int(step_index)-1] = int(paramChanged)
    elif key_parameter=="State DO":
        for step_index in list_step_index:
            for channel_index in list_channel_index:
                timeInstructionDO[int(channel_index)-1][int(step_index)-1] = paramChanged
    elif key_parameter=="Value AO":
        for step_index in list_step_index:
            for channel_index in list_channel_index:
                timeInstructionAO[int(channel_index)-1][int(step_index)-1] = float(paramChanged)
    elif key_parameter=="Blue Frequency":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Blue Frequency":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="Red Frequency":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Red Frequency":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="MW Generator 1":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="MW Generator 1":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="MW Generator 2":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="MW Generator 2":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter == "Delay Generator":
        for step_index in list_step_index:
            for channel_index in list_channel_index:
                line =  4*(int(step_index)-1)+(int(channel_index)-1)//2
                col = 2*((int(channel_index)-1)%2) +3                  
                paramDG[line][col] = int(paramChanged)
              
    elif key_parameter=="Freq AWG":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="AWG Generator":                    
                paramInstru[j][1] = float(paramChanged) 
                
    elif key_parameter=="MW Carrier":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="MW Carrier":                    
                paramInstru[j][1] = float(paramChanged)

    elif key_parameter=="Raman frequency":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Raman frequency":                    
                paramInstru[j][1] = float(paramChanged)
                
                
    elif key_parameter=="Raman modulation":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Raman modulation":                    
                paramInstru[j][1] = float(paramChanged)
                
    
                
#    elif key_parameter=="AWG Raman mod":
#        # look at all the instruments to match both key_parameter and modify the
#        # correct instrument (so the correct sublist of paramInstru)
#        for j in range(nbInstru):
#            if paramInstru[j][0]=="AWG Raman mod":                    
#                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter=="Vx":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Vx":                    
                paramInstru[j][1] = float(paramChanged)

    elif key_parameter=="Vy":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Vy":                    
                paramInstru[j][1] = float(paramChanged)                
    
    elif key_parameter=="Vz":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Vz":                    
                paramInstru[j][1] = float(paramChanged)  
    elif key_parameter=="Raman amplitude":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="Raman amplitude":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter==" 840 trap AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="840 trap AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter==" coolmot AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="coolmot AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
    elif key_parameter==" coolpush AOM(amp)":
        # look at all the instruments to match both key_parameter and modify the
        # correct instrument (so the correct sublist of paramInstru)
        for j in range(nbInstru):
            if paramInstru[j][0]=="coolpush AOM(amp)":                    
                paramInstru[j][1] = float(paramChanged)
                
    elif key_parameter == "Dummy":
        with open(DUMMY_FILE,'w') as f:
            f.write(str(paramChanged))
            
        f.close()


    
                
def get_delay_table(listeDG, add_offset = False):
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
    # we want the absolute delays for the 16 channels, stored in a 1d array
    listeDelay = [0]*16
    # for each channel
    for i in range(16):
        # 1) Evaluate the delay and the reference for the channel.
        ref = int(listeDG[i//2][2*(i%2)+2])
        absolute_delay = int(listeDG[i//2][2*(i%2)+3])
        # 2) Two cases
        # case a)
        if ref==0:
            listeDelay[i] = absolute_delay
        # case b)
        else:
            while(ref!=0):
                absolute_delay += int(listeDG[(ref-1)//2][2*((ref-1)%2)+3])
                ref = int(listeDG[(ref-1)//2][2*((ref-1)%2)+2])
            listeDelay[i] = absolute_delay
        # 3) add offset if we want
        if add_offset : 
            offset = int(listeDG[i//2][1])
            listeDelay[i] -= offset
            
    return listeDelay
    
class runExperimentThread(QtCore.QThread):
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
    
    
    # We use different kind of signals to update the GUI 
    # Some signals have to transmit an int, which the index x of the SuperLoop in concern
    
    # 1) modify the DO and AO Panels (not in use for now)
    updateGUISignal = QtCore.pyqtSignal(int)
    # 2) increase by one the counting iterations element of the xth SuperLoop
    updateCompteurSLSignal = QtCore.pyqtSignal(int)
    # 3) reset to 0 the counting iterations element of the xth SuperLoop
    resetCompteurSLSignal = QtCore.pyqtSignal(int) 
    # 4) set all the SuperLoop conting iterations elements to maximum values
    completeCompteurSLSignal = QtCore.pyqtSignal()    
    # 5) increase by one the counting iterations element of the inner core Loop
    updateCompteurIterationsSignal = QtCore.pyqtSignal()    
    # 6) reset to 0 the counting iterations element of the inner core Loop
    resetCompteurIterationsSignal = QtCore.pyqtSignal()
    
    calibration_start_signal_running = QtCore.pyqtSignal(str)

    is_ready_signal = QtCore.pyqtSignal(bool)
    
    updateInstruTab_signal = QtCore.pyqtSignal(str,float)
    
    updateAmplitudeAddressingAWG_signal = QtCore.pyqtSignal()
    
    updateAmplitudesingleAddressingAWG_signal = QtCore.pyqtSignal()


    
    def __init__(self,parent):
        QtCore.QThread.__init__(self)
        #ExpControl window is the parent
        self.parent = parent
        # signal emitted by the ExpControl window to start a "stop clock"
        # to measure the time to start the thread 
        self.parent.start_time_signal.connect(self.get_start_time)
        
        # The resource Manager instance allows to control the instruments
        # in the experiment (Blue EOM, MW generator, delay gelerator...)
        self.rm =  visa.ResourceManager()
        
#    def ini(self,parameters)
        

    def __del__(self):
        self.wait()
        
    def run(self):
        """
        Once the User presses start in the GUI, the run function of the thread 
        is launched. It will stop when all the iterations of the inner core loop
        and Superloops are done, or when the user presses the Stop Button. 
        
        If the user presses the Stop Button, the boolean of the ExpControl window
        performMeasurement becomes False. This is why we keep evaluating this boolean,
        in each loop of the run function or of the runOneMeasurement function: if it
        is False, we get out of all the loops (use of the python break function) and
        come to the end of the run function, that is to say we stop the experiment.
        
        We discriminate between two cases: if there are some SuperLoops or not.
        The second case is the simplest, we have to:
        1) configure the delay generator
        2) configure the instruments
        3) perform the experiment (runOneMeasurement function), which is doing the inner
           core loop.
        We do the 1) and 2) steps even if we did not modify the settings of the instruments
        or the delay generator, because even if it is useless it does not take a lot of time
        and it makes the code simpler.
        
        The first case is more complicated because we have to run the different nested
        SuperLoops iterations, and we don't know in advance how many there are.
        The logic is the following:
        A) We update the counting iterations elements values (most complicated)
        B) We update the configuring arrays as a function of the counting iterations
           elements (see the oneSLIteration function)
        C) We rewrite the tasks on the NI cards (if needed, because this writing takes
           a lot of time)
        D) We do the 1), 2) and 3) steps
        
        To explain how A) works, we take a simple example.
        We have three SuperLoops, the first loop has to do 5 iterations,
        the second 10 and the third 2. The final loop is the most nested one.
        The counting iterations elements, which are compteurSL[x] in the program
        (x is the index of the SuperLoop being run) will take the following values
        during the 5*10*2 SuperLoop Iterations:
        
        [0,0,0] , [0,0,1] , [0,1,0] , [0,1,1] , [0,2,0] , ... , [0,9,0] , [0,9,1] , [1,0,0] , [1,0,1], ... , [4,9,1]
        
        To create this, you use the code (it is the same logic as in the A) part 
        of the real code below):
        
            #initial compteurSL
            compteurSL = [0,0,0]
            
            #nb of iterations per Loop (list_params_SL[:][3] in the program)
            nb_iter= [5,10,2]
            length = len(nb_iter)
            
            #index of the last loop (the most nested)
            indexLoopMax = length - 1 
            
            # we start for convenience with [0,0,-1]
            compteurSL[indexLoopMax] = -1 
            
            # boolean to get out the while loop (once all the SL iterations are done)
            endLoop = False
            
            while True:
                # We loop from the most nested Superloop
                for x in range(indexLoopMax, -1, -1):
                    #increase by 1 the compteur (one SL iteration)
                    compteurSL[x]+=1
                    
                    #if we perform all the iterations for the x SuperLoop
                    if compteurSL[x] >= nb_iter[x]:
                        if x == 0: #if we perform all the iterations for the outest nested loop
                            endLoop = True # all the SL iterations are done
                            break #Get out of the for loop
                            
                        else:
                            compteurSL[x] = 0 # the counting element is reset to 0
                            # We stay in the for loop to now modify the x-1 SuperLoop
                            
                    else:
                        break #Get out of the for loop
                        
                if endLoop:
                    break # Get out of the while loop
                    
                print(compteurSL)
            
        The real code below follow the same logic, but each time we change the value 
        of the compteurSL[x], we have to do the B) and C) steps and to emit the
        signals to update the progressBars.
        """
      
        #If there is a superloop
        if self.parent.SLPanelCreatedFlag == 1:
            # boolean to measure the time it takes to perform the oneSLIteration 
            # function
            self.between_loop_flag = False
            
            # parameters for the SuperLoop (from the parent window) 
            self.list_params_SL = self.parent.list_params_SL
            
            # A) part described above
            length = len(self.list_params_SL)
            #index of the last loop (the most nested)
            indexLoopMax = length-1 
            # boolean to get out the while loop (once all the SL iterations are done)
            self.endLoop = False
            
            # we start for convenience with compteurSL =  [0,0,...,0,-1]
            self.parent.SLPanel.compteurSL[indexLoopMax] = -1
            
            while True:
#                print("ThreadRunExperiment running !")                
                
                #user pressed STOP
                if self.parent.performMeasurement==False:
                    break #Get out of the while loop
                    
                # We loop from the most nested Superloop
                for x in range(indexLoopMax, -1, -1):
                    
                    #user pressed STOP
                    if self.parent.performMeasurement==False:
                        break #Get out of the for loop
                    
                    # increase by 1 the compteur (as in the A) structure above)
                    self.parent.SLPanel.compteurSL[x] += 1 
                    self.updateCompteurSLSignal.emit(x)
                    
                    #If we perform all the iterations for the x SuperLoop
                    current_step = self.parent.SLPanel.compteurSL[x]
                    number_steps = self.list_params_SL[x][3]
                    if current_step>=number_steps:
                        #if it was the outest nested superloop it is finished 
                        if x==0:
                            self.endLoop = True # all the SL iterations are done
                            break #Get out of the for loop
                        
                        #else keep on
                        else : 
                            #current compteur back to 0 (as in the A) structure above)
                            self.parent.SLPanel.compteurSL[x] = 0
                            self.resetCompteurSLSignal.emit(x)
                            # B) step
                            oneSLIteration(
                                x,
                                self.list_params_SL,
                                self.parent.SLPanel.compteurSL,
                                self.parent.timeInstructionDO,
                                self.parent.timeInstructionAO,
                                self.parent.paramInstru,
                                self.parent.paramDG,
                                self.parent.nbSteps
                                )
                            print('run', self.parent.timeInstructionAO)
                            
                            #Update values of tab Instruments
#                            print("self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x] =" ,self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]])
#                            print("self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x] type =" ,type(self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]]))    
#                            self.updateInstruTab(self.list_params_SL[x][0],self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]])
                            self.updateInstruTab_signal.emit(self.list_params_SL[x][0],self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]])
                            
                            #update the GUI
                            self.updateGUISignal.emit(x)
                            
                            #Configure DAO controls (if needed) C) step
                            self.rewrite_tasks(x)
                            
                            # We stay in the for loop to now modify the x-1 SuperLoop
                            
                    else: 
                        break #Get out of the for loop
                
#                print(x)
                
                if self.endLoop:
                    print("Usual end of the SL")
                    break #Get out of the while loop
                
                
                #user pressed STOP
                if self.parent.performMeasurement==False:
                    break #Get out of the while loop
                
                # B) step
                oneSLIteration(
                    x,
                    self.list_params_SL,
                    self.parent.SLPanel.compteurSL,
                    self.parent.timeInstructionDO,
                    self.parent.timeInstructionAO,
                    self.parent.paramInstru,
                    self.parent.paramDG,
                    self.parent.nbSteps
                    )
                
                self.updateGUISignal.emit(x)
                
                #Update values of tab Instruments
#                print("self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x] =" ,self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]])
#                print("self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x] type =" ,type(self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]]))    
#                self.updateInstruTab(self.list_params_SL[x][0],self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]])
                self.updateInstruTab_signal.emit(self.list_params_SL[x][0],self.list_params_SL[x][4][self.parent.SLPanel.compteurSL[x]])
                
                
                #Configure DAO controls (if needed) C) step
                self.rewrite_tasks(x)
                
                #We start the D) step
                
                             
                
                
                #Configure instruments step 2)
                try:
                    self.configInstru()
                except Exception as e:
                    '''
                    20250816阮乐：检验configInstru具体错误信息，检测读取失败的仪器
                    '''
                    print(f"Configure instruments failed: {str(e)}")
                    import traceback
                    print("Error Stack：")
                    print(traceback.format_exc())
                    pass
                #Configure delay generator step 1)
                try:
                    self.configDelayGenerator()
                except:
                    print("Configure DelayGenerator failed: We have to come back to check")
                    pass

                
                #LAUNCH step 3)
                self.runOneMeasurement()
                self.between_loop_start = time.time()
                self.between_loop_flag = True
                
            
            if self.parent.performMeasurement:
                self.completeCompteurSLSignal.emit()

        #If no superloop
        else:
            self.between_loop_flag = False
                  
            #Configure instruments step 2)
            self.configInstru()
            
            #Configure delay generator step 1)
            self.configDelayGenerator()          
            
            #LAUNCH 
            self.runOneMeasurement()
            
    def get_start_time(self,time):
        """
        Get the start time from the ExpComtrol window signal to
        measure the time needed to launch the thread
        """
        self.start_time = time
        self.start_time_flag = True
        
    def rewrite_tasks(self,x):        
        """
        Update the digital or analog card if needed
        The x index allows to know in which SuperLoop we currently are, and so
        what kind of parameter is modified in the SuperLoop (it is the key_parameter,
        which is list_params_SL[x][0])
        As a function of the parameter which is changed, we need to reconfigure the
        NI cards more deeply (see the function get_task_changes in the ExpControl program).
        As in the get_task_changes function, there are three cases:
        
        case1 : If we modify the duration of one step, we have to modify the timing 
                of the cards, and consequently write again the digital and analogical
                values.
                
        case2 : We modify a digital value, so we only have to reconfigure the digital NI-card
        case3 : We modify an analogical value, so we only have to reconfigure the analogical NI-card
        """
        key_parameter = self.parent.list_params_SL[x][0]
        
        #case1
        if key_parameter == "Duration Step":
            self.parent.complete_last_column()
            self.parent.configure_timing_tasks()
            self.parent.configure_digital_value()
            self.parent.configure_analog_value()
        #case2
        elif key_parameter == "State DO":
            self.parent.complete_last_column()
            self.parent.configure_digital_value()
        #case3
        elif key_parameter == "Value AO":
            self.parent.complete_last_column()
            self.parent.configure_analog_value()
            
    

        
    
    def configInstru(self):
        """
        We set all the controlled instruments to the right frequency.
        All the controlled instruments are represented in the list parent.paramInstru,
        each element of the list being a list characterizing the instrument (nbInstru lists).
        The first element of this inner list is a key_parameter specific to the instrument,
        the second is the frequency we want the instrument to be set.
        Here, for each sublist, we read the key_parameter (which is parent.paramInstru[j][0])
        and call for the specific function related to the instrument. We inform the specific 
        function the index of the instrument (j here), so the function knows the frequency 
        to set the instrument (parent.paramInstru[j][1])
        
        """
        self.nbInstru = len(self.parent.paramInstru)
        print("self.nbInstru = ", self.nbInstru)
        # for each sublist of parent.paramInstru
        for j in range(self.nbInstru):
            if self.parent.paramInstru[j][0]== "Blue Frequency": #we read the key parameter
                self.configBlueEOM(j)                            #we call the specific function
            if self.parent.paramInstru[j][0]== "Red Frequency": #we read the key parameter
                self.configRedEOM(j)                            #we call the specific function
            elif self.parent.paramInstru[j][0]== "MW Generator 1": #we read the key parameter
                self.configMWGenerator_1(j)                        #we call the specific function
#                
#            elif self.parent.paramInstru[j][0]== "MW Generator 2": #we read the key parameter
#                self.configMWGenerator_2(j)                        #we call the specific function
                
            elif self.parent.paramInstru[j][0]== "AWG Generator":#we read the key parameter
                self.configAWGGenerator(j)                       #we call the specific function
                
            elif self.parent.paramInstru[j][0]== "MW Carrier": #we read the key parameter
                self.configMWCarrier(j) 
                       #we call the specific function
            elif self.parent.paramInstru[j][0]== "Raman frequency": #we read the key parameter
                self.configRamanEOM(j)
                
            elif self.parent.paramInstru[j][0]== "Raman modulation": #we read the key parameter
                self.configRamanEOMmodulation(j)
                
#            elif self.parent.paramInstru[j][0]== "AWG Raman mod": #we read the key parameter
#                self.configAWG_Raman(j) 
                
            elif self.parent.paramInstru[j][0]== "Vx": #we read the key parameter
                self.config_AWG_Vx(j)
            
            elif self.parent.paramInstru[j][0]== "Vy": #we read the key parameter
                self.config_AWG_Vy(j)
                
            elif self.parent.paramInstru[j][0]== "Vz": #we read the key parameter
                self.config_AWG_Vz(j)
                
            elif self.parent.paramInstru[j][0]== "Raman amplitude": #we read the key parameter
                self.configRamanamp(j)
                
            elif self.parent.paramInstru[j][0]== "840 trap AOM(amp)": #we read the key parameter
                self.configtrapamp2(j)
            elif self.parent.paramInstru[j][0]== "coolmot AOM(amp)": #we read the key parameter
                self.configcoolmotamp1(j)
            elif self.parent.paramInstru[j][0]== "coolpush AOM(amp)": #we read the key parameter
                self.configcoolpushamp2(j)
      
                
    def configBlueEOM(self,indexInstru):
        """
        Set the EOM to the right frequency, which is paramInstru[indexInstru][1]
        """
        # connect to the specific GPIB port to write on the Blue EOM
        self.blue = self.rm.open_resource("GPIB::1", read_termination='\n')
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        despacito = False
        for element in self.parent.despacito_list:
            if element[0] == "Blue Frequency":
                despacito = element[1]
                
        #read the current value in the generator
        freq_current = float(self.blue.query(":FREQ:CW?"))/1e6
        freq_step = 1
        freq_diff = float(self.freq) - freq_current
        if freq_diff == 0.0:
            freq_diff = 1
        if despacito:
            for freq_intermediate in np.arange (freq_current + freq_step*np.sign(freq_diff), float(self.freq) , freq_step*np.sign(freq_diff)):
                
                self.blue.write('FREQ ' + str(freq_intermediate) + ' MHz')
#                print(str(freq_intermediate))
        # set the right frequency
        self.blue.write('FREQ '+self.freq+' MHz') 
        # close the connection
        self.blue.close()
        
   
        
    def configRedEOM(self,indexInstru):
        """
        Set the EOM to the right frequency, which is paramInstru[indexInstru][1]
        """
        # connect to the specific GPIB port to write on the Blue EOM
        self.red = self.rm.open_resource("GPIB::7", read_termination='\n')
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        despacito = False
        for element in self.parent.despacito_list:
            if element[0] == "Red Frequency":
                despacito = element[1]
                
        #read the current value in the generator
        freq_current = float(self.red.query(":FREQ:CW?"))/1e6
        freq_step = 1
        freq_diff = float(self.freq) - freq_current
        if freq_diff == 0.0:
            freq_diff = 1
        if despacito:
            for freq_intermediate in np.arange (freq_current + freq_step*np.sign(freq_diff), float(self.freq) , freq_step*np.sign(freq_diff)):
                
                self.red.write('FREQ ' + str(freq_intermediate) + ' MHz')
#                print(str(freq_intermediate))
#                time.sleep(0.5)
#                      
        # set the right frequency
        self.red.write('FREQ '+self.freq+' MHz') 

        # close the connection
        self.red.close()

    def configRamanEOM(self,indexInstru):
        """
        Set the EOM to the right frequency, which is paramInstru[indexInstru][1]
        20250816何千蛟: 连接拉曼射频，单独实现功能
        """
        # 仪器配置
        IP = "192.168.1.16"
        PORT = 5025
        
        # 建立连接
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((IP, PORT))
            print(f"已连接到拉曼射频{IP}:{PORT}")
        except Exception as e:
            print(f"拉曼射频连接失败: {e}")
            return
        # 设置为输入的MHz
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        set_cmd = f':SOUR:FREQ {self.freq} MHz'.encode()
        sock.sendall(set_cmd + b'\n')  # 附加换行符作为命令结束符
        # 验证设置结果
        sock.sendall(b':SOUR:FREQ?\n')
        time.sleep(0.5)
        new_freq = float(sock.recv(1024).decode().strip())
        print(f"设置后拉曼射频频率: {new_freq/1e6:.6f} MHz")
        # 关闭连接
        sock.close()
        print("连接已关闭")
        
        #connect to the specific GPIB port to write on the Blue EOM
        print("RamanEOM-trigger")
#         self.raman = self.rm.open_resource("GPIB::24", read_termination='\n')
#         self.freq = str(self.parent.paramInstru[indexInstru][1])
#         despacito = False
#         for element in self.parent.despacito_list:
#             if element[0] == "Raman Frequency":
#                 despacito = element[1]
                
#         #read the current value in the generator
#         freq_current = float(self.raman.query(":FREQ:CW?"))/1e6 
# #        print('freq_curruent = ',freq_current)
#         freq_step = 1
#         freq_diff = float(self.freq) - freq_current
#         if freq_diff == 0.0:
#             freq_diff = 1
#         if despacito:
#             for freq_intermediate in np.arange (freq_current + freq_step*np.sign(freq_diff), float(self.freq) , freq_step*np.sign(freq_diff)):
                
#                 self.raman.write('FREQ ' + str(freq_intermediate) + ' MHz')
# #                print(str(freq_intermediate))
#                 time.sleep(0.5)
                      
#         # set the right frequency
#         self.raman.write('FREQ '+self.freq+' MHz') 
# #        print('self.freq = ',self.freq)
#         # close the connection
#         self.raman.close()
            
    def configRamanamp(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250826何千蛟: 连接拉曼射频，调节振幅（RF输出电平）
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.16"
        PORT = 5025
        
        # 建立连接（完全复用原函数连接逻辑，符合文档1.1.2 Sockets连接规范）
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((IP, PORT))
            print(f"已连接到拉曼射频{IP}:{PORT}")
        except Exception as e:
            print(f"拉曼射频连接失败: {e}")
            return
        # 设置为输入的dBm（文档3.5.2规定振幅单位默认dBm，支持显式指定）
        self.amp = str(self.parent.paramInstru[indexInstru][1])  # 假设振幅参数存在paramInstru[indexInstru][2]
        set_cmd = f':SOUR:POW {self.amp} DBM'.encode()  # 文档3.5.2 [:SOURce]:POWer命令，缩写符合2.4规则
        sock.sendall(set_cmd + b'\n')  # 附加换行符作为命令结束符（同原函数，符合文档命令格式）
        # 验证设置结果（文档3.5.2 [:SOURce]:POWer?查询命令）
        sock.sendall(b':SOUR:POW?\n')
        time.sleep(0.5)  # 同原函数延迟，确保仪器响应完全
        new_amp = float(sock.recv(1024).decode().strip())
        print(f"设置后拉曼射频振幅: {new_amp:.2f} DBM")  # 文档返回值单位为dBm，无需转换
        # 关闭连接（与原函数一致，符合文档Sockets资源释放建议）
        sock.close()
        print("连接已关闭")
        
        #connect to the specific GPIB port to write on the Blue EOM
        print("RamanEOM-trigger")   
    
    def configtrapamp2(self, indexInstru):
        """
        Set the EOM to the right amplitude (RF output level), which is paramInstru[indexInstru][1]
        20250826何千蛟: 连接trap射频，调节振幅
        """
        # 仪器配置（与原函数一致，符合文档Sockets Standard mode：端口5025）
        IP = "192.168.1.18"
        PORT = 5025
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((IP, PORT))
            print(f"已连接到trap射频{IP}:{PORT}")
        except Exception as e:
            print(f"trap射频连接失败: {e}")
            return
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"    # 示例：设置为3Vpp（支持Vpp/Vrms/dBm）
        
        sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        # set_freq_cmd = "C2:BSWV FRQ,2000Hz"  # 示例：设置为2000Hz（支持Hz/kHz/MHz）
        # sock.sendall((set_freq_cmd + "\n").encode("utf-8"))
        # time.sleep(0.01)
        # print(f"📤 已发送频率设置命令：{set_freq_cmd}")
        sock.close()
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
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((IP, PORT))
            print(f"已连接到cool射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        set_load_cmd = "C1:OUTPut LOAD,50\n"
        sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        # 4. 调整C1通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C1:BSWV AMP,{amp}Vpp"
        sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤 已发送幅度设置命令：{set_amp_cmd}")
        sock.close()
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
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.connect((IP, PORT))
            print(f"已连接到cool射频{IP}:{PORT}")
        except Exception as e:
            print(f"cool射频连接失败: {e}")
            return
        
        set_load_cmd = "C2:OUTPut LOAD,50\n"
        sock.sendall(set_load_cmd.encode('utf-8'))
        print(f"已发送负载设置命令：{set_load_cmd.strip()}")
        
        # 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
        amp = str(self.parent.paramInstru[indexInstru][1]/1000)
        set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"
        sock.sendall((set_amp_cmd + "\n").encode())
        time.sleep(0.01)
        print(f"📤coolpush 已发送幅度设置命令：{set_amp_cmd}")
        sock.close()
        print("连接已关闭")
        
    def configRamanEOMmodulation(self,indexInstru):
        """
        Set the EOM to the right frequency, which is paramInstru[indexInstru][1]
        """
        # connect to the specific GPIB port to write on the Blue EOM
        self.raman = self.rm.open_resource("GPIB::24", read_termination='\n')
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        despacito = False
        for element in self.parent.despacito_list:
            if element[0] == "Raman modulation":
                despacito = element[1]
   
        #read the current value in the generator
#        freq_current = float(self.raman.query(":FM:CW?"))/1e6
#        print('freq_curruent = ',freq_current)
#        freq_step = 1
#        freq_diff = float(self.freq) - freq_current
#        if despacito:
#            for freq_intermediate in np.arange (freq_current + freq_step*np.sign(freq_diff), float(self.freq) , freq_step*np.sign(freq_diff)):
#                
##                self.raman.write('FREQ ' + str(freq_intermediate) + ' MHz')
#                self.raman.write('FM ' + str(freq_intermediate) + ' MHz')
#                print(str(freq_intermediate))
#                time.sleep(0.5)
                      
        # set the right frequency
        self.raman.write('FM '+self.freq+' MHz') 
#        print('self.freq = ',self.freq)
        # close the connection
        self.raman.close()
        print("RamanEOMmodulation-trigger")
        
        
    def configMWGenerator_1(self,indexInstru):
        """
        Set the MW generator to the right frequency, which is paramInstru[indexInstru][1]
        """
        # connect to the specific GPIB port to write on the MW generator
        try:
            self.mw_gen = self.rm.open_resource("GPIB::23", read_termination='\n')
            self.freq = str(self.parent.paramInstru[indexInstru][1])
            # set the right frequency
            self.mw_gen.write('FREQ '+self.freq+'e6') 
            # close the connection
            self.mw_gen.close()
        except:
            print("Error: unable to connect to MW Generator 1.")
        
        
    def configMWGenerator_2(self,indexInstru):
        """
        Set the MW generator to the right frequency, which is paramInstru[indexInstru][1]
        """
        # connect to the specific GPIB port to write on the MW generator
        self.mw_gen = self.rm.open_resource("GPIB::24", read_termination='\n')
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        # set the right frequency
        self.mw_gen.write('FREQ '+self.freq+'e6') 
        # close the connection       
        self.mw_gen.close()
        
#    def configAWG_Raman(self,indexInstru):
#         """
#         Set the MW generator to the right frequency, which is paramInstru[indexInstru][1]
#         """
#         # connect to the specific GPIB port to write on the MW generator
#    
##         self.awg = self.rm.open_resource('USB0::0x0957::0x5407::MY53700323::0::INSTR', read_termination='\n')
##         self.awg = self.rm.open_resource('USB0::0x2391::0x21511::MY53700323::0::INSTR', read_termination='\n')
#         self.awg = self.rm.open_resource('TCPIP0::192.168.1.110::INSTR', read_termination='\n')
#
#         self.mod = str(self.parent.paramInstru[indexInstru][1])
#         self.freq = '40'        # set the right frequency
#         self.awg.write('FUNC SIN')
#         self.awg.write('VOLT +1.04')
#         self.awg.write('VOLT:OFFS 0.0')
#         self.awg.write('FSK:SOUR EXT')
#         self.awg.write('FSK:FREQ '+self.mod+'e6')
#         self.awg.write('FREQ '+self.freq+'e6')
#         self.awg.write('FSK:STAT 1')
#         self.awg.write('OUTP 1')
#    
#         # close the connection       
#         self.awg.close()
        

    def config_AWG_Vy(self,indexInstru):
        """
        Set the AWG voltage for the electric fiel at the right value, which is paramInstru[indexInstru][1]
        """
         
        self.awg = self.rm.open_resource('USB0::0x0957::0x2C07::MY52810696::0::INSTR', read_termination='\n')
        Vy = str(self.parent.paramInstru[indexInstru][1])
        self.awg.write('SOUR1:FUNC DC')
        self.awg.write('SOUR1:VOLTage:OFFSet ' + Vy + ' mV')

        self.awg.close()
         
    def config_AWG_Vz(self,indexInstru):
        """
        Set the AWG voltage for the electric fiel at the right value, which is paramInstru[indexInstru][1]
        """
         
        self.awg = self.rm.open_resource('USB0::0x0957::0x2C07::MY52810696::0::INSTR', read_termination='\n')
        Vz = str(self.parent.paramInstru[indexInstru][1])
        self.awg.write('SOUR2:FUNC DC')
        self.awg.write('SOUR2:VOLTage:OFFSet ' + Vz + ' mV')
         
        self.awg.close()
         
         
    def config_AWG_Vx(self,indexInstru):
        """
        Set the AWG voltage for the electric fiel at the right value, which is paramInstru[indexInstru][1]
        """
         
        self.awg = self.rm.open_resource('GPIB0::10::INSTR', read_termination='\n')
        Vx = str(self.parent.paramInstru[indexInstru][1])
        self.awg.write('SOUR1:FUNC DC')
        self.awg.write('SOUR1:VOLTage:OFFSet ' + Vx + ' mV')
         
        self.awg.close()
         
         
         
         
         
         
         
    
        
    def configMWCarrier(self,indexInstru):
        """
        Set the MW generator to the right frequency, which is paramInstru[indexInstru][1]
        """
        # connect to the specific GPIB port to write on the MW generator
        self.mw_carr = self.rm.open_resource("GPIB::19", read_termination='\n')
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        # set the right frequency
        self.mw_carr.write('FREQ '+self.freq+' MHz') 
        # close the connection       
        self.mw_carr.close()
        
    def configDelayGenerator(self):
        """
        Here we configure the two delay generators. Each delay generator has 
        8 channels, two consecutive channels defining the beginning and the end
        of one pulse (so one delay generator gives 4 pulses).
        
        In this function, we:
        1) get the parameters for the pulses (parent.paramDG)
        2) compute from paramDG the delays from the absolute reference T0 of
           all the channels. We create listeDelay, computed in the 
           get_delay_table function
        3) Write for each channel the delay
        
        To write the delay in the delay generator, we write the line:
        'dlay channel,0,1000e-9'
        channel is a string, '2' correspond to the first channel 'A',
        '3' to 'B', ... , '9' to 'H'
        '0' means the reference for the delay is T0
        '1000' is the delay in nanoseconds
        """
        print('configuring delay generator')
        
        # 1) get the parameters for the pulses
        listeDG = self.parent.paramDG      
        
        # 2) transform listeDG into listeDelay
        add_offset = self.parent.delayGeneratorWindow.add_offset_check_ischecked
        listeDelay = get_delay_table(listeDG, add_offset)
        
        # 3) Write for each channel the delay
        
        #1st delay generator
        # connect to the specific GPIB port to write on the delay generator
        self.DG1 = self.rm.open_resource("GPIB::2", read_termination='\n')
        self.DG1.write('tsrc 1')
        # we write the delays for the 8 channels 
        for i in range(8):
            # i+2 is the index for the channel (see writing convention in the comments)
            # for DG1, the delays are in listDelay[0:8], so for channel i is listeDelay[i]
            self.DG1.write('dlay '+str(i+2)+',0,'+str(listeDelay[i])+'e-9')
            
        # close the connection    
        self.DG1.close()
        
        #2nd delay generator
        # connect to the specific GPIB port to write on the delay generator
        self.DG2 = self.rm.open_resource("GPIB::5", read_termination='\n')
        self.DG2.write('tsrc 1')
        # we write the delays for the 8 channels
        for i in range(8):
            # i+2 is the index for the channel (see writing convention in the comments) 
            # for DG2, the delays are in listDelay[8:16], so for channel i is listeDelay[8+i]           
            self.DG2.write('dlay '+str(i+2)+',0,'+str(listeDelay[8+i])+'e-9')
        print("DelayGenerator-trigger")    
        # close the connection    
        self.DG2.close()
        
        
    def configAWGGenerator(self,indexInstru):
        """
        Set the AWG generator to the right frequency (sinusoidal mode),
        which is paramInstru[indexInstru][1]
        """
        # connect to the specific USB port to write on the AWG generator
        self.awg_gen = self.rm.open_resource("USB0::0x0957::0x5407::MY53700323::0::INSTR", read_termination='\n')
        self.freq = str(self.parent.paramInstru[indexInstru][1])
        # set the right frequency
        self.awg_gen.write(':SOURce:FREQ '+self.freq+'e6') 
        # close the connection       
        self.awg_gen.close()
    
    def runOneMeasurement(self):
        """
        This function allows to perform the inner loop. We do the same sequence a 
        controlIterations.nbIterations times. To count the iterations we use
        the counting element controlIterations.compteurIterations.
        
        To execute the sequence we wrote, we have to start the tasks, wait for the 
        tasks to be done and then stop the tasks. These functions are some Task
        module attributes (see PyDAQmx documentation)
        
        The runOneMeasurement function works as follow:
        1) reset the compteurIterations to 0
        2) Enter the first while loop, consisting in repeating the sequence a nbIterations time.
           We repeat:
           a) Start the tasks (start for each of the three tasks)
           b) Measure executing time (if we are at the beginning of the thread 
           or during SuperLoop iterations). We use some booleans to know when to measure
           c) Wait for the tasks to be done
           d) Stop the tasks
           e) Increase by one the value of compteurIterations
           
        As we do in the run function of the runExperiment thread, we read the boolean
        performMeasurement in different steps of the function. If it is false, we 
        break the ongoing loop to come to the end of the function.
        """
        
        print("Step # ", self.parent.SLPanel.compteurSL[0])
        
        # 1) reset the compteurIterations to 0
        self.parent.controlIterations.compteurIterations=0
        self.resetCompteurIterationsSignal.emit()
        

        # 2) Enter the first while loop
        while self.parent.controlIterations.compteurIterations<self.parent.controlIterations.nbIterations:
            
            # a) Start the tasks
            self.parent.taskDO1.StartTask()
            self.parent.taskDO2.StartTask()
            self.parent.taskAO.StartTask()
#            print("self.parent.taskDO1 = ", self.parent.taskDO1)
            
            # b) Measure executing time
            if self.start_time_flag:
                self.start_time_end = time.time()
                print("Start time: "+str(np.round((self.start_time_end - self.start_time)*1000,1))+" ms")
                self.start_time_flag = False
                
            if self.between_loop_flag:
                self.between_loop_end = time.time()
                print("Between Loops time: "+str(np.round((self.between_loop_end - self.between_loop_start)*1000,1))+" ms")
                self.between_loop_flag = False
            
            
            # for feedback of addressing intensity
            # if self.parent.bool_feedback_amplitude_addressing_PhotoDiode:
            #     print('To implement with no AWG control')
#                self.parent.awgWindow_addressing.AWG_window_1.is_ready = False
#                self.updateAmplitudeAddressingAWG_signal.emit()
                
            # for feedback of singleaddressing intensity
            if self.parent.bool_feedback_amplitude_singleaddressing_PhotoDiode:
                print('To implement with no AWG control')
#                self.parent.awgWindow_singleAddressing.AWG_window_1.is_ready = False  
#                self.updateAmplitudesingleAddressingAWG_signal.emit()   
                
            #Wait for all devices to be ready (updated)
            while not self.parent.are_alldevices_ready():
                self.parent.parent.processEvents()
#            print("\t\tAll devices READY")
            
            print("\tIteration # ", self.parent.controlIterations.compteurIterations, " / ", self.parent.controlIterations.nbIterations)
            print("\tof step # ", self.parent.SLPanel.compteurSL[0])
            
            # sends a trigger message to Detektor via the synchronization Arduino,
            # to inform Detektor that theCondetrol is ready to start a new iteration
            msg = 'r'
            self.parent.synchroArduino.write(bytearray(msg,'ascii')) #send message to Arduino
            # print("Error: File D:\Controller\ThreadRunExperiment11_Cheng.py:1079 in runOneMeasurement self.parent.synchroArduino.write(bytearray(msg,'ascii')) #send message to Arduino")
            # msg = 'ready'
            # self.parent.externalcomDetektor.send_message(msg)

            print("\t\tReady to start")
            
            # update GUI
            self.is_ready_signal.emit(True)

            # c) Wait for the tasks to be done    
            # We evaluate if the task is done thanks to the IsTaskDone function.
            # We need for that a special boolean (a doneFlag, PyDAQmx.bool32() type),
            # that we will give to the function IsTaskDone using byref()
            # (see byref documentation). We do it this way because we need 
            # a C-pointer like variable, and the byref function is a way to create it.
            # We evaluate the doneFlag in the while loop, and can get out of it if
            # the tasks are done
            # i is the number of times we evaluate if the tasks are done, so it 
            # gives the waiting time for the tasks to be done. We don't want to
            # wait too long, the timeout is 100s (i<2000)
            time_begin = time.time()
            while self.parent.performMeasurement:
                
                # create the special type of boolean
                doneFlag1 = PyDAQmx.bool32()
                doneFlag2 = PyDAQmx.bool32()
                doneFlag3 = PyDAQmx.bool32()
                
                # evaluate if the tasks are done
                self.parent.taskDO1.IsTaskDone(PyDAQmx.byref(doneFlag1))
                self.parent.taskDO2.IsTaskDone(PyDAQmx.byref(doneFlag2))
                self.parent.taskAO.IsTaskDone(PyDAQmx.byref(doneFlag3))

                # get out of the while loop if the three tasks are done
                if doneFlag1 and doneFlag2 and doneFlag3:
                # if doneFlag1:   #TO COME BACK
                    break
                # Wait 50 ms before evaluating again if the tasks are done
                
                     
            time_now = time.time()-time_begin
            print("\t\tDuration of iteration = " + str(np.round(time_now*1000,1)) + " ms")
            print("")


            #d) Stop the tasks
            self.parent.taskDO1.StopTask()
            self.parent.taskDO2.StopTask()
            self.parent.taskAO.StopTask()
            
            
            if self.parent.performMeasurement == False:
                break

            # e) Increase by one the value of compteurIterations
            if doneFlag1 and doneFlag2 and doneFlag3:
            # if doneFlag1:   #TO COME BACK
                
                self.parent.controlIterations.compteurIterations +=1
                self.updateCompteurIterationsSignal.emit()
            
        # update GUI
        self.is_ready_signal.emit(False)

        print("Step # ", self.parent.SLPanel.compteurSL[0], " finished")
        print("")

        # check if Detektor is asking for a calibration
        filename_infoexchange = DIR_INFO_EXCHANGE + '/TalkToCondeTrol.dat'
        with open(filename_infoexchange,'r') as self.f:
            for line in self.f :
                line = line.strip().split('\t')
                value = line[0]
                
                if int(value) == 1: #Detektor is asking to start loading a calibration sequence
                    print("<<<<<<<<<<<<<<<<<<<<<< TERMINATE THREAD TO LAUNCH CALIBRATION >>>>>>>>>>>>>>>>>>>>>>>>>>>")
                    
                    exp_current_step = line[1]                        
                    self.calibration_start_signal_running.emit(exp_current_step)
                    generalFunc.save(filename_infoexchange,[[0]], header = None)
                    
                    self.parent.performMeasurement = False # to terminate the ThreadRunExperiment
                    
