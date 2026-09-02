# 时序功能梳理 · 功能完整性审计（t34）

> 审计人：or-stealth（方案评审与创新官）｜性质：只读审计，未改任何代码
> 输入基准：`legacy_page_dao_delaygen.md`（t20）/ `legacy_page_instruments_loops.md`（t19）/ `legacy_page_schlag_calib.md`（t22）/ `legacy_page_awg_vsg.md`（t21）——4 份研读覆盖旧版 8 个页面（任务书说的"7 页"实为 4 文档 8 页，无缺漏）；`detector_summary.md` + `detector_comm_protocol.md` + `detector_main_program.md` + `detector_camera_timing.md` + `detector_feedback_roi.md` + `detector_inventory.md`（det1–det6）；被审对象：`gui_proposal_A.md` / `gui_proposal_B.md` / `gui_proposal_final_review.md`（融合稿）。
> 方法：把研读文档中所有**时序相关**功能点抽平成编号清单（T1…），逐条判定新版方案覆盖状态（✅ 显式覆盖 / 🟡 隐式覆盖＝靠"原样保留"类承诺，未点名 / ❌ 未覆盖），再对七个高危项逐一复核，最后给数据流、双机协同检查与结论。
> 行号引用沿用研读文档（其基于当日仓库快照）。

---

## 0. 一页结论

| 问题 | 结论 |
|---|---|
| 总覆盖度 | **约 58/100**——"页面骨架级"覆盖良好（9-tab 同构、DAO 表原样、独立窗口保留），“功能点级”覆盖有明显空洞：**双机协同（≈35%）与 AWG/VSG 运行时功能（≈55%）是最大洼地** |
| 七个高危复核 | 显式覆盖 1 项（Despacito 手动路径）、隐式覆盖 2 项（DAO invert、expParams 部分）、**未覆盖 4 项**（DelayGen 双沿参考链、Lock-from-Dummy 服务、Schlag HARDWARE_RISING、Detector 暂停协同） |
| 必须补的清单 | **10 项（M1–M10）**，其中 M5/M6/M7 关乎实验同步安全与跨机契约，建议在任何施工开始前落进方案文本 |
| 一句话提醒 | 新版方案的时序视角目前是“**编辑器视角**”（表格/面板怎么摆），缺“**运行时视角**”（谁触发谁、谁等谁、断链会怎样）。本审计就是把运行时视角补上 |

---

## 1. 时序功能完整性清单（编号勾选表）

> 覆盖列判据：✅＝方案文本点名该功能；🟡＝靠"原样保留/黑盒不动"类承诺间接覆盖（实现时可能被"美化"掉）；❌＝两稿+融合稿均无落点。

### 1.1 DAO Control 页（µs 级序列编辑器）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T1 | Nb Steps 编辑（int 校验、非法回退） | DAOControl_1 L118-129 | 🟡 A"24×21 布局不改" | 低——但重实现表格时须保留 |
| T2 | Edit 清空重来（覆写全部数组，无确认） | L262-270 | 🟡 同上 | 低；新版应加确认框（改进点） |
| T3 | Add 插入 step 列（原地扩容、新列时长=0） | L142-201 | ❌ 未点名 | 中：零时长 step（sps=0）语义易丢 |
| T4 | Remove 删除 step 列（至少留 1 步） | L203-259 | ❌ 未点名 | 中 |
| T5 | DO 点击染色翻转（多选联动、六色=通道身份） | DOPanel L367-390 | 🟡 | 低；六色语义勿改成统一色板 |
| T6 | DO 拖动批量选择 | L333-365 | 🟡 | 低 |
| T7 | **空格键翻转选区（纯键盘工作流）** | L476-502 | ❌ A/B 稿均未提 | **高：重度用户肌肉记忆** |
| T8 | 时长行编辑（**表内第 3 行**，µs，IntValidator，多选同步） | L247-260, L408-434 | ❌ 位置未点名 | 高（H1）：挪出表格破坏 P3 |
| T9 | Step 名 / Action 名编辑 | L227-240, L262-277 | 🟡 | 低 |
| T10 | **Invert 复选框（影响实际输出 `(state+invert)%2`）** | L309-323, L466-474; build_expected L117-121 | ❌ 未点名（详见 §2-R1） | **极高：漏则输出语义错误** |
| T11 | Channel 标签（DIO A/B/C ↔ taskDO1/2 分组） | L300-308; ControlExp L2311-2320 | 🟡 | 低 |
| T12 | AO 电压编辑（-10..10V，6 位小数）+ 多选联动 | AOPanel L166-176, L23-58, L253-280 | 🟡 | 低 |
| T13 | AO 空格/右键批量赋值对话框（精度 5 位旧行为） | L283-306, L309-335 | ❌ 键盘路径未提 | 中高 |
| T14 | Time resolution (µs)（rateDO=1e6/tr、rateAO=5e5/tr 联动） | ControlExp L1208-1209, L2342-2367 | ✅ A/B 顶部栏原样 | 低 |
| T15 | Write 按钮 = writeSequence 全流程（含 write_info_exchange + saveExpSequence） | L2606-2666 | 🟡 "新 GUI 只加显示层" | 中：write_info_exchange 是 Detector 侧依赖（§4） |
| T16 | complete_last_column（首末列对齐 + sps 表 + 末步 padding +4/+2，mod=0 也补） | L2669-2703 | 🟡（verifier R2 已复刻） | 中：数组构建 1:1 不可"优化" |
| T17 | **AO 相邻 step 线性斜坡输出（非阶跃）** | L2421-2430; build_expected L134-149 | ❌ 预览未要求画斜坡 | **高：TTL 图只画阶跃会误导读图** |
| T18 | NI 任务触发配置（taskDO1=PFI6↑ / taskDO2=PFI7↑ / taskAO=PFI0↑，finite burst） | L2285-2332, L2362-2377 | 🟡 黑盒不动 | 低（但见 §3 断点 D5） |
| T19 | 增量重配 get_task_changes（6 变化 flag 只重配变化部分） | L2705+ | ❌ 未点名 | 中：全量重配会拖慢迭代节奏 |
| T20 | 存档/加载（7 数组 + nbSteps + invert + paramDG 联动 load_params_DG） | L1577-1585, L2019-2059 | 🟡 A collect/load 快照 | 中：**格式兼容**（旧存档能被新版读） |

### 1.2 Delay Generator 页（ns 级，DG535 ×2）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T21 | **双沿网格：8 行×[name,offset,(ref,delay)×2] = 16 路输出** | WindowDG L63, L86-143 | 🟡 A"8 通道×6 字段"字面含 6 字段但未解释双沿 | **高（H1）：实现成单沿则功能减半** |
| T22 | **Ref 参考链式引用（T0+其它 15 通道，沿链累加至 T0）** | L334-375; get_delay_table L31-50 | ❌ 未提 | **极高**：这是 DG 配置的核心语义 |
| T23 | Name/Offset/Delay 编辑即写 + 回车重算重绘 | L267-332 | ✅ B 黄绿指示 | 低 |
| T24 | Edit → get_delay_table（链式累加 + offset 减除）→ editParamDGSignal → ExpControl.paramDG 引用挂载 | L168-171, L198-205; ControlExp L1362, L1504-1508 | 🟡 黑盒保留 | 中："下发"语义定义（§3 断点 D2） |
| T25 | add offset 复选框（状态传 configDelayGenerator） | L173-175, L191-195; 线程 L2644 | ❌ 未提 | **高：漏则真机延时错** |
| T26 | matplotlib 脉冲预览（ns 轴、GH/EF/CD/AB 分层、t=0 竖线；Resolution 仅影响绘图） | L207-236 | 🟡 A 列"可选"/B 保留旧图 | 中：评审意见升必做（P2-5） |
| T27 | 运行消费 configDelayGenerator（GPIB::2/5，tsrc 1，dlay i+2 e-9，**每 SL 步重下发** scheduler L247-251/L281-283） | 线程 L2635-2660 | 🟡 黑盒 | 中：每步重下发语义是扫描正确性的根 |
| T28 | load_params_DG（ref 编号↔通道名换算）+ paramDG 存档 | L238-265 | 🟡 | 低 |

### 1.3 Instruments 页（运行时参数供给）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T29 | paramInstru 内存缓冲 + OK 信号挂载（编辑不发设备） | WindowAddInstru L54-111; ControlExp L1510-1517 | ✅ registry 两阶段提交语义对应 | 低 |
| T30 | 动态添加/删除仪器（59 类型 ComboInstru） | L68-108, L166-225 | 🟡 融合稿 Q4 方案（固定面板+旧添加器入口） | 中：未迁移仪器的参数编辑通路 |
| T31 | **configInstru 每 step 消费**（scheduler._do_step → _config_instru → bridge.set/_migrator.config） | ThreadRun16 L676-920; scheduler L312 | ✅ 黑盒不动 | 低 |
| T32 | **EOM despacito ramp=True（渐进调频）** | configInstru L688-695 | ✅ A 稿 registry ramp 特例（手动路径）；扫描路径靠黑盒 🟡 | 见 §2-R4 |
| T33 | 电极更新标志机制（Vx/Vy/Vz→全量重算 8×3 向量；单 offset→局部更新） | L720-774, L876-920 | ❌ 未提（引擎内部） | 低（黑盒内），但电极页设计须知语义 |
| T34 | 仪器参数作为 SL 扫描对象（oneSLIteration 按名匹配更新 paramInstru[j][1]） | L114-146 | 🟡 "45 类型顺序一字不改"（融合稿） | 中：if-elif 分发链不可重构 |

### 1.4 Loops 页（SuperLoop 扫描引擎的配置面）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T35 | paramSL 9 字段结构 + Add/Remove/Switch/Erase | WindowAddLoops L212-234, L244-259, L268-306, L405-406 | 🟡 "Loops 原样保留" | 中：Switch 换序改变嵌套优先级，易被简化掉 |
| T36 | **ComboParameter 45 类扫描类型（顺序一字不改，电极组连续）** | L468-515 | ✅ 融合稿红线（§6.2-9） | 低（已点名） |
| T37 | 四种 scale：linear/log/at will/**at will better（exec Python+Show 绘图预览）** | L616-776 | ❌ at will better 未提 | 中高：exec 有安全争议，砍掉则丢表达能力；至少保留+隔离执行 |
| T38 | step_n° 支持 "all" 与逗号列表；channel_n° 定位 DO/AO/DG | oneSLIteration L84-87 | 🟡 | 低 |
| T39 | **嵌套进位 scheduler._run_superloop（compteurSL 进位/复位/完成信号）** | scheduler L166-267 | ✅ 已重构并有等价性门禁 | 低 |
| T40 | **Dummy Lock 信息栏（右侧 280px，dummy_lock.txt）** | L35-36, L163-209 | ✅ 融合稿 §6.2-10（t10 发现后已补） | 低（已补） |
| T41 | SL 进度条 SLPanel 动态重建 + eraseSLPanel | ControlExp L1519-1545, L1547-1557 | ✅ 复用 CountIterations_Cheng | 低 |
| T42 | **SLUsed 标志决定 scheduler 分支** | ControlExp L1533 | 🟡 | 低 |
| T43 | **Lock-from-Dummy 后台服务（AWG×7/VSG/Schlag 的 LockThread 轮询 dummy.txt → 参数更新 → 波形重发）** | newAWG_control_* LockThread；Digital_pulese L76-100, L659-684 | ❌ **两稿+融合稿均未提（详见 §2-R3）** | **极高：SuperLoop 扫描波形的物理通路** |

### 1.5 Schlag Box 页（PulseStreamer ns 序列）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T44 | Digital 8ch + Analog 2ch 序列编辑（1GHz 名义采样） | WindowSchlag L77-117 | ✅ A 时序页 PulseStreamer 面板 / B 独立窗口 | 低 |
| T45 | **边沿链式引用（每边沿 ref=T0/其它通道边沿，递归累加解析）** | Digital_pulese L515-570 | ❌ 未点名 | **高：序列编辑器退化成独立时间轴即丢能力** |
| T46 | Nb_Pulses 限制(<5)、Offset、Invert 开关 | L201-239, L699-706 | ❌ 未点名 | 中 |
| T47 | stream(seq, n_runs, final) 上传 + startNow 启动；is_ready 置位 | L440-513 | 🟡 | 低 |
| T48 | **HARDWARE_RISING + AUTO rearm 触发模式（Detektor 硬件同步启动）** | WindowSchlag L61-71 | ❌ 两稿未提（详见 §2-R5） | **极高：改 startNow 化即破坏双机同步** |
| T49 | Analog 稳态模式 n_runs=-1 无限循环 | Analog_pulese L688 | ❌ 未点名 | 中：预览组件需支持稳态语义 |
| T50 | **Lock from Dummy（Schlag 版外部锁频，实时重发序列）** | L659-684 | ❌ 同 T43 | 极高（并入 R3） |
| T51 | is_ready×3 参与 are_alldevices_ready 12 项门禁 | ControlExp L1437-1456 | 🟡 总览状态灯数据源 | 中：门禁语义迁移未设计（M8） |

### 1.6 Calibrations 页（校准状态机，双机协议）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T52 | 标定文件夹管理 + savetab/loadtab（calibrations_list.txt 归档） | WindowCalib L65-114, L318-369 | ✅ 两稿管理面保留 | 低 |
| T53 | 校准状态机 calibrationStart/loadCalibration/calibrationEnd/stopCalibration（恢复主序列+SL 起点） | L137-315 | ❌ 两稿均未设计执行面 | 高：见 §2-R7/M7 决策 |
| T54 | TalkToCondeTrol 协议（Det 发 4/2/3 → Con 加载/下一个/停止；Con 回写 1/2）+ **CalibrationThread 轮询被注释（L836-837）+ executor 只认 value==1 的协议值冲突** | ControlExp L390-438, L836-837, L1459-1482; executor L184-202 | ❌ | 高：现状半荒废，新版必须二选一（复活或降级） |
| T55 | 校准参数暂存/恢复（current_params_calibration 目录） | L137-152 | ❌ | 中（随 T53） |

### 1.7 AWG/VSG 页（运行前波形供给 + 运行中闭环）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T56 | 稳态 Sine 模式（Steady State 按钮 SCPI 链） | OneAWG B-F1 | ✅ 仪器页行内编辑（频率/幅度） | 低 |
| T57 | **动态波形模块导入（import_module → parameter_list 动态生成控件行）** | B-F2/B-F3 | ❌ spec-driven 静态表单替代即丢失 | **高：用户自定义波形模块是工作流核心** |
| T58 | 波形计算→编码→上传→回读验证（change_waveform 四连） | B-F4/B-F13 | 🟡 独立窗口保留即保留入口 | 中 |
| T59 | 参数手动/自动批量保存加载（waveform_*.txt，实验目录归档） | B-F5~F7; ControlExp L1596-1713 | 🟡 A session 快照概念 | 中：格式与目录约定需兼容 |
| T60 | **Amplitude Feedback 闭环（Addressing AWG：Pixel_perfect 系数 → executor 迭代末 FeedbackLoop → updateAmplitudeAWG）** | B-F8; ThreadRun L1087-1089; feedback.py L42-67 | ❌ 两稿未标（t28 列高危） | **高：实时光强闭环是实验能力** |
| T61 | is_ready 旗标体系（任一 AWG 未就绪阻塞全局 ready） | B-F12; checkIsReady L1444-1456 | 🟡 | 中（随 M8） |
| T62 | collectDeviceStatus/restoreDeviceStatus（perform_lock 状态快照/恢复） | ControlExp L1836-2014 | ❌ | 中：实验前后设备状态一致性 |
| T63 | VSG IQ 波形上传（.wv SMU-WV 格式 + VISA/raw-TCP 双路径） | VH1/VH2 | 🟡 A IQDisplay 只管显示；上传路径黑盒 | 低-中 |
| T64 | VSG 三型号兼容（Sinolink 活跃 / KSWVSG02、SMM100A legacy） | VH3 | ✅ registry 已收敛单版本 | 低 |

### 1.8 双机协同与采集反馈（Controller ↔ Detector）

| # | 功能点 | 文件:行号 | 覆盖 | 缺失风险 |
|---|---|---|---|---|
| T65 | **executor 迭代末写 'r'（synchro_arduino → 10ms TTL → Det Arduino pin6）** | executor L136-142 | ❌ 未提（黑盒内，但属时序主干） | 中：GUI 运行控制不得改变其时机 |
| T66 | **Detector 等 'r'（doSynchronization，带 between_loop_addTime 超时）→ 回发 'e' → pin12 → NI PFI 触发 DAQ 播放** | PyCam L4023-4047 | ❌ 未提 | **高：DAQ 实际播放由 Detector 'e' 最终触发——运行控制设计必须知道** |
| T67 | 相机触发 AND 门（NI 触发线 interrupt0 + iXon ARM interrupt1 → pin13） | det4 §4.1 | ❌（硬件层，记录为不变量） | 低（不动即安全） |
| T68 | DoExperiment.dat 握手（Con 写 1 启动 / Det 写 2；AnaconThread 0.5s 轮询） | ControlExp L3002-3005; PyCam L68-98, L1694-1702 | ❌ | 中 |
| T69 | **Detector 侧暂停 pauseExperimentChkbx（frameAcquired 内死等循环；Controller 完全不知情继续发 'r'，多余 'r' 被 flushInput 清掉）** | PyCam L1119, L4177-4179 | ❌（详见 §2-R6） | **高：新版 Controller 暂停键的双机语义** |
| T70 | InfoCounter1.dat SL 结构同步（Con 写 SL 参数表 → Det 读镜像计数） | ControlExp L2807-2861; PyCam L1908-1909 | ❌ | 中：SL 结构变更须保持文件格式 |
| T71 | anacondata/data.dat 荧光数据 → AnaconFOM → RedCRAB（自适应优化闭环，算完删除） | ROIfinder L2555-2584; ControlExp L3080-3134 | ❌ | 中 |
| T72 | Done.dat / UpdatePulse.dat（Con 内部 anacon 链 / 消费者未明） | ControlExp L250-283, L3136-3139 | ❌ | 低-中（UpdatePulse 待查） |
| T73 | Pixel_perfect TCP 通道（10.117.48.32:10085 → coeff_feedback_amplitude_*，端口 10080 收） | det6 §1.2 | ❌ | 中（随 T60） |
| T74 | **expParams copytree 契约（Det saveExpSeq 整体复制 `\\CONTROLLER\Control_exp\expParams`；Con 侧写入点=Write 流程，路径默认 D:/Control_exp/expParams，env EXP_PARAMS_DIR 可覆写）** | PyCam L3077-3086; ControlExp L2802, L2947-2958 | ❌（详见 §2-R7） | **高：新版改存档路径即静默破坏 Det 归档** |

---

## 2. 七个高危缺失复核（逐一对照三稿）

### R1. DAO Invert 复选框 —— 🟡 隐式覆盖，须显式化
- 事实：`invertDOChart[0][i]` 由每通道复选框写入；实际输出经 `writeDigitalData` 取 `(state+invert)%2`（build_expected L117-121 已 1:1 复刻）。**表格显示逻辑值，硬件输出可能是反相**。
- 三稿状态：A 稿"旧 DAO DO/AO 表编辑器**原样保留**（P3-4 红线）"字面上涵盖 invert，但全文未出现 "invert"；B 稿"Layer1 不动表"同理；融合稿未点名。
- 判定：**依赖承诺、无人看守**。凡"原样保留"类条款都必须有验收勾选兜底（研读文档 Part C2 已备好清单）。
- 处置 → **M1**：把 invert 连同空格批量（T7/T13）、时长行位置（T8）一起写进时序页验收门禁，逐项打勾。

### R2. DelayGen 双沿 + 参考链 —— ❌ 未覆盖（三稿中最弱一环）
- 事实：paramDG 8 行 × 6 列，每行含两组 (Ref, Delay)＝**16 路输出**；get_delay_table 沿参考链累加到 T0；add_offset 全局减除；**每个 SuperLoop step 都重新下发**（scheduler L247-251）。
- 三稿状态：A 稿延时页仅"8 通道×6 字段表 + 脉冲预览图（可迁 pyqtgraph）"，预览还是"可选"；B 稿只加黄绿；融合稿修正清单未触及延时页。
- 判定：**功能语义层面缺失**。"6 字段"若被实现者读成"单沿 8 路"，功能直接减半；参考链与 add_offset 是纯行为语义，没有任何 UI 骨架承诺能保护它们。
- 处置 → **M2**：延时页规格必须显式写明：双沿 16 路、参考链累加（新增环检测作改进）、add_offset 复选框、每 SL 步重下发语义、脉冲预览升必做（ns 级第二视图）。

### R3. Dummy Lock + SuperLoop 联动 —— ❌ 半覆盖（信息栏已补，后台服务仍缺）
- 事实分两层：
  1. **Loops 页 Dummy Lock 信息栏**（dummy_lock.txt 显示）——t10 发现两稿遗漏，融合稿 §6.2-10 已补 ✅。
  2. **Lock-from-Dummy 后台线程族**（AWG×7 / VSG / Schlag Digital 各自的 LockThread：0.1s 轮询 params/Dummy/dummy.txt → 更新参数 → 重算重传波形，同时 is_ready=False）——这是"SL 扫描期间波形类参数跟着变"的物理通路（dummy.txt ← SuperLoop/外部程序 ← LockThread ← 波形重算）。**两稿与融合稿均未提及**。
- 判定：第 2 层是真正的功能缺失。它不是 GUI 控件而是后台服务，恰恰容易被"新版只做界面"的思路整体遗忘。
- 处置 → **M3**：把 LockThread 族标记为"**不可删除的后台服务**"，在新版架构图里给它一个明确位置（可桥接化/可观测化：总览卡片显示 lock_active 状态——正好复用 T62 的 collectDeviceStatus 数据）；sim 模式提供 stub 以便端到端演练。

### R4. Despacito ramp —— ✅ 手动路径已覆盖，🟡 扫描路径靠黑盒
- 事实：两条路径都有 ramp——①手动/OK 路径：configInstru L688-695 对 Blue/Red Frequency 用 ramp=True；②扫描路径：oneSLIteration L114 更新 paramInstru 后同样走 configInstru。
- 三稿状态：A 稿 §3.3 为 registry 状态机设计了 ramp 特例（黄+提交中，防连点，ramp 完成才绿）——手动路径语义完整 ✅。扫描路径在引擎内部，按黑盒纪律不被 GUI 触碰，但没有任何一条"不许碰"的红线点名 oneSLIteration→configInstru 链路。
- 处置 → **M4**：在实施纪律里加一条黑盒断言：GUI 改造不得进入 oneSLIteration/configInstru 函数体；现有等价性门禁（G1b）已覆盖行为回归，补充说明即可。

### R5. Schlag HARDWARE_RISING —— ❌ 未覆盖（同步安全级）
- 事实：Schlag 窗口初始化即 `setTrigger(start=HARDWARE_RISING, rearm=AUTO)`——PulseStreamer 序列由 **Detektor 侧硬件上升沿**启动，不是 GUI 点火；`startNow()` 只用于手动测试。三个面板 is_ready 参与全局启动门禁。
- 三稿状态：两稿均未提；融合稿 C5 裁决了页面合并，但未涉及触发模式。若新版时序页的运行控制条把"开始"实现成对 PulseStreamer 的 startNow()，将直接破坏双机同步——这是**实验级事故**。
- 处置 → **M5**：时序页运行控制条的作用域明确限定为 **NI DAQ 链路**（Start/Stop = performMeasurement）；PulseStreamer 面板保留触发模式只读显示（HARDWARE_RISING/AUTO）+ 手动测试按钮单独标注"测试用（startNow）"。写入 P3 阶段验收项。

### R6. Detector 暂停协同 —— ❌ 未覆盖（新版引入暂停键后变成现实风险）
- 事实：暂停完全在 Detector 端（pauseExperimentChkbx → frameAcquired 死等循环）；Controller 无 pause 代码。关键交互细节：Controller 暂停期间仍按旧节奏发 'r'，多余的 'r' 被 Detector `flushInput()` 清掉（PyCam L4039）——现状是"安全的各干各的"。**但 Detector 等 'r' 有超时**（between_loop_addTime，L4023-4040）：超时后不再等待、直接发 'e' 触发 NI。若新版在 Controller 侧加了软暂停且暂停时长 > 该超时，Detector 会对着未 armed 的 NI 卡发触发脉冲——行为未定义。
- 三稿状态：A 稿提出软暂停（scheduler/executor 检查点）、融合稿把它列为 Q3 待拍板——但**三稿都没有讨论暂停与 Detector 等待超时的交互**。
- 处置 → **M6a**：Q3 若拍板"做暂停"，必须同步设计双机语义，二选一：(a) TCP 协议扩展一条 pause/resume 消息（协议目前没有，det3 已核实）；(b) 文档化约束"Controller 暂停不得超过 Det 等待超时，或暂停时先停 triggerExperimentChkbx 等价物"。推荐 (a)，顺带让总览页能显示 Detector 暂停状态（summary §八-4 本就建议接入）。

### R7. expParams copytree 兼容 —— ❌ 未覆盖（静默失效型）
- 事实链：Controller Write 流程内 `saveExpSequence` 把实验参数写到 `EXP_PARAMS_DIR`（env 可覆写，默认 `D:/Control_exp/expParams`，另有仓库内 fallback `params/expParams`，ControlExp L2947-2958）；Detector 每次 saveExpSeq 执行 `shutil.copytree(r'\\CONTROLLER\Control_exp\expParams', <实验目录>)` 做整体快照（PyCam L3077-3086）以保实验可复现。
- 三稿状态：无一提及。风险场景：新版若改存档布局/路径/文件名（例如把参数快照收进 registry collect() 的 JSON），UNC 路径下的目录名或内容格式变了，Detector 的 copytree 要么抛错要么复制到空目录——**错误发生在另一台机器上，Controller 侧毫无感知**。
- 处置 → **M6b（与 M6a 合并为"跨机契约冻结清单"）**：冻结项至少包括：① `\\CONTROLLER\Control_exp\expParams` 目录的存在性、内容格式（txt 参数文件族）与 Write 时刷新时机；② InfoExchange 文件集及语义（DoExperiment.dat 1/2、Done.dat、TalkToCondeTrol.dat 1/2/3/4、InfoCounter1.dat SL 表格式、anacondata/data.dat 列格式）；③ dummy.txt 与 dirnameforDummyLock 读取机制；④ TCP 端口（10013/10025、10080/10085）与 4080+"sliced" 切片协议。新版任何存档/日志改造以"新增不改名"为原则。

---

## 3. 时序数据流完整性检查（UI → 数组 → 硬件 → 反馈）

### 3.1 主数据流全景（旧版事实）

```
【环节① UI 编辑（编辑即写内存，无 dirty 跟踪）】
  DAO 面板(点击/拖动/空格/双击) ──► timeInstructionDO[25][nbSteps] / timeInstructionAO[8][nbSteps]
                                    invertDOChart / label*Chart / nbSteps        (T1-T13)
  DelayGen(textChanged 即写; 回车/Edit 重算) ──► paramDG[8][6]                    (T21-T26)
  Instruments(缓冲+OK) ──► paramInstru[][] ──OK信号──► ExpControl.paramInstru     (T29-T30)
  Loops(paramSL 9字段 → OK → create_list_params_SL) ──► list_params_SL            (T35-T38)
  Schlag(三面板 → compute_table_from_gui 链式解析) ──► Sequence                     (T44-T46)
  AWG/VSG(import 波形模块 → args → change_waveform 上传设备)                        (T56-T58)

【环节② 显式下发（按钮/运行线程）】
  Write → writeSequence: info_exchange+saveExpSequence(T74契约!) → complete_last_column
         → get_task_changes(增量,T19) → configure_digital/analog_value(invert/斜坡/padding)
  DG Edit → get_delay_table(参考链+offset) → paramDG 挂载                          (T24)
  运行 → scheduler 每 SL 步: oneSLIteration(改数组) → configDelayGenerator(重下发,T27)
                               → _config_instru(configInstru: despacito/electrodes,T31-T33)
  Schlag → stream()+startNow()(仅手动; 正式运行动态等 Detektor 硬件触发,T48)

【环节③ 硬件执行（触发权在 Detector！）】
  Start → executor.execute_once: StartTask×3(NI armed, 等 PFI6/7/0)
        → synchroArduino.write('r')                                               (T65)
  → Det Arduino pin6 → Det PC 收 'r' → ser.write('e') → pin12 → NI PFI 触发       (T66)
  → DAQ 播放 burst(µs) + 相机触发线 → Arduino AND 门 → iXon 拍照                   (T67)
  ※ PulseStreamer 同期由同一触发链 HARDWARE_RISING 启动                            (T48)

【环节④ 采集反馈（闭环回到参数）】
  帧 → ROI 分析 → appendResultToDataFile → anacondata/data.dat → Con AnaconFOM → RedCRAB   (T71)
      → InfoCounter1.dat(SL 计数镜像,T70) / Done.dat(T72)
  PhotoDiode → Pixel_perfect(10085) → coeff → executor 迭代末 FeedbackLoop → AWG 幅度更新   (T60,T73)
  is_ready 位族 → are_alldevices_ready 12 项 → isreadylabel                        (T47,T51,T61)
```

### 3.2 环节级断点表（新版方案在哪里可能断流）

| 断点 | 描述 | 影响 | 对策归属 |
|---|---|---|---|
| D1 | 黄绿"提交"语义 ≠ 旧版"下发"语义：registry 绿=已写内存/bridge.set 单参；DAO/DG 的"生效"= Write/Edit/运行下发。若时序页套用两阶段提交而用户以为绿=硬件已生效，即语义失真 | 误导操作 | 融合稿已提示（dao_delaygen C1）；**落地动作**：时序页不用行内黄绿，保留"Write 后整表确认"模型，仅面板头灯用连接状态 |
| D2 | T3/T4 列插入删除 + T19 增量重配：QTableWidget 重实现时最易丢 | 功能缺失+性能回归 | M1/M2 验收清单 |
| D3 | T17 AO 斜坡：预览组件若只画阶跃 TTL，AO 通道即错 | 读图错误 | M1（预览规格加"AO 折线/斜坡模式"） |
| D4 | T43 LockThread 服务：新版架构图无此组件位置 | 扫描波形不动 | M3 |
| D5 | T48 HARDWARE_RISING：运行控制条越界接管 PulseStreamer | 双机失步 | M5 |
| D6 | T66 触发权：方案文本通篇假设"Start 即播放"，实际播放 gated by Det 'e'；总览/进度条的"运行中"语义须与此对齐 | 状态显示失真 | M6 契约文档化 |
| D7 | T74 expParams/InfoExchange 路径契约 | Det 侧静默失效 | M6b 冻结清单 |
| D8 | T37 at-will-better exec：新版若以安全为由移除 | 用户表达力缺失 | 决策点：保留+受限执行（推荐）或提供迁移说明 |

---

## 4. 双机协同完整性检查（触发/暂停/反馈/校准/结束）

| 协同功能 | 现状机制（证据） | 新版方案覆盖 | 结论 |
|---|---|---|---|
| **触发** | Con executor 写 'r'（L136-142）→ TTL → Det 等 'r'（可超时）→ Det 发 'e' 最终触发 NI；相机拍照由 NI 触发线 AND 门决定 | ❌ 全无（方案假设单机时序） | **M6**：把 'r'/'e' 触发权与时序图一并写进方案"运行时不变量"；DAQ 播放起点 = 'e' 不是 Start |
| **暂停** | Detector 端 checkbox 死等循环；Controller 不知情；无 pause 协议消息 | 🟡 Q3 提出 Controller 软暂停但无双机语义 | **M6a**：扩展 TCP pause 消息或约束超时；否则新暂停键有制造未定义触发的风险（R6） |
| **反馈（荧光）** | anacondata/data.dat → FOM → RedCRAB；DoExperiment.dat 1/2 握手 | ❌ | M6b 冻结数据格式；总览可选显示 anacon 状态 |
| **反馈（幅度）** | Pixel_perfect → coeff → executor 迭代末应用（下一迭代生效） | ❌（t28 高危） | **M9**：反馈状态面板（coeff/bool/时间戳+手动触发+消息留痕） |
| **校准** | TCP 1/2/3/4 主通道 + 文件双轨；CalibrationThread 被注释；executor 只认 1（值冲突） | ❌（两稿未设计） | **M7**：复活或降级二选一，交用户拍板 |
| **结束** | Done.dat / Det 写 DoExperiment=2（无对称消费者，历史遗留） | ❌ | 并入 M6b 契约清单（不改名原则） |
| **结构同步** | InfoCounter1.dat SL 表 | ❌ | M6b：SL 结构/命名改造须保持该文件格式兼容 |
| **存档** | expParams copytree + schlagBox.txt + calibrations_list.txt + waveform_*.txt | 🟡 部分（session 快照概念） | M6b + M10 格式兼容声明 |

---

## 5. 审计结论

### 5.1 分域覆盖度评分

| 时序子域 | 权重 | 覆盖度 | 评分依据 |
|---|---|---|---|
| DAO 表编辑器（µs 序列） | 20% | 75% | 骨架承诺强（P3-4 红线），但 invert/空格/时长行/斜坡四个点未点名（T7/T8/T10/T17） |
| Delay Generator（ns 双沿） | 10% | 50% | 页面保留但双沿/参考链/add_offset/每步重下发零展开，预览还是"可选"（T21-T27） |
| Loops/SuperLoop | 15% | 80% | 顺序红线已立、Dummy 栏已补、scheduler 有等价门禁；扣 at-will-better/Switch/LockThread（T35-T43） |
| Instruments 运行消费链 | 10% | 85% | 黑盒不动+despacito 手动路径已覆盖；动态添加器有 Q4 方案（T29-T34） |
| Schlag/PulseStreamer | 10% | 55% | 面板保留，但 HARDWARE_RISING/边沿链/锁频/稳态模式未点名（T44-T50） |
| AWG/VSG 运行时 | 15% | 55% | 独立窗口保住入口；动态波形模块导入/Lock/amplitude feedback/状态快照缺失（T56-T63） |
| Calibrations 执行链 | 5% | 40% | 管理面保留；执行协议半荒废状态未被方案处理（T52-T55） |
| **双机协同（Detector）** | **15%** | **35%** | 触发权/暂停/两路反馈/校准/结束/结构同步/存档契约几乎整体缺席（T65-T74） |

### **总评：≈ 58/100**

加权解读：**"画得出来的时序"（编辑器、图表、页面组织）覆盖良好；"跑起来的时序"（触发权、双机握手、后台服务、跨机契约）系统性缺席**。这不奇怪——A/B 稿的任务书就是 GUI 设计，双机协同散落在 executor/线程/Detector 侧，容易被视为"黑盒不用管"。但审计表明其中有四处恰是新方案主动改动会踩到的（暂停键、运行控制条、存档路径、总览状态语义），必须从"不用管"升级为"不许碰 + 显式设计"。

### 5.2 必须补的清单（M1–M10，按优先级）

| # | 事项 | 级别 | 落点 |
|---|---|---|---|
| **M5** | Schlag HARDWARE_RISING 外部触发保留：运行控制条作用域限定 NI 链路；触发模式只读显示；startNow 仅标"测试" | **P0 安全** | 时序页规格 + P3 验收项 |
| **M6** | 双机契约包：a) 'r'/'e' 触发权写进运行时不变量；b) 暂停双机语义（TCP 扩展消息，推荐）；c) InfoExchange 文件集 + expParams UNC 路径冻结清单（"新增不改名"） | **P0 安全** | 方案新增"跨机契约"节；Q3 拍板前置条件 |
| **M2** | 延时页规格补全：双沿 16 路、参考链累加（加环检测）、add_offset、每 SL 步重下发、脉冲预览升必做 | **P0 功能** | 延时页规格节 |
| **M1** | DAO 细节四件套进验收勾选：invert 复选框、空格批量（DO 翻转/AO 赋值）、时长行表内位置、AO 斜坡预览 | **P1 功能** | 直接采用 t20 Part C2 清单为门禁基线 |
| **M3** | Lock-from-Dummy 服务族标记"不可删除"，纳入架构图与总览状态显示；sim 提供 stub | **P1 功能** | 架构节 + 总览卡片数据源 |
| **M7** | Calibrations 二选一决策交用户：完整复活（统一协议值 1/2/3/4、恢复轮询、executor 联动 UI）vs 显式降级为"管理器+存档"并告知用户 | **P1 决策** | 新增第 6 个用户问题（或并入 Q4 附问） |
| **M8** | is_ready 12 项门禁迁移：新版"实验可启动"判断的数据源映射表（Schlag×3 + 8×AWG + VSG 不丢项） | P1 | 总览/启动门禁设计 |
| **M9** | Amplitude Feedback 闭环保留为具名高级功能：反馈状态面板（coeff/bool/时间戳、手动触发、消息留痕） | P2 | 仪器页/设置区 |
| **M10** | 存档格式兼容声明：saveSequenceAuto 7 数组、paramDG（含 ref↔名称换算）、schlagBox.txt、calibrations_list.txt、waveform_*.txt 旧档可读 | P2 | 存档设计节 |
| **M4** | 黑盒断言补注：oneSLIteration/configInstru 函数体列为 GUI 改造禁区（despacito 扫描路径） | P2 | 实施纪律一句话 |

### 5.3 给队长/flash 汇总的三个提醒

1. **Q 清单可能要加一题**：M7（Calibrations 复活 vs 降级）是真正的用户决策——它取决于"PI 是否还在用 Detektor 校准流程"，团队无人能替答。可与 Q4 合并提问以维持 5+1 题。
2. **Q3（暂停键）增加前置条件**：拍板"做"之前先接受 M6a 的双机语义设计（推荐 TCP 扩展 pause 消息），否则不建议开工。
3. **本审计与新方案的关系**：M1-M10 全部是"方案文本增补 + 验收清单"，不动 A 稿骨架、不加 B 稿新层——融合稿框架无需返工，属于把运行时视角补写进去。

---

## 附：审计依据索引

| 来源 | 用途 |
|---|---|
| legacy_page_dao_delaygen.md（t20）Part A/B/C | T1-T28、R1/R2、数据流环节①② |
| legacy_page_instruments_loops.md（t19）§A/§B | T29-T43、R3/R4 |
| legacy_page_schlag_calib.md（t22）§1-§5 | T44-T55、R5、M7 |
| legacy_page_awg_vsg.md（t21）全篇 | T56-T64、R3、M9 |
| detector_comm_protocol.md（det3）§1-§6 | T65-T74、R6/R7、§4 双机表 |
| detector_main_program.md（det2）§3-§5 | 触发链/暂停粒度/saveExpSeq copytree |
| detector_camera_timing.md（det4）§3-§4 | Arduino 固件引脚级触发链 |
| detector_feedback_roi.md（t28）§3/§5 | 幅度反馈闭环与 GUI 含义 |
| detector_summary.md（队长汇总）§八 | 双机硬含义六条 |
| gui_proposal_A.md / gui_proposal_B.md / gui_proposal_final_review.md | 被审对象（含融合稿 §6.2 修正清单、§9 Q1-Q5） |
| 代码抽查（本次审计） | `main/ControlExp_v20.py` L2802/L2947-2958（EXP_PARAMS_DIR 契约）、executor 'r' 写入点（det3 引证 L136-142） |

*本文档为只读审计，未修改任何源代码。*
