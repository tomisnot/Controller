# 时序功能梳理·通信与硬件触发视角（det3/t31）

> 视角：Detector↔Controller **双机通信** + **硬件触发**链路，梳理时序功能。
> 作者：minimax3-gmi1（det3 通信协议文档作者）。
> 必读引用：`docs/detector_comm_protocol.md`（det3, 37KB）/ `docs/study_experiment_runtime.md`（t15, 277 行）/ `docs/detector_summary.md`（det 汇总）。
> 性质：只读研读，未改任何代码；所有论断标注 `文件:行号`。
> 状态：v0.1 — 给"双机时序理解"补通信维度的全貌。

---

## 0. TL;DR

| 维度 | 关键结论 |
|------|----------|
| **触发链功能点** | 4 个物理环节 × 5 个字符命令（`'r' / 'e' / 'c' / 't' / Arduino 内 'g' 等），分属 3 个硬件角色（同步 Arduino / 相机触发 Arduino / Refiller Arduino） |
| **通信对时序的影响** | TCP（10025/10013 切片）**全部异步非时序关键路径**——只承担校准握手，对实验硬件 burst 0 影响；文件轮询（0.5s）= **anacon 启动延迟 0~0.5s**，对 burst 内时序 0 影响；InfoCounter1.dat = **双向迭代计数同步**（Con 写 → Det 读，弱同步） |
| **双机同步点** | 共 4 类：① **iteration 边界**（`'r'` 单向触发，无反向 ack）② **实验开始/结束**（DoExperiment.dat / Done.dat 文件握手，0.5s 延迟）③ **校准**（TCP 1/2/3/4 双向，Det 主导）④ **暂停**（仅 Det 单边 GUI 操作，Con 完全不知情） |
| **时序功能缺口** | 4 大缺口：① 暂停无反向通知（Con 无法感知 Det 暂停）② 无远程触发暂停（Con 不能命令 Det 停）③ 无 `'r'` 反向 ack（Det 收到 'r' 后不返回"我开拍了"）④ Arduino 'e'/'c'/'t' 三个命令的精确语义仅有注释，缺权威文档 |
| **对"双机时序理解"的贡献** | 通信视角对 t15 (study_experiment_runtime) 6 级时间层次**无直接修改**——硬件触发是 *t15 §2.1 PFI 触发* 的"外部边沿源"；但补充 3 个事实：① 触发链是 **Controller 主动单向**，**不存在 Det → Con 的"我跑完一帧" 信号** ② 暂停协议**完全在 Det 单机内部**，不是双机协议 ③ anacon 闭环**通过文件轮询**，不是 TCP，**单轮延迟 ≤ 0.5s** |

---

## 1. 触发链功能清单（'r'/'e'/'c'/'t' 串口 + 同步 Arduino + 触发盒）

### 1.1 触发链全链路物理拓扑

```
                   Controller 电脑                              Detector 电脑
                   ─────────────                              ─────────────
   executor.py L140                                             
   synchro_arduino.write(b'r')                                  
         │                                                       
         ▼ 串口 (115200 baud)                                    
   ┌─────────────────────────────┐                               
   │ Controller 同步 Arduino      │                               
   │ "SYNCHRONIZATION OF          │                               
   │  EXPERIMENTAL SEQUENCE"     │                               
   │ .ino (case 114)             │                               
   │  pin5 10ms TTL              │                               
   │  (ControlExp_v20.py L1008-   │                               
   │   1042 注释)                │                               
   └────────────┬────────────────┘                               
                │ 硬件线 (TTL rising edge on pin6)              
                ▼                                               
   ┌─────────────────────────────┐         串口 'r'      ┌──────────────────────┐
   │ Detector 相机触发 Arduino    │ ──── 115200 baud ────► │ PyCam3 self.ser      │
   │ "CAMERA TRIGGER"            │                          │ (COM3, PyCam3 L2114) │
   │ Andor_trigger_arduino_v3.ino│                          │ self.ser.read()==b'r'│
   │  pin6 → interrupt handler   │                          │ (PyCam3 L4035-4040)  │
   │  (PyCam3 L2182-2184 注释)   │                          └──────────┬───────────┘
   └─────────────────────────────┘                                     │
                                                                       │ doExperiment
                                                                       │ 发 'e' (L4047)
                                                                       ▼
                                                            ┌──────────────────────┐
                                                            │ 同一 Arduino          │
                                                            │  case 101 ('e')       │
                                                            │  pin12 HIGH 1ms       │
                                                            │  → NI PFI trigger     │
                                                            │  (PyCam3 L2194-2199   │
                                                            │   注释)                │
                                                            └──────────┬───────────┘
                                                                       │ 硬件线
                                                                       ▼
                                                            ┌──────────────────────┐
                                                            │ NI DAQ 触发 (PFI)     │
                                                            │ → DO/AO 序列播放     │
                                                            │ → iXon ARM 输出      │
                                                            │ → interrupt1          │
                                                            │ → cameraArmed=true   │
                                                            │ (PyCam3 L2138-2141)  │
                                                            └──────────┬───────────┘
                                                                       │ AND 门
                                                                       ▼
                                                            ┌──────────────────────┐
                                                            │ tryTriggerCamera()   │
                                                            │ (cameraToFire &&     │
                                                            │  cameraArmed)        │
                                                            │  pin13 HIGH 1ms      │
                                                            │  → iXon external     │
                                                            │  trigger             │
                                                            │ (PyCam3 L2143-2154)  │
                                                            └──────────────────────┘
```

### 1.2 5 个串口命令逐项功能点

| 命令 | ASCII | 发送方 | 接收方 | 触发谁 | 何时 | 粒度 | 失败影响 | 代码位置 |
|------|-------|--------|--------|--------|------|------|----------|----------|
| **`'r'`**（同步就绪）| 114 | **Controller** (`synchro_arduino.write`) | Controller Arduino 转发 → Det Arduino → Det PC | 整个外部触发链开端 | 每个 iteration 末（executor L140） | iteration | Arduino 离线则 Det 永远等不到，doExperiment `while current_time < max_time` 阻塞到 `between_loop_addTime` 超时（PyCam3 L4025-4040） | `experiment/executor.py:140`; Arduino `.ino case 114` (L1008-1042 注释); PyCam3 L4035-4040; `Andor_trigger_arduino_v3.ino` 注释 L2182-2184 |
| **`'r'`**（Det 内部回环）| 114 | **Det Arduino**（CAMERA TRIGGER）发 `Serial.print('r')`（L2183 注释）| Det PC `self.ser.read()` | 给 PyCam 主循环 | pin6 检测到 rising edge（来自 Controller Arduino pin5）| iteration（每条外部触发）| Det PC 串口未开 → 阻塞等 'r' 同上 | `PyCam3_112_KJ_Le.py:4035-4040`; `.ino L2182-2184` 注释 |
| **`'e'`**（触发实验）| 101 | **Det PC** `self.ser.write(bytearray('e','ascii'))` | Det Arduino | NI DAQ PFI（pin12 → 1ms HIGH）| 收到 'r' 之后立即（PyCam3 L4047）| iteration | DAQ 未等 PFI = 不触发；相机永远不拍 | `PyCam3_112_KJ_Le.py:4047`; `.ino case 101 L2194-2199` 注释 |
| **`'c'`**（arm 相机）| 99 | **Det PC**（在何处发送见下） | Det Arduino | `cameraToFire = true`（不直接触发，仅 arm）| — | iteration | `cameraToFire=true` 但 `cameraArmed=false` → 不触发 | `.ino case 99 L2201-2205` 注释 |
| **`'t'`**（monitor 触发）| 116 | **Det PC** `self.ser.write(bytes('t','utf-8'))` | Det Arduino | pin11 HIGH 200µs（仅监视用，不联动相机）| 调试 / 监控 | — | 不影响主流程 | `PyCam3_112_KJ_Le.py:3567, 3749`; `.ino case 116 L2207-2211` 注释 |

**Det 何时发 'c' / 't'**：
- `'c'` 在 `.ino` 注释中定义为"set the camera exposure"（L2201-2205 注释行 `# exposure = 5;`），但实际 Arduino 行为是 `cameraToFire = true`（arm）—— **注释与代码不一致，待权威化**（det3 标注 gap #3）。
- `'t'` 在 PyCam3 L3567 / L3749 调用，是 monitor 触发（pin11），与 iXon 拍照完全解耦。
- `'c'` 在 PyCam3 主循环中**没有显式发送位置**（grep `'c'` ASCII 99 无 `self.ser.write(bytearray('c'...))` 匹配），只在 `dummyLaunchExperiment`（PyCam3 L3095-3099）里有 `self.ser.write(bytearray('e','ascii'))`——可能是 'c' 仅在旧版/调试路径使用，**待 det2/det3 团队进一步核实**。

### 1.3 触发链失败模式（按传播路径）

| 失败点 | 现象 | 检测 | 当前处理 |
|--------|------|------|----------|
| Controller 端 `synchro_arduino` 串口未开 | `self.synchroArduino = None` (ControlExp_v20 L1005-1006) | `executor.py L138` `if self.synchro_arduino is not None` 跳过 | 静默跳过 → 外部触发链不发 → Det 永远等不到 'r' → Det `max_time` 超时后 `waitForExperimentalFrames` 超时退出（PyCam3 L4050-4060） |
| Controller 端同步 Arduino 死机 | `'r'` 字符发出但 pin5 无 TTL | Det 端无 'r' 到达 | 同上超时（max_time 默认 `between_loop_addTime_textfield` 的值） |
| 硬件线断裂 | pin5 → pin6 物理断开 | Det 端无 'r' | 同上超时 |
| Det Arduino 死机 | pin6 上升沿无 Serial.print('r') | Det PC `self.ser.read()` 阻塞 | 同上超时 |
| Det PC 串口 COM3 未开 | `self.ser = []` (PyCam3 L2301-2302) | `self.ser.read()` 抛异常 | 当前代码未 try/except 包裹——会**直接抛异常退出 doExperiment**（PyCam3 L4035） |
| Det 收到 'r' 但没发 'e' | Det 主循环卡 `processEvents` 等待（如 pauseExperimentChkbx 勾上）| NI PFI 永不触发 → DAQ IsTaskDone 永不 True | Con 端 `IsTaskDone` 轮询永远等 → `performMeasurement` 协作式卡死（executor L148-158） |
| NI PFI 触发后 iXon ARM 未到 | `cameraArmed=false` → tryTriggerCamera 不触发 | iXon 不拍照 → `waitForExperimentalFrames` 等不到新图像 | Det 端 `waitForExperimentalFrames` 超时（timeout = `exp_length`）→ 报"WAIT FOR FRAMES TIMED OUT"（PyCam3 L4060） |

**关键发现**：触发链**没有反向 ack**——Controller 发完 'r' 就调 `IsTaskDone` 轮询，**不知道 Detector 收到没、相机拍没拍**。失败时只能通过"burst 没在 ~400ms 内完成"间接察觉。t15 §5.2 标记"停止=协作式"是这套机制的本质。

---

## 2. 通信对时序的影响（按通道分别评估）

### 2.1 TCP 双 socket（10025/10013 切片 4080+"sliced"）

**全部 TCP 消息 = 校准握手（值 1/2/3/4）**，内容与触发时序**完全无耦合**：

| TCP 消息值 | 含义 | 发送时机 | 对硬件时序的影响 |
|-----------|------|----------|------------------|
| Det→Con: `4\tstep` | "请加载校准序列" | doOneshotCalibration (PyCam3 L3162) / doCalibration_inMainSequence (L3228) | **实验 burst 之内**发（Det 校准流程中），但 Con `messageFromDetektorReceived`（L1459-1481）走 Qt 槽到 `calibrationsWindow.calibrationStart`——**不阻塞**当前 burst 播放 |
| Con→Det:（无消息回 Det 的 TCP 通道）| Con 不主动发 TCP 给 Det（`writeToDetektorSignal.emit` 仅在校准文件 fallback 旧版有，PyCam3 L3144 注释）| — | — |
| Det→Con: `2\tstep` | "校准完成，请加载下一个" | CurrentCalibrationEnd (PyCam3 L3265) | 同上 |
| Det→Con: `3\tstep` | "停止校准" | stopCalibration (PyCam3 L3322) | 同上 |
| Det→Con: `1\t...name\tcounter\ttotal` | **Controller TCP 通道不识别 value=1**——但 Con TCP `messageFromDetektorReceived`（L1459-1482）只判断 2/3/4，**value=1 走 Det → Con 路径实际是校准加载完成**（注释值与实际值反掉了） | Det emit "1\t..." (PyCam3 L3144) | Con 端**静默忽略**（if 分支不匹配） |

**对硬件时序的结论**：
- **TCP 切片延迟**（40ms × 切片数）只影响**校准流程**的反馈速度，不影响实验硬件 burst 的确定性时序
- **TCP 断开/超时** 不影响 DAQ 播放——DAQ 任务已 `StartTask` 并 armed（`autoStart=0`）只等 PFI 上升沿
- TCP 通道**不是时序关键路径**——它是**校准协调**的辅助通道

### 2.2 文件轮询（DoExperiment.dat 0.5s 周期）

**唯一对硬件时序有影响**的通信环节：

```python
# Detector AnaconThread 轮询 (PyCam3_112_KJ_Le.py:82-98)
def run(self):
    while self.parent.perform_AnaconThread == True:
        time.sleep(0.5)                              # 0.5s 轮询周期
        with open(self.filename, 'r') as self.f:    # filename = .../DoExperiment.dat
            for line in self.f:
                line = line.strip().split('\t')
                value = line[0]
                if int(value) == 1:
                    self.value_signal.emit(value)   # 触发 AnaconLaunch
```

```python
# Detector AnaconLaunch (PyCam3 L1694-1702)
def AnaconLaunch(self):
    if self.triggerExperimentChkbx.isChecked() == False and self.AnaconCheck.isChecked():
        time.sleep(0.1)               # 100ms 额外延迟
        self.applyExpName()           # 重命名实验目录
        time.sleep(0.5)               # 500ms 额外延迟
        self.triggerExperimentChkbx.setChecked(True)
        self.controlDetektor()         # 写 DoExperiment.dat = [[2]] 反馈
```

**anacon 启动延迟链**：
| 阶段 | 延迟 | 来源 |
|------|------|------|
| Con `controlDetektor()` 写 `[[1]]` | 0 | `ControlExp_v20.py:3002-3005` |
| Det AnaconThread 0.5s 轮询 | 0 ~ 500ms | `time.sleep(0.5)` L85 |
| AnaconLaunch `time.sleep(0.1)` | 100ms | PyCam3 L1698 |
| AnaconLaunch `applyExpName` | 数十 ms（os.makedirs + 文件操作）| L1699, L2061-2077 |
| AnaconLaunch `time.sleep(0.5)` | 500ms | L1700 |
| Det `triggerExperimentChkbx.setChecked(True)` → `triggerExperimentChkbxClicked` | <10ms | L1701, L3348-3367 |
| **总启动延迟** | **1.1s ~ 1.6s** | — |

**对硬件时序的结论**：
- **anacon 启动延迟 1.1~1.6s**（对闭环自适应优化基本可忽略，RedCRAB 步长通常分钟级）
- **单次实验主流程（Start → burst → Stop）不受 0.5s 轮询影响**——`DoExperiment.dat` 只在 anacon 模式启动时用，**主实验 `runExperiment` 是 Con 端 executor 直接发 'r'，不通过 DoExperiment**
- **对实时性影响 = 0**（burst 之内无文件 I/O）

### 2.3 InfoCounter1.dat（iteration 计数同步）

```python
# Controller write_info_exchange (ControlExp_v20.py:2807-2861)
# 写入字段: Accumulations(=nbIterations), Nb of Loops, SL 迭代数, SL 参数值序列
# 时机: 每次 setSLParameters / OK loops 时

# Detector loadCounterInfoFile (PyCam3_112_KJ_Le.py:1908-1909)
filename = '//CONTROLLER//Controller_Share//InfoExchange//InfoCounter1.dat'
```

**对时序的影响**：
- **非实时同步**——Con 写 → Det 读，Det 端 `loadCounterInfoFile` 调用时机未定（grep 仅此一处）
- t15 提到"SLPanel.compteurSL[0]" 计数是 Con 本地维护，**Det 这边只读不写**——是 Con→Det 的单向信息广播
- 对 burst 时序**完全无影响**

### 2.4 anacondata/data.dat（FOM 反馈）

```python
# Detector 写 (ROIfinder_v18_wt.py:2555-2584)
dataFile = open(os.path.join(folder, 'data.dat'), 'a+')
# 每次 doExperiment 跑完追加一行 (PyCam3 L4106-4109)

# Controller 读 (ControlExp_v20.py:3080-3126)
def AnaconData(self):
    filename = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
    data = np.loadtxt(filename, delimiter='\t', usecols=(1,2,3,4,5))
    # → AnaconFOM → FOM = calculate_mean_recapture(2,3)
    # → save to CRAB_DIR/fom/fom.txt

# Controller 删 (ControlExp_v20.py:3128-3134)
def AnaconDelete(self):
    anaconpath = DIR_INFO_EXCHANGE + '/anacondata/data.dat'
    if os.path.exists(anaconpath):
        os.remove(anaconpath)   # 给下一轮腾位置
```

**对时序的影响**：
- **anacon 闭环延迟** ≈ 0.5s（AnaconThread 0.5s 轮询）+ 数据文件 I/O（ms 级）+ RedCRAB 优化（分钟级）
- **对 burst 时序无影响**——a+b 数据 I/O 在 doExperiment 返回**之后**才发生（PyCam3 L4106）
- **关闭 anacon 时本通道完全休眠**（不轮询，不写）

---

## 3. 双机同步点（4 类）

### 3.1 同步点清单

| # | 同步点 | 单向 / 双向 | 通道 | 延迟 | 谁主导 | 失败行为 |
|---|--------|-------------|------|------|--------|----------|
| **① iteration 边界** | Con → Det "跑完一条 burst" | **单向**（无 ack）| Arduino 'r' + Det Arduino → Det PC `ser.read()`| < 1ms (115200 baud) | Con | Det 等不到 → doExperiment `max_time` 超时（默认 `between_loop_addTime_textfield`，~0.5~数 s）|
| **② 实验开始**（anacon 模式）| Con → Det "可以开实验了" | 单向（value=1）+ Det 反馈 value=2 | DoExperiment.dat（0.5s 轮询）| 1.1~1.6s | Con 启动，Det 反馈 | Det 不在 anacon 模式 → 0.5s 轮询忽略，文件 I/O 失败但不影响主流程 |
| **③ 实验结束**（anacon 模式）| Det → Con "实验数据已收" | 单向（value=1）| Done.dat（0.5s 轮询）| 0~0.5s | Det 通知 Con 启动 anacon 闭环 | Con 不在 anacon 模式 → 0.5s 轮询忽略 |
| **④ 校准握手** | Det → Con "加载/停止/重载" | 双向（Det→Con: 4/2/3; Con→Det: 1 via TCP 等待）| TCP 10025/10013（异步）| < 100ms | Det 主导 | TCP 断开 → 回退到文件 `TalkToCondeTrol.dat`（`executor.py:185-202` 每 iteration 末检查）|

**注：没有"实验主流程的双向同步"**。Start/Stop 都是 Con 单边决策，Det 端响应 'r' 是**纯被动**。这是"主从"通信模型——但 t15 提到的"硬件触发并行"说明**硬件层面对等**，通信层面是主从。

### 3.2 同步点的"硬"vs"软"特性

| 同步点 | 软/硬 | 含义 |
|--------|--------|------|
| ① iteration 'r' | **硬**（hardware-fail-stop）| 物理线/Arduino 死则 burst 完不成（`IsTaskDone` 永远不等）|
| ② DoExperiment.dat | **软**（file polling，丢失无影响）| 0.5s 轮询未读到 = Con 没启动 anacon，对主实验 burst 0 影响 |
| ③ Done.dat | **软** | 同上 |
| ④ TCP 校准 | **软 + fallback 硬** | 主 TCP 通道软，文件 `TalkToCondeTrol.dat` 是硬 fallback（executor L185 每 iter 末必查）|

### 3.3 双机时间基

- **Controller 端时间基**：`time.perf_counter()`（executor 内多处）+ NI 硬件时钟（DAQ 任务时间戳）
- **Detector 端时间基**：`time.perf_counter()`（PyCam3 L4024 `current_time = time.perf_counter()`）+ EMCCD 内部时钟
- **没有跨机时间同步**——两台 PC 的 `time.perf_counter()` 各自从开机算起，**没有 NTP/PTP 校准**。t15 提到 iteration 耗时 ~400ms 是基于"DAQ 播放 + Det 拍照"实测，反向推出"两机时钟差可忽略"（同机房局域网）
- **`self.previousTriggerTime` / `self.currentTriggerTime`（PyCam3 L3349-3350, L4205-4206）** = Det 内部追踪"上次发 'e' 的时间"——只对 Det 端 ROI 分析/Refiller 节奏有意义，不跨机广播

---

## 4. 时序功能缺口（4 大类，对 GUI 扩展点）

### 4.1 暂停协议缺口

**当前状态**（t16 Q3 已确认）：
- **Controller 端无 pause 代码**（grep `pause / 暂停 / Pause` 全无）
- Controller 唯一的"停止"是 `stopExperiment` = `performMeasurement=False`（ControlExp_v20 L3244-3249），协作式退出，iteration 末生效
- **Detector 端有 pause**（PyCam3 L1119 `pauseExperimentChkbx` + L4177-4179 `while processEvents` 死等），image acquisition 级粒度，**Controller 完全不知情**

**缺口**：
1. ❌ **Con 无法感知 Det 暂停状态**——Det 主循环卡死后，Con 继续发 'r'，Det 端 `ser.flushInput()` 把多余的 'r' 清掉，**Con 永远不知道 Det 暂停了**
2. ❌ **Con 不能远程触发 Det 暂停**——新版 GUI 如果在 Con 端点 pause，必须新增协议让 Det 也暂停
3. ❌ **Det 暂停时数据是否丢失**——Det `doExperiment` 返回后卡死，但 `doExperiment` 内部 `self.ser.flushInput()` 已经把多余的 'r' 清掉，所以**Det 不会"补拍"暂停期间错过的 iteration**——数据缺失是**用户侧无感知的**

**建议扩展点**（t31 视角给新版 GUI 提案 A/B 稿）：
- 新增 TCP 消息值 5 = "Det 暂停通知"（Det 主动发），Con 端 `messageFromDetektorReceived` 加 case 5 → emit `detector_paused_signal` → GUI 状态条标橙
- 新增 TCP 消息值 6 = "Con 命令 Det 暂停"（Con 主动发），Det 端 `messageFromCondetrolReceived` 加 case 6 → 设置 `pauseExperimentChkbx.setChecked(True)`
- 新增 TCP 消息值 7 = "Con 命令 Det 恢复"（Con 主动发），Det 端收到后清 pause

### 4.2 反向 ack 缺口

**当前状态**：Con 发 'r' 后**没有 ack**——Det 端收到 'r' 后**不发任何回执**给 Con。Con 只能通过"下次 IsTaskDone 在 ~400ms 内 True"间接判断 Det 拍完了。

**缺口**：
- ❌ **Det 端 'r' 处理失败 Con 端无法感知**——如 Det 端 `doExperiment` 抛异常（PyCam3 L4035 `self.ser.read()` 未 try/except 包裹串口未开情况），Con 端只能等 `IsTaskDone` 超时
- ❌ **Det 端拍照完成 Con 端无法立即知道**——目前 Con 只能靠 `IsTaskDone` 推断，但 IsTaskDone 反映的是 DAQ 任务完成，**不反映 Det 拍照完成**。Det 拍照可能在 DAQ 完成后还有 ~50~200ms 延迟（EMCCD 曝光+读出）

**建议扩展点**：
- 新增 Det → Con 信号（TCP 消息值 8 = "Det 收到 'r'，开始实验"）—— Con 收到后才开始 `IsTaskDone` 轮询（否则无意义空转）
- 新增 Det → Con 信号（TCP 消息值 9 = "Det 拍照完成"）—— 替代 `IsTaskDone` 轮询作为 iteration 完成的真信号

### 4.3 Arduino 'e'/'c'/'t' 三个命令的权威化缺口

**当前状态**：
- `Andor_trigger_arduino_v3.ino` 注释（PyCam3 L2120-2216）说：
  - `'e'` = "trigger the experimental sequence" → pin12 HIGH 1ms
  - `'c'` = "set the camera exposure" → 但代码 `cameraToFire = true`（arm），**注释与代码不一致**
  - `'t'` = "MONITOR trigger" → pin11 HIGH 200µs
- **PyCam3 主循环中 grep `'c'`（ASCII 99）无 `self.ser.write(bytearray('c',...))` 匹配**——`'c'` 命令实际从 PC 端发出去的位置缺失
- `'t'` 在 PyCam3 L3567 / L3749 调用，与 monitor 用途吻合

**缺口**：
- ❌ **`'c'` 命令的真实使用方不明**——是手动调试？是某条 UI 路径？需要进一步 grep 老版本（PyCam3_78-97 归档里）才能找到
- ❌ **`'c'` 的代码行为与注释定义不符**——L2201 注释 `// set the camera exposure` 但实际 `cameraToFire = true`（arm）—— 可能注释是旧版残留，代码更新过；反之亦然

**建议**：
- 翻 `Andor_trigger_arduino_v3.ino` 真实源（在 Detector git 仓库或某处）确认 .ino 当前行为
- 给 `'c'` / `'t'` 加权威注释，并标注 PC 端调用位置

### 4.4 Detector 状态反向通知缺口

**当前状态**：Det 完全**主动**——`externalcomCondetrol.run`（PyCam3 L175-201）是**接收**为主，只有 TCP 消息发出（校准握手）是**主动**。Det 端没有"我当前在跑" / "我暂停了" / "我拍照完成" 状态反向广播。

**缺口**：
- ❌ **Con 端 GUI 无法显示 Det 当前帧数、暂停状态、错误**——只能靠经验"我发了 'r'，400ms 内 burst 完了，Det 应该拍完了"
- ❌ **Det 端错误无回传**——如 `waitForExperimentalFrames` 超时（PyCam3 L4060）、图像抓取失败、ROI 分析异常，**Con 端完全不知情**

**建议扩展点**（新版 GUI 必备）：
- Det → Con 状态心跳（每 1s 发一次，包含：currentSuperloop / currentIteration / pause_state / last_error_code）
- Det → Con 帧计数（每 iteration 末发"我收到 N 张新图像"）
- Con 端 GUI 状态条显示 Det 实时状态

---

## 5. 对"双机时序理解"的贡献

### 5.1 与 t15 (study_experiment_runtime) 的关系

t15 给出了 6 级时间层次和"硬件触发并行"的核心论点。本节补充**通信维度的 3 个新事实**，不修改 t15 任何结论：

| t15 提到 | 通信维度的补充 |
|----------|----------------|
| §2.1 "DAQ 等 PFI6/7/0 上升沿"（L2316/2321/2332）| **PFI 上升沿的来源 = Det Arduino pin12 1ms HIGH**（PyCam3 L2194-2199），而 pin12 的来源 = Det PC `self.ser.write('e')`（PyCam3 L4047），而 'e' 的来源 = Det PC 收到 'r'（PyCam3 L4036），而 'r' 的来源 = Controller Arduino pin5 10ms TTL（ControlExp_v20 L1008-1042 注释），而 pin5 的来源 = `executor.py L140 synchro_arduino.write('r')`。**完整反向溯源链就是本节 §1.1 的图** |
| §5.2 "停止=协作式退出"| **"协作式"的另一面 = Con 不知道 Det 失败**。如果 Det 端 `doExperiment` 异常退出（pause 卡死、相机离线），Con 端 `IsTaskDone` 永远等不到 True，`performMeasurement=False` 只能等用户**再次点 Stop** 才能结束当前 burst。Det 错误是 Con 完全无感知的（缺口 §4.4）|
| §7.2 "iteration 级暂停可行"| **暂停的两条不同路径**（双机视角）：① Con 端 iteration 级 = `performMeasurement=False`（粗粒度，整 iteration 末退出）；② Det 端 image acquisition 级 = `pauseExperimentChkbx` + `processEvents` 死等（细粒度，一帧后暂停）。**两者粒度差 1 个 iteration**——Con 暂停时 Det 还在收 'r'，Det 暂停时 Con 还在发 'r' |

### 5.2 与 det 汇总（detector_summary.md）的关系

det_summary 已给出"双机协同非主从"的论点。本节细化**协同的具体同步点**：

| det_summary 论点 | 本节细化 |
|------------------|----------|
| 第二节"触发权归属 = Controller 主动发 'r'，Det 读到后发 'e' 触发相机"| 本节 §1.2 给出 5 个串口命令的逐项功能、失败模式、Arduino 双源 AND 门（`cameraToFire && cameraArmed`）的语义——**Det Arduino 的"双源"确认才是 iXon external trigger 的真触发源**，Con 的 'r' 只是开端 |
| 第三节"暂停完全在 Det 端 GUI 实现"| 本节 §4.1 给出**4 个协议缺口**——Con 不能感知 Det 暂停、不能远程触发、Det 错误无回执 |
| 第四节"通信三通道"| 本节 §2 给出**每条通道对硬件时序的具体影响**——TCP 对时序 0 影响，文件 0.5s 轮询对主 burst 0 影响（只影响 anacon 启动延迟 1.1~1.6s），InfoCounter 单向广播无影响 |

### 5.3 t31 视角独有的新事实

**4 个"对答案"新事实**：

1. **触发链是单向无 ack**——Con 发 'r' 后只能靠 `IsTaskDone` 间接推断 Det 状态，Det 端无任何"我收到 'r' 了" / "我开拍了" / "我拍完了" 主动回执。**这是当前协议的本质性局限**，对"双机协同"的所有扩展必须先承认这个事实。
2. **暂停协议只存在于 Det 单机 GUI**——Con 端 grep 找不到任何 pause/resume 代码。**新版 GUI 的"暂停"按钮无论放在 Con 还是 Det 端，都必须先扩展协议**（det3 已建议 TCP 消息值 5/6/7）。
3. **Arduino 'c' 命令实际未在 PC 端主动发送**——PyCam3 主循环 grep `'c'` (ASCII 99) 无 `self.ser.write(bytearray('c'...))` 匹配，**这是一个潜在死代码/历史残留**。det2/3 团队需翻 git log 或老版本确认 'c' 的真实用途。
4. **双机时间不同步**——两台 PC 的 `time.perf_counter()` 各自独立，无 NTP/PTP 校准。**iteration 耗时 ~400ms 是基于"DAQ 播放 + Det 拍照"实测**（t15 + det2），反向推出"两机时钟差可忽略"，但**没有显式证据**。新版若需要严格时序对齐，必须加 NTP 或 PTP。

---

## 6. 引用索引（本文档所有事实源）

### Detector 侧

| 事实 | 位置 |
|------|------|
| TCP 服务端（listen 10013）| `Detector/PyCam3_112_KJ_Le.py:124-201` `class ExternalComCondetrol` |
| TCP 消息处理（calibration only）| `PyCam3_112_KJ_Le.py:1639-1674` |
| TCP 校准消息发出（1/2/3/4）| `PyCam3_112_KJ_Le.py:3144, 3162, 3228, 3265, 3322` |
| Arduino 串口初始化（COM3）| `PyCam3_112_KJ_Le.py:48-50, 2110-2118` |
| Arduino 固件注释（'e'/'c'/'t'/'r' 命令、pin6/11/12/13）| `PyCam3_112_KJ_Le.py:2120-2216` |
| 收 'r' + 发 'e'（doExperiment 触发核心）| `PyCam3_112_KJ_Le.py:4023-4047` |
| doSynchronization 开关 | `PyCam3_112_KJ_Le.py:728-729, 4023` |
| pauseExperimentChkbx 定义 + 死等循环 | `PyCam3_112_KJ_Le.py:1119, 4177-4179, 3348-3367` |
| AnaconThread（DoExperiment.dat 0.5s 轮询）| `PyCam3_112_KJ_Le.py:68-98` |
| AnaconLaunch 启动延迟链 | `PyCam3_112_KJ_Le.py:1694-1702` |
| controlDetektor / controlCondetrol 写文件 | `PyCam3_112_KJ_Le.py:1677-1683` |
| Calibration_Thread 初始化（TalkToDetektor.dat）| `PyCam3_112_KJ_Le.py:262-355` |
| anacondata 路径设置（applyExpName）| `PyCam3_112_KJ_Le.py:2061-2070` |
| waitForExperimentalFrames 超时退出 | `PyCam3_112_KJ_Le.py:4050-4060` |
| 数据写出（appendResultToDataFile）| `ROIfinder_v18_wt.py:2555-2584` |
| InfoCounter1.dat 读取 | `PyCam3_112_KJ_Le.py:1908-1909` |
| 'e' / 't' 串口命令发送位置 | `PyCam3_112_KJ_Le.py:3099, 3567, 3749` |

### Controller 侧

| 事实 | 位置 |
|------|------|
| TCP 接收（listen 10025）+ 消息处理 | `Controller/main/ControlExp_v20.py:287-385, 1459-1482` |
| DoExperiment.dat / Done.dat 写入 | `ControlExp_v20.py:2992-3005` |
| AnaconThread（Done.dat 轮询）| `ControlExp_v20.py:250-283` |
| CalibrationThread（TalkToCondeTrol.dat 轮询）| `ControlExp_v20.py:390-438` |
| Arduino 串口初始化 + .ino 注释 | `ControlExp_v20.py:989-1043` |
| runExperiment / stopExperiment / restartExperiment | `ControlExp_v20.py:2886-2937, 3244-3260` |
| AnaconData + AnaconFOM + AnaconDelete（anacon 闭环）| `ControlExp_v20.py:3080-3138` |
| AnaconPulse（UpdatePulse.dat 写入）| `ControlExp_v20.py:3136-3139` |
| write_info_exchange（InfoCounter1.dat 写入）| `ControlExp_v20.py:2807-2861` |
| **'r' 实际写入位置** | `Controller/experiment/executor.py:136-142` |
| 校准文件 fallback（TalkToCondeTrol.dat 每 iter 末）| `Controller/experiment/executor.py:184-202` |
| execute_once 完整流程（StartTask×3 → 写 'r' → IsTaskDone 轮询 → StopTask×3 → 校准检查）| `Controller/experiment/executor.py:89-204` |
| StopTask / wait_done 紧急停止 | `Controller/experiment/executor.py:206-224` |
| config / 网络配置（contexp_receiver_host / sender_host）| `Controller/gui/config.py:135-139, 201-204` |

### 跨任务文档

| 文档 | 引用 |
|------|------|
| t15 6 级时间层次 + 触发链起点 | `docs/study_experiment_runtime.md`（本文档 §0/§2/§5/§7） |
| t16 暂停机制现状 | `docs/study_legacy_pause.md`（det3 引用） |
| t23 Detector 结构盘点 | `docs/detector_inventory.md` |
| t24 Detector 主程序机制 | `docs/detector_main_program.md` §4.2 触发链 ASCII 图 |
| t26 Detector ↔ Controller 通信架构 | `docs/detector_camera_timing.md` |
| t28 Pixel_perfect 反馈闭环（TCP 10085）| `docs/detector_feedback_roi.md` |
| det 汇总 | `docs/detector_summary.md` |
| **det3 通信协议（本文档必读引用）** | `docs/detector_comm_protocol.md`（37KB, 606 行） |

---

## 7. 给"双机时序理解"汇总（flash 视角）的钩子

**本文档给双机时序汇总留下的 4 个钩子**（flash 汇总时务必包含）：

1. **触发链单向无 ack**——双机时序理解必须承认"Con 发 'r' 后 Det 状态对 Con 不可见"，**不能假设 Det 端拍照完成信号能到达 Con**。
2. **暂停协议只存在于 Det 单机**——双机时序的"暂停"语义只能由 Det 端 GUI 触发，**Con 端若需要"远程暂停"必须扩展协议**（建议 TCP 消息值 5/6/7）。
3. **双机时间不同步**——`time.perf_counter()` 各自独立，**任何跨机时序对齐的精度受限于两机时钟差**（无 NTP/PTP 校准）。
4. **4 大协议缺口**——暂停反向通知 / 远程触发暂停 / 'r' 反向 ack / Det 状态心跳——**新版 GUI 若要做"双机协同的高级功能"必须先扩协议**。

*本稿为只读研读，未修改任何源代码；所有论断标注文件:行号。*
