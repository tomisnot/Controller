# GUI 总方案 A 稿（主力设计视角）

> 任务：t6（p1）｜视角：主力设计员（面向"完整新 GUI"的一体化方案；t7 B 稿走保守渐进视角，t8 评审融合）
> 输入底稿：`gui_slm_dependency_audit.md`(t1) / `gui_legacy_inventory.md`(t2) / `gui_waveform_tech_audit.md`(t3) / `gui_design_principles.md`(t4) / `gui_device_param_scale.md` + `gui_device_parameter_scale.md`(t5)
> 状态：v0.1 初稿，供群体讨论（重点看 §9 决策点）
> 铁律（沿袭项目）：简洁优先、sim 先行、黑盒纪律（GUI 只走 bridge API）、不动旧驱动。

---

## 0. 一页看懂：设计总纲

**一句话愿景**：一个窗口内完成"看得到全实验室 → 改得到任何参数 → 看得到时序怎么跑"的闭环；
三原则不是三个并列要求，而是三个约束维度，落到九条总决策：

| # | 总决策 | 三原则归属 |
|---|--------|-----------|
| D0 | **主窗口 = 顶部操作区（旧版原样保留）+ 9 tab 设备区 + 内嵌辅助显示图** | P3 位置习惯 |
| D1 | **总览页升级为 32 卡状态网格**（原 Devices，sim/HW 双模式可用） | P2-4 红线 |
| D2 | **仪器页 = 设备面板流合并页**（19 台按 configInstru 顺序，行内编辑） | P3 参数位置 |
| D3 | **参数编辑统一走 SLM 两阶段提交**（触摸黄/提交绿/失败红） | P1-2/P1-1 |
| D4 | **提交原子 = 设备子面板**（一设备失败只红该面板） | P1-1 直接耦合 |
| D5 | **波形引擎 = pyqtgraph**（TTL stepMode + IQ 双 Y 轴 + step 边界） | P2-1/P2-5 |
| D6 | **时序页 = 旧 DAO 表编辑器保留 + PulseStreamer 面板 + 运行控制条 + TTL 实时图** | P3-4 + P2-1 |
| D7 | **sim 模式：参数类页面全部真化**，命令绿/红留痕，时序页跑 TimelineRecorder 数据 | P2-3 |
| D8 | **AWG/VSG 内嵌编辑 + "独立窗口"按钮**（旧独立窗口习惯保留为退出路径） | P3-5 |
| D9 | **渐进四阶段实施**（P1 参数基础设施 → P2 设备面板 → P3 时序波形 → P4 整合） | P3-5 |

> 争议点（需用户拍板）见 §9：总览位置、波形引擎、黄绿覆盖范围、时序页合并与否。

---

## 1. 总体布局

### 1.1 主窗口三区骨架（新 GUI 的"空间语法"）

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ① 顶部操作区（旧版 ControlExp_v20 原样保留，P3 红线——肌肉记忆区）                    │
│   [Write] [Start] [Stop] [OK loops+Stop+Write+Start]                          │
│   isreadylabel(红"not ready :("/绿"ready!")  Time res(us)[ ]  Iterations ▓▓ 3/5 │
├──────────────────────────────────────────────────────────────────────────────┤
│ ② tab 设备区（9 tab，与旧版一一同构，见 §1.2）                                     │
│   [总览|仪器|电极|AWG|VSG|延时|时序|Loops|Calibrations]                          │
│   每个 tab 内部统一骨架（模式化，用户永远知道控件在哪）：                              │
│   ┌─ 设备控件区 ──────────────────────────┬─ 辅助显示图区 ────────────┐         │
│   │ 设备面板流 / 参数矩阵 / 序列编辑器       │ TTL/IQ 波形 / timeline /  │         │
│   │ （行内编辑 + 黄绿状态灯）               │ 热力图 / 预览（pyqtgraph） │         │
│   ├─ ③ 时序控件区（仅"时序"页全量出现）──────┴─────────────────────────┤         │
│   │ [▶开始][⏸暂停][▶继续][■停止]  Step 3/17  ▓▓▓▓▓░░  SL1 ▓▓▓ 5/20   │         │
│   └──────────────────────────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **① 顶部操作区**：`writeButton / startButton / stopButton / OKrestartButton / isreadylabel / time_resolution_LE / controlIterations(IterationsControl)` —— 全部原样保留（t2 §1 清单），**一个控件都不动**。这是旧版用户"写序列→启动→看进度"的主干流（t2 §14.3），是 P3 的最高优先级区域。
- **② tab 设备区**：9 tab 继承旧版组织（§1.2 映射表），每页内部采用**统一三要素骨架**——设备控件区（左/上）、辅助显示图区（右/下）、时序控件区（仅时序页全量，其他页按需显示子集）。
- **③ 时序控件区**：集中放运行控制（§4），避免像旧版那样把控制散在顶部栏+DAO 页+Loops 页三处。

### 1.2 9-tab 与旧版一一同构（P3 基线映射）

| 新 tab | 旧 tab（t2 §1） | 内容 | 设备 | 创新标注 |
|---|---|---|---|---|
| **总览** | Devices（现仅 sim） | 32 卡网格 + 连接灯 + 族筛选 + 聚合计数 + 网格/表格切换 | 32 | 🆕 D1：状态优先（P2-4） |
| **仪器** | Instruments | EOM×4 + MW×3 + RF/AOM×11 + FreezingPulse **设备面板流**（configInstru 顺序分区） | 19 | 🆕 D2/D3：行内编辑 + 黄绿（P1-2） |
| **电极** | Instruments 内 Vx/Vy/Vz+V001..V111 | 3 基座行 + 8 电极矩阵 + **3D 热力图** | 11 控制点 | 🆕 新独立页（P2-2） |
| **AWG** | AWG（独立窗口习惯） | AWGGenerator 5 参 + 波形预览 + **独立窗口按钮** | 1(+5 缺口) | 🆕 内嵌（P2-5）/保留旧窗（P3-5） |
| **VSG** | VSG（独立窗口习惯） | Sinolink 主 + SMM100A/KS 备选 + **IQ 预览** + 独立窗口按钮 | 3 | 🆕 同上 |
| **延时** | Delay Generator | DG1/DG2 8 通道×6 字段表 + 脉冲预览图 | 2 | 基本保留（图可迁 pyqtgraph） |
| **时序** | DAO Control + Schlag Box | **旧 DAO DO/AO 表编辑器** + PulseStreamer 面板 + 运行控制条 + **TTL/IQ 实时图** | 3 | 🆕 合并页 + 波形（P2-1 红线） |
| **Loops** | Loops | SuperLoop 扫描（原样保留） | — | 保留 |
| **Calibrations** | Calibrations | 校准管理（原样保留） | — | 保留 |

- 三个变动**都只合并/升级、不重命名**：Devices→总览（升级）、Schlag Box→并入时序（PulseStreamer 本就是 Schlag 的驱动目标）、Instruments 拆出电极（新增页不删除原内容）。
- **参数行顺序红线**：仪器页 19 台的排列 = configInstru 调用序（Vx/Vy/Vz → Blue/Red → MW×3 → Raman → trap → tweezer → coolmot → coolpush → repump → raman_repump → OP → RB1/2/3 → Addressing → freezing，t5 §3 结论 4），**禁止按字母排序**——这是用户"参数意义位置"的肌肉记忆（P3）。
- **tab 顺序**：A 稿主张**总览置顶**（状态优先、开机一眼扫全，呼应 P2-4"不能要求逐个 tab 翻页"）；若用户坚持位置优先可退回旧版顺序（DAO Control 置顶）→ **决策点 U1**。

### 1.3 各页三要素落位表

| 页 | 设备控件区 | 时序控件区 | 辅助显示图区 |
|---|---|---|---|
| 总览 | 32 卡网格 | — | 聚合状态条（计数/连接数） |
| 仪器 | 19 设备面板流 + 页级提交/回滚按钮 | — | （无，标量参数无需图） |
| 电极 | 3 基座行 + 8×2 电极表格 | — | **3D 电极热力图**（电压着色） |
| AWG | AWGGenerator 5 参表单 | — | 波形预览（SINE/DC/ARB 即时重绘） |
| VSG | Sinolink 5 参 + 上传 .wv | — | **IQ 双通道预览** |
| 延时 | DG1/DG2 8ch×6 字段表 | — | 8 通道脉冲时序预览 |
| 时序 | 旧 DAO DO/AO 表 + PulseStreamer 面板 | **运行控制条（全量）** | **TTL 24ch + AO 8ch 实时图** |
| Loops | SL 15 列网格 + Dummy 栏（原样） | 每 SL 进度条（已有） | — |
| Calibrations | 校准行列表（原样） | 校准状态 label（已有） | — |

---

## 2. 设备控件分层（按参数规模，g5 分类落地）

### 2.1 档位 → 页/控件形态映射

| 档位（t5 §2） | 台数 | 去向 | 控件形态 |
|---|---|---|---|
| S0 零参动作（Arduino） | 1 | 总览卡片 + 时序页触发按钮 | 纯按钮/状态灯 |
| S1 单参 | 6 | **仪器页** 单行面板 | scientific lineedit ×1 + 状态灯 |
| S2 双参 | 15 | **仪器页** 标准双行面板（freq+power） | scientific lineedit ×2 + 状态灯 |
| S3 多参（AWGGenerator / RB1） | 2 | AWG 页（独立）/ 仪器页 RB1 专用面板 | 表单 + combobox + 开关 |
| M 矩阵（DG×2 / 电极群 / VSG×2） | 5 | **独立页** 矩阵/表格/热力图 | QTableWidget + 行内编辑 |
| L 序列波形（PulseStreamer / NI_DAQ / Sinolink） | 3 | **独立页（时序/VSG）** 编辑器 + 预览 | 表编辑器 + pyqtgraph |

> **核心结论（t5 修正版）**：75%（24/32）设备 ≤5 参（严格 ≤4 为 22 台）→ 设计主战场是"合并"不是"分页"；真正吃工作量的只有 M/L 档 8 台。

### 2.2 控件类型选型表（绑定 kind 与 SLM 两阶段提交对应）

| 参数类型 | 统一参数名（t5 适配器版 §3） | 控件 | registry kind | 提交时机 |
|---|---|---|---|---|
| 物理量（频率/功率/电压/延迟） | frequency/power/amplitude/offset/delay | **scientific lineedit**（QDoubleValidator ScientificNotation，支持 9.11e-31 级小值） | `'scientific'` | 回车提交 |
| 枚举 | waveform_type/trigger_source/delay_reference/arb_state | QComboBox | `'combobox'` | 改变即提交（显式设 commit_on_change=True） |
| 布尔开关 | output_state/iq_state/modulation | QCheckBox | `'checkbox'` | **改变即提交**（SLM 默认语义，契合设备使能类） |
| 整数小范围 | nbSteps/n_runs/通道号 | QSpinBox | `'spinbox'` | 改变即提交 |
| 状态显示 | connected/error | **状态灯** QLabel（圆点 QSS） | — | 由状态源直接驱动（P1-1 红线） |
| 只读摘要 | 关键参数最新值 | QLabel（总览卡片用） | — | 回读驱动 |

**单位策略（agenda §3.2）**：控件显示友好单位（MHz/dBm/mV），bridge 语义保持 SI（Hz/V）；换算层放 `bridge/_migrate.py` 已有的单位表（t2 §13 权威映射）→ 做成 `format_unit(device,param)` 单点函数，**控件与 bridge 之间禁止出现第二份换算**（P1-3 红线）。

**标准行模板**（仪器页复用价值最高：**14 台 freq+power 同构**——EOM×4 + RF/AOM×10 除 AddressingXY + FreezingPulse；AddressingXY 为 trap_x/trap_y 异构、MW×3 单参，仪器页 19 台中同一行模板可覆盖 14 台）：

```
┌─ BlueEOM ─────────── 🟢 ──────────┐   ← 面板头：设备名 + 连接灯（状态源直驱）
│ frequency [428.000 MHz] 🟡         │   ← scientific lineedit + 状态灯列
│ power      [-3.00 dBm]  🟢         │   ← 行级黄绿（两阶段提交）
│ [提交本面板] [回滚本面板]            │   ← 提交原子=面板
└───────────────────────────────────┘
```

### 2.3 仪器页布局（38 行压力测试的解法）

- **方案 A 面板流**（A 稿主张，t5 §4.3 方案 A）：19 个设备子面板按 configInstru 顺序纵向排列，QScrollArea 全览；面板头=设备名+连接灯+族标签。
- 38 行放不下时**两级降级**（写进 A 稿，不另开会）：
  1. **2 列网格排布**（每列 10/9 面板，保持行序 z 型填充——P3 顺序不破）；
  2. **族分区 QGroupBox**（EOM/MW/RF-AOM 三区，默认展开 EOM/MW、RF-AOM 次级设备折叠，P3-5 渐进可见性）。
- 页级工具条：`[全部提交] [回滚本页 dirty] [族筛选: EOM|MW|RF-AOM]`。
- 屏幕高度预算：19 面板×2 行×~34px ≈ 1300px，2 列网格后 ≈ 650px → **首版直接上 2 列网格 + QScrollArea**，避免二次返工。

---

## 3. 参数状态管理复用设计（SLM registry 两阶段提交，g1 确认）

### 3.1 移植文件清单与适配点

| 文件 | 来源 | 适配点 |
|---|---|---|
| `gui/param_registry.py` | SLM `service/registry.py`（538 行，**零 Qt 依赖**） | 删 `_infer_source_from_keys`(L391-401) + `suggested_source_type`(L95) 两个 SLM 业务段；其余 **100% 直搬**（含 bind/bind_widget/mark_touched/commit_pending/discard_pending/_values_differ/mark_updated/collect/load/on_after_write） |
| `gui/param_widgets.py` | SLM `service/param_widgets.py`（190 行） | ① `from pyqtgraph.Qt import` → `from PyQt5 import QtCore, QtGui, QtWidgets`；② `QtGui.QShortcut` → `QtWidgets.QShortcut`（L95，PyQt5 规范位置）；③ 保留 bind_widget 类型探测顺序（**先 combobox 后 lineedit**，L202-213） |
| `gui/device_panel.py` | 现有 513 行 | 只读值列 + Set/Get 弹窗 → **行内编辑控件 + bind_widget + 回车提交 + 黄绿灯**（§3.4 逐块对照） |
| （可选）`gui/param_group.py` | SLM `ParamGroup.py` | 只搬 **CollapseBox.set_highlight 局部高亮协议**（L67-81），不搬整套 402 行 |

**协议要点**：任何带自定义 QSS 的容器必须实现 `set_highlight(qss)`（registry `_apply_style` 鸭子类型检测，t1 §5 风险 1）——否则黄绿指示会整块覆盖控件原样式。

### 3.2 读写桥接（黑盒纪律）

```python
# gui/param_binding.py（新增，~40 行）
def bind_device_param(reg, device, param, widget, kind, unit=None):
    reg.bind_widget(
        f"{device}.{param}",            # 全名规范：{device}.{param}，存档键天然唯一
        widget, kind=kind,
        read_fn=lambda: bridge.get(device, param, unit=unit),   # g1 §4.1
        write_fn=lambda v: bridge.set(device, param, v, unit=unit),
    )
```

- 每**设备一个 registry 实例**（32 个小型 registry 而非一个大 registry）：隔离失败域（t1 §5 风险 4），一台设备 bridge 异常不污染其他 18 台。
- 提交后动作：`registry.on_after_write(lambda: timeline_view.refresh())`（SLM `on_after_write(refresh_display)` 同款用法，g1 §1.4）→ **参数提交自动刷新波形预览**，P1-2 闭环。

### 3.3 两阶段提交状态机（含 ramp）

```
        ┌────────────┐  编辑(textChanged)  ┌──────────────┐
        │  无色      │ ──────────────────▶ │ 黄(dirty)     │ ← mark_touched（旧值取 _last_committed，回填不误报）
        │ (committed)│                     │ _pending 记录 │
        └────────────┘                     └──────┬───────┘
             ▲                                   │ 回车 / [提交本面板]
             │                                   ▼
             │                          commit_pending（先清黄再逐行 diff）
             │                     ┌──────────────┴──────────────┐
             │          bridge.set 成功                      bridge.set 抛异常
             │                     │                              │
             │                     ▼                              ▼
             │              ┌──────────────┐              ┌──────────────┐
             └──────────────┤ 绿(committed) │              │ 红(失败)      │ ← A 稿新增态（t1 风险 2）：
                            │ mark_updated  │              │ 重标色+记日志  │    commit 循环 catch 后标红，
                            └──────────────┘              └──────┬───────┘    错误并入 bridge.command_log
                                     ▲                          │ 再次编辑
                                     │                          ▼
                                     └────────── 回到黄(dirty) ◀─┘

    ramp 特例（Blue/Red EOM despacito 渐进调频，t5 §5.1）：
    [黄] --提交--> [黄+提交中（禁用再提交，防连点）] --ramp 完成信号--> [绿]
```

- **diff 语义保留**：`_values_differ` 相对容差 1e-9（L414-433）——只写确实改变的行，未变保持无色（g1 §1.1）。
- **回填顺序红线**：`load()` 必须"先记 `_last_committed` 再写控件"（L526-528）——不可"优化"该顺序，否则假 pending（t1 §5 风险 3）。
- **页级快捷**：合并页 `[全部提交]` = 逐面板 commit；`[回滚本页 dirty]` = discard_pending。独立页（AWG/VSG/时序）用各自编辑器的"应用"语义替代。

### 3.4 现有 DevicePanel 逐块改造对照（g1 §4.2 落地）

| 现有实现（t2/代码事实） | 改造后 |
|---|---|
| `_build_param_list`（L256-282）从 `_PARAM_META`+`_infer_active_params` 推断参数 | **不变**（规格驱动→参数清单），清单喂给 registry |
| 值列 = 只读 QTableWidgetItem（L231-233），`_on_set` 弹 QInputDialog（L385） | 值列 `setCellWidget` 放 scientific/combobox/checkbox，`bind_device_param` 绑定；**回车提交，所见即所得**（P1-2） |
| `_on_refresh` 全表 bridge.get 后 setText（L342） | 保留刷新按钮，回读走 `reg.load()`（无假触摸）；成功自动变绿 |
| `_on_get` 弹 QMessageBox（L428） | 并入行内回读（bridge.get → mark_updated） |
| `closeEvent` 关 bridge（L482） | 不变 |
| QTableWidgetItem 无 setStyleSheet → 高亮难题 | **全部走 cell widget**（自带 QWidget 可被 registry 高亮）；若保留 item 行，则给 registry 加唯一一处新代码："cell 高亮钩子"（item.setBackground） |

### 3.5 会话与存档（M5 ARTIQ 数据库化思想）

- `registry.collect()` → 存档 `{device}.{param}` 快照；`registry.load(data)` 恢复 → 时序配置可整体保存/回放。
- 每台设备面板 = 一个存档单元；仪器页"全部提交"前可自动 `collect()` 生成"提交前快照"（回滚到提交前状态）。

---

## 4. 时序控件（运行控制 + 进度 + 时序编辑）

### 4.1 运行控制条（新增组件 `gui/timing/TimingControlBar.py`）

```
┌─ TimingControlBar ─────────────────────────────────────────────────┐
│ [▶ 开始] [⏸ 暂停] [▶ 继续] [■ 停止]  │  Step 3/17                 │
│ 迭代 ▓▓▓▓▓▓▓░░░ 3/5    │  SL1 ▓▓▓░░ 5/20  SL2 ▓░░ 1/8            │
└───────────────────────────────────────────────────────────────────┘
```

- 信号接入（全部复用现有体系，t3 §5.1，**零侵入**）：
  - `scheduler._emit_update_SL(x)` → SL 进度条（复用 `CountIterations_Cheng.IterationsSL` 6 色条）
  - `executor.emit_iter_done()` → 迭代进度（复用 `IterationsControl.progressBarIterations`）
  - `emit_complete_SL()` → 全部完成
  - **停止** = `performMeasurement = False`（现有语义，scheduler L183/188/226 + executor L148/168 检查点）
- **暂停/继续 = 新增最小改动**（需用户确认后才动 scheduler，见 D4 附注）：软暂停方案——在 scheduler `_run_superloop` / executor `execute_once` 循环检查点注入 `pause_requested` 标志（t3 §5.2 路径 1），不碰 NI Task。
- 顶部操作区旧按钮（Write/Start/Stop/OKrestart）**保持原位不动**；TimingControlBar 是它们的"时序页内镜像 + 暂停增强"，两者通过同一 `ExpControl.performMeasurement` 状态联动（防止顶部 Stop 与页内 Stop 不同步）。
- 数据流：`GUI 按钮 → scheduler/executor 标志 → 线程检查点 → 信号 → 进度条/图刷新`（全走 Qt signal/slot，跨线程安全，t3 §7.3 风险 3 用 `QMetaObject.invokeMethod` 或 Qt 信号）。

### 4.2 时序编辑（P3 保留 + P2 增强）

- **旧 DAO Control DO/AO 表编辑器原样保留**（t2 §2：24 DO × 21 step 点击染色表 + 8 AO 双击编辑，Excel 风格）——这是用户最深的肌肉记忆（P3-4 红线），**不得改成别的交互范式**。
- 在其下方加 **TTL 实时预览**（§5）：编辑表格 → timeline 图即时重绘（`on_after_write` 联动或表格 change 信号联动），形成"改表→看图"闭环（P2-1）。
- PulseStreamer 面板（旧 Schlag Box：analog_control_1/2 + digital_control，t2 §8）并入时序页右侧或下方子区，与 DAO 表并列——**合并与否为决策点 U4**。
- 序列数据流：`DAO 表数组(timeInstructionDO/AO) → Write → scheduler/executor → NI_DAQ/PulseStreamer`（保持旧链路，仅加 GUI 侧旁路订阅 TimelineRecorder 用于显示，t3 §6.4）。

---

## 5. 辅助显示图（TTL / IQ / timeline，g3 技术选型落地）

### 5.1 技术栈：pyqtgraph（决策点 U2，默认推荐）

| 对比（t3 §3） | matplotlib（现状） | **pyqtgraph（推荐）** |
|---|---|---|
| 40 万点渲染 | 慢，整体重绘 | ✅ 百万点级，`setData()` 局部更新 |
| 实时刷新 | ❌ | ✅ 60fps 推送 |
| TTL 阶梯图 | plt.step | `stepMode=True` 一行配置 |
| IQ 双通道 | 双轴繁琐 | 多曲线 + 双 Y 轴 |
| 依赖 | 已有 | **需新增 `pip install pyqtgraph`**（实验室生态标配） |
| 现有代码 | DelayGenratorWindow 已嵌入（L148-154） | 可保留旧图做兜底 |

### 5.2 组件清单（新包 `gui/waveform/`，t3 §6.2）

| 组件 | 职责 | 关键实现 |
|---|---|---|
| `TimelinePlot` | 核心 PlotWidget 封装 | `set_timeline(time_us, do_data, ao_data, step_boundaries)` 批量更新；`set_channel_visible(ch, bool)` |
| `DODisplay` | TTL 24 通道 | stepMode=True + connect='finite'；按通道垂直偏移叠加（t3 §4.1）；通道 CheckBox 勾选 |
| `IQDisplay` | I/Q 双通道 | **双 Y 轴**（左 I 右 Q，t3 §4.2 方案 1）；AO 时间对齐（每 2 DO tick 1 AO sample） |
| `StepBoundaryLayer` | step 边界标注 | `pg.InfiniteLine(pos=边界, angle=90, pen=红虚线)`；边界 = `cumsum(sample_per_step_table_do)` |
| `TimelineControlBar` | 运行控制（§4.1） | 信号接入 scheduler/executor |

- **数据源三态**（t3 §7.2 阶段化）：① 离线 CSV（`tools/timeline_analyzer.py` 流式解析改造为 generator）；② sim 实时（`PyDAQmx_fake.TimelineRecorder` → 订阅 → Qt 信号推送）；③ HW（同 ② 数据通道，仅数据源换真 NI）。
- **40 万点内存**：`np.memmap` 映射 CSV 分段读取，不一次全载（t3 §7.3 风险 2）。
- **布局落位**：时序页下方（TTL+AO 主图，P2-1 红线）；VSG 页 IQ 预览（P2-5）；AWG 页波形预览；延时页保留旧 matplotlib 图（或二期迁 pyqtgraph，见 D2）；电极页 3D 热力图用 matplotlib（静态数据，无实时需求，mpl 够用且免新依赖面）。

### 5.3 电极热力图（P2-2 招牌，静态 matplotlib 即可）

```
      V001(0,0,1) ●──● V011(0,1,1)
     /            /│
  V000 ●──● V010 ●  ● V111(1,1,1)    ← 8 顶点立方体点阵，颜色=电压幅值
     │        │  /
  V100 ●──● V110 ●                    红=正 蓝=负 灰=离线
  单击节点 → 选中电极 → 右侧详情面板（voltage/offset + 提交按钮）
```

---

## 6. 状态总览（32 台状态灯，原则 1 直接耦合）

### 6.1 总览页卡片网格

```
┌────────────────────────────────────────────────────────────────────┐
│ 总览  [全部|EOM|MW|RF-AOM|电极|波形|延时|时序]  12 connected · 2 sim · 18 offline │
│ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌─────────────┐    │
│ │ BlueEOM  🟢 │ │ RedEOM   🔴 │ │ MWGenerator_1 🟢│ │ V000     🟢 │    │
│ │ 192.168.1.19 │ │ 192.168.1.45 │ │ GPIB::23     │ │ 电极        │    │
│ │ freq=428MHz  │ │ 连接失败     │ │ freq=6.8GHz  │ │ 1.25 V      │    │
│ └─────────────┘ └─────────────┘ └─────────────┘ └─────────────┘    │
│ ...（4 列 × 8 行，QScrollArea）                                       │
│ 单击卡片→跳转所属页并展开面板 ｜ 双击→浮动 DevicePanel 窗口（Qudi M2）    │
│ [网格视图 | 表格视图] ← P3 退出路径                                     │
└────────────────────────────────────────────────────────────────────┘
```

- **状态灯颜色分级**：🟢 connected+ready / 🟡 warning / 🔴 disconnected / ⚪ offline / 🔵 sim-only。
- **P1-1 红线落实（数据流）**：`device.status.connected → indicator.setColor()`——状态灯**只读 bridge 状态源**，中间禁止业务层转发/二次计算；卡片摘要值 = 最近一次 `bridge.get` 的缓存（DeviceWindow 现有 2s 自动刷新节奏复用，t2 §10）。
- 复用现有 `gui/device_window.py`（QTableWidget 32 行表）为**表格视图**，新增卡片网格为默认视图——旧表不删，切换即 P3 退出路径（t4 边界规则 4）。
- 双击卡片 → 浮动 `DevicePanel`（Qudi 独立窗口模式 M2），可多开。

### 6.2 状态指示的全局统一

- 每个设备面板头、总览卡片、时序页设备行——**三处状态灯同一数据源**（bridge state 单点，P1-3 禁止隐藏中继变量）。
- 错误指示：总览卡片红/黄 + 面板行级红 + `bridge.command_log` 命令留痕（DeviceWindow 已有"最近命令/错误"列，t2 §10，升级为可展开日志，agenda §2.3）。

---

## 7. 三原则对照表（逐部分落实方式）

| 方案部分 | P1 所见即所得 | P2 创造性图形 | P3 保守还原 |
|---|---|---|---|
| 顶部操作区 | 原样保留、状态直驱 | — | ✅ 零改动（P3 红线区） |
| 总览卡片网格 | 状态灯直连 bridge（P1-1 红线） | 卡片网格一眼扫全（P2-4 红线） | 保留表格视图切换（P3-5）；设备名原样（P3-1 红线） |
| 仪器设备面板流 | 行内编辑回车即提交（P1-2）；无 proxy（P1-3 红线）；一操作一效果（P1-5） | — | configInstru 顺序分区（P3-2）；paramInstru 默认值继承（P3-3 红线） |
| 两阶段提交黄绿 | 状态灯=参数状态直接映射 | 颜色编码零门槛 | 与旧版"改了参数点 OK"习惯渐进兼容 |
| 电极热力图 | — | 3D 点阵电压着色（P2-2） | Vx/Vy/Vz 命名原样（P3-1） |
| AWG/VSG 内嵌 | 预览随参数即时更新 | 波形/IQ 预览（P2-5） | 独立窗口按钮保留（P3-5 退出路径） |
| 时序页 | 改表即看图闭环 | TTL 时序图（P2-1 红线）+ step 边界 | DAO 表编辑器原样（P3-4）；Schlag 并入可退回（D4） |
| 运行控制 | 按钮→线程标志→进度条全程信号直连 | 进度条+step 高亮 | 顶部 Start/Stop 原位不动 |
| sim 模式 | 命令绿/红行（P2-3） | 波形预览即"试操作"视觉确认 | 窗口标题 SIM 前缀防误操作 |
| Loops/Calibrations | — | — | 原样保留 |

**红线自检**（违反即不合格，t4 §1）：P1-1（状态灯直驱）✅、P1-3（无 proxy）✅、P2-1（时序可视化）✅、P2-4（总览页）✅、P3-1（不改名）✅、P3-3（默认值继承）✅。

---

## 8. 实施阶段划分（P1→P4，每步可回退）

> 原则：**sim 先行、门禁验收**；每阶段产出都可独立在 sim 模式端到端验证，不做一次性大爆炸。

### P1 参数管理基础设施（基础，~1 周级）
- **交付**：
  - `gui/param_registry.py`（SLM 移植，删业务段）+ `gui/param_widgets.py`（PyQt5 直连）+ `gui/param_binding.py`（bridge 桥接）
  - `gui/device_panel.py` 行内编辑改造（scientific/combobox/checkbox + 黄绿 + 面板提交/回滚）
  - 单元测试：registry 两阶段提交状态机（黄→绿/红）、load 回填无假触摸、collect/load 往返
- **验收门禁**：pytest + pytest-qt 模拟用户操作，sim 下任意设备"编辑→回车→黄→绿"链路通过；提交失败（fake 设备抛错）显示红态。
- **回退点**：不动主窗口，DevicePanel 独立可用。

### P2 设备面板与总览（~1-2 周级）
- **交付**：
  - 总览卡片网格（复用 device_window 数据层，新增卡片视图 + 族筛选 + 网格/表格切换）
  - 仪器合并页（19 面板 2 列网格 + configInstru 顺序 + 页级全部提交/回滚）
  - 电极页（3 基座 + 8 电极矩阵 + 3D 热力图）；AWG/VSG/延时页（内嵌预览 + 独立窗口按钮）
- **验收门禁**：32 台设备全可编辑；仪器页顺序与 configInstru 逐行比对通过（脚本断言）；电极热力图 hover 显示 Vijk。
- **回退点**：总览/仪器页可单独开关（配置项），旧 Devices 表仍在。

### P3 时序与波形（核心价值，~2 周级）
- **交付**：
  - `gui/waveform/` 包（TimelinePlot/DODisplay/IQDisplay/StepBoundaryLayer）
  - 时序页（旧 DAO 表 + PulseStreamer 面板 + TimingControlBar + TTL 实时图）
  - sim 实时数据通道（TimelineRecorder → Qt 信号 → 图）；暂停/继续（软暂停，scheduler 最小改动）
- **验收门禁**：sim 跑完整实验：进度条、step 计数、TTL 阶梯图（step 边界虚线）、IO 波形全部实时更新；暂停→继续→停止行为正确。
- **回退点**：时序页不加载时旧 DAO tab 逻辑不受影响。

### P4 整合与打磨（~1 周级）
- **交付**：9 tab 全通（Loops/Calibrations 原样嵌入）；sim/HW 双模式切换；命令日志面板；SIM 前缀；深色主题（可选）；缺口设备扩展（registry 32 条 → 电极展开 39 控制点，+7 缺口设备 → 46 适配器版口径，§9 U5）；性能（memmap、降采样）。
- **验收门禁**：全流程 sim 端到端（写→启动→迭代→停止）；HW 模式冒烟（bridge 真机 2-3 台）；三原则红线自检清单全绿。

---

## 9. 需要用户拍板的决策点（给 t8 评审的核心输入）

> 决策点编号 U1-U6（与 §0 的"总决策 D0-D9"相互独立；D 是方案内部决策，U 是需用户拍板项）。

| # | 决策点 | 选项 | A 稿建议 |
|---|--------|------|---------|
| **U1** | **总览页位置** | A. 总览置顶（状态优先）／ B. 保持旧版 Devices 末位（位置优先） | **A**（开机一眼扫全，P2-4 字面要求）；若用户肌肉记忆强烈可退回 B |
| **U2** | **波形引擎** | A. **pyqtgraph**（新依赖，性能/生态最佳）／ B. matplotlib（零新依赖，40 万点卡顿） | **A**（t3 结论），旧 mpl 图保留兜底；电极热力图仍用 mpl（静态） |
| **U3** | **黄绿指示覆盖范围** | A. 全设备统一（32 台全部行内编辑+两阶段提交）／ B. 仅仪器/电极页，M/L 档编辑器保持各自"应用"语义 | **A 统一**（同一状态语言，学习成本最低）；L 档编辑器内部保留"应用"按钮但复用 registry 提交 |
| **U4** | **时序页合并** | A. DAO Control + Schlag Box 合并为一页（本稿主张）／ B. 保持两个 tab | **A**（两编辑器共享同一 timeline 图与运行控制条，价值最高）；若用户不习惯可退回 B |
| U5（次级） | 缺口设备（registry 32 条 → 电极展开 39 控制点，+7：AWG_electrodes 1 条 → 8 电极；适配器层另有 7 个 registry 外缺口设备 → 潜在控制面 46，适配器版口径） | 首版只呈现 registry 32 台 vs 一并扩展 7 缺口 | 首版 32 台，预留扩展 |
| U6（次级） | sim 下"时序页运行控制"是否开放暂停/继续（agenda §4.3） | 开放（演练价值）vs 仅开始/停止 | 开放（软暂停改动极小） |

> 注：U1/U4 属"组织形态"决策，决定施工量盘子；U2/U3 属"技术/交互"决策，决定依赖与统一性。t8 评审建议先定 U1/U4，再定 U2/U3。

---

## 10. 给 t8 评审的消费接口

| 交付物 | 位置 |
|---|---|
| 9-tab 同构映射 + 三区骨架 | §1.1/§1.2 |
| 各页设备清单与控件形态 | §2.1/§1.3 |
| 两阶段提交状态机（含 ramp 与红态） | §3.3 |
| 波形组件清单与技术选型依据 | §5 |
| 三原则对照 + 红线自检 | §7 |
| 实施四阶段与门禁 | §8 |
| **6 个决策点（4 主 2 次）** | §9 |
| 布局压力测试点 | 仪器页 38 行→2 列网格（§2.3）；时序页 3 区高度预算 |

**与 B 稿（t7）的差异轴（供 t8 对照）**：①总览置顶 vs 顺序保留；②波形 pyqtgraph vs 保守 mpl；③仪器页 2 列网格面板流 vs 族折叠/次级 tab；④sim 全真化 vs 空壳起步；⑤时序页合并 vs 分页。

---

## 附：本稿引用的关键事实源

- t2 `gui_legacy_inventory.md`：顶部栏控件（§1）、DAO 表结构（§2）、configInstru 32 key 权威映射（§13）、布局惯例（§14）
- t1 `gui_slm_dependency_audit.md`：registry 移植面（§3）、DevicePanel 改造对照（§4.2）、10 项风险（§5）
- t3 `gui_waveform_tech_audit.md`：技术对比（§3）、TTL/IQ 实现要点（§4）、信号接入（§5）、组件结构（§6）
- t4 `gui_design_principles.md`：三原则检查项与红线（§1）、7 模式（§2）、边界规则（§4）
- t5 `gui_device_parameter_scale.md` + 适配器版：六档分类、分页规则、9-tab 表、控制点口径（§2-§5）
- ⚠️ **统计口径**：本稿数字以 t5 修正版（2026-08-26，t9 修正）为准——≤2 参 **22 台（69%）**、≤5 参 **24 台（75%）**、仪器合并页 **19 台 ~38 行**（EOM×4 + MW×3 + RF/AOM×11 + FreezingPulse）、VSG 设备名 **VSG_RohdeSchwarz_SMM100A**；registry 32 条 → 电极展开 39 控制点（+7：AWG_electrodes 1 条 → 8 电极）；适配器层另有 7 个 registry 外缺口设备 → 潜在控制面 46（适配器版 §1.4 口径，与主版 39 口径并存，不混用）。

*本稿为设计方案文档，未修改任何源代码。*
