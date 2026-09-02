# 设备参数规模分类与分页建议（t5）

> **任务**：t5 — 设备参数规模分类与分页建议
> **产出**：为 GUI 总方案（t6 A 稿 / t7 B 稿）提供"32 台设备按参数规模分页/合并"的底稿。
> **依据**：`sim/instrument_registry.json`（32 条）、`docs/device_inventory.md`、`docs/bridge_param_names.md`（统一参数名）、`experiment/ThreadRunExperiment16_Le_withelectrode.py` configInstru 调用链、`gui_design_principles.md`（用户三原则 P1-P3）、`gui_discussion_agenda.md`（旧 9-tab 基线）。
> **状态**：v0.2（t9 统计口径修正），供群体讨论修订。

---

## 0. 结论摘要（TL;DR）

1. **32 台设备中 22 台（69%）参数数 ≤2**（S0+S1+S2 = 1+6+15），24 台（75%）≤5 参；只有 4 台需要复杂编辑（PulseStreamer 序列、NI_DAQ 时序、VSG 波形、AWGGenerator 波形），5 台是矩阵型（DG535×2、电极群、VSG×2 备选）。
2. **分页核心规则**：
   - **R1 合并**：同族且单设备 ≤2 参数的设备 → 合并进"族页"（EOM/MW/RF-AOM），族页内按设备子面板组织；
   - **R2 独立页**：需序列/波形编辑或参数 ≥5 的设备 → 独立 tab（AWG / VSG / 延时 / 时序 / 电极）；
   - **R3 矩阵化**：同构多设备（8 电极）→ 矩阵/热力图呈现，不逐台堆表格。
3. **推荐 tab 结构 = 9 tab，与旧 9-tab 一一同构**（照顾旧版习惯 P3）：总览 / 仪器 / 电极 / AWG / VSG / 延时 / 时序 / Loops / Calibrations。
4. **合并页的"设备子面板"就是 SLM 两阶段提交的原子边界**：行级黄/绿灯 + 面板级"全部提交"，与 registry.py 两阶段提交方案（t1 确认后）天然对齐。

---

## 1. 分类方法

两个维度：

| 维度 | 取值 | 含义 |
|---|---|---|
| **参数个数** | 0 / 1 / 2 / 3-5 / 6+ | 该设备可 set/get 的统一参数名数量（`bridge_param_names.md` 的 CANONICAL_PARAMS），通道数另计 |
| **编辑复杂度** | 单值 / 多通道表格 / 序列·波形编辑 | 单值=一个输入框搞定；多通道=8 通道延迟这类；序列·波形=需要编辑器+预览图 |

六档分类（`档位` 是两维的综合）：

| 档位 | 定义 | 台数 |
|---|---|---|
| **S0 零参动作** | 无 setpoint 参数，只有触发/动作 | 1 |
| **S1 单参数** | 1 个单值参数 | 6 |
| **S2 双参数** | 2 个单值参数（典型：frequency+power） | 15 |
| **S3 多参数** | 3–5 个参数（含 FSK/调制开关） | 2 |
| **M 矩阵型** | 参数少但通道/子设备多（表格或矩阵呈现） | 5 |
| **L 序列·波形编辑** | 需要序列/波形编辑器 + 预览图 | 3 |

> 分页只对 S0–S3 做"合并决策"；M/L 档天然走独立页（R2）。

---

## 2. 32 台设备参数规模总表

> 参数集用 `bridge_param_names.md` 统一参数名；`通道` 列=物理通道/子设备数。
> ⚠️ 注：`AWG_electrodes` 在 registry 中为 **1 条记录**，实际展开为 **8 个电极控制点**（4 台 SDG2042X × 2 通道，IP 192.168.1.32/33/34/35）。GUI 层面按 8 个控制点处理（见 §4.4）。

### 2.1 S0 — 零参动作型（1 台）

| 设备 | 族 | 接口 | 参数集 | 参 | 说明 |
|---|---|---|---|---|---|
| Arduino (synchroArduino) | 触发 | Serial COM3 | —（固定协议写 `r`） | 0 | 实验启动同步触发，纯动作 |

### 2.2 S1 — 单参数（6 台）

| 设备 | 族 | 接口 | 参数集 | 参 |
|---|---|---|---|---|
| MWGenerator_1 | MW | VISA GPIB::23 | `frequency` | 1 |
| MWGenerator_2 | MW | VISA GPIB::24 | `frequency` | 1 |
| MWCarrier | MW | VISA GPIB::19 | `frequency` | 1 |
| AWG_Vx | 电极基座 | VISA GPIB0::10 | `offset` (mV) | 1 |
| AWG_Vy | 电极基座 | VISA USB | `offset` (mV) | 1 |
| AWG_Vz | 电极基座 | VISA USB (CH2) | `offset` (mV) | 1 |

### 2.3 S2 — 双参数（15 台，分页主战场）

| 设备 | 族 | 接口 | 参数集 | 参 |
|---|---|---|---|---|
| BlueEOM | EOM | socket 192.168.1.19:5025 | `frequency`, `power` | 2 |
| RedEOM | EOM | socket 192.168.1.45:5025 | `frequency`, `power` | 2 |
| RamanEOM | EOM | socket 192.168.1.16:**2000** | `frequency`, `power`（+modulation） | 2–3 |
| RamanModAWG | EOM/AWG | socket TBD:5025 | `frequency`, `power` | 2 |
| TrapRF | RF/AOM | socket 192.168.1.18 C2 | `frequency`, `power` | 2 |
| MovingTweezer | RF/AOM | socket 192.168.1.18 C1 | `frequency`, `power` | 2 |
| OpticalPumpingRF | RF/AOM | socket 192.168.1.31 | `frequency`, `power` | 2 |
| AddressingXY | RF/AOM | socket 192.168.1.7（非 SCPI） | `trap_x`, `trap_y` | 2 |
| RB2 | RF/AOM | socket 192.168.1.24 C2 | `frequency`, `power` | 2 |
| RB3 | RF/AOM | socket 192.168.1.24 C1 | `frequency`, `power` | 2 |
| CoolmotAOM | RF/AOM | socket 192.168.1.11 C1 | `frequency`, `power` | 2 |
| CoolpushAOM | RF/AOM | socket 192.168.1.11 C2 | `frequency`, `power` | 2 |
| Repump | RF/AOM | socket 192.168.1.2 C1 | `frequency`, `power` | 2 |
| RamanRepump | RF/AOM | socket 192.168.1.2 C2 | `frequency`, `power` | 2 |
| FreezingPulse | 串口 | Serial COM5 (KDT259420) | `frequency`, `power` | 2 |

> 注：RamanEOM 的 `modulation` 开关来自 configInstru 的 "Raman modulation" 键（t54 已接 bridge），故 2–3 参。RB1 因含 FSK 双频单独升档（见 2.4）。

### 2.4 S3 — 多参数（2 台）

| 设备 | 族 | 接口 | 参数集 | 参 |
|---|---|---|---|---|
| AWGGenerator | AWG | VISA USB Keysight | `frequency`, `power`, `phase`, `waveform_type`, `output_state` | 5 |
| RB1 | RF/AOM | socket 192.168.1.23 C1 | `frequency`, `power`, `modulation_type`, `fsk_carrier`, `fsk_hop` | 4–5 |

### 2.5 M — 矩阵型（5 台）

| 设备 | 族 | 接口 | 参数集 | 参 | 矩阵规模 |
|---|---|---|---|---|---|
| DelayGenerator_1 | 延时 | VISA GPIB::2 | `delay`×8ch + `delay_reference` + `trigger_source` | ~10 | 8 通道表格 |
| DelayGenerator_2 | 延时 | VISA GPIB::5 | 同上 | ~10 | 8 通道表格 |
| AWG_electrodes（V000–V111） | 电极 | socket ×8 控制点 | `voltage` ×8 | 8 | 8 电极矩阵/热力图 |
| VSG_RohdeSchwarz_SMM100A | VSG | VISA USB | `frequency`, `power`, `arb_state`, `waveform_name` | 4 | 波形槽位 |
| VSG_KSWVSG02 | VSG(legacy) | VISA TCPIP | `frequency`, `power`, `waveform_name` | 3 | 波形槽位 |

### 2.6 L — 序列·波形编辑型（3 台）

| 设备 | 族 | 接口 | 参数 | 编辑复杂度 |
|---|---|---|---|---|
| PulseStreamer | 时序 | JSON-RPC 192.168.1.5:8050 | `n_runs`, `final` + **脉冲序列**（(time, mask, ao0, ao1) 流） | 序列编辑器 + TTL 时序图 |
| NI_DAQ | 时序 | PyDAQmx | 24×DO + 8×AO + 触发配置 | 通道配置 + timeline |
| VSG_SinolinkSLVS44A | VSG | VISA HISLIP + TCP | `frequency`, `power`, `iq_state`, `arb_state`, `waveform_name` | 波形上传 + **IQ 预览** |

---

## 3. 规模分布统计

| 档位 | 台数 | 占比 | 累计参数行（估算） |
|---|---|---|---|
| S0 | 1 | 3% | 0 |
| S1 | 6 | 19% | 6 |
| S2 | 15 | 47% | ~31 |
| S3 | 2 | 6% | ~9 |
| M | 5 | 16% | ~35（含 8 电极 + 2×8 通道延迟） |
| L | 3 | 9% | 序列/波形编辑器 |
| **合计** | **32** | 100% | 单值参数约 81 行 |

**关键结论**：
1. **24 台（75%）单设备参数 ≤5**（严格 ≤4 为 22 台；AWGGenerator 5 参、RB1 4–5 参）——除 AWGGenerator（5 参，走独立 AWG 页）外都**不需要**独立页；真正吃 GUI 设计工作量的是"合并"而非"分页"。
2. **S2 双参设备 15 台里 10 台是 RF/AOM 族**（frequency+power 同构），是合并页设计的主战场：15 台 × 2 参 ≈ 31 行，必须在族页内做子分组，否则一屏放不下。
3. **M/L 档仅 8 台但占全部编辑复杂度**：PulseStreamer 序列编辑器、VSG 波形上传+IQ 预览、DAQ 通道+timeline、DG535 8 通道表格、8 电极矩阵——这 5 类交互形态互不相同，必须独立页或独立分区。
4. **旧 paramInstru 行序 = configInstru 调用序**（Vx/Vy/Vz → Blue/Red Frequency → MW×3 → Raman → 840 trap → moving tweezer → coolmot → coolpush → repump → raman_repump → OP → RB1/2/3 → Rydberg → Addressing → freezing），这是用户"参数意义位置"的锚点（P3），合并页内分区顺序必须沿用它（见 §4.3）。

---

## 4. 分页/合并建议

### 4.1 三条分页规则

| 规则 | 内容 | 理由 |
|---|---|---|
| **R1 合并** | 同族且单设备 ≤2 参数的设备 → 合并进"族页"，族页内以**设备子面板**为单位（每面板=1 台设备的参数行） | 22 台（69%）≤2 参（其中 10 台同构 RF/AOM）；逐台开 tab 会让用户翻 20+ 个 tab（违背 P2-4 总览扫描） |
| **R2 独立页** | 需序列/波形编辑，或单设备参数 ≥5，或通道 ≥6 → 独立 tab | 编辑器需要横向空间和预览图（P2-1/P2-5），塞进合并页会挤压其他设备 |
| **R3 矩阵化** | 同构多设备（8 电极、2×8 通道 DG）→ 表格/矩阵/热力图呈现，配单设备展开 | P2-2 创造性图形：8 个 Vijk 的 3D 热力图比 8 行表格直观得多 |

### 4.2 推荐 tab 结构（9 tab，与旧版同构）

| 新 tab | 旧 tab 对应 | 内容 | 设备 | 单值参数行 |
|---|---|---|---|---|
| **总览** | Devices（现仅 sim） | 32 卡网格 + 连接灯 + 族筛选 + 关键参数摘要 | 32 | — |
| **仪器** | Instruments | EOM×4 + MW×3 + RF/AOM×11 + FreezingPulse（串口）合并族页（configInstru 顺序分区） | 19 | ~38 |
| **电极** | （Instruments 内 Vx/Vy/Vz + 8×Vijk） | Vx/Vy/Vz 基座 + 8 电极矩阵 + 3D 热力图 | 11 控制点 | 11 |
| **AWG** | AWG | AWGGenerator 波形编辑 + 预览 | 1 | 5 |
| **VSG** | VSG | Sinolink 主 + VSG_RohdeSchwarz_SMM100A / VSG_KSWVSG02 备选，波形上传 + IQ/TTL 预览 | 3 | ~12 |
| **延时** | Delay Generator | DG1/DG2 8 通道延迟表格 | 2 | ~20 |
| **时序** | DAO Control + Schlag Box | PulseStreamer 序列编辑器 + NI DAQ 通道 + TTL 时序图 | 3 | 序列 |
| **Loops** | Loops | 实验循环控制（保留） | — | — |
| **Calibrations** | Calibrations | 校准（保留） | — | — |

**要点**：
- 9 个 tab 与旧版 9 tab **一一对应**（P3-2），仅把 Devices 升级为总览、把 Schlag Box 并入时序（PulseStreamer 本来就是旧 Schlag Box 面板的驱动目标，`gui/dao/DOPanel_1/AOPanel_1` → `pulser.stream()`）。
- **电极**从仪器页拆出成独立 tab：它是 S1/M 混合形态（Vx/Vy/Vz 单参 + 8 电极矩阵），且有热力图这一高价值图形化机会（P2-2），独立后不挤压仪器族页。
- **合并页（仪器）参数行 ~38 行**是上限压力测试点：A 稿（t6）需验证一屏放得下（约 19 面板 × 2 行）；放不下时降级为"族内 2 列网格"或"分页器"（见 4.3 方案 C）。

### 4.3 合并页（仪器 tab）内部组织 — 三案供讨论

**方案 A：设备面板流（推荐起步）**——按 configInstru 顺序（P3）纵向排列设备子面板，每面板 = 设备名 + 连接灯 + 参数行（名称/值/单位/黄绿灯/提交）。19 面板 × 平均 2 行 ≈ 38 行，QScrollArea 全览。最贴合"所见即所得"（P1-2：改值即提交）、实现最简（复用 DevicePanel 行模板）。

**方案 B：族分区 + 折叠**——在 A 基础上按 EOM/MW/RF-AOM 三族分 QGroupBox，默认展开 EOM/MW、折叠 RF-AOM 的次级设备（不常用）。减少首屏滚动，但多一层折叠逻辑（P3-5 渐进可见性）。

**方案 C：族页 + 页内分页器**——仪器 tab 内部再套 3 个次级 tab（EOM / MW / RF-AOM）。最整齐但层级深，且"RF-AOM 11 台"仍是单页 ~25 行，只解决分组不解决总量。

> **建议**：A 稿（t6）用 A；B 稿（t7）用 C 或 B；评审（t8）定夺。三案都满足 R1/R3，区别只在族页内布局深度。

### 4.4 独立页清单与图形成分

| 页 | 设备 | 必备图形（P2） | 说明 |
|---|---|---|---|
| 电极 | 8×Vijk + Vx/Vy/Vz | **3D 立方体点阵热力图**（电压着色）+ 8×1 表格 | 热力图是 P2-2 的招牌；单点 hover 显示 Vijk 值，双击展开 DC 偏移面板 |
| 时序 | PulseStreamer + NI_DAQ | **TTL 时序图**（pyqtgraph：8 DO + 2 AO × 时间轴，step 边界标注） | P2-1 红线项；sim 下跑完自动出图（agenda §4.2） |
| VSG | Sinolink + 2 备选 | **IQ 星座/波形预览**（内嵌 pg.PlotWidget） | P2-5；上传 .wv 后即时预览 |
| AWG | AWGGenerator | 波形预览（SINE/DC/ARB 即时重绘） | P2-5 |
| 延时 | DG1/DG2 | 8 通道延迟时间轴图（通道 × 延迟值棒状/时间线） | 可选，M 档表格已够用 |

---

## 5. 与三条输入的约束对照

### 5.1 SLM 参数状态管理方案（registry.py 两阶段提交 + 黄绿指示灯）— 复用

分页设计为它预留的接口（t1 确认 SLM 方案细节后细化）：

1. **行级状态列**：每参数行带状态灯——`黄=已编辑未提交（dirty）`、`绿=已提交（committed）`、`红=提交失败`。合并页 38 行的状态必须逐行可见，这正是 M4 bind_widget "触摸即提交"的 Controller 落点（P1-2）。
2. **提交原子 = 设备子面板**：两阶段提交的粒度建议定为"面板"而非"整页"或"单行"——阶段 1 面板内本地校验所有行，阶段 2 逐行下发；任一设备失败只红该面板，不污染同页其他 18 台（呼应 device_inventory C7 电极逐设备隔离异常的既有设计哲学）。
3. **页级快捷操作**：合并页顶部"提交本页全部"按钮（一次性批量提交 38 行）+ "回滚本页 dirty"（放弃未提交修改）。独立页（AWG/VSG/时序）用各自编辑器的"应用"语义替代。
4. **黄灯与"正在 ramp"**：Blue/Red EOM 走 despacito 渐进调整（ramp=True），提交后可能持续数秒——黄灯期间禁用再次提交（防连点），绿灯= ramp 完成。这一状态机必须画进方案（A/B 稿都要画）。

### 5.2 用户三原则（P1-P3）

| 原则 | 分页方案的满足方式 |
|---|---|
| P1 所见即所得 | 合并页改值即提交（P1-2）；每设备面板头常驻连接灯（P1-4）；禁止 proxy 中继（P1-3，UI→adapter→engine 三层）；一个操作一个效果：连接灯、初始化、参数填充分步里程碑（P1-5） |
| P2 创造性图形 | 电极 3D 热力图、TTL 时序图（红线）、VSG IQ 预览、sim 命令绿/红行高亮（P2-3） |
| P3 旧版习惯 | 9 tab 同构（§4.2）；设备名原样保留（P3-1 红线）；仪器页分区顺序 = configInstru 行序（P3-2）；paramInstru 默认值继承（P3-3 红线）；总览/表格视图可切换的退出路径（边界规则 4） |

### 5.3 旧 9-tab 基线对照

- 旧 tab 顺序 `DAO Control / Delay Generator / Instruments / Loops / AWG / VSG / Schlag Box / Calibrations / Devices` → 新顺序 `总览 / 仪器 / 电极 / AWG / VSG / 延时 / 时序 / Loops / Calibrations`。
- 变动的 3 处都**只合并不重命名**：Schlag Box→时序（并入 DAO 与 PulseStreamer）、Devices→总览（升级）、Instruments 拆出电极（新增 tab，原内容不删除）。
- **参数行顺序红线**：仪器页内 Blue/Red Frequency、MW×3、Raman、840 trap、moving tweezer、coolmot、coolpush、repump、raman_repump、OP、RB1/2/3、Addressing、freezing 等 19 台的排列必须保持 paramInstru/configInstru 顺序，不能按字母排序（用户肌肉记忆所在；Vx/Vy/Vz 已移至电极页，保持其在 configInstru 调用序最前的相对顺序）。

---

## 6. 给 t6（A 稿）/ t7（B 稿）的消费接口

| 交付物 | 内容 |
|---|---|
| 逐页设备清单 | 每 tab 的设备列表、设备子面板边界、参数行数估算（§4.2 表） |
| 合并页布局选项 | 方案 A/B/C 三案（§4.3），A 稿建议取 A，B 稿建议取 C |
| 图形成分清单 | §4.4 五类图形（热力图/TTL 时序/IQ 预览/波形预览/延迟图）与其红线归属 |
| 提交状态机 | 行级黄/绿灯 + 面板级两阶段提交 + ramp 期间防连点（§5.1），A/B 稿均须画出 |
| 数据缺口 | ①AWG_electrodes 1 条记录展开 8 控制点，GUI 需按 8 处理（registry 计数 32 与物理控制面 39 的口径差异要写进总方案）②RamanModAWG IP 为 TBD，面板需容忍地址缺失 ③VSG_KSWVSG02 为 legacy 备选，是否显示由 t8 定 |

---

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2 | 初稿 v0.1（t5） |
| 2026-08-25 | chenlab-flash2-v2 | 统计口径修正 v0.2（t9）：≤2 为 22 台（69%）、≤5 为 24 台（75%）；仪器 tab 19 台/~38 行（RF/AOM×11 + FreezingPulse）；VSG_R&S_SMM100A → VSG_RohdeSchwarz_SMM100A（P3-1）；全文已对照 registry 复核 |
