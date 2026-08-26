# Controller GUI 设计准则 v1.0

> **来源**：用户三原则 + SLM 本地现有组件 + Qudi / BLACS / ARTIQ 公开调研
> 
> **目标**：为 32 台设备统一 GUI（含时序控制、波形/TTL/IQ 可视化、sim 安全模式）提供可评审的设计准则和可借鉴模式。
> 
> **状态**：初稿，供团队讨论修订。

---

## 1. 用户三原则 → 可评审设计准则

### P1 — 所见即所得（最简耦合）

> "指示状态的显示组件必须代码层面最直接最简单耦合，保证不出错；控制设备尽量直接控制接口，不绕弯。"

| # | 检查项 | 说明 |
|---|--------|------|
| P1-1 | **状态指示灯必须由状态源直接驱动** | 设备 `connected` 布尔值 → 灯色（绿/红/灰），中间禁止经业务层转发或二次计算。数据流：`device.status.connected → indicator.setColor()`。 |
| P1-2 | **控制输入控件的值变更应立即反映到实际命令** | 设频按钮按下 = 立即发送 SCPI 命令；滑块拖动 = debounce 后发设定。禁止"改参数 → 点保存 → 在别处生效"的多步模式。 |
| P1-3 | **禁止隐藏的中继变量** | UI 控件 → adapter → engine 是三层就够了；不要在 controller/window/model 之间插额外的 "proxy" 对象存储同一份参数。 |
| P1-4 | **每个设备的物理状态（输出 on/off、温度、联锁）必须有对应的实时视觉反馈** | 用独立的状态字段渲染——不是靠 tooltip 或点击后才出现，而是常驻可见（如 header bar 上的 mini-status row）。 |
| P1-5 | **一个操作一个效果，不可合并** | 不要用一个按钮同时做"连接 + 初始化 + 加载参数"。每一步都应有明确的视觉里程碑（连接成功灯变绿 → 初始化提示条 → 参数表填充完毕）。 |

**红线**（违反即不合格）：P1-1、P1-3

---

### P2 — 创造性图形展示信息

> "利用图形化手段把信息和关系以直觉方式呈现，超越表格列表。"

| # | 检查项 | 说明 |
|---|--------|------|
| P2-1 | **时序实验必须有时序图可视化** | 用 pyqtgraph 绘制脉冲时序（X/Y/Z 通道 × 时间轴），step 边界标注颜色区分。不能只有数字参数表。 |
| P2-2 | **参数间依赖关系可用图形表达时优先于文字描述** | 如频率→功率的关联曲线、电极电压分布热力图、trap 点位散点图。 |
| P2-3 | **sim 模式下命令执行结果必须有即时视觉确认** | 命令发出 → 波形预览更新 → matched=True/False 用绿/红色行高亮标记。让"安全试操作"变成看得见的过程。 |
| P2-4 | **32 台设备总览页必须有一眼扫全的能力** | 推荐方案：网格状状态卡片（每卡包含：设备名、IP、连接灯、关键参数摘要）。不能要求逐个 tab 翻页。 |
| P2-5 | **TTL / IQ 波形预览应在编辑界面内嵌展示** | 类似 SLM trap_panel 中的 `pg.PlotWidget` —— 设置参数后即时更新预览图，而非打开新窗口。 |

**红线**（违反即不合格）：P2-1（时序无可视化）、P2-4（无总览页）

---

### P3 — 照顾旧版用户习惯（保守还原）

> "保留老界面中已被用户熟悉的设备位置、命名和组织方式。"

| # | 检查项 | 说明 |
|---|--------|------|
| P3-1 | **现有设备名称必须原样保留** | "BlueEOM""V000""MWGenerator_1"等标签不得修改——只在必要时加注释说明新旧映射。 |
| P3-2 | **设备分类结构应兼容现有逻辑分组** | EOM/MW/VSG/AWG/Electrode/Delay/PulseStreamer/DAQ/Arduino 的分类顺序参考现有 `configInstru()` 调用链。 |
| P3-3 | **从 legacy 迁移的参数默认值必须与旧行为一致** | 如果旧界面前端填入的是 `scaling=0.1`，新版默认值也必须是 `0.1`，不能擅自改为工程常用值。 |
| P3-4 | **快捷键/鼠标操作习惯应保持一致** | 旧版右键导入数据的交互模式应在新版保留（如 DataNode 的 context menu）。 |
| P3-5 | **渐进式迁移路径必须存在** | 新版不应强制一次性抛弃所有旧组件——允许逐步替换，最终目标是统一到 spec-driven 架构。 |

**红线**（违反即不合格）：P3-1、P3-3

---

## 2. 参考项目提炼的 7 个可借鉴模式

### M1. BLACS Device Tab + Status Light 模式

- **是什么**：BLACS 为每台仪器创建一个独立 tab，tab 顶部始终显示设备连接状态灯（绿色=connected + ready，灰色=disconnected），以及简要地址信息。
- **好在哪里**：一眼识别哪台设备有问题；tab 切换不影响其他设备状态显示。
- **适用场景**：Controller 的 32 台设备各自治理。
- **在 Controller 的落点**：每个 DevicePanel header 左侧放置状态灯组（🟢 connected / 🔴 disconnected / 🟡 sim-only），右侧放 IP/port 信息。

### M2. Qudi Module Window 独立窗口 + Dock 布局

- **是什么**：Qudi 使用独立的 QMainWindow 模块窗口，支持自由浮动、dock 拼接；每个模块有独立的数据采集和参数控制面板。
- **好在哪里**：研究员可自定义屏幕空间——大屏时把所有模块并排，小屏时只开关键的几个。
- **适用场景**：高端实验室有多个显示屏，不同阶段需要不同的设备组合。
- **在 Controller 的落点**：DeviceWindow 作为浮动窗口的选项（通过主窗口的 dock widget 或独立弹出实现）。

### M3. SLM Pipeline Status Bar — 节点灯+数据框色彩编码

- **是什么**：pipeline_status_bar.py 中 StageNode 用 emoji 符号(⬜🟡🟢)表示步骤状态，DataNode 用背景色(灰=无数据/黄=已导入/绿=已计算)区分数据来源 provenance。
- **好在哪里**：色彩编码零门槛理解；数据血缘（谁生成了谁）一目了然。
- **适用场景**：Controller 的时序实验流程也可用类似管线条——Step 状态灯 + 中间数据帧彩色显示。
- **在 Controller 的落点**：主窗口顶部横向排列时序步骤灯；实验数据区沿用 provenance 色彩体系（黄=手动导入/绿=自动生成）。

### M4. SLM Registry.bind_widget — 触摸即提交模式

- **是什么**：`bind_widget('path', widget, type, commit_on_change=True)` 一行完成控件注册；checkbox/radio 变化即提交触发管线重算，text lineEdit 回车才提交。
- **好在哪里**：避免"改了参数但忘了保存"的经典 UX 问题；根据控件类型自动选择合适提交流程。
- **适用场景**：Controller 的参数面板可直接复用 bind_widget 的思想。
- **在 Controller 的落点**：DevicePanel 参数行的 value cell 双击即可编辑，回车→bridge.set→自动刷新回读→green checkmark。

### M5. ARTIQ Experiment DB Parameter 数据库化

- **是什么**：ARTIQ 将实验参数存入 HDF5/SQLite 数据库，每次运行可以回溯完整参数快照。GUI 负责参数输入和结果可视化。
- **好在哪里**：参数可版本化、可复现、可共享给团队成员。
- **适用场景**：Controller 的实验回放和对比分析。
- **在 Controller 的落点**：扩展现有的 session_manager（来自 SLM 的 .slmz 格式思路），在 Controller 中添加 experiment_profile.json 归档机制。

### M6. BLACS Worker Process — 设备隔离通信模型

- **是什么**：BLACS 中每个设备 tab 对应一个独立的 worker 进程，GUI 和硬件之间通过消息队列通信——一个设备挂掉不影响其他设备。
- **好在哪里**：天然的故障隔离；EOM 连接超时不会卡死 AWG 面板。
- **适用场景**：Controller 当前最大的架构痛点——所有 socket 连接在同一个线程中。
- **在 Controller 的落点**：初期可用 asyncio Task 代替独立进程实现等价隔离（adapter → asyncio task → signal/slot to UI）。

### M7. Qudi Plot Widget — 内联实时图表

- **是什么**：Qudi 模块窗口内嵌 pyqtgraph PlotWidget，数据采集时自动刷新曲线，支持 ROI 选区和截图导出。
- **好在哪里**：不需要跳转窗口即可查看实时数据。
- **适用场景**：Controller 的 TTL 输出监控、IQ 信号预览、trap 点位图。
- **在 Controller 的落点**：在每个有波形输出的设备 tab 中嵌入 `pg.PlotWidget`，定时轮询当前值并 append 到曲线。

---

## 3. Controller 特有设计机会

### 3.1 32 台设备统一状态总览（Status Dashboard）

**概念**：在主窗口启动时默认展示一个"设备总览页"——所有 32 台设备以 4×8 或 6×6 网格卡片排列，每张卡片显示：

```
┌──────────────────────┐
│  BlueEOM           🟢 │ ← 设备名 + 状态灯
│  192.168.1.19:5025   │ ← 地址
│  freq=428MHz pwr=-3dBm│ ← 关键参数摘要（最新一次 get）
└──────────────────────┘
```

**创新点**：
- 颜色分级：🟢 connected+ready / 🟡 connected but warning / 🔴 disconnected / ⚪ offline / 🔵 sim only
- 单击卡片 → 展开为该设备的完整参数面板（可 dock 成独立窗格）
- 右上角聚合计数："12 connected · 2 sim · 18 offline"
- 支持按类型筛选（只看 EOM / 只看 Electrode）

### 3.2 Sim Mode 可视化安全试操作

**现状**：Controller 已有 sim 模式（Dummy adapter），matched 日志在底部文本框显示——但这是纯文字的。

**改进方向**：
- 每条 sim 命令以行形式出现在"命令追踪表"中，matched=True 行标绿底，False 标红底
- 对于波形类操作（AWG/VSG/DG535），sim 模式下**同时生成并预览波形图**（与实际硬接线无关）
- "What-if"模拟：调一个超出范围的频率值 → 红色闪烁警告而不只是 matched=False

### 3.3 时序可视化的 step 边界标注

**创新展示点**：在脉冲时序图上，每一段 step（持续 N 纳秒，某几根线拉高）用不同颜色的区域块标示：

```
Time(ns) ──────────────────────────────────►
Ch0  ██████████████░░░░░░██████░░░░░
Ch1  ░░░░░░██████░░░░░░░░░░░░█████
      ├Step 1─┤├Step 2─┤├Step 3─┤  ← 底部标注
      ▼        ▼       ▲
     trigger  relay   end
```

**价值**：传统 way——用表格列写每个 step 的时间长度和 channel mask。改进后一眼看出时序重叠和间隙。

### 3.4 电极电压热力图

8 个 3D 电极 (Vijk) 的电压值通常用于构建阱势。可以用 3D 立方体点阵 + 颜色深浅表示电压幅值——比 8×2 的数值表直观得多。

### 3.5 全局实验进度状态条

类似 SLM pipeline_status_bar.py，在 Controller 主窗口底部放一条"实验执行状态条"：

```
[● Idle] [▶ Running...] Step 3/17  |  DAQ: OK  Pulse: OK  EOM: OK  All: 32/32 up
```

---

## 4. 创新优先 vs 保守还原 — 边界判断标准

| 类别 | 判定标准 | 示例 |
|------|---------|------|
| **创新优先** | 该功能在旧界面中**不存在**，且对用户核心任务有显著增强 | 32 设备总览状态卡、时序 step 可视化、sim 波形预览、电极电压热力图 |
| **保守还原** | 该功能在旧界面中**已存在且被频繁使用**，改动需征得用户同意 | 设备命名、tab 组织顺序、legacy AWG panel 的具体按钮文案、SCPI 命令表的键名映射 |
| **中间地带** | 旧界面有类似功能但实现粗糙，改进后可大幅减少学习成本 | 参数编辑（旧版弹窗输入 → 新版 inline editable cell）、设备连接管理（旧版手动 connect → 新版 auto-discovery + one-click reconnect） |

### 具体边界规则

1. **绝不改名**：任何已有设备标识符（`BlueEOM`, `V000`, `MWGenerator_1`）保持字符串完全一致。新增别名仅限内部映射表。

2. **默认值继承**：读取旧配置文件的默认值，不改工程合理值。如果旧配置没有则用 engineering safe 值。

3. **渐进可见性**：新功能默认折叠/收起，首次使用时通过引导提示或 help bubble 揭示。**不**在首屏塞满高级功能。

4. **退出路径**：每项创新都应提供"回到旧模式"的开关——比如可以在"详细表格视图"和"总览卡片视图"之间切换。

5. **测试覆盖**：涉及 P1（所见即所得）的创新改动，必须在 sim 模式下有端到端自动化测试（pytest + pytest-qt 模拟用户操作并验证控件值）。

---

## A. 参考来源索引

| 来源 | 链接 | 用途 |
|------|------|------|
| Qudi (ScienceDirect) | <https://www.sciencedirect.com/science/article/pii/S2352711017300055> | 模块化 GUI 框架、状态指示 |
| Qudi (ResearchGate PDF) | <https://www.researchgate.net/publication/311066845_Qudi_A_modular_python_suite_for_experiment_control_and_data_processing> | 模块窗口布局 |
| BLACS Device Tabs | <https://docs.labscriptsuite.org/projects/blacs/en/latest/device-tabs/> | 设备 tab + 状态灯 |
| BLACS Introduction | <https://labscriptsuite.org/projects/blacs/en/stable/introduction/> | 设备隔离通信模型 |
| ARTIQ | <https://m-labs-intl.com/artiq/artiq/> | 实验数据库化 |
| ARTIQ + LLM 论文 | <https://arxiv.org/html/2606.27231v1> | 最新实验控制趋势 |
| SLM pipeline_status_bar.py | `SLM/src/components/pipeline_status_bar.py` (27KB) | 本项目的管线状态条模式 |
| SLM trap_panel.py | `SLM/src/components/trap_panel.py` (43KB) | 本项目的参数面板模式 |
| Controller device_panel.py | `Controller/gui/device_panel.py` (513 lines) | 现有 spec-driven 面板 |
| Controller device_inventory.md | `Controller/docs/device_inventory.md` (338 lines) | 32 台设备完整清单 |

---

## 修订记录

| 日期 | 修订者 | 内容 |
|------|--------|------|
| 2025-07-14 | aly-flash2 | 初稿创建 |
