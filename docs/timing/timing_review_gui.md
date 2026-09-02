# 时序功能梳理 · GUI 功能需求视角

> **任务**：t33（timing_review_gui）｜作者：aly-flash2  
> **目标**：从新版 GUI 功能需求角度，完整梳理 PI 操作"时序系统"所需的功能——编辑、显示、控制、双机协同、sim 模式、优先级。  
> **只读调研，不改代码。**  
> **版本日期**：2025-07-14

---

## 0. 一页结论

新版 GUI 的时序功能可概括为 **"一表一图一栏三显示"**：

```
┌─────────────────────────────────────────────────────┐
│  [Write] [Start] [Stop] [Pause]                   │ ← TimingControlBar（运行控制条）
│  SL Step 3/17   ━━━━━━━━━━━━━━━░░░░   Iter 5/20    │
│  TriggerCount: 847  | r-e OK  x 847 | Last握手: 0.48s  │
├─────────────────────────────────────────────────────┤
│ Tab "时序"：                                    │
│ ── 上部：旧版 DAO DO/AO 表编辑器（P3 红线原样保留）── │
│ ── 中部：PulseStreamer ns 序列面板（Schlag Box 合并）── │
│ ── 下部：TTL 24ch + AO 8ch 实时阶梯图（pyqtgraph）── │
│        ┃  ┃ ┃ ┃ ┃ step边界红虚线标注                  │
│ ── 右部：Detector 状态子区 ─────────────────────── │
│    🟢 Det connected | Cam: 20ms exp | Frames: 3   │
│    refilled traps: 7/8 | pause: OFF               │
└─────────────────────────────────────────────────────┘
```

---

## 1. 时序编辑功能需求

### 1.1 DAO 序列编辑器（µs 级 DO/AO 时序）

| 功能点 | 详细说明 | 交互方式 | 校验规则 | 预览联动 |
|--------|---------|---------|---------|---------|
| **F1: 时长行编辑** | `duration[]`（µs），每个 step 的持续时间 | Excel 风格双击编辑 | ≥1（对应 NI sample rate = 1/time_resolution µs），≤50 万点总量 | 改时长 → timeline 图 X 轴自动缩放 |
| **F2: DO 状态块染色** | 24 通道 × N step，每格一个 color block（六色：红/蓝/绿/黄/品红/青代表不同物理信号组） | 点击格子→弹出颜色选择器→选中色填充；Shift+点击延续上一色 | 无硬约束（全空格合法 = 全部低电平） | 改 DO 值 → TTL 图实时重绘（stepMode=True） |
| **F3: AO 电压编辑** | 8 通道 × N step，数值输入 | 双击输入 float（V），回车提交 | 量程范围（如 ±10V，由 AI 配置决定） | 改 AO 值 → AO 折线实时更新 |
| **F4: invert 列** | 全局反相开关 | checkbox 列 | — | 勾选后 TTL 图中所有高→低反转显示 |
| **F5: Write 操作** | duration + DO/AO → timeline 组装 → 写入 NI 参数 | 点击 "Write" 按钮（顶部操作区） | 总量 ≤50 万 sample；duration sum 必须对齐首末 | 写成功后 timeline 图刷新为新数据 |
| **F6: get_tas() 首末对齐** | `complete_last_column()`：第一个 duration 被截断以对齐 DAQ 起始点，最后一个被补齐以保证总点数正确 | 自动（非用户可见） | 自动验证 | 图上的 step 数可能与表格不一致（需加脚注说明） |

**历史来源**：`gui/dao/DOPanel_1.py` L109（24×21+8×21 表格）、`main/ControlExp_v20.py` L2691-2693（get_tas 调用）。  
**GUI 建议**：**P3 红线要求原样保留**（DO 表是用户最深的肌肉记忆，不得替换为其他交互范式）。新版只需在下方追加 TTL 实时图。

---

### 1.2 Delay Generator 双沿参考链编辑

| 功能点 | 详细说明 | 交互方式 | 校验规则 | 预览联动 |
|--------|---------|---------|---------|---------|
| **D-F1: DG535 触发源** | 内部/外部触发选择 | ComboBox | 仅 SRS DG535 可用端口 | — |
| **D-F2: 通道延迟设置** | D0-D7 各通道对 Ref 的延迟（ns 粒度） | 8×2 表单（通道名 / 延迟值 / 单位 ps） | 延迟 ≥0，≤ DG535 最大量程 | 延迟变化 → 脉冲预览图上对应通道水平偏移 |
| **D-F3: 脉冲预览图** | matplotlib 绘制 DO 波形，显示沿的位置 | 现有窗口已实现 | — | 参数改 → 手动按 "Preview" 刷新 |

**GUI 建议**：当前已有 matplotlib 预览（Layer 1 无需改造）；二期可升级为 pyqtgraph 实时预览。

---

### 1.3 SuperLoop 参数编辑

| 功能点 | 详细说明 | 交互方式 | 校验规则 | 预览联动 |
|--------|---------|---------|---------|---------|
| **S-F1: Add Loop** | 选择 45 种 instrument param 类型之一（来自 ComboInstru 下拉） | 下拉选择 + 添加按钮 | 该仪器类型必须存在 | — |
| **S-F2: Scale 配置** | each/better/at will better（三种扫描策略） | ComboBox + 参数定义框 | 根据策略类型限制有效字段 | — |
| **S-F3: oneSLIteration 嵌套进位** | SuperLoop 层级结构可视化 | 树状视图 | — | 当前步高亮显示 |
| **S-F4: Switch/Remove/Erase** | 管理循环条目 | 按钮操作 | — | — |
| **S-F5: ⚠️ Dummy Lock 信息栏** | 右侧 280px 面板显示 `dirnameforDummyLock` 文件内容 + 刷新按钮 | 自动读取 + 手动刷新 | — | 值变时自动重绘文本 |

**⚠️ 高危遗漏**：两稿 A/B 均未提及 Dummy Lock 信息栏（t10/t14 群评证实为全团队盲区）。这是旧版 Loops 页的重要参考——**必须在新版补入**。

---

### 1.4 Schlag PulseStreamer ns 序列编辑

| 功能点 | 详细说明 | 交互方式 | 校验规则 | 预览联动 |
|--------|---------|---------|---------|---------|
| **Sh-F1: Digital 通道编辑** | 8 ch digital pulse（1ns 精度） | 独立 waveform 编辑器 | 长度一致（8ch 对齐） | 编辑中实时预览阶梯波 |
| **Sh-F2: Analog 通道编辑** | 2 ch analog pulse（1ns 精度） | 独立 waveform 编辑器 | 长度与 digital 一致 | 编辑中实时预览 |
| **Sh-F3: 链式边沿引用解析** | 脉冲间引用前一个的边沿作为起点（Digital_pulese L515-570） | UI 提供"上一起效"checkbox | 引用链不可循环 | 解析后的实际时间轴实时计算 |
| **Sh-F4: setDigital/setAnalog → stream()** | 上传到 PulseStreamer 硬件 | 上传按钮 | — | 上传成功 → 灯变绿 |
| **Sh-F5: startNow()/stopAll()** | 硬件立即执行/停止 | 控制按钮 | — | 执行中 → 进度指示 |

**历史来源**：`devices/pulse/pulse_streamer_jrpc.py`、`experiment/ThreadRunExperiment16_L…` configInstru 消费点。  
**GUI 建议**：A 稿主张合并到"时序"tab（C5 裁决：同页上下分区、各自配图、共享控制条）。保留独立窗口的退出路径（P3-5）。

---

## 2. 时序显示功能需求

### 2.1 当前状态显示

| 显示项 | 数据来源 | 更新频率 | GUI 落位 |
|--------|---------|---------|---------|
| **iteration 进度** | `executor.emit_iter_done(iter)` → `IterationsControl.progressBarIterations` | 每次 iteration 结束 | TimingControlBar 进度条（复用） |
| **SuperLoop step 进度** | `scheduler._run_superloop()` → `emit_update_SL(step_idx)` | 每次 SL step 完成 | TimingControlBar step 编号 + 百分比 |
| **'r' 触发计数** | executor L138-142 'r' 发送 | 每次 iteration | TimingControlBar 新增计数器 |
| **握手超时指示** | between_loop_addTime 超时（PyCam3 L715，默认 0.5s） | 每次迭代 | 红色闪烁图标（若 last_r_e_latency > threshold） |
| **DAQ burst 播放指示** | IsTaskDone×3 poll（executor L128/L148-L158） | ms 级轮询 | 小绿灯"DAQ running…" |

### 2.2 波形预览

| 显示项 | 数据源 | 引擎 | 场景 |
|--------|--------|------|------|
| **TTL 阶梯图（24ch）** | DAO 表编辑器本地数组 | pyqtgraph stepMode=True + connect='finite' | 编辑中即时预览（P2-5） |
| **AO 折线图（8ch）** | DAO 表编辑器本地数组 | pyqtgraph PlotWidget（双 Y 轴或 stacked） | 同上 |
| **step 边界标注** | cumsum(sample_per_step_table_do) | pg.InfiniteLine(pos=boundary, pen=红虚线, angle=90) | 叠加在 TTL 图上 |
| **PulseStreamer ns 序列图** | Schlag panel 本地编辑数组 | pyqtgraph（1ns 精度，zoomable） | 编辑中即时预览 |
| **相机曝光窗口** | exposure_sequence（默认 20ms） | TimelinePlot 灰色半透明 band | 标记在 TTL 图上（det4 §8.3 建议） |
| **AWG/VSG 波形预览** | 本地编辑数组（第一数据源） | pyqtgraph | VSG IQ 预览（P2-5）；AWG 稳态 sine + Arb 波形 |
| **sim matched 日志** | bridge.command_log(device=X)[-10:] | QPlainTextEdit / 彩色行高亮 | sim 模式命令留痕（P2-3） |

### 2.3 历史回放

| 功能 | 数据来源 | 可行性 |
|------|---------|--------|
| **TimelineRecorder CSV 回放** | sim 下 `.wv.csv`；HW 下 TimelineRecorder 对象 | ✅ sim 下支持（直接订阅内存对象）；HW 下流式解析 generator（tools/timeline_analyzer.py） |
| **Detector 四类帧** | initial/assembled/recapture/reference npy 文件 | ❌ 需新建 bridge adapter（目前 Controller 无法访问 Detector 侧数据） |
| **FOM/FOM history** | anacondata/fom.txt | 🟡 Controller 已有读取逻辑（L3080-3126），可简单展示折线图 |

---

## 3. 时序控制功能需求

### 3.1 控制按钮语义与粒度

| 按钮 | 控制器行为 | Detector 响应 | 双机一致性 |
|------|-----------|-------------|-----------|
| **Write** | 序列化 DAO+Schlag 参数 → `writeSequence()` 写入 InfoExchange | 通知 Detector copy expParams（copytree） | 同步（Controller 端） |
| **Start** | `runExperiment()` → scheduler `_run_superloop` → executor 发 'r' 启动 | Detector 收到 'r' → 发 'e' → 开始相机采集 | 异步握手（'r'→'e' 链路） |
| **Stop** | `stopExperiment()` → `performMeasurement=False` → executor 协作式退出（丢当前 iter） | Controller 停发 'r' → Detector doExperiment 等超时后仍发 'e'（空转一轮） | ⚠️ Detector 不知情 stop |
| **Pause**（新） | `pause_requested` 标志插 executor L163-166 后 | **需扩展 TCP 消息**（建议 #5=pause）→ Detector pauseExperimentChkbx 自动勾选 | 理想状态：周期边界停，不丢数据 |
| **Resume**（新） | 清除 pause_requested 标志 | **需扩展 TCP 消息**（建议 #6=resume）→ Detector 解除 pause | 同上线 |
| **OKrestart** | "OK loops + Stop + Write + Start" 复合操作 | 等同 Start | 同 Start |

### 3.2 暂停设计关键点

**现状**：暂停完全不对称——Controller 只有 Stop（iteration 级），Detector 有 `pauseExperimentChkbx`（每帧实验后阻塞，PyCam3 L4177-4179）。

**新版暂停键设计建议**：
1. **落点** = 周期边界（一次双机周期之间）
2. **Controller 侧**：executor L163-166 之后检查 `pause_requested` flag
3. **Detector 侧**：需扩展 TCP 协议新增 "5\tpause" / "6\tresume" 消息（det3 §1.5 建议）
4. **UI 提示语**写死："按此键将在本周期结束后暂停（不丢数据）"
5. **单侧暂停后果**须在 UI 标明："仅 Controller 暂停 → Detector 可能空转一轮"

---

## 4. 双机协同状态显示

### 4.1 Detector 状态面板（新增组件）

基于 `study_runtime_dual_machine.md` §6.2 + `detector_summary.md` §八：

| 显示项 | 数据源 | 实现难度 | 优先级 |
|--------|--------|---------|--------|
| **Detector 连接灯** | `ExternalComDetektor.receiver_initialized/sender_initialized`（ControlExp L325-342） | ✅ 已有 | 🔴 必须有 |
| **校准进度 current/total** | messageFromDetektorSignal 解析（L1459-1482） | ✅ 已有 | 🔴 必须有 |
| **反馈系数 coeff/bool** | ExpControl 属性（L849-853）+ FeedbackLoop.check_and_apply | ✅ 已有（det6 §5.2） | 🟡 应该有 |
| **'r' 触发计数** | executor 内部变量（L138-142） | 🟡 需暴露 | 🟡 应该有 |
| **Detector 暂停状态** | **需扩展 TCP 消息** | ⚠️ 需 Detector 配合 | 🟢 可以有 |
| **相机帧计数** | **需扩展 TCP 查询**（det4 §8.2 方案 B/C） | ⚠️ 需 Detector 配合 | 🟢 可以有 |
| **Refiller 搬移计数** | PyCam3 L3576-3610 内的 refill 操作 | ⚠️ 需 Detector 配合 | 🟢 可以有 |
| **原子检测 loaded_traps** | PyCam3 L4192-4197 阈值判断 | ⚠️ 需 Detector 配合 | 🟢 可以有 |

### 4.2 数据来源分类

| 通道 | 数据 | 可靠性 | 实时性 |
|------|------|--------|--------|
| **TCP socket（10025/10013）** | 连接状态、校准消息(1/2/3/4)、反馈系数(10085) | 高（已有可靠 reconnection 机制） | 异步，40ms 切片延迟 |
| **InfoExchange 共享盘** | Done.dat、InfoCounter1.dat | 高（文件系统级） | 秒级（0.5s 轮询） |
| **串口 'r'/'e'** | 握手状态、超时 | 极高（硬件级） | <1ms |

---

## 5. sim 模式时序功能

### 5.1 Sim 跑真实循环的前置条件

**t15 发现的核心事实**：旧版 sim 模式下 Scheduler/Executor 流程不变，只是硬件通信层被 fake adapter 替换。新版 sim 时序功能需要：

| 功能 | sim 下的等效实现 | 工作量 |
|------|----------------|--------|
| **DAO Write → timeline 生成** | `PyDAQmx_fake.TimelineRecorder.record_entry()` 已在 sim 下工作 | ✅ 零改动 |
| **schlage/PulseStreamer stream()** | Fake adapter 捕获 WVDATA 到 .wv.csv | 🟡 确认 sim 下文件产出位置 |
| **Trigger ('r')** | sim 下仍需模拟 'r'→'e' 握手才能产生相机帧 | ⚠️ 需在 sim bootstrap 中添加 stub |
| **TimelineRecorder 订阅** | sim 下直接从内存对象订阅（不需要 memmap CSV） | ✅ 最简单路径 |
| **Detector 侧** | 需模拟 DoExperiment.dat 文件 + TCP pause/resume 消息 | ⚠️ 新建 sim_detector_stub |
| **FeedbackLoop** | feedback.py L49-51 已是 no-op stub | ✅ 零改动 |

### 5.2 sim 模式下的时序编辑/显示/控制

| 环节 | sim 行为 | 区别（vs HW） |
|------|---------|-------------|
| **DAO 表编辑** | 同一套控件，write → TimelineRecorder 捕获 | 无硬件通信延迟 |
| **TTL 实时图** | 订阅 TimelineRecorder 对象的内存 buffer | sim 下数据来自 Python dict/HW 下来自 ctypes array |
| **AWG/VSG 波形** | scpi_engine 表驱动（WVDT 捕获 → .wv.csv） | sim 回读近似零向量，**第一数据源必须是编辑器本地数组**（t8 §2.1-8 明确纠正） |
| **Start/Stop** | scheduler 循环正常走，但所有 hardware 调用走 _NullAdapter | 用户体验完全相同，区别仅在 backend |
| **Pause** | pause_requested 标志同样检查 | 无硬件 Task 需要 StopTask，更干净 |
| **Detector 状态** | sim_detector_stub 定期发随机数模拟帧计数 | 显示为"🟡 sim mode"指示灯 |

---

## 6. 功能优先级分级

### 6.1 P0 — 必须有（MVP，不改不可用）

| # | 功能 | 理由 |
|---|------|------|
| M1 | DAO 表编辑器原样保留（P3-4 红线） | 用户最深肌肉记忆 |
| M2 | PulseStreamer(ns 序列) 面板 | Schlag Box 核心功能 |
| M3 | 运行控制条（Start/Stop/进度条） | 旧版顶部操作区不动（P3 红线） |
| M4 | TTL 24ch 静态预览图（edit 后手动刷新） | P2-1 红线的基础版 |
| M5 | Detector 连接灯 + 校准进度显示 | 双机协同基础 |
| M6 | Sim 模式基本支持（fake adapter 覆盖所有硬件调用） | 项目铁律 |

### 6.2 P1 — 应该有（显著提升体验，建议本期做）

| # | 功能 | 理由 |
|---|------|------|
| S1 | TTL/AO 实时图（edit 即看图闭环） | P2-1/P2-5 红线字面要求 |
| S2 | step 边界标注（红虚线） | P2-1 红线的进阶表达 |
| S3 | Pause/Resume 按钮 + 双机协议扩展 | 双机协同完整性关键（t8 C3 裁决） |
| S4 | SuperLoop 进度 + SL step 高亮 | 实验节奏感知 |
| S5 | ⚠️ Loops 页 Dummy Lock 信息栏（两稿共同遗漏） | 旧版功能完整性 |
| S6 | sim 下编辑器本地数组驱动波形预览 | P1-2 闭环（避免设备回读滞后） |
| S7 | 'r' 触发计数 + 握手超时指示 | 双机调试必备 |
| S8 | Feedback 状态面板（coeff/bool/时间戳） | det6 §5.2 明确要求 |

### 6.3 P2 — 可以有（锦上添花，第二期考虑）

| # | 功能 | 理由 |
|---|------|------|
| E1 | camera exposure window 标注在 TTL 图上 | det4 §8.3 建议，增强理解 |
| E2 | Detector 帧计数/暂停状态（需协议扩展） | 🟡 需 Detector PC 配合升级 |
| E3 | FOM/FOM history 折线图 | Controller 已有数据 |
| E4 | AWG/VSG 独立窗口保持 + tab 内快捷入口面板 | C6 折中终案 |
| E5 | pulse sequence 回放对比 | 调试工具 |
| E6 | Detector 四类帧显示 | 🟡 需 bridge adapter |

---

## 7. 双机架构对 GUI 的硬性约束

### 7.1 不可触碰的黑盒区域

| 约束 | 来源 | GUI 行为 |
|------|------|---------|
| **'r'→'e' 硬件握手链不动** | Arduino TTL → trigger box → NI PFI → iXon | GUI 仅消费计数和超时状态，绝不干预握手 |
| **InfoExchange 路径不变** | Detector HANDCHECK_FILE L59 = Controller DIR_INFO_EXCHANGE | 新版存档兼容此共享盘路径 |
| **expParams copytree 兼容** | Detector L3077-3086 | 新 expParams 格式须能被旧 Detector 解析 |
| **TCP 4080 切片 + sliced 协议不变** | det3 §1.1 | 新消息沿用同一通道 |

### 7.2 必须扩展的协议

| 消息 | 编号 | 方向 | 用途 |
|------|------|------|------|
| `"5\tpause"` | #5 | Ctrl→Det | 通知 Detector 在下一帧实验后挂起（对应 pauseExperimentChkbx） |
| `"6\tresume"` | #6 | Ctrl→Det | 解除 pause（对应 uncheck pauseExperimentChkbx） |
| `"7\tframe_count"` | #7 | Det→Ctrl | Detector 回传相机帧计数 |
| `"8\trefill_status"` | #8 | Det→Ctrl | Detector 回传 Refiller 搬移计数 |

> **注意**：TCP 消息扩展需双机同步升级（版本号或签名匹配），否则旧版 Detector 会忽略未知编号。

---

## 附录 A：关键引用索引

| 事实 | 文档 | 行号/章节 |
|------|------|----------|
| DAO 表结构 | legacy_page_dao_delaygen.md | Part A: F1-F6 |
| DelayGen 双沿参考链 | legacy_page_dao_delaygen.md | Part B: D1-D3 |
| PulseStreamer ns 序列 | legacy_page_schlag_calib.md | Part A: Sh-F1-Sh-F5 |
| SuperLoop 参数编辑 | legacy_page_instruments_loops.md | Part B: S-F1-S-F5 |
| Dual machine handshake | study_runtime_dual_machine.md | §1.2 完整触发链 |
| Dual machine pause | study_runtime_dual_machine.md | §2.2 双机协同语义 |
| Feedback loop | study_runtime_dual_machine.md | §3.1 Pixel_perfect → AWG |
| Communication overhead | study_runtime_dual_machine.md | §4 开销分析表 |
| State machine | study_runtime_dual_machine.md | §5.1 状态机 |
| GUI double machine upgrade | study_runtime_dual_machine.md | §6.1-§6.4 修正清单 |
| Detector summary | detector_summary.md | §一~§九 完整汇总 |
| t8 fusion review C5 | gui_proposal_final_review.md | §3 C5 时序页合并裁决 |
| t8 fusion review C3 | gui_proposal_final_review.md | §3 C3 暂停/继续裁决 |
| t8 fusion review §2.1-8 | gui_proposal_final_review.md | sim 波形数据源第一数据源原则 |
| A稿 §4.1 运行控制条 | gui_proposal_A.md | §4.1 TimingControlBar |
| A稿 §5 辅助显示图 | gui_proposal_A.md | §5 TTL/IQ/timeline 组件 |

---

*本文档为只读调研报告，未修改任何源代码。*
