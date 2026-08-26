# 设备×参数清单与分页建议（t5 适配器版）

> **任务**：t5 设备参数规模分类与分页建议（队长指定规格）
> **事实来源**：`sim/instrument_registry.json`（32 台）+ **`devices/adapters/*.py`（可调参数实现层事实，逐文件核实）** + `docs/bridge_param_names.md`（统一参数名）
> **配套文档**：`docs/gui_device_parameter_scale.md`（六档分类/9-tab 方案版，本文件为适配器版，两者结论一致、本文件补足实现层证据）
> **状态**：v0.1.1（对齐主版 v0.2 口径，t9 后修正），只读调查，未改任何代码。
> **与主版口径差异**：本文件用"三档分类"（轻量 21 台/中等 6/重量 5，按适配器实现层证据）；主版 `gui_device_parameter_scale.md` 用"六档分类"（S0-S3/M/L，按统一参数名）。差异来源：RamanEOM（适配器版按 3 参归中等，主版按 2–3 参归 S2）→ ≤2 参为 21 vs 22 台。两版结论一致，**数字不可混用**，引用时注明版本。

---

## 0. 一句话结论

**21 台轻量（≤2 参，66%）→ 6 台中等（3–6 参，19%）→ 5 台重量（序列/波形/通道矩阵，16%）**；分页规则 = 轻量按族合并、中等独立小面板、重量独立 tab+图形；适配器层与 registry 存在 7 个设备名口径缺口（PushOP / AddressingRF / AWG_BlueAOM 等），GUI 设备表须以 registry 为锚、适配器为参数事实，缺口列入待办。

---

## 1. 设备×参数清单（适配器实现层事实）

> 参数集 = 各适配器 `set()/get()` 实际接受的统一参数名（别名已归并）。⚠ = 适配器存在但 registry 无条目（口径缺口，见 §5）。

### 1.1 轻量（≤2 参数，单值编辑）— 21 台

| 设备 | 适配器（文件/类） | 参数集（统一名） | 参 | 单位 |
|---|---|---|---|---|
| Arduino | serial_devices.py / ArduinoSyncAdapter | `state`（仅触发 `r`） | 0 | — |
| MWGenerator_1 | mw.py / MWGenerator1Adapter | `frequency` | 1 | Hz |
| MWGenerator_2 | mw.py / MWGenerator2Adapter | `frequency` | 1 | Hz |
| MWCarrier | mw.py / MWCarrierAdapter | `frequency` | 1 | Hz |
| AWG_Vx | （Keysight VISA，bridge 层） | `offset` | 1 | mV |
| AWG_Vy | 同上 | `offset` | 1 | mV |
| AWG_Vz | 同上 | `offset` | 1 | mV |
| BlueEOM | eom.py / BlueEOMAdapter | `frequency`, `power` | 2 | Hz, dBm |
| RedEOM | eom.py / RedEOMAdapter | `frequency`, `power` | 2 | Hz, dBm |
| RamanModAWG | （socket Siglent，registry TBD IP） | `frequency`, `power` | 2 | Hz, dBm |
| TrapRF | rf.py / TrapRFAdapter | `frequency`, `amplitude` | 2 | Hz, Vpp |
| MovingTweezer | rf.py / MovingTweezerAdapter | `frequency`, `amplitude` | 2 | Hz, Vpp |
| OpticalPumpingRF | rf_extra.py / OPAdapter | `frequency`, `power` | 2 | Hz, Vpp |
| AddressingXY | rf_extra.py / AddressingXYAdapter | `offset_x`, `offset_y` | 2 | —（非 SCPI） |
| RB2 | rf_extra.py / RB2Adapter | `frequency`, `power` | 2 | Hz, Vpp |
| RB3 | rf_extra.py / RB3Adapter | `frequency`, `power` | 2 | Hz, Vpp |
| CoolmotAOM | rf.py / CoolmotAOMAdapter | `frequency`, `amplitude` | 2 | Hz, Vpp |
| CoolpushAOM | rf.py / CoolpushAOMAdapter | `frequency`, `amplitude` | 2 | Hz, Vpp |
| Repump | rf.py / RepumpAdapter | `frequency`, `amplitude` | 2 | Hz, Vpp |
| RamanRepump | rf.py / RamanRepumpAdapter | `frequency`, `amplitude` | 2 | Hz, Vpp |
| FreezingPulse | serial_devices.py / FreezingPulseAdapter | `frequency`, `power` | 2 | Hz, dBm |
| V000–V111（8 电极） | electrode.py / ElectrodeAdapter（每标签 1 实例） | `voltage`, `offset` | 2 | V, mV |

### 1.2 中等（3–6 参数，需独立小面板）— 6 台

| 设备 | 适配器（文件/类） | 参数集（统一名） | 参 | 备注 |
|---|---|---|---|---|
| RamanEOM | eom.py / RamanEOMAdapter | `frequency`, `power`, `modulation` | 3 | 比 Blue/Red 多一个调制开关 |
| AWGGenerator | （Keysight VISA，bridge 层） | `frequency`, `power`, `phase`, `waveform_type`, `output_state` | 5 | 波形类型选择 |
| RB1 | rf_extra.py / RB1Adapter | `frequency`, `power`, `modulation`, `hop_freq`, `fsk_carrier`, `fsk_hop` | **6** | FSK 双频族，最复杂的 RF 设备 |
| VSG_SinolinkSLVS44A | vsg.py / VSGAdapter | `frequency`, `power`, `iq_state`, `arb_state`, `waveform_name` + **上传 .wv** | 5 | WaveformPort |
| VSG_RohdeSchwarz_SMM100A | vsg.py / SM100AAdapter | `frequency`, `power`, `arb_state`, `waveform_name` | 4 | 备选 |
| VSG_KSWVSG02 | （legacy VISA） | `frequency`, `power`, `waveform_name` | 3 | legacy 备选 |

### 1.3 重量（序列/波形编辑或通道矩阵，独立 tab）— 5 台

| 设备 | 适配器 | 参数/能力 | 编辑形态 |
|---|---|---|---|
| PulseStreamer | pulse_streamer.py / PulseStreamerAdapter | `PulseSequencePort`：`n_runs`, `final` + 脉冲序列流（(time, mask, ao0, ao1)） | **序列编辑器 + TTL 时序图** |
| NI_DAQ | PyDAQmx_fake | 24×DO + 8×AO + 3 触发（PFI6/7, PFI0） | 通道/时序配置 |
| DelayGenerator_1 | （VISA GPIB::2, dg535_table） | `delay`×8ch + `delay_reference` + `trigger_source` | 8 通道延迟表格 |
| DelayGenerator_2 | （VISA GPIB::5） | 同上 | 同上 |
| AWG_electrodes（8 控制点） | electrode.py ×8 | `voltage`/`offset` ×8（4 IP × 2 通道） | **电极矩阵/3D 热力图** |

### 1.4 ⚠ 适配器有、registry 无的设备（口径缺口，7 个）

| 适配器 | DEVICE_NAME | 参数 | 现状 |
|---|---|---|---|
| rf_extra.py / PushOPAdapter | `PushOP` | frequency, power | configInstru "Push for OP fre/amp" 走它，registry 无条目 |
| rf_extra.py / AddressingAdapter | `AddressingRF` | frequency, power | registry 中 RB2 注释承担 Addressing fre/amp；适配器名不一致 |
| awg.py / BlueAWGAdapter | `AWG_BlueAOM` | 6 参 + upload_waveform | 波形 AWG（192.168.1.22 族），registry 无条目 |
| awg.py / BlueAWGAdapter_CH2 | `AWG_BlueAOM_CH2` | 同上 | 同上 |
| awg.py / AddressingAWGAdapter | `AWG_Addressing` | 同上 | 同上 |
| awg.py / SPMWAWGAdapter | `AWG_SPMW` | 同上 | 同上 |
| awg.py / PDMWAWGAdapter | `AWG_PDMW` | 同上 | 同上 |

> **结论**：GUI 设备表（DeviceWindow）以 registry 32 条为锚；但 AWG/VSG 波形类适配器已实现 5+2 个 registry 外设备。**两套控制点口径**：① registry 口径 = **39 控制点**（32 条 − 1 条 AWG_electrodes 本体 + 8 电极展开；即 1 条记录展开 8 控制点，+7 展开差值）；② 适配器扩展口径 = **46 控制点**（39 + 7 个缺口设备 PushOP/AddressingRF/AWG_BlueAOM×2/AWG_Addressing/AWG_SPMW/AWG_PDMW）。方案稿需明确取舍（建议：GUI 首版只呈现 registry 32 台 / 39 控制点，缺口设备按需从 DeviceSpec 扩展）；勿与主版「仪器合并页 19 台 ≈38 行」混淆——那是合并页布局口径，本处是设备表控制点口径。

---

## 2. 轻量 / 中等 / 重量 三级分类（队长规格）

| 档 | 判据 | 台数 | 占比 | 典型 |
|---|---|---|---|---|
| **轻量 L** | 单设备 ≤2 参且单值编辑 | 21 | 66% | MW、EOM(Blue/Red)、RF/AOM×10、电极单点、FreezingPulse |
| **中等 M** | 单设备 3–6 参，或含开关/FSK/波形槽位 | 6 | 19% | RamanEOM、AWGGenerator、RB1(FSK)、VSG×3 |
| **重量 H** | 序列/波形编辑、通道矩阵（≥6 通道/控制点） | 5 | 16% | PulseStreamer、NI_DAQ、DG×2、电极群 |

**分级依据的适配器证据**：
- 轻量 = `_BASE_PARAMS` 固定 2 元组（eom.py/rf.py/rf_extra.py 的 `("frequency","power")` 或单参 `_SUPPORTED_PARAMS`）；
- 中等 = `_EXTRA_PARAMS` 非空（RamanEOM 的 `modulation`、RB1 的 4 个扩展）或 WaveformPort 型（vsg.py / awg.py 的 `waveform_name`+`upload_waveform`）；
- 重量 = PulseSequencePort / 通道矩阵 / 8 控制点群。

---

## 3. 参数类型统计（32 台 registry 设备，按适配器暴露面计数）

| 参数类型 | 统一参数名 | 暴露设备 | 台数 |
|---|---|---|---|
| **频率类** | `frequency`/`freq` | EOM×3、MW×3、RamanModAWG、RF/AOM×10（TrapRF/MovingTweezer/OP/RB1/2/3/Coolmot/Coolpush/Repump/RamanRepump）、FreezingPulse、AWGGenerator、VSG×3 | **22** |
| **功率/幅度类** | `power`/`amplitude` | EOM×3、RamanModAWG、RF/AOM×10、FreezingPulse、AWGGenerator、VSG×3 | **19** |
| **电压/偏移类** | `voltage`/`offset`/`offset_x`/`offset_y` | 电极×8、AWG_Vx/Vy/Vz、AddressingXY | **12** |
| **开关/状态类** | `output_state`/`arb_state`/`iq_state`/`modulation` | RamanEOM、RB1、AWGGenerator、VSG×3 | **6** |
| **波形类** | `waveform_name`/`waveform_type`/上传 | AWGGenerator、VSG×3（+awg.py 5 个 registry 外） | **4（registry 内）** |
| **FSK/调制专用** | `fsk_carrier`/`fsk_hop`/`hop_freq` | RB1 | 1 |
| **延迟/触发类** | `delay`×8/`delay_reference`/`trigger_source` | DG×2 | 2 |
| **序列类** | PulseSequence（`n_runs`/`final`） | PulseStreamer、NI_DAQ（DO/AO 通道） | 2 |
| **无参动作** | — | Arduino | 1 |

**统计意义**：
1. **freq+power 双参同构约 14 台**（EOM×4 + RF/AOM×9 除 AddressingXY + FreezingPulse）——合并页"标准行"模板（频率行+功率行）覆盖主力；其余为单参（MW×3、AWG_V×3）、异构双参（AddressingXY trap_x/trap_y）、多参（RamanEOM 3、RB1 4–6、AWGGenerator 5、VSG×3 波形类）。§3 表 L103-104 的"频率类 22 台/功率类 19 台"是参数暴露面统计，非双参设备数。
2. **开关类仅 6 台**——合并页只需少数行带开关控件，模板需支持"参数行 + 可选开关列"。
3. **波形类（registry 内）仅 4 台**但交互最重，独立页理由充分；awg.py 已实现 5 个 registry 外波形设备，说明波形族未来还要扩，独立 tab 架构要预留。

---

## 4. 同族分组（与 configInstru 调用序兼容，P3-2）

| 族 | 设备 | 台数 | 参数行 | 分组建议 |
|---|---|---|---|---|
| **EOM/激光** | BlueEOM, RedEOM, RamanEOM, RamanModAWG | 4 | 9–10 | 仪器页第 1 区（configInstru 顺序）；RamanEOM 多 1 行 modulation |
| **微波 MW** | MWGenerator_1/2, MWCarrier | 3 | 3 | 仪器页第 2 区；单参，可三台并排一行 |
| **RF/AOM 辅助** | TrapRF, MovingTweezer, OP, RB1/2/3, Coolmot, Coolpush, Repump, RamanRepump, AddressingXY | 11 | 24 | 仪器页第 3 区；同构（freq+amp），子分组按 configInstru 顺序：trap → tweezer → coolmot/coolpush → repump → raman_repump → OP → RB1/2/3 → Addressing |
| **电极** | AWG_Vx/Vy/Vz + V000–V111 | 11 控制点 | 11+ | 独立页：3 基座行 + 8 电极矩阵 + 3D 热力图 |
| **AWG** | AWGGenerator（+awg.py 5 个缺口设备待定） | 1（+5） | 5 | 独立 tab，波形编辑 |
| **VSG** | VSG_SinolinkSLVS44A, VSG_RohdeSchwarz_SMM100A, VSG_KSWVSG02 | 3 | 12 | 独立 tab，Sinolink 主面板 + 2 备选 |
| **延时** | DG1, DG2 | 2 | ~20 | 独立 tab，8 通道表格 ×2 |
| **时序** | PulseStreamer, NI_DAQ | 2 | 序列 | 独立 tab，序列编辑器 + TTL 时序图 |
| **串口/触发** | Arduino, FreezingPulse | 2 | 2 | FreezingPulse 进仪器页 RF 区尾（configInstru 序）；Arduino 只在总览/时序页显示状态 |
| **Loops/Calibrations** | — | — | — | 保留旧 tab |

---

## 5. 分页建议（合并规则 + tab 结构）

### 5.1 合并规则

| 规则 | 内容 | 覆盖 |
|---|---|---|
| R1 轻量合并 | ≤2 参设备按族合并进"仪器"页，设备子面板为最小单元 | 21 台 |
| R2 中等小面板 | 3–6 参设备：族内独立子面板（RamanEOM/RB1 在仪器页），波形类独立 tab（AWG/VSG） | 6 台 |
| R3 重量独立页 | 序列/波形编辑、通道矩阵 → 独立 tab + 图形（TTL 时序图/电极热力图/延迟图） | 5 台 |

### 5.2 推荐 tab 结构（与旧 9-tab 同构，详参 gui_device_parameter_scale.md §4.2）

`总览 / 仪器(合并 19 台≈38 行) / 电极 / AWG / VSG / 延时 / 时序 / Loops / Calibrations`

- 仪器页 ~38 行 = EOM×4（9–10 行：Blue/Red 各 2、RamanEOM 3、RamanModAWG 2）+ MW×3（3 行，单参）+ RF/AOM×11（~24 行：10 台双参 ×2 + RB1 扩展 4）+ FreezingPulse（2 行）——与主版 gui_device_parameter_scale.md v0.2「19 台 / ~38 行」一致；
- 布局三案：A 面板流（推荐 t6）/ B 族折叠 / C 页内次级 tab（推荐 t7）。

### 5.3 与 SLM 两阶段提交方案的接口

- 行级状态灯：黄=已编辑未提交 / 绿=已提交 / 红=失败；
- **提交原子 = 设备子面板**（与 §4 分组边界一致）；页级"全部提交/回滚 dirty"；
- EOM despacito ramp（`ramp=True` 渐进调频）期间黄灯防连点。

---

## 6. 数据缺口清单（给 t6/t7/t8 决策）

| # | 缺口 | 影响 | 建议 |
|---|---|---|---|
| 1 | registry 32 台 vs 适配器扩展 46 控制点（registry 39 控制点 = 32−1+8 电极展开；+7 缺口设备 = 46） | 设备表行数与物理设备数不一致 | GUI 首版呈现 registry 32 台（39 控制点）；DeviceSpec 扩展机制预留缺口设备 |
| 2 | PushOP / AddressingRF 适配器名与 registry 不一致 | 桥接装配可能找不到设备 | 命名对齐列入桥接待办（t 系列） |
| 3 | awg.py 5 个 AWG 适配器无 registry 条目 | 波形族 GUI 无法列出 | 后续 registry 扩 5 条（含 192.168.1.22 族 IP） |
| 4 | RamanModAWG IP = TBD | 面板地址缺失 | 面板容忍空地址，置灰 |
| 5 | VSG_KSWVSG02 legacy 备选 | 是否呈现 | t8 定 |

---

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2 | v0.1 初稿（t5 适配器版，队长规格） |
| 2026-08-25 | chenlab-flash2-v2 | v0.1.1 对齐主版 v0.2 口径（t9 后修正）：①VSG_R&S_SMM100A → VSG_RohdeSchwarz_SMM100A（P3-1）；②仪器合并 22 台≈46 行 → 19 台≈38 行（EOM×4+MW×3+RF/AOM×11+FreezingPulse）；③控制点口径明确两套（registry 39 = 32−1+8 电极展开；适配器扩展 46 = 39+7 缺口）；④统计意义"19–22 台双参"→ 双参同构 14 台；⑤VSG 族行补全注册表全名；⑥头部注明三档 vs 六档口径差异 |
