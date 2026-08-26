# 原子相机与 DAQ 时序耦合机制

> 任务：t26（det4）  
> 角色：桥接工程师（minimax27-g1）  
> 目的：理解原子相机（Andor）与 Controller DAQ 时序的强耦合关系  
> 状态：只读研读，未改代码  

---

## 目录

1. [代码现状：Detector 目录不存在](#1-代码现状detector-目录不存在)
2. [相机类型全谱系](#2-相机类型全谱系)
3. [Detektor 与 Controller 的通信架构](#3-detektor-与-controller-的通信架构)
4. [Arduino 同步触发链](#4-arduino-同步触发链)
5. [TIS trapCamera 时序行为](#5-tis-trapcamera-时序行为)
6. [Andor 原子相机（外部程序）的时序角色](#6-andor-原子相机外部程序的时序角色)
7. [光强相机 vs 原子相机的分工](#7-光强相机-vs-原子相机的分工)
8. [新版 GUI 的含义：相机状态如何接入](#8-新版-gui-的含义相机状态如何接入)
9. [对 GUI 方案的含义](#9-对-gui-方案的含义)

---

## 1. 代码现状：Detector 目录不存在

**重要发现**：任务描述中的 `Detector/` 目录（`AndorCamera/`、`AndorCameraZyla/`）**在本仓库中不存在**。

搜索结果：
- `grep Andor` → 仅 3 处注释（`main/ControlExp_v20.py` L2946，`params/Raman_sweep_tests/ControlExp_v16_raman.py` L2453，legacy 目录），全部是注释掉的路径引用：`#self.dirname = 'C:/Users/CHADOQ/Dropbox/CHADOQ/Andor-python/Detektor/expParams'`
- `grep Detektor` → 115 处引用，均为 **TCP 通信消息协议**和**文件路径**，无 Andor SDK 代码

**结论**：Andor 相机的采集逻辑运行在**另一个独立程序**（Detektor）中，Controller 只通过消息协议和硬件触发链与其通信。Detector 代码属于另一个独立仓库或 DropBox 共享目录。

---

## 2. 相机类型全谱系

### 2.1 TIS 相机（trapCamera_v2.py）——Trap 对准用光强相机

**代码**：`TheImagingSourceCamera/trapCamera_v2.py`（1041 行，PyQt4 + pyqtgraph，Python 2/3 混写）

**用途**：原子阱对准（Trap Alignment），显示实时视频流 + 锁定原子位置。

**技术栈**：
- SDK：`TheImagingSourceCamera/IC_ImagingControl.py`（PyQt4 专用）
- 接口：pyqtgraph DockArea（`dockarea.Dock`，L260–261）
- 显示：`pg.ImageView` + `pg.PlotWidget`（L293–327）
- 图像获取：`takeImage()`（L167–188）：`send_trigger()` → `wait_till_frame_ready()` → `get_image_data()`

**触发方式**（`trapCamera_v2.py` L143）：
```python
self.cam.enable_trigger(True)  # 相机等待外部硬件触发
```
L178：`self.cam.send_trigger()`（软件触发，在连续模式下可手动调用）

---

### 2.2 Andor（Zyla/iXon）——原子成像相机

**现状**：无源码，**独立程序 Detektor 运行**，通过 TCP socket 与 Controller 通信。

**证据**（`main/ControlExp_v20.py` L287–385）：
- `ExternalComDetektor`：TCP socket 双向通信类
- Receiver（Controller 监听，port 10025）：Detektor → Controller 的消息
- Sender（Controller 发送，port 10013）：Controller → Detektor 的消息

---

## 3. Detektor 与 Controller 的通信架构

### 3.1 通信路径

```
┌─────────────────┐           TCP Socket (10025)          ┌─────────────────┐
│    Detektor     │ ──────────────────────────────────→ │  Controller      │
│  (Andor 程序)   │   messageFromDetektorSignal          │  (ExpControl)   │
└─────────────────┘                                     └────────┬────────┘
                                                                    │
                                                                    │ TCP Socket (10013)
                                                                    │ writeToDetektorSignal
                                                                    ↓
                                                         ┌─────────────────────┐
                                                         │ ExternalComDetektor │
                                                         │   (L287-385)        │
                                                         └─────────────────────┘
                                                                    │
                                                                    │ serial 'r'
                                                                    ↓
                                                         ┌─────────────────────┐
                                                         │  Arduino Sync Board  │  COM3, 115200
                                                         │  (Synchronization    │
                                                         │  _trigger_Arduino)  │
                                                         └────────┬────────────┘
                                                                  │ TTL pulse (10ms, pin 5)
                                                                  ↓
                                                       ┌──────────────────────────┐
                                                       │  Camera Trigger Box      │  (separate hardware)
                                                       │  (另一块 Arduino/继电器) │
                                                       └────────┬─────────────────┘
                                                                │ trigger
                                                                ↓
                                                       ┌──────────────────────────┐
                                                       │     Andor 相机           │  (Detektor 程序控制)
                                                       │  (原子荧光成像)           │
                                                       └──────────────────────────┘
```

### 3.2 Detektor → Controller 消息协议

**来源**：`main/ControlExp_v20.py` L419–431（L1459–1478 同款）

```python
# ExternalComDetektor 从 Detektor 接收消息（L374）：
# self.messageFromDetektorSignal.emit(self.message)

value = int(message.split('\t')[0])  # 取第一个整数字段

if value == 4:
    # Detektor 请求加载校准序列（calibration）
    # → CalibrationThread.calibration_start_signal → WindowCalibrations.calibrationStart()
    pass
elif value == 2:
    # Detektor 完成校准，请求加载下一个
    # → CalibrationThread.calibration_load_signal → WindowCalibrations.loadCalibration()
    pass
elif value == 3:
    # Detektor 请求停止当前校准并重载主序列
    # → CalibrationThread.calibration_stop_signal → WindowCalibrations.stopCalibration()
    pass
```

### 3.3 Controller → Detektor 消息协议

**来源**：`main/ControlExp_v20.py` L780，`gui/windows/WindowCalibrations_v2_Cheng.py` L219, L310

```python
# ExpControl.writeToDetektorSignal = QtCore.pyqtSignal(str)

# WindowCalibrations L219：通知 Detektor 开始校准
self.parent.writeToDetektorSignal.emit("1" + "\t" + calib_name + "\t"
    + str(self.counterCalibrations) + "\t" + str(self.numberCalibrationsToDo))
# 格式："1\t<calib_name>\t<current>\t<total>"

# WindowCalibrations L310：通知 Detektor 校准结束
self.parent.writeToDetektorSignal.emit("2")
```

### 3.4 文件共享目录

```
DIR_INFO_EXCHANGE = 'D:/Controller_Share/InfoExchange'

子文件（由 Controller 写入，Detektor 读取）：
  TalkToCondeTrol.dat    — Controller ← Detektor 指令（CalibrationThread L399 读写）
  TalkToDetektor.dat     — Controller → Detektor 指令（WindowCalibrations L206, L312）
  dummy_lock.txt         — Controller → Detektor（Loops Dummy Lock 信息）
  /expParams/*.dat       — 实验参数序列文件（Andor 程序读取）
```

---

## 4. Arduino 同步触发链

### 4.1 触发链完整路径

**来源**：`main/ControlExp_v20.py` L989–1043（Arduino 同步板代码注释）

```
iteration 结束
    ↓
Controller 发 serial 'r'（ArduinoSyncAdapter L37）
    ↓
Arduino 收到 'r'（ASCII 114）
    ↓
digitalWrite(5, HIGH)   ← TTL 10ms 脉冲
delayMicroseconds(10000)
digitalWrite(5, LOW)
    ↓
Camera Trigger Box（独立硬件）
    ↓
Andor 相机曝光/采集
    ↓
Detektor 程序保存图像
```

### 4.2 Arduino 触发板代码（来自注释 L1019–1042）

```cpp
// Arduino: Synchronization_trigger_Arduino.ino
// 位置: \Dropbox\CHADOQ\CondeTrol\2020\Synchronization_trigger_Arduino
// 角色: 连接 Condetrol 和 Detektor 的中间层

void loop() {
    while (Serial.available() > 0) {
        command = Serial.read();
        switch (command) {
            case 114:  // 'r' ascii
                digitalWrite(5, HIGH);
                delayMicroseconds(10000);  // 10ms TTL 脉冲
                digitalWrite(5, LOW);
        }
    }
}
```

**关键参数**：
- 触发延迟：固定 10ms（Arduino `delayMicroseconds`，非精确）
- 触发精度：受 Arduino 处理 Serial.available() 轮询影响（毫秒级抖动）
- 与 DAQ 时序的关系：**在 iteration 结束后立即触发**，此时 DAQ Task 已完成（`IsTaskDone` 为 True）

### 4.3 iteration 中的时序位置

基于 `experiment/executor.py` L144–204 的执行顺序：

```
Step 1: Arduino 'r' 触发发送
        ↓  [executor L144: self.synchro_arduino.write(b'r')]
Step 2: Arduino 10ms TTL 脉冲
        ↓
Step 3: DAQ Task 继续运行（等待完成）
        ↓  [executor L147-158: IsTaskDone 轮询]
Step 4: iteration 完成
        ↓
Step 5: Detektor 开始采集（相机曝光）
```

**时序注释**（`main/ControlExp_v20.py` L1015）：
> "It receives a message from Condetrol at the end of each iteration and sends a trigger pulse to another Arduino (the one in the 'CAMERA TRIGGER' box), which sends a message to Detektor to inform that Condetrol has finished its iteration."

**结论**：Arduino 'r' 发送 → 10ms 后 Camera Trigger Box → Detektor 开始采集（相机曝光）。相机采集与 DAQ iteration 是**串行关系**（先 DAQ，DAQ 完成后相机采集），不是并行关系。

---

## 5. TIS trapCamera 时序行为

### 5.1 trapCamera 的独立角色

**来源**：`TheImagingSourceCamera/trapCamera_v2.py`

trapCamera 是一个**独立 GUI 窗口**，与主 Controller 不同步运行。它有自己的线程（`CameraThread`，L208，L587）和 DockArea 布局。

**触发模式**（L143）：
```python
self.cam.enable_trigger(True)   # 外部触发模式
```

**图像获取**（`takeImage()`，L167–188）：
```python
self.cam.send_trigger()              # 软件触发（Trap 对准时手动调用）
self.cam.wait_till_frame_ready(3000)  # 等待最多 3 秒
image = self.cam.get_image_data()     # 获取图像
```

**关键区别**：trapCamera 的 `send_trigger()` 是**软件触发**（手动点击"Acquire"按钮时调用），与实验时序**完全无关**。trapCamera 用于**阱对准和光路调节**，不是实验采集。

### 5.2 trapCamera 的 pyqtgraph 集成（独立窗口）

**来源**：`trapCamera_v2.py` L260–327

```python
self.dockarea = dockarea.DockArea()
self.d1 = dockarea.Dock("Camera Image", size=(200, 200))
self.d2 = dockarea.Dock("Camera Control", size=(200, 50))
# d1: pyqtgraph ImageView 显示实时图像
# d2: 按钮（Start/Stop/Configure）
```

这是**独立窗口**（不嵌入主 Controller GUI），用 pyqtgraph 的 `ImageView`。

---

## 6. Andor 原子相机（外部程序）的时序角色

### 6.1 Andor 相机的时序位置

**从现有代码推断**（无 Andor 源码）：

```
实验时序中原子相机采集的时刻：
  iteration 完成
      ↓
  Arduino 'r' 发送
      ↓  (10ms 延迟)
  Camera Trigger Box 触发
      ↓
  Andor 相机曝光 + 采集
      ↓
  Detektor 保存图像到文件
      ↓
  Detektor 发消息回 Controller（TCP 10025）
      ↓
  Controller 收到 value=1，继续下一 iteration
```

### 6.2 相机采集的 iteration 内位置

结合 `experiment/executor.py` L144–204：

```python
# executor.execute_once() 核心循环：
for iteration in range(nbIterations):
    # Step 1: 执行 DAQ 测量（StartTask → 等待完成）
    self.taskDO1.StartTask()
    self.taskDO2.StartTask()
    self.taskAO.StartTask()
    while not all_tasks_done:
        task1.IsTaskDone(...)
        task2.IsTaskDone(...)
        task3.IsTaskDone(...)
    
    # Step 2: Arduino 'r' 触发相机
    if self.synchro_arduino:
        self.synchro_arduino.write(b'r')
    
    # Step 3: iteration 完成，发 GUI 信号
    self._emit_iter_done()
```

**相机采集发生在 DAQ 完成后、下一 iteration 开始前**。一次完整的 iteration 包括：
- DAQ 测量时间（TBD，取决于 timeInstructionDO 总时长）
- 相机曝光时间（TBD，Andor 软件设置）
- Detektor 处理时间（TBD）

### 6.3 与 SuperLoop 的关系

相机采集不感知 SuperLoop 结构——它只看 iteration 边界。每次 SL iteration 触发一次相机采集。

---

## 7. 光强相机 vs 原子相机的分工

| 维度 | TIS trapCamera（光强） | Andor Detektor（原子） |
|------|----------------------|----------------------|
| **代码位置** | `TheImagingSourceCamera/trapCamera_v2.py`（本仓库） | 独立程序 Detektor（外部） |
| **用途** | 原子阱对准（Trap alignment） | 原子荧光成像（实验数据采集） |
| **触发方式** | 软件触发（`send_trigger()`） | 硬件 TTL 触发（Arduino 'r' 链） |
| **是否参与实验时序** | ❌ **不参与**（手动操作，对准用） | ✅ **参与**（每个 iteration 采集一次） |
| **图像显示** | trapCamera 独立 GUI 内 pyqtgraph | Detektor 程序内部 |
| **与 Controller 的连接** | 无（独立程序） | TCP socket + Arduino TTL |
| **实时性** | 实时视频流（连续模式） | 触发后曝光，非连续 |
| **Bridge 层** | 无 adapter（本仓库无 TIS adapter） | 通过 ArduinoSyncAdapter 和 ExternalComDetektor |

---

## 8. 新版 GUI 的含义：相机状态如何接入

### 8.1 可接入的数据源

由于 Andor/Detektor 是外部程序，Controller 只能通过以下渠道感知相机状态：

**渠道 1：TCP 消息（已有）**
```
Detektor → Controller (10025) → messageFromDetektorSignal
```
消息内容：校准请求（value=4/2/3），以及 Detektor 发回的其他状态。

**渠道 2：文件（DIR_INFO_EXCHANGE）**
```
D:/Controller_Share/InfoExchange/
  dummy_lock.txt      — Dummy Lock 状态
  TalkToCondeTrol.dat — Controller ← Detektor 指令
  /expParams/*.dat   — 实验参数序列文件
```

**渠道 3：暂无的渠道**（需要 Detektor 侧配合）
- 相机曝光状态（exposing / idle）
- 已采集帧数 / 剩余帧数
- 图像保存路径
- 相机温度 / 增益 / 曝光时间

### 8.2 相机状态显示的最小可行方案

**方案 A（已有数据源，无需 Detektor 配合）**：
- 在主 GUI 顶部状态栏显示：Detektor 连接状态（通过 `ExternalComDetektor` 的 `receiver_initialized`）
- 在 Calibrations Tab 显示：当前校准序号（`counterCalibrations`）和总序号（`numberCalibrationsToDo`）
- 数据来源：`writeToDetektorSignal` 和 `messageFromDetektorSignal` 信号

**方案 B（需要 Detektor 侧支持）**：
- 扩展 `ExternalComDetektor` 消息协议，添加相机状态查询
- Controller 主动向 Detektor 查询：曝光状态、帧数等
- Detektor 返回消息并在 GUI 显示
- **需要修改 Detektor 程序**（外部程序，非本仓库范围）

**方案 C（文件轮询）**：
- Controller 定期轮询 `DIR_INFO_EXCHANGE/DetektorStatus.txt`（如果 Detektor 写入此文件）
- 读取相机状态并显示
- **需要 Detektor 配合写入状态文件**

### 8.3 相机曝光窗口在时序图上的标注

如果要在线缆时序图上标注相机采集窗口：

```
Timeline (µs)
0         100       200       300       400       500
|←DAQ DO/AO sequence→|←10ms TTL→|←Andor exposure→|
          ↑ Arduino 'r'  ↑ Camera Trigger   ↑
```

**数据来源**：
- DAQ 时序：`timeInstructionDO` / `timeInstructionAO`（已有）
- Arduino 'r' 触发时刻：`PyDAQmx_fake.TimelineRecorder` 的 `DO channel` 中第 24 路（或其他预留通道）记录 'r' 触发时刻
- 相机曝光窗口：无法从 Controller 侧直接获取，需要 Detektor 反馈

---

## 9. 对 GUI 方案的含义

### 9.1 新版 GUI 相机状态显示的可行范围

**可以做到**（基于已有数据源）：
1. Detektor 连接状态灯（绿色=已连接，灰色=未连接）
2. 校准进度（Calibrations Tab：current/total）
3. iteration 触发计数器（每 iteration 一次 Arduino 'r'）
4. 触发链路状态（Arduino sync board 连接状态）

**做不到**（没有数据源）：
1. 相机曝光窗口实时显示（无数据）
2. 相机采集进度（Detektor 没有主动推送）
3. 已采集帧数 / 剩余帧数（无接口）
4. Andor 相机温度/增益（无接口）

### 9.2 架构建议

**相机状态接入点**（最小可用）：
```
main/ControlExp_v20.py
    ExternalComDetektor (L287)  ← Detektor 连接状态
        receiver_initialized     ← 用于状态灯
        sender_initialized      ← 用于状态灯

主窗口顶部：
    [Detektor 状态灯 🟢/🔴]   ← 实时反映连接状态
    [校准进度 3/10]            ← 从 messageFromDetektorSignal 解析
```

**时序图上的相机标注**：
- 利用 TimelineRecorder 的 DO 通道数据（'r' 触发时刻）
- 相机曝光窗口：在 'r' 触发 tick + 10ms 后画一个灰色区域
- 标注文字："Andor Exposure"

### 9.3 与时序控件区的集成

如果要在时序控件区（§1.1 三区骨架的 ③ 区）显示相机状态：

```
时序控件区（仅"时序" Tab）：
  [▶开始][⏸暂停][■停止]  Step 3/17  ▓▓▓▓▓░░  SL1 ▓▓▓ 5/20
  [相机 🟢 Detektor 已连接]   [校准 3/10]
  [TTL Trigger ✓ 触发计数: 47]
```

**数据来源**：`ExternalComDetektor` 的 `sender_initialized` + `receiver_initialized`。

---

## 附录：关键代码位置索引

| 内容 | 文件:行号 |
|------|----------|
| ExternalComDetektor 类 | main/ControlExp_v20.py L287-385 |
| writeToDetektorSignal | main/ControlExp_v20.py L780 |
| ExternalComDetektor send_message | main/ControlExp_v20.py L344-357 |
| ExternalComDetektor receive message | main/ControlExp_v20.py L359-381 |
| Detektor → Controller 消息解析 | main/ControlExp_v20.py L419-431, L1459-1478 |
| WindowCalibrations 通知 Detektor | gui/windows/WindowCalibrations_v2_Cheng.py L219, L310 |
| Arduino Sync 代码注释 | main/ControlExp_v20.py L989-1043 |
| Arduino 'r' → TTL 10ms 脉冲 | L1036-1039（Arduino 代码注释） |
| executor Arduino 'r' 触发 | experiment/executor.py L144 |
| DIR_INFO_EXCHANGE | main/ControlExp_v20.py L25 |
| Dummy Lock 文件 | gui/windows/WindowAddLoops11 L196-209 |
| TIS trapCamera 触发模式 | TheImagingSourceCamera/trapCamera_v2.py L143 |
| TIS send_trigger | TheImagingSourceCamera/IC_Camera.py L290-296 |
| TIS takeImage | TheImagingSourceCamera/trapCamera_v2.py L167-188 |
| TIS pyqtgraph dockarea | TheImagingSourceCamera/trapCamera_v2.py L260-327 |
| Andor 路径注释 | main/ControlExp_v20.py L2946 |

---

*本研读文档为只读研读，未修改任何源代码。所有引用标注文件:行号。*
