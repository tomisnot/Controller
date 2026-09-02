# 实验运行逻辑与时间层次研读（Q2 对答案）

> 任务：t15（s1）｜性质：**只读研读，未改任何代码**；本稿是给用户"对答案"的，全部论断标注 `文件:行号`。
> 用户批评起点：*"DOA（NI DAQ 时序）是 ms/us 量级，Schlag Box 是 ns 量级，'Schlag Box 控制的范围放到 DOA 里就是一个小格'——团队此前根本没读懂，方案建立在错误理解上。"*
> 本文目标：把实验软件**真实**的运行逻辑与时间层次讲准，并给出对 GUI 方案（A/B 稿）的修正含义。

---

## 0. TL;DR（先直接回答用户四问）

| 问题 | 答案（详细论证见对应节） |
|---|---|
| **1. 时间层次模型** | 共 6 级：Schlag/PulseStreamer **ns 级**（1 ns 分辨率）⊂ DAO step **µs 级**（1 个 DO sample = time_resolution µs）⊂ DAQ 单条序列（整周期，µs→百 ms）⊂ iteration（同序列重复 N 次）⊂ SuperLoop step（配置+执行一轮）⊂ SuperLoop（嵌套扫描）。**"一个 DAO step 内 PulseStreamer 跑一条 ns 级 Sequence"**：用户这句话在**时间尺度上成立**（Schlag 序列时长 ≪ 一个 DAO step 时长，见 §6 换算），但**运行时不是软件嵌套**——两者都是硬件触发并行播放（§5.3）。**外层 = DAQ µs 级周期（coarse frame），内层 = PulseStreamer ns 级细节（fine detail）**。 |
| **2. 实验执行流程** | 点 Start → 主线程 `runExperiment()` 置 `performMeasurement=True` → 启动 `runExperimentThread` → `scheduler.run()`（SuperLoop 状态机）→ 每步 `oneSLIteration`(参数更新) + `rewrite_tasks`(重写 NI buffer) + `configInstru`(bridge 设仪器) + `configDelayGenerator` + `executor.execute_once()`（内层迭代循环：StartTask×3 → Arduino 'r' → 等就绪 → 轮询 IsTaskDone → StopTask×3）→ 完成后线程退出（§5 ASCII 图）。 |
| **3. step 与 iteration 的关系** | `nbSteps` = DAO 表格列数（默认 21），每列一个时长 cell（µs）→ `sample_per_step_table`（每 step 的 DO/AO 采样数 = 时长//time_resolution 或 //2tr）→ 整条序列 = `sampPerSeqDO` 个 DO sample（1 MHz）连成**一个 finite burst**。`nbIterations` = 这条 burst 重复次数（execute_once 内层循环）。SuperLoop = 参数扫描外层，每层一步执行一轮 execute_once（§3 公式与 §5 调用链）。 |
| **4. 对 GUI 方案的含义** | ①DAO step 表编辑（µs→ms 粒度）与 Schlag ns 序列编辑是**两个不同时间粒度的编辑器**，各自独立编辑区 + **各自独立时间轴视图**，绝不能合并成"一张图"（尺度差 ~10³）；组合视图只能做"DAO 周期图 + Schlag 窗口以'放大镜'方式嵌入某 cell"（§7.1）。②暂停/继续的**最小粒度 = iteration**（burst 之间，executor L164-166 StopTask 之后是天然检查点）；DAO step 级暂停**不可能**（step 在硬件 burst 内部）；SuperLoop step 级暂停 = execute_once 之间（§7.2）。③**sim GUI 缺口**：sim 模式点 Start 目前只走 100 ms 假完成（`ControlExp_v20.py` L2903-2908），scheduler/executor 真实循环只在 verifier 无头驱动里跑——新 GUI 要显示实时进度/TTL 图，必须先让 sim GUI 跑真实循环（§7.3）。 |

---

## 1. 时间层次模型（6 级）

### 1.1 层次表（从最细到最粗）

| 级 | 名称 | 时间粒度/分辨率 | 载体 | 量级实例 |
|---|---|---|---|---|
| **L0** | **Schlag/PulseStreamer ns 序列** | **1 ns**（Digital 面板注释 "digital sampling rate 1 GHz"，`Digital_pulese_v3_Cheng.py` L109；Sequence 的 count 字段单位 ns，`pulsestreamer/sequence.py` L54） | PulseStreamer 8/2（8 DO + 2 AO，JSON-RPC） | 一次脉冲串 t_max ≈ 100 ns ~ 数 µs |
| **L1** | **DAQ DO sample** | `time_resolution` µs/样本（默认 1 µs = **1 MHz**，`rateDO = 1000000/time_resolution`，`ControlExp_v20.py` L2346）；**AO sample = 2·tr µs（500 kHz）**，L2367 | NI PCI-6534（DO）/ PCI-6713（AO） | 1 µs（tr=1） |
| **L2** | **DAO step（表格一格）** | `duration[step]` µs = `duration//tr` 个 DO sample（`complete_last_column` L2691-2693；verifier 复刻 `verifier/build_expected.py` L93-96） | DAO Control 表格的一列 | 10 µs ~ 数 ms（由用户填） |
| **L3** | **DAQ 单条序列（一个周期）** | `durationSequence = sampPerSeqDO × tr` µs（L2342）；DO 采样率 1 MHz × `sampPerSeqDO` 个样本 = 一个 finite burst | taskDO1(16ch)/DO2(8ch)/AO(8ch) 同步播放 | 40 万 tick = 400,633 µs ≈ **400.6 ms**（`timeline_t35.csv`） |
| **L4** | **iteration** | 同一条序列重复 `nbIterations` 次（`executor.py` L105-106），每次 = StartTask→触发→播完→StopTask | execute_once 内层循环 | 5 × 400.6 ms ≈ 2 s |
| **L5** | **SuperLoop step** | 一轮 `oneSLIteration`(参数更新)+`rewrite_tasks`+`configInstru`+`configDelayGenerator`+`execute_once`（`scheduler.py` L229-263） | scheduler 外层状态机 | 每个 SL 步 = 1 轮 L4 |
| **L6** | **SuperLoop（整个实验）** | 嵌套进位扫描 `list_params_SL`（`scheduler.py` L187-218） | scheduler `_run_superloop` | 步数 = Π(各层 nb_steps) |

### 1.2 "小格"换算（用户原话的定量验证）

```
1 个 DAO DO sample  = time_resolution µs = 1000 × (1 ns)          （tr=1 时 1 µs）
1 个 DAO step cell  = duration[step] µs   （如 50 µs = 50 个 DO sample = 50,000 个 ns tick）
Schlag 一条序列     = t_max ns            （如 2 µs = 2,000 ns tick）
→ Schlag 窗口(2 µs) 占一个 50 µs 的 DAO step cell 的 4%，确实是"一个小格"。
```

**结论**：用户的批评准确——此前 t3 波形调研与 A/B 稿把 DAO 时序图与 PulseStreamer 序列当作"同一时间轴上的内容"处理，实际二者尺度差 **10³ 量级**，只能分层、不能共轴。

---

## 2. NI DAQ 采样机制（L1-L3 的硬件事实）

### 2.1 三个任务的配置（`ControlExp_v20.py` `initialize_NIcards` L2285-2332）

| 任务 | 通道 | 触发（`CfgDigEdgeStartTrig`） | 采样率（`configure_timing_tasks`） | 每通道样本数 |
|---|---|---|---|---|
| `taskDO1` | `/Dev1/port0/line0:7` + `port1/line0:7` = **16 路**（PCI-6534，L2311-2312） | `/Dev1/PFI6` 上升沿（L2316） | `rateDO = 1e6/tr` Hz（L2346） | `sampPerSeqDO`（L2362） |
| `taskDO2` | `/Dev1/port2/line0:7` = **8 路**（L2320） | `/Dev1/PFI7` 上升沿（L2321） | 同上 | `sampPerSeqDO`（L2364） |
| `taskAO` | `/Dev2/ao0:7` = **8 路 ±10 V**（PCI-6713，L2329） | `/Dev2/PFI0` 上升沿（L2332） | `rateAO = 5e5/tr` Hz（L2367） | `sampPerSeqAO`（L2376） |

- 全部 `DAQmx_Val_FiniteSamps`（有限样本突发）+ 硬件边沿触发——**任务不是软件步进，是"填好 buffer → 等 PFI 上升沿 → 硬件自动播完"**。
- buffer 布局 `GroupByChannel`：每个通道的全部样本连续存放（L2414 注释），`dataDO` 形状 = 24 通道 × `sampPerSeqDO`，切分为 DO1(16×) + DO2(8×)（L2398-2399）。
- fake 侧同一语义：`Task._run_clock` 每 `1/sample_rate` 秒推进一个 tick 并记录 `TimelineEntry`（`sim/PyDAQmx_fake.py` L436-453），`time_s = per_tick × tick`（L449）。

### 2.2 序列时长与末步 padding（`complete_last_column` L2669-2703 + verifier 复刻）

```python
sample_per_step_table_DO[step] = duration[step] // time_resolution      # L2692
sample_per_step_table_AO[step] = duration[step] // (2*time_resolution)   # L2693（AO 也用 DO 的时长行！）
sampPerSeqDO = sum(...);  sampPerSeqAO = sum(...)
# 末步 padding：DO 总样本数补成 4 的倍数，AO 补成 2 的倍数（L2699-2700）
```

- verifier 1:1 复刻：`build_expected.py` L93-104（含 R2 不变量：mod==0 仍 +4/+2）。
- **步边界**：`edges = cumsum(sample_per_step_table_do)`（`verifier/assert_timeline.py` L245-246，A5 断言每 step 段内 DO 恒定、AO 恒定或线性斜坡）。
- DO 数据生成：`writeDigitalData` 每通道每 step 重复 `sps[step]` 次（build_expected L109-122，含 invert）。
- AO 数据生成：step 间值变 → **线性斜坡** `prev + (curr-prev)·k/n, k=0..n-1`（L134-149）；值不变 → 保持。**AO 斜坡是 GUI 波形图里"非阶梯"的来源**。

---

## 3. step 与 iteration 的组合（Q3 公式）

### 3.1 数据流

```
DAO 表格（timeInstructionDO：25 行 × nbSteps 列；行 0 = 各 step 时长 µs，行 1-24 = 24 路电平）
  │ complete_last_column（首末列对齐 + 末步 padding）
  ▼
sample_per_step_table_DO/AO + sampPerSeqDO/AO
  │ writeDigitalData / writeAnalogData
  ▼
dataDO（24×sampPerSeqDO 展平）→ dataDO1(16×) + dataDO2(8×) → WriteDigitalLines ×2
dataAO（8×sampPerSeqAO）→ WriteAnalogF64
  │ configure_timing_tasks（CfgSampClkTiming finite + CfgOutputBuffer）
  ▼
3 个 armed task（等 PFI 触发）
```

### 3.2 三层循环嵌套（代码级）

```
SuperLoop（L6，scheduler._run_superloop，scheduler.py L166-267）
  └─ 每 SL 步：oneSLIteration + rewrite_tasks + configInstru + configDG
      └─ execute_once（L5→L4，executor.py L89-204）
          └─ for iter in range(nbIterations)：              # L105-106
               StartTask(DO1→DO2→AO)                       # L109-111
               Arduino 写 'r'（同步外部触发链）              # L138-142
               等 are_alldevices_ready()（含 Schlag 就绪）   # L128（ControlExp L1437-1443）
               poll IsTaskDone×3（等待硬件播完一条序列）      # L148-158
               StopTask(DO1→DO2→AO)                        # L163-166
               iter_done 信号 → GUI 进度条                  # L172-174
```

- `nbSteps`（默认 21，`ControlExp_v20.py` L856）决定表格列数与序列分段；`nbIterations`（IterationsControl 默认 5）决定单轮 execute_once 内 burst 重复次数；`list_params_SL` 决定外层扫描。
- **关键**：一条 DAO 序列（L3，含全部 nbSteps 个 cell）在每次 iteration 作为一个**整体**硬件播放，中途无软件介入；step 只是 buffer 里的分段，不是执行单元。

---

## 4. Schlag/PulseStreamer ns 序列（L0 事实）

### 4.1 Sequence 数据结构（`pulsestreamer/sequence.py`）

- 输出状态：8 路 digital（bitmask）+ 2 路 analog（±1.0 V 归一化，int16 定点 0x7fff，L6-39）。
- 序列步：`pulse_dtype = [('count','<u4'), ('digi','<u1'), ('a0','<i2'), ('a1','<i2')]`（L54）——**count 单位 = ns**（Swabian PulseStreamer 原生 1 ns 分辨率）。
- `setDigital(ch, [(duration_ns, state), ...])` / `setAnalog` 按通道给相对时长段；`__union` 把各通道绝对时间戳合并成唯一序列（L69-120）。

### 4.2 面板编辑（`devices/analog/Digital_pulese_v3_Cheng.py`）

- 标签 "Digital Output (in ns)"（L157）；`sampling_rate = 1000`，注释 "digital sampling rate 1 GHz"（L109）→ **1 tick = 1 ns**。
- 每通道可配 `nb_pulses` 个沿，每个沿 = 参考（T0 或其它通道的某个沿）+ delay(ns) + offset(ns)（`compute_table_from_gui` L515-570，沿时间可链式引用）。
- `write_values`（L507-513）= 重算表格 → `send_waveform`（L440-505）：`seq.setDigital(ch, channel_seq)` → `pulser.stream(seq.getData(), n_runs=1, final_1)`（上传整条 ns 序列）→ `pulser.startNow()`；`is_ready = True`。
- Analog 面板（`Analog_pulese_Cheng.py`）：2 路 AO 线性扫频波形（Rabi 频率/失谐斜坡，L7-10），同样 `seq.setAnalog` + `stream` + `startNow`（L705-711）。

### 4.3 触发与同步（关键！）

- Schlag 窗口初始化即设 **`setTrigger(start=TriggerStart.HARDWARE_RISING, rearm=TriggerRearm.AUTO)`**（`WindowSchlag_Cheng.py` L61-67）——PulseStreamer 由**硬件上升沿**启动，`AUTO` = 播完自动重新待命、可被下一条上升沿再次触发。
- DAQ 三任务同样是硬件边沿触发（PFI6/7/0，§2.1）；外部触发链由同步 Arduino 与 CondeTrol/Detektor 系统发出（`ControlExp_v20.py` L1009-1023 的 Arduino 注释：迭代结束收到 Condetrol 消息→发触发脉冲）。
- **结论：DAQ 与 PulseStreamer 不是软件嵌套，而是同一（或级联）硬件触发链上的并行设备**；`AUTO rearm` 使 PulseStreamer 每个触发周期重放同一条 ns 序列——即"每条 DAQ 周期里，Schlag 序列在同一位置出现一次"（§6）。
- Schlag 的 `is_ready`（digital/analog 面板各一）被 `are_alldevices_ready()` 检查（`ControlExp_v20.py` L1441-1443）——**运行会等待 Schlag 序列已上传**。
- 上传时机：`restartExperiment`（L2922-2937）里 **先 `schlagWindow.digital_control.write_values()`（Write Schlag）→ 再 writeSequence → runExperiment**；也可在 Schlag 面板手动点 "Write"。

---

## 5. 实验执行全流程（Q2 答案）

### 5.1 调用链总览（从点 Start 到结束）

```
[用户]            [GUI 主线程 ExpControl]              [runExperimentThread]              [硬件/设备]
  │ Write ─────▶ writeSequence() L2606                 │                                  │
  │                complete_last_column L2669          │                                  │
  │                get_task_changes L2705              │                                  │
  │                configure_digital/analog_value      │                                  │
  │                （WriteDigitalLines/AnalogF64）      │                                  ├─ NI buffer 填好
  │                startButton 使能                    │                                  │
  │ Start ──────▶ runExperiment() L2886                │                                  │
  │                performMeasurement=True             │                                  │
  │                runningThread.start() ────────────▶ run() L638                          │
  │                                                    ├─ scheduler.run() L650             │
  │                                                    │  ├─ _run_superloop L166           │
  │                                                    │  │   每步：                       │
  │                                                    │  │   oneSLIteration (参数更新)     │
  │                                                    │  │   rewrite_tasks (重写 NI)       │
  │                                                    │  │   configInstru (bridge.set)     │
  │                                                    │  │   configDelayGenerator          │
  │                                                    │  └─ executor.execute_once()       │
  │                                                    │       for iter in nbIterations:   │
  │                                                    │         StartTask×3 ───────────▶ │ 等 PFI6/7/0 上升沿
  │                                                    │         Arduino 'r' ───────────▶ │ 外部触发链
  │                                                    │         等 all_devices_ready      │  (含 Schlag 已上传)
  │                                                    │         poll IsTaskDone ◀─────── │ DAQ 播完整条序列(µs级)
  │                                                    │                                  │ PulseStreamer 播 ns
  │                                                    │                                  │ 序列(HW 触发, AUTO)
  │                                                    │         StopTask×3               │
  │                                                    │         iter_done → 进度条        │
  │  Stop ──────▶ stopExperiment() L3244               │                                  │
  │                performMeasurement=False ─────────▶ │ 循环检查点退出 (scheduler L183/   │
  │                                                    │  188/226/238；executor L148/168)  │
  │                                                    │ executor.StopTask×3 兜底          │
  │                                                    │ 线程结束 → done() L3251 恢复按钮   │
```

### 5.2 停止路径（现有语义）

- `stopExperiment` 只置 `performMeasurement=False`（L3249）——**不是立即杀线程**，是协作式：scheduler 三个检查点（L183/L188/L226）、executor 轮询循环（L148）与迭代间检查（L168）在下一个自然点退出；退出后 `executor` 仍执行 `StopTask×3`（L163-166）中止当前 burst。
- 真机 `runningThread.terminate()` 仅在 `done()`（线程结束后）兜底调用（L3259-3260）。
- **没有暂停**：`performMeasurement` 只有 True/False 两态，无 pause 标志（`scheduler.py`/`executor.py` 全文无 pause 概念）。

### 5.3 sim 模式的真实情况（对 GUI 方案至关重要）

- `_SIM_MODE` 默认 "1"（`ControlExp_v20.py` L50）；sim 下 `runningThread = None`（L966-967）。
- `runExperiment` 的启动分支：`if not _SIM_MODE and self.runningThread is not None: start()` 被短路，**sim 下点 Start 只跑一个 100 ms 定时器"假完成"**（L2903-2908 `_sim_experiment_done`）。
- 因此 **GUI sim 模式目前根本不跑 scheduler/executor/任务循环**；真实"Write→Start→播完→捕获"闭环只在 **verifier 无头驱动**（`verifier/driver.py` L138-213：建 3 任务 → StartTask×3 → wait_all_done → 按 tid 重组 CaptureTimeline）里存在。
- 推论：旧 GUI 的迭代/SL 进度条在 sim 下不会真实走动（假完成）；timeline CSV 由 verifier 场景产出，不是 GUI sim 的副产品。

---

## 6. 关键澄清：外层/内层关系（"谁是外层谁是内层"）

**用户问**："是不是'一个 DAO step 内，PulseStreamer 跑一条 ns 级 Sequence'？两者谁是外层谁是内层？"

**答案（三层含义分开说）**：

1. **时间尺度上：是**。Schlag 序列时长（t_max，ns→数 µs）≪ 一个 DAO step 时长（duration[step] µs→ms），在 DAO 周期图里 Schlag 窗口就是一个"小格"（§1.2 换算：2 µs 的 Schlag 序列占 50 µs step 的 4%）。DAO 周期是**外层粗框架**，Schlag 是**内层细细节**。
2. **运行时上：不是软件嵌套**。没有任何代码"在每个 DAO step 里启动 PulseStreamer"——`executor` 只管理 3 个 NI 任务（`executor.py` L109-166），Schlag 的 stream/startNow 发生在运行前（`restartExperiment` L2925 或手动 Write）。两者都是**硬件触发并行播放**：DAQ 等 PFI6/7/0（L2316/2321/2332），PulseStreamer 等 HARDWARE_RISING（`WindowSchlag_Cheng.py` L63-67），由同一条外部触发链（同步 Arduino/CondeTrol，L1009-1023）驱动。
3. **周期关系上：1 条 DAQ 序列 ↔ 1 次（或固定次数）Schlag 序列**。`AUTO rearm` 让 PulseStreamer 每个触发周期重放同一条序列；`are_alldevices_ready` 保证 Schlag 已上传后才开始运行（L1441-1443）。即：**每条 DAQ 周期内，Schlag 序列在固定位置播一次**——这正是"Schlag 控制的范围是 DAO 周期里的一个小格（固定位置的小格）"的硬件语义。

> 一句话：**DAQ µs 级序列 = 粗时间轴（外层），PulseStreamer ns 级序列 = 粗时间轴某格内部的细时间轴（内层），二者由硬件触发并行，不是软件嵌套。** 对 GUI：两个编辑器、两条时间轴、一种"放大镜"组合关系。

---

## 7. 对 GUI 方案的含义（Q4 答案 + 对 A/B 稿的修正）

### 7.1 两个时间粒度编辑器 → 分开展示，组合用"放大镜"

- **DAO 时序编辑器**（µs→ms 轴）：旧 `DOPanel/AOPanel` 表格（24×21 + 8×21）+ 配套 TTL 时序图，x 轴 µs，step 边界用 `cumsum(sps_do)` 虚线标注（A 稿 §5.2 StepBoundaryLayer 设计**成立**，但只能画 DAO 数据）。
- **Schlag 编辑器**（ns 轴）：旧 Schlag Box（`Digital_pulese_v3_Cheng` 沿表 + `Analog_pulese_Cheng` 波形面板）+ 配套 ns 脉冲图（面板已有 `plot_pulses`，L619-648，"Time (ns) without offset"）。
- **不得**：把两者画进同一张图/同一时间轴（尺度差 10³，µs 轴上 ns 脉冲是一根竖线，ns 轴上 µs 周期是 1000 倍宽）。
- **组合视图（可选增值）**：DAO 周期图（µs 轴）上，把 Schlag 序列所在的那个 step cell **着色/标记**，点击 cell → 弹出该 cell 的 ns 级"放大镜"视图（显示 PulseStreamer 序列细节）——"小格放大"正是对用户这句话的 UI 翻译。
- **对 A 稿 U4（时序页合并）的修正**：合并 tab（导航层）可以保留，但"两编辑器共享同一 timeline 图"（t13 辩护 §1 U4 表述）**不成立**——它们共享运行控制条与触发链，**不共享时间轴视图**。A 稿 §5 波形组件清单需拆为 DAO-µs 视图族 + Schlag-ns 视图族两组。

### 7.2 暂停/继续的粒度（修正 A 稿"step 边界暂停"）

- **DAO step（µs cell）级暂停：不可能**。step 在硬件 finite burst 内部（§2.1/§3.2），软件无法在中途暂停硬件序列；强行 StopTask = 中止重来。
- **iteration 级暂停：可行且自然**。检查点 = executor L163-166 `StopTask×3` 之后、下一次 `StartTask`（L109）之前——burst 之间无硬件活动，插入 `pause_requested` 标志即可（A 稿 §4.1"软暂停"落点应从此处改起）。语义：*"当前 iteration 播完即停，等继续后再从下一 iteration 开始"*。
- **SuperLoop step 级暂停：也可行**。检查点 = scheduler L254-255 `execute_once()` 返回后、下一次 `oneSLIteration` 前；语义：*"当前 SL 步（含全部 iterations）完成即停"*。
- **推荐**：TimingControlBar 提供 **iteration 级暂停（默认）** + **SL-step 级暂停（可选）**；两者都是"burst 之间"的软暂停，sim/HW 行为一致，不影响实验确定性（不中断进行中的硬件序列）。用户若要求"任意点暂停"需解释为"StopTask 中止 + 从 iteration 开头重播"（改变实验语义，需拍板）。

### 7.3 sim GUI 缺口（新 GUI 实时显示的前置条件）

- 现 sim GUI 点 Start 只假完成（L2903-2908）；新 GUI 若要在时序页显示**真实进度条与实时 TTL 图**，P3 必须包含：**sim 模式下让 scheduler/executor 真实运行**（`runningThread` 用 fake 任务实例化，`DAQ_FAKE_REALTIME` 按需快进）——即把 verifier 无头闭环（`driver.py` L138-213）接进 GUI sim 路径。A 稿 §8 P3"sim 实时数据通道（TimelineRecorder → Qt 信号 → 图）"成立，但**缺了"让循环在 sim GUI 里真跑"这步前置**，需补进 P3 交付清单。
- 进度显示粒度：iteration（`emit_iter_done`）与 SL 步（`emit_update_SL`）——旧 GUI 已有进度条（`CountIterations_Cheng`），新 TimingControlBar 直接复用信号即可；**不要做 per-sample 进度**（400 ms 序列内刷新无意义）。

### 7.4 对 A 稿其余要点的核验

| A 稿要点 | 核验结果 |
|---|---|
| §4.1 停止 = `performMeasurement=False` | ✅ 正确（`ControlExp_v20.py` L3249；scheduler/executor 检查点见 §5.2） |
| §4.1 暂停 = 软暂停、scheduler 循环检查点注入 | 🟡 **粒度修正**：检查点应落在 executor 迭代间（L163-166 后）与 scheduler execute_once 后（L254-255），不是 DAO step |
| §5.2 TTL 图 = DAO 24ch stepMode + step 边界 | ✅ 成立（数据 = dataDO/dataAO 或 TimelineRecorder；边界 = cumsum(sps_do)） |
| §5.2 IQ 预览（VSG） | ✅ 与 Schlag ns 序列无关，独立设备（VSG 波形槽位），不冲突 |
| §1.2 时序页 = DAO Control + Schlag Box 合并 | 🟡 tab 合并可保留，但两编辑器 + 两时间轴视图分置（§7.1） |
| §6.1 总览卡片 | ✅ 与时间层次无关，不受影响 |
| §9 U4（时序页合并）/ U6（sim 暂停开放） | 决策保留；合并的 UI 前提按 §7.1 修正，暂停粒度按 §7.2 修正 |

---

## 8. 引用索引（本次研读全部事实源）

| 事实 | 位置 |
|---|---|
| `_SIM_MODE` 默认 1；sim 下 `runningThread=None` | `main/ControlExp_v20.py` L50, L966-967 |
| sim Start 假完成（100 ms 定时器） | L2903-2908, `_sim_experiment_done` L2911-2918 |
| `nbSteps=21` / `time_resolution=1` | L856, L858 |
| `initialize_NIcards`：通道/触发 PFI6/7/0 | L2285-2332 |
| `configure_timing_tasks`：rateDO/AO、sampPerSeq、buffer | L2334-2377 |
| `configure_digital_value`：dataDO 切分与写入 | L2379-2419 |
| `configure_analog_value`：dataAO 写入 | L2421-2430 |
| `complete_last_column`：sps 表 + 末步 padding | L2669-2703 |
| `writeSequence` 全流程 | L2606-2666 |
| `runExperiment` / `restartExperiment`（含 Schlag Write 顺序） | L2886-2937 |
| `stopExperiment` / `done` | L3244-3260 |
| `are_alldevices_ready`（含 Schlag is_ready） | L1437-1443 |
| 同步 Arduino 触发链注释 | L1009-1023 |
| 线程 run() → scheduler 委托 | `ThreadRunExperiment16_Le_withelectrode.py` L638-650 |
| `runOneMeasurement` → executor 委托 | L2665-2678 |
| scheduler SuperLoop 状态机（检查点 L183/188/226/238） | `experiment/scheduler.py` L166-267 |
| executor 迭代循环（StartTask/Arduino/等就绪/poll/StopTask） | `experiment/executor.py` L89-204 |
| fake Task sample clock（per_tick=1/rate，tick→TimelineEntry） | `sim/PyDAQmx_fake.py` L436-473 |
| TimelineRecorder / TimelineEntry | L133-204 |
| verifier 无头闭环（建任务→Start→wait→重组） | `verifier/driver.py` L138-213 |
| sps 表 1:1 复刻 + AO 斜坡 + padding | `verifier/build_expected.py` L64-150 |
| step 边界 = cumsum(sps_do) | `verifier/assert_timeline.py` L245-246 |
| Schlag 窗口：setTrigger(HARDWARE_RISING, AUTO) | `gui/windows/WindowSchlag_Cheng.py` L61-67 |
| Schlag 面板：ns 标签、1 GHz、沿表编辑、Write→stream+startNow | `devices/analog/Digital_pulese_v3_Cheng.py` L109/L157/L440-513/L515-570 |
| Analog 面板：线性扫频波形 → setAnalog+stream+startNow | `devices/analog/Analog_pulese_Cheng.py` L7-10/L705-711 |
| Sequence：pulse_dtype count=ns、setDigital/setAnalog、union | `pulsestreamer/sequence.py` L47-120 |
| PulseStreamer JRPC：stream/startNow/setTrigger | `pulsestreamer/jrpc/pulse_streamer_jrpc.py` L113-195/L239-246 |
| 40 万 tick 实例（400,633 行 ≈ 400.6 ms @ tr=1） | `verifier/sim_output/timeline_t35.csv`（t3 已抽样确认） |

*本稿为只读研读，未修改任何源代码。*
