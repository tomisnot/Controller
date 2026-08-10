import numpy as np
import time
import socket
import struct
import os
import matplotlib.pyplot as plt  # 新增：导入绘图库

def create_vsg_waveform(args, I_func, Q_func):
    """
    生成 VSG 波形 I/Q 数据并保存为 .wv 文件
    参数:
        args: dict, 包含字段:
            t_max_us: 波形持续时间 (μs)
            f0_MHz: 载波频率 (MHz)
            Actual_Ext_Delay_us: 外部延时 (μs) (未使用)
            amplitude_dBm: 幅度 (dBm) (未使用)
        I_func: 函数, 接受 t (标量) 和 args, 返回 I 值
        Q_func: 函数, 接受 t (标量) 和 args, 返回 Q 值
    返回:
        I, Q, S, time_list: numpy 数组
    """
    # 提取参数
    t_max_us = args['t_max_us']
    carrier_freq_MHz = args['f0_MHz']
    # ext_delay_us = args['Actual_Ext_Delay_us']  # 未使用
    # ampl_dBm = args['amplitude_dBm']  # 未使用

    # 采样参数
    clock = 3.2e9  # Hz
    dt = 1/clock
    dt_ns = 1e9 / clock          # ns
    dt_us = dt_ns * 1e-3         # μs
    print(dt_us)
    # 时间列表 (μs)
    time_list = np.arange(0, t_max_us + dt_us, dt_us)
    print(len(time_list))
    if time_list[-1] > t_max_us:
        time_list = time_list[:-1]  # 去除可能的超出点
    nSamples = len(time_list)
    print(f'Period of the waveform pattern: t_max = {t_max_us:.2f} μs')
    print(f'Number of samples: {nSamples}')

    # 计算 I 和 Q 分量（循环，确保兼容标量函数）
    I = np.zeros(nSamples)
    Q = np.zeros(nSamples)
    for i, t in enumerate(time_list):
        I[i] = I_func(t, args)
        Q[i] = Q_func(t, args)

    # 合成载波信号 S
    ts_ns = np.arange(nSamples) * dt_ns  # ns
    # 载波角频率因子: carrier_freq_MHz * 1e-3 * ts_ns 得到相位 (弧度)
    phase_factor = 2 * np.pi * carrier_freq_MHz * 1e-3 * ts_ns
    S = I * np.cos(phase_factor) - Q * np.sin(phase_factor)

    # 保存为 .wv 文件
    file_name = 'test_Cheng.wv'
    file_name = 'D:/waveform/test_Cheng.wv'
    time_string = time.strftime('%Y-%m-%d;%H:%M:%S')

    # 写入文本头部
    with open(file_name, 'w') as f:
        f.write('{TYPE: SMU-WV,0}')
        f.write('{DATE:' + time_string + '}')
        f.write('{CLOCK:' + str(int(clock)) + '}')
        f.write('{LEVEL OFFS:0.0,0.0}')
        f.write('{SAMPLES:' + str(nSamples) + '}')
        f.write('{WAVEFORM-' + str(nSamples * 4 + 1) + ':#')

    # 以二进制追加方式写入 I/Q 数据
    with open(file_name, 'ab') as f:
        for i in range(nSamples):
            # 缩放至 16 位范围 [-32768, 32767]，采用 floor(x*32767+0.5) 四舍五入
            i_val = int(np.floor(I[i] * 32767 + 0.5))
            q_val = int(np.floor(Q[i] * 32767 + 0.5))
            # 写入小端 int16
            f.write(struct.pack('<h', i_val))
            f.write(struct.pack('<h', q_val))
        # 写入结束花括号D:/Controller/waveform_dir/VSG_microwave_six_gaussian_pulses_with_detuningv13_fast.py
        f.write(b'}')

    if os.path.isfile(file_name):
        print(f'File {file_name} successfully generated!')

    return I, Q, S, time_list, ts_ns  # 新增：返回ns级时间轴用于绘图


def plot_waveform(I, Q, S, ts_ns):
    """
    绘制 I/Q/S 波形图
    参数:
        I: numpy 数组, I 分量
        Q: numpy 数组, Q 分量
        S: numpy 数组, 合成信号 S
        ts_ns: numpy 数组, 时间轴 (ns)
    """
    # 创建画布和子图
    fig, ax = plt.subplots(3, figsize=(12, 8))
    
    # 绘制 I 分量
    ax[0].plot(ts_ns, I, '-b', linewidth=0.8)
    ax[0].set_ylabel("I-values", color='b', fontsize=10)
    ax[0].set_ylim([-1.1, 1.1])  # 固定y轴范围，方便观察
    ax[0].grid(color='Gray', linestyle='-', linewidth=1, alpha=0.5)
    ax[0].set_title('I Component (In-phase)', color='b', fontsize=11)
    
    # 绘制 Q 分量
    ax[1].plot(ts_ns, Q, '-r', linewidth=0.8)
    ax[1].set_ylabel("Q-values", color='r', fontsize=10)
    ax[1].set_ylim([-1.1, 1.1])
    ax[1].grid(color='Gray', linestyle='-', linewidth=1, alpha=0.5)
    ax[1].set_title('Q Component (Quadrature)', color='r', fontsize=11)
    
    # 绘制 S 分量
    ax[2].plot(ts_ns, S, 'black', linewidth=0.8)
    ax[2].set_ylabel("S-values", color='black', fontsize=10)
    ax[2].set_xlabel("Time (ns)", fontsize=10)
    ax[2].set_ylim([-1.1, 1.1])
    ax[2].grid(color='Gray', linestyle='-', linewidth=1, alpha=0.5)
    ax[2].set_title('S Component (Combined Signal)', color='black', fontsize=11)
    
    # 调整子图间距
    plt.subplots_adjust(wspace=0.4, hspace=0.6)
    fig.suptitle('VSG Linear FM Waveform (I/Q/S)', fontsize=14, fontweight='bold')
    
    # 显示图形
    plt.show()

    
# ==================== 主程序 ====================
if __name__ == '__main__':
    # 1. 参数结构体（字典）
    args = {
        't_max_us': 20,
        'f0_MHz': 10,                # 载波频率（不影响基带，但保留）
        'Actual_Ext_Delay_us': 0,
        'amplitude_dBm': 0
    }

    # 2. 线性调频参数
    f_start = 0      # MHz
    f_stop = -9      # MHz
    K = (f_stop - f_start) / args['t_max_us']  # MHz/μs

    # 3. 定义 I 和 Q 函数（使用闭包捕获 f_start 和 K）
    def I_func(t, args):
        return np.cos(2 * np.pi * (f_start * t + 0.5 * K * t**2))

    def Q_func(t, args):
        return np.sin(2 * np.pi * (f_start * t + 0.5 * K * t**2))
    
    

    # 4. 调用函数生成波形（修改：接收新增的ts_ns参数）
    I, Q, S, t_us, ts_ns = create_vsg_waveform(args, I_func, Q_func)
    print(len(I))
    # 新增：绘制波形图（在生成数据后、发送VSG前执行）
    print("正在绘制波形图...")
    plot_waveform(I, Q, S, ts_ns)

    # ========== 通过 TCP/IP 发送给 VSG ==========
    # 准备数据文件
    fileNameStr = 'test_Cheng.wv'
    # 仪器上存储的文件路径（根据原 MATLAB 代码）
    filename = 'D:/waveform/test_Cheng.wv'
    filename = filename.replace('\\', '/')
    fienameStr3 = filename  # 命令中使用的文件名

    # 本地文件完整路径（修复：使用实际生成的文件路径，而非当前目录）
    fullPath = 'D:/waveform/test_Cheng.wv'  # 替换原有的os.path.join逻辑，避免路径错误

    # 读取生成的波形文件
    with open(fullPath, 'rb') as f:
        rawData = f.read()

    fileSize = len(rawData)
    strLen = len(str(fileSize))

    # TCP/IP 连接
    VSGIPAddress = '192.168.1.27'
    port = 5025
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((VSGIPAddress, port))
        sock.settimeout(2)  # 设置超时，避免阻塞

        # 查询仪器标识
        sock.sendall(b'*IDN?\n')
        response = sock.recv(1024).decode().strip()
        print(f'*IDN? response: {response}')

        channelNumStr = '1'
        Fs = 3200e6
        startFreq = 10e6
        level = -5
        carrier_phase = 0

        # 关闭任意波
        cmd = f':SOURce{channelNumStr}:BB:ARBitrary:STATe 0\n'
        sock.sendall(cmd.encode())
        time.sleep(1)

        # 发送 MMEM:DATA 命令和二进制数据
        command = f':MMEMory{channelNumStr}:DATA "{fienameStr3}", #{strLen}{fileSize}'
        # 命令后直接跟二进制数据，不加换行符
        sock.sendall(command.encode())
        sock.sendall(rawData)
        time.sleep(0.5)

        # 发送后续配置命令（每个命令以换行结束）
        Actual_Ext_Delay_us = 100
        Actual_Ext_Delay_ns = Actual_Ext_Delay_us * 1e3
        cmds = [
            f':SOURce{channelNumStr}:BB:ARBitrary:WAVeform:SELect {fienameStr3}',
            f':SOURce{channelNumStr}:BB:ARBitrary:CLOCk {Fs}Hz',
            f':SOURce{channelNumStr}:FREQuency {startFreq}Hz',
            f':SOURce{channelNumStr}:BB:POFFset {carrier_phase}',#sinolink载波相位
            f':SOURce{channelNumStr}:POWer:POWer {level}',
            f':SOURce{channelNumStr}:TRIGger:SEQuence Single',
            f':SOURce{channelNumStr}:TRIGger:SOURce External',
            f':SOURce{channelNumStr}:TRIGger:TRIGger:TDELay {Actual_Ext_Delay_us}us',
            f':SOURce{channelNumStr}:BB:ARBitrary:STATe 1',
            f':OUTPut{channelNumStr}:ALL:STATe 1'
        ]
        for cmd in cmds:
            sock.sendall((cmd + '\n').encode())
            time.sleep(0.1)
        
        print("波形发送与配置完成。")
    except Exception as e:
        print(f"TCP/IP通信出错: {e}")
    finally:
        sock.close()  # 确保socket关闭