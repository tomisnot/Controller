# -*- coding: utf-8 -*-
"""
Created on Thu Oct 30 21:57:08 2025

@author: AtomA
"""

import socket
import time


IP = "192.168.1.18"
PORT = 5025
try:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((IP, PORT))
    print(f"已连接到trap射频{IP}:{PORT}")
except Exception as e:
    print(f"cool射频连接失败: {e}")


# 4. 调整C2通道幅度（手册3.6节命令：<通道>:BSWV AMP,<值>）
fre = str(110000000)
set_amp_cmd = f"C2:BSWV FRQ,{fre}Hz"
sock.sendall((set_amp_cmd + "\n").encode())
time.sleep(0.01)
print(f"📤trap 已发送频率设置命令：{set_amp_cmd}")

set_load_cmd = "C2:MDWV STATE,ON\n"
sock.sendall(set_load_cmd.encode('utf-8'))
time.sleep(0.01)
print(f"已发送负载设置命令：{set_load_cmd.strip()}")

# Set the modulation type as DSBAM
set_am_dsb_cmd = "C2:MDWV DSBAM\n"  
sock.sendall(set_am_dsb_cmd.encode('utf-8'))
time.sleep(0.01)
print(f"set the Modulation Mode as DSBAM：{set_am_dsb_cmd.strip()}")


# 2.2 设置调制源为外部输入（EXT表示外部）MDWV AM,MDSP,SINE 
set_am_dsb_cmd = "C2:MDWV DSBAM,SRC,EXT\n"  
sock.sendall(set_am_dsb_cmd.encode('utf-8'))
time.sleep(0.01)
print(f"set the Modulation Source to be External：{set_am_dsb_cmd.strip()}")

amp = str(0.1898)  # 转换为Vpp单位
set_amp_cmd = f"C2:BSWV AMP,{amp}Vpp"  # 设置载波幅度（支持Vpp/Vrms/dBm）
sock.sendall((set_amp_cmd + "\n").encode())
time.sleep(0.01)
print(f"📤 已发送载波幅度设置命令：{set_amp_cmd}")