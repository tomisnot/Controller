import socket
import time

# 仪器配置
IP = "192.168.1.16"
PORT = 5025

# 建立连接
try:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((IP, PORT))
    print(f"已连接到 {IP}:{PORT}")
except Exception as e:
    print(f"连接失败: {e}")
    exit()

# 查询当前频率
sock.sendall(b':SOUR:FREQ?\n')
time.sleep(0.5)
current = float(sock.recv(1024).decode().strip())
print(f"当前频率: {current/1e9:.6f} GHz")

# 设置为1GHz
for i in range(0,10):
    # 记录开始时间
    start_time =  time.perf_counter()
    asc = 10
    sock.sendall(b':SOUR:FREQ 2 GHz\n')
    # sock.sendall(b':SOUR:FREQ?\n')
    # new_freq = float(sock.recv(1024).decode().strip())
    # print(f"设置后频率: {new_freq/1e9:.6f} GHz")
    # 记录结束时间
    end_time =  time.perf_counter()
    
    # 计算并输出运行时间（秒）
    print(f"代码运行时间: {end_time - start_time:.6f} 秒")
    #time.sleep(0.5)

# 验证设置结果
sock.sendall(b':SOUR:FREQ?\n')
time.sleep(0.5)
new_freq = float(sock.recv(1024).decode().strip())
print(f"设置后频率: {new_freq/1e9:.6f} GHz")

# 关闭连接
sock.close()
print("连接已关闭")
