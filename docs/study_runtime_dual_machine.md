# 双机时序控制理解 v2（Controller + Detector）

> 任务：t30（c2）｜作者：t15（study_experiment_runtime）+ t24（detector_main_program）同源作者 chenlab-flash-v2
> 性质：**只读融合研读，未改任何代码**；全部论断标注 `文件:行号`（Controller 侧路径前缀省略；Detector 侧 `PyCam3_112_KJ_Le.py` 省略为 `PyCam3`）。
> 输入：`study_experiment_runtime.md`（t15，Controller 单机 6 级时间层次）+ det1-det6 六份 Detector 研读（`detector_inventory` / `detector_main_program` / `detector_comm_protocol` / `detector_camera_timing` / `detector_intensity_camera` / `detector_feedback_roi`）+ `detector_summary.md`。
> 定位：把时序控制理解从"Controller 单机"升级为"**双机协同**"——Controller（CondeTrol）跑 DAQ 序列与参数扫描，Detector（Detektor）跑相机采集、原子检测与 Refiller 搬移；二者经 'r'/'e' 硬件握手、TCP、文件交换三通道互锁。

---

## 0. TL;DR（一句话版）

**每一次实验周期 = 一次双机互锁握手**：Controller `executor` 每迭代 arm NI 任务并发 `'r'`（executor L138-142）→ 同步 Arduino 10ms TTL → Detector 触发盒 pin6 → 'r' 到 Detector PC → Detector `doExperiment` 读 'r' 后发 `'e'`（PyCam3 L4047）→ 触发盒 pin12 → **NI PFI 触发 DAQ 序列** → DAQ 播放期间 NI 相机触发线 → 触发盒 interrupt0 →（iXon ARM 就绪）pin13 → **iXon 外部触发曝光** → Detector 等帧（waitForExperimentalFrames）→ 分析/Refiller/保存 → 下一帧再等下一个 'r'。**Detector 掌握 NI 序列的最终触发权**（Controller 只宣告"就绪"），且 Detector 可在 Start 之外自主触发（原子数条件/DoExperiment.dat）。暂停语义不对称：Controller 的 stopExperiment 是 iteration 级协作式退出（丢当前 iteration）；Detector 的 pauseExperimentChkbx 是"每帧实验后阻塞"（不丢数据，Controller 不知情）。

---

## 1. 双机协同时序图（t15 6 级层次 × Detector 环节）

### 1.1 时间层次升级版（t15 §1.1 叠加 Detector）

| 级 | 名称 | 粒度 | 归属 | 证据 |
|---|---|---|---|---|
| L0 | Schlag/PulseStreamer ns 序列 | 1 ns | Controller 侧（PulseStreamer 硬件触发并行，t15 §1.1） | `pulsestreamer/sequence.py` L54 |
| L1 | DAQ DO sample | time_resolution µs（默认 1 µs = 1 MHz） | Controller 侧 NI | `ControlExp_v20.py` L2346 |
| L2 | DAO step | duration[step] µs | Controller 侧 | L2691-2693 |
| L3 | **DAQ 序列（一次 burst）** | sampPerSeqDO×tr µs（例 400.6 ms） | Controller 侧 NI | L2342 |
| **L3.5** | **相机曝光（iXon）** | `exposure_sequence`（默认 0.020 s）+ 读出 | **Detector 侧**（硬件触发，与 DAQ burst 有固定相对位置） | PyCam3 L661/L2247；触发链见 §1.2 |
| **L4** | **双机周期（一次迭代 = DAQ burst + 相机帧 + 分析 + Refiller）** | max(Controller 迭代, Detector 实验周期) | **双机互锁** | executor L89-204 × PyCam3 L3979-4125 |
| L5 | SuperLoop step | 一轮 config + execute_once | Controller 侧 | `scheduler.py` L229-263 |
| L6 | SuperLoop | 嵌套扫描 | Controller 侧 | `scheduler.py` L187-218 |

> **关键修正（对 t15）**：t15 的 L4"iteration"只含 Controller 的 burst 重复；双机视角下**一次 iteration 的实际时长 = DAQ burst + 相机曝光 + 帧读出 + ROI 分析 + Refiller 搬移**——Detector 环节（尤其 Refiller，数十~数百 ms）往往**支配周期速率**，Controller 的 `'r'` 在 Detector 未就绪时会滞留串口缓冲、由 `ser.flushInput()`（PyCam3 L4039）在下一周期清理——**双机按周期重同步、允许漂移**。

### 1.2 完整触发链（含时序位置，ASCII）

```
Controller 线程（scheduler → executor.execute_once，executor.py L89-204）
│
├─[iter k] StartTask×3（DO1/DO2/AO armed，等 PFI6/7/0）          L109-111
├─ 写 'r'（synchroArduino）                                       L138-142
│    └─(串口 COM)─► 同步 Arduino（Synchronization_trigger_Arduino.ino）
│                    case 114 → pin5 HIGH 10ms TTL（ControlExp L1008-1042 注释）
│                      └─(硬件线)─► Detector 触发盒（Andor_trigger_arduino_v3.ino）
│                                     pin6 上升沿 → Serial.print('r')（PyCam3 L2181-2185）
│                                                       └─► Detector PC 收到 'r'
├─ 等 are_alldevices_ready + 轮询 IsTaskDone×3                    L128, L148-158
│    ▲                                                         DAQ burst 播放中（µs 级）
│    │ 'e'（PyCam3 L4047）─► 触发盒 pin12（"output going to the NI-card"，PyCam3 L2169）
│    │      └─► NI PFI 触发 ──► DAQ 序列播放
│    │                            └─► NI 相机触发线 ──► 触发盒 interrupt0（L2173）
│    │                                  cameraToFire=true；iXon ARM → interrupt1（L2174）
│    │                                  cameraArmed=true
│    │                                  (cameraToFire && cameraArmed) → pin13 1ms（L2143-2154）
│    │                                    └─► iXon 外部触发曝光（SetTriggerMode(1) L2247）
│    │                                         曝光时长 = exposure_sequence（默认 20ms，L661）
│    └─ 帧入相机内存 ──► GetNumberNewImages 索引推进
├─ IsTaskDone 全 True → StopTask×3                                L163-166
├─ iter_done → GUI 进度条                                          L172-174
├─ FeedbackLoop.check_and_apply（反馈系数应用，feedback.py L42-67）
└─ 下一 iter（回到 StartTask，重新等 'r' 往返）

Detector 主循环（CameraThread → frameAcquired，PyCam3 L4127-4233）
│
├─ 视频帧 → frameAcquired（updateFrame DirectConnection，L2356）
├─ [triggerExperimentChkbx 勾选] doExperiment(latestVideoIndex)   L3979-4125
│    ├─ doSynchronization：等 'r'（超时 = between_loop_addTime 文本框，L4023-4040）
│    ├─ 发 'e' ──► 上面 NI 触发                                       L4047
│    ├─ waitForExperimentalFrames(n_frames)                       L3466-3613
│    │    for image_number in 0..n_frames-1：  # initial / assembled... / recapture
│    │      轮询 GetNumberNewImages 至 索引 >= trigger+1+image_number（超时=exp_length）
│    │      ser.write('t')（monitor 触发）                          L3567
│    │      analyseNewImage（Refiller 搬原子：非末次不 dump，末次 dump+VCO off，L3576-3610）
│    ├─ grabAllExperimentalFrames（取 initial/assembled/recapture/reference）L3615-3654
│    ├─ roiFinder.analyseExperimentalFrames（每 plane）             L4086-4096
│    ├─ saveFrames（npy）+ appendResultToDataFile（anacondata）     L4112-4115, L4106-4109
│    ├─ updateSuperloop                                           L4121
│    └─ ◄══ PAUSE 点：while pauseExperimentChkbx: processEvents  ══► L4177-4179
├─ 原子检测 getAtomsPresenceFromVideo（更新 loaded_traps/阈值/显示） L4192-4202
└─ 下一帧 → 下一 doExperiment（等下一个 'r'）
```

### 1.3 相机四类帧（initial/assembled/recapture/reference）的时间位置

| 帧 | 索引 | 语义 | 时序位置 |
|---|---|---|---|
| initial | trigger+1+plane（image_number=0） | 搬移前初始原子图像 | 曝光完成、帧到达后立即抓（grabAllExperimentalFrames L3642-3650） |
| assembled_n | trigger+1+n·nb_planes+plane | 第 n 次搬移后组装图像 | 每轮 analyseNewImage/refill 之后（waitForExperimentalFrames 内逐帧，L3576-3610） |
| recapture | 最后一帧 | 再捕获图像 | 全部组装后 |
| reference | 条件保存（take_exp_ref_frame_chkbx） | 参考帧 | 同批抓取（L3786-3790） |

> **与 iteration 的关系**：**一个 Detector 实验周期（n_frames 帧 + 分析 + Refiller）对应 Controller 一个 iteration**（一次 'r'→'e' 握手）。n_frames 由 `number_of_frames_in_experiment`（L774）与 `nb_planes`（Optotune 平面数）决定；每个 plane 一套四类帧。Detector **不感知 SuperLoop 结构**（只看 iteration 边界），其 SL 计数由 `InfoCounter1.dat` 镜像（det3 §2 表）。

---

## 2. 暂停语义升级（双机不对称）

### 2.1 两个暂停机制对照（det3 §4.5/§4.6 权威核实）

| 维度 | Controller `stopExperiment` | Detector `pauseExperimentChkbx` |
|---|---|---|
| 入口 | Controller GUI 停止按钮（`ControlExp_v20.py` L3244） | Detector GUI 复选框（`PyCam3` L1119，红色粗体；L1186 handler 已注释=纯标志位） |
| 生效点 | `performMeasurement=False` → scheduler/executor 循环检查点协作式退出（`scheduler.py` L183/188/226/238；executor L148/168） | `frameAcquired` 内 doExperiment 返回后 `while isChecked(): processEvents()` 死等（PyCam3 L4177-4179） |
| 粒度 | **iteration 级**（丢当前 iteration，burst 中途 StopTask 中止） | **每帧实验后**（不丢数据，下一帧开始前阻塞） |
| 另一端知情？ | Detector 不知情（'r' 停止发送） | **Controller 完全不知情**（继续按节奏发 'r'，Detector 端 flushInput 清理 L4039） |
| 校准暂停（另一类） | — | `Calibration_Thread.pause_calibration` 死等（L3168-3174 等），由 TCP value=1/2 解除（L1664/1673） |

### 2.2 双机协同语义（新版 GUI 暂停键的设计依据）

- **现状无跨机暂停**：TCP 协议**没有 pause/resume 类消息**（det3 §1.5 grep 全无）；文件通道也无暂停文件。两机暂停各自独立。
- **双机暂停的合理对齐**：Detector 的"每帧实验后"（L4177-4179）与 Controller 的"iteration 间"（executor StopTask 后、下一 StartTask 前，L163-166→L109）是**同一时间窗口**（一次双机周期之间）——新版暂停键应落在这个**周期边界**，实现"本周期播完即停、不丢数据、双机一致"：
  - Controller 侧：`pause_requested` 标志插在 executor L163-166 之后（复用 t15 §7.2 的 iteration 级软暂停检查点）；
  - Detector 侧：**需扩展协议**——通过 TCP 新增 `"5\tpause"` / `"6\tresume"`（消息 1/2/3/4 已占用，det3 §1.4）或文件 `Pause.dat`，让 Detector 侧 pauseExperimentChkbx 自动勾选（语义="在下一帧实验后暂停"）。
- **暂停时双机各自状态**（若仅单侧暂停）：
  - 仅 Detector 暂停：Controller 继续发 'r'（其 iteration 照跑，DAQ burst 正常）；Detector 主循环卡在 processEvents（帧继续采集但不消费、'r' 被 flush）；**重新继续后 Detector 从下一帧的 doExperiment 接上**——Controller 侧多跑了若干个 iteration（丢同步但无数据损坏）。
  - 仅 Controller 停止：'r' 停发；Detector 下一次 doExperiment 等 'r' 超时（between_loop_addTime）后仍发 'e'（若无同步超时处理则可能空转一轮）——实际上 Detector 侧 `doSynchronization` 超时后**继续往下走**（L4028-4042 只打印不中止），会发 'e' 触发一轮空 DAQ。

> **给新版 GUI 的结论**：暂停键 = 双机联动（Controller 停 iteration + 通知 Detector 勾选 pause），落点 = 周期边界；单侧暂停会造成"一侧空转"的语义，需在 UI 上明示双机状态。

---

## 3. 反馈闭环时序（Pixel_perfect → Controller → AWG）

### 3.1 完整链路（det6 §3.1 权威）

```
[Detector 侧] Pixel_perfect_v12_RM.py（独立 GUI）
  LeCroy 示波器（10.117.48.152）C1 测 addressing 强度（L823-855）
    → 有效性校验（<0.2×或 >2.0×VPDtarget / 饱和 / 点数不足 → 无效，L834-850）
    → autoFeedbackIntensity 计算系数（arcsin 校正，L913-955）
    → writeToCondetrolSignal.emit("feedbackAmplitudeAddressingAWG"+value)（L945-951）
      └─(TCP)─► ExternalComCondetrol 切片发送 10.117.48.32:10085（L359-372）
[Controller 侧]
  messageFromPixelPerfectReceived（ControlExp_v20 L1485-1502）
    → coeff_feedback_amplitude_addressing_PhotoDiode = value；bool=...=True
  下一实验迭代末：
    executor.execute_once → FeedbackLoop.check_and_apply（feedback.py L42-67）
      if bool: coeff → emit_amp → updateAmplitudeAddressingAWG_signal.emit()；bool 复位
    → GUI updateAmplitudeAddressingAWG（ControlExp L1094-1101）
    → AWG visa 写 "C1:WVDT AMPL,{amp},WAVEDATA,{data}"（newAWG_control_AOM_addressing_Le_1 L848-872；限幅 1.0/0.35）
```

### 3.2 时序位置与延迟

- **位置**：应用点在 executor **迭代末**（StopTask 后、下一 StartTask 前，feedback.py 由 executor L178 调用）——不阻塞 DAQ 主路径。
- **延迟组成**：①测量周期（autoFeedbackTimerIntensity 分钟级定时器，Pixel_perfect L892-898）；②TCP 传输（4080 切片，消息小→单包 <1ms + 40ms 槽位）；③**等待下一次迭代末应用**（1 个双机周期，含 Detector 分析/refill 时长）。
- **结论**：反馈是"慢闭环"（分钟级测量 × 周期级应用），**不影响实验节奏**（异步消费 bool flag）；sim 模式 FeedbackLoop 为 stub no-op（feedback.py L49-51）。
- **GUI 含义**（det6 §5.2）：新版需"反馈状态面板"（coeff/bool/时间戳 + 手动触发 + 消息留痕），数据源 = ExpControl 的 coeff/bool 属性（可并入 DeviceStatus）。

---

## 4. 通信开销对实验节奏的影响（det3 全核实）

| 通道 | 机制 | 同步/异步 | 开销 | 对节奏的影响 |
|---|---|---|---|---|
| **串口 'r'→'e' 握手** | Controller 写 'r'（executor L138-142，阻塞写 <1ms）→ Arduino TTL 10ms → Detector 读 'r'（L4035-4040，**同步等待**直到超时 between_loop_addTime）→ Detector 写 'e'（L4047）→ NI PFI | **同步（节奏关键路径）** | 'r' 写 <1ms + TTL 10ms + Detector 轮询延迟 + 'e' <1ms；超时上限 = between_loop_addTime（默认 0.5s，L715） | **决定迭代节奏**：Detector 未及时响应 → Controller 的 DAQ burst 不触发（'e' 未发）→ 周期拉长；Detector 忙 → 'r' 滞留串口缓冲 → 下周期 flushInput 清理（L4039） |
| **串口 't'（monitor）** | 每帧后写（L3567/L3749） | 异步（写后不等） | <1ms | 无 |
| **TCP 10013/10025** | ExternalComCondetrol/Detektor 独立 QThread 循环（PyCam3 L101-201；ControlExp L287-385）；4080 切片 + **40ms/片**（L171） | **异步**（不阻塞实验路径） | 校准消息小 → 单包；大消息 N×40ms | 只承载校准握手（1/2/3/4）——对正常实验节奏**零影响**；断线自动重连（receiver_initialized 复位，L192-197） |
| **文件轮询 DoExperiment.dat** | AnaconThread 每 **0.5s** 轮询（PyCam3 L84-96） | 异步 | 0.5s 粒度 | 启动/再触发实验的**最大 0.5s 延迟**（Anacon 自动实验链路） |
| **文件 InfoCounter1.dat** | Controller writeSequence 时写（L2807-2861）；Detector loadCounterInfoFile 读（L1908-1909） | 异步 | — | 实验结构同步（SL 计数镜像），非实时 |
| **文件 anacondata/data.dat** | Detector 追加写（ROIfinder_v18_wt L2555-2584）；Controller 读+算 FOM+**删除**（L3080-3134） | 异步（FOM 反馈闭环） | 秒级 | anacon 自适应优化，与主实验节奏解耦 |
| **文件 expParams copytree** | Detector saveExpSeq 每次实验 `copytree('\\\\CONTROLLER\\Control_exp\\expParams', 实验目录)`（L3077-3086） | 同步（实验开始前） | 目录拷贝（小文件，百 ms 级） | 实验目录创建时一次性开销 |

**结论**：**节奏关键路径 = 'r'→'e' 硬件握手 + 相机曝光/读出 + ROI 分析 + Refiller 搬移**；TCP/文件通道全部异步、不阻塞。双机周期速率 ≈ max(Controller burst, Detector 实验周期)，实际由 Detector 侧支配（分析 ~8-9ms/72 ROI（PyCam3 L4188 注释）+ Refiller 搬移数十~数百 ms）。

---

## 5. 实验生命周期双机视图（状态机）

### 5.1 状态机

```
[Controller]                                                [Detector]
Idle ──Write(writeSequence)──► Ready                      Video（无 trigger）
  │  Start(runExperiment L2886)                              │ triggerExperimentChkbx 勾选（L3348-3367）
  ▼                                                          ▼
Running: scheduler._run_superloop                        Triggered（aquisition=True；pause 使能 L3355）
  │ per SL step:                                          │ 每帧 frameAcquired（L4127）
  │  oneSLIteration/rewrite/config                        │  doExperiment（L3979）：
  │  execute_once:                                        │    wait_r → send_e → wait_frames
  │    for iter:                                          │      → analyseNewImage/refill（L3576-3610）
  │      StartTask×3 → 'r' ◄═握手═► Detector 'e' → NI      │    → grabFrames → analyseExperimentalFrames
  │      poll IsTaskDone → StopTask                       │    → saveFrames + data.dat（L4106-4115）
  │      iter_done → FeedbackLoop                         │    → updateSuperloop（L4121）
  │  ◄── pause_requested?（新）──► 扩展协议 pause 消息      │  ┌─ PAUSE：while pauseChkbx（L4177-4179）
  │                                                       │  └─ 帧后原子检测（L4192）
  │  SL 完成 → emit_complete_SL                            │
  ▼                                                       │（Detector 可自主触发：DoExperiment.dat==1
Done（done() L3251 恢复按钮）                              │  → AnaconLaunch L1694-1702；原子数条件 L3377）
  Stop: performMeasurement=False（L3249）                  │  Stop：勾选 trigger 关（L3357-3362）
                                                          ▼
                                                    回到 Video / 继续 Triggered
```

### 5.2 一次实验生命周期（文件级握手，det3 §2）

```
Controller Start：
  write_info_exchange → InfoCounter1.dat（迭代/SL 结构，L2807-2861）
  [Anacon 模式] controlDetektor → DoExperiment.dat=1（L3002-3005）
    ──► Detector AnaconThread 0.5s 轮询 → AnaconLaunch（L1694-1702）
         applyExpName（anacondata 目录 = InfoExchange/anacondata，L2067）
         trigger 勾选 → controlDetektor → DoExperiment.dat=2（L1681-1683）
Detector 每轮实验：
  appendResultToDataFile（anacondata/data.dat 追加，L4106-4109 + ROIfinder L2555-2584）
    ──► Controller AnaconData/AnaconFOM（L3080-3126）：读 data.dat → FOM → fom.txt（给 RedCRAB）
         AnaconDelete 删除 data.dat（L3128-3134）→ 下一轮 Detector 重写
Controller 校准（TCP 通道）：
  Detector 发 "4"/"1"（L3162/L3144）→ Controller calibrationStart（L1471）
  Controller 加载完 → "1"（WindowCalibrations L219）→ Detector triggerNextCalibration（L3239）
  Detector 完成单次 → "2"（L3265）→ Controller loadCalibration；全套完 → "3"（L3322）→ stopCalibration
```

---

## 6. 对 GUI 方案的含义升级（双机感知）

### 6.1 时序控件（TimingControlBar）升级

| 控件 | 单机版（A 稿 §4.1） | 双机升级 |
|---|---|---|
| 进度 | iteration/SL 进度条（复用 emit_iter_done/emit_update_SL） | 不变；**标注当前进度是"Controller 侧序列进度"，实际一轮 = 双机周期**（含 Detector 曝光+分析+refill） |
| 开始/停止 | runExperiment/stopExperiment | 不变（停止 = performMeasurement=False） |
| **暂停/继续** | 软暂停 = iteration 级检查点（t15 §7.2） | **双机联动暂停**：Controller 侧 pause_requested（executor L163-166 后）+ **扩展 TCP 消息**（新增值，如 "5"/"6"=pause/resume，det3 §1.5 建议）→ Detector pauseExperimentChkbx 自动勾选；语义 = "本周期播完即停、双机一致、不丢数据" |
| 触发计数 | — | **新增 'r' 触发计数**（每次 iteration 一次，L138-142）+ 握手超时指示（between_loop_addTime 超时） |
| 相机窗口标注 | — | 时序图上 'r' tick + TTL 10ms 后画灰色"相机曝光"区（det4 §8.3 建议；曝光时长 = exposure_sequence） |

### 6.2 Detector 状态面板（新增，数据源 = det3 §8 方案）

| 显示项 | 数据源 | 可行性 |
|---|---|---|
| Detector 连接灯（绿/红/灰） | Controller `ExternalComDetektor.receiver_initialized/sender_initialized`（ControlExp L325-342） | ✅ 已有 |
| 校准进度 current/total | messageFromDetektorSignal 解析（L1459-1482） | ✅ 已有 |
| Detector 暂停状态 | **需扩展协议**（TCP pause 消息确认回执）或文件 | ⚠️ 需 Detector 配合（外部程序） |
| 相机曝光/帧计数 | **无现成数据源**——需扩展 TCP 查询消息（det4 §8.2 方案 B/C） | ⚠️ 需 Detector 配合 |
| 反馈系数 coeff/bool | ExpControl 属性（L849-853）+ FeedbackLoop | ✅ 已有（det6 §5.2） |

### 6.3 存档/协议兼容红线（双机强约束）

1. **InfoExchange 路径不变**：`//CONTROLLER/Controller_Share/InfoExchange`（Detector HANDCHECK_FILE L59 = Controller DIR_INFO_EXCHANGE）——新版若重构存档（A 稿 M5 实验档案化）必须保持该共享盘兼容（det3 §2 全表）。
2. **expParams copytree 硬依赖**：Detector 每次实验 `copytree('\\\\CONTROLLER\\Control_exp\\expParams', ...)`（L3077-3086）——新版改 expParams 结构须保证拷贝后 Detector 可用（selected_rois_list.npy 等）。
3. **TCP 消息扩展需双机同步升级**：新增 pause/resume/状态查询消息时，Controller 与 Detector 版本必须配对（协议 4080 切片 + "sliced" 不变，det3 §1.1）。
4. **'r'/'e' 硬件链不动**：黑盒纪律——新 GUI 不碰同步 Arduino/触发盒/NI PFI 接线；仅消费 'r' 发送计数与握手状态做显示。

### 6.4 对 A/B 稿的修正清单

| A/B 稿原表述 | 双机修正 |
|---|---|
| A 稿 §4.1 "暂停=软暂停、scheduler 循环检查点" | 落点应为 executor L163-166 后（iteration 间）+ **Detector 联动**（§2.2）；单侧暂停语义须明示 |
| A 稿 §1.3 时序页三区 | 辅助显示图区增加"Detector 状态"子区（§6.2）与相机曝光窗口标注（§6.1） |
| A 稿 §8 P3"sim 实时数据通道" | sim 需**双机模拟**：'r'→'e' 握手 stub + DoExperiment.dat 文件模拟 + TCP 消息模拟（参考 sim_bootstrap 模式）；否则 sim 下无法验证双机节奏 |
| B 稿 §4.4 "暂停不做（架构风险）" | 双机证据表明暂停价值更高（Detector 侧已有 pause 先例 L4177-4179）；风险可控方案见 §2.2 |
| 两稿均未提 | **Detector 自主触发**（原子数/DoExperiment.dat）——运行控制 UI 需区分"Controller 发起"与"Detector 发起"两种实验来源 |

---

## 7. 引用索引（双机事实源速查）

| 事实 | Controller 侧 | Detector 侧 |
|---|---|---|
| 'r' 发送 | `experiment/executor.py` L138-142 | 接收：`PyCam3_112_KJ_Le.py` L4023-4040 |
| 同步 Arduino 固件 | `main/ControlExp_v20.py` L1008-1042（注释） | 触发盒固件：PyCam3 L2119-2209 |
| 'e' 发送（NI 触发） | NI PFI 触发链 | PyCam3 L4047 + L2194-2199（pin12） |
| 相机外部触发 | — | PyCam3 L2247（SetTriggerMode(1)）、L2143-2154（pin13） |
| iteration 循环 | executor L89-204 | waitForExperimentalFrames L3466-3613 |
| 暂停 | ControlExp L3244（stopExperiment） | PyCam3 L1119/L4177-4179（pauseExperimentChkbx） |
| 校准暂停 | — | PyCam3 L3168-3174（pause_calibration） |
| TCP 10025/10013 | ControlExp L287-385 | PyCam3 L101-201 |
| TCP 消息 1/2/3/4 | ControlExp L1459-1482 | PyCam3 L3144/3162/3228/3265/3322 |
| DoExperiment.dat | ControlExp L3002-3005 | PyCam3 L68-98（轮询）/L1681-1683（写 2） |
| Done.dat | ControlExp L2992-3000 | PyCam3 L1677-1679 |
| InfoCounter1.dat | ControlExp L2807-2861 | PyCam3 L1908-1909 |
| anacondata/data.dat | ControlExp L3080-3134 | ROIfinder_v18_wt L2555-2584 |
| expParams copytree | expParams 目录（write_info_exchange 同源） | PyCam3 L3077-3086 |
| 反馈闭环 | ControlExp L1485-1502 + feedback.py L42-67 + AWG L848-872 | Pixel_perfect_v12_RM L823-955/L359-372 |
| 相机四类帧 | — | PyCam3 L3615-3654/L3576-3610 |
| Refiller 搬原子 | — | PyCam3 L3576-3610（analyseNewImage） |
| 原子检测 | — | PyCam3 L4192-4202 |
| 相机曝光参数 | — | PyCam3 L660-661/L969-971（exposure_video/sequence） |

*本稿为只读融合研读，未修改任何源代码。*
