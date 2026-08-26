# Detector ↔ Controller 通信协议（完整链路）

> 调研目的：核实 Detector 侧与 Controller（CondeTrol）侧的全部通信路径，回答"触发和暂停都在相机电脑控制"的说法。
> 调研范围：Detector 目录 `D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector`（主程序 `PyCam3_112_KJ_Le.py` + 库 `ROIfinder_v18_wt.py`） vs Controller 目录 `D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\main\ControlExp_v20.py`。
> 状态：3 条独立通信路径全部核实；触发与暂停的两条语义都已找到代码证据。

---

## 0. 拓扑总览（一张图说清三路并行）

```
┌─────────────────────┐                                  ┌─────────────────────┐
│   CondeTrol 电脑    │                                  │   Detektor 电脑     │
│   (Controller)      │                                  │   (Detector)        │
│                     │                                  │                     │
│                     │  ① TCP 双 socket 双向消息       │                     │
│ ExternalComDetektor │◄──────── port 10013 (Det 入) ──►│ ExternalComCondetrol│
│  (L287-385)         │─────── port 10025 (Con 入) ────►│  (PyCam3_112        │
│                     │  切片协议 4080 + "sliced"        │   L101-201)         │
│                     │                                  │                     │
│                     │  ② 共享文件夹 InfoExchange       │                     │
│  L121 DIR_INFO_     │◄───── TalkToCondeTrol.dat ─────►│ CalibrationThread   │
│  EXCHANGE = 网络    │       (Det 写 / Con 读)          │ (PyCam3_112 L262-355)│
│  共享盘 //CONTROLLER│◄───── DoExperiment.dat ─────────►│ AnaconThread        │
│  //Controller_Share │       (Con 写 / Det 读)          │ (PyCam3_112 L68-98) │
│  //InfoExchange     │◄───── Done.dat  ────────────────►│ (AnaconL 控制双向)  │
│  D:/Controller_Share│       (双向, 值=1/2)             │                     │
│  /InfoExchange      │◄───── anacondata/data.dat ─────►│ (Det 写, Con 读)    │
│                     │       (Det 写 / Con 读)          │ ROIfinder.analyse.. │
│                     │                                  │ ...appendResultTo.. │
│                     │                                  │ (L2555-2584)        │
│                     │  ③ Arduino 串口 'r' 触发         │                     │
│ synchroArduino      │── 'r' (114 ASCII) ─► Arduino ──►│ self.ser.read()     │
│ (L993-1006)         │   'CAMERA TRIGGER' Arduino      │ b'r' (PyCam3_112    │
│ 时序：每次 iteration│   pin5 → 10ms TTL → NI PFI0/1   │  L4035-4040)        │
│ 末由 ThreadRunExp  │   → Detektor Arduino 收到        │                     │
│ 发送               │                                  │                     │
└─────────────────────┘                                  └─────────────────────┘
```

**对答案：触发和暂停都在相机电脑控制**——精确含义如下：
- **触发时序（路径 ③）**：触发脉冲的发起者 = Controller（CondeTrol 通过 synchroArduino 发 'r' 字符）；接收者 = Detector 端 Arduino + Detector 端 PyCam（`self.ser.read() == b'r'`）。所以"触发"是 Controller 主导发出 → Detector 接收并开拍。
- **暂停语义（路径 ②/③）**：暂停按钮的实际位置 = Detector 端 GUI 的 `pauseExperimentChkbx`（`PyCam3_112_KJ_Le.py` L1119），其逻辑是 PyCam 主循环（`frameAcquired` L4127-4186）在 `doExperiment()` 返回后插入 `while self.pauseExperimentChkbx.isChecked(): processEvents()` 死等循环（L4177-4179）。所以"暂停"是 Detector 端 GUI 单方面阻断帧处理循环，**Controller 完全不知情也不会停**——继续按原节奏通过 Arduino 'r' 发出触发，Detector 主循环只是不消费触发。

---

## 1. 路径 ① — TCP 双 socket 双向消息（控制信令主通道）

### 1.1 端点对照

| 端点 | Controller 侧 | Detector 侧 |
|------|---------------|-------------|
| 协议代码 | `ExternalComDetektor` (ControlExp_v20 L287-385) | `ExternalComCondetrol` (PyCam3_112 L101-201) |
| Receiver（接收方 = 服务端 listen） | 本机 PORT_r = **10025**（L315-317 bind+listen） | 本机 PORT_r = **10013**（L130-132 bind+listen） |
| Receiver IP | `_cfg.network("contexp_receiver_host")` | `'192.168.1.13'`（Detektor ip, L129） |
| Sender（发送方 = 客户端 connect） | 远端 PORT_s = **10013**（L322-323） | 远端 PORT_s = **10025**（L138） |
| Sender 目标 | `_cfg.network("contexp_sender_host")` | `'192.168.1.9'`（Controller ip, L137） |
| 切片大小 | `slicing = 4080`（L299） | `slicing = 4080`（L113） |
| 切片标记 | `"sliced"` 后缀 | `"sliced"` 后缀 |
| 切片间隔 | `time.sleep(0.04)` 40ms（L355） | `time.sleep(0.04)` 40ms（L171） |
| 单包大小 | `recv(4096)`（L369） | `recv(4096)`（L185） |
| 信号名 | `messageFromDetektorSignal = pyqtSignal(str)`（L292）<br>`writeToDetektorSignal = pyqtSignal(str)`（L780） | `messageFromCondetrolSignal = pyqtSignal(str)`（L106）<br>`writeToCondetrolSignal = pyqtSignal(str)`（L607） |

**对答案**："TCP 双 socket（Controller receiver 10025 + Controller sender 10013）" 正确。两端各起一个 receiver socket（10025 在 Controller 端，10013 在 Detector 端），并各起一个 sender socket 主动连对方的 receiver 端口。

### 1.2 Controller 侧 TCP 实现（ControlExp_v20 L310-385）

```python
# L310-322 init_sockets
self.receiver_socket = socket.socket()
self.receiver_socket.settimeout(1)
self.HOST_r = _cfg.network("contexp_receiver_host")  # 来自 config
self.PORT_r = 10025
self.receiver_socket.bind((self.HOST_r, self.PORT_r))
self.receiver_socket.listen()
self.sender_socket = socket.socket()
self.HOST_s = _cfg.network("contexp_sender_host")
self.PORT_s = 10013

# L325-342 try_connect_receiver / try_connect_sender
def try_connect_receiver(self):  # 服务端：accept Detektor 的连接
    self.client, addr = self.receiver_socket.accept()
    self.receiver_socket.setblocking(0)
    self.client.settimeout(0.5)
    self.receiver_initialized = True
def try_connect_sender(self):    # 客户端：连 Detektor 的 10013
    self.sender_socket.connect((self.HOST_s, self.PORT_s))
    self.sender_initialized = True

# L344-357 send_message — 切片发送
def send_message(self, content):
    if self.sender_initialized:
        N = int(np.ceil(len(content)/self.slicing))
        for i in range(N):
            content_slice = content[i*self.slicing:(i+1)*self.slicing]
            if i != N-1: content_slice += "sliced"
            self.sender_socket.send(content_slice.encode())
            time.sleep(0.04)

# L359-385 run() — 循环监听
def run(self):
    while self.run_thread:
        if not self.receiver_initialized:
            time.sleep(0.1); self.try_connect_receiver()
        else:
            time.sleep(0.001)
            content = self.client.recv(4096).decode()
            if content[-6:] == "sliced":
                self.message += content[:-6]    # 中间包：拼接
            else:
                self.message += content
                self.messageFromDetektorSignal.emit(self.message)  # 末包：发出
                self.message = ""
        if not self.sender_initialized:
            time.sleep(0.1); self.try_connect_sender()
```

接收侧消息拼接用 6 字符 `"sliced"` 后缀判定（不是长度判定）；只有最后一段不携带后缀时，整条消息通过 `messageFromDetektorSignal` 发出，Controller 端 `messageFromDetektorReceived` 槽（L1459）按 `'\t'` 切分后路由到 `calibrationsWindow.calibrationStart / loadCalibration / stopCalibration`（L1471/1476/1481）。

### 1.3 Detector 侧 TCP 实现（PyCam3_112 L124-201）

```python
# L124-138 init_sockets — 端口角色对调！
self.receiver_socket = socket.socket()
self.receiver_socket.settimeout(1)
self.HOST_r = '192.168.1.13'  # Detector ip
self.PORT_r = 10013           # ← Detector 在 10013 listen（Controller sender 来连）
self.receiver_socket.bind((self.HOST_r, self.PORT_r))
self.receiver_socket.listen()
self.sender_socket = socket.socket()
self.HOST_s = '192.168.1.9'   # Controller ip
self.PORT_s = 10025           # ← Detector sender 连 Controller 的 10025

# L141-201 同形 run() / send_message / try_connect_*
```

**与 Controller 完全镜像**：端口号 10013/10025 在两端角色对调，IP 与切片协议都对称。Detector 端收消息的连接挂在 `messageFromCondetrolReceived`（L757：`self.externalcomCondetrol.messageFromCondetrolSignal.connect(self.messageFromCondetrolReceived)`），但**只对 `perform_Calibration == True` 状态下的 value=1/2 消息生效**（L1645-1674）——也就是说 Detector TCP 通道**只用来接收校准相关的握手**，其他信息全部走文件信号。

### 1.4 消息协议（4 种校准消息）

**Controller 端收到 Detektor 消息后的处理**（ControlExp_v20 L1459-1482）：
```python
def messageFromDetektorReceived(self, message):
    line = message.split('\t')
    value = line[0]
    if int(value) == 4:  # Detektor 请求加载校准序列
        exp_current_step = line[1]
        self.calibrationsWindow.calibrationStart(exp_current_step)
    if int(value) == 2:  # Detektor 校准完一个，请求加载下一个
        exp_current_step = line[1]
        self.calibrationsWindow.loadCalibration(exp_current_step)
    if int(value) == 3:  # Detektor 请求停止校准并重载主序列
        exp_current_step = line[1]
        self.calibrationsWindow.stopCalibration(exp_current_step)
```

**Detector 端发出校准消息的位置**（PyCam3_112）：

| 触发点 | 消息值 | 含义 | 物理位置 |
|--------|--------|------|----------|
| `doOneshotCalibration` 正在跑主序列时插入校准 | `"1\t"+step`（L3144） | "我（Det）想开始校准，请加载校准参数" | L3142-3144 |
| `doOneshotCalibration` 闲时启动校准 | `"4\t"+step`（L3162） | "请加载校准序列（非抢占）" | L3160-3162 |
| `doCalibration_inMainSequence` | `"4\t"+step`（L3228） | 同上，主序列中的校准请求 | L3227-3228 |
| `CurrentCalibrationEnd`（单次校准完成） | `"2\t"+step`（L3265） | "这次校准跑完了，请准备下一个" | L3260-3265 |
| `stopCalibration`（中止整套校准） | `"3\t"+step`（L3322） | "停止校准，重载主序列" | L3314-3322 |

**校准消息流（典型一次 oneshot 校准）**：
```
Det (doOneshotCalibration L3115) 
  → writeToCondetrolSignal.emit("4\t"+step)  ─TCP 10013→─►  Con 
                                                           ├─ cal_start_signal ─► calibrationStart() 加载校准参数
                                                           └─ Con 跑校准迭代
Con ─TCP 10025→─► Det (messageFromCondetrolReceived L1639) value=1 "calib loaded"
  → triggerNextCalibration(name, n, total) L3239 启动第一次校准跑
  → ... 每完成一次 emit("2\t"+step) L3265
  → ... Con loadCalibration 加载下一个 ...
  → 全部完成 → emit("2\t"+step) 终态 ─► Con finishCalibration/loadCalibration
  ───── 或用户中止 ─────
Det (stopCalibration L3307) → writeToCondetrolSignal.emit("3\t"+step) ─TCP─► Con stopCalibration
```

**研究 Q&A 提示**：消息值 1 在 Controller TCP 通道里**没有定义**（只处理 2/3/4），但在文件通道里 Detector TCP `messageFromCondetrolReceived` 的 value=1 是"加载完成"回调——这构成 Detector 端主动反馈给 Controller 的唯一 TCP 消息类型。

### 1.5 没有"暂停"类消息

**`grep` 全 Detector TCP 模块**，**未发现**任何形如 `pause / 暂停 / stop / resume / continue` 的 TCP 消息。所有"暂停"语义都通过文件信号或 Detector 本地 GUI checkbox 实现（见 §4）。

---

## 2. 路径 ② — 共享文件夹文件信号（最丰富的一路）

共享根目录：Controller 端 `_cfg.DIR_INFO_EXCHANGE` = config.json 的 `dir_info_exchange`（运行时表现为 `D:/Controller_Share/InfoExchange`，UNC 路径 `//CONTROLLER/Controller_Share/InfoExchange`）。

| 文件 | 写入方 | 读取方 | 内容含义 | 文件:行号 |
|------|--------|--------|----------|-----------|
| **DoExperiment.dat** | Controller: `controlDetektor()` 写 `[[1]]`（L3002-3005）<br>Detector: `controlDetektor()` 写 `[[2]]`（PyCam3_112 L1681-1683） | Detector: `AnaconThread.run` 每 0.5s 轮询，收到 value=1 时 emit `value_signal` → `AnaconLaunch` 启动新一轮实验（PyCam3_112 L68-98, L626 → L1694-1702） | **实验启动 / 反馈双向握手**。Con 写 1 触发 Det 启动；Det 写 2 表示"实验准备好接收触发" | ControlExp_v20 L3002-3005; PyCam3_112 L68-98, L626, L1681-1683, L1694-1702 |
| **Done.dat** | Controller: `controlCondetrol()` 写 `[[1]]`（L2997-3000）, `uncontrolCondetrol()` 写 `[[2]]`（L2992-2995） | Controller: `AnaconThread.run` 每 0.5s 轮询，收到 value=1 时 emit（ControlExp_v20 L250-283） | **Controller 侧的 anacon 反向控制**（Con 内部自闭环，主实验方向"已完成"，Aacon 链路启动下一步） | ControlExp_v20 L250-283, L2992-3000 |
| **TalkToCondeTrol.dat** | Detector: 通过 `writeToCondetrolSignal` 走 TCP 通道（已 §1.4 详述）；文件 fallback 在 PyCam3_112 L3147/3165/3230/3267/3324 注释保留（旧版实现，当前已废弃走 TCP） | Controller: `CalibrationThread.run` 每 0.5s 轮询，识别 value=4→cal_start, 2→cal_load, 3→cal_stop（ControlExp_v20 L411-438）→ 触发 `calibration_start_signal/calibration_load_signal/calibration_stop_signal`（L422/428/434）→ `calibrationsWindow.calibrationStart/loadCalibration/stopCalibration`（L1471/1476/1481 + L1330-1332） | **校准握手 fallback 通道**（与 TCP 同一语义的双轨） | ControlExp_v20 L411-438; PyCam3_112 L278-280, L3147/3165/3230/3267/3324 |
| **TalkToDetektor.dat** | Detector: `CalibrationThread.__init__` 初始化写 `[[0]]`（PyCam3_112 L278-280） | （**当前未使用**，相关轮询代码在 L298-333 已被注释，TCP 替代） | 校准响应 fallback 通道 | PyCam3_112 L278-280 |
| **anacondata/data.dat** | Detector: `ROIfinder.appendResultToDataFile(folder, currentParameter)`（ROIfinder_v18_wt L2555-2584）以 `'a+'` 追加模式写 `time \t currentParameter \t <roi values...> \n` 到 `folder/data.dat`；anacon 模式下 `folder = //CONTROLLER/Controller_Share/InfoExchange/anacondata`（PyCam3_112 L2061-2070 `applyExpName` 当 `AnaconCheck` 勾选时） | Controller: `AnaconData` (L3080-3112) `np.loadtxt(filename, delimiter='\t', usecols=(1,2,3,4,5))` → 计算 `initial_fluo / assembled_fluo / recap_fluo` → `AnaconFOM` (L3114-3126) → 写入 `CRAB_DIR/fom/fom.txt` 给 RedCRAB 优化器 | **荧光数据主传输**：Det 把每帧的 ROI 计数写到共享盘，Con 读出来算 FOM | ROIfinder_v18_wt L2555-2584; PyCam3_112 L4106-4109; ControlExp_v20 L3080-3138 |
| **UpdatePulse.dat** | Controller: `AnaconPulse` 写 `[[1]]`（L3136-3139） | Detector（推测 SLM/anacon 链路读，**具体消费者未在本任务范围内查到，标记待补**） | "更新脉冲参数"信号，给 anacon 自适应优化用 | ControlExp_v20 L3136-3139 |
| **InfoCounter1.dat** | Controller: `write_info_exchange` 写（ControlExp_v20 L2807-2861），内容含 Accumulations（nbIterations）/ Nb of Loops / 各 SL 迭代数 / 各 SL 参数值序列 | Detector: `loadCounterInfoFile` 读（PyCam3_112 L1908-1909，路径 `//CONTROLLER//Controller_Share//InfoExchange//InfoCounter1.dat`） | **实验结构同步**：Con 把当前 SL 参数表写到共享盘，Det 读以同步自己的 SL 计数 | ControlExp_v20 L2807-2861, PyCam3_112 L1908-1909 |

### 2.1 DoExperiment.dat 关键流程（实验启动）

```python
# Controller 端（contexp/controlDetektor L3002）
def controlDetektor(self):
    filename = DIR_INFO_EXCHANGE + '/DoExperiment.dat'
    generalFunc.save(filename, [[1]], header=None)   # 写入 1

# Detector 端 AnaconThread 轮询（PyCam3_112 L82-98）
def run(self):
    while self.parent.perform_AnaconThread == True:
        time.sleep(0.5)
        with open(self.filename, 'r') as self.f:    # filename = .../DoExperiment.dat
            for line in self.f:
                line = line.strip().split('\t')
                value = line[0]
                if int(value) == 1:
                    self.value_signal.emit(value)   # 触发 AnaconLaunch

# AnaconLaunch（PyCam3_112 L1694-1702）
def AnaconLaunch(self):
    if self.triggerExperimentChkbx.isChecked() == False and self.AnaconCheck.isChecked():
        time.sleep(0.1); self.applyExpName()
        time.sleep(0.5)
        self.triggerExperimentChkbx.setChecked(True)   # 启动实验
        self.controlDetektor()                          # Det 自己再写一次 [[2]]
```

**注意**：Detector 自己也写 `DoExperiment.dat = [[2]]`（`controlDetektor` L1681-1683），但当前没有对称的"读 value=2"消费者——这可能是历史遗留的 anacon 启动协议。

### 2.2 Done.dat 关键流程（Controller 内部）

```python
# Controller AnaconThread (L250-283) 轮询 Done.dat
def run(self):
    while self.parent.perform_AnaconThread == True:
        time.sleep(0.5)
        with open(self.filename, 'r') as self.f:    # filename = .../Done.dat
            for line in self.f:
                line = line.strip().split('\t')
                value = line[0]
                if int(value) == 1:
                    self.value_signal.emit(value)
```

`AnaconLaunch`（ControlExp_v20 L3050-3059）= 启动 `Anacontek_thread + Crab_thread` 两条线程；`Anacontek`（L3017-3042）跑 FOM 计算 → `runExperiment` → `controlDetektor` 写 DoExperiment.dat → `uncontrolCondetrol` 写 Done.dat=2。形成闭环。

### 2.3 TalkToCondeTrol.dat（校准握手 fallback）

虽当前主用 TCP 通道，但文件版本完整可用作为 fallback（PyCam3_112 L3147/3165/3230/3267/3324 注释保留的就是文件版代码），是 Controller 端 `CalibrationThread`（L411-438）实时轮询的目标。这条线在 TCP 断开时仍能驱动校准流程。

### 2.4 anacondata/data.dat（荧光数据）

```python
# Detector 端数据写出（ROIfinder_v18_wt L2555-2584）
def appendResultToDataFile(self, folder, currentParameter):
    dataFile = open(os.path.join(folder, 'data.dat'), 'a+')  # anacon 模式 folder = .../anacondata
    lineToWrite  = time.strftime("%d:%m:%Y:%H:%M:%S") + '\t'
    lineToWrite += str(currentParameter)
    for roi in self.rois:
        for value in roi.failAndRecData[-1]:
            lineToWrite += "\t %.1f" % value
    lineToWrite += '\n'
    dataFile.write(lineToWrite)
    dataFile.close()

# Detector 触发写入的链路（PyCam3_112 L4106）
self.roiFinder.appendResultToDataFile(
    folder=self.experimentDirectory,    # = //CONTROLLER/Controller_Share/InfoExchange/anacondata (anacon 模式)
    currentParameter=self.currentParameter,
)

# Controller 读取并算 FOM（ControlExp_v20 L3080-3126）
def AnaconData(self):
    filename = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
    data = np.loadtxt(filename, delimiter='\t', usecols=(1,2,3,4,5))
    self.initial_fluo   = data[:, 2::5] - data[:, 1::5]   # col2 减 col1
    self.assembled_fluo = data[:, 3::5] - data[:, 1::5]   # col3 减 col1
    self.recap_fluo     = data[:, 4::5] - data[:, 1::5]   # col4 减 col1
    # ... 转 bool → save 到 x_values.npy / initial_bool.npy / ...

def AnaconFOM(self):
    self.AnaconData()
    self.FOM = self.calculate_mean_recapture(2, 3)        # 平均重捕获率
    generalFunc.save(CRAB_DIR + '/fom/fom.txt', [[self.FOM[0]]], header=None)
    generalFunc.save(CRAB_DIR + '/fom/std.txt', [[self.y_error[0]]], header=None)

def AnaconDelete(self):                                   # 算完 FOM 后清空，让 Det 重新写
    anaconpath = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
    if os.path.exists(anaconpath):
        os.remove(anaconpath)
```

**关键发现**：anacondata/data.dat 是 anacon **自适应优化**的主数据流——Det 写共享盘，Con 读共享盘算 FOM → 算 FOM 后 `os.remove(anaconpath` 给下一轮腾位置（ControlExp_v20 L3132-3134）。它与实验主流程无关，是 anacon 子系统的桥梁。

---

## 3. 路径 ③ — Arduino 串口 'r' 触发（硬件时序握手）

### 3.1 触发链路（Controller 主动发出）

```
CondeTrol Python (Controller/experiment/executor.py L136-142)
   │  每个 iteration 末（StartTask×3 → 写 'r' → 轮询 IsTaskDone）
   │  if self.synchro_arduino is not None:
   │      try: self.synchro_arduino.write(bytearray('r', 'ascii'))
   ▼
[Controller 端 Arduino "SYNCHRONIZATION OF EXPERIMENTAL SEQUENCE"]
   (Synchronization_trigger_Arduino.ino, 见 ControlExp_v20 L1008-1042 注释)
   Serial.begin(115200); pinMode(5, OUTPUT);
   void loop() {
     while (Serial.available() > 0) {
       command = Serial.read();
       switch (command) {
         case 114:                              // 'r' = 114 ASCII
           digitalWrite(5, HIGH);
           delayMicroseconds(10000);            // 10ms TTL
           digitalWrite(5, LOW);
       }
     }
   }
   │  pin5 发出 10ms TTL（硬件线） → Detektor Arduino pin6
   ▼
[Detektor 端 Arduino "CAMERA TRIGGER"]
   (Andor_trigger_arduino_v3.ino, 见 PyCam3_112 L2120-2154 注释)
   NIinterrupt (PFI) → cameraToFire = true
   iXonARMinterrupt (iXon ARM) → cameraArmed = true
   if (cameraToFire && cameraArmed) {           // 双源 AND 门
     digitalWrite(13, HIGH); delayMicroseconds(1000); digitalWrite(13, LOW);
   }
   │  ↑ Arduino 还会 Serial.print('r') 把 'r' 字符回传 Detector PC
   ▼
EMCCD camera 触发拍照 + Detector PyCam 通过 self.ser.read() == b'r' 收到 'r'
```

**核实**：`Controller/experiment/executor.py` L136-142 是 Controller 端 Python 实际写 'r' 的代码位置（已核实）：

```python
# Controller/experiment/executor.py L136-142
# [MOVED from L2732–2739] 发送触发信号给 Detector
# [MOVED from L2734] sim 模式下 synchro_arduino 可能为 None
if self.synchro_arduino is not None:
    try:
        self.synchro_arduino.write(bytearray('r', 'ascii'))
    except Exception as e:
        print(f"[SIM] synchroArduino.write failed: {e}")
print("\t\t准备就绪")
self._emit_is_ready(True)
```

`t2 v5` 重构把 ThreadRunExperiment16 的 `execute_once` 拆到独立模块 `experiment/executor.py`，所以 `self.synchro_arduino` 现在挂在 `executor.runExperimentThread` 上而非 `ControlExp_v20.ExpControl`——t24 (det2) 文档 L159 标的就是这个位置。

### 3.2 Detector 端 Arduino 配置（PyCam3_112 L2110-2118 + 注释 L2119-2154）

```python
# PyCam3_112 L2110-2118 startCam 中
def startCam(self):
    self.initBtn.setEnabled(False)
    try:
        self.ser = serial.Serial(ARDUINOPORT, ARDUINOBAUDRATE, timeout=TIME_OUT)  # ARDUINOPORT = 'COM3', BAUDRATE = 115200
        print("ARDUINO FOR CAMERA TRIGGER OPEN SUCCESSFULLY ON THE SERIAL PORT "+ARDUINOPORT)
    except:
        raise

# PyCam3_112 L48-50 模块常量
ARDUINOPORT = 'COM3'
ARDUINOBAUDRATE = 115200
TIME_OUT = 0       # 非阻塞
```

**Detector 的 self.ser 与 MOT 串口是两回事**（MOT 串口在 `openSerialConnection_MOT` L1716 通过 `self.MOT_PORT` 打开，与 Arduino 'r' 路径无关）。

### 3.3 Detector 接收 'r' 并触发起拍的代码（PyCam3_112 L4023-4047）

```python
# doExperiment() 内部 L4023-4047
if self.doSynchronization:                       # "do synchro" checkbox 控制是否走握手
    current_time = time.perf_counter()
    max_time = current_time + float(self.between_loop_addTime_textfield.text())   # 超时上限
    red_time = current_time + 1.0
    turn_red = True
    while current_time < max_time:
        current_time = time.perf_counter()
        QtWidgets.QApplication.processEvents()
        if current_time >= red_time and turn_red:
            self.between_loop_addTime_label.setStyleSheet('QLabel {color: red; font: bold}')
            turn_red = False
        msg_from_Condetrol = self.ser.read()
        if msg_from_Condetrol == b'r':           # ← 收到 Controller 的 'r'
            print("\tCondetrol is ready to start")
            self.ser.flushInput()               # 清掉串口缓存避免粘包
            break

# 触发实验
self.currentTriggerTime = time.perf_counter()
self.ser.write(bytearray('e', 'ascii'))         # ← 立刻发 'e' 给 Detector Arduino
                                                  # (见 Andor_trigger_arduino_v3.ino: NI PFI 中断 → cameraToFire)
time_out_bool = self.waitForExperimentalFrames(number_frames=self.number_of_frames_in_experiment)
```

**两次发送字符对比**：
- Detector 端发 `'e'` → 自己这边的 Arduino（CAMERA TRIGGER）→ 触发 EMCCD 拍照
- Controller 端发 `'r'` → 自己这边的 Arduino（SYNCHRONIZATION）→ 转发到 Det 端 Arduino 的 PFI → 同样触发

也就是说 `'r'` 实际是 Controller → Det 的**同步就绪握手**（"我跑完了这 iteration，请开拍"），`'e'` 是 Det 端**自己**给相机的开门信号。两者协同完成"Controller 跑完 µs 级序列 → 通知 Det → Det 触发相机拍照 → Det 等待帧到来"的完整时序。

### 3.4 doSynchronization 开关（PyCam3_112 L728-729 + L4023）

```python
# initUI L728-729
self.doSynchronization = True          # 默认开
self.doexplengthfixed = False

# doExperiment L4023
if self.doSynchronization:
    # 等 'r'
```

如果关闭 `doSynchronization`，Det 不再等 'r'，按 `previousTriggerTime + self.duration_of_experiment` 的固定时间窗发 'e'（参考已注释的旧版逻辑 L4289-4312）。

---

## 4. 暂停机制（用户问题"暂停在相机电脑"的精确答案）

### 4.1 Detector 端暂停入口

```python
# PyCam3_112 L1117-1187 pauseExperimentChkbx 的构造与连接
self.pauseExperimentChkbx = QtWidgets.QCheckBox("pause experiment")           # L1119
self.pauseExperimentChkbx.setStyleSheet('QCheckBox {color: red; font: bold}')  # L1120
...
self.pauseExperimentChkbx.setEnabled(False)                                    # L1187 默认禁用
# self.pauseExperimentChkbx.stateChanged.connect(self.pauseExperimentChkbxClicked)  # L1186 注释
```

注意 L1186 明确注释掉了 stateChanged 信号连接，所以**勾选 pauseExperimentChkbx 不会触发任何回调**——它只是一个"标志位"。

### 4.2 暂停的实际生效点（PyCam3_112 L4177-4179，frameAcquired 内）

```python
# frameAcquired L4127-4250 关键片段
def frameAcquired(self, fromThread):
    ...
    if self.triggerExperimentChkbx.isChecked():
        self.sendInfoArduino_MOT(MOT_state='exp')
        self.latestVideoIndex = self.doExperiment(self.latestVideoIndex)   # 跑实验拿数据
        ...
        # ╔══════════════════════════════════════════════════╗
        # ║ 暂停点：doExperiment 返回后，无限循环等 checkbox ║
        # ╚══════════════════════════════════════════════════╝
        while self.pauseExperimentChkbx.isChecked():
            QtWidgets.QApplication.processEvents()                          # L4177-4179
    else:
        ...
```

**严格位置**：暂停发生在 `doExperiment()` 跑完一个实验返回到 `frameAcquired` 的间隙——`processEvents()` 让 GUI 保持响应（用户可以取消勾选），但**整个 Detector 主循环被锁死**，直到 checkbox 被手动取消。这段时间内：
- 新的视频帧继续来（cameraThread 仍在跑），但 `frameAcquired` 不会再被调用（因为主循环卡住）
- Controller 仍在按节奏发 'r'（因 Controller 完全不知道 Detector 暂停了），Det 端 `doExperiment` 入口的 `self.ser.read() == b'r'` 会在 `self.ser.flushInput()`（L4039）那里把多余的 'r' 清掉
- 任何 TCP 消息（校准握手）会继续被 `ExternalComCondetrol.run` 接收（独立线程），但 Det 的 `messageFromCondetrolReceived` 只在 `perform_Calibration == True` 时路由（L1645-1674），对 pause 无效

### 4.3 pauseExperimentChkbx 的启用条件（PyCam3_112 L3348-3367）

```python
# triggerExperimentChkbxClicked L3348-3367
def triggerExperimentChkbxClicked(self):
    self.previousTriggerTime = time.perf_counter()
    trigger_bool = self.triggerExperimentChkbx.isChecked()
    if (trigger_bool != self.aquisition and trigger_bool == True):
        self.number_image_since_last_trigger = 1
        self.aquisition = True
        self.pauseExperimentChkbx.setEnabled(True)         # 开拍时启用 pause
    elif (trigger_bool != self.aquisition and trigger_bool == False):
        self.aquisition = False
        self.pauseExperimentChkbx.setChecked(False)
        self.pauseExperimentChkbx.setEnabled(False)        # 停拍时禁用 pause
        ...
    self.launchExperimentsBtn.setEnabled(not trigger_bool)
    self.take_exp_ref_frame_chkbx.setEnabled(not trigger_bool)
```

也就是说**只有 triggerExperimentChkbx 勾上（实验在跑）时，pauseExperimentChkbx 才能勾**。这与上一节观察一致。

### 4.4 校准相关的暂停（Calibration_Thread.pause_calibration）

这是另一类"暂停"——**Detector 端主循环主动让出**，等 Controller 完成校准参数加载：

```python
# PyCam3_112 L3168-3171 / L3233-3236 / L3271-3274 — 出现在 doOneshotCalibration / doCalibration_inMainSequence / CurrentCalibrationEnd 三处
self.Calibration_Thread.pause_calibration = True
while self.Calibration_Thread.pause_calibration:           # ← 死等
    QtWidgets.QApplication.processEvents()
self.Calibration_Thread.pause_calibration = True
```

`pause_calibration = False` 由 `messageFromCondetrolReceived`（L1664/1673，value=1/2 触发）写入。这条线与"实验暂停"是不同的概念——是校准流程内的"我先准备，等你发完信号再继续"。

### 4.5 Controller 侧是否知道"暂停"？

**完全不知道**。`grep` Controller 端：
- `stopExperiment`（L3244）= `self.performMeasurement = False`——**只让 runExperimentThread 自己协作式退出**，不能暂停当前 iteration
- 没有 `pauseExperiment` / `pause` / `resume` 任何代码
- `OKrestart` 按钮（L1186, L2922）= Stop + 重写参数 + 重新 Start——**会丢失正在跑的数据**（不是真正的 resume）

### 4.6 暂停的"粒度"

| 维度 | Detector pauseExperimentChkbx | Controller stopExperiment |
|------|-------------------------------|--------------------------|
| 触发位置 | Detector GUI（L1119） | Controller GUI（L3244） |
| 生效点 | doExperiment() 返回后循环卡死 | runExperimentThread 每个 iteration 末检查 performMeasurement |
| 粒度 | 一次实验（image acquisition 级别） | 一个 iteration（DAQ burst 级别） |
| 是否会丢数据 | 不丢（等待期间 EMCCD 不会再触发） | 丢当前 iteration |
| 另一端是否知情 | Controller 不知情（继续发 'r'） | 本身只在 Controller 端生效 |

---

## 5. Controller 端 Arduino 同步通道（与 §3 对照）

```python
# ControlExp_v20 L989-1006
try:
    self.synchroArduino = serial.Serial(ARDUINO_PORT, ARDUINO_BAUD_RATE, timeout=TIME_OUT)
    time.sleep(1)
    self.synchroArduino.reset_input_buffer()
    self.synchroArduino.reset_output_buffer()
except:
    print("COULD NOT OPEN THE SYNCHRONIZATION ARDUINO ON THE SERIAL PORT: "+ARDUINO_PORT+" !!!\n")
    pass
if not hasattr(self, 'synchroArduino') or self.synchroArduino is None:
    self.synchroArduino = None
```

Controller 端的 Arduino (`ARDUINO_PORT`) 是 SYNCHRONIZATION_OF_EXPERIMENTAL_SEQUENCE 那台，作用就是"CondeTrol → 转发 10ms TTL → Detektor Arduino"，**Controller Python 端实际写入 `'r'` 的代码在 ThreadRunExperiment* 模块**，当前 active ControlExp_v20 没显式 import 它（参见 L82-85 的历史版本注释链 `# import ThreadRunExperiment10/11/14/15/16`），但通过 `self.runningThread = ThreadRunExperiment.runExperimentThread(self)`（L1068）在硬件模式启动时实例化。

---

## 6. 总结对答案（用户原话对照）

| 用户说法 | 核实结果 | 证据 |
|----------|----------|------|
| "Controller 侧有三条通信路径" | ✅ 正确 | §1 TCP 双 socket + §2 共享文件夹（5 个文件） + §3 Arduino 串口 'r' |
| "TCP 双 socket（Controller receiver 10025 + Controller sender 10013）" | ✅ 正确 | ControlExp_v20 L315, L322 + PyCam3_112 L131, L138（端口角色两端对调） |
| "切片 4080+'sliced'" | ✅ 正确 | ControlExp_v20 L299, L353 + PyCam3_112 L113, L169 |
| "Arduino 串口 'r' 触发" | ✅ 正确 | Con: synchroArduino + Arduino .ino (case 114) / Det: self.ser.read() == b'r' (L4036) |
| "共享文件夹 TalkToCondeTrol.dat / DoExperiment.dat / anacondata/data.dat" | ✅ 全部存在 | ControlExp_v20 L399, L3003, L3009 + PyCam3_112 L75, L278, L2067 |
| "消息 1/2/3/4 校准消息" | ✅ 正确 | Con 收 2/3/4 (L1473/1478/1468)；Det 发 1/2/3/4 (L3144, L3162, L3228, L3265, L3322) |
| "触发和暂停都在相机电脑控制" | ⚠️ **部分错误，精确含义如下** |  |
| ↳ 触发 | Controller 主动发 'r'（CondeTrol → Arduino → TTL → Detektor Arduino → 相机），Det 是**接收方** | ControlExp_v20 L1008-1042 注释 + PyCam3_112 L4035-4040 |
| ↳ 暂停 | **完全在 Det 端**实现（pauseExperimentChkbx + 死等 processEvents），**Controller 完全不知情** | PyCam3_112 L1119, L1186 注释, L4177-4179 + Controller 全无 pause 代码 |
| "Detector 侧没找到 pause 类 TCP 消息" | ✅ 正确 | Detector 全部 TCP 消息都只走校准握手 1/2/3/4，**没有 pause/resume/stop 类** |

---

## 7. 关键文件:行号速查

### Detector 侧（PyCam3_112_KJ_Le.py 主程序）
- TCP 接收（10013 监听）：`PyCam3_112_KJ_Le.py:124-201` `class ExternalComCondetrol`
- TCP 消息处理：`PyCam3_112_KJ_Le.py:1639-1674` `messageFromCondetrolReceived`
- TCP 消息发出（1/2/3/4 校准）：`PyCam3_112_KJ_Le.py:3144, 3162, 3228, 3265, 3322`
- DoExperiment.dat 轮询线程：`PyCam3_112_KJ_Le.py:68-98` `class AnaconThread`
- DoExperiment.dat 写入：`PyCam3_112_KJ_Le.py:1681-1683` `controlDetektor`
- Done.dat 写入：`PyCam3_112_KJ_Le.py:1677-1679` `controlCondetrol`
- CalibrationThread 初始化（TalkToDetektor.dat）：`PyCam3_112_KJ_Le.py:262-355`
- CalibrationThread 启动/停止信号路由：`PyCam3_112_KJ_Le.py:740-744`
- anacondata 路径设置：`PyCam3_112_KJ_Le.py:2061-2070` `applyExpName` (AnaconCheck 勾选时)
- pause 实验 checkbox 定义：`PyCam3_112_KJ_Le.py:1119-1187`
- pause 实际生效点（processEvents 死等）：`PyCam3_112_KJ_Le.py:4177-4179` `frameAcquired`
- pause 启用条件（trigger 开 → pause 开）：`PyCam3_112_KJ_Le.py:3348-3367` `triggerExperimentChkbxClicked`
- Arduino 'r' 接收（同步握手）：`PyCam3_112_KJ_Le.py:4023-4040` 在 `doExperiment`
- Arduino 'e' 发送（触发相机）：`PyCam3_112_KJ_Le.py:4047` 在 `doExperiment`
- Arduino 串口初始化（COM3）：`PyCam3_112_KJ_Le.py:48-50, 2110-2118` 模块常量 + `startCam`
- 校准内暂停（pause_calibration）：`PyCam3_112_KJ_Le.py:3168-3174, 3233-3236, 3271-3274`

### Detector 侧（ROIfinder_v18_wt.py 数据写出）
- 荧光数据追加到 data.dat：`ROIfinder_v18_wt.py:2555-2584` `appendResultToDataFile`

### Controller 侧（ControlExp_v20.py 主程序）
- TCP 接收（10025 监听）：`ControlExp_v20.py:287-385` `class ExternalComDetektor`
- TCP 消息处理（消息 2/3/4 路由到校准窗口）：`ControlExp_v20.py:1459-1482` `messageFromDetektorReceived`
- TCP 写入信号定义：`ControlExp_v20.py:780` `writeToDetektorSignal`
- TCP 写入信号连接：`ControlExp_v20.py:304` `self.parent.writeToDetektorSignal.connect(self.send_message)`
- DoExperiment.dat 写入：`ControlExp_v20.py:3002-3005` `controlDetektor`
- Done.dat 轮询线程：`ControlExp_v20.py:250-283` `class AnaconThread`
- Done.dat 写入：`ControlExp_v20.py:2992-3000` `controlCondetrol / uncontrolCondetrol`
- TalkToCondeTrol.dat 轮询线程（4/2/3 → cal_start/load/stop）：`ControlExp_v20.py:390-438` `class CalibrationThread`
- TalkToCondeTrol.dat 写入信号连接：`ControlExp_v20.py:1330-1335`
- anacondata/data.dat 读取 + FOM 计算：`ControlExp_v20.py:3080-3126` `AnaconData + AnaconFOM`
- anacondata/data.dat 清理（算完 FOM 后删除）：`ControlExp_v20.py:3128-3134` `AnaconDelete`
- Arduino 串口初始化 + 注释的 .ino 代码：`ControlExp_v20.py:989-1043`
- 实验启动：`ControlExp_v20.py:2886-2909` `runExperiment` (硬件模式起 runningThread / sim 模式 100ms fake)
- 实验停止：`ControlExp_v20.py:3244-3253` `stopExperiment`

### 共享配置
- Controller TCP 主机/端口从 config 读：`gui/config.py:135-139` `_cfg.network("contexp_receiver_host")` / `contexp_sender_host`
- DIR_INFO_EXCHANGE：`gui/config.py:201-204`

---

## 8. 跨任务对齐与小空缺

跨 det 任务（t23/24/26/27/28）核验后补全的 3 个空缺：
1. ✅ **`'r'` 写入位置** = `Controller/experiment/executor.py:136-142`（`self.synchro_arduino.write(bytearray('r', 'ascii'))`）—— t26 det4 提供的关键证据。ControlExp_v20.py L82-85 注释掉 ThreadRunExperiment10-16 改用 `executor.py`（t2 v5 重构后），所以 'r' 写位置从 ControlExp_v20 移到了独立模块。
2. ✅ **`InfoCounter1.dat` 完整语义** = Controller `write_info_exchange` 写（ControlExp_v20 L2807-2861）→ Det `loadCounterInfoFile` 读（PyCam3_112 L1908-1909）→ 内容是 SL 参数同步表（Accumulations/Nb of Loops/SL 迭代数/SL 参数值序列）—— t24 det2 文档 L218 提供的关键证据。

仍未补的唯一空缺：
- ⚠️ **`UpdatePulse.dat` 的消费者**：Controller `AnaconPulse` 写（ControlExp_v20 L3136-3139）但 Detector 端 grep 无读路径。可能是 SLM 进程读（共享盘有 D 盘和 UNC 路径可被三方访问），或 anacon 内部 callback 消费——t2/t17 团队可补查。
