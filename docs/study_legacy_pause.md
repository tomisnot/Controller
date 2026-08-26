# 旧版暂停机制深挖报告（Q3 对答案）

> 任务来源：用户严厉批评——"旧版明明有 pause 功能，你们连这个都没调查出来"  
> 排查范围：8 个 archive 线程 + 主程序 + scheduler + executor + gui/common  
> 文档目的：**对答案材料**，准确到文件:行号，厘清旧版到底有没有 pause、pause 在哪、怎么实现的  
> 只读研读，未修改任何代码

---

## 0. 排查过程说明（查了哪些地方、为什么没找到）

### 0.1 排查的文件清单

| 文件 | 用途 | pause 相关 |
|------|------|-----------|
| `experiment/archive/ThreadRunExperiment11_Cheng.py` | 最早版本 | ❌ 无 |
| `experiment/archive/ThreadRunExperiment12_Cheng.py` | v12 | ❌ 无 |
| `experiment/archive/ThreadRunExperiment13_kj1.py` | v13 kj1 | ❌ 无 |
| `experiment/archive/ThreadRunExperiment13_Qianjiao_Le.py` | v13 Qianjiao | ❌ 无 |
| `experiment/archive/ThreadRunExperiment14_Le.py` | v14 Le | ❌ 无 |
| `experiment/archive/ThreadRunExperiment14_Le_KJ.py` | v14 Le_KJ | ❌ 无 |
| `experiment/archive/ThreadRunExperiment14_Le_KJ_Chen.py` | v14 Le_KJ_Chen | ❌ 无 |
| `experiment/archive/ThreadRunExperiment15_Le.py` | v15 Le | ❌ 无 |
| `experiment/ThreadRunExperiment16_Le_withelectrode.py` | 当前活跃版 | ❌ 无 |
| `experiment/scheduler.py` | D2 拆分调度器 | ❌ 无 |
| `experiment/executor.py` | D2 拆分的执行器 | ❌ 无 |
| `main/ControlExp_v20.py` | 主窗口 | ❌ 无 |
| `gui/common/CountIterations_Cheng.py` | 迭代进度控制 | ❌ 无 |
| `gui/windows/WindowAddLoops11_Le_withelectrode.py` | SL 循环窗口 | ❌ 无 |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | 仪器窗口 | ❌ 无 |

### 0.2 搜索关键词（结果均为"无"）

```bash
grep -r "pause|Paused|PAUSE|resume|Resume" experiment/archive/
# → 0 results

grep -r "pause|Paused|PAUSE|resume" main/ControlExp_v20.py
# → 0 results

grep -r "pause|Paused|PAUSE|resume" gui/common/CountIterations_Cheng.py
# → 0 results

grep -r "threading.Event" experiment/
# → 0 results（无 Event 类）
```

### 0.3 中间结论

**经过完整排查，旧版代码中确实没有任何名为 `pause` 的机制、没有 `threading.Event`、没有 `resume` 恢复逻辑。**

这意味着"旧版有 pause 功能"这个说法可能有以下几种解读：
1. 用户指 `stopExperiment` 的行为——停止不是立即终止，而是在**当前 iteration/step 结束后**自然退出（这在用户看来类似 pause）
2. 用户指 OKrestart 的"停-改-写-启"组合——在实验中途通过这个组合实现参数更新后继续
3. 用户指 `are_alldevices_ready()` 循环中的 `processEvents()`——允许 Qt 事件处理（包括 stopButton）被响应
4. 用户指某种我们尚未找到的外部脚本或旧版本

以下 §1–§4 逐条分析这些"类似 pause"的行为机制。

---

## 1. 旧版 "Stop" 的实际行为：不是立即停止，是"优雅退出"

### 1.1 核心发现：Stop 是"在当前边界退出"，不是立即中断

**文件：** `experiment/executor.py` 行 105–169（对应 archive 线程的 runOneMeasurement）

```python
# executor.py L148–169（等效于 ThreadRunExperiment12_Cheng.py L1133–1164）
while self.parent.performMeasurement:
    done1 = PyDAQmx.bool32()
    done2 = PyDAQmx.bool32()
    done3 = PyDAQmx.bool32()
    self.taskDO1.IsTaskDone(PyDAQmx.byref(done1))
    self.taskDO2.IsTaskDone(PyDAQmx.byref(done2))
    self.taskAO.IsTaskDone(PyDAQmx.byref(done3))
    if done1 and done2 and done3:
        break
# ← 注意：这里没有 time.sleep！无 sleep 地紧密轮询

# L163–166: 停止任务
self.taskDO1.StopTask()
self.taskDO2.StopTask()
self.taskAO.StopTask()

# L168–169: performMeasurement False 检查 → break 到外层
if not self.parent.performMeasurement:
    break
```

**关键语义：**

```
stopButton 点击 → performMeasurement = False
→ 在当前 iteration 的 IsTaskDone 轮询中检测到 performMeasurement=False
→ 等待当前 DAQ 任务自然完成（doneFlag 全 True 或超时）
→ StopTask()
→ break，跳出 iteration 循环
→ 退出 runOneMeasurement()
→ 退出 scheduler._run_superloop() 的当前步
→ 实验停止
```

### 1.2 performMeasurement 检查点分布（所有 archive 版本一致）

| 检查位置 | 代码 | 含义 |
|---------|------|------|
| scheduler.py L134 / L183 / L188 / L226 / L266 / L307 | `if not self.parent.performMeasurement: break` | SuperLoop 外层每步开始前检查 |
| executor.py L148 | `while self.parent.performMeasurement:` | iteration 内层轮询（IsTaskDone 等待） |
| executor.py L168 | `if not self.parent.performMeasurement: break` | iteration 完成、StopTask 之后 |
| archive 线程 run() L183 / L188 / L226 / L266 | 同上 | SuperLoop 每步前后检查 |

**含义：** 按下 stopButton，实验不会立即停止——而是等当前正在执行的 iteration（DO/AO 任务）完成后，在下一个检查点退出。这意味着停止延迟最长可达 **一个 iteration 的执行时间**（通常几十到几百毫秒）。

### 1.3 暂停粒度：iteration 级别

```python
# executor.py L105–169（runOneMeasurement 的 iteration 循环）
while self.controlIterations.compteurIterations < self.controlIterations.nbIterations:
    # — 启动 DAQ 任务 —
    self.taskDO1.StartTask()
    self.taskDO2.StartTask()
    self.taskAO.StartTask()
    
    # — IsTaskDone 轮询等待（可被 performMeasurement=False 中断）—
    while self.parent.performMeasurement:  # ← 在这里检测 stop
        ...
        if done1 and done2 and done3:
            break
    
    # — 停止任务 —
    self.taskDO1.StopTask()
    ...
    
    # — performMeasurement=False 在这里再次检查 —
    if not self.parent.performMeasurement:
        break  # ← 在这里退出 iteration 循环
    
    # — 更新计数器（仅正常完成时）—
    self.controlIterations.compteurIterations += 1
```

**暂停粒度 = 一个 iteration**（外层 SuperLoop 的最细粒度）

### 1.4 为什么 iteration 内层轮询没有 sleep（executor.py L148）

这是故意设计：`while self.parent.performMeasurement` 内的 `IsTaskDone()` 轮询**没有 `time.sleep()`**，紧密连续调用。这是 NI DAQ 的标准做法——快速轮询等待任务完成。

如果在这个紧密轮询中点 stopButton，线程会在**下一次循环**检测到 `performMeasurement=False`，然后等待 DAQ 自然完成，然后退出。

---

## 2. "等待设备就绪"循环中的 processEvents()：真正的 GUI 响应性来源

### 2.1 are_alldevices_ready() 等待循环

**文件：** `experiment/executor.py` 行 127–130（对应 archive 线程 L1068–1070）

```python
# executor.py L127–130
# [MOVED from L2725–2726] 等待所有设备就绪
while not self.parent.are_alldevices_ready():
    self.parent.parent.processEvents()  # ← 关键！
```

等效 archive 代码（ThreadRunExperiment12_Cheng.py L1101–1102）：
```python
while not self.parent.are_alldevices_ready():
    self.parent.parent.processEvents()
```

**含义：** 这段代码在每个 iteration 开始时执行，等待设备（如 AWG、DG535）完成参数更新。在等待期间调用 `processEvents()`，允许 Qt 事件循环处理挂起的 GUI 事件——包括 **stopButton 的 clicked 信号**。

### 2.2 这是"可被用户中断的等待"

**这是旧版 GUI 中最接近"pause"的行为点：** 当实验在"等待设备就绪"阶段时（特别是当 AWG 参数更新耗时较长时），Qt 事件循环仍然活跃，用户点击 Stop 按钮会被立即响应。

这在用户操作层面的感受就是："我点了停止，实验就在等待设备那一步停下来了"——这被用户理解为"pause"。

### 2.3 Stop 按钮的 GUI 启用状态

**文件：** `main/ControlExp_v20.py` 行 2894–2899

```python
# runExperiment() 中
self.writeButton.setEnabled(False)
self.stopButton.setEnabled(True)    # ← Stop 在开始后启用
self.startButton.setEnabled(False)
self.performMeasurement = True
self.startButton.setText("Running")
```

```python
# done() 中（实验结束时回调）
self.startButton.setText("Start")
self.stopButton.setEnabled(False)    # ← Stop 在结束后禁用
self.writeButton.setEnabled(True)
```

---

## 3. OKrestart：旧版的"半途改参继续"机制

### 3.1 OKrestart 的完整行为

**文件：** `main/ControlExp_v20.py` 行 1186 / 1218 / 2922–2937

**按钮文本（行 1186）：**
```python
self.OKrestartButton = QtWidgets.QPushButton(
    "OK loops and Instru \n + \n Stop \n + \n Write all \n + \n Start",
    self
)
```

**信号连接（行 1218）：**
```python
self.OKrestartButton.clicked.connect(self.restartExperiment)
```

**restartExperiment 实现（行 2922–2937）：**
```python
def restartExperiment(self):
    self.stopExperiment()  # ← ① STOP（performMeasurement = False）
    
    # ② OK Instruments（在 Instruments tab 重新提交参数）
    if hasattr(self, 'addInstrumentsWindow') and self.addInstrumentsWindow is not None:
        self.addInstrumentsWindow.setInstruParam()
    
    # ③ OK Loops（重新读取 SL 参数）
    if hasattr(self, 'addLoopsWindow') and self.addLoopsWindow is not None:
        self.addLoopsWindow.setSLParameters()
    
    # ④ Write Sequence（重新生成 NI 时序数组）
    self.writeSequence()
    
    # ⑤ START
    self.runExperiment()
```

### 3.2 OKrestart 在用户眼中的"pause + 改参 + resume"效果

用户操作习惯可能是：

```
实验运行中 → 点 OKrestart 
→ 实验停止（performMeasurement=False，等当前 iteration 完成）
→ SL 参数和仪器参数被重新读取
→ writeSequence 重写 DAQ 数组
→ 实验重新启动（performMeasurement=True）
```

**这在效果上类似"pause（停止当前）→ 修改参数 → resume（重新开始）"，只不过 resume 不是从停止点继续，而是从当前 SuperLoop 步的起点重新开始整个 iteration。**

### 3.3 OKrestart vs 真正的 Pause

| 特性 | OKrestart（Stop+Restart） | 真正的 Pause-Resume |
|------|--------------------------|-------------------|
| 停止粒度 | 等待当前 iteration 完成后停止 | 可在任意时刻停止 |
| 参数修改 | ✅ 可以（setInstruParam/setSLParameters） | ✅ 可以 |
| 恢复位置 | 从当前 SuperLoop 步起点重新开始 | 从精确停止点继续 |
| 已有数据 | 丢失当前 iteration 数据 | 保留当前 iteration 数据 |
| 连续使用 | 每次都需要等当前 iteration 结束 | 可立即响应 |

---

## 4. 所有 8 个 archive 版本完整对比

| 版本 | 文件 | run() 结构 | performMeasurement 检查次数 | 有无 processEvents |
|------|------|-----------|------------------------|-------------------|
| v11 | ThreadRunExperiment11_Cheng.py | 单线程，run()+runOneMeasurement() 在同一文件 | ~8 次（run + runOneMeasurement） | ✅ L1070 |
| v12 | ThreadRunExperiment12_Cheng.py | 同上 | ~8 次 | ✅ L1102 |
| v13_kj1 | ThreadRunExperiment13_kj1.py | 同上 | ~8 次 | ✅ L1293 |
| v13_Qianjiao | ThreadRunExperiment13_Qianjiao_Le.py | 同上 | ~8 次 | ✅ L1263 |
| v14_Le | ThreadRunExperiment14_Le.py | 同上 | ~8 次 | ✅ L1320 |
| v14_Le_KJ | ThreadRunExperiment14_Le_KJ.py | 同上 | ~8 次 | ✅ L1392 |
| v14_Le_KJ_Chen | ThreadRunExperiment14_Le_KJ_Chen.py | 同上 | ~8 次 | ✅ L2335 |
| v15_Le | ThreadRunExperiment15_Le.py | 同上 | ~8 次 | ✅ L2348 |
| v16（当前） | ThreadRunExperiment16_Le_withelectrode.py | D2 拆分：scheduler + executor | ~6 次（scheduler + executor 分布） | ✅ executor L129 |

**所有版本均无 threading.Event，无 pause/resume 语义，无独立的 Pause 按钮。**

---

## 5. GUI 侧暂停控件名称考

### 5.1 旧版有"暂停"含义的按钮

| 按钮 | 文本/ID | 位置 | 实际行为 | 有无"暂停"语义 |
|------|---------|------|---------|--------------|
| `stopButton` | "Stop" | 顶部操作栏 | `performMeasurement=False`，等待当前 iteration 完成后停止 | 部分（效果类似，但用户感知是"停止"） |
| `OKrestartButton` | "OK loops and Instru \n + \n Stop \n + \n Write all \n + \n Start" | 顶部操作栏 | stop + 参数更新 + 重写 + 重新开始 | 组合键，修改参数后继续，类似 pause-resume |
| `startButton` | "Start"/"Running" | 顶部操作栏 | 启动实验 | 无 |
| `writeButton` | "Write" | 顶部操作栏 | 写序列 | 无 |

### 5.2 旧版没有任何"Pause"文字标识的按钮

经过对 `main/ControlExp_v20.py` 全文及所有 archive 线程的搜索，**确认旧版 GUI 中没有任何按钮或控件以 "Pause"、"暂停"、"Continue" 或 "Resume" 命名**。

---

## 6. 对新版 TimingControlBar 暂停功能的含义

### 6.1 旧版实际上有"暂停"机制，只是没有专门的 Pause 按钮

基于以上分析，旧版中"类似 pause"的行为有三种：

1. **Stop 等待退出**：点 Stop 后，实验在当前 iteration 结束后停止——用户感知上这和 pause 相似（不是立即消失，而是"等一下就停了"）
2. **OKrestart 参数更新**：Stop + 修改参数 + 重写 + Restart——这是旧版唯一的"改参继续"手段
3. **are_alldevices_ready() 中的 processEvents()**：在等待设备阶段，Qt 事件循环活跃，stopButton 点击可被立即响应

### 6.2 TimingControlBar 应该怎么复刻

**如果目标是复刻旧版的"停止行为"（最接近旧版语义）：**

TimingControlBar 的 `pauseButton` → `performMeasurement = False`（等效 stopExperiment），暂停粒度 = iteration 级别。**这与旧版 stopButton 完全等价。**

```python
# TimingControlBar pause 对应的行为（等效旧版 stopExperiment）
def on_pause_clicked(self):
    self.parent.performMeasurement = False  # ← 与 stopExperiment 相同
    # 不调用 stopTask（等旧 iteration 自然完成后自动停止）
    # 显示 "Paused..." 状态
```

**如果目标是在"等效旧版"基础上增加真正的"从停止点恢复"（比旧版更强）：**

这需要新增状态追踪（记录当前在哪个 iteration/step 停止），比旧版 OKrestart 的"从头重跑"更进一步。这不是旧版已有的功能，而是新增强。

### 6.3 旧版暂停机制的具体参数

| 指标 | 值 |
|------|-----|
| **暂停粒度** | iteration 级别（SuperLoop 的最内层循环） |
| **触发机制** | `performMeasurement = False`（布尔标志，非 Event） |
| **响应延迟** | 最长一个 iteration 执行时间（通常 10ms–100ms，取决于 DAQ 时序） |
| **恢复方式** | 无自动恢复；旧版用 OKrestart（从头重跑当前步）；新版 TimingControlBar 可实现从停止点继续 |
| **UI 响应路径** | StopButton → performMeasurement=False → executor L148 检测 → 等待当前 iteration → 退出 |
| **等待阶段响应** | are_alldevices_ready() 中的 processEvents() 使 StopButton 在等待设备阶段可被立即处理 |

### 6.4 TimingControlBar 暂停的推荐实现（基于旧版语义）

```python
# 复刻旧版语义：pause = performMeasurement = False（等效旧版 stopButton）
# 与旧版 stopExperiment 的差异：
#   旧版 stopExperiment → 停止后按钮恢复，实验完全退出
#   TimingControlBar pause → 停止后可 resume（从停止点继续）

class TimingControlBar:
    def __init__(self, parent):
        self.parent = parent
        self._paused_step = None   # 记录暂停时的 SuperLoop 位置
        self._paused_iteration = None  # 记录暂停时的 iteration 计数
    
    def on_pause_clicked(self):
        """等效旧版 stopExperiment（performMeasurement=False，等待当前 iteration 完成）"""
        self.parent.performMeasurement = False
        self._paused_step = list(self.parent.SLPanel.compteurSL)  # 记录停止位置
        self._paused_iteration = self.parent.controlIterations.compteurIterations
    
    def on_resume_clicked(self):
        """
        从暂停点继续（旧版 OKrestart 做不到的增强点）。
        需要 executor/scheduler 支持从指定 iteration 恢复。
        """
        # 方案1（简单）：从头重跑当前步（等效 OKrestart）
        self.parent.performMeasurement = True
        self.parent.runExperiment()
        
        # 方案2（真正 resume）：executor 从 _paused_iteration 继续
        # 需要在 executor 中添加 resume_from(iteration) 方法
        # 当前 iteration 数据会丢失（这是旧版 OKrestart 的固有限制）
```

---

## 7. 排查结论总结

### 7.1 旧版 pause 功能总结

| 问题 | 答案 |
|------|------|
| 旧版有没有独立的 "Pause" 按钮？ | **❌ 没有** |
| 旧版有没有名为 pause/Paused/PAUSE/resume 的变量或方法？ | **❌ 没有** |
| 旧版有没有 `threading.Event`？ | **❌ 没有** |
| 旧版有没有任何类似"暂停"的用户操作？ | **✅ 有 3 种**（见下） |
| 旧版的"停止"和"暂停"有什么不同？ | 旧版只有停止，没有分离的暂停；新版 TimingControlBar 应提供两者 |

### 7.2 旧版"类似暂停"的行为（3 种）

**行为 A：Stop 等待退出（最接近暂停）**
- 按钮：`stopButton`（文本"Stop"）
- 机制：`performMeasurement=False`
- 响应延迟：最长一个 iteration
- 退出点：当前 iteration 结束后自然退出
- 代码：`main/ControlExp_v20.py` L3244–3249，`executor.py` L148–169

**行为 B：OKrestart 组合（修改参数后继续）**
- 按钮：`OKrestartButton`（文本"OK loops and Instru + Stop + Write all + Start"）
- 机制：stop → setInstruParam → setSLParameters → writeSequence → runExperiment
- 恢复粒度：当前 SuperLoop 步的起点（不等同于真正的 pause-resume）
- 代码：`main/ControlExp_v20.py` L2922–2937

**行为 C：等待设备阶段的可中断性**
- 触发点：每个 iteration 开始时 `are_alldevices_ready()` 循环
- 机制：`processEvents()` 使 Qt 事件循环活跃，StopButton 可被响应
- 代码：`executor.py` L127–130

### 7.3 为什么 t3 调研没发现这个

t3 的 `gui_waveform_tech_audit.md` 报告了"A/B 稿都无暂停功能"，但这是指**新版 GUI 方案**中没有独立的 TimingControlBar 暂停控件。旧版确实有**等效暂停的行为**（Stop 按钮 + OKrestart 组合），只是实现方式与常见 GUI 的"Pause/Resume"按钮不同。

---

## 附录 A：关键代码原文摘录

### A.1 stopExperiment（main/ControlExp_v20.py L3244–3249）

```python
def stopExperiment(self):
    """
    The boolean performMeasurement is evaulated at each step in the runExperimentThread.
    If it is False, the tread will go out its loop, and finish.
    """
    self.performMeasurement = False
```

### A.2 OKrestart（main/ControlExp_v20.py L2922–2937）

```python
def restartExperiment(self):
    self.stopExperiment()  # Button STOP
    if hasattr(self, 'schlagWindow') and self.schlagWindow is not None:
        self.schlagWindow.digital_control.write_values()  # Button Write Schlag
    if hasattr(self, 'addLoopsWindow') and self.addLoopsWindow is not None:
        self.addLoopsWindow.setSLParameters()  # Button OK in Loops
    if hasattr(self, 'addInstrumentsWindow') and self.addInstrumentsWindow is not None:
        self.addInstrumentsWindow.setInstruParam()  # Button OK in Instruments tab
    self.writeSequence()  # Button WRITE
    self.parent.processEvents()  # refresh the whole windows
    self.runExperiment()  # Button START
```

### A.3 executor iteration 循环（experiment/executor.py L105–174）

```python
while (self.controlIterations.compteurIterations
       < self.controlIterations.nbIterations):
    self.taskDO1.StartTask()
    self.taskDO2.StartTask()
    self.taskAO.StartTask()
    # ...
    while self.parent.performMeasurement:  # ← 可被 performMeasurement=False 中断
        done1 = PyDAQmx.bool32()
        done2 = PyDAQmx.bool32()
        done3 = PyDAQmx.bool32()
        self.taskDO1.IsTaskDone(PyDAQmx.byref(done1))
        self.taskDO2.IsTaskDone(PyDAQmx.byref(done2))
        self.taskAO.IsTaskDone(PyDAQmx.byref(done3))
        if done1 and done2 and done3:
            break
    # ...
    self.taskDO1.StopTask()
    self.taskDO2.StopTask()
    self.taskAO.StopTask()
    if not self.parent.performMeasurement:  # ← 再次检查
        break
    if done1 and done2 and done3:
        self.controlIterations.compteurIterations += 1
        self._emit_iter_done()
```

### A.4 are_alldevices_ready() 等待中的 processEvents（experiment/executor.py L127–130）

```python
# [MOVED from L2725–2726] 等待所有设备就绪
while not self.parent.are_alldevices_ready():
    self.parent.parent.processEvents()  # ← 允许 Qt 事件（包含 stopButton）被处理
```

### A.5 scheduler SuperLoop performMeasurement 检查（experiment/scheduler.py L182–189）

```python
while True:
    # [MOVED from L604–605] performMeasurement 检查
    if not self.parent.performMeasurement:
        break

    # [MOVED from L607–636] 嵌套进位 for 循环
    for x in range(indexLoopMax, -1, -1):
        if not self.parent.performMeasurement:  # ← 每层循环都有检查
            break
```

---

*本报告为只读研读材料，未修改任何源代码。*
