# Controller 新版 GUI 总方案 B 稿 — 保守渐进视角

> 视角：桥接工程师（minimax27-g1）  
> 定位：与 A 稿（chenlab-flash，主力创新重构视角）互补，**保守渐进 + 可靠性优先**  
> 原则来源：用户原则 3「照顾旧版用户习惯」为第一优先；原则 2「创造性图形」作为可选项标注  
> 事实基础：t1–t5 调研文档（gui_slm_dependency_audit / gui_legacy_inventory / gui_waveform_tech_audit / gui_design_principles / gui_device_param_scale）  
> 状态：只读方案，未改代码  

---

## 目录

1. [核心理念：最小侵入渐进增强](#1-核心理念最小侵入渐进增强)
2. [Tab 结构：保持 9-tab 同构，增强优先于重组](#2-tab-结构保持-9-tab-同构增强优先于重组)
3. [参数状态管理：SLM 两阶段提交的保守注入](#3-参数状态管理slm-两阶段提交的保守注入)
4. [时序/波形：最少工作量接入方案](#4-时序波形最少工作量接入方案)
5. [各 Tab 增强路线图](#5-各-tab-增强路线图)
6. [风险分级与实施优先级](#6-风险分级与实施优先级)
7. [与 A 稿分歧点对比表](#7-与-a-稿分歧点对比表)
8. [需要用户拍板的决策点](#8-需要用户拍板的决策点)

---

## 1. 核心理念：最小侵入渐进增强

### 1.1 B 稿核心主张

**A 稿可能假设**：推翻现有 9-tab 布局，以设备族为单位重组页面，引入新导航结构。  
**B 稿主张**：现有 9-tab 布局是经过多年实验验证的用户习惯锚点，**增强优于重组**。每个 Tab 独立演进，保留原 Tab 位置、命名、打开顺序不变。

### 1.2 三层增强策略

```
Layer 1（可立即做，风险低）：
  在现有 Tab 内部嵌入新控件（状态灯、参数高亮、静态预览图）
  → 零破坏，零布局调整

Layer 2（需 sim 验证，用户可选择）：
  将弹窗编辑升级为行内编辑 + 黄绿指示
  → 交互变化，但参数意义和位置不变

Layer 3（需用户明确同意）：
  新增 Tab（如 Devices 总览）、新技术栈（pyqtgraph）、新组件
  → 有成本，用户需拍板
```

### 1.3 现有代码"不可动"清单（P3 红线）

基于 `gui_legacy_inventory.md` §14：

| 不可动项 | 理由 | 位置 |
|---------|------|------|
| `ExpControl` 的 9 个 tab 顺序 | 用户习惯锚点（P3-1） | `main/ControlExp_v20.py` L1250–1268 |
| 所有设备名称字符串 | `BlueEOM`、`V000`、`MWGenerator_1` 不可改 | `bridge/_migrate.py` L50–148 |
| `controlIterations` 组件结构 | 迭代进度 UI，用户熟悉 | `gui/common/CountIterations_Cheng.py` L26–81 |
| `DOPanel` 的 24×21 表格布局 | DO 时序编辑核心区 | `gui/dao/DOPanel_1.py` L109 |
| `paramInstru` 的 `ComboInstru` 参数名列表 | 59 种仪器类型名，configInstru 绑定 | `WindowAddInstruments8_kj1_withelectrode.py` L166–225 |
| `OKrestartButton` 的复合行为 | "OK loops + Stop + Write all + Start" | `main/ControlExp_v20.py` L1186 |

---

## 2. Tab 结构：保持 9-tab 同构，增强优先于重组

### 2.1 Tab 现状与 B 稿定位

| Tab 索引 | 名称 | 现状 | B 稿动作 |
|---------|------|------|---------|
| 0 | DAO Control | ✅ sim 已启用，核心表 | **Layer 1**：嵌入 matplotlib 时序预览图（复用 `verifier/plot.py` 工具函数） |
| 1 | Delay Generator | ✅ sim 已启用，matplotlib 波形 | **Layer 1**：现有 matplotlib 波形保留，新增"参数提交高亮" |
| 2 | Instruments | ❌ sim 注释掉 | **Layer 2**：设备参数行内编辑 + SLM 黄绿指示 |
| 3 | Loops | ❌ sim 注释掉 | **Layer 2**：参数行保留，SL 进度条复用 `CountIterations_Cheng` |
| 4 | AWG | ❌ 独立窗口，sim 注释掉 | **Layer 3**：独立窗口保持，新增波形预览嵌入 |
| 5 | VSG | ❌ 独立窗口，sim 注释掉 | **Layer 3**：独立窗口保持 |
| 6 | Schlag Box | ❌ 独立窗口 | **Layer 3**：独立窗口保持，新增时序图标注 |
| 7 | Calibrations | ❌ sim 注释掉 | **Layer 2**：文件夹管理 UI 不变，连接状态灯增强 |
| 8 | Devices | ✅ sim 专用总览 | **Layer 1→3**：设备状态卡片（32 台网格），复用现有 `device_panel.py` |
| 新增 | **设备总览页** | 无 | **Layer 3**（作为 Devices Tab 的替代升级，需用户拍板） |

### 2.2 关键决策：Devices Tab vs 新增总览页

**A 稿可能**（t6 推测）：将"设备总览"作为新 Tab 或 Dock widget 置顶。  
**B 稿立场**：

```
优先方案：复用现有 Devices Tab（tab 8）改造
  → 现有 DeviceOverviewWindow（gui/device_window.py）已实现 sim 模式设备状态
  → 增强为网格卡片视图，替代现有列表视图
  → Tab 数量不变，用户零学习成本

备选方案（需要用户拍板）：
  → 在 tab 栏最左侧新增"总览" tab，Devices 改为"设备详情"
  → 理由：32 台设备全览价值高，单独 tab 可优先展示
  → 风险：增加了 tab 数量，部分用户可能习惯现有 tab 序
```

---

## 3. 参数状态管理：SLM 两阶段提交的保守注入

### 3.1 注入策略：DevicePanel 先改，其他 Tab 渐进

**来源依据**：`gui_slm_dependency_audit.md` §4（Controller 适配建议）

```
改造范围（从小到大）：
  gui/device_panel.py（已有 DevicePanel，Layer 1 起点）
  → gui/windows/AddInstrumentsWindow（Layer 2）
  → gui/windows/AddLoopsWindow（Layer 2）
  → gui/windows/CalibrationWindow（Layer 2）
```

### 3.2 DevicePanel 改造方案（最优先，风险最低）

**现状**（`gui/device_panel.py`）：
- 参数以只读 `QTableWidgetItem` 展示
- 写值：`_on_set` 弹 `QInputDialog`（对话框确认）

**B 稿改造**（Layer 1→2）：

```
Step 1（Layer 1，可立即做）：
  → 在 DevicePanel header 增加"提交状态灯"列
  → 状态：灰（未修改）/ 黄（已触摸未提交）/ 绿（已提交） / 红（提交失败）
  → 复用 SLM registry 的 _apply_style qss：QPushButton "提交当前设备"/"放弃变更"

Step 2（Layer 2，需 sim 验证）：
  → 行内编辑：只读值列 → 可编辑控件（QLineEdit/QComboBox）
  → 回车 → mark_touched（黄） → 自动 commit_pending（绿）
  → QInputDialog 取消，改为直接行内编辑 + 黄绿高亮
  → 改造文件：gui/device_panel.py（具体改动点见 §3.3）

Step 3（Layer 3，备选）：
  → 全面接入 registry 的 bind_widget 工厂
  → 参数从 DeviceSpec 驱动自动生成行控件
  → 目前 DevicePanel 已部分实现 spec-driven（_PARAM_META），registry 仅为状态管理增强
```

### 3.3 DevicePanel 逐块改造对照

**来源**：`gui_slm_dependency_audit.md` §4.2（行号引用 DevicePanel）

| 现状 | B 稿改动 | 侵入程度 |
|------|---------|---------|
| `_build_param_list`（L256–282）从 `_PARAM_META` 推断参数 | **不变**，参数清单来源不变 | 零 |
| 值列 = `QTableWidgetItem` 只读（L231–233） | **改为 `setCellWidget` 行内编辑控件** | 低 |
| `_on_set` 弹 `QInputDialog`（L396–404） | **改为行内编辑 → 回车提交** | 低 |
| `_on_refresh` 全表 `bridge.get` 后 `setText`（L342–383） | **改为 `reg.load()`（先记 `_last_committed` 再写控件）** | 低 |
| `_parse_value`（L470–480） | **由 registry 的 kind 自动读写替代** | 低 |

**高亮协议实现**（B 稿特有，与 SLM 原文一致）：
```python
# gui/device_panel.py 改造点
from gui.param_registry import ParamRegistry  # 新增

self._registry = ParamRegistry()

# 设备参数绑定（f'{device}.{param}' 格式，来源 gui_slm_dependency_audit.md §4.1）
for param, meta in self._PARAM_META.items():
    read_fn = lambda p=param: self._bridge.get(device, p)
    write_fn = lambda v, p=param: self._bridge.set(device, p, v)
    self._registry.bind_widget(
        f'{device}.{param}', widget, kind=meta['kind'],
        read_fn=read_fn, write_fn=write_fn
    )
```

### 3.4 黄绿指示灯的适用范围（B 稿明确边界）

**B 稿适用范围（保守）**：

| 组件 | 黄绿指示 | 理由 |
|------|---------|------|
| `device_panel.py` 的设备参数行 | ✅ **做** | 用户明确需要"所见即所得"（P1-2），设备参数是最核心编辑对象 |
| `WindowAddInstruments` 的仪器行 | ✅ **做** | 同上，仪器参数高频修改 |
| `WindowAddLoops` 的 SL 行 | ⚠️ **可选** | SL 参数扫描有批量性质，黄绿可能导致频繁闪烁 |
| `DOPanel` 的 DO 状态块 | ❌ **不做** | DO/AO 是实时时序编辑，黄绿语义与状态块不符（已有颜色块区分） |
| `DelayGenratorWindow` 的延时格 | ⚠️ **可选** | 延时值低频修改，可做但非核心 |
| `CalibrationWindow` 的文件夹行 | ❌ **不做** | 文件夹管理 UI，黄绿增加复杂度 |

**与 A 稿可能的分歧**：A 稿可能主张在所有参数控件上统一应用黄绿指示；B 稿认为应区分编辑频率——高频编辑（DO/AO）不需要黄绿，低频编辑（仪器参数）才需要。

---

## 4. 时序/波形：最少工作量接入方案

### 4.1 三阶段接入路径

**来源**：`gui_waveform_tech_audit.md` §7.2

**B 稿选择：优先 Layer 1（matplotlib 嵌入），不强制立即引入 pyqtgraph**

```
Layer 1（可立即做）：
  复用现有 matplotlib FigureCanvas 嵌入
  → 在 DAO Control Tab 新增一个 matplotlib figure（静态预览）
  → 数据来源：verifier/plot.py 的 _step_xy() + dump_csv() 工具函数
  → 40 万点离线条图，无需实时刷新
  → 工作量：约 50 行代码（参考 WindowDelayGenerator_v2_Cheng.py L148–236）

Layer 2（sim 验证后引入）：
  将 matplotlib 替换为 pyqtgraph PlotWidget
  → 理由：40 万点实时刷新性能（gui_waveform_tech_audit.md §3.2 推荐）
  → 新增依赖：pip install pyqtgraph
  → 工作量：约 100 行（TODODisplay + TimelinePlot 组件）
  → **需要用户拍板**：是否接受 pyqtgraph 依赖

Layer 3（用户明确同意）：
  实时时序监控（TimelineRecorder 推送 + GUI setData()）
  → 对接 scheduler._emit_update_SL（gui_waveform_tech_audit.md §5.1）
  → 暂停/继续/停止控制按钮（复用 performMeasurement = False）
  → **需要用户拍板**：是否需要实时刷新，还是离线条图已足够
```

### 4.2 Timeline 图嵌入 DAO Control Tab（Layer 1 实现）

**现状**：`DAO Control` Tab 只有 DOPanel + AOPanel，无图形预览。  
**B 稿 Layer 1**：在 DOPanel/AOPanel 下方嵌入 matplotlib FigureCanvas。

```python
# gui/dao/DAOControl_1.py 改造（Layer 1，50 行）
# 在 DOPanel + AOPanel 之后，QVBoxLayout 增加一行：

from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from verifier.plot import _step_xy, _DO_LABELS, _AO_LABELS

# 新增方法
def _build_timeline_preview(self):
    """显示当前 timeInstructionDO/AO 的离线条图（Layer 1）"""
    self.preview_fig = plt.figure(figsize=(14, 4), facecolor='white')
    self.preview_canvas = FigureCanvas(self.preview_fig)
    # 参考 verifier/plot.py L74–137 的阶梯图布局
    # DO: step diagram; AO: line plot
    self.sublayoutPanel.addWidget(self.preview_canvas)
    self._update_preview()

def _update_preview(self):
    """当 timeInstructionDO/AO 变化时重绘（按钮触发）"""
    # 复用 verifier/plot.py 的 _step_xy + plt.step
    # 工作量极低，直接搬用
```

### 4.3 IQ 波形显示（Layer 3，保守处理）

**B 稿立场**：IQ 波形（ao_0~ao_7）先复用 Layer 1 matplotlib AO 子图展示，pyqtgraph 作为 Layer 2/3 备选。  
**理由**：AO 通道数量少（8 路），matplotlib 在这个量级下性能足够。

```
争议点（A/B 稿分歧）：
  A 稿可能：直接上 pyqtgraph + 双 Y 轴 + 实时刷新
  B 稿：matplotlib 先保证能用，pyqtgraph 按需升级
```

### 4.4 时序控件接入（Layer 2）

**接入点清单**（来源：`gui_waveform_tech_audit.md` §5.1–5.3）：

| 控件 | 接入方式 | 现有代码位置 |
|------|---------|------------|
| SL 进度 | 复用 `CountIterationsSL`（已有 progressBarSL[]） | `gui/common/CountIterations_Cheng.py` L83 |
| 迭代进度 | 复用 `controlIterations.progressBarIterations`（已有） | `gui/common/CountIterations_Cheng.py` L26 |
| 停止按钮 | `performMeasurement = False` | `main/ControlExp_v20.py` L3249 |
| 暂停/继续 | ❌ **暂不实现**（当前架构无 pause，需架构改动，用户拍板） | — |
| 就绪状态 | 复用 `isreadylabel`（已有红/绿） | `main/ControlExp_v20.py` L1198 |

**B 稿不实现暂停/继续的原因**：  
- 当前 `scheduler._run_superloop()` 和 `executor.execute_once()` 无 pause 检查点（L183/L188/L226/scheduler；L148 executor）  
- 实现软暂停需注入 `pause_requested` 标志，改动涉及 executor/scheduler 两个核心模块  
- 风险：影响实验确定性，用户需明确同意  

---

## 5. 各 Tab 增强路线图

### 5.1 Tab 0 — DAO Control（✅ 已有）

```
Layer 1（立即做）：
  + 新增 matplotlib 时序预览图（self._build_timeline_preview）
  + DO 阶梯图（A/D taskDO1 16ch + taskDO2 8ch）
  + AO 折线图（8 ch）
  + 复用 _DO_LABELS/_AO_LABELS（verifier/plot.py L33–43）
  + "预览更新"按钮（编辑 DO/AO 后手动刷新）

Layer 2（sim 验证后）：
  + pyqtgraph 替换 matplotlib（性能提升）
  + step boundary 垂直虚线（pg.InfiniteLine）
  → 数据来源：expected.sample_per_step_table_do（verifier/assert_timeline.py L246）
```

### 5.2 Tab 1 — Delay Generator（✅ 已有）

```
Layer 1（立即做）：
  + 黄绿指示注入（paramDG 编辑后黄/绿）
  + 复用现有 matplotlib 波形（不变）
  → 参考 gui_slm_dependency_audit.md §3.2 的 scientific()/lineedit 控件

Layer 2（sim 验证后）：
  + pyqtgraph 替换 matplotlib（可选）
```

### 5.3 Tab 2 — Instruments（❌ sim 注释掉）

```
Layer 1（立即做）：
  + 启用 sim 模式（取消 main/ControlExp_v20.py L1273 注释）
  + DevicePanel 行内编辑 + 黄绿指示（核心改造）
  → 参数来自 bridge/_migrate.py L50–148 的 32 key

Layer 2（sim 验证后）：
  + registry.bind_widget 批量绑定（gui_slm_dependency_audit.md §4.1）
  + scientific() 控件替代 QLineEdit（科学计数显示）
```

### 5.4 Tab 3 — Loops（❌ sim 注释掉）

```
Layer 1（立即做）：
  + 启用 sim 模式（取消 L1274 注释）
  + SL 进度条（CountIterationsSL，已实现）
  → 参考 gui/common/CountIterations_Cheng.py L83–140

Layer 2（sim 验证后）：
  + SL 参数行黄绿指示（可选，非核心）
```

### 5.5 Tab 4/5 — AWG/VSG（❌ 独立窗口）

```
策略：独立窗口模式不变，不强制嵌入 Tab
Layer 1（立即做）：
  + 启用 sim 模式（取消 L1275–1276 注释）
  + 新增波形预览图（matplotlib，Layer 1）
  → 参考 devices/adapters/awg.py L396 的 upload_waveform 接口
  → 预览数据来自 sim 生成的波形数组

Layer 3（用户同意）：
  + pyqtgraph 替换 matplotlib（双 Y 轴 IQ 波形）
```

### 5.6 Tab 8 — Devices（✅ sim 专用）

```
Layer 1（立即做）：
  + 设备状态卡片网格（4×8 或 6×6 布局）
  + 连接状态灯（绿/红/灰，来源 gui_design_principles.md M1）
  + 关键参数摘要（每个卡片一行 freq/power）
  → 参考 gui/device_window.py 已有结构改造

Layer 2（sim 验证后）：
  + 单击卡片 → 展开 DevicePanel（已有 device_panel.py）
  + 回读值实时刷新

Layer 3（用户同意）：
  + 新增"总览"Tab 替代当前 Devices Tab
  → 需要用户拍板（见 §8）
```

---

## 6. 风险分级与实施优先级

### 6.1 可立即做（Layer 1，风险低）

| 改造项 | 风险 | 理由 |
|--------|------|------|
| DAO Control 新增 matplotlib 预览 | **低** | 仅新增，不改现有 DOPanel/AOPanel |
| Devices Tab → 网格卡片视图 | **低** | 同一 Tab，布局调整，不改逻辑 |
| 启用 sim 模式（取消 L1273–1278 注释） | **低** | 已有 sim 代码，解除注释 |
| 延时发生器黄绿指示 | **低** | 仅 paramDG 编辑控件，不动核心逻辑 |
| DevicePanel header 状态灯 | **低** | 仅添加 QLabel，不改数据流 |

### 6.2 需 sim 验证（Layer 2，中等风险）

| 改造项 | 风险 | 缓解措施 |
|--------|------|---------|
| DevicePanel 行内编辑 + 回车提交 | **中** | 先在 sim 模式验证；保留 QInputDialog 作为 fallback |
| registry.bind_widget 批量绑定 | **中** | gui_slm_dependency_audit.md §5 风险 1-9 逐一检查 |
| pyqtgraph 替换 matplotlib | **中** | 先保留 matplotlib 作为备选；pyqtgraph 依赖需目标机验证 |

### 6.3 需用户明确同意（Layer 3，高风险）

| 改造项 | 风险 | 用户决策点 |
|--------|------|----------|
| 暂停/继续功能（pause_requested） | **高** | 是否需要？当前 stop 够用吗？ |
| pyqtgraph 新依赖引入 | **中** | 目标机网络环境是否可 pip install？ |
| Devices Tab → 新增"总览"Tab | **中** | 是否接受 tab 数量变化？ |
| AWG/VSG 独立窗口改为 Dock | **高** | 用户是否需要自由拼接屏幕？ |

---

## 7. 与 A 稿分歧点对比表

| 维度 | A 稿（主力创新视角） | B 稿（保守渐进视角） | 分歧理由 |
|------|--------------------|--------------------|---------|
| **Tab 重组** | 主张设备族分组重组 tab | 保持 9-tab 不变，增强优先 | B 稿：P3-1/P3-5 要求保留旧习惯 |
| **时序可视化引擎** | pyqtgraph（推荐，从 Layer 1 引入） | matplotlib 先上，pyqtgraph 按需升级 | B 稿：matplotlib 已验证，pyqtgraph 新依赖需验证 |
| **黄绿指示范围** | 全部参数控件统一应用 | 仅低频编辑控件（设备参数、仪器），DO/AO 不做 | B 稿：高频编辑控件黄绿导致频繁闪烁 |
| **暂停/继续** | 实现（Layer 2） | Layer 3，需用户拍板 | B 稿：涉及 scheduler/executor 架构改动，高风险 |
| **AWG/VSG Dock 布局** | 可能引入 Dock 布局（M2 借鉴） | 保持独立窗口（M2 是可选项非必须） | B 稿：独立窗口已有 8 个子窗口，dock 引入不确定性 |
| **新 Tab vs 复用 Devices** | 可能新增"总览"Tab | 复用 Devices Tab 改造 | B 稿：Tab 数量变化属于 P3 高风险改动 |
| **设备状态卡片** | 32 台网格卡片（必须，P2-4） | 32 台网格卡片（Layer 1 必须，P2-4 一致） | **无分歧** |
| **参数状态管理** | registry.bind_widget 全面接入 | DevicePanel 先改，其他渐进 | B 稿：registry 全量接入风险（§5 风险 1-10），渐进降低风险 |

---

## 8. 需要用户拍板的决策点

| # | 决策问题 | A/B 稿倾向 | 用户选择 |
|---|---------|----------|---------|
| **D1** | 是否接受 pyqtgraph 新依赖？目标机能否 pip install？ | B 稿：先用 matplotlib，按需升级 | □ 接受 pyqtgraph □ 先用 matplotlib |
| **D2** | Devices Tab → 是否拆分/新增"总览"Tab？ | B 稿：复用现有 Tab 改造 | □ 复用 Devices 改卡片 □ 新增"总览"Tab |
| **D3** | 是否需要暂停/继续功能？（涉及 scheduler 架构改动） | B 稿：暂不做，用户验证 stop 够用 | □ 必须有 pause □ stop 够用 |
| **D4** | 黄绿指示是否覆盖所有参数控件？ | B 稿：仅低频编辑控件 | □ 全覆盖 □ 仅设备/仪器参数 |
| **D5** | AWG/VSG 是否改为 Dock 布局？（当前独立窗口 8 个子窗口） | B 稿：保持独立窗口 | □ Dock 布局 □ 保持独立窗口 |
| **D6** | SLM registry 全面接入 vs DevicePanel 先改？ | B 稿：渐进接入，先 DevicePanel | □ 全面接入 □ 渐进接入 |
| **D7** | 实时时序监控是否必须？（Layer 2 pyqtgraph 主要价值） | B 稿：离线条图先保证能用 | □ 必须实时刷新 □ 离线条图足够 |
| **D8** | 32 台设备网格卡片点击 → 展开 DevicePanel，是否接受？ | B 稿：是 | □ 接受 □ 保持当前 Devices 列表 |

---

## 附录 A：B 稿实施三阶段路线图

```
阶段 1（1–2 周，Layer 1 为主）：
  ✅ 启用全部 9 个 Tab sim 模式（解除注释）
  ✅ DAO Control 新增 matplotlib 时序预览（~50 行）
  ✅ Devices Tab → 网格状态卡片（复用 device_window.py）
  ✅ DevicePanel header 状态灯
  ✅ 延时发生器黄绿指示
  → 交付物：完整 9-tab GUI，可用 sim 模式跑通

阶段 2（2–4 周，Layer 2 sim 验证）：
  ✅ DevicePanel 行内编辑 + 回车提交（registry 状态机接入）
  ✅ Instrument/Loops/Calibrations 黄绿指示
  ✅ pyqtgraph 引入（可选，matplotlib 保底）
  ✅ AO 波形预览（matplotlib 或 pyqtgraph）
  → 交付物：参数编辑体验接近 SLM 黄绿标准

阶段 3（用户拍板后，Layer 3）：
  ⬜ 实时时序监控（TimelineRecorder → GUI 推送）
  ⬜ 暂停/继续功能
  ⬜ 新增"总览"Tab（如果用户选 D2）
  ⬜ AWG/VSG Dock 布局（如果用户选 D5）
  → 交付物：完整创新功能，按需解锁
```

---

## 附录 B：参考文档索引

| 文档 | 关键引用 |
|------|---------|
| `gui_slm_dependency_audit.md` | §4.1 桥接方式、§4.2 DevicePanel 逐块改造、§5 风险 1-10 |
| `gui_legacy_inventory.md` | §2–§9 各 Tab 详细盘点、§14 旧版布局惯例 |
| `gui_waveform_tech_audit.md` | §3.2 pyqtgraph 推荐、§5.1–5.3 信号接入点、§7.2 三阶段路径 |
| `gui_design_principles.md` | P1/P2/P3 三原则、§4 创新优先 vs 保守还原判断 |
| `gui_device_param_scale.md` | §2 L/M/H 三档、§5 分页建议 |

---

*本方案为只读方案文档，未修改任何源代码。所有引用标注文件:行号或文档 §章节。*
