# 设备盘点基线（第一轮审计成果固化）

> ⚠️ **文档状态：已被 `device_inventory.md`（权威版）取代**——
> 内容已并入权威文档，本文件保留仅为历史参考，勿以此为准做新工作。
> 新增设备层桥接工作（DeviceSpec/适配器）一律以 `device_inventory.md` 为准。

> 来源：timing-control-audit 团队（首轮审计）device-inventory + thread-analyst 报告
> 基准：git HEAD `1a35ff8` 正式版；地址以正式版为准
> 用途：设备层桥接（方向 C）的 DeviceSpec/适配器映射表原料基线；
>       C1 盘点任务在此基础上**验证与扩充**（驱动方法签名/调用点），不重复盘点。

---

## 1. 程序架构 → 设备映射总览

| 标签页 (Tab) | initTab_ | 实例化对象 | 实际控制设备 |
|---|---|---|---|
| DAOcontrol | initTab_DAOcontrol | DAOControl_1.ControlDAO | (UI) DO/AO 时序编辑面板；硬件配置在 initialize_NIcards() |
| DelayGenerator | initTab_DelayGenerator | WindowDelayGenerator_v2_Cheng | 2× Delay Generator（GPIB::2 / GPIB::5） |
| Instruments | initTab_Instruments | WindowAddInstruments8_kj1_withelectrode | 注册表 50+ 仪器名 → 线程按名调用 VISA 资源 |
| Loops | initTab_Loops | WindowAddLoops11_Le_withelectrode | (UI) SuperLoop 编辑 |
| AWG | initTab_AWG | WindowAWG_with_Siglent_Cheng + 6 独立 AWG 窗口 | 7 台 AWG |
| VSG | initTab_VSG | VSG_SinolinkSLVS44A_Tab_Le_v1 | 1 台 Sinolink SLVS44A（活动）；SMM100A/KSWVSG02 备选 |
| Schlag | initTab_Schlag | WindowSchlag_Cheng | Swabian PulseStreamer 8/2 |
| Calibrations | initTab_Calibrations | WindowCalibrations_v2_Cheng | (UI) 校准流程 |
| — | initialize_NIcards | PyDAQmx.Task | 2 张 NI 卡（Dev1=PCI-6534 DO，Dev2=PCI-6713 AO） |

## 2. 任意波形发生器（AWG）— 7 台

| # | 型号 | 地址/接口 | 通道 | 角色 | 控制模块 |
|---|---|---|---|---|---|
| AWG#1 | Siglent SDG（LAN） | `TCPIP0::192.168.1.22::inst0` | CH1 | Blue 激光 AOM 420nm | WindowAWG_with_Siglent → newAWG_control_Rydberg_Cheng.OneAWG(CH1) |
| AWG#1 | 同上 | 同上 | CH2 | Red 激光 AOM 1013nm | 同上 OneAWG(CH2) |
| AWG#2 | Siglent SDG6000X（LAN） | `TCPIP0::192.168.1.24::inst0` | CH1 | AOM Addressing | AWG_AOM_Addressing_Cheng_1 |
| AWG#3 | Siglent SDG6000X（USB） | `USB0::0xF4EC::0x1101::SDG6XEBX5R0395` | CH2 | Single Addressing | AWG_singleAddressing_Cheng |
| AWG#4 | SDG6000X（USB, 250MHz） | `USB0::0xF4EC::0x1101::SDG6XFCQ6R0607` | CH2 | Single Addressing 250MHz | AWG_singleAddressing_250MHz_Cheng |
| AWG#5 | SDG6000X（USB） | `USB0::0xF4EC::0x1101::SDG6XEBX5R0397` | CH1 | SP_MW | AWG_SP_MW_Cheng |
| AWG#6 | SDG6000X（USB） | 同上 R0397 | CH2 | SP_MW_DC | AWG_SP_MW_DC_Cheng |
| AWG#7 | SDG6000X（USB） | `USB0::0xF4EC::0x1101::SDG6XEBX5R0395` | CH2 | PD_MW | AWG_PD_MW_Cheng |

> 旧版 AWGpanel_v6/v8/v9 与 WindowAWG_common_tab_v2 定义过 Keysight 33600/MXG 等地址，属 legacy。

## 3. 矢量信号发生器（VSG）

| # | 型号 | 接口 | 地址 | 角色 | 控制模块 |
|---|---|---|---|---|---|
| VSG-A（活动） | Sinolink SLVS44A | HISLIP + TCP 5025 | `TCPIP::192.168.1.27::HISLIP0` + :5025 | 微波 I/Q 上变频 → Rydberg | VSG_SinolinkSLVS44A_Tab_Le_v1 → control_MW_v6_Le.OneVSG |
| VSG-B（备选） | R&S SMM100A | USB TMC | `USB0::0x0AAD::0x0277::101586` | 微波 I/Q（已替换） | VSG_SMM100A_control_MW_v2_Cheng |
| VSG-C（备选） | KSWVSG02 | TCPIP VXI-11 | `TCPIP0::192.168.1.27::inst0` | 备选 VSG | VSG_KSWVSG02_control_MW_v2_guo_kj |

> barbutils.py 生成 BARB 波形（主要给 Sinolink SLVS44A）。

## 4. NI DAQ 卡 — 2 张（时序硬件骨干）

| 设备 | 型号 | 任务 | 通道 | 触发 | 速率 | 角色 |
|---|---|---|---|---|---|---|
| Dev1 | PCI-6534 | taskDO1 | port0+1（16 DO） | `/Dev1/PFI6` Rising | 1MHz | 16 路时序数字 |
| Dev1 | PCI-6534 | taskDO2 | port2（8 DO） | `/Dev1/PFI7` Rising | 1MHz | 8 路数字 |
| Dev2 | PCI-6713 | taskAO | ao0:7（±10V） | `/Dev2/PFI0` Rising | 500kHz | 8 路模拟时序 |

## 5. Schlag Box = Swabian PulseStreamer 8/2（1 台）

- 192.168.1.5:8050 JSON-RPC；8 数字（ch0-7）+ 2 模拟（a0/a1 电极偏置）
- 控制：WindowSchlag_Cheng + Analog_pulese_Cheng + Digital_pulese_v3_Cheng；legacy pulse_streamer_jrpc.py

## 6. Delay Generator — 2 台（GPIB::2 / GPIB::5，各 8 通道）

- SCPI `tsrc 1`（外部触发）+ `dlay {ch},{ref},{delay}e-9`
- 控制：WindowDelayGenerator_v2_Cheng + 线程 configDelayGenerator（get_delay_table 解析 8×6 表）

## 7. 辅助设备（GPIB/USB/LAN SCPI 频率合成器）

| 设备 | 接口 | 地址 | 角色 |
|---|---|---|---|
| MW Generator 1 | GPIB | ::23 | 微波源 #1（`FREQ {freq}e6`） |
| MW Generator 2 | GPIB | ::24 | 微波源 #2 |
| MW Carrier | GPIB | ::19 | 微波载波 |
| Keysight 电控 AWG | USB | `0x0957::0x2C07::MY52810696` | Vy/Vz（`SOUR2:VOLTage:OFFSet`） |
| Keysight 电控 AWG 2 | GPIB | `GPIB0::10` | Vx |
| Keysight AWG 3 | USB | `0x0957::0x5407::MY53700323` | 频率合成 |
| Raman 频率合成器 | TCP | 192.168.1.16:5025 | SCPI 调试 |

## 8. 3D 电极阵列（v16 独有）— 8×SDG2042X C1/C2

| 电极 | IP | 通道 |
|---|---|---|
| V001/V011 | 192.168.1.32 | C1/C2 |
| V000/V010 | 192.168.1.33 | C1/C2 |
| V100/V110 | 192.168.1.34 | C1/C2 |
| V101/V111 | 192.168.1.35 | C1/C2 |

## 9. 逻辑仪器注册表（WindowAddInstruments8 INSTRUMENT_UNITS，50+ 项）

类别：激光频率/幅度、MW Gen1/2/Carrier、Addressing fre/amp/offset、RB1/2/3 fre/amp + FSK、AOM 幅度/频率（840 trap/moving tweezer/coolmot/coolpush/repump/raman_repump/RB）、电极偏置 Vx/Vy/Vz/V*offset、Raman frequency/amplitude/modulation、Push/OP fre/amp、freezing pulse、双参数 Raman。

## 10. 线程内驱动方法分发表（configInstru 调度，桥接映射原料）

> 来源：thread-analyst t2 报告。paramInstru 名 → 调用方法 → 通信 → 设备。

| paramInstru 名 | 调用方法 | 通信 | 设备 |
|---|---|---|---|
| Red Frequency | configRedEOM | socket 192.168.1.45:5025 | 红光激光器 |
| Blue Frequency / amplitude | configBlueEOM / configBlueamp | socket 192.168.1.19:5025 | 蓝光 |
| MW Generator 1/2 | configMWGenerator_1/2 | GPIB::23/::24 | 微波源 |
| AWG Generator | configAWGGenerator | USB Keysight | 一台 AWG |
| MW Carrier | configMWCarrier | GPIB::19 | 微波载波 |
| Raman frequency/modulation/amplitude | configRamanEOM / configRamanEOMmodulation / configRamanamp | socket 192.168.1.16:2000 / :5025 | Keysight EOM |
| 840 trap AOM amp/FRE | configtrapamp2 / configtrapfre2 | socket 192.168.1.18:5025 | 陷阱射频 |
| moving tweezer AOM | configmov_tweamp1 / fre1 | socket 192.168.1.18:5025 | 移动光镊 |
| coolmot AOM | configcoolmotamp1 / fre1 | socket 192.168.1.11:5025 | 冷却 |
| coolpush AOM | configcoolpushamp2 / fre2 | socket 192.168.1.11:5025 | 推冷 |
| repump FRE/amp | configrepumpfre1 / amp1 | socket 192.168.1.2:5025 | 再泵浦 |
| raman_repump FRE/amp | configramanrepumpfre2 / amp2 | socket 192.168.1.2:5025 | 拉曼再泵浦 |
| Push for OP / OP | configPushOPfre1/amp1 / configOPfre2/amp2 | socket 192.168.1.31:5025 | OP push |
| RB1/2/3 fre/amp | configRB1/2/3fre/amp | socket 192.168.1.23/24:5025 | Rydberg 边带 |
| RB1 FSK carrier/hop | configRB1FSK_fre1/2 | socket 192.168.1.23:5025 | FSK 调制 |
| Addressing fre/amp | configAddressingfre/amp | socket 192.168.1.24:5025 | Addressing |
| Addressing offset_x/y | set_trap_x/y_offset | socket 192.168.1.7:5025 | Addressing XY（XADJUST/YADJUST） |
| freezing pulse freq/amp | set_freezing_pulse_freq/amp | serial COM5/115200 | KDT259420 冻结脉冲 |
| Vx/Vy/Vz + V*offset | _write_electrodes(_compute_electrode_voltages) | TCP:5025 | SDG2042X 电极×8 |
| 延迟发生器 | configDelayGenerator（get_delay_table） | GPIB::2/::5 | DG×2 |

> 通用 socket：`_common_socket_config`（L2213-2323）——频率按 1MHz 步进渐进（despacito）避免跳模。

## 11. 盘点发现（供桥接设计参考）

1. 大量设备是 **socket:5025 SCPI**（EOM/激光/边带/电极）——同一通信方式、不同命令；适配器按设备映射。
2. **串口设备**：Arduino（同步 'r' 触发，COM3）、freezing pulse KDT259420（COM5）——SerialPort 类。
3. **SDK 型**：PulseStreamer（pulsestreamer SDK/JSON-RPC）、NI（PyDAQmx）——不走 SCPI，适配器直连。
4. Rydberg Blue/Red 4 个配置函数已注释封存（#todo 20251210）——桥接时标记"未启用"。
5. photoDiode 反馈未接通（信号存在无实现）——桥接可为未来反馈留 SetpointPort 扩展点。
6. VSG（Sinolink）不在主线程 configInstru 直接调用链内（GUI 触发）——桥接需覆盖 GUI 路径。
