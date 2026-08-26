# 旧版功能逻辑基准：DAO Control 页 + Delay Generator 页

> 任务：t20（u2）｜性质：**只读研读，未改任何代码**；全论断标注 `文件:行号`
> 用途：**功能完整性基准文档**——新版 GUI 完成后逐条勾选（Part C 勾选清单），防功能缺失。
> 与 t15 关系：DAO 页 = µs 级序列编辑器（L1-L3 时间层次的操作面）；DelayGen 页 = **DG535 硬件**的 ns 级延时配置（GPIB 设备，**不是** PulseStreamer；与 Schlag ns 序列同为 ns 粒度但设备/协议完全不同）。
> 数据流总览：两页都是"面板控件直接写共享 numpy/list 数组 → Write/Edit 触发 → 运行线程消费"的**编辑即写、显式下发**模式（与 SLM 两阶段提交的"显式提交"哲学不同——这是新版要理解并兼容的旧习惯）。

---

# Part A — DAO Control 页

## A1. 页面职责一句话

**DAQ 时序序列编辑器**：以 Excel 风格表格编辑"24 路 DO 电平 × nbSteps 步 + 8 路 AO 电压 × nbSteps 步 + 每步时长（µs）"，经 writeSequence 构建 NI 卡的有限采样 burst（µs 级），由 PFI 上升沿触发播放（t15 §2.1）。

## A2. 功能点清单

### F1. Nb Steps 步数编辑
- 是什么：顶部 "Nb Steps" QLineEdit（默认 21，`ControlExp_v20.py` L856）。
- 操作：改数字 → `onChanged`（`DAOControl_1.py` L118-129）更新 `nbSteps`（int 校验，非法回退）。
- 数据写：`ControlDAO.nbSteps`（int）。
- 消费：表格列数（editPanel 重建）、writeSequence 取 `nbSteps = controlDAO.nbSteps`（L2645）、`complete_last_column` 的末步 padding 索引（L2699）。

### F2. Edit 按钮 = 清空重来（editPanelEmpty）
- 是什么：`DAOControl_1.py` L60-63 → L262-270。
- 操作：点 "Edit" → 全部数组重置：Action 名×24 / Step 名×nbSteps / `timeInstructionDO` 全 0 / `timeInstructionAO` 全 0 / `invertDOChart` 全 0，重建面板。
- 数据写：直接**覆写共享数组**（self.labelActionDOChart = np.asarray(...) 等）。
- ⚠️ **无确认对话框**（危险操作，新版应加确认但保留功能）。

### F3. Step N° + Add = 插入 step 列
- 是什么：`DAOControl_1.py` L66-74（Step N° 输入）、L142-201（addStep）。
- 操作：输入 1..nbSteps+1 的步骤号 → 点 Add → nbSteps+1 → 在指定位置**插入全 0 新列**（时长 0、名 "new"、DO/AO 值 0），数组原地 `resize(refcheck=False)`（L194-199）。
- 数据写：`timeInstructionDO`/`timeInstructionAO`/`labelStepDAOChart` 原地扩容。
- 消费：表格列数变化 → editPanel 重建（L201）；⚠️ **新列时长=0** → sps=0 零样本 step（verifier E4/E11），需手动填时长。

### F4. Step N° + Remove = 删除 step 列
- 是什么：`DAOControl_1.py` L203-259。删除指定列，nbSteps-1，**至少保留 1 步**（L205-207 警告）。

### F5. DOPanel：24 通道 × nbSteps 状态表（`gui/dao/DOPanel_1.py` L109-526）
表格结构：行 = 标题 / step 号 / Action+**step 名** / **时长行** / 24 通道行；列 = 动作名 | nbSteps 个状态格 | Channel | Invert（L141-143, L208-260）。

| 子功能 | 交互 | 数据写 | 备注 |
|---|---|---|---|
| **F5a. 点击染色翻转**（L367-390） | 单击状态格：0↔1，作用于**所有选中格** | `timeInstructionDO[i+1][j]`（L392-406） | 颜色 = `colorChart[line_idx%6]` 六色循环（L12-19, L57），state=0 白色（L54-55）；**颜色是通道身份不是状态值** |
| **F5b. 拖动批量选择**（L333-365） | 按住拖拽框选矩形范围 | —（仅选择） | ExtendedSelection + SelectItems（L162-163） |
| **F5c. 空格键翻转选区**（L476-502） | Space 翻转所有选中状态格 | 同上 | **纯键盘工作流**，A/B 稿均未提 |
| **F5d. 时长行编辑**（L247-260） | 第 3 行每步时长（µs），双击编辑，QIntValidator | `timeInstructionDO[0][j]`（L457-462） | 多选批量同步（on_item_changed L408-434） |
| **F5e. Step 名编辑**（L227-240） | 第 2 行 step 名（"Step1"...） | `labelStepDAOChart[0][j]`（L445-450） | — |
| **F5f. 动作名编辑**（L262-277） | 通道行第 0 列（默认 "Action"） | `labelActionDOChart[0][i]`（L451-456） | editPanelEmpty 重置（L264） |
| **F5g. Invert 复选框**（L309-323, L466-474） | 每通道勾选 | `invertDOChart[0][i]`（L466-474） | **影响实际输出**：writeDigitalData 取 `(state+invert)%2`（`build_expected.py` L117-121）——表格显示逻辑值，输出可能被取反 |
| **F5h. Channel 标签列**（L300-308） | 只读 "DIO A0..A7 / B0..B7 / C0..C7" | — | 对应 taskDO1(port0+port1=16ch)/DO2(port2=8ch)（`ControlExp_v20.py` L2311-2320） |
| **F5i. 标题行**（L208-211） | "Digital Outputs Controller (in μs)" | — | 单位提示：µs |

### F6. AOPanel：8 通道 × nbSteps 电压表（`gui/dao/AOPanel_1.py` L62-383）
表格结构：行 = 标题 / 8 通道行；列 = 动作名 | nbSteps 个电压格 | "AO0..7" 标签（L155-205）。

| 子功能 | 交互 | 数据写 | 备注 |
|---|---|---|---|
| **F6a. 电压值编辑**（L166-176, L23-58） | 双击编辑，QDoubleValidator **-10..10 V, 6 位小数** | `timeInstructionAO[i][j]`（L338-342） | 显示 `format_float_to_min_precision`（L13-20：去尾零、最少 1 位小数） |
| **F6b. 拖动批量选择**（L218-250） | 拖拽框选（限值格区域，L237-240） | — | — |
| **F6c. 空格 = 批量赋值对话框**（L283-306） | Space → QInputDialog.getDouble(**-10..10, 5 位小数**) | 所有选中格 | **键盘工作流**；精度 5 位 ≠ 编辑 6 位（不一致，H11） |
| **F6d. 右键菜单批量赋值**（L309-335） | 右键 → "批量赋值" 同上对话框 | 所有选中格 | — |
| **F6e. 多选联动编辑**（L253-280） | 编辑一格 → 其余选中格同步 | 同步写 | — |
| **F6f. 动作名编辑**（L179-188） | 第 0 列 | `labelActionAOChart[0][i]`（L344-350） | — |
| **F6g. 通道标签**（L190-196） | 只读 "AO0".."AO7" | — | — |
| **F6h. 标题**（L158-160） | "Analog Outputs Controller (in V)" | — | 单位提示：V |

### F7. Time resolution (µs) — DAO 时间粒度唯一控制点
- 是什么：主窗口顶部 "Time resolution (us)" QLineEdit（`ControlExp_v20.py` L1208-1209，默认 1）。
- 操作：改数字（写序列前）。
- 数据写：`self.time_resolution`（writeSequence 时读，L2652）。
- 消费（`configure_timing_tasks` L2342-2367）：`rateDO = 1e6/tr`、`rateAO = 5e5/tr`；`sample_per_step = duration//tr`（DO）/`//2tr`（AO）（L2692-2693）；`durationSequence = sampPerSeqDO×tr` µs（L2342）。

### F8. writeSequence（Write 按钮，`ControlExp_v20.py` L2606-2666）
流程：①重置计数/进度条（L2618-2626）②`write_info_exchange` + `saveExpSequence`（L2633-2634，与 Detektor 共享）③取 controlDAO 数组**引用**（L2637-2639——同一对象，面板编辑立即可见）④nbSteps（L2645）⑤time_resolution（L2652）⑥`complete_last_column`（L2655）⑦`get_task_changes`（L2658）⑧`create_memory_tables`（L2660）⑨startButton 使能（L2665）。

### F9. complete_last_column（L2669-2703）+ NI 数组构建
- 首末列对齐：最后一列 DO/AO 值强制 = 第一列（L2677-2684，防序列跳变）。
- sps 表：`sps_do[step]=duration//tr`、`sps_ao[step]=duration//(2tr)`（L2691-2693，**AO 用 DO 的时长行**）。
- 末步 padding：DO 总样本补成 4 的倍数、AO 补成 2 的倍数（L2699-2700；**mod==0 仍加**，verifier R2 不变量）。
- `configure_digital_value`（L2379-2419）：writeDigitalData 生成 24×sampPerSeqDO（含 invert）→ 切 DO1(16×)/DO2(8×)（L2398-2399）→ WriteDigitalLines×2。
- `configure_analog_value`（L2421-2430）：writeAnalogData（**相邻 step 值变 → 线性斜坡**，`build_expected.py` L134-149）→ WriteAnalogF64。

### F10. 任务触发配置（initialize_NIcards，L2285-2332）
taskDO1(16ch, PFI6 上升沿)/taskDO2(8ch, PFI7)/taskAO(8ch ±10V, PFI0)；`configure_timing_tasks`（L2362-2377）CfgSampClkTiming finite + CfgOutputBuffer。消费：`executor.execute_once` StartTask×3（`executor.py` L109-111）。

### F11. 增量重配（get_task_changes，L2705+）
6 个变化 flag（nbSteps/duration/time_resolution/inversion/digital/analog，L2727-2732）→ 只对变化部分重配（**性能优化**：不每次全量重配 NI 卡）。

### F12. 保存/加载（saveSequenceAuto L1577-1585 / 加载 L2019-2059）
保存：labelActionDOChart/labelStepDAOChart/timeInstructionDO/nbSteps/invertDOChart/labelActionAOChart/timeInstructionAO；加载：恢复数组 → `controlDAO.updateCharts`（L2046，重建面板）→ `delayGeneratorWindow.load_params_DG`（L2059）。

## A3. 隐藏功能/易遗漏点

| # | 点 | 风险/影响 |
|---|---|---|
| H1 | **时长行在 DO 表内第 3 行**（F5d），不是独立控件 | 新版若把时长独立成控件会破坏肌肉记忆位置（P3） |
| H2 | 首末列自动对齐 + 末步 padding（F9） | 新版数组构建必须 1:1 保留（verifier 已复刻为不变量） |
| H3 | 六色 = 通道身份（line_idx%6），非状态 | 新版若改用统一色板会丢"通道分组"视觉 |
| H4 | Invert 复选框影响实际输出（F5g） | **A/B 稿均未提 invert**——新版漏掉则输出语义错误 |
| H5 | AO 斜坡（非阶跃） | 波形预览必须画斜坡，仅标 step 边界不够（A 稿 StepBoundaryLayer 不足） |
| H6 | Add 插入的列时长=0（F3） | 零样本 step（sps=0）；新版插入逻辑需保留此语义或加引导 |
| H7 | Edit 清空无确认（F2） | 保留功能 + 新版加确认（改进点） |
| H8 | 编辑即写共享数组，无撤销 | 所见即所得但误操作无回退；新版黄绿体系是自然补强 |
| H9 | 无撤销/重做 | — |
| H10 | nbSteps 变化 → 面板整体重建（editPanel L272-308） | 大表重建开销；新版 QTableWidget 需处理 |
| H11 | AO 编辑 6 位 vs 批量赋值 5 位小数（F6a vs F6c） | 精度不一致的旧行为，新版可统一 |

## A4. 与新版映射（A/B 稿）

| 功能 | A 稿落点 | B 稿落点 | 可能漏掉（重点） |
|---|---|---|---|
| F1 nbSteps / F3-F4 Add-Remove | 时序页旧表编辑器（§1.2 P3-4 红线"24×21 布局不改"） | DAO 页 Layer1 不动表 | **F3/F4 列插入/删除**（QTableWidget 需重实现） |
| F5a-c 点击/拖动/空格 | 原样保留（A 稿承诺） | 原样保留 | **F5c 空格翻转 / F6c 空格批量赋值**——键盘工作流 A/B 稿均未提 |
| F5d 时长行 | 表内位置（§2.2 行模板未覆盖时长行） | 不动 | **时长行位置**（H1） |
| F5g Invert | — | — | ⚠️ **invert 复选框完全未提**（H4，漏则输出错） |
| F6 AO 表 | 原样保留 | 原样保留 | **AO 斜坡**（H5，预览须画） |
| F7 time_res | 顶部操作区原样（§1.1） | 顶部栏原样 | — |
| F8-F11 writeSequence 链 | 保留（新 GUI 只加显示层，§4.2） | 保留 | **F11 增量重配**（性能）与 **F10 PFI 触发**（t15 §2.1） |
| F12 存档 | collect/load 快照（§3.5） | 保持 | 存档格式兼容（load_params_DG 引用） |
| 波形预览 | A 稿时序页 TTL 图（§5.2） | B 稿 DAO 页 mpl 预览（§5.1） | 画 AO 斜坡 + step 边界（H5） |

**A 稿特别提醒**：A 稿三区骨架把"设备控件区/时序控件区/辅助显示图区"模式化——DAO 页是"表编辑器 + TTL 图"组合（§1.3 时序 tab 行），但**时长行/invert/空格批量**这三个细节若在重构中被"美化"掉，用户会直接感知功能缺失（P3 红线）。

---

# Part B — Delay Generator 页

## B1. 页面职责一句话

**DG535 双延时发生器（GPIB::2 + GPIB::5）的 ns 级延时配置器**：编辑 16 路输出（8 通道 × 2 沿）的延时（ns）与参考通道（可链式引用），预览脉冲时序图，运行前经 configDelayGenerator 下发到硬件。

## B2. 功能点清单

### D1. 8 通道 × 双沿编辑网格（`WindowDelayGenerator_v2_Cheng.py` L86-143）
- 是什么：DG1/DG2 两个 4 通道网格（"Delay Generator N (in ns)"，L90-92）；每通道行 = Name + Offset + 每沿 (Ref. + Delay)。
- 数据结构：`paramDG = [['0']*6]*8`（L63）= 8 行 × [**name, offset, ref1, delay1, ref2, delay2**]；行映射 `line = 4*(DG-1)+ch//2`（L279），列映射 ref=2/4、delay=3/5（L324, L345）。
- 数据写：各控件 textChanged 直接写 `parent.paramDG`（L285-332）——**编辑即写**。
- 消费：Edit 按钮 / 运行 configDelayGenerator。

### D2. Ref. 参考通道组合框（L334-375）
- 选项：T0 + 其它 15 通道（排除自身，L347-353）。
- 选择 → `paramDG[line][2/4] = 1+8*j+i`（通道编号，L371）；激活即重算（`referenceChanged` L358-360 → sendParamDG）。
- 恢复时编号→通道名换算（L254-262）。

### D3. Name / Offset / Delay 编辑（L267-332）
- textChanged → 直接写 paramDG（Delay 转 int L331）；**回车 → sendParamDG**（重算+重画，L283/306/327）。

### D4. Edit 按钮 → sendParamDG（L168-171, L198-205）
- `get_delay_table`（L31-50）：**参考链式累加**求绝对延时（ref 非 0 时沿引用链累加直到 T0，L41-44）；`add_offset` 勾选时减 offset（L46-48）。
- emit `editParamDGSignal` → 主窗口 `getParamDG`（`ControlExp_v20.py` L1362, L1504-1508：`self.paramDG = delayGeneratorWindow.paramDG` 引用挂载）。
- `plot_pulses`（L207-236）重绘。

### D5. editParamDGSignal → getParamDG
- 数据写：`ExpControl.paramDG` 引用 = 面板的 paramDG（同一对象）。
- 消费：运行线程 `configDelayGenerator`（线程 L2643：`listeDG = self.parent.paramDG`）。

### D6. matplotlib 脉冲时序预览（L207-236）
- 2×1 子图（DG1/DG2）；x = Time(ns)，t 范围 = **-5%..105% × max(delay)**（L210-211）；y 轴 = GH/EF/CD/AB 四层（L226）；每通道对画 `square_pulse`（内高 +0.75，L21-29）；黑色竖线 t=0（L230）。
- 分辨率 = 底部 "Resolution (ns)" 输入（默认 1，L181-184）→ 仅影响绘图采样密度（`num_samples=(tmax-tmin)/res`，L213），**不是硬件分辨率**。
- 内置 NavigationToolbar（L154）。

### D7. add offset 复选框（L173-175, L191-195）
- 状态存 `add_offset_check_ischecked`（L191-195）；消费：configDelayGenerator 传参（线程 L2644）。

### D8. 运行消费：configDelayGenerator（线程 L2635-2660）
- sim：无 visa 直接跳过（L2639-2641）。
- 真机：`get_delay_table(paramDG, add_offset)`（L2645）→ DG1(GPIB::2) + DG2(GPIB::5)：`tsrc 1`（外部触发源，L2649/2656）+ `dlay {i+2},0,{delay}e-9`（8 路 × 2 台，**通道 2..9，ns 单位**，L2650-2658）。
- 调用点：scheduler 每 SL 步（`scheduler.py` L247-251）与无 SL 路径（L281-283）——**每个 SuperLoop step 都重新下发**。

### D9. 加载恢复（load_params_DG，L238-265）
- 从 `parent.paramDG` 恢复 Name/Offset/Delay/Ref（ref 编号→通道名换算 L254-262）→ 最后 sendParamDG（重画）。

### D10. 保存
- paramDG 随 saveSequenceAuto 保存（`ControlExp_v20.py` L1585 等）。

## B3. 隐藏功能/易遗漏点

| # | 点 | 风险/影响 |
|---|---|---|
| H1 | **8×6 实为 16 路双沿**：8 行 = 4 通道 × 2 台，每行 2 组 (ref, delay) | 新版若按"8 通道×6 字段"实现成单沿，功能减半（A 稿表述正确但易被实现简化） |
| H2 | **Ref 链式引用无循环保护**（L41-44） | 循环引用会死循环；新版应保留语义 + 加环检测（改进点） |
| H3 | **add offset 语义** = 绝对延时减公共偏移 | 与 Schlag 的 offset（沿级偏移）不同，勿混 |
| H4 | "Resolution (ns)" 只影响绘图采样 | 勿误解为硬件分辨率；DG535 实际精度 ns 级（命令 e-9） |
| H5 | **编辑即写 paramDG，但真机下发只在 Edit/运行** | "改了没生效"是旧版固有语义（P1-2 的例外）；新版黄绿若定义"已下发"需与 registry 提交语义区分 |
| H6 | 每条 QLineEdit 回车都触发全图重绘（returnPressed→sendParamDG） | 交互性能细节 |
| H7 | **DG535 通道映射 dlay i+2**（通道 2..9）+ `tsrc 1` 外部触发 | 真机协议细节；黑盒纪律下驱动层不动，但 GUI 层字段语义要对应 |
| H8 | 无范围校验（delay 可为任意 int，负值→预览 tmin<0） | 新版可加校验（改进点） |

## B4. 与新版映射（A/B 稿）

| 功能 | A 稿落点 | B 稿落点 | 可能漏掉（重点） |
|---|---|---|---|
| D1 双沿网格 | 延时页"DG1/DG2 8 通道×6 字段表"（§1.2 延时 tab） | 延时页 Layer1 加黄绿指示 | ⚠️ **双沿结构**（每通道 2 组 ref/delay） |
| D2 Ref 链式引用 | 未细说 | 未细说 | ⚠️ **跨通道参考 + T0 语义**（D2/H2） |
| D3 编辑即写 | 行内编辑 + registry（§2.2 行模板） | 黄绿指示（paramDG 编辑后黄/绿） | **"下发"语义定义**（H5）：registry 的"提交"= bridge.set；DG 的"生效"= Edit/运行下发——两套语义需在 UI 上区分，B 稿未细化 |
| D4-D5 Edit/信号 | 保留（黑盒纪律） | 保留 | — |
| D6 脉冲预览 | A 稿列为"可选"（§4.4 延迟图） | 保留旧 mpl 图 | ⚠️ **建议必做**：它是 DG 配置的即时视觉验证（P1-2）；且是**第二个 ns 级视图**（与 Schlag ns 同粒度、不同设备），t15 §7.1 的"两个 ns 视图"清单应含它 |
| D7 add offset | 未提 | 未提 | ⚠️ 消费在 configDelayGenerator（线程 L2644），漏则真机下发错误 |
| D8 configDelayGenerator | 黑盒保留 | 黑盒保留 | 每 SL 步重下发（scheduler L247-251）的语义 |
| D9-D10 存档 | collect/load | 保持 | ref 编号→通道名换算（load_params_DG） |

**A 稿特别提醒**：A 稿延时页设计（§1.2/§1.3）只写了"8 通道延迟表格 + 脉冲预览图（可选）"——**双沿、参考链、add offset 三个核心语义均未展开**，且把预览图降级为"可选"。按 P2-5 精神（编辑界面内嵌预览），预览应必做；双沿与参考链是 P3 功能完整性的硬要求。

---

# Part C — 两页共用基线

## C1. 数据流汇总（两页一致的模式）

```
[DAO 页] 面板控件(点击/双击/空格/拖动) → 直接写共享数组
    timeInstructionDO/AO, invertDOChart, label*Chart, nbSteps   (F5/F6, 编辑即写)
    → Write(writeSequence L2606): complete_last_column → get_task_changes
    → configure_digital/analog_value → WriteDigitalLines/AnalogF64   (F8-F11)
    → Start: executor.execute_once → StartTask×3(PFI 触发) → 硬件播 burst (t15 §5)

[DelayGen 页] 控件(textChanged 即写 paramDG; 回车/Edit 触发)
    → sendParamDG: get_delay_table(参考链+offset) → editParamDGSignal → getParamDG 挂载
    → 运行: scheduler 每 SL 步 configDelayGenerator → DG535 GPIB 下发 (D8)
```

**共性**：两页都是"**编辑即写内存数组 + 显式触发下发**"（Write 按钮 / Edit 按钮 / 运行线程）——没有自动提交、没有 dirty 跟踪。SLM 两阶段提交（黄绿）移植到这两页时，**必须把"提交"重新定义为"下发（Write/Edit/运行）"而非"写内存"**，否则黄绿语义失真（用户看到绿=已写内存，但硬件未生效）。

## C2. 功能完整性勾选清单（新版完成后逐条打勾）

### DAO Control 页
- [ ] F1 Nb Steps 编辑（含非法输入回退）
- [ ] F2 Edit 清空重来（建议加确认）
- [ ] F3 Add 插入 step 列（原地扩容、新列时长 0）
- [ ] F4 Remove 删除 step 列（至少保留 1 步）
- [ ] F5a 点击翻转状态格（多选联动，六色通道着色）
- [ ] F5b 拖动批量选择
- [ ] F5c 空格键翻转选区
- [ ] F5d 时长行编辑（表内第 3 行，µs，IntValidator）
- [ ] F5e Step 名编辑
- [ ] F5f 动作名编辑（DO）
- [ ] F5g **Invert 复选框**（影响实际输出）
- [ ] F5h Channel 标签（DIO A/B/C）
- [ ] F6a AO 电压编辑（-10..10，6 位）
- [ ] F6b AO 拖动批量选择
- [ ] F6c AO 空格批量赋值对话框
- [ ] F6d AO 右键批量赋值
- [ ] F6e AO 多选联动编辑
- [ ] F6f 动作名编辑（AO）
- [ ] F7 Time resolution (µs)（rateDO/AO 联动）
- [ ] F8 writeSequence 全流程（含 write_info_exchange + saveExpSequence）
- [ ] F9 complete_last_column（首末对齐 + sps 表 + padding +4/+2）
- [ ] F10 NI 任务配置（PFI6/7/0 触发、finite burst）
- [ ] F11 增量重配（6 flag 比较）
- [ ] F12 存档（7 个数组 + paramDG 联动加载）

### Delay Generator 页
- [ ] D1 双 DG 网格（4 通道 × 2 台，含双沿 = 16 路 ref/delay 对）
- [ ] D2 Ref 组合框（T0 + 其它 15 通道，跨通道引用）
- [ ] D3 Name/Offset/Delay 编辑（textChanged 即写 + 回车重绘）
- [ ] D4 Edit → get_delay_table（参考链累加 + offset 减除）→ 信号 + 重绘
- [ ] D5 paramDG 引用挂载 ExpControl
- [ ] D6 matplotlib 脉冲预览（ns 轴，GH/EF/CD/AB 分层，t=0 竖线，NavigationToolbar）
- [ ] D7 add offset 复选框（状态传 configDelayGenerator）
- [ ] D8 configDelayGenerator（GPIB::2/5，tsrc 1 + dlay i+2 e-9，每 SL 步重发）
- [ ] D9 load_params_DG（ref 编号→通道名换算）
- [ ] D10 存档（paramDG）

## C3. 对 A/B 稿的最终提示（按严重度）

1. **P0（功能缺失=不可用）**：DAO invert 复选框（F5g）；DelayGen 双沿 + 参考链（D1/D2）；AO 斜坡绘制（H5）。
2. **P1（工作流破坏）**：空格批量操作（F5c/F6c）；时长行表内位置（H1）；add offset（D7）；增量重配（F11）。
3. **P2（体验回归）**：Edit 无确认（H7）；批量赋值精度不一致（H11）；ref 循环引用无保护（H2，可加环检测改进）。
4. **语义提醒**：两页都是"编辑即写 + 显式下发"——SLM 黄绿移植需把"提交"定义为"下发"（C1），A/B 稿均未处理此语义映射。

---

## 引用索引

| 事实 | 位置 |
|---|---|
| DAOControl 顶部栏（Nb Steps/Edit/Step N°/Add/Remove） | `gui/dao/DAOControl_1.py` L44-100 |
| addStep/removeStep 列插入删除 | L142-259 |
| editPanelEmpty 清空 | L262-270 |
| editPanel 重建 | L272-308 |
| DOPanel 表格结构与交互 | `gui/dao/DOPanel_1.py` L109-526 |
| DO 点击翻转 / 拖动 / 空格 | L367-390 / L333-365 / L476-502 |
| DO 时长行/Step 名/动作名/Invert | L247-260 / L227-240 / L262-277 / L309-323, L466-474 |
| AOPanel 表格与交互 | `gui/dao/AOPanel_1.py` L62-383 |
| AO 批量赋值（空格/右键） | L283-306 / L309-335 |
| DelayGen 网格/paramDG 结构 | `gui/windows/WindowDelayGenerator_v2_Cheng.py` L62-143 |
| ref 链式求延时 get_delay_table | L31-50 |
| Edit/plot_pulses | L198-236 |
| DG 各控件写 paramDG | L267-375 |
| DAO tab 装配 | `main/ControlExp_v20.py` L1292-1308 |
| DelayGen tab 装配 + editParamDGSignal | L1352-1362 |
| getParamDG | L1504-1508 |
| writeSequence / complete_last_column / configure_* | L2606-2666 / L2669-2703 / L2379-2430 |
| initialize_NIcards（PFI 触发） | L2285-2332 |
| 存档（7 数组 + paramDG） | L1577-1585 |
| configDelayGenerator（GPIB 下发） | `experiment/ThreadRunExperiment16_Le_withelectrode.py` L2635-2660 |
| scheduler 调用 configDG | `experiment/scheduler.py` L247-251, L281-283 |
| 数组构建 1:1 复刻（invert/斜坡/padding 佐证） | `verifier/build_expected.py` L64-150 |

*本稿为只读研读，未修改任何源代码。*
