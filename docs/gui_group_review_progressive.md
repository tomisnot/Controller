# 群评：保守渐进与工程风险视角（B 稿作者自审）

> 角色：桥接工程师（minimax27-g1）  
> 视角：B 稿辩护 + A 稿挑刺 + Layer 细化 + 融合让步区  
> 必读：docs/gui_proposal_A.md + docs/gui_proposal_B.md + docs/gui_waveform_tech_audit.md(t3) + docs/gui_slm_dependency_audit.md(t1)  
> 状态：只读评审，未改代码  

---

## 目录

1. [B 稿辩护：7 分歧点逐条立场](#1-b-稿辩护7-分歧点逐条立场)
2. [A 稿工程风险挑刺（5 个具体风险）](#2-a-稿工程风险挑刺5-个具体风险)
3. [Layer 路径细化：每层最小可行步骤](#3-layer-路径细化每层最小可行步骤)
4. [融合让步区：3 点采 a + 3 点守 b](#4-融合让步区3-点采-a--3-点守-b)

---

## 1. B 稿辩护：7 分歧点逐条立场

### 分歧 1：Tab 重组 vs 保持不变

**B 稿立场**：现有 9-tab 顺序、命名、位置全部锁定，Tab 数量不变。

**工程辩护**：

A 稿的"总览置顶"和"时序页合并 DAO+Schlag"属于**组织形态重构**，工程量远超功能增强：

1. **主窗口 QTabWidget 的 tab 顺序由 addTab 调用顺序决定**（`main/ControlExp_v20.py` L1250–1268）。改变顺序需要重新排列这 9 行代码，还要同步修改对应的 tab 对象初始化顺序——这是改一处动全身的改动
2. **"总览置顶"打破了 P3-1 设备命名位置不变的红线**：设备在 Tab 0（DAO）和 Tab 2（Instruments）之间跳了多年，如果用户习惯"从 DAQ Control 开始编辑"，总览置顶后第一屏就变了
3. **Schlag 并入时序页**：A 稿自己都承认"D4 可退回"，说明合并是有代价的设计决策，不是纯粹工程收益

**B 稿的替代**：复用现有 Devices Tab（Tab 8）改造为网格卡片视图，Tab 总数不变，用户零学习成本。总览的 P2-4 价值（"不能要求逐个 tab 翻页"）通过网格卡片实现，而不是通过调换 Tab 顺序。

**让步条件**：如果用户明确表示"开机习惯从总览开始"，B 稿接受将 Devices 升级为默认首页 Tab（保持顺序，只是默认激活索引改一下）。

---

### 分歧 2：pyqtgraph Layer1 vs Layer2/3

**B 稿立场**：matplotlib 先上（Layer1），pyqtgraph 作为 Layer2/3 升级。

**工程辩护**：

t3 §7.3 风险 1："pyqtgraph 新增依赖"。这是真实工程约束，不是学术讨论：

1. **实验室机器通常是离线环境**：Controller 没有 venv 声明，`pip install pyqtgraph` 依赖目标机器网络可达性。B 稿的"matplotlib 已有"不是保守主义，是工程现实
2. **matplotlib 在 AO 8 路场景下性能足够**：AO 数据量（8 通道 × 40 万 tick）远小于 DO（24 通道 × 40 万 tick），matplotlib 瓶颈主要在 24 路 DO 叠加显示。AO 先用 matplotlib 完全没有问题
3. **pyqtgraph 与 PyQt5 的版本兼容**：pyqtgraph 0.13+ 需要 PyQt5 5.15+，而 Controller 的 PyQt5 版本未在代码中声明。升级 pyqtgraph 可能连带触发 PyQt5 版本检查

**让步条件**：B 稿明确接受 pyqtgraph 作为 Layer 2 主引擎，**条件是**目标机器 pyqtgraph 可装（pip install 成功）。B 稿在 Layer 1 用 matplotlib 不是反对 pyqtgraph，而是确保 Layer 1 能在任何环境下交付。

---

### 分歧 3：黄绿全覆盖 vs 仅低频控件

**B 稿立场**：黄绿指示仅用于低频编辑控件（设备参数/仪器参数），DO/AO 编辑区不做黄绿。

**工程辩护**：

1. **DO/AO 表格是实时交互编辑器，不是配置提交界面**：用户点击格子的操作频率可能是每秒数十次（拖动批量染色），如果每次改变都触发 `textChanged → mark_touched`，表格会持续闪烁黄绿，视觉噪音极大
2. **DOPanel 的染色已有自己的颜色体系**（红/橙/黄/绿/蓝/紫 6 色循环，`colorChart`），复用 `UnifiedDelegate` 染色机制。如果叠加黄绿，6 色体系会被干扰
3. **A 稿的黄绿在 DO/AO 区语义与参数编辑不同**：DO/AO 的颜色表示电平值，不是"已编辑未提交"。混用会歧义

**让步条件**：B 稿接受 A 稿的"全设备统一黄绿"语义，**条件是**DO/AO 编辑区在改完确认写入 DAQ buffer 时（对应旧版的"Edit"按钮点击）统一刷新一次黄绿状态——不是实时跟踪每次点击，而是整表提交/刷新时一次性标注。

---

### 分歧 4：暂停功能 vs 暂不做

**B 稿立场**：暂停/继续（软暂停 + `pause_requested` 标志）暂放 Layer 3。

**工程辩护**：

1. **scheduler/executor 的检查点注入风险**：`scheduler.py` L183/L188/L226 和 `executor.py` L148 的 `performMeasurement` 检查点是现有唯一停止机制。在这些位置之外注入 `pause_requested` 需要逐一审查每个循环的退出条件——漏掉任何一个都会导致"假暂停"（界面停了但循环还在跑）
2. **原子性风险**：软暂停状态下，executor 正在执行的某次 NI Task 是否也需要暂停？软暂停只停了外层循环，Task 一旦 StartTask 就走完，不会被暂停。如果需要"等当前迭代完成再停"，那暂停的语义就变成了"等本 iteration 结束再 stop"，实际上等价于 stop。A 稿自己也说"软暂停改动极小"——但这建立在"只等 task 自然结束"的假设上，如果用户期待"立即暂停"，那软暂停达不到
3. **UI 冻结**：executor 在 Task 运行时是阻塞 `IsTaskDone` 轮询（`executor.py` L147–158），暂停后界面会卡在这个循环里。暂停/继续按钮需要能从另一个线程触发——这要求额外的跨线程信号设计

**让步条件**：B 稿接受 Layer 2 实现软暂停（仅 Layer 2，**不放入 Layer 1**），**条件是**用户接受"暂停 = 等当前 iteration 完成再停"的语义，且该功能通过专项测试验收（暂停点位于正确位置、不漏检、不卡 UI）。

---

### 分歧 5：Dock vs 独立窗口

**B 稿立场**：AWG/VSG 保持独立窗口（`QMainWindow` 子窗口），不引入 pyqtgraph DockArea。

**工程辩护**：

1. **pyqtgraph dockarea 与 BaseWindow 的兼容问题**：现有 BaseWindow 子类（`gui/base.py`）的窗口管理基于 QWidget 层级，引入 DockArea 需要改造 BaseWindow 基类——这影响所有 9 个 Tab 的父窗口，不是一个局部改动
2. **独立窗口已验证有效**：`main/ControlExp_v20.py` L1369–1390 记录了 8 个 AWG 子窗口独立弹出的模式，窗口管理（位置记忆、多显示器支持）已有多年稳定运行经验。改成 Dock 引入新的不稳定因素
3. **M2 模式（Dock）是可选项**：A 稿 t4 M2 本身描述为"可选的自定义屏幕空间"——B 稿的做法是保留独立窗口，同时提供"独立窗口按钮"作为退出路径（与 A 稿 D8 一致），不强制引入 Dock

**让步条件**：B 稿接受 Dock 布局作为**可选功能**（用户主动开启），不影响现有独立窗口默认行为——但这需要 BaseWindow 改造，属于 Layer 3，不在 Layer 1/2 范围内。

---

### 分歧 6：新增 Tab vs 复用 Devices

**B 稿立场**：复用现有 Devices Tab（Tab 8）改卡片视图，不新增 Tab。

**工程辩护**：

1. **Tab 数量增加属于高风险改动**：`ExpControl` 的 QTabWidget 已经有 9 个 Tab，添加第 10 个 Tab 需要修改主窗口初始化（`main/ControlExp_v20.py` L1250–1268）以及对应的 tab 对象创建逻辑。A 稿自己也说"三个变动都只合并/升级、不重命名"——新增 Tab 违背了这个原则
2. **Devices Tab 已实现 sim 专用设备总览**：`gui/device_window.py` 的 `DeviceOverviewWindow` 已有完整的数据层（设备列表、状态、IP）。改造为卡片网格是"同一位置增强"，不是"新位置添加"
3. **用户已有 Devices Tab 的认知**：如果用户习惯去 Tab 8 看设备状态，改到 Tab 0 只是改变了激活顺序，Tab 8 本身还在。如果用户不习惯看总览，新增 Tab 也解决不了"不看"的问题

**让步条件**：B 稿接受 A 稿的"总览置顶"方案（改变 Tab 激活顺序而非新增），**条件是**这是用户明确选择的（U1 决策），而非工程团队单方面决定。

---

### 分歧 7：registry 全面接入 vs 渐进

**B 稿立场**：先 DevicePanel（单设备），验证黄绿状态机后再扩展到 Instruments/Loops。

**工程辩护**：

t1 §5 记录了 10 项风险（t1 L227–238），其中有几项在"全量接入"时风险叠加：

1. **风险 4（阻塞 I/O 卡 UI）**：32 台设备全量 registry 接入后，如果用户一次性"全部提交"，会触发 32×N 次同步 `bridge.set` 串行调用。全量接入时这个风险是 32 倍，单设备先试是 1 倍
2. **风险 2（写失败无视觉反馈）**：commit 循环 catch 后标红机制需要在每台设备上单独验证。先在 DevicePanel 上实现并测试，再推广到其他 Tab，失败影响范围小
3. **t1 §4.2 的 DevicePanel 改造对照表（LL256-282）已经是 B 稿 Layer 2 的核心交付物**：B 稿不是拒绝全量接入，而是用 DevicePanel 作为"第一个吃螃蟹"的可验证单元

**让步条件**：B 稿接受 A 稿的"全设备统一黄绿"原则，**条件是**验收门禁在每个 Tab 独立通过（sim 模式端到端）后才推广，而不是一次性全量上线。

---

## 2. A 稿工程风险挑刺（5 个具体风险）

### 风险 1：三区骨架改造 BaseWindow 基类（高）

**风险描述**：

A 稿 §1.1 提出的"三区骨架"（设备控件区/辅助显示图区/时序控件区）需要在每个 Tab 的 `BaseWindow` 子类中实现统一布局。这要求 `gui/base.py` 的 `BaseWindow` 基类（或所有子类）增加新的布局约束：

```
# A 稿 §1.1 的统一骨架：
Tab 内部 → [设备控件区] + [辅助显示图区]
时序 Tab 额外 → [时序控件区]
```

问题在于：**现有 9 个 Tab 的布局没有一个是统一的**（t2 §14.1）：
- `ControlDAO`（Tab 0）：`QVBoxLayout → topLayout + sublayoutPanel`
- `DelayGenratorWindow`（Tab 1）：`QVBoxLayout → layout + layout2(mpl) + layout3`
- `AddInstrumentsWindow`（Tab 2）：`QGridLayout → 按钮区 + 动态仪器行`
- `AddLoopsWindow`（Tab 3）：`QHBoxLayout → ScrollArea + Dummy`
- `Schlag_window`（Tab 6）：`QVBoxLayout → DockArea`

将"三区骨架"铺到所有 9 个 Tab，等于重写 9 个窗口的布局代码，改动量巨大，且每个窗口的"设备控件区"边界定义不一致。

**缓解方案**：
- 不改 BaseWindow 基类，在每个 Tab 内单独实现"左侧设备+右侧图"的并排布局
- 先在一个 Tab（如 Instruments）做试点，验证"设备控件+辅助图"布局可行后再推广

---

### 风险 2：32 台设备全量 registry 接入的 I/O 阻塞叠加（中-高）

**风险描述**：

A 稿 §3 主张"参数编辑统一走 SLM 两阶段提交"，但 t1 §5 风险 4 明确指出：`bridge.set` 是同步 SCPI 往返（毫秒~秒级），`commit_pending` 是同步循环。

32 台设备同时在线时，一次"全部提交"会触发：
```
max(32 台设备的 bridge.set 耗时) × N 参数/设备
```

最坏情况：如果某台设备（如 VSG，波形上传需要秒级）响应慢，commit_pending 会阻塞整个 UI 线程直到所有设备完成。A 稿 §3.3 的状态机图没有描述这个阻塞场景。

**缓解方案**（B 稿已在 t1 §5 建议）：
1. 每设备独立 registry 实例（隔离失败域，已在 A 稿 §3.2 采用）
2. 提交操作后台化：`commit_pending` 在 QThread 中执行，UI 端显示"提交中"灰态，完成后信号回调绿/红
3. Layer 1 先在 DevicePanel 单设备上验证阻塞行为，再评估是否需要后台化

---

### 风险 3：Sim 模式"参数类页面全真化"的数据空洞（中）

**风险描述**：

A 稿 D7（§1）："sim 模式：参数类页面全部真化，命令绿/红留痕，时序页跑 TimelineRecorder 数据"。这在 DAQ 时序场景可行（`PyDAQmx_fake.TimelineRecorder` 记录 DO/AO），但在 AWG/VSG 波形场景有问题：

1. **AWG sim 模式**：当前 `devices/adapters/awg.py` 的 sim 分支（`SIM_MODE=True`）的 `upload_waveform` 是 no-op——SimulatedAWGAdapter 的 waveform buffer 是空列表，不生成任何波形数据。如果时序页的"TTL 实时图"依赖 AWG 波形输入，sim 下只能看到 AO 基准值，看不到 AWG 脉冲形状
2. **VSG sim 模式**：同理，vs.py sim 分支的 IQ 数据是零向量，"IQ 双通道预览"在 sim 下显示为两条平直线，没有实验价值

A 稿的 sim 真化承诺（D7）与当前 sim adapter 的实现能力之间存在缺口。

**缓解方案**：
- sim 模式下时序图的数据源优先级：DAQ DO/AO（已有 fake，TimelineRecorder 真实记录）> AWG 脉冲（需 SimulatedAWGAdapter 生成假脉冲序列）> VSG IQ（需 VSG sim 生成假 IQ 数据）
- 将 sim 真化拆成"DA 仿真"和"AWG/VSG 仿真"两个子任务，后者放入 Layer 2

---

### 风险 4：软暂停对 scheduler 架构的侵入性（中）

**风险描述**：

A 稿 §4.1 主张实现软暂停，注入点为 `scheduler._run_superloop()` 和 `executor.execute_once()` 的循环检查点。t1 的分析已经指出这是高风险改动，这里补充具体代码影响：

```
scheduler.py:
  L183: if not self.parent.performMeasurement:  # ← 已有停止检查
  L188: if not self.parent.performMeasurement:  # ← 新增 pause 检查
  L226: if not self.parent.performMeasurement:  # ← 新增 pause 检查

executor.py:
  L148: while self.parent.performMeasurement:   # ← 已有主循环
        # 需要新增: if self.parent.pause_requested: wait()
  L105: self.controlIterations.compteurIterations = 0  # ← 暂停后 resume 的语义
```

关键问题：**pause_requested 标志的可见性**：如果 `pause_requested` 写在 `scheduler.parent`（即 ExpControl 实例）上，executor 通过 `self.parent` 读取同一对象——这与 `performMeasurement` 的现有模式一致，可以做。但如果暂停需要跨线程（GUI 线程写，scheduler 线程读），需要 `QAtomicInt` 或 `QMutex` 保护，否则有数据竞争。

**缓解方案**：
- Layer 2 实现前，先在 executor 单线程(sim 模式)下验证 pause/resume 的正确性
- 明确 pause 语义："等当前 iteration 结束再停" vs "立即停"，并在 UI 上对用户说明

---

### 风险 5：pyqtgraph 依赖引入的打包与部署风险（中）

**风险描述**：

A 稿 §5.1 明确推荐 pyqtgraph 作为波形引擎（U2 决策 A）。B 稿的 t3 §7.3 风险分析已列出此项，但 A 稿的 P4（整合与打磨，§8）没有将"pyqtgraph 安装验证"列为独立验收门禁。

当前 Controller 没有 `requirements.txt` 或 `pyproject.toml`，依赖安装方式是手动 `pip install`。实验室机器通常：
1. 无外网访问，无法 `pip install pyqtgraph`
2. 使用共享 conda/pip 镜像，需要管理员权限
3. Python 版本可能与 pyqtgraph 最新版不兼容（pyqtgraph 0.13+ 要求 Python 3.9+）

**缓解方案**：
- Layer 1 前置条件：创建 `requirements_gui.txt`，在开发机上验证 pip install 成功
- pyqtgraph 作为可选依赖：Layer 1 先用 matplotlib 验证功能，pyqtgraph 放入 Layer 2
- 将 pyqtgraph 的 `.whl` 文件预先下载到项目仓库，Layer 2 部署时用离线安装

---

## 3. Layer 路径细化：每层最小可行步骤

> B 稿的三层分期比 A 稿的四阶段（P1-P4）更保守，每层边界更清晰。以下细化到"现在就能做"的最小步骤，不假设任何未经验证的条件。

### Layer 1A：不动 GUI，先做 registry 基础设施（最小可用后端）

**目标**：在不修改任何 GUI 窗口的情况下，验证 SLM 两阶段提交状态机在 Controller 环境可移植。

**最小步骤**（每步独立可验证）：

```
Step L1A-1：
  新建 gui/param_registry.py
  → 从 SLM registry.py 移植（L391-401 业务段已删除）
  → 单元测试：mark_touched → commit_pending → 绿/红状态切换（pytest）
  → 验收：状态机在隔离环境跑通

Step L1A-2：
  新建 gui/param_widgets.py
  → 从 SLM param_widgets.py 移植（PyQt5 直连 import 改写）
  → QShortcut import 修正（QtWidgets.QShortcut，L95）
  → 单元测试：scientific/combobox/checkbox/scientific 工厂可调用

Step L1A-3：
  新建 gui/param_binding.py（~40 行）
  → bind_device_param(reg, device, param, widget, kind, unit)
  → 验收：手动调用 bind_device_param() 连接 DevicePanel 一个控件
```

**Layer 1A 产出**：三个新文件 + 单元测试，可在无 GUI 的 pytest 环境中验证。**这是 B 稿 Layer 1 与 A 稿 P1 的核心差异**：A 稿 P1 同时做了 registry + DevicePanel 改造，B 稿 Layer 1 先把 registry 本身验证干净，再动手改 DevicePanel。

---

### Layer 1B：DevicePanel 行内编辑改造（最小 GUI 改动）

**目标**：只改 `gui/device_panel.py`，不改任何 Tab 结构。

**最小步骤**：

```
Step L1B-1：
  gui/device_panel.py：值列只读 → setCellWidget 行内编辑控件
  → 不改 _build_param_list（参数清单来源不变）
  → 每行值列替换为 QLineEdit（float）/QComboBox（enum）/QCheckBox（bool）
  → bind_device_param() 绑定（Layer 1A-3）
  → 回车 → mark_touched（黄） → commit_pending（绿/红）

Step L1B-2：
  gui/device_panel.py：提交按钮改为"提交当前设备"/"放弃变更"
  → commit_pending() 和 discard_pending() 接入黄绿
  → 写失败 catch → 标红 + bridge.command_log 记录（t1 §5 风险 2 缓解）

Step L1B-3：
  gui/device_panel.py：_on_refresh 改为 reg.load()（无假触摸）
  → 验收：回读后控件不触发 mark_touched（t1 §5 风险 3 验证）
```

**Layer 1B 产出**：一个 DevicePanel 窗口（`DevicePanel`）的完整行内编辑 + 黄绿指示。可以在 sim 模式启动该窗口，验证设备参数编辑体验升级。

---

### Layer 1C：DAO Control 嵌入式 matplotlib 预览（最小图形增强）

**目标**：在 DAO Control Tab 内嵌入 matplotlib 时序预览图，零依赖新增。

**最小步骤**：

```
Step L1C-1：
  gui/dao/DAOControl_1.py：在 DOPanel + AOPanel 之后，
  → 新增一行 QVBoxLayout：matplotlib FigureCanvas
  → 复用 verifier/plot.py 的 _step_xy() + plt.step
  → 参考 WindowDelayGenerator_v2_Cheng.py L148-236

Step L1C-2：
  DAOControl_1.py：新增"预览更新"按钮
  → 点击触发 fig.clf() → 重绘 → canvas.draw()
  → 数据源：timeInstructionDO / timeInstructionAO 已有数组
```

**Layer 1C 产出**：DAO Control Tab 内嵌离线条图，无实时刷新，无新依赖，可立即交付。

---

### Layer 2：sim 验证 + 渐进扩展

```
Step L2-1（sim 真化）：
  → 启用 Instruments Tab sim 模式（解除 main/ControlExp_v20.py L1273 注释）
  → 启用 Loops Tab sim 模式（解除 L1274 注释）
  → 验收：9 个 Tab 全部可激活

Step L2-2（仪器页黄绿）：
  → gui/windows/AddInstrumentsWindow：行内编辑 + bind_device_param
  → 19 面板 × 2 列网格（参考 A 稿 §2.3，但仅改 Instruments Tab）
  → 不动其他 Tab

Step L2-3（pyqtgraph 引入）：
  → pip install pyqtgraph（验证目标机器可装）
  → gui/waveform/TimelinePlot：基础 PlotWidget 封装
  → 替换 DAO Control 的 matplotlib 为 pyqtgraph
  → 40 万点性能测试（与 matplotlib 对比）

Step L2-4（Devices → 卡片网格）：
  → gui/device_window.py：QTableWidget → QGridLayout + QCard 组件
  → 连接状态灯（bridge state → QLabel 颜色）
  → 不改其他 Tab

Step L2-5（软暂停试点）：
  → scheduler.py：注入 pause_requested 标志 + 检查点
  → sim 模式测试：pause → resume → stop 行为正确
  → 验收后推广（不在 Layer 1）
```

---

### Layer 3：用户拍板后解锁

```
Step L3-1（总览置顶）：
  → 如果 U1 选 A：ExpControl 启动时默认激活 Tab 0（总览）
  → 不改变 Tab 顺序，只改变默认激活索引

Step L3-2（AWG/VSG Dock 布局）：
  → BaseWindow 基类改造（高风险，放在最后）
  → 用户主动开启，不影响独立窗口默认行为

Step L3-3（registry 全量接入 Loops/Calibrations）：
  → SL 参数行黄绿（可选）
  → 校准行文件夹管理（可选）
```

---

## 4. 融合让步区：3 点采 A + 3 点守 B

### 采 A（3 点 B 稿愿意让步）

**让步 1：pyqtgraph 提前到 Layer 2**

A 稿推荐 pyqtgraph 作为波形引擎，B 稿原方案是 Layer 3 引入。B 稿**接受将 pyqtgraph 提前到 Layer 2**，作为 Layer 2-3 的主引擎。

**让步条件**：
1. 目标机器 pip install pyqtgraph 验证成功（离线 whl 打包）
2. DAO Control matplotlib 预览（Layer 1C）作为 pyqtgraph 的 fallback 保底
3. matplotlib 保留在延时 Tab（AO 8 路，matplotlib 性能足够）

**让步理由**：t3 §3.2 的技术评估明确，pyqtgraph 在 40 万点场景优势显著。B 稿的"保守"是交付节奏保守，不是拒绝技术。B 稿不反对 pyqtgraph，只要求 Layer 1 先有可用交付物。

---

**让步 2：registry 全设备统一黄绿（先单设备验证后推广）**

A 稿主张全设备统一黄绿语义，B 稿原方案是"仅低频控件"。

B 稿**接受全设备统一原则**，但坚持**单设备（DevicePanel）先行验证**。

**让步条件**：
1. Layer 1B 先交付 DevicePanel 完整黄绿（作为验证单元）
2. 每个新 Tab 接入 registry 前独立验收（sim 端到端）
3. DO/AO 表格：黄绿用于"刷新/提交"时刻，不用于每次点击

**让步理由**：黄绿的语义统一（A 稿 P1-2）有价值，B 稿的"保守"是交付节奏保守，不是拒绝统一性。关键是把"统一验收"拆成逐 Tab 验证，避免全量上线的风险叠加。

---

**让步 3：Devices Tab → 卡片网格 + 默认激活（如果用户选 U1）**

A 稿主张总览置顶，B 稿原方案是复用 Devices Tab 但默认激活不变。

B 稿**接受 U1 = A（总览置顶）时，将 Devices Tab 改为默认首页**。

**让步条件**：U1 由用户明确拍板，不是工程团队单方面决定（U1 属于 t8 评审决策点）。

**让步理由**：如果用户确实习惯"开机先看总览"，改变默认激活 Tab 是 P3-5 允许的渐进可见性变化（"新功能默认折叠/收起"），不是 P3-1 的"设备名/命名改动"。

---

### 守 B（3 点 B 稿坚持不妥协）

**坚守 1：DO/AO 表格编辑区不做实时黄绿跟踪**

DO/AO 表格（DOPanel/AOPanel）的颜色体系（红/橙/黄/绿/蓝/紫 6 色循环）已独立于 registry 黄绿语义。DO/AO 的颜色表示电平值，不是提交状态。如果叠加黄绿，视觉歧义不可避免。

**坚守理由**：这是设计语义冲突，不是技术问题。A 稿的"黄绿"在 DO/AO 语境下与现有 6 色体系正交，强行统一会造成用户困惑。B 稿的立场是：黄绿在 DO/AO 表格刷新/提交时刻生效（与 A 稿 D4 一致），不用于每次点击。

---

**坚守 2：Layer 1 的最小交付物原则不可跳过**

B 稿 Layer 1 的三个子阶段（L1A/L1B/L1C）必须独立交付，每层通过验收门禁后才能进入 Layer 2。

**坚守理由**：这是 B 稿"保守渐进"的核心承诺——**每一层都是可独立使用的交付物，不是"先写着后面再改"的占位代码**。Layer 1B 交付 DevicePanel 行内编辑，Layer 1C 交付 DAO matplotlib 预览，两者都是完整可用的功能。

A 稿的 P1（参数管理基础设施）+ P2（设备面板与总览）如果一次性做，会产出"半成品状态机 + 未验证的设备面板"。B 稿的分层验收确保每一层都在 sim 模式可跑通。

---

**坚守 3：暂停功能必须通过专项验收才能推广**

软暂停（pause/resume）如果实现，必须在 sim 模式通过专项测试后才能推广到其他 Layer。

**坚守理由**：暂停功能涉及 scheduler/executor 多处检查点（scheduler L183/L188/L226 + executor L148），漏掉任何一个都会导致"假暂停"。在 Layer 2 专项测试通过之前，暂停功能不应出现在任何交付物中。

---

## 附录：技术风险矩阵汇总

| 风险项 | 来源 | 等级 | 缓解措施 | 负责稿 |
|--------|------|------|---------|--------|
| 三区骨架改造 BaseWindow | A 稿 §1.1 | 高 | 不改基类，单 Tab 试点 | B 稿立场 |
| 32 台全量 registry I/O 阻塞 | A 稿 §3 | 高 | 后台线程提交 + 单设备验证 | B 稿 Layer 1B |
| sim AWG/VSG 波形数据空洞 | A 稿 D7 | 中 | 拆 DA/awg/vsg 仿真两步走 | B 稿 Layer 2 |
| 软暂停侵入 scheduler | A 稿 §4.1 | 中 | Layer 2 专项测试 + 明确语义 | B 稿 Layer 2 |
| pyqtgraph 打包/部署 | A 稿 §5.1 | 中 | 离线 whl + matplotlib fallback | B 稿 Layer 2 |
| _apply_style 覆盖 QSS | t1 §5 风险 1 | 中 | 全部用 cell widget + set_highlight 协议 | 两稿共用 |
| QtGui.QShortcut import 位置 | t1 §5 风险 8 | 低 | `_make_shortcut` 兼容函数 | 两稿共用 |

---

*本评审文档为只读评审，未修改任何源代码。立场基于 B 稿（保守渐进）的工程原则与 A 稿的实现方案对比，供 t8 评审融合参考。*
