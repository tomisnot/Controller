# 群评·设备数据核验视角（t14）

> 评审人：chenlab-flash2-v2（设备参数分析师）
> 评审对象：`docs/gui_proposal_A.md`（A 稿）+ `docs/gui_proposal_B.md`（B 稿）
> 权威源：`sim/instrument_registry.json`（32 条）、`devices/adapters/*.py`（实现层事实）、`bridge/_migrate.py`（旧参数→新设备迁移表）、`docs/gui_device_parameter_scale.md` v0.2（t5 主版）、`docs/gui_device_param_scale.md` v0.1.1（t5 适配器版）
> 状态：评审稿 v0.1，供 t8 融合参考
> 方法：逐台设备名/参数集/通道/IP 三源对照（registry ↔ 适配器 ↔ 两稿），不一致处标注证据（文件:行号）

---

## 0. 评审结论速览（TL;DR）

1. **两稿的设备名/IP/通道总体正确**（A 稿仪器页 19 台构成、B 稿"保持 9-tab"的设备归属均无张冠李戴级错误），但有 **1 个高危口径冲突 + 3 个中危数据问题 + 若干低危笔误**。
2. **高危：Vx/Vy/Vz 双身份冲突**——registry 有独立设备 `AWG_Vx/Vy/Vz`（Keysight VISA），但 `bridge/_migrate.py` L67-69 把旧参数 `Vx/Vy/Vz` 映射到电极点 `V100/V010/V001` 的 offset。两稿"电极页 11 控制点（Vx/Vy/Vz 基座 + 8 电极）"与迁移表口径冲突，**需 bridge 工程师确认 Vx/Vy/Vz 物理归属**后再定电极页控制点数（8 or 11）。
3. **中危：VSG_SinolinkSLVS44A 参数漏列**——`devices/adapters/vsg.py` L187-188 实际支持 **6 参**（frequency/power/arb_state/iq_state/**output_state**/waveform_name），但 t5 主版/适配器版/A 稿 L84 均写 5 参（漏 output_state）。
4. **中危：B 稿 §4.3 将 IQ 波形等同于 NI AO（ao_0~ao_7）**——概念混淆：NI AO 是 8 路模拟电压（时序页），VSG IQ 是 I/Q 基带双通道（VSG 页），两者物理无关。
5. **中危：A 稿 L120 "14 台 freq+power 同构"算式不一致**（EOM×4 + RF/AOM×10 除 AddressingXY + FreezingPulse = 15 ≠ 14），且 14 台中 6 台（rf.py）参数实为 **amplitude（Vpp）** 而非 power。
6. 缺口设备（39/46 控制点、RamanModAWG IP=TBD）两稿处理**一致且正确**（首版 registry 32 台、缺口预留扩展）。

---

## 1. 设备面板逐台核验（A 稿仪器页 19 台 + B 稿设备组织）

### 1.1 A 稿仪器页 19 台逐台对照（registry ↔ 适配器 ↔ A 稿）

| # | 设备（registry 全名） | registry 接口/IP | 适配器参数集（devices/adapters） | A 稿表述 | 判定 |
|---|---|---|---|---|---|
| 1 | BlueEOM | socket 192.168.1.19:5025 | eom.py: frequency, power | 仪器页 EOM×4 | ✅ |
| 2 | RedEOM | socket 192.168.1.45:5025 | eom.py: frequency, power | 同上 | ✅ |
| 3 | RamanEOM | socket 192.168.1.16:**2000** | eom.py: frequency, power, **modulation** | 同上 | ✅（3 参，t5 已标 2–3） |
| 4 | RamanModAWG | socket **TBD**:5025 | （socket Siglent）: frequency, power | 同上 | ✅（IP=TBD 已列为缺口） |
| 5 | MWGenerator_1 | VISA GPIB::23 | mw.py: frequency | 仪器页 MW×3 | ✅ |
| 6 | MWGenerator_2 | VISA GPIB::24 | mw.py: frequency | 同上 | ✅ |
| 7 | MWCarrier | VISA GPIB::19 | mw.py: frequency | 同上 | ✅ |
| 8 | TrapRF | socket 192.168.1.18 C2 | rf.py: frequency, **amplitude** | 仪器页 RF/AOM×11 | ⚠️ 参数名（见 §2-3） |
| 9 | MovingTweezer | socket 192.168.1.18 C1 | rf.py: frequency, **amplitude** | 同上 | ⚠️ |
| 10 | OpticalPumpingRF | socket 192.168.1.31 | rf_extra.py: frequency, **power** | 同上 | ⚠️ |
| 11 | AddressingXY | socket 192.168.1.7（非 SCPI） | rf_extra.py: **offset_x, offset_y** | 同上 | ✅（异构双参） |
| 12 | RB1 | socket 192.168.1.23 C1 | rf_extra.py: frequency, power, **modulation, hop_freq, fsk_carrier, fsk_hop**（6 参） | 同上（S3 档 RB1 专用面板） | ⚠️ 参数数口径（见 §2-2） |
| 13 | RB2 | socket 192.168.1.24 C2 | rf_extra.py: frequency, power | 同上 | ✅ |
| 14 | RB3 | socket 192.168.1.24 C1 | rf_extra.py: frequency, power | 同上 | ✅ |
| 15 | CoolmotAOM | socket 192.168.1.11 C1 | rf.py: frequency, **amplitude** | 同上 | ⚠️ |
| 16 | CoolpushAOM | socket 192.168.1.11 C2 | rf.py: frequency, **amplitude** | 同上 | ⚠️ |
| 17 | Repump | socket 192.168.1.2 C1 | rf.py: frequency, **amplitude** | 同上 | ⚠️ |
| 18 | RamanRepump | socket 192.168.1.2 C2 | rf.py: frequency, **amplitude** | 同上 | ⚠️ |
| 19 | FreezingPulse | Serial COM5（KDT259420） | serial_devices.py: frequency, power | 仪器页（串口） | ✅ |

**核验结论**：A 稿仪器页 19 台的**设备名、IP、端口、通道全部与 registry 一致**，无张冠李戴。差异集中在**参数命名**（amplitude vs power）与**参数数量口径**（RB1），详见 §2。

### 1.2 A 稿电极页（11 控制点）核验 ⚠️ 高危

| 控制点 | registry | A 稿表述 | 证据冲突 |
|---|---|---|---|
| Vx / Vy / Vz | 独立条目 `AWG_Vx`（GPIB0::10）、`AWG_Vy`/`AWG_Vz`（USB0::0x2C07） | "3 基座行"（电极页）+ 顺序红线中列首位 | **`bridge/_migrate.py` L67-69：`"Vx":("V100","offset")`、`"Vy":("V010","offset")`、`"Vz":("V001","offset")`——旧参数 Vx/Vy/Vz 映射到电极点 V100/V010/V001！** |
| V000–V111（8 点） | `AWG_electrodes.labels`（IP 192.168.1.32/33/34/35 × 2ch） | "8 电极矩阵" | electrode.py: voltage（V）/ offset（mV）**双别名同一 OFST 命令** |

**冲突实质**：三份权威源对"Vx/Vy/Vz 是谁"给出两个答案：
- registry：3 台独立 Keysight AWG（GPIB0::10 / USB）；
- _migrate.py：旧实验参数 `Vx/Vy/Vz` 现在写入电极 V100/V010/V001 的 offset（即 Vx/Vy/Vz 是电极子集的别名）。

**影响**：若迁移表为真，则电极物理控制点 = **8**（V000–V111），"11 控制点"（3 基座 + 8 电极）会**重复显示同一物理量**（Vx 面板与 V100 矩阵行 = 同一 OFST）；若 registry 为真，则 Keysight 基座仍独立存在，11 控制点成立。**两稿的电极页设计（3 基座行 + 8 矩阵）悬于该确认之上，t8 需列入 bridge 侧待确认项，A/B 稿标注"待确认"。**

### 1.3 B 稿设备组织核验

B 稿保持 9-tab 不变（DAO/Delay/Instruments/Loops/AWG/VSG/Schlag/Calibrations/Devices），设备归属沿用旧版——与 registry 无新增冲突；其 Instruments tab（L308）引用 "bridge/_migrate.py L50–148 的 32 key" 需核实（见 §2-6）。

---

## 2. 发现的数据问题清单（按严重度）

### 2.1 🔴 高危

**P1. Vx/Vy/Vz 双身份冲突**（见 §1.2）
- 证据：registry `AWG_Vx/Vy/Vz` 条目 vs `bridge/_migrate.py` L67-69（Vx→V100、Vy→V010、Vz→V001）。
- 两稿影响：A 稿 L64/L73 电极页"3 基座行 + 8 矩阵 = 11 控制点"、B 稿未拆电极页（留在 Instruments 内）。
- 建议：t8 融合稿标注"⚠️ Vx/Vy/Vz 归属待 bridge 确认（Keysight 独立设备 vs 电极 V100/V010/V001 别名）"；确认前电极页按"8 控制点 + 3 个可能别名"设计，避免重复控件。

### 2.2 🟡 中危

**P2. VSG_SinolinkSLVS44A 参数漏列 output_state**
- 证据：`devices/adapters/vsg.py` L187-188：frequency、power、arb_state、iq_state、**output_state**、waveform_name（**6 参**）。
- 冲突：t5 主版 §2.6（5 参）、适配器版 §1.2（5 参）、A 稿 L84（"Sinolink 5 参"）均漏 output_state。
- 建议：三处统一为 6 参；A 稿 VSG 页表单补 output_state 开关行（checkbox，改变即提交）。

**P3. B 稿 §4.3 把 IQ 波形等同于 NI AO（ao_0~ao_7）**
- 证据：B 稿 L244 "IQ 波形（ao_0~ao_7）先复用 Layer 1 matplotlib AO 子图"；t3 §4.2 也把 IQ 与 AO 混写。
- 实质：NI AO 8 路 = 模拟电压输出（-10~+10V，驱动 AOM/EOM 驱动器，属时序页 TTL/AO 图）；VSG IQ = I/Q 基带双通道（射频调制，属 VSG 页 IQ 预览）。**物理无关，不可混用**。A 稿 §5.2 的 IQDisplay（VSG 页，双 Y 轴）处理正确。
- 建议：B 稿 §4.3 改为"NI AO 时序图（Layer 1）"与"VSG IQ 预览（Layer 3，pyqtgraph 双 Y 轴）"两件事分开表述。

**P4. A 稿 L120 "14 台 freq+power 同构"算式不一致 + 参数名不统一**
- 算式：L120 写 "EOM×4 + RF/AOM×10 除 AddressingXY + FreezingPulse = 14 台"，但 4+10+1 = **15**；应为 14 = EOM×4 + **RF/AOM×9**（11 台中除 AddressingXY 与 RB1）+ FreezingPulse。
- 参数名：14 台中 6 台（TrapRF/MovingTweezer/Coolmot/Coolpush/Repump/RamanRepump，rf.py）参数实为 **amplitude（Vpp）**，非 power；"freq+power 同构"应写 "freq + power/amplitude"。
- 建议：A 稿 L120 改为 "**14 台 freq+power/amplitude 同构**（EOM×4 + RF/AOM×9 除 AddressingXY/RB1 + FreezingPulse；其中 6 台 amplitude Vpp）"；行模板参数名按设备实际（power 或 amplitude）生成，不硬编码 "power"。

**P5. 电极 voltage/offset 双别名 → "8×2 表格"冗余**
- 证据：`devices/adapters/electrode.py` L16-18、L131：voltage（V）与 offset（mV）**映射同一 OFST 命令**，仅单位别名。
- 冲突：A 稿 L82 "8×2 电极表格"（若指 8 电极 × 2 参数列）；适配器版 §1.1 电极"voltage, offset 2 参"。
- 建议：电极矩阵每点 **1 个电压参数**（voltage V，可切 mV 显示），不做双列；适配器版"2 参"注明"双单位别名非两个物理参数"。

### 2.3 🟢 低危（笔误/命名）

**P6. A 稿 L66 "SMM100A/KS 备选"缩写残留**（P3-1 红线）
- 证据：A 稿 L66 VSG 行写 "Sinolink 主 + SMM100A/KS 备选"；L411 已注明全名 VSG_RohdeSchwarz_SMM100A。
- 建议：L66 同步改为 "VSG_SinolinkSLVS44A 主 + VSG_RohdeSchwarz_SMM100A / VSG_KSWVSG02 备选"。

**P7. A 稿 L64 "V001..V111" 命名不完整**
- registry 8 电极 = V000, V001, V010, V011, V100, V101, V110, V111（二进制编码全集，非连续序）。
- 建议：改 "Vx/Vy/Vz + V000–V111（8 控制点）"。

**P8. A 稿 L73 顺序红线与 19 台自相矛盾**
- L73 顺序列表以 "Vx/Vy/Vz →" 开头，但仪器页 19 台**不含** Vx/Vy/Vz（已移电极页）。t5 v0.2 L211 已改为 "Blue/Red → MW×3 → Raman → trap → … → freezing 等 19 台（Vx/Vy/Vz 移至电极页）"。
- 建议：A 稿 L73 同步 t5 v0.2 措辞；且顺序清单应含 RamanModAWG（configInstru 有 "AWG Raman mod"）。

**P9. B 稿 L308 "bridge/_migrate.py L50–148 的 32 key" 出处存疑**
- `bridge/_migrate.py` `_PARAM_MAP`（L50-148）实际约 **57 条**（含 8 条 None/COMPOSITE），非 32。
- "32 key" 应指 t2 `gui_legacy_inventory.md` §13 的 configInstru 32 个配置 key，与 _migrate.py 映射表不是同一清单。
- 建议：B 稿 L308 明确引用 "t2 §13 configInstru 32 key（经 _migrate.py L50-148 映射）"。

**P10. B 稿 L204 "TODODisplay" 拼写** → 应为 DODisplay（t3 §6.2）。

**P11.（t5 遗留，建议 t8 后一并修）RB1 参数集口径三处不一**
- t5 主版 §2.4：frequency, power, modulation_type, fsk_carrier, fsk_hop（4–5 参）；
- 适配器版 §1.2：frequency, power, modulation, hop_freq, fsk_carrier, fsk_hop（6 参）；
- 实现层 rf_extra.py L643：_EXTRA_PARAMS = (modulation, hop_freq, fsk_carrier, fsk_hop) + _BASE (frequency, power) = **6 参**。
- 建议：t5 主版 §2.4 按适配器版对齐（modulation 命名、补 hop_freq、改 6 参）。

---

## 3. 分页合理性数据校验（A 9-tab vs B 9-tab 设备归属）

| 设备/控制点 | A 稿归属 | B 稿归属（旧版继承） | 数据层面判断 |
|---|---|---|---|
| Vx/Vy/Vz + V000-V111 | **电极独立页**（3 基座 + 8 矩阵 + 热力图） | Instruments 内（旧版无独立电极页） | **A 稿更优**：8 电极矩阵 + 3D 热力图是 P2-2 招牌，且 8 控制点同构矩阵化后不挤压仪器页；但**Vx/Vy/Vz 归属待 bridge 确认**（P1） |
| AWGGenerator（5 参波形） | AWG 独立页（内嵌预览 + 独立窗口按钮） | AWG 独立窗口（旧版） | 一致：波形编辑需横向空间（R2），独立页成立 |
| VSG×3（Sinolink 主 + SMM100A/KS 备选） | VSG 独立页 + IQ 预览 | VSG 独立窗口 | 一致（A 稿补全命名 P6 + output_state P2） |
| DG535×2（8ch 延迟表） | 延时独立页（8ch×6 字段表） | Delay Generator tab | 一致（M 档矩阵化） |
| PulseStreamer + NI_DAQ | **时序页合并**（旧 DAO 表 + PulseStreamer 面板 + 运行控制） | DAO Control 与 Schlag Box **分两 tab** | 数据上两可：PulseStreamer 是 Schlag Box 的驱动目标（同源），合并减少重复运行控制；但旧版用户习惯两 tab（P3）——属 U4 用户决策，数据无强约束 |
| Arduino（S0 零参） | 总览卡片 + 时序页触发按钮 | 无明确落位（旧版随 DAO 流程隐式） | A 稿更清晰：S0 纯动作设备需要可见触发点 |
| 缺口设备（7 个 registry 外） | AWG 页标注 1(+5 缺口)、U5 决策预留 | 未提及缺口设备 | **A 稿更完整**：缺口设备不进首版、预留 DeviceSpec 扩展，正确 |

**数据校验结论**：A 稿的分页在设备特性层面**整体更合理**（电极矩阵化、S0 动作可见、缺口明确）；B 稿的优势在 P3 习惯（tab 不动），但数据层无新增论据。唯一悬而未决 = Vx/Vy/Vz 归属（P1）。

---

## 4. 矩阵型/序列型设备核对（对照适配器接口）

| 设备 | 适配器能力（实现层） | 两稿控件设计 | 判定 |
|---|---|---|---|
| DG535×2 | `delay`×8ch + `delay_reference` + `trigger_source`（VISA GPIB::2/5） | A：8ch×6 字段表 + 脉冲预览图；B：保留现有 matplotlib 波形 + 黄绿 | ✅ 符合（8 通道表格是标准矩阵形态） |
| 电极群（8 控制点） | electrode.py：voltage/offset **双别名同一 OFST**（V，mV） | A：8 电极矩阵 + 3D 热力图；B：留在 Instruments 内无矩阵 | ✅ A 稿符合设备能力（但勿双列 voltage+offset，P5）；⚠️ Vx/Vy/Vz 待确认（P1） |
| VSG×3 | vsg.py：frequency/power/arb_state/iq_state/**output_state**/waveform_name + `upload_waveform`（.wv） | A：Sinolink 5 参 + 上传 .wv + IQ 双通道预览；B：独立窗口 + 波形预览 | ⚠️ A 稿漏 output_state（P2）；其余符合（upload_waveform 是 WaveformPort 正确能力） |
| NI_DAQ | PyDAQmx_fake：24 DO + 8 AO + 3 触发（PFI6/7/0），TimelineRecorder | A：时序页旧 DAO 表 + TTL 24ch/AO 8ch 实时图；B：DAO tab + matplotlib 离线条图 | ✅ 符合（24+8 通道、TimelineRecorder 数据源正确）；B 稿勿把 AO 当 IQ（P3） |
| PulseStreamer | pulse_streamer.py：`stream(seq, n_runs, final)` + startNow/reset/rearm，JSON-RPC 8050 | A：时序页 PulseStreamer 面板（并入）；B：Schlag Box 独立窗口保留 | ✅ 符合（n_runs/final 序列参数正确）；合并与否 = U4 用户决策 |

---

## 5. 缺口设备处理核对

| 缺口项 | 事实 | A 稿处理 | B 稿处理 | 判定 |
|---|---|---|---|---|
| AWG_electrodes 1 条 → 8 电极展开 | registry 32 条 → 39 控制点（32−1+8） | L64/L411 明确 11 控制点（电极页）、U5 注明 39/46 双口径 | 未显式处理 | ✅ A 稿正确完整 |
| 7 个 registry 外缺口（PushOP/AddressingRF/AWG_BlueAOM×2/AWG_Addressing/AWG_SPMW/AWG_PDMW） | rf_extra.py/awg.py 有适配器，registry 无条目 | AWG 页 1(+5 缺口)、U5 决策"首版 32 台预留扩展" | 未提及 | ✅ A 稿处理正确（首版不呈现、DeviceSpec 扩展预留） |
| RamanModAWG IP = TBD | registry ip="TBD" | 仪器页 EOM×4 含 RamanModAWG（面板容忍空地址） | 未提及 | ✅ A 稿正确（t5 §6 数据缺口②同款） |
| PushOP/AddressingRF 适配器名与 registry 不一致 | rf_extra.py DEVICE_NAME=PushOP/AddressingRF | 未涉及 | 未涉及 | ⚠️ 桥接装配待办（适配器版 §6 缺口 2），GUI 侧无影响 |

**结论**：缺口设备两稿中 **A 稿处理完整且正确**（39/46 双口径、首版 32 台、缺口预留）；B 稿未涉及缺口议题（保守视角可接受，但 t8 融合稿应并入 A 稿处理）。

---

## 6. 修改建议（数据层面，3–5 条）

1. **【必做·A/B 稿 + t8】Vx/Vy/Vz 归属标注"待 bridge 确认"**：在 A 稿电极页与 B 稿 Instruments 相关处标注 "⚠️ Vx/Vy/Vz = Keysight 独立设备 or 电极 V100/V010/V001 别名（bridge/_migrate.py L67-69 与 registry AWG_Vx/Vy/Vz 冲突，待确认）"；确认前电极页按 8 控制点设计、Vx/Vy/Vz 基座行标记可折叠。
2. **【必做·A 稿】VSG 参数补全**：VSG_SinolinkSLVS44A 表单补 `output_state`（checkbox），"5 参"改"6 参"；同步 t5 主版 §2.6 与适配器版 §1.2（均为 5→6）。
3. **【必做·B 稿】§4.3 拆分 IQ 与 AO**：改"NI AO 时序图（Layer 1，ao_0~ao_7 电压）"与"VSG IQ 预览（Layer 3，I/Q 双通道 pyqtgraph 双 Y 轴）"两节；删除 "IQ 波形（ao_0~ao_7）"混写。
4. **【应做·A 稿】L120 算式与参数名修正**：14 台 = EOM×4 + RF/AOM×9（除 AddressingXY、RB1）+ FreezingPulse；"freq+power"改"freq+power/amplitude"（6 台 amplitude Vpp）；行模板参数名按设备实际生成。
5. **【应做·A 稿】命名/笔误收尾**：L66 "SMM100A/KS"→全名（P3-1）；L64 "V001..V111"→"V000–V111"；L73 顺序红线去掉 Vx/Vy/Vz 开头并补 RamanModAWG；电极表格 8×1（voltage）勿双列；B 稿 L204 TODODisplay→DODisplay、L308 "32 key"注明出处（t2 §13）。
6. **【建议·t5 后续】RB1 参数集对齐实现层**：t5 主版 §2.4 按 rf_extra.py 改 6 参（frequency, power, modulation, hop_freq, fsk_carrier, fsk_hop），modulation_type→modulation。

---

## 7. 对 t8 融合的输入

- 数据层面两稿差异：**A 稿在设备组织上数据更扎实**（电极矩阵化、S0 可见、缺口完整、VSG 需补 1 参）；B 稿优势仅在 P3 习惯（tab 不动），无数据冲突。
- 唯一阻塞项：**Vx/Vy/Vz 归属**（P1）——建议 t8 评审列入"需 bridge 侧确认"清单，不阻塞方案主体（两稿都先按"电极页含 3 基座 + 8 矩阵、基座待确认"表述）。
- 融合稿应吸收：A 稿的电极独立页 + 缺口处理 + VSG 补参 + 命名修正；B 稿的渐进实施（Layer 1 先行）与 matplotlib→pyqtgraph 升级路径。

---

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t14 设备数据核验评审） |
