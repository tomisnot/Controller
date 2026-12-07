# 两页时序 UI 的任务分析与抽象要求（含后端衔接验收标准）

> 用途：把"旧版那两页表格"从**控件清单**还原成**产品任务**，收束成可判定的抽象要求，作为后端衔接的验收基准。
> 证据：全部标注旧版 `文件:行号`（`参考备份\Controller_重构前_20261101_162447\01_接手前完整版本`）。
> 状态：分析稿，未改任何代码。配套页面：`ctrl/legacy_timing/`（旧版原样搬运）。

---

## 0. 结论先行

1. **两页不是两种界面，是同一个东西的两个粒度实例**：都在声明"**某个物理输出在某段时间里是什么**"，只是参数化方式不同——
   - DAO 页：按**段**参数化（每一列 = 一段，段带时长 µs，段内电平 0/1 或电压）；
   - 延时发生器页：按**边沿**参数化（每个通道起/止两个边沿，边沿时刻 = 自身延时 + 引用边沿链）。
2. 它们的真正任务不是"编辑表格"，而是 **把实验意图编译成设备程序，并在正确的时刻下发**。表格只是这份声明的输入界面。
3. 因此可以收束为**两条抽象要求**：**A1 值域声明**（类型+维度+单位+物理绑定+约束）与 **A2 时域与引用**（单位+原点事件+量化+引用图）；**编译/下发不是第三条抽象，而是 A1/A2 与后端之间的端口**。后端衔接验收标准就是这两条的可执行化（§3 的 B1–B10）。
4. 旧版真正缺的不是"页面"，是**声明的单一来源、编译的确定性、下发的可见性**这三件事；这也是新后端要验收的重点。

---

## 1. 两页在旧版里承担的任务

### 1.1 任务链（按"谁消费这份声明"排，不按控件排）

| | DAO 页（DAO Control） | 延时发生器页（Delay Generator） |
|---|---|---|
| **一句话任务** | 定义"一次 burst 内，24 路 DO + 8 路 AO 在每一微秒是什么" | 定义"16 个 ns 级边沿相对 T0 的时刻"（谁先谁后、谁等谁） |
| **声明的载体** | `timeInstructionDO (25×N)`、`timeInstructionAO (8×N)`、`invertDOChart (1×24)`、`labelActionDOChart`、`labelStepDAOChart`、`nbSteps`（`ControlExp_v20.py` L870-892） | `paramDG (8×6)`：每行 [name, offset, ref₁, delay₁, ref₂, delay₂]（`WindowDelayGenerator_v2_Cheng.py` L63、L279-324） |
| **编译成什么** | `complete_last_column` → `sample_per_step_table_DO/AO` → `writeDigitalData`/`writeAnalogData` → 1D buffer → NI `WriteDigitalLines`/`WriteAnalogF64`（L2786-2820、L198-232、L2496-2556） | `get_delay_table(paramDG, add_offset)` → 16 个整数 ns → `dlay {i+2},0,{ns}e-9`（L31-50、线程 L2635-2660） |
| **谁消费** | ① NI 任务（PFI6/7/0 上升沿触发，finite burst）；② **SuperLoop 扫描**（key 参数 `Duration Step`/`State DO`/`Value AO` 直接改这三张表，`ThreadRunExperiment16…py` L659-674、oneSLIteration docstring 的映射表）；③ 存档（`saveSequenceAuto` L1687-1720）；④ 另一台机器 Detektor（`saveExpSequence` 写 expParams、`write_info_exchange` 写迭代/扫描计划）；⑤ verifier（`build_expected.py` 1:1 复刻） | ① DG535 ×2（GPIB::2 / GPIB::5）；② **SuperLoop 扫描**（key 参数 `Delay Generator` 直接改 paramDG）；③ 存档（同一个 `paramDG` 文件）；④ 无 Detektor 共享 |
| **什么时候生效** | **只有点 Write**（`writeSequence` L2723）。Start 只是在 Write 之后 `StartTask×3`（`executor.py` L109-111） | **每个 SL 步、每次测量前都重下发**（`scheduler.py` `_do_step`：oneSLIteration → rewrite_tasks → configInstru → config_dg → execute_once） |
| **典型失效** | 首末列不对齐→序列末尾跳变；时长填 0→零样本 step；invert 漏勾→整路反相；**忘点 Write→卡里还是旧序列** | ref 成环→`while ref != 0` 死循环；`add offset` 语义混用→整体平移；未下发→旧延时 |

### 1.2 三个"旧版隐藏事实"，直接决定抽象要求

- **F-a 页面不是唯一消费者**：同一份数组还要喂给扫描循环、存档和另一台机器。页面"编辑即写共享 numpy 数组"（`ControlDAO` 与宿主各持一份引用），Edit 重建数组后宿主那份就过期了（我在 `ctrl/legacy_timing/test_moved.py` 里实测到了）。→ 声明必须有**单一来源**。
- **F-b 声明本身是扫描的靶子**：SuperLoop 的 key 参数就落在这三张表上，`rewrite_tasks` 按参数类型选择重写哪一部分（`State DO` 只重写数字、`Value AO` 只重写模拟）。→ 声明的**局部重编译**是可验收行为，不是优化。
- **F-c 下发是"显式且无回执"**：DAO 靠人记得点 Write，DG 每步盲发 18 条 SCPI，两者都没有"已下发/未下发"的可见状态。→ 这是新版必须补的语义。

### 1.3 与时间分层的关系（决定了"能不能合并成一张表"）

旧版时间层次（`docs/study/study_experiment_runtime.md` §1.1）：

```
L0 Schlag/PulseStreamer  1 ns      ⊂  L1 DAQ sample  time_resolution µs（默认 1 µs / AO 2 µs）
L2 DAO step（表格一列）  duration µs  ⊂  L3 单条序列（finite burst，全部 step 拼起来）
L4 iteration（同一 burst 重复 nbIterations 次） ⊂ L5 SuperLoop step ⊂ L6 SuperLoop（嵌套扫描）
```

两页分别落在 **L2/L3（DAO）** 与 **L0/边沿（延时发生器，ns）**，尺度差约 10³，**不能共轴、不能合并成一张图**；能共享的只有"控制条/状态/下发语义"。这条约束要在 UI 验收里写死。

---

### 1.4 术语与物理含义（DO / AO / T0 / Schlag）

| 术语 | 是什么 | 证据 |
|---|---|---|
| **DO** | 数字输出，**24 路 TTL 0/1**，NI PCI-6534（`/Dev1/port0:2/line0:7`），`time_resolution` µs/样本；一格 = 某路在某段"开/关" | `device_inventory.md` §1；`initialize_NIcards`；`writeDigitalData` |
| **AO** | 模拟输出，**8 路 ±10 V**，NI PCI-6713（`/Dev2/ao0:7`），**2 µs/样本（DO 的一半）**；一格 = 某路在某段的电压，**格间线性斜坡** | 同上；`writeAnalogData`（值变化即插值） |
| **T0** | **这台 DG535 自己的时间零点** = 它的触发事件；**不是 DAO 表的 t=0** | `get_delay_table` 只在本机 16 路内解析；代码仅下发 `tsrc 1`，无任何跨页绑定 |
| **Schlag 输出** | PulseStreamer **8 路数字 + 2 路模拟**，1 GHz（1 ns），`HARDWARE_RISING + AUTO rearm`，与 DAQ burst **并行播放** | `WindowSchlag_Cheng.py` L61-71；`Digital_pulese_v3_Cheng.py` |
| **DO 与 AO 的物理含义** | **软件不定义**。Action 列只是实验者写的标签，代码不校验、不映射到具体器件 | 表头 `labelActionDOChart/AOChart` 是自由文本 |

真实存档里它们长什么样（`params/Calibrations/spectrum_addressing_night_20230920_1/`，不是示意数据）：

| 页 | 实际名字 |
|---|---|
| DO（24） | `MOT / Zee / Rep_M. / Rep_Z / Raman Freq / Trig_Cmpt / CC_Mol_all / CC_Rep_all / CC_Z / Abort Assembler / pushout_AOM / Trig_exp / CC_pushout / Champs_Bcomp / MOT_Coils / Pompage / CC_OptPump / AOM RB1-4 / CC_Raman` → **全是"门/开关/给别的设备的触发"** |
| AO（8） | `MOT_F / MOT_P / Vz / Trap_P / Vx / Bx_STRONG / Bz_helm / Repump_amp` → **全是"场强/幅度"**，所以需要斜坡 |
| DG（16 沿） | `trig_VSG_IQ / red_blue_AWG / trig_schlag_box / Switch_rf_AOM_420 / ADD_and_PD_MW_AWG / SP_AWG_trigger` → **触发分发器**，其中一路就是**去触发 Schlag Box** |
| Schlag（8） | `EOM 420 / VSG / SP_AWG_trigger / AOM 1013 / AOM traps / gate Rohde Schwarz / single addressing / EOM addressing` → **ns 级门控**，落在一个 DAO step 的内部 |

两个从真实数据里捞出来的事实，直接决定抽象：

- **DG 的 T0 与 DAO 的 t=0 在代码里没有绑定**：DG 的用途（给 AWG/VSG/Schlag/RF 发触发，而这些事件必须落在 DAO burst 内）要求两者共源，但旧版只发 `tsrc 1`，两份旧研读文档对 `tsrc 1` 的解读还互相矛盾（一份"外部触发源"、一份"内部触发"）。**这层绑定是接线假设，不是软件合同。**
- **负延时真的出现在存档里**：DG 表有 `-2100 / -500 / -300 ns`，Schlag 表有 `-2340 ns`。旧版不做范围检查，也不解释物理含义 → 值域约束（A1）必须显式化。

---

### 1.5 三页是什么关系：一棵触发树，三种参数化

**没有软件绑定，只有接线共根。** 旧版三页之间零引用：DAQ 的 burst 由 NI PFI 上升沿启动，Schlag 由 PulseStreamer 的 `HARDWARE_RISING` 启动，DG 由自己的触发输入启动；三者都不读对方的任何数据。

工程上的实际触发树（由真实存档里的通道名反推）：

```
                    触发盒（同一上升沿 fan-out）
                    ├──► NI PFI6/7/0 ──► DAO burst（24 DO + 8 AO，µs）
                    │                        └─ 播放期间：相机触发线 → iXon 曝光
                    └──► DG535 T0 ──► 16 路边沿（ns）
                             ├─ trig_VSG_IQ        → VSG
                             ├─ red_blue_AWG       → AWG
                             ├─ ADD_and_PD_MW_AWG  → AWG
                             ├─ Switch_rf_AOM_420  → RF/AOM 开关
                             ├─ trig_schlag_box    → Schlag Box（HARDWARE_RISING）
                             └─ SP_AWG_trigger     → AWG
```

- **DG 的 T0** = DG535 的触发输入，唯一能把 ns 边沿"锚"到 µs 时间轴上的就是这根线；旧版没建模（§1.4）。
- **Schlag 的 T0** = 它自己收到的触发沿（上表里来自 DG 的 `trig_schlag_box` 那一路）。所以 **Schlag 与 DAO 是"同一触发根的两个分支"，不是父子关系**；Schlag 不是"从 DAO 的一格里点进去"的子页面，语义上却正好落在一格内部。
- **定量**：真实存档里 Schlag 各路边沿跨度 −2340…4565 ns ≈ **6.9 µs**，而同一份存档的 DAO 最短 step 是 **200 µs**、最长 90 ms。6.9 µs 只占 200 µs 的 **3.5%**——"一个大表格里的一小格"，用户当年的说法在数量级上成立。

### 1.6 延时发生器 与 Schlag：同一个概念模型，不同的参数集

**数据形式同构**：两者都是"每通道若干脉冲，每个脉冲两个边沿，每个边沿 = 参考边沿 + 延时；参考可跨通道链式，解析算法是同一个递归"。

| | 延时发生器（DG535 ×2） | Schlag（PulseStreamer） |
|---|---|---|
| 物理输出 | 2 台 × 8 路 = **16 路**（各自独立延时） | 1 台 **8 路数字**（+2 路模拟，不在时序页） |
| 数据结构 | `paramDG` 8 行 × 6 列 = `[name, offset, ref₁, delay₁, ref₂, delay₂]` | 每通道 `[name, offset, invert, n_pulses, (ref,delay)×2·n_pulses]` |
| 每单元脉冲数 | **固定 1 个**（两沿） | **1…4 个**（沿数 2…8） |
| 边沿总数 | 16（固定） | 2…16（随 n_pulses 变） |
| 参考集合 | `T0` + 编号 1…16，**排除自身通道** | `T0` + `字母+沿号`（如 `B3`），**不排除自身**（故可成环卡死） |
| 延时 | ns 整数，可为负（真实存档有 −2100） | ns 整数，可为负（真实存档有 −2340） |
| offset | 每行一个；**只有勾选 `add offset` 才**从解析结果里减去 | 每通道一个；**总是**加到以 `T0` 为参考的边沿上 |
| Invert | 无 | 有（逐通道） |
| 存储 | 定宽 8×6 字符串矩阵 | 变长 TSV（`schlagBox.txt`，一行一通道） |
| 下发 | GPIB `tsrc` + 8×`dlay`，**每 SL 步一次** | JSON-RPC `stream()` + `startNow()`，**编辑时一次** |
| 预览 | 2 图 × 4 层（AB/CD/EF/GH） | 1 图 × 8 层（A…H） |

**一个必须说清的差别**：DG 的两个边沿属于**两路不同的物理输出**（A 与 B 各收一条 `dlay`），GUI 把它们按"起/止"画成一个脉冲，这是**显示约定**；Schlag 的两个边沿属于**同一路输出**的一高一低，是**真实电平翻转**。所以：

- 抽象上：`DG ≡ Schlag(n_pulses=1, invert=False)` 的退化情形 → 可以共用同一套 schema 与解析器；
- 物理上：不能把 DG 的"脉冲"直接当 Schlag 的"脉冲"搬，下发目标与电平语义不同。

---

## 2. 收束：两个抽象要求（值域 + 时域）

你的提法"**一串特定数字类型 + 维度 + 具体物理含义的绑定**"抓对了**值域**那一半。缺的是**时域**那一半：同一串数字在 1 µs 和 1 ns 上不是一回事；DG 与 Schlag 的数还是**相对坐标**（必须沿引用图解析成绝对时刻）。所以正好两条——不是"值 + 编译"，而是"**值 + 时**"，编译/下发退化为端口。

### A1 值域声明（typed values + dimensions + physical binding）

每个页面 = 一组**带类型、维度、单位、物理通道绑定、取值约束**的记录/张量；它只是**声明**，不是样本。

| 页面 | 值域形态 |
|---|---|
| DAO DO | `bool[24, N]`，N = 步数 |
| DAO AO | `float[8, N]`，单位 V，段间线性 |
| DG | `row[8]{name: str, offset: int, ref: enum[0..16], delay: int}`，单位 ns |
| Schlag DO | `row[8]{name, offset, invert, n_pulses, per-edge (ref: enum, delay: int)}`，单位 ns |

- **绑定**：通道 → 物理输出。旧版只靠 Action 名字标注，软件不认；新版要显式（否则"哪个 DO 是 MOT"只有人能回答）。
- **约束**：±10 V、时长 ≥ 0、延时范围（负值要不要允许）、脉冲数 1..4、dtype 稳定。
- 判据：schema 校验、越界拒绝、单位/dtype 往返不变、存档往返。

### A2 时域与引用（time basis + origin event + reference graph）

每个页面的时间轴 = **（单位，原点事件，量化/采样）**；相对坐标必须沿**引用图**解析成绝对时刻，图必须是 DAG。

| 页面 | 单位 | 原点事件 | 量化 | 引用图 |
|---|---|---|---|---|
| DAO | µs | burst 起点 = NI PFI 上升沿 | `time_resolution`（DO 1×，AO 2×） | 无（按段给出） |
| DG | ns | 该 DG535 的触发输入（T0） | 1 ns | 16 边沿，可跨通道链式 |
| Schlag | ns | PulseStreamer 的 `HARDWARE_RISING` 边沿 | 1 ns | 每路 1-4 脉冲的边沿 |

- **跨页原点绑定**：T0 与 burst t=0 是不是同一事件？旧版没写（见 §1.4），新版必须显式声明并在验收里测（偏移量可配置、可测）。
- 判据：解析确定性、成环/悬空拒绝、量化边界（`duration < 量化单位` 怎么办）、原点偏移可见。

### 编译与下发不是第三条抽象，是 A1/A2 与后端之间的端口

- `compile(声明) → 设备产物`：**纯函数**（对应 B1/B3/B4）
- `commit(产物) → 回执`：**明确时机**（对应 B5/B10）

理由：编译规则（AO 斜坡、首末对齐、末步 padding、invert）是**必须发生的事**，不是另一种"声明"；把它当端口，验收标准才落得下去。

### 原来的 6 条子句归到哪

| 原子句 | 归入 |
|---|---|
| 两种参数化、两个时间基 | A2（单位/量化） |
| 编译确定性 | 端口 `compile`（B1） |
| 编译不变量 | 端口 `compile`（B3/B4） |
| 下发点与脏状态 | 端口 `commit`（B5/B10） |
| 引用图合法 | A2（引用图） |
| 同一份声明多方消费 | A1+A2 的**单一来源**要求（B7/B8/B9） |

**能统一的是数据契约，不是界面**：三页的值域+时域可以写成同一套 schema，但 DG 是"8 行 × 2 沿"、DAO 是"24×N 网格"、Schlag 是"8 路 × 1-4 脉冲"，界面形状由各自的参数化决定，不可能也不应该合成一张表。

**不属于这套抽象的东西**：AWG/VSG 的连续波形（不是分段电平/边沿）、校准流程、Detektor 的相机曝光（另一台机器）。

---

## 3. 后端衔接验收标准（B1–B10）

判据都做成**可执行**形式：给定一份声明文档，产出物逐项比。旧版基线 = `verifier/build_expected.py`（1:1 复刻）+ 我搬过来的两页（用来产声明）。

| ID | 验收项 | 通过判据 | 怎么测 | 旧版对应 |
|---|---|---|---|---|
| **B1** | 编译确定性 | 同一份声明连续编译两次，`dataDO1/dataDO2/dataAO` 逐字节相同；跨进程也相同 | 纯函数单测：两次 compile + `np.array_equal`；与 `build_expected.build()` 的 golden buffer 对比 | 旧版无纯函数边界，只有 Write 时的副作用 |
| **B2** | 时间基数正确 | `rateDO = 1e6/tr`、`rateAO = 5e5/tr`；`sampPerSeqDO = Σ(duration_i//tr)`；`durationSequence = sampPerSeqDO × tr`；实测播放时长与理论差 ≤ 1 sample | 单元断言 + sim 播放器回读时长 | `configure_timing_tasks`、`complete_last_column` |
| **B3** | 编译不变量 | ① 末列 DO/AO == 首列；② 末步 padding 在 `mod==0` 时仍 +4/+2；③ AO 斜坡第 k 点 = `prev + (cur-prev)·k/n`（k 不到 n）；④ 数字输出 = `(state+invert)%2` | 逐条 golden 断言（4 条独立用例，故意构造 mod==0 与斜坡段） | `build_expected.py` 的 R2/R3/R5 |
| **B4** | 退化输入 | `duration < tr` → 该 step 0 样本；`duration=0` 且状态变化 → 状态在硬件上被跳过（不是静默错）；前端必须提示 | 构造零时长 step，比对 buffer 长度与状态跳变 | 旧版是"静默 0 样本"（verifier E4/E11） |
| **B5** | 下发时机与幂等 | DAO 只在 Write 后改设备程序；DG 每次测量前下发；**声明未变时不产生设备写入**（或产生但回执与上次一致） | 计数设备调用：同文档连按两次 Write 期望 0 次重写；改一步期望只重写受影响部分 | `get_task_changes` 六 flag、`rewrite_tasks` 三分支 |
| **B6** | 引用图合法性 | 成环 / 悬空 / 指向已删边沿 → 编译期报错，带出链路（如 `A1→B1→A1`）；设备侧无任何写入；上一份可用程序保持生效 | 构造 3 类坏图，断言异常类型 + 设备调用计数 = 0 | 旧版成环即死循环 |
| **B7** | 存档往返 | save → load → 声明逐字段相等；编译产物逐字节相等；旧版 expParams 目录（7 个数组 + `paramDG` + `paramSL`）可直接读入 | 往返测试 + 读一份旧存档做兼容测试 | `saveSequenceAuto` L1687-1720 |
| **B8** | 被扫描参数化 | 扫描 `Duration Step`/`State DO`/`Value AO`/`Delay Generator` 时：只重编译并重下发对应部分；扫描值落到声明的正确字段；其它部分不变 | 每条 key 参数一个用例：改前/改后 compile 差异应只落在预期通道/步 | `rewrite_tasks` + oneSLIteration 映射表 |
| **B9** | 外部同步与触发红线 | 声明变化后，expParams + `write_info_exchange`（迭代数、嵌套 SL 数、每层步数、每层取值）必须与声明同版本；**下发顺序不得改变 `'r'` 触发的相对时刻** | 同步文件内容比对；触发链时序断言（下发耗时不得进入 burst 内） | `write_info_exchange`、`executor` L140 的 `'r'` |
| **B10** | 失败不损坏 + 可观测 | 任一校验失败/下发失败：① 设备保持上一份可用程序；② 返回结构化回执（哪条声明、哪个字段、为什么）；③ UI 可据此显示"未下发/下发失败" | 注入 4 类失败（坏值、成环、设备超时、权限），断言"无部分写入" + 回执字段齐全 | 旧版为黑箱：异常只 print |

> **B1/B3 是硬门槛**：这两条不过，其余验收没有意义（编译出来的东西和旧硬件语义不等价）。
> **B5/B10 是新增门槛**：旧版没有，但它们是"新版本质量"的主要来源。

### 3.1 怎么在"页面 → 后端"之间做验收（不用接硬件）

1. **声明侧**：用 `ctrl/legacy_timing`（原样旧控件）产声明，与用新的 `ctrl/ttl_pattern` 表达同一实验，**两份文档逐字段相等**。
2. **编译侧**：两支声明各自 `compile()`，与 `verifier/build_expected.build()` 的 golden buffer 逐字节比（B1/B3）。
3. **下发侧**：用 sim 设备（fake DAQ / fake DG）记录调用序列，断言 B5/B6/B8/B10；
4. **同步侧**：比对 expParams/InfoExchange 文件（B9）。
5. 硬件只在最后一步验收**时间精度**与**触发相位**，其余全部离线可判。

### 3.2 前端（两页）的验收附属条件

| ID | 判据 |
|---|---|
| U1 | 页面只产出声明 + 下发意图，不持有任何设备实现（`import` 检查） |
| U2 | 页面上能看到声明摘要：步数/总时长/样本数/最长边沿/引用链深度 |
| U3 | 页面上能看到"未下发（脏）/已下发/下发失败"三态，且失败原因可读 |
| U4 | 退化输入在编辑时就提示（零时长 step、成环、±10 V 越界、引用悬空），不等到下发才炸 |
| U5 | 两种粒度不共轴：DAO 页只有 µs 视图，DG 页只有 ns 视图，互不嵌套 |

---

## 4. 落到现有两套代码上

| | `ctrl/legacy_timing/`（原样搬） | `ctrl/ttl_pattern/`（新模块） |
|---|---|---|
| 声明 | ✅ 旧数组即声明 | ✅ `TTLPattern`（JSON 可存、设备无关、双视图） |
| 编译 | ❌（在旧主窗口里，未搬） | 🟡 形状级出口已有（`samples()`/`segments()`/`single_edges()`），缺与 NI/DG 的硬件级映射 |
| 下发 | ❌ | ❌（有意在模块边界之外） |
| 状态/回执 | ❌ | ❌ |
| 用途 | **声明侧 golden 来源** + 确认旧版细节 | 新 UI 基线；后端仍需补 compile→device 与 commit/回执 |

**建议的下一步（最小闭环）**：

1. 在新模块已有的形状级出口之上，由设备适配层实现 `compile()`，产物是 `{dataDO1, dataDO2, dataAO, sps_do, sps_ao, duration_us, dg_delays_ns}`，并与 `build_expected.py` 对齐（B1/B3/B4）。
2. 定义 `TimingSink` 端口：`commit(artifact) -> Receipt`（B5/B10/B11 的落点），先用 fake sink 记数验收。
3. 页面把"脏/已下发"做成显式状态（U3），这正好补上旧版最大的语义缺口。
4. 扫描（B8）先做单层 `Duration Step`，验证只重写数字部分，再扩到四类 key。

---

## 5. 待你确认的三点

1. **A1.4 的下发点**：DAO 保留"显式 Write"（旧肌肉记忆），还是改成"编辑即脏、运行时统一下发"？
2. **A1.6 的单一来源**：声明以文件/文档为准（推荐），还是仍以页面内存数组为准（旧习惯，但会漂移）？
3. **扫描是否纳入本层验收**：我倾向纳入（B8），因为旧版 SuperLoop 就是直接改这三张表；若你认为扫描属于另一层，就把 B8 挪走，A1 只剩编译/下发两条主线。

---

## 附录 A：旧版主窗口的 8 个 tab（`ControlExp_v20.py` L1285-1292）

`tab` = 主窗口顶部 `QTabWidget` 里的一页，点标签切换。8 页是**并列**的顶层页，不是层级关系。

| #（1 起） | 索引（0 起） | 标签 | 干什么 | 数据落点 |
|---|---|---|---|---|
| 1 | 0 | **DAO Control** | 时序大表格：24 DO × N 步 + 8 AO × N 步（µs） | `timeInstructionDO/AO`、`invertDOChart`、`nbSteps` |
| 2 | 1 | **Delay Generator** | DG535 ×2 的 16 路边沿（8 个脉冲，ns） | `paramDG` |
| 3 | 2 | Instruments | 仪器设定值表：每台被 `configInstru` 下发的设备一行 | `paramInstru` |
| 4 | 3 | Loops | SuperLoop 扫描表：扫哪个参数、哪些步/通道、几档、每档值 | `paramSL`、`list_params_SL` |
| 5 | 4 | AWG | 8 台 AWG 的独立子窗口（波形/参数） | 各 AWG 存档文件 |
| 6 | 5 | VSG | 矢量信号发生器设置页 | VSG 参数 |
| 7 | 6 | **Schlag Box** | PulseStreamer 8 路数字 + 2 路模拟，ns 序列 | `Sequence`、`schlagBox.txt` |
| 8 | 7 | Calibrations | 标定文件夹管理 + 校准流程（半荒废，见 `legacy_page_schlag_calib.md`） | 标定目录 |

**关键点**：第 7 个 tab 是**并列的第 7 页**，不是"从第 1 页的格子里点进去"的子页——旧版在界面上没有任何嵌套，只在语义上嵌套（Schlag 的 ns 序列落在某个 DAO step 内部）。这正是旧版的问题所在，也是新版可以改进的地方。

> 这份"接手前"快照里，`addTab` 8 页都建了，但只有前两页真正实例化（L1295-1296），其余 5 页的 `initTab_*` 被注释（需要硬件/中间件）；sim 模式下 Instruments 与 VSG 两个 tab 还被复用成了新版设备页。真机版的 8 页装配见 git 历史（`02_最早提交_1a35ff8`）。
