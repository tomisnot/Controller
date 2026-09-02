# GUI 波形显示技术选型调研报告

> 调研日期：2025 年度  
> 调研人：minimax27-g1（桥接工程师）  
> 任务来源：controller-gui-phase2 t3  

---

## 目录

1. [背景与目标](#1-背景与目标)
2. [现有数据资产盘点](#2-现有数据资产盘点)
3. [显示方案对比评估](#3-显示方案对比评估)
4. [TTL/IQ 波形显示要点](#4-ttliq-波形显示要点)
5. [时序控件接入点分析](#5-时序控件接入点分析)
6. [推荐技术栈与组件结构](#6-推荐技术栈与组件结构)
7. [结论](#7-结论)

---

## 1. 背景与目标

用户需求：**"辅助控制的显示图，比如 TTL 波形、IQ 波形等"**。

目标：在现有 Controller GUI（PyQt5 + matplotlib 已嵌入）基础上，评估/选择合适的波形实时显示技术栈，支撑：
- **TTL 波形**：DO 数字通道（0/1 电平），共 24 路
- **IQ 波形**：AWG/VSG 的 I/Q 双通道（模拟量）
- **时序控件**：运行进度、当前 step/iteration、暂停/继续/停止按钮
- **40 万 tick 量级**的数据处理 + **实时刷新**需求

---

## 2. 现有数据资产盘点

### 2.1 TimelineEntry 数据结构

来源：`sim/PyDAQmx_fake.py` L133–141

```python
@dataclass
class TimelineEntry:
    tick: int
    time_s: float                # 相对 t0 的虚拟时间
    kind: str                    # "DO" | "AO"
    channel_values: List[float]  # DO: 0/1；AO: 伏特
    tid: int = 0                 # Task ID（verifier 用以区分同名 kind 多 task）
```

### 2.2 TimelineRecorder 全局时间线

来源：`sim/PyDAQmx_fake.py` L143–206

- **全局单例** `_TIMELINE = TimelineRecorder()`
- 线程安全（`_lock`）
- API：`record(entry)`、`get_timeline()` → `List[TimelineEntry]`、`dump_csv(path)`

### 2.3 CSV Dump 格式

来源：`verifier/plot.py` L143–184，`tools/timeline_analyzer.py` L8–12

```
tick,time_us,do1_0,do1_1,...,do1_15,do2_0,...,do2_7,ao_0,...,ao_7
```

- **DO**：16+8=24 路，`0`/`1` 电平
- **AO**：8 路，浮点电压
- 时间基准：`time_resolution_us` µs/step
- AO sample rate = DO 的 1/2（每 2 个 DO tick 对齐 1 个 AO tick）

### 2.4 step_boundary 概念

来源：`verifier/assert_timeline.py` L232–300（`_a5_step_boundary`）

```
edges = np.cumsum(sps_do)  # step 边界索引
# sps_do: sample_per_step_table_do，每 step 包含的 DO 样本数
# verifier 用累积边界验证每 step 段内值恒定
```

### 2.5 真实数据规模

来源：`verifier/sim_output/timeline_t35.csv`（抽样确认）

```
总行数：400,633 行
tick 范围：0 ~ 400,632
time_us：0 ~ 400,632 µs（time_resolution=1 µs）
每 tick：26 列（tick + time_us + 16 DO1 + 8 DO2 + 8 AO）
```

---

## 3. 显示方案对比评估

### 3.1 方案 A：matplotlib FigureCanvas（已有先例）

**现状**：`gui/windows/WindowDelayGenerator_v2_Cheng.py` L14, L148–154

```python
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
# ...
self.fig = plt.figure(facecolor='white', frameon=True)
self.canvas = FigureCanvas(self.fig)
```

**优点**：
- ✅ 项目已有成熟集成，无依赖新增
- ✅ `verifier/plot.py` L46–57 已有 `_step_xy()` 将 sample array 转阶梯图 x/y 的工具函数
- ✅ 支持导航栏（`NavigationToolbar2QT`）、图例、缩放
- ✅ DO 阶梯图 + AO 折线图已有现成代码可复用

**缺点**：
- ❌ **刷新慢**：40 万点 canvas.draw() 整体重绘，每次刷新 O(n) 级别
- ❌ **实时性差**：GUI 主线程阻塞，不适合 OnPush 逐 tick 推送
- ❌ **交互局限**：无原生 GPU 加速，缩放/平移大量数据卡顿
- ❌ 已知警告：matplotlib 中文字体配置（`verifier/plot.py` 无中文字体问题，但 GUI 层需配置 `matplotlib.rcParams['font.sans-serif']`）

**结论**：适合**离线分析/报告生成**（`verifier/plot.py` 用途），不适合实时监控 GUI。

---

### 3.2 方案 B：pyqtgraph（推荐）

**定位**：高性能 Python 绘图库，NumPy 友好，专为科学/实验室数据设计。

**优势对比**：

| 维度 | matplotlib | pyqtgraph | QPainter |
|------|-----------|-----------|---------|
| 40 万点渲染性能 | ❌ 慢，整体重绘 | ✅ OpenGL 加速，支持百万点 | ✅ 最快，但开发量大 |
| 实时刷新（OnPush） | ❌ 整体刷新 | ✅ `PlotDataItem` 局部更新 + `setData()` | ✅ 精细控制 |
| 阶梯图（TTL） | ✅ plt.step | ✅ `StepMode` 枚举，一行配置 | ✅ 自绘 |
| I/Q 双通道 | ✅ 双 y 轴 | ✅ 多曲线叠加 + 图例 | ✅ 自绘 |
| 缩放/平移 | ⚠️ 可用，但卡顿 | ✅ 内置 `ViewBox` 交互 | ✅ 自绘 |
| 依赖 | 已有 | **需新增** `pip install pyqtgraph` | 无 |
| 与 PyQt5 集成 | ✅ FigureCanvas | ✅ 原生 Qt 对象，`GraphicsLayoutWidget` | N/A |
| 实验室常见程度 | 通用 | **原子物理实验室标配**（与 LabView/SPEC 并列） | 自研项目 |

**pyqtgraph 核心用法（建议参考）**：

```python
from pyqtgraph import PlotWidget, PlotDataItem
from pyqtgraph.Qt import QtCore

class TimelinePlot(PlotWidget):
    """可复用波形组件"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLabel('bottom', 'Time', units='µs')
        self.setLabel('left', 'DO / AO Value')
        self.enableAutoRange(axis='x')
        self._items = {}  # channel -> PlotDataItem

    def set_data(self, time_us: np.ndarray, do_data: np.ndarray, ao_data: np.ndarray):
        """批量更新（60 fps 实时显示）"""
        for ch, values in do_data.items():
            if ch not in self._items:
                item = self.plot(pen=ch)  # 自动颜色分配
                self._items[ch] = item
            self._items[ch].setData(time_us, values, stepMode=True)
        # AO 类似
```

**pyqtgraph `StepMode` 实现 TTL 波形**（来源参考 pyqtgraph 官方文档 + 实验室用法）：

```python
# DO 阶梯图：stepMode=True + connect='finite'
item.setData(x=time_us, y=do_values, stepMode=True, connect='finite')
# AO 连续折线：stepMode=False（默认）
item.setData(x=time_us, y=ao_values, stepMode=False)
```

**步进边界标注实现**：

```python
# 利用 expected.sample_per_step_table_do 边界索引
for boundary_tick in step_boundaries:
   界线 = InfiniteLine(pos=boundary_tick * tr, angle=90, pen='r--')
    self.addItem(界线)
```

---

### 3.3 方案 C：QPainter 自绘（不推荐）

- **优点**：性能最优，无第三方依赖
- **缺点**：
  - ❌ 工作量大：需自行实现坐标变换、缩放平移、亚像素渲染
  - ❌ 缺乏现成交互（拖拽放大、通道选择）
  - ❌ 与 NumPy 数据对接需手动内存拷贝
  - ❌ 40 万点 level-of-detail 渲染需分层策略

**结论**：除非 pyqtgraph 出现极端性能瓶颈，否则不推荐从零自绘。

---

### 3.4 横向对比结论

| 指标 | matplotlib（现状） | **pyqtgraph（推荐）** | QPainter |
|------|-------------------|---------------------|---------|
| 40 万点性能 | ❌ | ✅ | ✅ |
| 实时刷新 | ❌ | ✅ | ✅ |
| 与 PyQt5 集成 | ✅ | ✅ | ✅ |
| 开发成本 | 低（已有） | 中（新增依赖） | 高 |
| 实验室适配性 | 通用 | **最佳** | 自研 |

> **推荐方案 B：pyqtgraph**  
> 主要原因：实验室场景的高性能需求 + 原子物理社区的成熟生态（替代 LabView 实时显示的事实标准）。

---

## 4. TTL/IQ 波形显示要点

### 4.1 TTL 波形（DO 数字通道）

**通道规格**：
- `do1_0` ~ `do1_15`：前 16 路（对应 taskDO1）
- `do2_0` ~ `do2_7`：后 8 路（对应 taskDO2）
- 逻辑值：`0`（低电平）或 `1`（高电平）

**显示要点**：
1. **阶梯图模式**：`stepMode=True`，`connect='finite'`
2. **垂直偏移叠加**：参考 `verifier/plot.py` L88–96，按通道号垂直错开，每通道占 `ch * offset` 区间
3. **通道选择**：提供 CheckBox 列表（参考 `WindowDelayGenerator_v2_Cheng.py` L62 的 `listeChannels`）
4. **颜色映射**：16 色轮转（pyqtgraph 默认 `pen=ch` 自动分配）
5. **Y 轴范围**：固定 `[min-0.5, max(n_channels)*1.4 + 0.5]`

**时间轴缩放**：
- 默认全览：`xRange = [0, time_us[-1]]`
- 缩放交互：`PlotWidget.enableMouseCycle(x=True)` + `ViewBox` 内置拖拽
- 自适应缩放：`setAutoVisible(x=True)`

### 4.2 IQ 波形（模拟量通道）

**通道规格**：
- `ao_0` ~ `ao_7`：8 路 AO 通道
- 数值范围：伏特（示例中 -10V ~ +10V 量级）

**显示要点**：
1. **连续折线模式**：默认 `stepMode=False`
2. **I/Q 双通道特殊处理**：
   - 方案 1：**双 Y 轴**（左轴 I，右轴 Q），避免量纲冲突
   - 方案 2：**同轴叠加 + 不同颜色**（更紧凑）
   - 推荐方案 1（参考 `verifier/plot.py` L113–121 是分块 subplot，同理可做双轴）
3. **AO 时间轴对齐**：AO 每 2 个 DO tick 一个 sample，需做时间对齐插值

**I/Q 特殊标注**：
- 若 IQ 代表复数信号（射频场景），可额外绘制相空间散点图
- 可叠加 cursor 测量两点间时间差

### 4.3 步进边界标注（step_boundary）

来源：`verifier/assert_timeline.py` L232–300

```
step_boundary 语义：
  - 每个 step 有独立的时间长度 time_instruction_do[step]
  - 边界索引 edges = cumsum(sample_per_step_table_do)
  - 在 timeline 上标注垂直虚线
```

**实现方式**：
```python
import pyqtgraph as pg
step_boundaries_us = np.cumsum(sps_do * time_resolution_us)
for b in step_boundaries_us[:-1]:  # 去掉最后一个（末尾）
    line = pg.InfiniteLine(pos=b, angle=90, pen=pg.mkPen('r', style=Qt.DashLine))
    self.plot_widget.addItem(line)
```

---

## 5. 时序控件接入点分析

### 5.1 已有信号/回调体系

**ExperimentScheduler**：`experiment/scheduler.py`

| 信号/回调 | 类型 | 触发时机 | 行号 |
|---------|------|---------|------|
| `emit_update_SL(x)` | `callable(int)` | SuperLoop 计数器递增 | L193 |
| `emit_reset_SL(x)` | `callable(int)` | SuperLoop 计数器溢出复位 | L208 |
| `emit_update_GUI(x)` | `callable(int)` | 参数更新后 GUI 刷新 | L215, L231 |
| `emit_complete_SL()` | `callable()` | SuperLoop 全部完成 | L267 |

**TimingExecutor**：`experiment/executor.py`

| 信号/回调 | 类型 | 触发时机 | 行号 |
|---------|------|---------|------|
| `emit_is_ready(bool)` | `callable(bool)` | 测量就绪/结束（发送 'r' 后 / 完成后） | L144, L181 |
| `emit_iter_done()` | `callable()` | 每次迭代完成，计数器递增 | L102, L174 |
| `emit_calibration(str)` | `callable(str)` | 收到 InfoExchange 校准请求 | L193 |

**UI 层已有连接**：来源 `main/ControlExp_v20.py` L1077–1078

```python
self.runningThread.resetCompteurIterationsSignal.connect(self.resetCompteurIterations)
self.runningThread.updateCompteurIterationsSignal.connect(self.updateCompteurIterations)
```

`controlIterations` 组件：`gui/common/CountIterations_Cheng.py` L26–81，包含 `progressBarIterations` + `progress_iterations_label`。

### 5.2 控制按钮接入点

**暂停/继续/停止**：

- **停止**：`performMeasurement = False`（来源：`main/ControlExp_v20.py` L3249）
  - 位置：`experiment/scheduler.py` L183, L188, L226 — 所有循环检查点
  - `experiment/executor.py` L148, L168 — 任务轮询和中断点
  - GUI 层：`ExpControl` 实例上有 `performMeasurement` 属性

- **暂停**：当前架构无原生 pause 支持，有两种实现路径：
  1. **软暂停**：在 `scheduler._run_superloop()` 或 `executor.execute_once()` 的循环检查点注入 `pause_requested` 标志
  2. **硬暂停**：通过 `Task.StopTask()`（来源：`experiment/executor.py` L164–166）直接停止 NI 任务

- **继续**：清除 `pause_requested` 标志，恢复循环

**GUI 控制层建议**：

```python
class ExperimentControlBar(QtWidgets.QWidget):
    """统一的时序控制栏（进度 + 按钮）"""
    pauseClicked = QtCore.pyqtSignal()
    resumeClicked = QtCore.pyqtSignal()
    stopClicked = QtCore.pyqtSignal()

    def bind_to_scheduler(self, scheduler: ExperimentScheduler):
        # 连接 SL 进度信号
        scheduler._emit_update_SL.connect(self.on_step_changed)
        scheduler._emit_complete_SL.connect(self.on_complete)
        # 连接停止按钮
        self.stopClicked.connect(lambda: setattr(scheduler.parent, 'performMeasurement', False))
```

### 5.3 运行进度/当前 step 展示

**SuperLoop 进度**：
- `scheduler.compteurSL`：列表，每层一个计数器
- `scheduler.list_params_SL[x][3]`：第 x 层的总步数
- 信号：`emit_update_SL(x)` 每次递增时触发

**迭代进度**：
- `executor.controlIterations.compteurIterations` / `nbIterations`
- 信号：`emit_iter_done()` 每次迭代完成时触发
- 已有 UI：`gui/common/CountIterations_Cheng.py` 的 `progressBarIterations`

**当前 step 的时间线数据接入**：
- `verifier/driver.py` 的 `CaptureTimeline` 包含 `data_do1/do2/data_ao` 数组
- 运行时：`PyDAQmx_fake.TimelineRecorder.get_timeline()` → `List[TimelineEntry]`
- 实时推送：每 tick 调用 `record()`，GUI 端订阅回调

---

## 6. 推荐技术栈与组件结构

### 6.1 依赖管理

```bash
# 新增依赖
pip install pyqtgraph

# 已有依赖（无需变更）
pip install numpy PyQt5 matplotlib
```

### 6.2 可复用组件结构

```
gui/
└── waveform/
    ├── __init__.py
    ├── TimelinePlot.py          # 核心：PlotWidget 封装，支持批量曲线
    ├── DODisplay.py             # DO 通道（阶梯图，多通道叠加）
    ├── IQDisplay.py             # I/Q 双通道（双 Y 轴 + 步进边界）
    ├── TimelineControlBar.py     # 进度条 + 暂停/继续/停止按钮
    └── WaveformWindow.py        # 组合窗口（Tab: TTL / IQ / Timeline）
```

### 6.3 核心组件：TimelinePlot（建议接口）

```python
# gui/waveform/TimelinePlot.py
import pyqtgraph as pg
import numpy as np
from PyQt5 import QtCore

class TimelinePlot(pg.PlotWidget):
    """
    可复用的 timeline 波形组件。

    数据输入格式：
        time_us : np.ndarray (N,)
        do_data  : dict[int, np.ndarray]  # ch -> values
        ao_data  : dict[int, np.ndarray]  # ch -> values
        step_boundaries_us : np.ndarray   # 可选，step 边界时间戳
    """
    stepClicked = QtCore.pyqtSignal(int)   # step index

    def set_timeline(self, time_us, do_data, ao_data,
                     step_boundaries_us=None, step_labels=None):
        """批量更新所有曲线（推荐 60 fps 刷新）。"""
        self._time = time_us
        # DO 阶梯图
        for ch, vals in do_data.items():
            if ch not in self._do_items:
                pen = pg.mkColor(self._channel_color(ch))
                item = self.plot(pen=pen)
                self._do_items[ch] = item
            self._do_items[ch].setData(time_us, vals, stepMode=True,
                                        connect='finite')
        # AO 折线图（类似）
        # step boundary 标注
        if step_boundaries_us is not None:
            self._update_boundaries(step_boundaries_us)

    def set_channel_visible(self, ch, visible):
        """动态显示/隐藏通道。"""
        item = self._do_items.get(ch) or self._ao_items.get(ch)
        if item:
            item.setVisible(visible)
```

### 6.4 与现有代码的集成策略

**复用 `verifier/plot.py` 的 DO 标签**：

```python
# verifier/plot.py L33–43 已有完整标签
_DO_LABELS = ["MOT", "Zee", "Rep_M.", "Rep_Z", ...]
_AO_LABELS = ["MOT_F", "MOT_P", "Vz", ...]
# GUI 层直接 import 使用
```

**复用 TimelineEntry → CSV 解析**：

```python
# timeline_analyzer.py L97–204 的流式解析逻辑
# 可改造为 generator，直接 yield (tick, time_us, do_snapshot, ao_snapshot)
# 供给 GUI 实时显示
```

**复用 `PyDAQmx_fake.TimelineRecorder`**：

```python
# 实时监控模式：在 executor.execute_once() 中
# 每次 StartTask 后启动后台线程监听 _TIMELINE.record()
# 将新 entry 推送到 GUI 消息队列（Qt 信号）
```

---

## 7. 结论

### 7.1 技术选型结论

| 模块 | 推荐方案 | 理由 |
|------|---------|------|
| **波形渲染引擎** | **pyqtgraph** | 40 万点实时性能最优，与 PyQt5 原生集成，实验室生态成熟 |
| **阶梯图（TTL）** | pyqtgraph `stepMode=True` | 一行配置，替代 `verifier/plot.py` 的手绘阶梯 |
| **I/Q 双通道** | 双 Y 轴 + pyqtgraph | 避免量纲冲突，用户可独立缩放 |
| **步进边界标注** | `pg.InfiniteLine` | 每 step 边界一条垂直虚线 |
| **时序控件接入** | 利用现有 signal/callback 体系 | scheduler/executor 已有完整信号，无需侵入修改 |
| **进度显示** | 复用 `CountIterations_Cheng` | 已有 progressBar，扩展 stop/pause 按钮即可 |

### 7.2 实施建议

1. **第一阶段（最小可用）**：
   - 新增 `gui/waveform/` 包
   - 实现 `TimelinePlot` + `DODisplay`（基于 pyqtgraph）
   - 接入 `PyDAQmx_fake.TimelineRecorder` 作为数据源（sim 模式）
   - 展示静态 timeline（离线 CSV 加载）

2. **第二阶段（实时化）**：
   - 将 `TimelineRecorder.record()` 改造为支持订阅回调
   - 运行时：每 tick 推送，GUI 端 `setData()` 增量更新
   - 对接 `scheduler._emit_update_SL` → 当前 step 高亮

3. **第三阶段（IQ 增强）**：
   - 实现双 Y 轴 `IQDisplay`
   - 对接 `devices/adapters/awg.py` 的 `upload_waveform` → 波形预显

### 7.3 风险与注意事项

| 风险 | 缓解措施 |
|------|---------|
| pyqtgraph 新增依赖 | 确认目标环境网络可访问；提供 requirements.txt |
| 40 万点 GUI 内存 | 使用 `np.memmap` 映射 CSV 分段读取；不一次性加载全部数据 |
| GIL 阻塞 | TimelineRecorder.record() 已线程安全；GUI 更新通过 `QtCore.QMetaObject.invokeMethod` 跨线程推送 |
| matplotlib 中文字体 | GUI 层需配置 `matplotlib.rcParams['font.family'] = 'SimHei'` |

---

## 参考文件索引

| 文件 | 用途 | 关键行号 |
|------|------|---------|
| `verifier/plot.py` | DO/AO 阶梯图实现，CSV dump | L46–57, L88–137 |
| `tools/timeline_analyzer.py` | Timeline CSV 解析工具 | L8–12, L97–204 |
| `sim/PyDAQmx_fake.py` | TimelineEntry 数据结构，TimelineRecorder | L133–206 |
| `verifier/assert_timeline.py` | step_boundary 验证逻辑 | L232–300 |
| `verifier/sim_output/timeline_*.csv` | 真实数据样例（40 万行） | — |
| `gui/windows/WindowDelayGenerator_v2_Cheng.py` | matplotlib FigureCanvas 嵌入先例 | L14, L148–236 |
| `experiment/scheduler.py` | SuperLoop 信号体系 | L76–80, L193–267 |
| `experiment/executor.py` | 迭代控制信号 | L48–70, L101–204 |
| `main/ControlExp_v20.py` | UI 信号连接 | L1077–1078, L2898 |
| `gui/common/CountIterations_Cheng.py` | 迭代进度 UI | L26–81 |
| `devices/adapters/awg.py` | AWG 波形上传接口 | L396 |
| `devices/adapters/vsg.py` | VSG 波形上传接口 | L377 |

---

*本报告为只读调研，不修改任何源代码。所有引用均标注文件:行号。*
