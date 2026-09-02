# D1：时序引擎拆分设计文档

> **目标**：将 `experiment/ThreadRunExperiment16_Le_withelectrode.py` 的单体 QThread 拆分为调度器 + 执行器骨架，保持行为完全等价。  
> **阶段**：D1 = 设计 + 骨架（不改线程）；D2 = 接线迁移；D3 = 反馈接通。

---

## 1. 现有结构解剖

### 1.1 run() — SuperLoop 调度器（L592–709）

**职责**：管理外层参数扫描（嵌套进位逻辑），在每步调用 configInstru + configDelayGenerator + runOneMeasurement。

**核心变量依赖**：
| 变量 | 来源 | 用途 |
|---|---|---|
| `performMeasurement` | `self.parent` | 中断信号 |
| `list_params_SL` | `self.parent` | 参数扫描定义 |
| `SLPanel.compteurSL` | `self.parent` | 当前步计数器 |
| `timeInstructionDO/AO` | `self.parent` | 写入数组 |
| `paramInstru` | `self.parent` | 仪器参数数组 |
| `rewrite_tasks(x)` | 线程方法 | 重写 NI 数组 |

**关键逻辑**：
1. **嵌套 for 循环（L607–636）**：从最内层向外进位，计数器达到上限时复位并触发 oneSLIteration
2. **参数更新（L646–656）**：计数器未达上限时，调用 oneSLIteration 更新 paramInstru
3. **仪器配置（L659–665）**：调用 `self.configInstru()`（已部分桥接）
4. **延迟发生器（L668–673）**：调用 `self.configDelayGenerator()`
5. **执行测量（L676）**：调用 `self.runOneMeasurement()`

### 1.2 runOneMeasurement() — NI 执行器（L2698–2789）

**职责**：管理 NI 3 任务（taskDO1/DO2/Start/Stop/IsTaskDone）生命周期 + Arduino 同步。

**核心变量依赖**：
| 变量 | 来源 | 用途 |
|---|---|---|
| `performMeasurement` | `self.parent` | 中断信号 |
| `taskDO1/DO2/TaskAO` | `self.parent` | NI 任务 |
| `controlIterations.compteurIterations` | `self.parent` | 内层迭代计数器 |
| `synchroArduino` | `self.parent` | 触发信号发送 |
| `are_alldevices_ready()` | `self.parent` | 等待就绪 |

**关键逻辑**：
1. **重置迭代计数器（L2702–2704）**
2. **外层 while（L2707）**：迭代 nbIterations 次
3. **启动任务（L2709–2711）**：`taskDO1/DO2/StartTask() + taskAO.StartTask()`
4. **Arduino 同步（L2732–2739）**：`synchroArduino.write('r')`
5. **轮询完成（L2744–2754）**：`IsTaskDone()` 三任务全部完成退出
6. **停止任务（L2760–2762）**：`StopTask()`
7. **更新迭代计数器（L2768–2770）**
8. **校准请求检查（L2777–2787）**：读取 InfoExchange 目录

### 1.3 oneSLIteration() — 参数更新（L27–534）

**职责**：根据当前 compteurSL 更新 paramInstru/timeInstructionDO/AO。

**调用点**：run() L624–628 和 L646–650，共 2 处。

**入参**：
```
x, list_params_SL, compteurSL,
timeInstructionDO, timeInstructionAO,
paramInstru, paramDG, nbSteps
```

**逻辑**：根据 `list_params_SL[x][0]`（key_parameter）在 paramInstru 中查找对应条目并更新值。

### 1.4 rewrite_tasks() — NI 数组重写（L530–538）

**职责**：将 timeInstructionDO/AO 数组写入 NI 任务。

**调用点**：run() L634、L656。

---

## 2. 目标模块划分

```
experiment/
  ThreadRunExperiment16_Le_withelectrode.py   ← 线程（不改，D2 才接线）
  scheduler.py                                  ← [NEW] ExperimentScheduler
  executor.py                                  ← [NEW] TimingExecutor
```

### 2.1 experiment/scheduler.py — ExperimentScheduler

```python
class ExperimentScheduler:
    """
    SuperLoop 调度器。

    管理外层参数扫描状态机（嵌套进位逻辑），每步调用：
    1. oneSLIteration（参数更新）
    2. rewrite_tasks（NI 数组重写）
    3. configInstru（仪器配置，bridge）
    4. configDelayGenerator（延迟发生器）
    5. executor.execute_once()（执行测量）

    [MOVED from L592–709]
    """

    def __init__(self,
                 parent,                    # ExpControl（提供 performMeasurement 等）
                 list_params_SL,
                 SLPanel_compteurSL,      # list[int] 引用（共享状态）
                 timeInstructionDO,         # numpy 数组
                 timeInstructionAO,
                 paramInstru,
                 paramDG,
                 nbSteps,
                 config_instru_fn,         # callable：configInstru()
                 config_dg_fn,             # callable：configDelayGenerator()
                 executor,                 # TimingExecutor 实例
                 ):
        ...

    def next_step(self) -> bool:
        """
        执行下一步。

        返回 True  表示测量已执行（需要调用 executor.execute_once()）
        返回 False 表示 SuperLoop 结束
        """
        ...

    def current_state(self) -> dict:
        """返回当前调度状态（compteurSL、endLoop 等）。"""
        ...

    def iterations_left(self) -> int:
        """估算剩余步数。"""
        ...
```

**职责边界**：
- ✅ 管理 SuperLoop 状态（compteurSL、endLoop、between_loop_flag）
- ✅ 调用 oneSLIteration（参数更新）
- ✅ 调用 rewrite_tasks（NI 数组重写）
- ✅ 调用 configInstru / configDelayGenerator
- ✅ 调用 executor.execute_once()
- ❌ 不管理 NI 任务生命周期（executor 负责）
- ❌ 不管理内层迭代计数器

### 2.2 experiment/executor.py — TimingExecutor

```python
class TimingExecutor:
    """
    NI 3 任务执行器。

    管理 taskDO1/DO2/StartTask/StopTask/IsTaskDone 生命周期 + Arduino 同步。

    [MOVED from L2698–2789]
    """

    def __init__(self,
                 parent,                    # ExpControl
                 taskDO1, taskDO2, taskAO, # PyDAQmx Task 对象
                 controlIterations,         # 迭代控制对象
                 synchro_arduino=None,     # 串口（可选，sim 模式为 None）
                 ):
        ...

    def execute_once(self) -> bool:
        """
        执行一次测量（nbIterations 次内层迭代）。

        返回 True  表示测量正常完成
        返回 False 表示被 performMeasurement=False 中断
        """
        ...

    def stop(self) -> None:
        """立即停止所有任务（紧急中断）。"""
        ...

    def wait_done(self) -> None:
        """阻塞等待所有任务完成（供外部调用）。"""
        ...
```

**职责边界**：
- ✅ NI 任务 Start/Stop/IsTaskDone
- ✅ Arduino 'r' 同步
- ✅ 内层迭代计数管理
- ✅ 校准请求检查
- ❌ 不管理外层参数扫描（scheduler 负责）
- ❌ 不管理 configInstru（scheduler 负责）

---

## 3. 行为不变清单（必须保留）

| # | 行为 | 位置 |
|---|---|---|
| B1 | SuperLoop 嵌套进位逻辑（从内向外进位，复位计数器） | run() L607–636 |
| B2 | oneSLIteration 在计数器达到上限时触发 | run() L622–634 |
| B3 | oneSLIteration 在计数器未达上限时触发（普通步进） | run() L646–656 |
| B4 | rewrite_tasks(x) 在每步调用 | run() L634、L656 |
| B5 | configInstru 在 oneSLIteration 后调用（try/except） | run() L659–665 |
| B6 | configDelayGenerator 在 configInstru 后调用 | run() L668–673 |
| B7 | performMeasurement=False 立即中断（多处检查） | run() L604、L608、L642、L643 |
| B8 | completeCompteurSLSignal 在 SuperLoop 结束后发送 | run() L680 |
| B9 | runOneMeasurement 在 configInstru/configDelayGenerator 后调用 | run() L676 |
| B10 | NI 3 任务 StartTask（顺序：DO1→DO2→AO） | runOneMeasurement L2709–2711 |
| B11 | NI 3 任务 IsTaskDone 轮询（全部完成才退出） | runOneMeasurement L2744–2754 |
| B12 | NI 3 任务 StopTask（顺序：DO1→DO2→AO） | runOneMeasurement L2760–2762 |
| B13 | Arduino 'r' 信号在 StartTask 后、IsTaskDone 前发送 | runOneMeasurement L2732–2739 |
| B14 | synchroArduino 为 None 时不崩溃（sim 模式） | runOneMeasurement L2734 |
| B15 | 内层迭代计数器更新时机（StopTask 后） | runOneMeasurement L2768–2770 |
| B16 | 校准请求检查（读取 InfoExchange/TalkToCondeTrol.dat） | runOneMeasurement L2777–2787 |
| B17 | is_ready_signal.emit(True/False) 时机 | runOneMeasurement L2740、L2773 |
| B18 | between_loop_flag/between_loop_start 记录循环间隔 | run() L677–678、L2719–2722 |
| B19 | start_time_flag 记录启动时间 | run() L714–717、L2714–2717 |

---

## 4. 风险与回滚策略

### 风险 1：线程内联依赖（self.parent）

**风险**：scheduler/executor 需要 `self.parent`（ExpControl）访问 performMeasurement、tasks、synchroArduino 等。

**缓解**：
- 构造函数注入 `parent` 对象引用（而非拆解所有字段）
- 若后续发现耦合过深，D2 阶段可改为注入具体对象（tasks、Iterations 对象）

### 风险 2：共享状态（compteurSL、timeInstructionDO/AO）

**风险**：compteurSL 是共享 list，scheduler 原地修改。

**缓解**：
- scheduler 接收 `SLPanel_compteurSL` list 引用（直接修改，不复制）
- 等价性测试验证两者操作同一对象

### 风险 3：信号（Signals）

**风险**：线程通过 PyQt5 signals 与 GUI 通信（updateCompteurSLSignal 等）。

**缓解**：
- D1 骨架不含 signals（保留在线程中）
- D2 接线时 signals 重新绑定到新模块

### 风险 4：校准请求（InfoExchange 文件）

**风险**：runOneMeasurement 读 InfoExchange/TalkToCondeTrol.dat 设置 performMeasurement=False。

**缓解**：保留在 executor 中，不改动逻辑。

### 回滚策略

若 D1 等价性测试失败：
1. 恢复 ThreadRunExperiment16.py 为 D1 开始前版本（git）
2. 报告队长，排查差异
3. 不影响主线程（线程本身未改）

---

## 5. D1 阶段验证方案

由于 scheduler/executor 高度依赖 `self.parent`（ExpControl QWidget），无法独立实例化做黑盒测试。

**验证方案：逐函数 diff 对比**

1. `scheduler.py` 中每个方法 vs 线程中对应函数：逐行对比逻辑等价性
2. `executor.py` 中每个方法 vs runOneMeasurement：逐行对比逻辑等价性
3. `sim/engine_split_equivalence.py`：自动化 diff 报告（无输出=一致）
4. 线程未改 → A1-A11 天然回归（全绿）
5. `python tools/gates.py` G0-G3 全绿
6. `python -m sim.scpi_engine_self_test` 仍绿

---

## 6. D2/D3 规划（占位，不在本阶段实现）

### D2：仪器配置完全迁移 + 接线
- configInstru 完全走 bridge（EOM despacito 需适配器先实现）
- scheduler/executor 实例化 + 接线到线程
- signals 重新绑定

### D3：反馈接通
- photoDiode 读取逻辑接入
- 反馈控制回路

---

*文档版本：v1.0 | 2025-06-01 | D1 设计*
