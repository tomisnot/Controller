# 时序功能梳理·设备与数据视角（t35）

> 任务：t35——从设备角色与数据流角度梳理时序功能
> 作者：chenlab-flash2-v2（设备参数分析师）
> 依据：`docs/device_inventory.md`、`sim/instrument_registry.json`、`config.json`、`docs/detector_camera_timing.md`(t26)、`docs/detector_intensity_camera.md`(t27)、`docs/study_experiment_runtime.md`(t15)、`sim/PyDAQmx_fake.py`、`sim/scpi_devices.py`、`sim/pulse_streamer_stub.py`
> 状态：只读梳理，未改代码

---

## 0. 结论速览（TL;DR）

1. **时序设备共 6 类、8 台（控制面）**：NI_DAQ（DO×24/AO×8，µs 主时序主导）、PulseStreamer（Schlag ns 序列，µs 帧内细粒度主导）、DG535×2（16 路双沿延时，触发链整形）、Arduino（iteration 同步触发，'r'→TTL 10ms）、Andor 相机（原子成像，外部 Detektor 程序）、TIS 陷阱相机（对准/等化，独立 GUI）。
2. **时间层次 6 级**（t15 结论）：Schlag ns 序列 ⊂ DAO step(µs) ⊂ DAQ 单条序列 ⊂ iteration ⊂ SuperLoop step ⊂ SuperLoop。DAQ 是外层粗框架（主导），PulseStreamer 是内层细细节（从属），硬件触发链串联。
3. **数据流四路**：timeInstructionDO/AO（µs 数组）→ DAQ burst（TimelineRecorder 记录）；Sequence（ns）→ PulseStreamer stream；paramDG → DG535 dlay 命令；'r' → Arduino TTL → 相机触发 → Detektor 存帧。
4. **sim 覆盖度**：NI_DAQ ✅（PyDAQmx_fake + TimelineRecorder + dump_csv）、PulseStreamer ✅（JSON-RPC stub）、DG535 ✅（SCPI engine dg535_table）、Arduino ✅（DummySerial）；**相机 ❌（无 sim）**——时序链可测到"DAQ 完成 → 'r' 发出"为止，相机帧采集与 Detektor 交互不可测。
5. **数据缺口**：timeline CSV 已有 24 个历史文件（verifier/sim_output/），但无统一归档策略；相机帧存储（saveFrames npy/anacondata）在 Detektor 侧，Controller 无接口。

---

## 1. 时序相关设备清单（角色/参数/数据流向）

### 1.1 设备全景（对照 registry + config.json）

| 设备 | registry 名 | 接口/地址 | 时序角色 | 主导/响应 |
|---|---|---|---|---|
| NI_DAQ | `NI_DAQ` | PyDAQmx（/Dev1 DO + /Dev2 AO） | **µs 主时序**：DO 24 路/AO 8 路 burst 输出 | **主导**（实验序列执行体） |
| PulseStreamer | `PulseStreamer` | JSON-RPC 192.168.1.5:8050 | **ns 细粒度序列**：Schlag 8 DO + 2 AO，HARDWARE_RISING 触发 | 从属（由 DAQ/外部触发启动） |
| DelayGenerator_1 | `DelayGenerator_1` | VISA GPIB::2 | 8 通道延时（触发整形） | 从属（配置型） |
| DelayGenerator_2 | `DelayGenerator_2` | VISA GPIB::5 | 8 通道延时（同上） | 从属（配置型） |
| Arduino | `Arduino`(synchroArduino) | Serial COM3 115200 | **iteration 同步触发**：'r' → TTL 10ms → Camera Trigger Box | 主导（触发链源头） |
| Andor 相机 | （外部 Detektor 程序） | TCP 10025/10013 + Arduino TTL | 原子荧光成像（每 iteration 一帧） | 响应（曝光） |
| TIS 陷阱相机 | （外部 trapCamera） | TIS SDK + 文件共享 | 阱对准/等化数据采集（独立于实验时序） | 独立（手动触发） |
| Refiller Arduino | （外部 Refiller） | Serial | 原子装载/运动控制（与主时序解耦） | 独立 |

> 注：DG535 在 registry 中 `channels: 8`（每条），实际 `delay`×8ch + `delay_reference` + `trigger_source`（t5 分类 M 档）；"16 路双沿"指 2 台 × 8 通道。

### 1.2 关键时序参数（当前值/单位/配置文件）

| 设备 | 参数 | 单位 | 配置位置 | 说明 |
|---|---|---|---|---|
| NI_DAQ | `timeInstructionDO` | µs/step | `main/ControlExp_v20.py`（DAO 表） | 24 通道×21 step 时长数组 |
| NI_DAQ | `timeInstructionAO` | µs/step | 同上（AO 表） | 8 通道电压序列 |
| NI_DAQ | `nbSteps` | 步 | 同上 | step 数（21 默认） |
| NI_DAQ | sample clock | µs | DAO 表内 | time_resolution 可调 |
| PulseStreamer | 序列 `(time_ns, mask, ao0, ao1)` | ns | `devices/analog/Digital_pulese_v3_Cheng.py` | Schlag 面板编辑 |
| PulseStreamer | trigger | HARDWARE_RISING | `gui/windows/WindowSchlag_Cheng.py` L61-71 | Detektor 硬件同步 |
| DG535 | `delay`×8ch | ns（e-9） | `ThreadRunExperiment16.configDelayGenerator()` | dlay {ch},{ref},{delay}e-9 |
| DG535 | `trigger_source` | — | registry `dg535_table` | tsrc 1（内部触发） |
| Arduino | 'r' 字符 | — | `experiment/executor.py` L144 | 每 iteration 发送 |
| Arduino | TTL 脉冲 | 10ms | Arduino 固件（ControlExp L1036-1039 注释） | pin 5 |
| Andor | 曝光时间 | ms | Detektor 程序（外部） | Controller 不可见 |
| TIS | exposure/gain | ms/- | `trapCamera_v14_Test.py` | 独立 GUI 配置 |

### 1.3 registry/config 对照（地址权威源）

- registry `_t5_socket_routes`/`_t5_visa_routes`（instrument_registry.json L464-497）是地址唯一权威；config.json `network.pulsestreamer_ip`（L57-61）与 registry 一致（192.168.1.5:8050）。
- config.json `serial.arduino_port`（L39-43）= COM3/115200，与 registry `Arduino` 条目一致。
- config.json `network.contexp_receiver_host/sender_host`（L62-71）= 192.168.1.9/192.168.1.8（Detektor 通信）。

---

## 2. 时序数据流（完整 ASCII 图）

### 2.1 主实验时序链（DAQ 主导）

```
┌─────────────────────────────────────────────────────────────────────────┐
│ ① 参数装配（SuperLoop 外，configInstru/configDG）                          │
│    paramInstru → configInstru() → 32 台设备 set（频率/功率/延迟…）           │
│    paramDG      → configDelayGenerator() → DG535 tsrc/dlay                 │
└──────────────────────────────┬──────────────────────────────────────────┘
                               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ ② 序列构建（GUI 编辑 → 共享数组）                                          │
│    DAO Control 表（24×21 DO + 8×21 AO，µs）→ timeInstructionDO/AO          │
│    Schlag 面板（8 DO + 2 AO，ns）→ Sequence → PulseStreamer                 │
│    Write 按钮 → complete_last_column（首末对齐+sps+padding）→ NI Task 数据   │
└──────────────────────────────┬──────────────────────────────────────────┘
                               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ ③ 实验迭代（scheduler → executor，每 iteration）                           │
│    TaskDO1.StartTask() + TaskDO2.StartTask() + TaskAO.StartTask()         │
│        └─ NI 卡按 sample clock 发 burst（µs 帧，TimelineRecorder 记录）     │
│    ▼（DAQ 完成 IsTaskDone）                                                │
│    synchroArduino.write(b'r')  ──►  Arduino 固件：digitalWrite(5,HIGH)     │
│                                       delay 10ms → LOW（TTL 脉冲）          │
│    ▼                                                                      │
│    Camera Trigger Box（独立硬件）──► Andor 相机曝光                         │
│    ▼                                                                      │
│    Detektor 程序采集/存帧（saveFrames npy/anacondata）                      │
│    ▼                                                                      │
│    FeedbackLoop.check_and_apply()（Pixel_perfect 系数应用，可选）           │
│    ▼                                                                      │
│    校准请求检查（TalkToCondeTrol.dat）→ emit_calibration                    │
└──────────────────────────────┬──────────────────────────────────────────┘
                               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ ④ 数据产出                                                                 │
│    sim: TimelineRecorder → timeline CSV（tick/time_us/24DO/8AO）          │
│    HW:  Detektor 相机帧（外部）+ Detektor↔Controller TCP 消息              │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.2 四路独立数据流汇总

| # | 数据流 | 源 → 目标 | 介质 | 时序粒度 |
|---|---|---|---|---|
| 1 | `timeInstructionDO/AO` → DAQ burst | DAO 表 → NI 卡 | 内存数组 → 硬件 | µs |
| 2 | `Sequence` → PulseStreamer | Schlag 面板 → pulser.stream() | JSON-RPC | ns |
| 3 | `paramDG` → DG535 | 配置 → dlay 命令 | VISA GPIB | ns（延迟设定） |
| 4 | `'r'` → 相机帧 | Arduino → Trigger Box → Andor → Detektor | Serial TTL → 硬件 | 10ms 脉冲 + 曝光 |

### 2.3 Detektor ↔ Controller 通信（t26 结论）

- Controller 监听 port 10025（收 Detektor 消息），发送 port 10013（writeToDetektorSignal）。
- 文件共享：`DIR_INFO_EXCHANGE = D:/Controller_Share/InfoExchange`（config.json L6-10）：TalkToCondeTrol.dat（Controller←Detektor 指令）、TalkToDetektor.dat（Controller→Detektor）、dummy_lock.txt、/expParams/*.dat。
- 相机采集是**串行**关系：先 DAQ 完成 → 'r' → 10ms → 相机曝光（t26 §4.3 L230）。

---

## 3. 设备时序参数表（对照 registry + config）

| 设备 | 参数（统一名） | 单位 | 范围/默认 | 配置位置 |
|---|---|---|---|---|
| NI_DAQ_DO | `digital_line`/`digital_mask` | — | 24 线 0/1 | DAO 表（GUI） |
| NI_DAQ_AO | `voltage_ao` | V | -10~+10 | DAO 表（GUI） |
| PulseStreamer | `n_runs`/`final` | — | — | Schlag 面板 |
| PulseStreamer | 脉冲序列 `(time_ns, mask, ao0, ao1)` | ns | — | `Digital_pulese_v3_Cheng.py` |
| DelayGenerator_1/2 | `delay`×8 | ns | dlay e-9 | paramDG（configDelayGenerator） |
| DelayGenerator_1/2 | `delay_reference` | — | T1/T2/A/B | 同上 |
| DelayGenerator_1/2 | `trigger_source` | — | 1（内部） | registry dg535_table 默认 |
| Arduino | （无参数，'r' 固定协议） | — | — | executor L144 |
| Andor | 曝光/增益/帧数 | ms/-/- | Detektor 侧 | **外部，无 registry** |
| TIS | exposure/gain | ms/- | v14_Test 滑块 | 独立 GUI |

---

## 4. sim 覆盖度（时序功能可测程度）

### 4.1 已有 sim 实现

| 设备 | sim 实现 | 文件:行号 | 可测能力 |
|---|---|---|---|
| NI_DAQ | `PyDAQmx_fake`：Task/TriggerBus/TimelineRecorder | `sim/PyDAQmx_fake.py` L121-239 | DO/AO burst、PFI 触发模拟、timeline 记录 + dump_csv |
| PulseStreamer | `pulse_streamer_stub`：JSON-RPC server（setSequence/start/getStatus） | `sim/pulse_streamer_stub.py` L31-165 | 序列上传/启动/停止、状态查询 |
| DG535×2 | SCPI engine `dg535_table`（tsrc/dlay） | `sim/scpi_devices.py` L441-452/L762-767 | 延迟命令收发 |
| Arduino | `stubs_pyserial.DummySerial`（write_log 记录 'r'） | `sim/stubs_pyserial.py` L17+ | 'r' 触发留痕 |
| EOM/RF/AWG/VSG/电极 | SCPI engine + wiring | `sim/scpi_engine.py` L98-121 | 参数 set/get（非时序核心） |

### 4.2 没有 sim 的实现

| 设备 | 缺口 | 影响 |
|---|---|---|
| **Andor 相机** | ❌ 无 sim（Detektor 外部程序，本仓库无 Andor SDK） | 相机帧采集、曝光时序不可测 |
| **TIS 陷阱相机** | ❌ 无 sim（独立 GUI，t27 已确认无 bridge adapter） | 对准/等化流程不可测 |
| **Camera Trigger Box** | ❌ 无 sim（纯硬件） | 'r' 之后的 TTL→相机链路不可测 |
| **Detektor 程序** | ❌ 无 sim | TCP 消息（校准请求/反馈）不可测（executor 读文件路径可测部分） |

### 4.3 sim 下时序可测到什么程度

- ✅ **可测**：DAO 表编辑 → Write → Task 构建 → burst 执行 → timeline CSV 完整记录（40 万 tick × 26 列，t3 §2.5）；PulseStreamer 序列上传/启动（stub 记录）；'r' 串口发送留痕；DG535 命令收发。
- ✅ **可测**：完整实验线程（scheduler+executor）在 sim 下跑通，含 iteration 计数、SL 进度、timeline 实时图（gui_proposal_A P3 时序页）。
- ❌ **不可测**：相机帧 → 原子成像 → 反馈闭环（Pixel_perfect 系数）→ Detektor 校准交互。sim 下 FeedbackLoop 是 stub（feedback.py L49-51 no-op）。
- ⚠️ **部分可测**：'r' 触发时刻可从 TimelineRecorder 的 DO 通道记录推断（t26 §8.3 建议）；Detektor 消息解析代码可单测（消息格式已知）。

---

## 5. 数据缺口（时序数据存储/分析现状）

### 5.1 timeline CSV（已有，无统一归档）

- 位置：`verifier/sim_output/timeline_*.csv`（24 个历史文件：timeline_t35/t6/d1-d3/gate/gui_* 等）。
- 格式：`tick,time_us,do1_0..do1_15,do2_0..do2_7,ao_0..ao_7`（26 列，t3 §2.3）。
- **缺口**：①无"每实验自动归档"机制（靠手动/测试脚本 dump）；②无元数据（实验参数快照、时间戳、版本）；③分析工具 `tools/timeline_analyzer.py` 独立命令行，未接 GUI。

### 5.2 相机帧数据（外部，无接口）

- Detektor 侧存储（saveFrames npy/anacondata）——Controller 无读取接口。
- TIS 陷阱相机存 PNG + file_intensity.dat（t27 §3.1）——文件共享目录 `D:\Detector_Share\Exchange_SLM`。
- **缺口**：Controller 无法感知"已采帧数/曝光状态/帧文件路径"（t26 §9.1 做不到清单）。

### 5.3 实验参数快照（部分有）

- `saveSequence_with_folder` 存 paramInstru/paramDG/schlagBox.txt/calibrations_list.txt（ControlExp L1596-1639）——**有**，但非统一容器。
- 无 SLM 式 .slmz 会话容器（t18 已提 SessionManager 移植为 P3）。

### 5.4 建议（数据层）

1. timeline CSV 接入实验目录归档：`dirname/timeline_<timestamp>.csv`，随 saveSequence 一起存。
2. 新增 `experiment_meta.json`（参数快照 + timeline 路径 + 设备状态）——M5 ARTIQ 数据库化思想（t4）。
3. Detektor 侧新增状态文件（DetektorStatus.txt）或扩展 TCP 协议（t26 §8.2 方案 B/C）——需外部程序配合。

---

## 6. 对 GUI 方案的输入

1. **时序页（A 稿 §4）的 TTL/AO 图数据源** = TimelineRecorder（sim）/ DAQ（HW），与 t3 §6.4 一致——已覆盖。
2. **'r' 触发与相机曝光窗口**：时序图上应标注（t26 §8.3 灰色区域）——数据源 = TimelineRecorder DO 通道 'r' 时刻 + 10ms 偏移；相机真实曝光窗口需 Detektor 反馈（不可测则标注"估算"）。
3. **Detektor 连接状态灯**（t26 §9.2）：ExternalComDetektor receiver/sender_initialized → 状态灯（P1-1 直驱）——新增设备"Detektor"到总览页。
4. **相机状态最小可行**：校准进度（counterCalibrations/total）+ iteration 触发计数——已有数据源。
5. **sim 边界透明**：GUI 时序页在 sim 下明确标注"相机/Detektor 链路为 HW-ONLY"（防用户误以为 sim 全覆盖）。

---

## 参考文件索引

| 文件 | 关键行号 |
|---|---|
| `sim/instrument_registry.json` | L11-38（NI_DAQ/Arduino）、L51-70（DG×2）、L399-409（PulseStreamer）、L464-497（路由表） |
| `config.json` | L6-35（paths）、L38-54（serial）、L56-72（network）、L107-113（sim） |
| `sim/PyDAQmx_fake.py` | L133-140（TimelineEntry）、L143-189（TimelineRecorder/dump_csv）、L210-238（TriggerBus） |
| `sim/pulse_streamer_stub.py` | L31-100（PulseStreamerState）、L104-165（JSON-RPC server） |
| `sim/scpi_devices.py` | L441-452（dg535_table）、L684（注册）、L762-767（DG 接线） |
| `sim/stubs_pyserial.py` | L17+（DummySerial） |
| `experiment/executor.py` | L144（'r' 触发）、L147-158（IsTaskDone）、L184-202（校准请求） |
| `main/ControlExp_v20.py` | L287-385（ExternalComDetektor）、L989-1043（Arduino 注释）、L1596-1639（saveSequence 归档） |
| `gui/windows/WindowSchlag_Cheng.py` | L46-71（PulseStreamer 连接/触发） |
| `docs/detector_camera_timing.md`（t26） | L74-106（通信架构图）、L162-230（Arduino 触发链）、L332-341（相机分工） |
| `docs/detector_intensity_camera.md`（t27） | L55-77（TIS 采集流程）、L128-164（数据流向/共享目录） |
| `docs/study_experiment_runtime.md`（t15） | 时间层次 6 级 |
| `verifier/sim_output/timeline_*.csv` | 24 个历史 timeline 文件 |

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t35 时序功能梳理·设备与数据视角） |
