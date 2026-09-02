# 设备级完整触发链（时序如何触发设备工作）

> 任务：t77（D1）｜性质：**只读文档，未改任何代码**；全部论断标注 `文件:行号`。
> 定位：补 t15（时序结构）/ t30（双机触发链）/ t36（时序汇总）之间的缺口——**设备级视角**：
> 旧版"时序如何触发设备工作"的完整图景，供 GUI/架构改造前吃透旧版。
> 相关：docs/study_experiment_runtime.md、docs/study_runtime_dual_machine.md、
> docs/timing_summary_final.md、docs/legacy_page_instruments_loops.md、
> docs/legacy_page_dao_delaygen.md、docs/legacy_page_awg_vsg.md。

---

## 0. TL;DR（一句话图景）

**用户点 Start → SuperLoop 每步先"软件配置"一批设备（configInstru/configDG 走 bridge 下发参数），
再 execute_once 内层循环：arm NI 任务 → 写 'r' → 双机握手 → Detector 发 'e' → NI PFI 硬件触发
DAQ burst 播放 → 播放中 NI 触发线经触发盒触发 iXon 曝光 → burst 播完 StopTask → 下一 iteration。**

设备按触发方式分三类：
1. **软件配置型**（每 SL step 经 configInstru 下发 SCPI 设定值——EOM/MW/RF/DG/电极/Addressing，无硬件同步）
2. **硬件触发型**（Schlag/PulseStreamer HARDWARE_RISING、NI DAQ 三任务 PFI 边沿触发——播放由硬件完成）
3. **同步链型**（Arduino 'r' → Detektor 'e' → 触发盒 pin12 → NI PFI → DAQ burst → 相机触发线 → pin13 → iXon 曝光）

---

## 1. 实验生命周期的设备激活时序（软件调用链）

### 1.1 主线程入口

| 步骤 | 代码 | 说明 |
|---|---|---|
| 点 Start | `runExperiment()`（main/ControlExp_v20.py L2886-2909） | `performMeasurement=True`（L2898）；非 sim 启动 `runningThread`（L2903-2904）；sim 下 100ms 假完成（L2908） |
| 线程入口 | `scheduler.run()`（scheduler.py L115） | 启动 SuperLoop 状态机 |

### 1.2 SuperLoop 每步（scheduler.py `_run_superloop` L166-267）

```
┌─ SL step（一次 while 循环，L181-264）
│  ① performMeasurement 检查（L183/188/226）
│  ② oneSLIteration(x)      — 参数更新：把 SL 扫描值写进配置数组（L230 → L21-33）
│                            （scheduler.py L21-33 委托 ThreadRunExperiment16 L29-73：
│                             Duration Step/State DO/Value AO → timeInstruction 表；
│                             Delay Generator → paramDG；Blue Frequency/MW/Freq AWG → paramInstru）
│  ③ rewrite_tasks(x)       — 重写 NI buffer（L236 → ThreadRunExperiment16 L659-673：
│                             Duration Step → complete_last_column + configure_timing/digital/analog；
│                             State DO → digital；Value AO → analog）
│  ④ configInstru()         — 逐台设备软件配置（L240 → ThreadRunExperiment16 L676-883，见 §3 全表）
│  ⑤ configDelayGenerator() — DG535×2 每 step 下发（L248 → ThreadRunExperiment16 L2635-2662，见 §3.2）
│  ⑥ executor.execute_once()— 内层迭代循环（L255 → executor.py L89-204，见 §1.3）
│  ⑦ between_loop_start 记录（L261-263）
└─ 嵌套进位：list_params_SL 各层计数器（L187-218），越界复位 + 触发参数更新/rewrite（L210-216）
```

### 1.3 execute_once 内层循环（executor.py L89-204）——硬件触发核心

```
for iter in range(nbIterations)（L105-106）：
  ① StartTask DO1→DO2→AO（L109-111）——三个任务 armed，等 PFI 边沿
  ② 等 are_alldevices_ready()（L128；ControlExp_v20.py L1437-1443：
     schlagWindow digital_control/analog_control_1/2.is_ready + 10 个 AWG 窗口 .is_ready）
  ③ Arduino 写 'r'（L138-142）——同步链源头
  ④ 轮询 IsTaskDone×3（L148-158）——等硬件播完一条 DAQ 序列
  ⑤ StopTask DO1→DO2→AO（L163-166）
  ⑥ photoDiode 反馈闭环（L178，D3）
  ⑦ iter_done 信号 → GUI 进度（L174）
```

**关键语义**：`execute_once` 内 StartTask 之后**没有软件再介入**——DAQ 序列由硬件按
PFI 触发自动播放；"触发设备工作"的瞬间 = 'r'→'e' 握手到达 NI PFI 的边沿。

---

## 2. 每台设备的触发方式分类

### 2.1 分类表（32 台设备全量）

| 设备 | 触发方式 | 触发时机 | 触发"动作" | 证据 |
|---|---|---|---|---|
| **NI DAQ（taskDO1/DO2/AO）** | **硬件触发型** | 每 iteration：'e' → PFI6/7/0 上升沿 | finite burst 播放 DO1(16ch)/DO2(8ch)/AO(8ch) | executor L109-111；ControlExp L2316/L2321/L2332（PFI 触发配置）；L2342/L2346/L2367（finite+rate） |
| **PulseStreamer（Schlag Box）** | **硬件触发型** | DAQ 播放期间（与 burst 并行） | ns 级 8DO+2AO 序列播放（HARDWARE_RISING + AUTO rearm） | Schlag Digital_pulese L515-570（seq 构建）；触发模式见 legacy_page_schlag_calib.md §1 |
| **同步 Arduino（synchroArduino）** | **同步链型·源头** | 每 iteration StartTask 后（executor L138-142） | 写 'r' → TTL 10ms → Detector 触发盒 pin6 | executor L138-142；study_runtime_dual_machine.md L12 |
| **Detector 触发盒→NI** | **同步链型·中间** | 收到 'r' 后 | 'e' → pin12 → NI PFI（**最终触发权在 Detector**） | PyCam3 L4047（'e'）；L2169（pin12）；study_runtime_dual_machine.md L12/L154 |
| **Andor iXon 相机** | **同步链型·末端** | DAQ 播放期间（burst 内部） | NI 相机触发线 → interrupt0 → pin13 1ms → 外部触发曝光（exposure_sequence 默认 20ms） | PyCam3 L2143-2154（pin13）、L2174（interrupt1）、L2247（SetTriggerMode(1)）、L661（exposure_sequence） |
| **EOM 族（BlueEOM/RedEOM/RamanEOM）** | **软件配置型** | 每 SL step configInstru（burst 前） | bridge.set frequency/power/modulation（Raman 走 despacito ramp） | ThreadRunExperiment16 L687-705/L715-719/L775-776；migrator.config（t54 桥迁移） |
| **MW 族（MWCarrier/Generator_1/2）** | **软件配置型** | 每 SL step configInstru（burst 前） | bridge.set frequency（VISA GPIB::23 等） | L707-714 |
| **RF 族（TrapRF/MovingTweezer/Coolmot/Coolpush/Repump/RamanRepump/OP/PushOP/RB1-3）** | **软件配置型** | 每 SL step configInstru（burst 前） | bridge.set frequency/amplitude（含 RB1 FSK carrier/hop） | L778-840 |
| **AWG 族（AWGGenerator/AWG_BlueAOM 等）** | **软件配置型** | 每 SL step configInstru（burst 前） | bridge.set 稳态值（波形上传仅实验前——t57 结论：configInstru 不触发 updateAWG） | L712（AWG Generator）；t57/gui_awg_vsg_design.md |
| **VSG 族** | **软件配置型** | 每 SL step（若在 paramInstru） | bridge.set 稳态值 | legacy_page_awg_vsg.md V-F 表 |
| **电极 8 路（V000-V111）** | **软件配置型·批量** | 每 SL step configInstru 末（Vx/Vy/Vz 变化→全 8 路重算批量下发；单 offset 变化→仅该路） | bridge.set voltage/offset | L720-734（Vx/Vy/Vz 缓存+flag）、L735-774（8 个 offset）、L873-883（批量写） |
| **AddressingXY** | **软件配置型** | 每 SL step configInstru（burst 前） | bridge.set offset_x/offset_y | L858-860 |
| **FreezingPulse（KDT259420）** | **软件配置型** | 每 SL step configInstru（burst 前） | bridge.set frequency/power（串口 :FREQ/:POW） | L864-866 |
| **DG535×2（DelayGenerator_1/2）** | **软件配置型** | 每 SL step configDelayGenerator（burst 前） | GPIB 下发 dlay 8 通道/台（ns 级延时） | L2635-2662 |
| **photoDiode 反馈** | **软件配置型·iteration 末** | StopTask 后（executor L178） | check_and_apply 校准系数 | executor L176-178 |
| **Detector 校准文件** | **文件型** | execute_once 末尾检查 TalkToCondeTrol.dat | 收到校准请求 → 终止线程 | executor L184-200 |

### 2.2 三类划分的工程含义（改造注意）

- **软件配置型**：GUI/新架构可在 burst 前自由调度，控件动作 = `bridge.set`（现有设备页模板参数表正是这类）
- **硬件触发型**：新 GUI 只能"编辑 buffer/序列 + 展示"，不能介入播放瞬间（红线：黑盒纪律，不碰 PFI/Arduino/触发盒接线）
- **同步链型**：节奏关键路径（study_runtime_dual_machine.md L154/L162）——'r'→'e' 握手 + 相机曝光/读出 + 分析 + Refiller 支配周期速率；Detector 掌握最终触发权

---

## 3. configInstru 逐设备消费点全表（每 step 设什么、走哪）

### 3.1 configInstru 全表（ThreadRunExperiment16_Le_withelectrode.py L676-883）

| 行号 | paramInstru 名 | 目标设备 | 动作（走 migrator.config = bridge.set） |
|---|---|---|---|
| L687-690 | Red Frequency | RedEOM | config(..., ramp=True)（despacito） |
| L692-695 | Blue Frequency | BlueEOM | config(..., ramp=True) |
| L697-700 | Blue amplitude | BlueEOM | config |
| L702-705 | Red amplitude | RedEOM | config |
| L707-708 | MW Generator 1 | MWGenerator_1 | config |
| L709-710 | MW Generator 2 | MWGenerator_2 | config |
| L711-712 | AWG Generator | AWGGenerator | config |
| L713-714 | MW Carrier | MWCarrier | config |
| L715-717 | Raman frequency | RamanEOM | config（FIX-BUG 注释：旧直连端口错，bridge 用 registry 正确值） |
| L718-719 | Raman modulation | RamanEOM | configRamanEOMmodulation(j) |
| L720-734 | Vx/Vy/Vz | 电极矩阵 | 缓存进 _V[0..2] + _electrode_update_flag |
| L735-774 | V1-V8offset(Vxxx) | 电极 8 路 | 缓存进 _V_offset + _offset_update_labels |
| L775-776 | Raman amplitude | RamanEOM | configRamanamp(j) |
| L778-779 | 840 trap AOM(amp) | TrapRF | config |
| L781-782 | 840 trap FRE | TrapRF | config |
| L785-786 | moving tweezer AOM(amp) | MovingTweezer | config |
| L787-788 | moving tweezer FRE | MovingTweezer | config |
| L790-791 | coolmot AOM(amp) | CoolmotAOM | config |
| L793-794 | coolmot FRE | CoolmotAOM | config |
| L797-798 | coolpush AOM(amp) | CoolpushAOM | config |
| L799-800 | coolpush FRE | CoolpushAOM | config |
| L802-803 | repump FRE | Repump | config |
| L804-805 | repump AOM(amp) | Repump | config |
| L806-807 | raman_repump FRE | RamanRepump | config |
| L808-809 | raman_repump AOM(amp) | RamanRepump | config |
| L812-813 | Push for OP fre | PushOP | config |
| L814-815 | Push for OP amp | PushOP | config |
| L816-817 | Optical Pumping fre | OPAdapter(OpticalPumpingRF) | config |
| L818-819 | Optical Pumping amp | OPAdapter | config |
| L821-822 | RB1 fre | RB1 | config |
| L823-824 | RB1 amp | RB1 | config |
| L825-826 | RB2 fre | RB2 | config |
| L827-828 | RB2 amp | RB2 | config |
| L829-830 | RB3 fre | RB3 | config |
| L831-832 | RB3 amp | RB3 | config |
| L836-840 | RB1 FSK carrier/hop | RB1 | config（FSK 参数） |
| L858-860 | Addressing offset_x/offset_y | AddressingXY | config |
| L864-866 | freezing pulse freq/amp | FreezingPulse | config |
| L870-871 | Raman | RamanEOM | configRaman(j) |
| **L873-883** | **电极批量更新** | 电极 8 路 | flag 触发：Vx/Vy/Vz 变 → `_write_electrodes(_compute_electrode_voltages(*_V))` 全 8 路；offset 变 → 仅该路 |

> 注：`_migrator.config`（t54 桥迁移）把旧 SCPI 直连全部改走 `bridge.set(device, param, value)`
> ——**每 step 的软件配置 = 对上述设备各发一次 bridge.set**（burst 前，参数稳态值）。

### 3.2 configDelayGenerator（L2635-2662）——DG535 每 step 下发

- sim 无 visa → 跳过（L2639-2641，[SIM] 提示）
- DG1（GPIB::2，L2648）：`tsrc 1` + 8 通道 `dlay {i+2},0,{listeDelay[i]}e-9`（L2649-2652）
- DG2（GPIB::5，L2655）：同构 8 通道（L2656-2658）
- 参数源：`parent.paramDG` + `delayGeneratorWindow.add_offset_check`（L2643-2645）
- **DG 是"每 step 下发一次的配置型"——16 路 ns 级延时在 burst 前设好，播放中不变**

### 3.3 rewrite_tasks（L659-673）——NI buffer 重写

| key_parameter | 动作 | 说明 |
|---|---|---|
| Duration Step | complete_last_column + configure_timing/digital/analog | 时长变化 → 整条序列重建 |
| State DO | complete_last_column + configure_digital_value | DO 电平变化 |
| Value AO | complete_last_column + configure_analog_value | AO 电压变化 |

> rewrite_tasks 改的是 **DAQ 播放内容**（buffer），不是触发方式——硬件触发链不变。

---

## 4. 设备与 DAQ 时间轴对应

### 4.1 三区划分（一次 iteration 内）

```
时间轴（一次 iteration = 双机周期，study_runtime_dual_machine.md L31）：
├─[burst 前 · 软件配置区]───────────────────────────────────────────────┤
│  configInstru（全部软件配置型设备：EOM/MW/RF/电极/Addressing/FP）        │
│  configDelayGenerator（DG535×2）                                        │
│  rewrite_tasks（NI buffer 内容）——上一 SL step 的 L659-673              │
├─[burst 内 · 硬件同步区]────────────────────────────────────────────────┤
│  StartTask×3（armed）→ 'r'（executor L138）→ 'e'（PyCam3 L4047）        │
│  → PFI → DAQ 播放（DO1/DO2/AO，400ms 级，t15 §1.1 L3）                  │
│     └─ 同时：PulseStreamer HARDWARE_RISING 并行播放（ns 级细节）        │
│     └─ 同时：相机触发线 → pin13 → iXon 曝光（exposure_sequence，         │
│               study_runtime_dual_machine.md L3.5/L26；PyCam3 L661）     │
├─[burst 后 · 分析区]────────────────────────────────────────────────────┤
│  IsTaskDone×3（L148-158）→ StopTask×3（L163-166）                       │
│  photoDiode 反馈（L178）→ Detector 侧 grab/分析/Refiller（数十~数百 ms， │
│  支配周期速率，study_runtime_dual_machine.md L31/L162）                 │
│  校准文件检查（L184-200）→ 下一 iteration（下一轮 'r'）                  │
└────────────────────────────────────────────────────────────────────────┘
```

### 4.2 谁在 burst 内、谁在 burst 外（t15/t30 结论落地）

| 区 | 设备 | 同步性质 |
|---|---|---|
| burst 内（硬件同步） | NI DAQ 三任务、PulseStreamer、Andor iXon（曝光）、（Arduino 写 'r' 是 burst 起点） | 硬件边沿触发，无软件介入 |
| burst 前（软件配置） | EOM×3、MW×3、RF×10、电极 8、AddressingXY、FreezingPulse、DG535×2、AWG/VSG 稳态 | bridge.set 下发，step 粒度 |
| burst 后（软件/文件） | photoDiode 反馈、校准文件、Detector 分析/Refiller | iteration 末；Detector 下一帧等下一 'r' |

---

## 5. 旧版"触发即工作"完整图景（ASCII 叠加设备层）

```
用户点 Start ──► performMeasurement=True（ControlExp L2898）
                 └─► runningThread ──► scheduler.run()（scheduler.py L115）
                      └─► SuperLoop step（L166-267）
                           ├─ oneSLIteration（参数更新，L230）
                           ├─ rewrite_tasks（NI buffer 重写，L236）
                           ├─ configInstru（软件配置 20+ 台，L240 → Thread L676-883）
                           │    └─ bridge.set：EOM/MW/RF/电极/Addressing/FP/AWG/VSG 稳态
                           ├─ configDelayGenerator（DG535×2 16 路 ns 延时，L248 → L2635）
                           └─ execute_once（L255 → executor.py L89-204）
                                └─ for iter in range(nbIterations)：
                                     StartTask×3（armed，L109-111）
                                        │ 'r'（L138）─► Arduino TTL 10ms ─► Det 触发盒 pin6
                                        │                                    │ 读 'r'
                                        │ ◄────────────────── 'e'（PyCam3 L4047）
                                        │                        │ pin12 ─► NI PFI ◄── 最终触发权
                                        ▼                        ▼
                                     DAQ burst 播放（400ms 级）◄── PFI6/7/0 上升沿
                                        │ 并行：PulseStreamer ns 序列（HARDWARE_RISING）
                                        │ 并行：相机触发线 ─► interrupt0 ─► pin13 1ms
                                        │        └─► iXon 外部触发曝光（20ms，L661/L2247）
                                     IsTaskDone×3 轮询（L148-158）
                                     StopTask×3（L163-166）
                                     photoDiode 反馈（L178）＋校准文件检查（L184-200）
                                     下一 iteration（下一轮 'r' 握手）
```

**"触发瞬间"逐设备清单**（用户视角：什么时刻这台设备开始工作）：
- **Arduino**：每 iteration StartTask 后（executor L138-142）——软件写 'r'
- **NI DAQ**：每 iteration 'e' 到达 PFI 的边沿（Detector 决定时刻）
- **PulseStreamer**：与 DAQ burst 并行硬件触发（HARDWARE_RISING）
- **iXon 相机**：DAQ 播放中相机触发线 → pin13（burst 内部）
- **软件配置型 20+ 台**：每 SL step configInstru 时（burst 前）——**一次 step 只下发一次稳态值，播放中不变**
- **DG535×2**：每 SL step configDG（burst 前）
- **Detector（Detektor 程序）**：每 iteration 读 'r' → 实验（帧采集+分析+Refiller）→ 等下一 'r'；**SuperLoop 结构对它透明**（study_runtime_dual_machine.md L90）

---

## 6. 改造含义（一句话）

- 新 GUI 的"设备控制"只对应**软件配置型**路径（bridge.set）——设备页模板参数表已实现；
- 时序图/状态显示应标注**硬件触发型与同步链型**的触发瞬间（'r' tick、PFI、曝光窗口），
  但**不提供介入控件**（黑盒纪律，study_runtime_dual_machine.md L241）；
- 暂停/继续最小粒度 = iteration（executor StopTask 后 L163-166，t15 §7.2）；
- Detector 侧最终触发权与自主触发（原子数条件/DoExperiment.dat）是改造不可触碰的红线。
