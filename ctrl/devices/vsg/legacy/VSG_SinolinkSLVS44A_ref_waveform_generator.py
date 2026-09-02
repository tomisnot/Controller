# -*- coding: utf-8 -*-
"""
Created on Sat 15 October 2022

@authors: CHADOQ

Le20260617:
    这个代码是为了生成一个reference waveform，用于sinolink SLVS44A 的multisegment模式，生成文件名为multisegment_reference.wv
    这个文件作为参考IQ，使得IQ归一化到固定的值，然后我们可以调整pulse间的相对强度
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

FILE_NAME_WV = 'D:/Controller/multisegment_reference.wv'

CLOCK_HZ = 3.2e9
dt_ns = 1.0e9 / CLOCK_HZ
DAC_MAX = 32767
DAC_MIN = -32768

def waveform_I(t_us, args):
    if t_us<0.01:
        return 0 
    else:
        return 1.0
    return 1.0

def waveform_Q(t_us, args):
    return 0.0

# ===================== 生成标准.wv文件核心函数 =====================
def build_reference_wv(args, save_path):
    t_max_us = args['t_max(us)']
    carrier_mhz = args['f0(MHz)']
    t_list_us = np.arange(0, t_max_us + dt_ns*1e-3, dt_ns*1e-3)
    if t_list_us[-1] > t_max_us:
        t_list_us = t_list_us[:-1]
    n_sample = len(t_list_us)
    print(f"波形总时长 {t_max_us} us，采样点数 {n_sample}")

    I_arr = np.zeros(n_sample)
    Q_arr = np.zeros(n_sample)
    for idx, t in enumerate(t_list_us):
        I_arr[idx] = float(waveform_I(t, args))
        Q_arr[idx] = float(waveform_Q(t, args))

    ts_ns = np.arange(n_sample) * dt_ns
    phase = 2 * np.pi * carrier_mhz * 1e-3 * ts_ns
    S_arr = I_arr * np.cos(phase) - Q_arr * np.sin(phase)

    stamp = time.strftime("%Y-%m-%d;%H:%M:%S", time.localtime())
    header = [
        '{TYPE: SMU-WV,0}',
        '{DATE:' + stamp + '}',
        '{CLOCK:' + str(int(CLOCK_HZ)) + '}',
        '{LEVEL OFFS:0.0,0.0}',
        '{SAMPLES:' + str(n_sample) + '}',
        '{WAVEFORM-' + str(n_sample * 4 + 1) + ':#'
    ]
    with open(save_path, 'w', encoding='utf-8') as f:
        f.writelines(header)

    with open(save_path, 'ab') as f:
        for i in range(n_sample):
            val_i = math.floor(I_arr[i] * DAC_MAX + 0.5)
            val_i = max(DAC_MIN, min(DAC_MAX, val_i))
            f.write(val_i.to_bytes(2, byteorder='little', signed=True))
            val_q = math.floor(Q_arr[i] * DAC_MAX + 0.5)
            val_q = max(DAC_MIN, min(DAC_MAX, val_q))
            f.write(val_q.to_bytes(2, byteorder='little', signed=True))
        f.write(b'}')

    if os.path.exists(save_path):
        # print(f"✅ 文件生成成功：{save_path}")
        print(f"I范围 [{np.min(I_arr):.4f}, {np.max(I_arr):.4f}]")
    return I_arr, Q_arr, S_arr, t_list_us

if __name__ == "__main__":
    fixed_args = {
        "t_max(us)": 1.0,
        "f0(MHz)": 17070,
        "Actual_Ext_Delay(us)": 0.0,
        "amplitude(dBm)": -10.0,
        "carrier_phase": 0.0
    }
    I, Q, S, t_axis = build_reference_wv(fixed_args, FILE_NAME_WV)
    print("\n=== reference waveform generation complete ===")