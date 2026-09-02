# 设备全景盘点表（权威版，C1 扩充）

> **文档状态**：本文件是设备清单的**权威/唯一现行版**——
> 已并入第一轮审计（timing-control-audit）的设备清单与 configInstru 驱动方法分发表
> （见 `device_inventory_baseline.md` 的历史内容），并扩充了驱动方法/调用点/SCPI 前缀。
> 新增设备层桥接工作（DeviceSpec/适配器）一律以本文件为准。
>
> 生成时间：基于 Controller 仓库（git rev 约 985397d）的只读扫描。  
> 覆盖范围：`sim/instrument_registry.json`、`devices/`、`gui/dao/`、`experiment/ThreadRunExperiment16_Le_withelectrode.py`、各 archive 线程。  
> 仅分析驱动方法与通信方式，不深入业务逻辑。

---

## 目录

- [1. NI DAQ 卡](#1-ni-daq-卡)
- [2. 微波发生器 ×3](#2-微波发生器-3)
- [3. EOM（电光调制器）×3](#3-eom-电光调制器-3)
- [4. VSG / AWG — Siglent SDG2042X](#4-vsg--awg--siglent-sdg2042x)
- [5. VSG — Sinolink SLVS44A / Rohde&Schwarz SMM100A](#5-vsg--sinolink-slvs44a--罗德施瓦茨-smm100a)
- [6. VSG — K&S KSWVSG02](#6-vsg--ks-kswvsg02)
- [7. 3D 电极 SDG2042X ×8](#7-3d-电极-sdg2042x-8)
- [8. 延时发生器 DG535 ×2](#8-延时发生器-dg535-2)
- [9. 其他 RF 射频生成器（Siglent SDG，TCP socket）](#9-其他-rf-射频生成器siglent-sdgtcp-socket)
- [10. PulseStreamer 脉冲序列器](#10-pulsestreamer-脉冲序列器)
- [11. Arduino 同步触发板](#11-arduino-同步触发板)
- [12. NI DAQ 输出 → AOM/EOM 驱动器](#12-ni-daq-输出--aomeom-驱动器)
- [附录 A：调用点速查表](#附录-)a调用点速查表)
- [附录 B：SCPI 命令前缀汇总](#附录-bscpi-命令前缀汇总)
- [附录 C：盘点发现](#附录-c盘点发现)

---

## 1. NI DAQ 卡

| 字段 | 内容 |
|------|------|
| **设备角色** | NI 数据采集卡，24 路数字输出（DO）+ 8 路模拟输出（AO） |
| **驱动模块** | `PyDAQmx_fake.py`（sim-mode）、真实 `PyDAQmx`（hardware） |
| **关键类/函数** | `Task()` — 创建任务；`DAQmx_Val_…` 常量；`TimelineRecorder`；`fire_trigger()` |
| **通信方式** | NI-DAQmx C API（通过 ctypes / PyDAQmx Python wrapper） |
| **物理地址** | DO: `/Dev1/port0:2/line0:7`（24 线）；AO: `/Dev2/ao0:7`（8 通道） |
| **主要调用者** | `ThreadRunExperiment16.runOneMeasurement()` — `taskDO1.StartTask()`, `taskDO2.StartTask()`, `taskAO.StartTask()` |
| **备注** | sim-mode 下走 `PyDAQmx_fake`（软件时钟），产出 timeline CSV |

---

## 2. 微波发生器 ×3

### 2.1 MWGenerator\_1
| 字段 | 内容 |
|------|------|
| **设备角色** | 微波频率合成器 #1（Rydberg 跃迁等） |
| **驱动模块** | inline in `ThreadRunExperiment16.configMWGenerator_1()` |
| **方法** | `.open_resource("GPIB::23")` → `.write(f'FREQ {freq}e6')` |
| **通信方式** | VISA-GPIB (`pyvisa`)，地址 `GPIB::23` |
| **SCPI 命令** | `FREQ {val}e6` |
| **调用者** | `configInstru()` → `configMWGenerator_1(j)` |

### 2.2 MWGenerator\_2
同 MWGenerator\_1，地址 `GPIB::24`。

### 2.3 MWCarrier
地址 `GPIB::19`，命令 `FREQ {val} MHz`。

> 三台均为 Keysight AWG 兼容仪表，SCPI 族 `keysight_awg`（`_CMD_TABLE_FACTORIES`）。

---

## 3. EOM（电光调制器）×3

### 3.1 BlueEOM
| 字段 | 内容 |
|------|------|
| **设备角色** | 蓝光 EOM 频率/幅度控制 |
| **驱动模块** | `_common_socket_config(ip="192.168.1.19", port=5025)` |
| **通信方式** | Raw TCP socket，IP `192.168.1.19:5025` |
| **SCPI 命令** | `:SOUR:FREQ {val} MHz` / `:SOUR:POW {val} DBM`（频率验证 `:SOUR:FREQ?`，幅度 `:SOUR:POW?`） |
| **调用者** | `configBlueEOM()`, `configBlueamp()`, `configRedEOM()`, `configRedamp()` |

### 3.2 RedEOM
同上，IP `192.168.1.45:5025`。

### 3.3 RamanEOM
IP `192.168.1.16:2000`（注意端口不同），SCPI 命令同上。

> 三者均用 `keysight_eom_table` 命令表注册到 Engine。

---

## 4. VSG / AWG — Siglent SDG2042X

该设备在两个场景出现：作为独立波形发生器，以及作为电极控制单元。

| 字段 | 内容 |
|------|------|
| **设备角色** | 任意波形/正弦波发生器（用于 AOM 驱动、Trap RF 等） |
| **驱动模块** | `newAWG_control_*_Cheng.py`（活动）; `AWGpanel_v{6,8,9}_RM_Cheng.py`（legacy GUI） |
| **类名** | `OneAWG(parent, awg_name, index_channel)` |
| **核心方法** | `reset_AWG()`, `usual_setting_AWG()`, `send_singlet_waveform()`, `get_singlet_waveform()`, `change_waveform(args)` |
| **通信方式** | VISA-GPIB/TCP (`pyvisa`)，实例化时传入 `awg_name`（如 `'TCPIP::192.168.1.27::HISLIP0::INSTR'`） |
| **SCPI 命令** | `*RST`, `*CLS`, `C{N}:OUTP ON` (开关), `C{N}:BSWV WVTP,SINE/DC` (波形类型), `C{N}:BSWV AMP,{val}`, `C{N}:BSWV FRQ,{val}`, `C{N}:BSWV OFST,0`, `C{N}:BSWV PHSE,0`, `C{N}:WVDT WVNM,...,FREQ,...,AMPL,...,OFST,...,PHASE,...,WAVEDATA,...` (自定义波形写入), `C{N}:ARWV NAME,...` (加载波形), `WVDT? user,...` (回读查询) |
| **通道** | 单通道（`index_channel='1'`），部分 legacy 使用 `C1` |
| **调用者** | `gui/windows/WindowAddInstruments8_kj1_withelectrode.py`（GUI）；`ThreadRunExperiment16.configInstru()`（间接：Vx/Vy/Vz 走专用 config_AWG_V* 方法） |

---

## 5. VSG — Sinolink SLVS44A / Rohde&Schwarz SMM100A

| 字段 | 内容 |
|------|------|
| **设备角色** | 矢量信号发生器（IQ 调制、多段波形播放） |
| **驱动模块** | `devices/vsg/VSG_SinolinkSLVS44A_control_MW_v6_Le.py`（活动）；`VSG_SmolinkSLVS44A_Tab_Le_v1.py`（GUI tab）；`legacy/VSG_SinolinkSLVS44A_control_core_Le_1.py`（旧版） |
| **类名** | `OneAWG(parent, awg_name, index_channel)` |
| **核心方法** | `connect_vsg()`（持久 VISA+TCP 双连接）、`disconnect_vsg()`、`send_VSG_waveform(args, file_name, vsg_file_path)`、`send_VSG_waveform_ref()`、`change_waveform(args)`、`create_VSG_waveform(args, file_name)`、`usual_setting_AWG()`、`reset_AWG()`、`updateAWG()` |
| **通信方式** | **双路径**：<br>① VISA-GPIB: `rm.open_resource(awg_name)` （`TCPIP::192.168.1.27::HISLIP0::INSTR` 或 `USB0::0xF4EC...`）<br>② Raw TCP socket: `socket.connect(('192.168.1.27', 5025))` 上传 `.wv` 文件<br>③ FTP（已弃用注释中） |
| **SCPI 命令** | `*IDN?`, `*RST`, `*CLS`, `SOURce{N}:BB:ARBitrary:STATe 0/1`, `SOURce{N}:IQ:STATe 0`, `SOURce{N}:FREQuency {val}Hz/MHz`, `SOURce{N}:POWer:LEVel:IMMediate:AMPlitude {val}`, `SOURce{N}:BB:POFFset {phase}`, `OUTPut{N} on/off`, `C{N}:OUTP ON`, `C{N}:BursTWaVe STATE,ON`, `C{N}:WVDT WVNM,...,WAVEDATA,...`, `C{N}:ARWV NAME,...` |
| **波形格式** | `.wv` SMU-WV 二进制格式（TYPE/CLOCK/SAMPLES/I-Q raw bytes） |
| **调用者** | `WindowAddInstruments8_kj1_withelectrode.AWG_window` → tab 内 `OneAWG` |

---

## 6. VSG — K&S KSWVSG02

| 字段 | 内容 |
|------|------|
| **设备角色** | Kuong Shin 矢量信号发生器（备用/旧系统） |
| **驱动模块** | `devices/vsg/legacy/VSG_KSWVSG02_control_MW_v2_guo_kj.py` |
| **状态** | **Legacy** — 被 Sinolink 替代 |
| **SCPI 命令** | 与 Sinolink 类似：`*RST`, `*CLS`, `FREQ`, `C{N}:BurstWave`, `C{N}:WVDT`, `C{N}:ARWV` |
| **通信方式** | VISA-GPIB |

---

## 7. 3D 电极 SDG2042X ×8

| 字段 | 内容 |
|------|------|
| **设备角色** | 8 个 SDG2042X 产生三色电极势阱（Vx/Vy/Vz + offset），每个对应一个电极标签 Vijk |
| **驱动模块** | inline in `ThreadRunExperiment16._write_electrodes(voltages)` + `_compute_electrode_voltages()` |
| **设备清单** | V000(IP:192.168.1.33), V001(192.168.1.32), V010(192.168.1.33), V011(192.168.1.32), V100(192.168.1.34), V101(192.168.1.35), V110(192.168.1.34), V111(192.168.1.35) |
| **通信方式** | Raw TCP socket，每设备独立连接 `IP:5025` |
| **SCPI 命令** | `C{1|2}:OUTP OFF,LOAD,HZ` → `C{1|2}:BSWV WVTP,DC,OFST,{volt}` → `C{1|2}:OUTP ON` |
| **调用者** | `configInstru()` → 当 Vx/Vy/Vz 或 offset 变化时调用 `_write_electrodes()`；也可手动 `set_V()`, `set_V_offset()`, `init_electrodes()`, `get_V()` |
| **注册状态** | ✅ t22 已完成：8 个 Vijk 全部注册进 SCPI Engine（`register_3d_electrode_devices`） |

---

## 8. 延时发生器 DG535 ×2

| 字段 | 内容 |
|------|------|
| **设备角色** | SRS DG535 延时发生器，为 DO/AO 时序提供精确触发延迟 |
| **驱动模块** | `ThreadRunExperiment16.configDelayGenerator()` |
| **通信方式** | VISA-GPIB（DG1: `GPIB::2`, DG2: `GPIB::5`） |
| **SCPI 命令** | `tsrc 1`（选择内部触发源），`dlay {ch},{ref},{delay}e-9`（设置通道延迟） |
| **调用者** | `configInstru()` → `configDelayGenerator()` |
| **备注** | DG535 协议不在 keysight_awg/keysight_eom 族，需单独命令表（`dg535_table`） |

---

## 9. 其他 RF 射频生成器（Siglent SDG，TCP socket）

这些是"直接 socket 拼接 SCPI"的设备，未接入 instrument_registry，也未注册到 Engine。

| 设备 | IP | Port | 用途 | 命令 |
|------|----|------|------|------|
| **Trap RF** | 192.168.1.18 | 5025 | Trap 陷阱 RF 频率/幅度 | `C2:BSWV FRQ,{val}Hz`, `C2:BSWV AMP,{val}Vpp`, `C2:OUTPut LOAD,50` |
| **Optical Pumping RF** | 192.168.1.31 | 5025 | OP 光学泵浦 RF | `C2:BSWV FRQ,{val}Hz`, `C2:BSWV AMP,{val}Vpp` |
| **Addressing 电脑** | 192.168.1.7 | 5025 | 计算机远程控制（X/Y 调整） | 非 SCPI 协议！`XADJUST,{val}`, `YADJUST,{val}` |
| **Raman Modulation** | TBD | 5025 | 拉曼调制（registry 中有项但 IP 未知） | 预期 Siglent `C1/C2:BSWV` 系列 |

---

## 10. PulseStreamer 脉冲序列器

| 字段 | 内容 |
|------|------|
| **设备角色** | Schlag Box / PulseStreamer 8/2，生成高精度数字+模拟脉冲序列 |
| **驱动模块** | `devices/pulse/pulse_streamer_jrpc.py` |
| **类名** | `PulseStreamer(ip_hostname='pulsestreamer')` |
| **核心方法** | `constant(pulse)`, `stream(seq, n_runs, final)`, `startNow()`, `reset()`, `rearm()`, `selectClock(source)`, `setTrigger(start, mode)`, `isRunning()`, `hasFinished()`, `getDebugRegister()`, `setNetworkConf(...)`, `enableStaticIP(...)` |
| **通信方式** | JSON-RPC over HTTP (`http://ip:8050/json-rpc`)，使用 `tinyrpc` 库 |
| **数据编码** | 脉冲序列 `(time_ns, channel_mask, analog0_volts, analog1_volts)` → struct.pack → base64 |
| **调用者** | `devices/analog/Analog_pulese_Cheng.py`（`self.parentGui.pulser.stream(...)`, `.startNow()`）；`Digital_pulese_v3_Cheng.py`（`self.parentGui.pulser.stream(...)`, `.setDigital/ch`, `.startNow()`）；`gui/dao/AOPanel_1.py`, `DOPanel_1.py` |

---

## 11. Arduino 同步触发板

| 字段 | 内容 |
|------|------|
| **设备角色** | Detektor 同步触发（发送 'r' 字符开始测量） |
| **驱动模块** | builtin `serial.Serial(port, baudrate, timeout)` — 标准 pyserial |
| **方法** | `ser.write(bytearray(msg, 'ascii'))` |
| **通信方式** | Serial/COM，port=`COM3`, baudrate=115200 |
| **调用者** | `ThreadRunExperiment16.runOneMeasurement()` — `synchroArduino.write(b'r')` |
| **sim-mode** | `instrument_registry.json` 中 alias 为 `synchroArduino`，driver 为 `DummySerial` |

---

## 12. GUI 窗口面板（设备控制面板）

| 文件 | 角色 | 关联设备 |
|------|------|----------|
| `gui/dao/DOPanel_1.py` | 数字输出面板 | Digital_channel（8 通道脉冲 timing）→ PulseStreamer |
| `gui/dao/AOPanel_1.py` | 模拟输出面板 | One_analog_channel（AWG 波形生成）→ PulseStreamer |
| `gui/dao/DAOControl_1.py` | DAO 综合控制器 | 协调 DO+AO |
| `gui/dao/legacy/` | 旧版 DAO 界面 | - |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | 仪器配置主窗口 | VSG(AWG) tab、DelayGenerator tab、Schlag box tab |
| `gui/windows/WindowCalibrations_v2_Cheng.py` | 校准窗口 | 可能含 AOM/EOM 校准参数 |
| `gui/windows/WindowDelayGenerator_v2_Cheng.py` | 延迟发生器 GUI | DG535 参数输入 |
| `gui/windows/WindowSchlag_Cheng.py` | Schlag Box (PulseStreamer) GUI | Digital_channel → PulseStreamer |
| `gui/windows/WindowAddLoops11_Le_withelectrode.py` | Loop 控制窗口 | - |

---

## 附录 A：调用点速查表

```
ThreadRunExperiment16.configInstru()          → 所有仪器的单次配置入口
├─ configRedEOM(index)                        → GPIB:45:5025 :SOUR:FREQ/POW
├─ configBlueEOM(index)                       → GPIB:19:5025 :SOUR:FREQ/POW
├─ configRedamp(index)                        → GPIB:45:5025 :SOUR:POW
├─ configBlueamp(index)                       → GPIB:19:5025 :SOUR:POW
├─ configRamanEOM(index)                      → GPIB:16:2000 SOUR:FREQ
├─ configRamanamp(index)                      → GPIB:16:5025 SOUR:POW
├─ configMWGenerator_1(index)                 → GPIB::23 FREQ
├─ configMWGenerator_2(index)                 → GPIB::24 FREQ
├─ configMWCarrier(index)                     → GPIB::19 FREQ
├─ configAWGGenerator(index)                  → USB0::0x0957::0x5407 SOUR*:FUNC/FREQ/VOLT/POW/OUTP
├─ configDelayGenerator()                     → GPIB::2, GPIB::5 tsrc/dlay
├─ config_AWG_Vx(index)                       → GPIB0::10 SOUR1:VOLTage:OFFSet
├─ config_AWG_Vy(index)                       → USB0::0x0957::0x2C07 SOUR1:VOLTage:OFFSet
├─ config_AWG_Vz(index)                       → USB0::0x0957::0x2C07 SOUR2:VOLTage:OFFSet
├─ _write_electrodes(voltages)                → 8×TCP:5025 C{1|2}:BSWV WVTP,DC,OFST
└─ ... (10+ 个 AOM 相关 configXXX 方法)        → TCP:5025 各种 Siglent SCPI

ThreadRunExperiment16.runOneMeasurement()      → 实验测量循环
├─ taskDO1.StartTask() / taskDO2.StartTask() / taskAO.StartTask() → PyDAQmx
├─ synchroArduino.write('r')                  → Serial COM3
├─ IsTaskDone() → StopTask()                  → PyDAQmx
└─ 等待 gui/dao 组件 is_ready 标志              → Analog/Digital panel → pulser.stream()

gui/dao/AOPanel_1.One_analog_channel.change_waveform() → PulseStreamer.stream()
gui/dao/DOPanel_1.Digital_channel.send_waveform()       → PulseStreamer.stream()
```

---

## 附录 B：SCPI 命令前缀汇总

| 厂商/协议 | 命令前缀 | 用途 | 涉及设备 |
|-----------|---------|------|---------|
| **Keysight EOM** | `:SOUR:FREQ [val] [MHz]` | 设频率 | BlueEOM, RedEOM, RamanEOM |
| | `:SOUR:POW [val] [DBM]` | 设功率 | BlueEOM, RedEOM, RamanEOM |
| | `:SOUR:FREQ?` | 查频率 | BlueEOM, RedEOM, RamanEOM |
| | `:SOUR:POW?` | 查功率 | BlueEOM, RedEOM, RamanEOM |
| **Keysight AWG** | `FREQ [val]e6` / `FREQ [val] MHz` | 设载频 | MWGenerator_1/2, MWCarrier, AWGGenerator |
| | `SOUR1:FUNC DC/SINE` | 波形类型 | AWG_Vx/Vy/Vz |
| | `SOUR{1|2}:VOLTage:OFFSet [val] mV` | 直流偏移 | AWG_Vx/Vy/Vz |
| | `SOUR{1|2}:POWer:Level:Immediate:Amplitude [val]` | 功率 | - |
| **Siglent SDG** | `C{1|2}:OUTP ON/OFF` | 通道输出开关 | 所有 SDG2042X |
| | `C{1|2}:OUTP OFF,LOAD,HZ` | 关输出+设 Hi-Z | 电极 |
| | `C{1|2}:BSWV WVTP,SINE/DC` | 基本波形类型 | 所有 SDG |
| | `C{1|2}:BSWV AMP,{val}` | 振幅（基本波形） | 所有 SDG |
| | `C{1|2}:BSWV FRQ,{val}Hz` | 频率（基本波形） | Trap RF, OP RF |
| | `C{1|2}:BSWV OFST,[val]` | 偏移 | 电极 DC |
| | `C{1|2}:BSWV PHSE,0` | 相位 | SDG |
| | `C{1|2}:WVDT WVNM,...,FREQ,...,AMPL,...,OFST,...,PHASE,...,WAVEDATA,...` | 自定义波形定义 | 所有 SDG |
| | `C{1|2}:ARWV NAME,wave1` | 激活任意波形 | 所有 SDG |
| | `WVDT? user,...` | 查询波形 | SDG |
| **R&S SMM100A** | `SOURce{N}:BB:ARBitrary:STATe 0/1` | 任意波形使能 | Sinolink/SMM100A VSG |
| | `SOURce{N}:IQ:STATe 0` | IQ 调制开关 | Sinolink VSG |
| | `SOURce{N}:FREQuency [val]Hz` | 载频 | VSG |
| | `SOURce{N}:POWer:Level:Immediate:Amplitude [val]` | 功率 | VSG |
| | `:MMEMory{N}:DATA "path",#{len}{data}` | 上传文件(TCP) | VSG |
| **DG535** | `tsrc 1` | 触发源选择 | DelayGenerator |
| | `dlay {ch},{ref},{delay}e-9` | 通道延迟 | DelayGenerator |
| **VSG .wv 格式** | `{TYPE: SMU-WV,0}`, `{CLOCK:...}`, `{SAMPLES:...}` | 波形文件头 | VSG |

---

## 附录 C：盘点发现（供桥接设计参考）

### C1. 通信模式混乱
当前代码存在 **4 种完全不同的通信模式**混合使用：
1. **VISA-GPIB/USB** (`pyvisa`) — MWGenerator、DelayGenerator、AWG_V*/AWGGenerator
2. **Raw TCP socket + SCPI** (`socket.socket`) — BlueEOM/RedEOM/RamanEOM/Trap RF/OP RF/电极
3. **JSON-RPC over HTTP** (`tinyrpc`) — PulseStreamer
4. **Serial** (`serial.Serial`) — Arduino

桥接层需要统一抽象接口，但目前每种都有独立的连接管理、超时处理、错误恢复逻辑。

### C2. 临时 socket 连接 vs 持久连接
- EOM/RF/电极：**每次配置都新建 socket 连接并立即关闭**（`connect → sendall → recv → close`），效率低且易超时
- VSG：有 `connect_vsg()`/`disconnect_vsg()` 持久连接管理，但未在所有调用路径使用
- Bridge 设计应考虑连接池/单例

### C3. 未注册的隐藏设备
以下设备在 ThreadRunExperiment16 中被调用但**不在 instrument_registry.json**：
- 192.168.1.18 (Trap RF)
- 192.168.1.31 (Optical Pumping RF)
- 192.168.1.7 (Addressing 电脑 — 非 SCPI，自定义协议!)
- 192.168.1.16:2000 (RamanEOM 端口特殊)

### C4. 大量重复代码
`configtrapfre2()`、`configOPfre2()`、`configCoolmotfre1()` 等 **30+ 个 configXXX 方法**高度相似，都是：
```python
socket.connect((IP, PORT)); send(cmd); recv(); close()
```
唯一的变量是 IP、端口和具体命令。`_common_socket_config()` 是最近的重构尝试但覆盖了不完整。

### C5. SCPI 命令不标准化
- RamanEOM 用 `:SOUR:FREQ {val} MHz`（带单位字符串）
- Trap RF 用 `C2:BSWV FRQ,{val}Hz`（无空格，带 Hz 后缀）
- MWGenerator 用 `FREQ {val}e6`（无冒号前缀）
- Addressing 电脑用 `XADJUST,{val}`（根本不是 SCPI）

Bridge 层的命令表必须覆盖所有这些变体。

### C6. Legacy 代码泛滥
- `devices/awg/legacy/`: 3 个旧版 AWG 面板
- `devices/vsg/legacy/`: 5 个旧版 VSG 驱动
- `experiment/archive/`: 7 个旧版实验线程
- 同一类设备（如 SDG2042X）在 legacy 和活动代码中的 SCPI 调用差异大

### C7. 电极驱动的特殊性
`_write_electrodes()` 是 **逐设备隔离异常** 的设计（try/except 在循环内），这是合理的——单个电极失败不应影响其余。Bridge 层应保持此特性。

### C8. PulseStreamer 依赖 tinyrpc
PulseStreamer 强依赖 `tinyrpc` 库（Python 2/3 分支条件不同），Bridge 层可能需要提供模拟实现。

### C9. simulate_mode 基础设施完备
`t2+t5+t22` 已完成完整的 sim-mode 基础设施：`PyDAQmx_fake`、Fake Pyserial、SCPI Engine + register_all_from_registry、8 电极全注册、wire install() 自动生效。Bridge 的 sim 路径应利用已有设施而非重建。

### C10. instrument_registry.json 可作桥接配置源
现有注册表已包含所有设备的元数据（地址、端口、cmd_table、scpi_family），Bridge 层可直接读取此 JSON 构建路由表。
