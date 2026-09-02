# -*- coding: utf-8 -*-
import sys
import socket
import json
import numpy as np
import os
import time
import math
import importlib
from PyQt5.QtWidgets import (QApplication, QWidget, QPushButton, 
                             QLabel, QVBoxLayout)
from PyQt5.QtCore import Qt, QThread, pyqtSignal

# 固定配置（主GUI完全一致）
USUAL_DIR = os.getcwd()
DIR_WAVEFORM = os.path.join(USUAL_DIR, "waveforms", "waveform_dir")
FILE_NAME_WV_NEXT = "D:/Controller/test_Cheng_next.wv"
DATA_SAVE_FILE = "D:/Controller/waveform_data.npz"  
sys.path.append(DIR_WAVEFORM)

# ===================== 波形生成器 =====================
class WaveformGenerator:
    def __init__(self, waveform_name):
        self.module = importlib.import_module(waveform_name)

    def create_VSG_waveform(self, args, file_name):
        try:
            self.module.update_t_range(args)
        except AttributeError:
            pass

        t_max = args['t_max(us)']
        carrier_frequency = args['f0(MHz)']
        clock = 3.2e9
        dt_ns = 1.0e9 / clock
        time_list = np.arange(0, t_max + dt_ns*1e-3, dt_ns*1e-3)
        if time_list[-1] > t_max:
            time_list = time_list[:-1]
        nSamples = len(time_list)

        I = np.zeros(nSamples)
        Q = np.zeros(nSamples)
        for i, t in enumerate(time_list):
            I[i] = float(self.module.I_values(t, args))
            Q[i] = float(self.module.Q_values(t, args))

        ts_ns = np.arange(nSamples) * dt_ns
        phase_factor = 2 * np.pi * carrier_frequency * 1e-3 * ts_ns
        S = I * np.cos(phase_factor) - Q * np.sin(phase_factor)

        time_string = time.strftime("%Y-%m-%d;%H:%M:%S", time.localtime())
        with open(file_name, 'w', encoding='utf-8') as f:
            f.write('{TYPE: SMU-WV,0}')
            f.write('{DATE:' + time_string + '}')
            f.write('{CLOCK:' + str(int(clock)) + '}')
            f.write('{LEVEL OFFS:0.0,0.0}')
            f.write('{SAMPLES:' + str(nSamples) + '}')
            f.write('{WAVEFORM-'+ str(nSamples * 4 + 1) + ':#')

        with open(file_name, 'ab') as f:
            for i in range(nSamples):
                val_i = max(-32768, min(32767, math.floor(I[i] * 32767 + 0.5)))
                val_q = max(-32768, min(32767, math.floor(Q[i] * 32767 + 0.5)))
                f.write(val_i.to_bytes(2, 'little', signed=True))
                f.write(val_q.to_bytes(2, 'little', signed=True))
            f.write(b'}')
        
        return I, Q, S, time_list

# ===================== 通信线程 =====================
class CalcWorker(QThread):
    status_sig = pyqtSignal(str)
    def __init__(self):
        super().__init__()
        self.is_running = True
        # 重连间隔（秒），可自行修改
        self.RECONNECT_INTERVAL = 2

    def run(self):
        # 外层循环：持续重连
        while self.is_running:
            sock = None
            try:
                # 尝试创建连接
                self.status_sig.emit("🔄 正在连接服务器 127.0.0.1:9999...")
                sock = socket.socket()
                # 设置连接超时，避免卡死
                sock.settimeout(3)
                sock.connect(("127.0.0.1", 9999))
                
                # 连接成功
                msg = "✅ 已连接主程序，等待指令"
                print(msg)
                self.status_sig.emit(msg)

                # 内层循环：处理数据
                while self.is_running:
                    sock.settimeout(0.5)
                    try:
                        data = sock.recv(10240).decode()
                        if not data:
                            # 连接断开，跳出内层循环，触发重连
                            self.status_sig.emit("⚠️ 连接已断开，准备重连...")
                            break
                        
                        print(f"📥 计算端收到主GUI指令：{data}")
                        pkg = json.loads(data)
                        args = pkg["args_next"]
                        value = pkg["dummy_next_value"]
                        wf_name = pkg["waveform_name"]

                        msg = f"computing with value {value}, waveform name {wf_name}"
                        print(msg)
                        self.status_sig.emit(msg)
                        
                        # 生成波形+保存文件
                        gen = WaveformGenerator(wf_name)
                        I, Q, S, tlist = gen.create_VSG_waveform(args, FILE_NAME_WV_NEXT)
                        np.savez(DATA_SAVE_FILE, I=I, Q=Q, S=S, tlist=tlist)
                        
                        # 等待文件写入完成
                        time.sleep(0.1)
                        
                        # 发送结果
                        result = {
                            "status": "done",
                            "dummy_next_value": value,
                            "waveform_name": wf_name
                        }
                        send_data = json.dumps(result) + "\n"
                        sock.sendall(send_data.encode('utf-8'))
                        print(f"📤 计算端发送完成信号：{send_data.strip()}")

                        msg = f"compute done with value {value}, waveform name {wf_name}\ngenerated file {FILE_NAME_WV_NEXT}"
                        print(msg)
                        self.status_sig.emit(msg)

                    except socket.timeout:
                        continue
                    except (ConnectionResetError, BrokenPipeError):
                        # 远程断开连接
                        self.status_sig.emit("⚠️ 服务器断开连接，准备重连...")
                        break

            except Exception as e:
                # 连接失败/异常，打印错误
                msg = f"❌ 连接失败：{str(e)}"
                print(msg)
                self.status_sig.emit(msg)
            
            finally:
                # 确保socket关闭
                if sock:
                    try:
                        sock.close()
                    except:
                        pass
            
            # 如果没有停止，等待后重连
            if self.is_running:
                self.status_sig.emit(f"⏳ {self.RECONNECT_INTERVAL}秒后自动重试连接...")
                time.sleep(self.RECONNECT_INTERVAL)

    def stop(self):
        self.is_running = False

# ===================== GUI窗口 =====================
class CalcGUI(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("波形计算服务")
        self.setFixedSize(500, 250)
        self.worker = None

        self.label = QLabel("📶 未启动")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        
        self.btn_start = QPushButton("开始监听")
        self.btn_stop = QPushButton("停止监听")
        self.btn_stop.setEnabled(False)

        layout = QVBoxLayout()
        layout.addWidget(self.label)
        layout.addWidget(self.btn_start)
        layout.addWidget(self.btn_stop)
        self.setLayout(layout)

        self.btn_start.clicked.connect(self.start)
        self.btn_stop.clicked.connect(self.stop)

    def start(self):
        self.worker = CalcWorker()
        self.worker.status_sig.connect(self.label.setText)
        self.worker.start()
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        print("📶 波形计算服务已启动")

    def stop(self):
        self.worker.stop()
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.label.setText("🛑 已停止")
        print("🛑 波形计算服务已停止")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = CalcGUI()
    w.show()
    sys.exit(app.exec_())