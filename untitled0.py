# -*- coding: utf-8 -*-
"""
Created on Fri Apr  3 23:55:34 2026

@author: AtomA
"""

import socket

def set_trap_x_adjust(indexInstru):
    """
    通过 TCP 远程设置原程序的 x_adjust_LE 值，自动添加 e-06 单位
    独立可运行版本
    """
    IP = "192.168.1.7"   # 被控制电脑的 IP
    PORT = 5025

    try:
        # 创建TCP套接字
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.connect((IP, PORT))
        print(f"已连接 {IP}:{PORT}")
    except Exception as e:
        print(f"连接失败: {e}")
        return

    # 自动给输入的数乘 1e-6，生成和界面一致的科学计数法格式
    x_value = indexInstru * 1e-6
    cmd = f"XADJUST,{x_value}"
    
    # 发送指令
    sock.sendall((cmd + "\n").encode())
    print(f"已发送: {cmd}")

    # 关闭连接
    sock.close()
    print("连接已关闭\n")

# ==================== 直接运行测试 ====================
if __name__ == "__main__":
    # 在这里传入你要设置的数值（示例：100 → 自动变成 0.0001）
    set_trap_x_adjust(30)