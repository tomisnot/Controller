# 时序功能梳理·Controller 执行引擎视角（t32）

> 视角：**Controller 执行引擎**（scheduler / executor / 线程 / 信号）梳理时序功能。
> 作者：minimax3-gmi1（t15 6 级时间层次的延伸 / t31 通信视角作者）。
> 必读引用：`docs/study_experiment_runtime.md`（t15, 277 行）/ `experiment/scheduler.py`（335 行）/ `experiment/executor.py`（225 行）/ `experiment/feedback.py`（67 行）/ `docs/legacy_page_dao_delaygen.md`（t20）/ `experiment/ThreadRunExperiment16_Le_withelectrode.py`（127KB, 2678 行）。
> 性质：只读研读，未改任何代码；所有论断标注 `文件:行号`。
> 状态：v0.1 — 给"双机时序理解 v2"补 **Controller 端内部时序机制**的完整图。

---

## 0. TL;DR

| 维度 | 关键结论 |
|------|----------|
| **执行引擎分层** | 3 层循环：L4 SuperLoop 嵌套扫描（scheduler）→ L5 SL step（`oneSLIteration + rewrite_tasks + configInstru + configDG + execute_once`）→ L6 iteration（`executor.execute_once` 内 `StartTask×3 → 等就绪 → 'r' → IsTaskDone → StopTask×3`）|
| **3 个 performMeasurement 检查点** | ① scheduler 外层 while True 入口 L183 ② scheduler 内层 for x 入口 L188 ③ executor 内层 while performMeasurement L148 |
| **暂停/停止功能** | 引擎侧**只有 stopExperiment → performMeasurement=False**（协作式），无 pause；Detector 端 `pauseExperimentChkbx` 是图像级死等，对 Con 引擎**完全无感** |
| **反馈功能时序** | `FeedbackLoop.check_and_apply()` 在 **StopTask×3 之后、校准检查之前**（executor L178）调用；反馈系数**下一迭代生效**（已写入 AWG 内存，下次 `StartTask` 时 NI buffer 用新值）|
| **校准打断** | executor 每次 `execute_once` 结束**同步检查** `TalkToCondeTrol.dat`（executor L184-202），发现 value=1 → `performMeasurement=False` → scheduler L183 退出 |
| **时序编辑 → NI 数组** | DAO 表格编辑 → `timeInstructionDO/AO` numpy 数组 → writeSequence（L2606）→ `complete_last_column`（L2669）+ `get_task_changes`（L2705）+ `configure_digital_value`（L2379）+ `configure_analog_value`（L2421）→ WriteDigitalLines/AnalogF64 → NI 任务 armed |
| **引擎缺口** | 4 大缺口：① **无 pause 标志**（只能硬 stop）② **sim 模式不跑真实循环**（`runningThread=None`，100ms fake）③ **校准打断只读 value=1**（Det 4 个值里只认 1，2/3/4 静默忽略）④ **反馈与 Pixel_perfect 无双向确认**（Con 写 coeff 后不验证 Det 是否收到）|

---

## 1. 执行引擎时序功能清单

### 1.1 三层循环嵌套（代码级）

```
SuperLoop（L4，scheduler._run_superloop，scheduler.py:166-267）  ← 最外层
  │ performMeasurement 检查点 L183
  │ 嵌套进位 for x in range(indexLoopMax, -1, -1) L187
  │   compteurSL[x] += 1 → emit_update_SL → 越界处理 + 复位
  │ performMeasurement 再次检查 L226
  │
  └─ 每 SL 步（_do_step 等价于 L645-678）：
      1. oneSLIteration(x)  ← 改 timeInstructionDO/AO/paramInstru/paramDG 数组
      2. rewrite_tasks(x)   ← 重写 NI 数组到 parent（dataDO/dataAO/sampPerSeq）
      3. configInstru()     ← 经 bridge 把 paramInstru 下发到 30+ 设备
      4. configDelayGenerator() ← DG535 GPIB::2/5 下发延时
      5. executor.execute_once()  ← 跑 nbIterations 次 iteration（内层）
```

```
execute_once（executor.py:89-204）
  │ compteurIterations 复位 L101
  │ emit_iter_done (resetCompteurIterationsSignal) L102
  │
  └─ while compteurIterations < nbIterations L105:
      1. StartTask(DO1→DO2→AO) L109-111          ← 3 个 NI 任务 armed
      2. start_time_flag 打印启动时间 L113-118
      3. between_loop_flag 打印循环间隔 L120-125
      4. while not are_alldevices_ready() L128   ← 阻塞等所有 AWG/PulseStreamer 准备好
         + self.parent.parent.processEvents()    ← 期间可处理 GUI 事件
      5. 打印 iteration/步骤 信息 L132-134
      6. synchro_arduino.write(b'r') L140         ← 同步 Arduino 触发外部链
      7. _emit_is_ready(True) L144               ← GUI 状态条"就绪"
      8. while performMeasurement:                ← 轮询 IsTaskDone
         IsTaskDone(DO1) / IsTaskDone(DO2) / IsTaskDone(AO)  L153-155
         all done → break L157
      9. 打印迭代持续时间 L160-161
     10. StopTask(DO1→DO2→AO) L164-166          ← 关闭 burst
     11. if not performMeasurement: break L168-169
     12. compteurIterations += 1 + emit_iter_done L172-174
     13. _feedback_loop.check_and_apply() L178    ← D3 photoDiode 反馈
  │
  └─ emit_is_ready(False) L181
  │
  └─ 校准检查（同步读 TalkToCondeTrol.dat）L184-202
     value=1 → emit_calibration(step) + performMeasurement=False
```

### 1.2 每层时间粒度/控制点/可中断性

| 层级 | 粒度 | 控制点 | 可中断点 | 中断时数据状态 | 来源 |
|------|------|--------|----------|----------------|------|
| **SuperLoop** (L4) | Π(各层 nb_steps) 步 | scheduler L183 performMeasurement | 进入下一 SL 步前 | 已完成 N-1 步 + 当前步全 iteration | scheduler L183 |
| **SL step** (L5) | `oneSLIteration + rewrite + config×2 + execute_once` (~秒级) | scheduler L226 二次检查 + executor L168 | execute_once 返回后 | 当前 SL 步全 iteration 已完成 | scheduler L226, executor L168 |
| **iteration** (L6) | 单次 burst (~400ms) | executor L148 while performMeasurement | IsTaskDone 轮询内 | 当前 burst 未完成；计数器 **不递增** | executor L148, L172-174 |
| **DAO step** (L2) | 单个 µs cell | **无控制点**（硬件 burst 内部）| **不可中断**（强行 StopTask = 整 burst 中止）| 当前 burst 数据丢弃 | executor L164-166 |
| **DAQ 序列** (L3) | 整条 finite burst (~400ms) | **无控制点**（burst 内部）| **不可中断**（同 step）| 当前 burst 数据丢弃 | NI 硬件 |

### 1.3 performMeasurement 检查点全图

```python
# scheduler.py 3 个检查点
L183: if not self.parent.performMeasurement: break           # 外层 while True
L188:     if not self.parent.performMeasurement: break       # 嵌套 for x 入口
L226: if not self.parent.performMeasurement: break           # 第二次检查（for 后）

# executor.py 2 个检查点
L128: while not self.parent.are_alldevices_ready(): ...      # 等就绪（非退出）
      self.parent.parent.processEvents()                      # 让 GUI 响应
L148: while self.parent.performMeasurement:                   # IsTaskDone 轮询
      ...
L168: if not self.parent.performMeasurement: break            # iteration 末二次检查
L198: (校准触发后) self.parent.performMeasurement = False    # 主动设 False
```

**关键观察**：
- **scheduler 3 个检查点都在 execute_once 边界**（外层 + for 内层 + for 后）—— 任何检查点退出时，**当前 SL 步的 execute_once 已经完成**（包括全部 iteration）
- **executor 1 个检查点在 IsTaskDone 轮询内**（L148）—— 这个**不等 iteration 完成**，发现 performMeasurement=False 立即退出当前轮询 → StopTask×3 → break → 当前 burst **数据丢失**（不增 compteurIterations）
- **executor 1 个检查点在 iteration 末**（L168）—— 在 StopTask×3 之后，确保当前 iteration 完整结束才退出

### 1.4 引擎的 3 个 emit 信号

| 信号 | 触发时机 | 消费方 | 作用 |
|------|----------|--------|------|
| `updateCompteurSLSignal` | scheduler L193, L208 | GUI 进度条 | 更新 SL 步计数显示 |
| `updateCompteurIterationsSignal` | executor L102, L174 | GUI 进度条 | 重置/更新 iteration 计数 |
| `is_ready_signal` | executor L144 (True), L181 (False) | GUI 状态条 | 标记"可以发触发/等待 DAQ 播完" |
| `updateGUISignal` | scheduler L215, L231 | GUI DAO/AO 面板 | DAO 数组更新后通知 GUI 刷新 |
| `calibration_start_signal_running` | executor L193 | `calibrationsWindow.calibrationStart` | 校准打断信号 |

**信号注入机制**：scheduler 和 executor 的 `__init__` 都接受 `emit_*` 可调用对象（scheduler L76-80, executor L48-54），**保留原线程的触发时机**，但解耦对 Qt QThread 的直接依赖（方便无 GUI 测试）。

---

## 2. 暂停/停止功能（引擎侧）

### 2.1 现有停止机制

```python
# ControlExp_v20.py:3244-3253 stopExperiment
def stopExperiment(self):
    self.performMeasurement = False
    self.startButton.setText("Start")
    self.startButton.setEnabled(True)
    self.writeButton.setEnabled(True)
    self.stopButton.setEnabled(False)
    # 真机兜底
    if not _SIM_MODE and self.runningThread is not None:
        self.runningThread.terminate()
```

**时序特性**：
- **协作式**（不是立即杀线程）—— 设 `performMeasurement=False`，所有循环检查点（L183/188/226/148/168）在下一个自然点退出
- **iteration 末生效**（最坏情况）—— 如果正在 IsTaskDone 轮询内，下一次检查就退出 → 不会跑完当前 burst（数据丢失）
- **scheduler 三个检查点保证当前 SL 步完整**—— 任何 scheduler 检查点退出时，**当前 SL 步的 nbIterations 次 burst 都已经完成**
- **真机兜底 `.terminate()` 在 done() 之后才调**（L3259-3260）—— 不会在 burst 中途被强制杀

### 2.2 粒度对比

| 引擎 | 暂停/停止位置 | 粒度 | 数据丢失风险 |
|------|---------------|------|--------------|
| `stopExperiment` (Con 端) | performMeasurement 协作式 | **iteration 级**（含 iteration 末/不完整）| **高**（IsTaskDone 轮询内退出 = 当前 burst 数据丢失）|
| `OKrestart` 按钮 (Con 端) | Stop + 改参 + 重启 | **SL 步级**（重写参数+新 execute_once）| **高**（当前 SL 步全部丢失，从改参后起点重做）|
| **Det `pauseExperimentChkbx` (Det 端)** | `while processEvents` 死等 | **图像级**（doExperiment 返回后）| **低**（Det 端主循环卡死，但 Con 继续发 'r'，Det 端 `ser.flushInput` 把多余 'r' 清掉）|

### 2.3 引擎侧的"暂停"缺失

**整个 scheduler.py + executor.py + ControlExp_v20.py grep `pause / 暂停 / Pause` 全部 0 匹配**（除 t16 已确认）。引擎侧**没有 pause 标志位**，只有 True/False 二态的 `performMeasurement`。

**用户场景**：如果用户在 iteration 进行中想"暂停看实时图"——
- 唯一选择 = Stop（设 performMeasurement=False）
- 当前 burst 被 StopTask 中止 → **数据丢失**
- 即使想"看一眼然后继续"，**没有 resume 机制**（start 按钮启动的是完整新一次 runExperiment，从 iteration 1 重新计数）

### 2.4 t32 视角给"暂停粒度细化"的钩子

**可中断点分类**（哪些点适合作为 pause 检查点）：

| 检查点 | 当前状态 | 建议作为 pause 点？ |
|--------|----------|---------------------|
| scheduler L183（外层 while 入口）| ✅ performMeasurement 检查 | ✅ 适合"SL 步后暂停" |
| scheduler L226（外层 while 中段）| ✅ performMeasurement 检查 | ✅ 适合"SL 步后暂停" |
| executor L128（等就绪）| ✅ performMeasurement 间接（processEvents）| ⚠️ 适合"等就绪超时暂停"，但当前实现只让 GUI 处理事件不退出 |
| executor L148（IsTaskDone 轮询）| ✅ performMeasurement 检查 | ⚠️ 适合"硬停止"，但**不适合 pause**（pause 不能中止当前 burst）|
| executor L168（iteration 末）| ✅ performMeasurement 检查 | ✅ **最适合 pause 点**——当前 iteration 已完整结束 |
| executor L172-174（计数更新前）| ✅ performMeasurement 间接 | ✅ 同上 |

**核心矛盾**：
- **pause 不应丢失已完成的 burst** → 检查点必须在 iteration 末（executor L168）
- **但 pause 应在用户"想要"时立即响应** → 用户按键到 executor 末检查的最大延迟 = 1 个 burst 持续时间（~400ms）

**建议实现**：
```python
# 在 executor L168 之后增加 pause 检查
if self._pause_requested:
    # 不丢数据，等 resume
    while self._pause_requested and self.parent.performMeasurement:
        self.parent.parent.processEvents()
        time.sleep(0.05)
    # resume 后继续下一 iteration（不重置 compteurIterations）
if not self.parent.performMeasurement:
    break
```

---

## 3. 反馈功能（FeedbackLoop 时序位置）

### 3.1 反馈闭环数据流

```
Detector Pixel_perfect
  │ 示波器测 addressing 强度
  │ (HW 模式独有，sim 模式不存在)
  ▼
Detector 发 TCP (10.117.48.32:10085)
  │ messageFromPixelPerfectReceived
  │ "feedbackAmplitudeAddressingAWG{coeff}"
  ▼
Controller ExpControl (ControlExp_v20.py:1487-1502)
  │ 解析 coeff → self.coeff_feedback_amplitude_addressing_PhotoDiode
  │ self.bool_feedback_amplitude_addressing_PhotoDiode = True
  ▼
executor.execute_once 内 (L178)
  │ FeedbackLoop.check_and_apply()
  │ if bool=True:
  │   print(f"[Feedback] Addressing coeff={coeff}")
  │   self._emit_amp()   ← updateAmplitudeAddressingAWG_signal.emit
  │   bool = False
  ▼
GUI AWG 面板接收 signal
  │ updateAmplitudeAddressingAWG 槽
  │ apply coeff to AWG memory
  ▼
下一 iteration executor 调 configInstru
  │ AWG 振幅更新到内存
  ▼
下一 iteration StartTask → NI buffer 用新 AWG 振幅
```

### 3.2 FeedbackLoop.check_and_apply 时序位置

```python
# executor.py:174-181
# [D3] photoDiode 反馈闭环（StopTask 后、校准检查前）
self._feedback_loop.check_and_apply()
```

**关键时序点**：
1. **StopTask×3 已完成**（L164-166）—— 当前 iteration 的硬件 burst 已完整播完
2. **compteurIterations 已更新**（L172-174，**仅在 done1&2&3 时**）—— 反馈不会破坏计数
3. **performMeasurement 二次检查前**（L168-169）—— 如果用户 stop，反馈不会执行
4. **校准检查前**（L184-202）—— 反馈和校准互不干扰

**反馈系数何时生效**：
- `check_and_apply` 只是 `emit_amp` 信号 + 复位 bool
- 真正的 AWG 振幅更新发生在 GUI 槽 `updateAmplitudeAddressingAWG`（ControlExp_v20 L??）—— 把 coeff 写到 AWG 内存
- **下一 iteration 调 configInstru 时**（scheduler L240, after `for iter in range(nbIterations)` 完成），AWG 内存值才会被推到硬件
- 即"**下一 iteration 生效**"（不是立即）

### 3.3 sim 模式 stub

```python
# feedback.py:48-51
def check_and_apply(self):
    if self.sim_mode:
        # [SIM-VERIFIED] sim 模式：stub，不触发反馈
        return
```

**executor 构造时**（executor L77）：
```python
self._sim_mode = bool(getattr(parent, '_SIM_MODE', True))
self._feedback_loop = FeedbackLoop(parent=parent, sim_mode=self._sim_mode, ...)
```

**含义**：sim 模式完全跳过 photoDiode 反馈逻辑——`check_and_apply` 是 no-op。`coeff_feedback_amplitude_addressing_PhotoDiode` 保持初始 1.0，`bool_feedback_amplitude_addressing_PhotoDiode` 保持 False。

### 3.4 t32 视角对反馈的发现

**反馈只有"读"无"写"**：
- Con 读 Det 端发来的 coeff（`messageFromPixelPerfectReceived` L1487-1502）→ 写 Con 内部 bool
- executor 读 bool → 触发 emit_amp → GUI 写 AWG
- **没有任何"Con 通知 Det 我已收到 coeff"的反向确认**——如果 Det 端 TCP 10085 断线，Con 端不会知道（`messageFromPixelPerfectReceived` 槽只在有消息时触发）
- 这与 t31 的"反向 ack 缺口"是同一类问题

---

## 4. 校准功能（executor 校准打断机制）

### 4.1 校准时序位置

```python
# executor.py:184-202（在 execute_once 末尾，feedback 之后）
calib_file = os.path.join(DIR_INFO_EXCHANGE, 'TalkToCondeTrol.dat')
try:
    with open(calib_file, 'r') as f:
        for line in f:
            parts = line.strip().split('\t')
            if len(parts) > 0 and int(parts[0]) == 1:
                print("收到校准请求，终止当前线程")
                step = parts[1] if len(parts) > 1 else ""
                self._emit_calibration(step)
                # 重置校准文件（写回 0）
                try:
                    import generalFunc
                    generalFunc.save(calib_file, [[0]], header=None)
                except Exception:
                    pass
                self.parent.performMeasurement = False
except Exception as e:
    print(f"读取校准请求失败: {e}")
```

**关键观察**：
- **校准检查时机 = execute_once 末尾**（不是每个 iteration 末）—— 即每次"测完 nbIterations 次 burst"后才检查
- **校准请求文件路径硬编码** = `D:/Controller_Share/InfoExchange`（executor L22, 与 Det 端 `HANDCHECK_FILE = '//CONTROLLER//Controller_Share//InfoExchange'` 镜像）
- **只识别 value=1**（"开始校准"）—— Det 端发出的 value=2/3/4（"完成一个/停止/重载"）在 executor 这里**静默忽略**
- **校准响应 = emit_calibration(step) + performMeasurement=False**——emit_calibration 触发 `calibrationsWindow.calibrationStart`（ControlExp_v20 L1335），performMeasurement=False 触发 scheduler L183 退出

### 4.2 校准打断的时序链

```
Det 端 doOneshotCalibration (PyCam3 L3162)
  │ writeToCondetrolSignal.emit("4\t"+step)  ← TCP 10013
  ▼
Con 端 messageFromDetektorReceived (L1459-1482)
  │ value=4 → calibrationStart  ← 旧版 fallback
  │
  ▼ 同时文件通道：
  Det 端 (PyCam3 L3144 等)
  │ generalFunc.save(.../TalkToCondeTrol.dat, [[1, step]])  ← 文件 fallback（旧注释保留）
  ▼
Con 端 executor.execute_once 末（L184-202）
  │ 读到 value=1 → emit_calibration(step)
  │ performMeasurement = False
  ▼
scheduler 下一检查点退出
  │ L183/L188/L226 任一
  ▼
executor 退出 → thread 退出 → done() 恢复按钮
  │ （新线程未启动，等用户手动 restart）
  ▼
calibrationsWindow.calibrationStart(step) 实际加载校准参数
  │ （这是 GUI 内部的事，不在引擎循环内）
```

**关键问题**：
1. **校准打断粒度 = execute_once**——最坏延迟 = nbIterations × burst 时长（默认 5 × 400ms = 2s）
2. **只认 value=1**——如果 Det 端先发 value=2（"完成"）再发 value=3（"停止"），**Con 端会忽略**（只查 == 1）
3. **TCP 通道与文件通道是同一语义的二选一**——TCP 走 `messageFromDetektorReceived` 直接 emit（**不等 iteration 末**），文件走 `executor.L184`（**等 execute_once 末**）—— **TCP 路径比文件路径快 1 个 execute_once**

### 4.3 校准与时序引擎的耦合

**校准打断的执行顺序**：
1. `executor.execute_once` 跑完当前 SL 步的所有 iteration
2. feedback 触发（如果有）
3. 校准文件检查 → 命中 value=1 → emit_calibration + performMeasurement=False
4. `executor.execute_once` 返回 False
5. scheduler L254 之后 `if self._executor is not None: self._executor.execute_once()` 返回
6. scheduler L255 之后 `self._sync_between_loop(True)` 设置
7. scheduler 回到外层 while True → L183 检查 performMeasurement=False → break
8. scheduler `_run_superloop` 退出
9. `runningThread.run()` 结束 → `done()` 恢复按钮

**总延迟**：1 个 SL 步（= nbIterations × burst 时长 = ~2s） + 校准参数加载时间

---

## 5. 时序编辑功能（GUI 侧输入 → 引擎侧消费）

### 5.1 DAO 表格 → NI buffer 完整数据流

```
[GUI 编辑阶段]
DOPanel 24×nbSteps 状态格
  │ 点击染色 (DOPanel_1.py L367-390) → timeInstructionDO[i+1][j]
  │ 时长行 (L247-260) → timeInstructionDO[0][j]
  │ invert 复选框 (L309-323) → invertDOChart[0][i]
AOPanel 8×nbSteps 电压格
  │ 双击编辑 (L166-176) → timeInstructionAO[i][j]
labelStepDAOChart → step 名
labelActionDOChart / labelActionAOChart → 动作名

[Write 按钮触发] ControlExp_v20.py:2606-2666 writeSequence
  ① 重置计数/进度条 L2618-2626
  ② write_info_exchange (L2633) → 写 InfoCounter1.dat
     saveExpSequence (L2634) → 备份到 expParams 目录
  ③ 数组引用 (L2637-2639, 取 controlDAO.timeInstructionDO/AO 等)
  ④ nbSteps (L2645)
  ⑤ time_resolution (L2652)
  ⑥ complete_last_column (L2655, L2669-2703)
     末列电平复制首列 L2677-2684
     计算 sample_per_step_table_DO/AO L2689-2694
     末步 padding +4/+2 L2699-2700（保证 burst 整数倍）
     sampPerSeqDO/AO 累加 L2697, L2702
  ⑦ get_task_changes (L2658, L2705+)
     6 个变化 flag（nbSteps/duration/time_resolution/inversion/digital/analog）
     → 只对变化部分重配（性能优化）
  ⑧ create_memory_tables (L2660, L2576+)
  ⑨ startButton 使能 L2665

[运行时每次 execute_once 末] rewrite_tasks
  │ scheduler L256 (via _call_rewrite_tasks → parent.rewrite_tasks)
  │ 实际是把当前 timeInstructionDO/AO 重新展开成 dataDO/dataAO
  │ configure_digital_value (L2379-2419):
  │   writeDigitalData 生成 24×sampPerSeqDO（含 invert）
  │   切 DO1(16×) + DO2(8×) L2398-2399
  │   WriteDigitalLines×2
  │ configure_analog_value (L2421-2430):
  │   writeAnalogData（值变→线性斜坡，值不变→保持）
  │   WriteAnalogF64

[StartTask 阶段] executor L109-111
  │ NI 任务已 armed（WriteDigitalLines 写好的 buffer）
  │ 等 PFI6/7/0 上升沿（execute_once L140 'r' 触发的硬件链）
```

### 5.2 DelayGen → DG535 GPIB 数据流

```
[GUI 编辑阶段] WindowDelayGenerator_v2_Cheng
  8 通道 × 双沿（rising/falling）编辑
  │ delay (ns), name, offset, ref 通道
  │ add offset 复选框 (L173-175) → add_offset_check_ischecked
  │ → paramDG 二维数组
  matplotlib 脉冲时序预览 (L207-236)

[运行时每 SL 步] configDelayGenerator
  │ ThreadRunExperiment16 L2635-2660
  │ 读 paramDG (L2643) + add_offset (L2644)
  │ get_delay_table(listeDG, add_offset) (L2645)
  │ DG1 = GPIB::2, tsrc 1, dlay 2..9, {delay}e-9
  │ DG2 = GPIB::5, tsrc 1, dlay 2..9, {delay}e-9
  │ L2648-2652, L2655-2658
  │ (close GPIB at end)
```

### 5.3 SuperLoop → list_params_SL 数据流

```
[GUI 编辑阶段] AddLoopsWindow
  Add loop: paramName + step_indexes + channel_indexes + scale + nb_steps + values
  │ list_params_SL 是个 list[list]
  │ list_params_SL[x][0] = key_parameter (如 "Duration Step")
  │ list_params_SL[x][1] = step_indexes 字符串 ("all" 或 "1,2,3")
  │ list_params_SL[x][2] = channel_indexes 字符串
  │ list_params_SL[x][3] = nb_steps (int)
  │ list_params_SL[x][4] = value_list (list[float])
  
[运行时每 SL 步] scheduler L230 _call_oneSLIteration
  oneSLIteration(x, list_params_SL, compteurSL, timeInstructionDO/AO, paramInstru, paramDG, nbSteps)
  │ ThreadRunExperiment16 L29-432
  │ key_parameter = list_params_SL[x][0]
  │ paramChanged = list_params_SL[x][4][compteurSL[x]]
  │ 根据 key_parameter:
  │   "Duration Step" → timeInstructionDO[0][step_index-1] = int(paramChanged)
  │   "State DO" → timeInstructionDO[channel_index-1][step_index-1] = paramChanged
  │   "Value AO" → timeInstructionAO[channel_index-1][step_index-1] = float(paramChanged)
  │   "Delay Generator" → paramDG[line][col] = int(paramChanged)  # 需计算 (line, col)
  │   "Blue Frequency"/"Red Frequency"/.../电极 → paramInstru[j][1] = float(paramChanged)
  │   "Raman" (双参数) → paramInstru[j][1][0/1] = float(paramChanged)  # 2 个值
  │ (L104-432 共支持 45+ 种 key_parameter)

[SL 步末] scheduler L240 _config_instru
  configInstru() (ThreadRunExperiment16 L676+)
  │ 遍历 paramInstru，按 instru_name 路由到 bridge
  │ bridge.config("Red Frequency", value, ramp=True/False)
  │ (详见 t54 despacito / bridge 迁移)

[SL 步末] scheduler L247 _config_dg
  configDelayGenerator()
  │ 上节已述
```

### 5.4 时序编辑到引擎消费的"反应速度"

| 编辑 | 反应到引擎消费的链路 | 延迟 |
|------|----------------------|------|
| **DAO 表格** (24×nbSteps) | 编辑 → numpy 数组原地改 → writeSequence 全流程 → NI buffer 改 → **下次 StartTask 用新值** | **1 个 Write 按钮**（用户主动）|
| **DelayGen (16 路双沿)** | 编辑 → paramDG 改 → **下次 configDelayGenerator 调用**（每 SL 步）→ GPIB 下发 | **1 个 SL 步** (~2s) |
| **SuperLoop** (list_params_SL) | 编辑 → list_params_SL 改 → **下次 oneSLIteration 调用**（每 SL 步进位）→ 数组改 | **1 个 SL 步进位** (~2s) |
| **Instruments** (单值) | 编辑 → paramInstru 改 → **下次 configInstru 调用**（每 SL 步）→ bridge 下发 | **1 个 SL 步** (~2s) |
| **反馈 Pixel_perfect coeff** | Det 发 → bool=True → **本 iteration 末 FeedbackLoop** → emit → GUI 写 AWG → **下 iteration 末 configInstru** | **2 个 iteration 末** (~800ms) |
| **校准参数** (Det 端 cal 1/2/3/4) | Det 发 TCP → emit → 校准窗口加载 | **execute_once 末**（最多 1 SL 步 ~2s）|

**含义**：DAO 表格是"硬实时"（写完就生效），其他大部分编辑都是"软延迟 1 SL 步"。新版 GUI 需要明确告诉用户哪些参数是"立即生效"哪些是"SL 步后生效"。

---

## 6. 引擎功能缺口（4 大类）

### 6.1 暂停粒度细化缺口

**当前状态**：只有 `performMeasurement` 二态，无 `pause` 标志。

**缺口**：
- ❌ 无法"暂停看实时图然后从断点继续"——只能 Stop（数据丢失）→ 手动 restart（从 iteration 1 重新计）
- ❌ 无法"暂停修改 DAO 表格然后继续当前 SL 步"——Stop 后必须重新 Write + Start
- ❌ 无法"SL 步级暂停"——只能硬 Stop 重启整个 SuperLoop

**建议**：
- 引入 `pause_requested: bool` 标志（与 `performMeasurement` 并列）
- 在 executor L168（iteration 末）增加 pause 检查点
- GUI 侧：pause 按钮 → 设 pause_requested=True；resume → 设 pause_requested=False（**不重置 compteurIterations**）
- 暂停时 GUI 可以调用 `processEvents` 让其他交互响应

### 6.2 sim 模式不跑真实循环缺口

**当前状态**（t15 §5.3 + ControlExp_v20 L2903-2908）：

```python
# ControlExp_v20.py:2903-2908 runExperiment
if not _SIM_MODE and self.runningThread is not None:
    self.runningThread.start()
else:
    # sim-mode 下无 runningThread；100ms 后模拟"实验完成"以恢复按钮
    QtCore.QTimer.singleShot(100, self._sim_experiment_done)
```

**缺口**：
- ❌ sim GUI 点 Start **只走 100ms 假完成**——`scheduler._run_superloop` / `executor.execute_once` **完全不跑**
- ❌ 进度条不动（永远停 0/N）、TTL 图不显示、`is_ready` 信号不触发
- ❌ 新版 GUI 想要"实时显示"必须**先让 sim 模式真跑循环**

**建议**：
- sim 模式让 `runningThread = ThreadRunExperiment16(...)` 真的实例化（不检查 `_SIM_MODE`）
- `synchro_arduino` 在 sim 模式保持 None（executor 已支持）
- fake DAQ 任务（`sim/PyDAQmx_fake.py` L436-473）按 `1/sample_rate` 推进 tick → TimelineEntry
- 加 `DAQ_FAKE_REALTIME` 配置（默认 100x 速 = 1s 模拟 1.5min 实验）方便测试
- **重要前置**：反馈 stub 已就绪（feedback.py sim_mode=True 时 no-op），校准文件检查可保留（读文件 0/1 即可）

### 6.3 校准协议不一致缺口

**当前状态**：
- Det 端发 4 个 TCP 值：1=加载完成 / 2=完成一个 / 3=停止 / 4=加载请求
- Con 端 TCP `messageFromDetektorReceived`（L1459-1482）**只处理 2/3/4**（**静默忽略 1**）
- Con 端文件 `executor.L184-202` **只处理 1**（**静默忽略 2/3/4**）
- **TCP 路径和文件路径处理的值集合不同！**

**缺口**：
- ❌ Det 发 "4\tstep"（加载请求）走 TCP → Con 立即 `calibrationStart`（不等 iteration 末）
- ❌ Det 发 "1\t..."（加载完成）走 TCP → Con **静默忽略**！
- ❌ Det 发 "2\tstep"（完成一个）走 TCP → Con 立即 `loadCalibration`
- ❌ Det 发 "3\tstep"（停止）走 TCP → Con 立即 `stopCalibration`
- ❌ 文件 fallback（`TalkToCondeTrol.dat`）只查 value=1（"加载请求"）—— **Det 端 2/3/4 走文件路径会被静默忽略**（PyCam3 L3265/3322 旧注释保留的文件版代码没在 active 版本生效）

**含义**：Det 端的 TCP 通道和文件通道**不是 fallback 关系**，而是**两条独立但覆盖值不同的协议**——这是历史遗留的混乱。

**建议**：
- **统一协议值含义**：在文档明确"value=1 = 加载请求"（让文件 fallback 和 TCP 通道语义一致）
- 让 Con 端 TCP 处理**全部 4 个值**（L1459-1482 缺 value=1 分支）
- 让 Con 端 executor.L184-202 也处理全部 4 个值（或仅保留 value=1，TCP 通道承担其他 3 个）
- t31 已建议扩展协议（消息值 5/6/7=暂停/resume），可顺带修复这个不一致

### 6.4 反馈/Pixel_perfect 单向缺口

**当前状态**（feedback.py + ControlExp_v20.py:1487-1502）：
- Con 端从 Det TCP 10085 收 coeff → 写 bool → 下次 iteration feedback emit → GUI 写 AWG
- **Con 写完 AWG 后不通知 Det**——Det 端可能还在等"我收到了吗"

**缺口**：
- ❌ 反馈 ack 缺失（同 t31 §4.2）
- ❌ 反馈失败检测：bool=True 永远不会被消费（executor 崩溃 / 线程卡死）—— Det 端无法知道
- ❌ sim 模式完全没反馈逻辑——但 sim 模式本就没 photoDiode 数据源，**这个不是 bug**（已在 feedback.py L48-51 stub）

**建议**：
- emit_amp 槽里加 ACK 信号 emit → Con 端 `messageFromPixelPerfectReceived` 收 → Con TCP 给 Det 发"已收到 coeff=xxx"
- 或者：executor 维护一个 `pending_feedback_count` 计数器，定期检查是否积压（>10 个未消费 → 报警）
- **最小改动**：feedback.py L60 `self.parent.bool_feedback_amplitude_addressing_PhotoDiode = False` 之后 emit 一个"消费完成"信号给 GUI，GUI 显示在状态条"反馈已应用"

---

## 7. 对"双机时序理解 v2"的贡献

### 7.1 与 t30 (study_runtime_dual_machine) 的关系

t30 给出"双机时序控制理解 v2"——本节补**Controller 引擎内部**的时序机制，与 t30 互补：

| t30 论点 | t32 引擎视角的细化 |
|----------|-------------------|
| L4 双机周期=DAQ burst+曝光+分析+Refiller | t32 给出 burst 内部的 **iteration 循环精确步骤**（StartTask×3 → 等就绪 → 'r' → IsTaskDone → StopTask×3 → 反馈 → 校准检查）|
| 周期速率由 Detector 环节支配 | t32 指出**反馈 / 校准 / configInstru/configDG 都在 iteration 末串行执行**——这些都是"附加时间"（默认 0 但实际几十~几百 ms）|
| "is_ready" 状态由 runningThread 发出 | t32 给出 is_ready 的**精确时机**：executor L144（写 'r' 后）+ L181（execute_once 末）—— 与 Det 端 `is_ready_label_update` 联动 |

### 7.2 与 t31 (timing_review_comm) 的关系

t31 给出"通信/硬件触发链路"——本节补**引擎内部循环**的时序：

| t31 论点 | t32 引擎视角的细化 |
|----------|-------------------|
| 触发链是单向无 ack | t32 给出"无 ack 的影响"：executor L148 只能等 IsTaskDone 间接判断 Det 状态，最长阻塞 1 个 burst（~400ms）|
| 双机时间不同步无 NTP | t32 指出 Con 引擎用 `time.perf_counter()`，Det 端也用 `time.perf_counter()`——**两机时基不同**，iteration 耗时 ~400ms 是基于"硬件实测"，引擎层无显式时钟同步 |
| Con 不能远程触发 Det 暂停 | t32 给出**引擎侧完整缺失 pause**——`performMeasurement` 二态，无 `pause` 标志——即使 Con 想"软暂停"，引擎层也没法实现 |

### 7.3 与 t33 (timing_review_gui) 的关系

t33 给出"GUI 时序功能需求"——本节补**引擎能/不能响应**的能力清单：

| GUI 需求 | 引擎现状 | t32 建议 |
|----------|----------|----------|
| Pause 按钮（iteration 级） | ❌ 无 pause 标志 | 加 `pause_requested: bool`，executor L168 检查 |
| Resume 按钮 | ❌ 无 resume 概念 | 同上，resume = `pause_requested=False` |
| sim 模式实时进度 | ❌ runningThread=None | 让 sim 真跑循环（fake DAQ 任务） |
| 实时反馈状态显示 | ⚠️ emit 存在但 GUI 槽未实装 | 在 feedback.py emit 后 emit 状态信号给 GUI |
| 校准进度（多步校准） | ⚠️ TCP 4 个值已定义，Con 处理不一致 | 统一 4 个值 + 处理 value=1 |
| 反馈系数显示 | ⚠️ coeff 在 Con 内存，无 GUI 显示 | emit 状态信号带 coeff → GUI 显示 |

### 7.4 与 t34/t35 的可能接口

t34 (or-stealth 功能完整性审计) + t35 (设备数据) 还在并行跑。本节给出**3 个交叉点供他们补全**：

1. **校准 4 值的 GUI 流向**：t34 如果审计 GUI 是否显示了"value=1 加载完成"消息，会发现 Con 端 TCP 完全没处理 value=1——这与 det3 标 gap #1 重合
2. **"performMeasurement vs pause" 状态机**：t34 如果审计"停止按钮的 UI 反馈"，会发现引擎只有 True/False——是 GUI 端简化
3. **DAQ 任务 buffer 复用**：t35 如果审计"硬件 buffer 大小 vs 序列长度"，会发现 `sampPerSeqDO` 每次 `complete_last_column` 重算——这与 `get_task_changes` 的"增量重配"策略有耦合

### 7.5 t32 视角独有的 4 个新事实

1. **performMeasurement 检查点** = 3 个（scheduler L183/188/226 + executor L148/168 共 5 个，但语义分 2 类：① 退出检查 L183/188/226/168 ② 等待响应 L148/128）—— **不是所有检查点都适合作为 pause 点**（L148 强行退出 = 数据丢失）
2. **校准 value=1/2/3/4 的语义混乱**——Con TCP 只处理 2/3/4，Con 文件只处理 1，**两个通道处理的值集合不重叠**——Det 端"加载完成"消息（value=1）走 TCP 路径会被**静默忽略**！
3. **DAO 表格是"硬实时"，其他都是"软延迟 1 SL 步"**——这是 GUI 显示"已应用"标识的关键依据
4. **sim 模式 stub 已就绪但未启用**——feedback.py L48-51 已经是 no-op，但 `runningThread=None`（L966-967）让整个 sim 模式**不进入引擎循环**——A/B 稿都假设"sim 模式跑真实循环"是错的

---

## 8. 引用索引（本文档所有事实源）

### Controller 引擎（核心）

| 事实 | 位置 |
|------|------|
| scheduler 三层循环 | `Controller/experiment/scheduler.py:166-267` `_run_superloop` |
| scheduler 嵌套进位 for | `scheduler.py:187-218` |
| scheduler performMeasurement 3 个检查点 | `scheduler.py:183, 188, 226` |
| scheduler signal 注入 | `scheduler.py:76-80, 101-105` |
| scheduler `_call_oneSLIteration / _call_rewrite_tasks` | `scheduler.py:316-335` |
| executor execute_once 主循环 | `Controller/experiment/executor.py:89-204` |
| executor StartTask×3 / StopTask×3 顺序 | `executor.py:109-111, 164-166` |
| executor 写 'r' | `executor.py:140` |
| executor IsTaskDone 轮询 | `executor.py:148-158` |
| executor 反馈检查 | `executor.py:178`（调 `_feedback_loop.check_and_apply()`）|
| executor 校准文件检查 | `executor.py:184-202`（value=1 → performMeasurement=False）|
| executor 紧急 stop | `executor.py:206-224` `stop()` / `wait_done()` |
| FeedbackLoop 类 | `Controller/experiment/feedback.py:17-67` |
| FeedbackLoop sim 模式 stub | `feedback.py:48-51` |
| executor 构造 feedback 注入 | `executor.py:77-83` |
| 同步 Arduino 'r' write | `executor.py:138-142` |
| synchro_arduino 为 None 容错 | `executor.py:138` `if self.synchro_arduino is not None` |
| ControlExp.v20 三大校验入口 | `ControlExp_v20.py:2886-2909` `runExperiment` |
| stopExperiment 协作式退出 | `ControlExp_v20.py:3244-3253` |
| restartExperiment = Stop + 改参 + 重启 | `ControlExp_v20.py:2922-2937` |
| are_alldevices_ready（11 个设备）| `ControlExp_v20.py:1437-1456` |
| initialize_NIcards（3 个任务 + PFI 触发）| `ControlExp_v20.py:2285-2332` |
| configure_timing_tasks（rate/sample）| `ControlExp_v20.py:2334-2377` |
| configure_digital_value（24 路）| `ControlExp_v20.py:2379-2419` |
| configure_analog_value（8 路 + 斜坡）| `ControlExp_v20.py:2421-2430` |
| complete_last_column（首末对齐 + padding）| `ControlExp_v20.py:2669-2703` |
| get_task_changes（6 个 flag 增量重配）| `ControlExp_v20.py:2705+` |
| writeSequence（Write 全流程）| `ControlExp_v20.py:2606-2666` |
| write_info_exchange（InfoCounter1.dat 写入）| `ControlExp_v20.py:2807-2861` |
| CalibrationThread（fallback 文件轮询）| `ControlExp_v20.py:390-438` |
| messageFromDetektorReceived（只处理 2/3/4）| `ControlExp_v20.py:1459-1482` |
| messageFromPixelPerfectReceived | `ControlExp_v20.py:1487-1502` |
| AnaconData / AnaconFOM（anacon 闭环）| `ControlExp_v20.py:3080-3138` |
| oneSLIteration 完整函数 | `Controller/experiment/ThreadRunExperiment16_Le_withelectrode.py:29-432` |
| configInstru 完整函数 | `ThreadRunExperiment16_Le_withelectrode.py:676+` |
| configDelayGenerator（DG535 GPIB::2/5）| `ThreadRunExperiment16_Le_withelectrode.py:2635-2660` |

### Detector 端（关联引用）

| 事实 | 位置 |
|------|------|
| AnaconThread（DoExperiment.dat 0.5s 轮询）| `Detector/PyCam3_112_KJ_Le.py:68-98` |
| AnaconLaunch 启动延迟 | `PyCam3_112_KJ_Le.py:1694-1702` |
| ExternalComCondetrol（TCP listen 10013）| `PyCam3_112_KJ_Le.py:101-201` |
| messageFromCondetrolReceived | `PyCam3_112_KJ_Le.py:1639-1674` |
| 校准消息发出（1/2/3/4）| `PyCam3_112_KJ_Le.py:3144, 3162, 3228, 3265, 3322` |
| pauseExperimentChkbx + 死等循环 | `PyCam3_112_KJ_Le.py:1119, 4177-4179` |
| Arduino 'r' 接收 + 'e' 发送 | `PyCam3_112_KJ_Le.py:4023-4047` |
| Arduino 'c'/'t' 命令（注释 + 代码不一致）| `PyCam3_112_KJ_Le.py:2194-2211`（注释）|
| doExperiment 主流程 | `PyCam3_112_KJ_Le.py:3979-4125` |
| waitForExperimentalFrames 超时 | `PyCam3_112_KJ_Le.py:4050-4060` |
| DataPolling / CalibrationThread (Det) | `PyCam3_112_KJ_Le.py:262-355` |

### 跨任务文档

| 文档 | 引用 |
|------|------|
| t15 6 级时间层次 + 引擎总览 | `docs/study_experiment_runtime.md` |
| t16 暂停机制现状 | `docs/study_legacy_pause.md` |
| t20 DAO/DelayGen 旧版功能 | `docs/legacy_page_dao_delaygen.md` |
| t21 AWG/VSG 旧版功能 | `docs/legacy_page_awg_vsg.md` |
| t30 双机时序理解 v2 | `docs/study_runtime_dual_machine.md` |
| t31 通信/硬件触发视角 | `docs/timing_review_comm.md` |
| t33 GUI 时序需求 | `docs/timing_review_gui.md` |
| det3 通信协议（必读引用）| `docs/detector_comm_protocol.md` |
| det 汇总 | `docs/detector_summary.md` |
| engine_feedback_d1（D3 反馈设计）| `docs/engine_feedback_d1.md` |

---

## 9. 给 flash 汇总的钩子

**本文档给双机时序汇总留下的 6 个钩子**（flash 汇总时务必包含）：

1. **3 层循环 + 5 个 performMeasurement 检查点**（scheduler L183/188/226 + executor L148/168）—— 引擎内部时序骨架
2. **暂停粒度 = iteration 末**（executor L168 是唯一适合 pause 的点；L148 IsTaskDone 内不适合 = 数据丢失）
3. **反馈时序位置 = StopTask 后、校准检查前**（executor L178）—— 反馈系数下一 iteration 生效
4. **校准 value=1/2/3/4 协议混乱**——Con TCP 路径只处理 2/3/4，文件路径只处理 1，**Det "加载完成"消息（value=1）走 TCP 路径会被静默忽略**——是历史遗留 bug
5. **DAO 表格"硬实时"vs 其他"软延迟 1 SL 步"**——GUI 显示"已应用"标识的依据
6. **sim 模式 stub 已就绪但未启用**——feedback.py L48-51 / executor L77 / `runningThread=None` L966-967 三处配合 → A/B 稿"sim 模式跑真实循环"是错的，需先解 `runningThread` 限制

*本稿为只读研读，未修改任何源代码；所有论断标注文件:行号。*
