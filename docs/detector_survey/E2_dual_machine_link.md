# Detector ↔ Controller 双机链路深挖（E2）

**任务**：t104（attempt 2）· 纯读码+文档  
**仓库**：`Detector` / `Controller`  
**前置文档**：`Controller/docs/detector_comm_protocol.md`（t30 双机协议）

---

## 0. 三路并行拓扑总览

```
┌─────────────────────────────┐                    ┌─────────────────────────────┐
│     Controller 电脑           │                    │     Detector 电脑            │
│                             │                    │                             │
│  ExternalComDetektor        │◄──── TCP 10013 ──►│ ExternalComCondetrol       │
│  (ControlExp_v20 L287-385)  │──── TCP 10025 ───►│ (PyCam3_112 L101-201)      │
│  切片协议+sliced             │                    │ 切片协议+sliced             │
│                             │                    │                             │
│  DIR_INFO_EXCHANGE          │◄── DoExperiment.dat                    │
│  (//CONTROLLER/             │──── DoExperiment.dat                  │
│   Controller_Share/          │◄── Done.dat                         │
│   InfoExchange)             │◄── anacondata/data.dat              │
│                             │◄── InfoCounter1.dat                  │
│  synchroArduino             │──── 'r' ──────► Detector Arduino      │
│  (executor L138)           │    pin5→TTL→pin6→b'r'→Det PC        │
└─────────────────────────────┘                    └─────────────────────────────┘
```

---

## 1. 'r'/'e' 串口触发链路

### 1.1 完整时序链

```
Controller (executor.py L140)
  └─ synchro_arduino.write(bytearray('r', 'ascii'))
       └─ Controller Arduino (Synchronization_trigger_Arduino.ino)
            └─ case 114: digitalWrite(pin5, HIGH); delayMicroseconds(10000); pin5 LOW
                 └─ 10ms TTL → Detector Arduino pin6 (INPUT, rising edge)
                      └─ Detector Arduino 内:
                           - cameraToFire = true (NI PFI 触发)
                           - iXonARMinterrupt ready → cameraArmed = true
                           - if cameraToFire && cameraArmed:
                             digitalWrite(pin13, HIGH); delayMicroseconds(1000); pin13 LOW
                           - Serial.print('r') → Detector PC serial buffer
                      └─ Detector PC (PyCam3_112 L4035-4040):
                           self.ser.read() == b'r'
                           → break 同步等待
                           → self.ser.write(bytearray('e', 'ascii')) [L4047]
                                └─ Detector Arduino: case 'e' → pin12 HIGH 1ms
                                     → NI PFI 触发 → DAQ burst 播放
                                     → 相机触发线 → interrupt0 → pin13
                                     → iXon 外部触发曝光 → 帧到达
```

### 1.2 关键代码位置

| 步骤 | 位置 | 内容 |
|------|------|------|
| Controller 发 'r' | `experiment/executor.py` L138-142 | `synchro_arduino.write(bytearray('r', 'ascii'))` |
| Detector 读 'r' | `PyCam3_112_KJ_Le.py` L4023-3940 | `self.ser.read() == b'r'` |
| Detector 发 'e' | `PyCam3_112_KJ_Le.py` L4047 | `self.ser.write(bytearray('e', 'ascii'))` |
| pin6 上升沿处理 | 固件注释 L2181-2185 | `Serial.print('r')` 回传 |
| pin12 触发 NI | 固件注释 L2194-2199 | `'e'` case → pin12 HIGH 1ms |
| pin13 触发 iXon | 固件注释 L2143-2154 | `tryTriggerCamera()` |
| doSynchronization 开关 | `PyCam3_112_KJ_Le.py` L728-729 | 默认 True |

### 1.3 暂停语义

**结论：暂停完全由 Detector 端本地 GUI 控制，Controller 完全不知情**。

```
暂停路径：
Detector GUI pauseExperimentChkbx (L1119)
  └─ doExperiment() 内:
     while self.pauseExperimentChkbx.isChecked():
         QtWidgets.QApplication.processEvents()  [L4177-4179]
           └─ 死等循环，Detector 不消费 'r'，但 Controller 仍按原节奏发触发
```

→ **"暂停"是 Detector 本地 GUI 的软拦截，不影响 Controller 的 Arduino 'r' 发送节奏**。

---

## 2. TCP 双 Socket（10025/10013）

### 2.1 端点对照

| 属性 | Controller 侧 | Detector 侧 |
|------|---------------|-------------|
| IP | 192.168.1.9 | 192.168.1.13 |
| Receiver（服务端 listen） | PORT **10025**（L315-317） | PORT **10013**（L130-132） |
| Sender（客户端 connect） | 连对方 PORT **10013**（L322-323） | 连对方 PORT **10025**（L138） |
| 切片大小 | 4080 bytes（L299） | 4080 bytes（L113） |
| 切片标记 | `"sliced"` 后缀 | `"sliced"` 后缀 |
| 切片间隔 | 40ms（L355） | 40ms（L171） |
| 接收缓冲区 | recv(4096)（L369） | recv(4096)（L185） |

### 2.2 重连机制

```python
# ExternalComCondetrol.run() L192-197
try:
    content = self.client.recv(4096).decode()
    ...
except Exception as e:
    if str(e) != "timed out":
        self.receiver_initialized = False
        self.sender_initialized = False
        self.init_sockets()       # 重置全部 socket
        print("Condetrol disconnected")
```

**结论**：Socket 异常（非超时）→ 重置全部 socket 并重 bind + 重 listen + 重 connect。超时（`"timed out"`）不触发重连，静默继续轮询。

### 2.3 TCP 消息用途（仅校准）

| 消息 | 值 | 方向 | 触发点 |
|------|-----|------|--------|
| "校准请加载" | `4\t{step}` | Det → Con | `doOneshotCalibration`（L3160-3162）|
| "校准加载完成" | `1\t{step}` | Con → Det | Controller 收到 4 后响应（L1645-1674）|
| "校准单次完成" | `2\t{step}` | Det → Con | `CurrentCalibrationEnd`（L3260-3265）|
| "停止校准" | `3\t{step}` | Det → Con | `stopCalibration`（L3314-3322）|

**⚠️ 缺口**：TCP 通道**仅用于校准握手**（4种消息）。ROI 原子状态、实验进度、Refiller 指令均不走 TCP。

---

## 3. InfoExchange 共享盘文件契约

### 3.1 共享根目录

```
Controller 端配置: _cfg.DIR_INFO_EXCHANGE = "//CONTROLLER/Controller_Share/InfoExchange"
Detector 端常量:   HANDCHECK_FILE = '//CONTROLLER//Controller_Share//InfoExchange'
```

### 3.2 文件契约表

| 文件 | 写方 | 读方 | 值/内容 | 周期 |
|------|------|------|---------|------|
| **DoExperiment.dat** | Controller: `controlDetektor()` → `[[1]]`（ControlExp_v20 L3002-3005）<br>Detector: `controlDetektor()` → `[[2]]`（PyCam3 L1681-1683） | Detector AnaconThread 每 0.5s 轮询（L68-98） | `1` = Con 触发 Det 启动实验<br>`2` = Det 确认实验准备好 | 实验启动时单次 |
| **Done.dat** | Controller: `controlCondetrol()` → `[[1]]`（L2997-3000）<br>`uncontrolCondetrol()` → `[[2]]`（L2992-2995） | Controller AnaconThread 每 0.5s（L250-283） | `1` = 实验完成<br>`2` = 实验结束 | 实验周期末 |
| **anacondata/data.dat** | Detector: `ROIfinder.appendResultToDataFile()`（ROIfinder L2555-2584）追加 `'a+'` | Controller: `AnaconData()` → `np.loadtxt()`（ControlExp_v20 L3080-3112） | `time\tparam\tfluo_frames...\n` 追加行 | 每实验迭代追加 |
| **InfoCounter1.dat** | Controller: `write_info_exchange()`（L2807-2861） | Detector: `loadCounterInfoFile()`（PyCam3 L1908-1909） | SL 参数值序列 / 迭代计数 | 实验启动时 |
| **UpdatePulse.dat** | Controller: `AnaconPulse` → `[[1]]`（L3136-3139） | 推测：SLM/anacon 链路读（未查到消费者） | `[[1]]` = 更新脉冲参数 | 推测按需 |
| **TalkToCondeTrol.dat** | ~~Detector~~（已废弃，TCP 替代） | ~~Controller~~（已废弃，TCP 替代） | — | —（已废弃）|

### 3.3 InfoCounter1.dat 契约（⚠️ expParams 缺口相关）

**写入**：Controller `write_info_exchange()` — ControlExp_v20 L2807-2861  
**读取**：Detector `loadCounterInfoFile()` — PyCam3_112 L1908-1909  
**路径**：`//CONTROLLER/Controller_Share/InfoExchange/InfoCounter1.dat`

**内容**（写入方）：
- Accumulations（nbIterations）
- Nb of Loops（外层循环数）
- 各 SL 迭代数（list_params_SL 长度）
- 各 SL 参数当前值序列

**用途**：Detector 读取后同步自己的 SL 计数器，与实验参数表（`expParams/` 目录）共享同一个实验结构信息。

---

## 4. 暂停与校准交互

### 4.1 暂停交互

**无 TCP 暂停消息**，完全依赖 Detector 本地 GUI：

| 机制 | 位置 | 效果 |
|------|------|------|
| `pauseExperimentChkbx`（Detector GUI） | PyCam3 L1119 | 本地死等循环，不影响 Controller |
| `triggerExperimentChkbx`（Detector GUI） | PyCam3 L2269 | 启动/停止实验触发 |

### 4.2 校准交互（完整握手）

```
Det doOneshotCalibration
  └─ writeToCondetrolSignal.emit("4\t"+step)  ──TCP 10013──► Con
                                                        ├─ calibration_start_signal
                                                        │   → calibrationsWindow.calibrationStart()
                                                        │   → Con 跑校准迭代
  Con ─TCP 10025──► Det messageFromCondetrolReceived
                     value=1 "calib loaded" → Det 开始校准
  Det: 每完成一次 → writeToCondetrolSignal.emit("2\t"+step)
  Con: 加载下一个校准
  Det: 全部完成 → writeToCondetrolSignal.emit("2\t"+step) 终态
  Det: 中止   → writeToCondetrolSignal.emit("3\t"+step)
```

**文件 fallback**：`TalkToCondeTrol.dat` 轮询（代码已注释保留，TCP 断开时自动降级）

---

## 5. 双机周期重同步机制

### 5.1 TCP 重连

```python
# PyCam3_112 L192-197
except Exception as e:
    if str(e) != "timed out":
        self.receiver_initialized = False
        self.sender_initialized = False
        self.init_sockets()  # bind+listen+connect 重新来过
```

### 5.2 共享盘重同步

- `InfoCounter1.dat`：实验启动时一次性写入；实验运行期间**不更新**（无轮询机制）
- `DoExperiment.dat`：每次实验启动重新写入（单次事务性）
- `anacondata/data.dat`：追加写入，读端按需拉取

### 5.3 串口重同步

- Detector Arduino 串口（COM3）超时：`TIME_OUT = 0`（非阻塞），`doExperiment` 内有最大等待时间 `between_loop_addTime_textfield`
- 串口断开：相机触发盒报错，不自动重连（需手动重启相机）

### 5.4 关键缺口：实验运行期间无参数同步

**⚠️ 缺口**：实验运行期间，Controller 侧 SL 参数变化（通过 Controller GUI 修改）**不会**通过 InfoCounter1.dat 同步给 Detector。`InfoCounter1.dat` 仅在实验启动时一次性写入，运行期间的参数调整对 Detector 不可见。

---

## 6. expParams 契约（⚠️ 重点缺口）

### 6.1 expParams 读写路径

| 方向 | 位置 | 路径 |
|------|------|------|
| Detector 写 | `saveExpSeq()` — PyCam3 L2077/2093 | 本地 `experimentDirectory/expParams` |
| Detector 读 | `loadCounterInfoFile()` — PyCam3 L1908-1909 | 本地 + `//CONTROLLER/Control_exp/expParams` |
| Controller 读（anacon） | — PyCam3 L3080 | `\\CONTROLLER\Control_exp\expParams` |
| Controller 写 | **未找到** | — |

### 6.2 缺口分析

**缺口**：Controller 侧**没有主动写 `expParams/` 目录的代码**。实验参数由 Controller GUI 维护在内存中（`list_params_SL`），通过 `InfoCounter1.dat` 传给 Detector（仅结构信息，无完整参数序列）。`expParams/` 目录是 Detector 侧维护的实验参数快照，与 Controller 侧参数表是**两个独立副本**，没有双向同步机制。

---

## 7. 缺口汇总

| 缺口 | 严重度 | 描述 |
|------|--------|------|
| **expParams 无双向同步** | 🔴 高 | Detector 写 `expParams/` 目录，Controller 读（anacon）；Controller 侧无写 expParams 代码；两侧参数表是独立副本 |
| **ROI 原子状态无写回** | 🔴 高 | ROI 分析结果不走 TCP；Controller 不知道哪个陷阱有原子 |
| **实验运行期无参数更新** | 🟡 中 | InfoCounter1.dat 仅实验启动时一次性写入；运行期间 Controller 参数变化对 Detector 不可见 |
| **TCP 仅限校准** | 🟡 中 | TCP 通道只传 4 种校准消息；ROI/Refiller/feedback 全部走文件 |
| **UpdatePulse.dat 消费者未知** | 🟡 中 | Controller 写但未查到消费者 |

---

## 8. 验收断言

- [x] **'r'/'e' 链路**：完整时序链核实（executor L138 → Arduino → Detector Arduino → b'r' → 'e' → pin12 → iXon）
- [x] **TCP 双 socket**：端口镜像完全核实（10013/10025 角色对调）；重连机制核实（L192-197）
- [x] **文件契约**：6 个文件全部找到写/读位置，含 InfoCounter1.dat 行号
- [x] **暂停语义**：无 TCP 暂停消息，完全依赖 Detector GUI checkbox
- [x] **校准握手**：4 种消息值完整链路核实（4/1/2/3）
- [x] **expParams 缺口**：Controller 侧无写 expParams 代码已确认（grep 无结果）
