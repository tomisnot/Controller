# Detector 主程序机制深读（原子相机/光强相机）

> 任务：t24（det2）｜性质：**只读研读，未改任何代码**；全论断标注 `文件:行号`（Detector 文件路径前缀省略为 `PyCam3_112_KJ_Le.py` / `trapCamera_v14_Test.py`）。
> 目标：理解"原子相机与时序控制强耦合"的完整机制——Detector 侧如何被触发、如何采集、如何与 Controller 双向同步。
> 主程序选定：**`PyCam3_112_KJ_Le.py`（199,834 字节，最新 PyCam3 版本）**= 原子荧光相机（Andor iXon Ultra）主程序；`trapCamera_v14_Test.py`（115,273 字节）= 陷阱相机（Imaging Source DTK41BU02）主程序（§8 简述）。README.txt 明确："AndorCamera contains the wrapper for the Andor Camera looking at the **fluorescence of the atoms**"（`README.txt` L4）。

---

## 0. TL;DR（机制一句话版）

- **Detector = 光强/原子数测量端**：Andor iXon Ultra EMCCD 相机（外部触发模式）持续采集荧光图像，ROIfinder 逐 ROI 判原子有无，Refiller 依据结果搬移/补充原子，形成**闭环反馈实验**。
- **触发链（与 DAQ 强耦合的硬件链）**：Controller executor 启动 NI 任务并写 `'r'` → 同步 Arduino → 触发线 → **Detector 的"Camera Trigger"Arduino（COM3，Andor_trigger_arduino_v3.ino）** pin6 收到 synchro 上升沿 → 串口发 `'r'` 给 Detector PC → Detector `doExperiment` 收到后发 `'e'` → Arduino pin12 脉冲 → **触发 NI 卡 PFI** → DAQ 序列播放 + NI 输出相机触发线 → Arduino interrupt0 →（iXon ARM interrupt1 就绪后）pin13 脉冲 → **相机外部触发拍一张**。
- **软件同步三通道**：①文件交换 `//CONTROLLER/Controller_Share/InfoExchange`（DoExperiment.dat / Done.dat / TalkToCondeTrol.dat / InfoCounter1.dat / anacondata/）；②TCP 双向 socket（Detector 收 10013、发 10025）；③串口硬件握手（'r'/'e'/'c'/'t'，经 Arduino）。
- **暂停机制存在且活跃**：`pauseExperimentChkbx` 勾选 → `frameAcquired` 内 `while pause: processEvents()` 阻塞（L4177-4179）；`Arduino_reset`（L3449-3464）用它暂停后重置 refiller Arduino。旧版"暂停按钮 handler"已注释（L3371-3373）——暂停由勾选框+阻塞循环实现，无专门 handler。
- **实验循环**：Detector 每帧（video 模式）→ `frameAcquired` → 若"trigger experiment"勾选 → `doExperiment`（等 'r' 同步 → 发 'e' → 等帧 → 分析/refill/保存）→ 更新 SuperLoop 计数。实验开始可由 DoExperiment.dat==1（Controller 写）或本机原子数条件触发（checkTriggerCondition）。

---

## 1. 程序全景与主程序选定

### 1.1 目录角色（README.txt + 目录探测）

| 目录/文件 | 角色 |
|---|---|
| `README.txt` | 说明 TheImagingSourceCamera=trapCamera 用（DTK41BU02）；AndorCamera=原子荧光相机；Refiller=原子搬移 |
| `PyCam3_112_KJ_Le.py` | **原子相机主程序（本稿深读对象）**，import `AndorCamera.Andor_iXon_Ultra_Cheng`（L24） |
| `trapCamera_v14_Test.py` | 陷阱相机主程序（§8），import `TheImagingSourceCamera_273`（L58） |
| `AndorCamera/` | Andor SDK 封装：`Andor_iDus_XP4.py`（37KB）、`Andor_iXon_Ultra_Cheng.py`（37KB，被 PyCam3 使用） |
| `AndorCameraZyla/` | Zyla sCMOS SDK3 封装（AndorZyla.py + SDK3.py，备用相机族） |
| `TheImagingSourceCamera(_273)/` | Imaging Source 相机 IC_* 封装（trapCamera 用） |
| `ROIfinder_v17_Le.py` | 原子 ROI 检测（PyCam3 L34 import） |
| `Refiller/Refiller_v17_Cheng.py` | 原子搬移/补充（PyCam3 L29 import） |
| `Optotune/` | 可调焦透镜驱动（PyCam3 L41 import，3 台：荧光/MOT/寻址） |
| `expParams/`、`patterns/`、`traps*` | 配置/图案数据 |

### 1.2 主程序全局常量（`PyCam3_112_KJ_Le.py` L48-59）

| 常量 | 值 | 含义 |
|---|---|---|
| `ARDUINOPORT` | `'COM3'`（L48） | Camera Trigger Arduino 串口 |
| `ARDUINOBAUDRATE` | `115200`（L49） | 同上波特率 |
| `OPTO_PORT_CAM_FLUO/MT/ADD` | `COM7/COM10/COM11`（L52-54） | 3 台 Optotune |
| `IMAGE_DIR` | `'_3D//3d_images//'`（L55） | 3D 图像目录 |
| `DIR_SHARED_SLM` | `'D:\\Detector_Share\\Exchange_SLM'`（L57） | SLM 外部控制共享目录 |
| **`HANDCHECK_FILE`** | `'//CONTROLLER//Controller_Share//InfoExchange'`（L59） | **与 Controller 的文件交换目录**（= Controller `DIR_INFO_EXCHANGE` 的网络路径） |

---

## 2. 主程序结构（GUI / 初始化 / 相机连接）

### 2.1 线程组成

| 线程类 | 行号 | 职责 |
|---|---|---|
| `AnaconThread` | L68-100 | 每 0.5s 轮询 `HANDCHECK_FILE/DoExperiment.dat`，首字段==1 → `value_signal` → `AnaconLaunch` |
| `ExternalComCondetrol` | L101-200 | **TCP 双向通信线程**：receiver socket 绑 Detector IP `192.168.1.13:10013`（L129-131），sender socket 连 Controller `192.168.1.9:10025`（L137-138）；消息 4080 字符切片带 `"sliced"` 标记（L113/L166-170）；收全 → `messageFromCondetrolSignal` |
| `ResetThread` | L205-218 | 后台执行重置函数（UI 不阻塞） |
| `CalibrationThread` | L262+ | 校准序列装载 |
| `RealTimePlot` | L360+ | 实时曲线窗口 |
| `MOT_optimization_Thread` | L434+ | MOT 梯度优化 |
| `CameraThread` | L543-600 | **相机帧循环**：`keepAcquiringImages`（video 模式 `GetNumberNewImages`/`GetImages`；experiment 模式转发 `from_thread_to_frameAcquired`）→ `updateFrame` 信号 → **`frameAcquired`（DirectConnection，L2356）** |

### 2.2 PyCam 主窗口（L605+）

- 布局：上方固定 DockArea（260px）+ 下方 `QTabWidget`（L806-813）；两 tab："Camera & Video & ROI & Refiller"（tab1）+ "Optotune & MOT & Trigger"（tab2）（L818-819）。
- **Trigger 选项 Dock**（L1112-1185）：`triggerExperimentChkbx`（"trigger experiment" 主开关，蓝粗体，L1117-1118）、`triggerButtonGroup` 7 种原子数触发模式（ALL/SOME/ONE/look ONE/NOT ONE/At least/Between，L1124-1138）、`combo_nb_atoms_to_trigger`（ROI 数选择，L1140-1141）、`launchExperimentsBtn`（L1142）。
- 曝光参数：`exposure_video = 0.020`、`exposure_sequence = 0.020`（L660-661，QLineEdit L969-971）；`EM_Gain = 100`（L662）；ROI `hs/he/vs/ve = 1/512/1/512`（L665-668）；EMCCD 开关（L669）；目标温度 `-80`（L670）；`nb_planes` 由 Optotune 平面数决定（L629）。
- 核心对象：`optotune_fluo/MT/ADD`（L628-641）、`refiller = Refiller(parent=self)`（L652）、`roiFinder = ROIfinder(parent=self)`（L653）、`cameraThread`（L672）。
- 信号接线（L740-757）：Calibration 三信号、MOT 三信号、`externalcomCondetrol.messageFromCondetrolSignal → messageFromCondetrolReceived`（L757）、`Anacontek_thread.value_signal → AnaconLaunch`（L626）。
- SuperLoop 镜像状态（Detector 侧也维护 SL 计数，L763-774）：`currentSuperloop/currentIteration/slIterations/totalIterations/list_params_SL`。

### 2.3 相机连接与初始化（startCam，L2110-2288）

```python
# L2114: 打开 Camera Trigger Arduino 串口
self.ser = serial.Serial('COM3', 115200, timeout=0)
# L2221: Andor iXon Ultra 连接
self.cam = Andor_iXon_Ultra_Cheng.AndorIdus()
# 初始化序列（L2236-2282）：
self.cam.SetTemperature(-80); self.cam.SetShutterEx(1,1,50,50,1); self.cam.CoolerON()
self.cam.SetReadMode(4)            # Image mode（L2242）
self.cam.SetFrameTransferMode(0)   # No FT（L2243）
self.cam.SetAcquisitionMode(5)     # Run-till-abort（L2246）
self.cam.SetTriggerMode(1)         # ★ External trigger（L2247）
self.cam.SetKineticCycleTime(0)    # 无 kinetic cycle（L2248）
self.cam.SetEMCCDGain(self.EM_Gain)          # 若 EMCCD（L2257）
self.cam.SetExposureTime(self.exposure_video) # L2265
self.cam.SetImage(hbin,vbin, vs,ve,hs,he)     # ROI（L2267-2274）
self.cam.SetCameraLinkMode(1)      # 相机 link（L2282）
self.startVideo()                  # 立即进入视频模式（L2285）
```

- 关闭：`shutdownCamera`（L2291-2305）= stopVideo + `cam.ShutDown()` + 关闭 ser。

---

## 3. 采集流程

### 3.1 单张/视频采集（CameraThread + startVideo）

- `CameraThread.keepAcquiringImages`（L567-600）：video 模式下轮询 `cam.GetNumberNewImages()`（L570），有新帧 → `GetImages(final_index, final_index)` → reshape(hbin/vbin) → `updateFrame.emit([index, dataArray])`（L592）→ `frameAcquired` 处理。
- `startVideo`（L2307+）：顺带打开 MOT 串口（COM9，L793）、refiller 双 Arduino、Optotune 连接（L2316-2324）。
- `stopVideo`（L2379+）：关视频 + 复位 trigger 勾选。

### 3.2 实验采集（doExperiment，L3979-4125 —— 核心）

```
doExperiment(latestVideoIndex)：
  1) indexOfNewestImageAtTrigger = latestVideoIndex        # L3987（实验前最后视频帧索引）
  2) refiller.arduino_horizontal.VCOoutput(True)          # L3997（打开 MT 电压）
  3) if doSynchronization: 等 'r'（Condetrol ready）       # L4023-4040
       当前时间 > max_time(=now+between_loop_addTime) 则超时继续
       收到 b'r' → flushInput → break
  4) currentTriggerTime = perf_counter()                  # L4046
     self.ser.write(bytearray('e','ascii'))               # L4047 ★发 'e' → Arduino pin12 → 触发 NI 卡
  5) waitForExperimentalFrames(number_of_frames)          # L4050
     = 轮询 cam.GetNumberNewImages() 直到索引推进到
       indexAtTrigger+1+image_number（超时 = exp_length_textfield，L3482/3549-3564）
     每帧等到后 ser.write('t')（L3567，monitor 触发）
     逐 assembly：analyseNewImage(image_number, dump=?)
       （< n_assembly-1：refill 不 dump；最后一个：refill + dump + VCO off，L3576-3610）
  6) 超时则抓图重置相机（L4058-4076）；成功则 grabAllExperimentalFrames（L4081）
  7) roiFinder.analyseExperimentalFrames（每 plane，L4086-4096）
  8) saveFrames（若勾选，L4112-4115）+ roiFinder.appendResultToDataFile（L4106-4109）
  9) updateSuperloop()（L4121）
```

- `grabAllExperimentalFrames`（L3615-3654）：每 plane 按索引 `indexOfNewestImageAtTrigger+1+(i*nb_planes+plane_index)` 抓 initial/assembled/recapture/reference 四类帧（L3642-3650），缺 assembled 用 initial、缺 reference 用背景（注释 L3621-3623）。
- 曝光参数：实验模式切 `exposure_sequence`（frameAcquired L4135）；`GetImages` 数据按 `(height/hbin, width/vbin)` reshape（L3647）。

### 3.3 图像保存

- `saveFrames(name='SL_%d_iter_%d'%(currentSuperloop,currentIteration))`（L3757-3790）：每个 plane 保存 `video_img_plane-N_*.npy`、`diff_img_plane-N_*.npy`、`failure_img_plane-N_*.npy`、`assembled_k_img_plane-N_*.npy`、`recapture_img_plane-N_*.npy`、`reference_img_plane-N_*.npy`（L3763-3790）到 `experimentDirectory`。
- ROI 结果：`roiFinder.appendResultToDataFile(folder=experimentDirectory, currentParameter)`（L4106-4109）。
- 实验目录：Anacon 模式 = `HANDCHECK_FILE/anacondata`（L2067，**即共享 InfoExchange 下**）；普通模式 = `D:/YYYY/MM/DD/<experimentName>`（L2080-2082）。
- `saveExpSeq(filename)`（L3077-3086）：**`shutil.copytree(r'\\CONTROLLER\Control_exp\expParams', filename)`**（L3080-3081）——把 Controller 的 expParams 目录**整体快照**进本次实验目录（可复现性）。

---

## 4. 触发机制（与 DAQ 同步的硬件链）

### 4.1 "Camera Trigger" Arduino 固件（内嵌注释 L2119-2209，Andor_trigger_arduino_v3.ino）

| 引脚/事件 | 行为 |
|---|---|
| interrupt0 = NI-camera trigger（pin2，RISING） | `cameraToFire = true`（L2134-2137） |
| interrupt1 = iXon ARM 输出（pin3，RISING） | `cameraArmed = true`（L2138-2141） |
| `tryTriggerCamera()`（L2143-2154） | 若 cameraToFire && cameraArmed → pin13 HIGH 1ms（**触发 iXon 拍照**） |
| pin6（INPUT，synchro with Condetrol）上升沿 | `Serial.print('r')`（L2181-2185）→ Detector PC 收到 'r' |
| 串口命令 `'e'`(101) | **pin12 HIGH 1ms → 触发 NI 实验序列**（L2194-2199） |
| 串口命令 `'c'`(99) | `cameraToFire = true`（arm 相机，L2201-2205） |
| 串口命令 `'t'`(116) | pin11 HIGH（monitor 触发，L2207-2209） |

### 4.2 完整触发链（一次实验 iteration）

```
Controller（executor.execute_once, executor.py L109-142）
  ├─ StartTask(DO1→DO2→AO)          # NI 任务 armed，等 PFI6/7/0
  └─ synchroArduino.write('r')      # 同步 Arduino → 触发线脉冲
        │
        ▼（硬件线）
Detector "Camera Trigger" Arduino（COM3）pin6 上升沿
  ├─ Serial.print('r') → Detector PC
  └─（NI 相机触发线 → interrupt0 cameraToFire；iXon ARM → interrupt1 cameraArmed）
        │
        ▼
Detector doExperiment（若 doSynchronization，L4023-4040 等 'r'）
  └─ ser.write('e')（L4047）→ Arduino pin12 → NI PFI 触发
        │
        ▼
NI 卡播放 DAQ 序列（µs 级）+ 输出相机触发线 → Arduino interrupt0
  └─ tryTriggerCamera()：cameraToFire && cameraArmed → pin13 脉冲 → iXon 外部触发拍照
        │
        ▼
Detector waitForExperimentalFrames：轮询 GetNumberNewImages 索引推进 → 取帧 → 分析/refill
```

> 注：'r'/'e' 的往返构成**软件+硬件双重同步**——Controller 发 'r' 宣告"即将开始"，Detector 回 'e' 实际触发 NI（Detector 掌握实验节奏的**最终触发权**）；相机拍照由 NI 输出的硬件触发线决定（**曝光与 DAQ 序列硬件对齐**）。这与 t15 结论一致：DAQ 序列、PulseStreamer、相机都是**硬件触发并行**。

### 4.3 Detector 侧触发决策（何时进入实验）

- 主开关：`triggerExperimentChkbx`（"trigger experiment"），`triggerExperimentChkbxClicked`（L3348-3367）置 `aquisition=True` 并启用 pause/MOT 优化；关闭则停。
- 原子数条件：`checkTriggerCondition`（L3377-3431）——7 种模式判断"loaded traps 数"是否满足（如 At least N 原子，L3416-3419），供视频分析循环决定**自动触发**实验。
- 文件触发：`AnaconThread` 轮询 `DoExperiment.dat`==1 → `AnaconLaunch`（L1694-1702）→ applyExpName + 勾选 trigger + `controlDetektor()`（写回 2）。

---

## 5. 暂停机制（Detector 侧）

| 机制 | 位置 | 行为 |
|---|---|---|
| **暂停勾选框 + 阻塞循环（活跃）** | `frameAcquired` L4177-4179 | `while self.pauseExperimentChkbx.isChecked(): QApplication.processEvents()`——**每帧实验完成后、下一帧前**阻塞，直到取消勾选 |
| 旧"暂停按钮 handler" | L3371-3373（已注释） | 原 `pauseExperimentChkbxClicked` 已废弃 |
| **Arduino_reset**（用暂停） | L3449-3464 | `pauseExperimentChkbx.setChecked(True)`（暂停）→ reset 水平/垂直 refiller Arduino → 取消暂停；由 `start_Arduino_reset`（L3438-3447，弹 AlarmWindow + ResetThread）触发 |
| 停止实验 | `triggerExperimentChkbxClicked` 勾选 False（L3357-3362） | `aquisition=False`、pause/MOT 复位 |
| 校准停止 | `stopCalibration`（L3307-3324） | 勾选 False → 停测量；TCP 发 "3"+step |

**结论**：Detector 的"暂停"粒度 = **每帧实验之后**（frameAcquired 末尾的阻塞循环）——与 Controller 侧暂停粒度（iteration 之间，t15 §7.2）在**同一时间层次**（每轮实验/迭代之间），两者可通过同一暂停语义联动。

---

## 6. 实验循环：Detector 如何知道实验开始/结束

### 6.1 开始信号（三通道）

1. **文件**：`DoExperiment.dat` 首字段==1（Controller `controlDetektor` 写，`ControlExp_v20.py` L3002-3005）→ AnaconThread 0.5s 轮询（L84-96）→ `AnaconLaunch`（L1694-1702）自动开实验。
2. **硬件**：'r'（synchro 线上升沿）→ doExperiment 同步等待（L4023-4040）。
3. **本机决策**：原子数触发条件（checkTriggerCondition）在视频分析中自动开实验。

### 6.2 结束信号

- Detector 完成一轮：`updateSuperloop`（L1997+）推进本机 SL 计数；`controlDetektor` 写 `DoExperiment.dat [[2]]`（L1681-1683）＝"本轮结束"。
- Controller 侧对应：`executor` 每迭代结束检查 `TalkToCondeTrol.dat`（`executor.py` L184-202，value 1 → 校准请求 → performMeasurement=False 停线程）；校准进度经 TCP 消息（Detector `messageFromCondetrolReceived` L1656-1674：value 1 = 校准装载完成、2 = 校准序列结束）。
- 自动再触发：`Anaconpretek`（Controller L3008-3015）/`Anacontek`（L3017-3041）读取 `anacondata/data.dat` → FOM 反馈 → 重新 writeSequence+runExperiment（**闭环自动实验**）。

### 6.3 SL/迭代镜像

Controller 通过 `write_info_exchange` 写 `InfoCounter1.dat`（`ControlExp_v20.py` L2832-2861）：Accumulations（nbIterations）、Nb of Loops、各 SL 迭代数、各 SL 参数值序列——Detector 读取以同步自己的 SL 计数（PyCam3 L2779 区域参数表含这些字段）。

---

## 7. 与 Controller 的交互点（全部五类）

| # | 通道 | 方向 | 文件/端口 | 关键行号 |
|---|---|---|---|---|
| 1 | **文件交换** | ↔ | `//CONTROLLER/Controller_Share/InfoExchange`（Detector `HANDCHECK_FILE` L59 = Controller `DIR_INFO_EXCHANGE`） | Detector L59；Controller L22 区域 |
| 1a | `DoExperiment.dat` | C→D（值 1 开实验）/ D→C（值 2 结束） | Controller `controlDetektor` L3002-3005；Detector AnaconThread L68-100 + `controlDetektor` L1681-1683 | — |
| 1b | `Done.dat` | 双向握手 | Controller `controlCondetrol/uncontrolCondetrol` L2997-3000/L2992-2995；Detector `controlCondetrol` L1677-1679 | — |
| 1c | `TalkToCondeTrol.dat` | C 读（校准请求） | Controller `executor.py` L184-202（value 1 → 校准） | Detector 侧由 TCP 消息等价（L1656-1674） |
| 1d | `InfoCounter1.dat` | C→D（实验结构：迭代数/SL 数/参数值） | Controller `write_info_exchange` L2807-2861 | Detector 侧读取（L2779 参数表） |
| 1e | `anacondata/data.dat` | D→C（分析结果/FOM 反馈） | Detector 实验目录 = `HANDCHECK_FILE/anacondata`（L2067）；Controller 读 L3009/L3084-3085/L3132 | **闭环反馈** |
| 1f | `expParams` 快照 | C→D（copytree） | Detector `saveExpSeq` L3077-3086：`copytree('\\\\CONTROLLER\\Control_exp\\expParams', 实验目录)` | 可复现性 |
| 2 | **TCP socket** | ↔ | Detector 收 `192.168.1.13:10013`（L129-131），发往 Controller `192.168.1.9:10025`（L137-138）；消息 4080 切片+"sliced" | `ExternalComCondetrol` L101-200；`messageFromCondetrolReceived` L1639-1674；`writeToCondetrolSignal.emit` L3144/3162/3228/3265/3322（校准状态 1/2/3/4） |
| 3 | **串口硬件握手** | ↔ | Detector COM3 ↔ Camera Trigger Arduino（pin6 synchro、pin12 NI 触发、pin13 相机、pin11 monitor） | L2114；固件注释 L2119-2209；'r' 等 L4035-4040、'e' 发 L4047、't' 发 L3567/L3749 |
| 4 | **同步 Arduino**（Controller 侧） | C→线 | `synchroArduino.write('r')`（`executor.py` L138-142）；Arduino 注释 `ControlExp_v20.py` L1009-1023（"receives message from Condetrol ... sends trigger pulse to another Arduino (CAMERA TRIGGER box)"） | 硬件触发链 |
| 5 | **NI 相机触发线** | 线→D | NI 输出 → Arduino interrupt0（L2173）→ pin13 → iXon 外部触发 | 曝光与 DAQ 序列硬件对齐 |

---

## 8. trapCamera_v14_Test.py（陷阱相机，简述）

- 角色：陷阱晶格成像相机（Imaging Source DTK41BU02，`TheImagingSourceCamera_273.IC_ImagingControl`，L58），与 PyCam3 独立运行。
- 机制：`CameraThread` 轮询 + `cam.send_trigger()` 硬件触发（L167-168/L561-562）；曝光默认 10（L505/L963-964）；`enable_trigger(True)`（L523）。
- 周边：refiller 垂直/水平 Arduino（L643-644）、Optotune MT（L734）、equalization 强度线程（L189+）。
- 与原子相机关系：**独立程序、独立相机**，不参与 PyCam3 的触发链；与 Controller 的耦合弱于原子相机（主要经 Refiller 搬移原子）。

---

## 9. 对 GUI/系统方案的含义（衔接 t15/t20）

1. **"原子相机与时序控制强耦合"的实锤**：相机曝光由 **NI 硬件触发线**决定（§4.2 触发链），Detector 侧 `doExperiment` 掌握实验节奏的最终触发权（'e' 命令）。Controller 新 GUI 若加"运行控制"，必须理解：**Detector 可能在 Controller 的 Start 之外自动触发实验**（原子数条件/DoExperiment.dat），两者是协同关系而非主从关系。
2. **暂停语义对齐**：Detector 暂停粒度 = 每帧实验后（L4177-4179）；Controller 暂停粒度应同为 iteration 之间（t15 §7.2）——新 GUI 的 TimingControlBar 暂停应**只暂停 Controller 侧**（performMeasurement 式标志），Detector 侧由用户在其界面操作；除非做文件级联动（DoExperiment.dat 值），否则不要假设跨程序同步暂停。
3. **进度显示的真实含义**：Controller 的 iteration/SL 进度与 Detector 的 currentSuperloop/currentIteration 镜像（§6.3）——新 GUI 进度条对应的是"Controller 侧序列循环"，实际一轮实验 = Controller 序列 + Detector 拍照+分析+refill 的全链路时长（`between_loop_addTime` 是 Detector 侧的同步等待上限，L4025）。
4. **交互文件是双写共享资源**：DoExperiment.dat/Done.dat 是两程序互写的握手文件——新 GUI 若重构存档路径（A 稿 M5 实验档案化）须保持 `//CONTROLLER/Controller_Share/InfoExchange` 兼容，否则 Detector 断联。
5. **expParams 快照**：Detector 每次实验 `copytree` Controller 的 expParams（L3080-3081）——**新版若改 expParams 结构（如 A 稿"参数存档"），必须保证 copytree 仍可复制出 Detector 需要的全部文件**（selected_rois_list.npy 等，L3086）。

---

## 10. 引用索引

| 事实 | 位置（PyCam3_112_KJ_Le.py，除注明外） |
|---|---|
| HANDCHECK_FILE / ARDUINOPORT / OPTO 端口 | L48-59 |
| AnaconThread（DoExperiment.dat 轮询） | L68-100 |
| ExternalComCondetrol（TCP 10013/10025） | L101-200 |
| CameraThread 帧循环 | L543-600 |
| PyCam 窗口/tab/对象装配 | L605-672, L740-819 |
| Trigger 选项 Dock | L1112-1185 |
| messageFromCondetrolReceived（校准 TCP） | L1639-1674 |
| controlCondetrol/controlDetektor（Done/DoExperiment 写） | L1677-1683 |
| Anacontek/AnaconLaunch | L1686-1702 |
| applyExpName（anacondata 目录） | L2061-2093 |
| startCam + Camera Trigger Arduino 固件注释 | L2110-2288（固件 L2119-2209） |
| shutdownCamera | L2291-2305 |
| saveExpSeq（expParams copytree） | L3077-3086 |
| dummyLaunchExperiment（旧触发） | L3095-3099 |
| triggerExperimentChkbxClicked / checkTriggerCondition | L3348-3367 / L3377-3431 |
| start_Arduino_reset / Arduino_reset（暂停+重置） | L3438-3464 |
| waitForExperimentalFrames | L3466-3613 |
| grabAllExperimentalFrames | L3615-3654 |
| saveFrames（npy 保存） | L3757-3790 |
| doExperiment（'r' 等待 / 'e' 触发 / 等帧 / 分析） | L3979-4125 |
| frameAcquired（主处理 + **暂停阻塞循环 L4177-4179**） | L4127-4233 |
| updateFrame→frameAcquired 连接 | L2356 |
| main() | L4429-4469 |
| Controller 侧 write_info_exchange（InfoCounter1.dat） | `main/ControlExp_v20.py` L2807-2861 |
| Controller 侧 DoExperiment/Done.dat 写 | L2992-3005 |
| Controller 侧 Anacontek/anacondata 读 | L3008-3041 |
| Controller 侧 TalkToCondeTrol.dat 读（校准请求） | `experiment/executor.py` L184-202 |
| Controller 侧同步 Arduino 'r' | `experiment/executor.py` L138-142 |
| Controller 侧同步 Arduino 注释（触发链） | `main/ControlExp_v20.py` L1009-1023 |
| trapCamera 主程序 | `trapCamera_v14_Test.py` L58/L167-168/L505/L523/L561-562 |

*本稿为只读研读，未修改任何源代码。*
