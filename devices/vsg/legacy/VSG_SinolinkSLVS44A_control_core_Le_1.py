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
    


    def create_VSG_waveform(self,args):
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
#        print(len(time_list))
#todo
        # I = np.asarray([float(self.module.I_values(t,args))  for t in time_list])
        # print(I)
        # Q = np.asarray([float(self.module.Q_values(t,args))  for t in time_list])
        # print(Q)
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
        file_name = 'D:/Controller/test_Cheng.wv' # should be the same file as defined in function send_VSG_waveform()
        named_tuple = time.localtime() # get struct time 
        time_string = time.strftime("%Y-%m-%d;%H:%M:%S", named_tuple) #generate time stamp 

#         fobj_1 = open(file_name, 'w') #Write header info to file 
#         fobj_1.write('{TYPE: SMU-WV,0}') 
#         fobj_1.write('{DATE:' + time_string + '}') 
#         fobj_1.write('{CLOCK:' + str(clock) + '}') 
#         # RMS, Peak 
#         fobj_1.write('{LEVEL OFFS:0.0,0.0}') 
#         fobj_1.write('{SAMPLES:' + str(len(I)) + '}') 
# #        print(len(I))
#         fobj_1.write('{WAVEFORM-'+ str((len(I) * 4) + 1) + ':#') 
#         fobj_1.close() 
        with open(file_name, 'w', encoding='utf-8') as fobj_1:
            fobj_1.write('{TYPE: SMU-WV,0}') 
            fobj_1.write('{DATE:' + time_string + '}') 
            fobj_1.write('{CLOCK:' + str(int(clock)) + '}') 
            # RMS, Peak 
            fobj_1.write('{LEVEL OFFS:0.0,0.0}') 
            fobj_1.write('{SAMPLES:' + str(nSamples) + '}') 
    #        print(len(I))
            fobj_1.write('{WAVEFORM-'+ str(nSamples * 4 + 1) + ':#') 


        # fobj_2 = open(file_name, 'ab') #open created *.wv file to append I and Q bytes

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
#         fobj_2.close() 
#         if os.path.isfile(file_name): #check if file was generated 
#             print('File ' + file_name + ' successfully generated!')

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
        
#    def save_waveform_VSG(self,folder,I,Q,S,):
#        '''saves the current waveform'''
#        folder = self.parentGui.experimentDirectory
#        save_dict(os.path.join(folder,'parameters.dat'), self.args)
#        np.save(os.path.join(folder,'table_AWG.npy'), self.table_AWG)
#        np.save(os.path.join(folder,'P_normed.npy'), self.P_normed)
#        np.save(os.path.join(folder,'P_normed_eff.npy'), self.P_normed_eff)
#        np.save(os.path.join(folder,'freq.npy'),self.freq)
##        np.save(os.path.join(folder,'freq_corrected.npy'),self.freq_corrected)
#        np.save(os.path.join(folder,'time_list.npy'), self.time_list)
        

    

    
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
       
        rm = visa.ResourceManager()
        # awg = rm.get_instrument(self.awg_name)# awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
        awg = rm.open_resource(self.awg_name)
        
        self.steady_state_amp = float(self.steady_state_amp_LE.text())
        self.steady_state_freq = float(self.steady_state_frequency_LE.text())

        awg.timeout = 5000
        awg.write('SOURce:BB:ARBitrary:STATe OFF')        
        awg.write('SOURce:IQ:STATe 0')                                   # switches off Arbitrary IR modulation (if not done)
        awg.write("SOURce1:FREQuency:CW "+str(self.steady_state_freq*1.0e6))                # update the frequency of the carrier MW to the wanted value (in Hz)
        awg.write('SOURce1:POWer:LEVel:IMMediate:AMPlitude '+str(self.steady_state_amp))    # update the amplitude of the carrier MW to the wanted value (in dBm)
        awg.write('SOURce1:BB:POFFset,0')                                                    # update the phase of the carrier MW to 0
        awg.write('OUTPut1 on')                                                             # switches on output (if not done)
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
    
    def send_VSG_waveform(self,args):
        """send the waveform in the file 'file_waveform' to the AWG """
        '''using the wanted amplitude, offset and frequency'''
        
        print(1)
        TryAgain = True
        ins_SinolinkSLVS44A = None
        sock = None
        while TryAgain:
            try:
                # print('trying to send 897')
                # rm = visa.ResourceManager()
                # print('connection')
                # awg = rm.get_instrument(self.awg_name)#for PyVISA < 1.5      # awg is an USBInstrument object that is used to talk to the AWG
                # ins_SinolinkSLVS44A = rm.open_resource(self.awg_name)
                # ins_SinolinkSLVS44A.write('SYSTem:COMMunicate:NETWork:IPADdress "10.117.53.222"')
                # ftp = ftplib.FTP("10.117.53.222", timeout = 1600)  # in t-J evolution, 80s timeout can only support 1700ns evolution, then we change the timeout to 800s
                # ftp.login("instrument", "instrument")
                print('trying to connect VSG via TCP/IP')
                VSGIPAddress = '192.168.1.27'  # VSG IP
                port = 5025  # VSG的SCPI监听端口（通用5025/5555）
                file_name = 'test_Cheng.wv'  # 要传输的.wv文件名 
                file_name = 'D:/Controller/test_Cheng.wv'
                fullPath = file_name
                # currentPath = os.getcwd()
                # fullPath = os.path.join(currentPath, file_name)
                with open(fullPath, 'rb') as f:
                    rawData = f.read()
                fileSize = len(rawData)
                strLen = len(str(fileSize))
                
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.connect((VSGIPAddress, port))
                sock.settimeout(10)
                print('TCP/IP connected to VSG')        
                sock.sendall(b'*IDN?\n')
                response = sock.recv(1024).decode().strip()
                print(f'VSG IDN response: {response}')
                
                rm = visa.ResourceManager()
                ins_SinolinkSLVS44A = rm.open_resource(self.awg_name)
                
                channelNumStr = '1'
                # cmd = f':SOURce{channelNumStr}:ARBitrary:STATe 0\n'
                # sock.sendall(cmd.encode())
                # time.sleep(1)
                
                # cmd = f':SOURce{channelNumStr}:ARBitrary:STATe 0\n'
                # sock.sendall(cmd.encode())
                # time.sleep(1)
                

                
                cmds = [
                    f':SOURce{channelNumStr}:ARBitrary:STATe 0'
                    f':SOURce{channelNumStr}:IQ:STATe 0'
                ]

                # 用VISA批量发送指令（统一方式）
                ins_SinolinkSLVS44A.write('*CLS')  # 清空设备错误队列
                time.sleep(0.1)
                for cmd in cmds:
                    ins_SinolinkSLVS44A.write(cmd)
                    time.sleep(0.1)  # 可选：加小延迟，避免指令发送过快
                    
                # print('login')
                # ftp.cwd("/user/CHADOQ/")
                # os.chdir(r"\\windows\folder\which\has\file")
                # file_name = 'test_Cheng.wv' # should be the same file as defined in function create_VSG_waveform()
        #        myfile = open(file_name, 'rb')
                print('trying to upload')
        #        ftp.voidcmd('TYPE I')
        #        rest_pos = ftp.size(file_name)
        #        print(rest_pos)
        #        myfile.seek(rest_pos,0)
                
        #        try:
                    # ftp.storlines('STOR ' + file_name, myfile)
        #        ftpResponseMessage = ftp.storbinary('STOR ' + file_name, myfile)
        
                # vsg_file_path = '/var/user/CHADOQ/test_Cheng.wv'
                vsg_file_path = 'D:/Controller/test_Cheng.wv'
                vsg_file_path_1 = 'D:/Controller/test_Cheng.bin'
                command = f':MMEMory{channelNumStr}:DATA "{vsg_file_path}", #{strLen}{fileSize}'
                sock.sendall(command.encode())  # 发送指令（无换行）
                sock.sendall(rawData)  # 发送二进制数据
                time.sleep(0.5)  # 等待传输完成
                print(f'File {file_name} uploaded to VSG via TCP/IP successfully!')
                TryAgain = False
                
                # with open(file_name, 'rb') as myfile:
                #     ftpResponseMessage = ftp.storbinary('STOR ' + file_name, myfile)
                #     print(ftpResponseMessage + " Upload *.wv to SMM100A VSG successfully.")
                # myfile.close()
                # TryAgain = False
            except Exception as e:
                print('Error when uploading: ' + str(e))
                TryAgain = False
#                if myfile:
#                    myfile.close()

        
        
        
#        ftpResponseMessage = ftp.storbinary('STOR ' + file_name, myfile, rest=rest_pos)    
        
        
            # time.sleep(5)
#        except:
#            print("Error: unable to upload *.wv to SMM100A VSG.")

        carrier_frequency = args['f0(MHz)'] # in the unit of MHz
        Actual_Ext_Delay = args['Actual_Ext_Delay(us)'] # in the unit of µs
        amplitude = args['amplitude(dBm)'] # in the unit of dBm
        carrier_phase = args['carrier_phase']
        clock = 3.2e9 # sampling rate in Hz
        dt = 1.0e9/clock # time step in ns
        
        
        # 统一用VISA发送所有配置指令
        Actual_Ext_Delay_sec = Actual_Ext_Delay * 1e-6  # sinolink指令替代 其单位为秒
        
        # channelNumStr = '1'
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
        list_path = 'D:/VectorSignalGenerator/test_111.inf_mswv'
        list_bin_path = 'D:/VectorSignalGenerator/test_111.bin'
        vsg_align_file_path = 'D:/Controller/test_Cheng123.wv'

        cmds = [
            # f':SOURce{channelNumStr}:BB:ARBitrary:WAVeform:SELect {vsg_file_path_1}',#疑似同名文件选择无法更新，因此先选择其他文件，再选择需要更新的.wv文件
            # f':SOURce{channelNumStr}:BB:ARBitrary:WAVeform:SELect {vsg_file_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:OFILe {list_bin_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:STATe 1',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:NEW {list_path}',
            
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend {vsg_file_path}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:SEGMent:APPend {vsg_align_file_path}',
            
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:FS 0, {int(clock)}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:FS 1, {int(clock)}',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:CONFigure:LEVel:MODEUNCH',
            f':SOURce{channelNumStr}:BB:ARBitrary:TRIGger:SMODe SAME',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:NEXT: 1',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:NEXT:SOURce NSEGM',
            f':SOURce{channelNumStr}:BB:ARBitrary:WSEGment:STATe 1',
            f':SOURce{channelNumStr}:FREQuency {carrier_frequency*10**6}Hz',
            f':SOURce{channelNumStr}:POWer:LEVel:IMMediate:AMPlitude {amplitude}',
            f':SOURce{channelNumStr}:BB:POFFset {carrier_phase}',
            # f':SOURce{channelNumStr}:TRIGger:SEQuence Single',
            # f':SOURce{channelNumStr}:TRIGger:SOURce External',
            # f':SOURce{channelNumStr}:TRIGger:TRIGger:TDELay {Actual_Ext_Delay}us',
            # f':SOURce{channelNumStr}:BB:ARBitrary:STATe 1',
            # f':SOURce{channelNumStr}:IQ:STATe 1'
            f':OUTPut{channelNumStr}:OUTPut:STATe 1'
        ]

        # 用VISA批量发送指令（统一方式）
        ins_SinolinkSLVS44A.write('*CLS')  # 清空设备错误队列
        time.sleep(0.1)
        for cmd in cmds:
            ins_SinolinkSLVS44A.write(cmd)
            time.sleep(0.1)  # 可选：加小延迟，避免指令发送过快
    
    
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