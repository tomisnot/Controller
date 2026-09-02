# -*- coding: utf-8 -*-
import socket
import json
import os
import numpy as np  # 必须导入，用于处理波形数据
from VSG_SinolinkSLVS44A_control_MW_v4_Le import OneAWG

# ===================== 你的固定配置（完全不变）=====================
USUAL_DIR = os.getcwd()
DIR_WAVEFORM = USUAL_DIR+'//waveforms//waveform_dir'
DIR_PARAMS = USUAL_DIR+'//params//params_dir'
DUMMY_FILE = USUAL_DIR + '//params//Dummy//dummy.txt'
DUMMY_NEXT_FILE = USUAL_DIR + '//params//Dummy//dummy_next.txt'
FILE_NAME_WV = 'D:/Controller/test_Cheng.wv'
FILE_NAME_WV_NEXT = 'D:/Controller/test_Cheng_next.wv'

# ===================== TCP连接 =====================
s = socket.socket()
s.connect(("127.0.0.1", 9999))
print("connect successfully,waiting for order")

while True:
    # 接收主GUI发送的数据（包含 参数 + 计算value）
    data = s.recv(8192).decode()
    if not data:
        continue
    
    # 解析数据：拆分为 参数 和 计算值
    recv_data = json.loads(data)
    args_next = recv_data["args_next"]
    dummy_next_value = recv_data["dummy_next_value"]
    
    print("receive args_next,start computing")

    # 执行你的核心波形计算
    awg = OneAWG(None, "", "1")
    I_next, Q_next, S_next, ts_next = awg.change_waveform_withoutsend(args_next, FILE_NAME_WV_NEXT)

    # ===================== 关键：回传所有数据 + value =====================
    result = {
        "status": "done",
        "dummy_next_value": dummy_next_value,          # 回传value用于查验
        "I_next": I_next.tolist(),         # numpy数组转列表传输
        "Q_next": Q_next.tolist(),
        "S_next": S_next.tolist(),
        "ts_next": ts_next.tolist()
    }
    
    # 发送回主GUI
    s.send(json.dumps(result).encode())
    print(f"compute done sending value {dummy_next_value}\n")