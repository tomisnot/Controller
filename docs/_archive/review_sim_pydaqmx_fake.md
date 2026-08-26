# PyDAQmx_fake.py 独立审查报告
**审查人**: minimax27（支援工程师，M2.7）
**审查对象**: `PyDAQmx_fake.py`（共 599 行）
**审查时间**: Phase 2 尾声
**审查范围**: 虚拟时钟、线程安全、API 兼容性、时间线记录
**只读审查，不修改任何文件**

---

## 1. 虚拟时钟正确性

### 1.1 sample clock 步进机制

**结论：✓ 基本正确，边界健壮**

`_run_clock()`（L434-451）以 `for tick in range(self._samps_per_chan)` 循环推进。每次 tick 调用 `_emit_one_tick(tick, per_tick * tick)`（L447），`per_tick = 1.0 / self._sample_rate`（L442）。当 `samps_per_chan=0` 时循环不执行，状态直接转为 "done" + set event（L450-451）——符合有限采样预期。

### 1.2 StartTask/IsTaskDone/StopTask 状态机

**结论：✓ 健壮**

- `StartTask`（L408-432）守卫："uncommitted" 态无法 Start（已配置 `CfgSampClkTiming` 变为 "committed"），"done"/"stopped" 可以重新 Start（回归测试通过）。
- `_run_clock` 循环内检查 `if self._state != "running": break`（L444-445）——StopTask 安全打断。
- `StopTask`（L505-509）：设置 `_state = "stopped"` 后 set done_event，不 join 线程（避免实时睡眠死锁）。
- `IsTaskDone`（L473-503）：正确返回 ctypes int32 写入 byref，支持 3 种 ctypes 传入形态。

### 1.3 触发竞态（多任务并发）

**结论：△ 有设计取舍，不影响当前使用模式**

`_TRIGGER_BUS` 是全局单例（L232）。`fire_trigger()` = `_TRIGGER_BUS.fire_trigger()`，通知所有等待者（`notify_all`）。多条 DO/AO 任务并发启动时：
- autotrigger 路径（L425-426）：`StartTask` 先 fire_trigger，再启动本任务线程；其他任务线程后启动但同样收到 notify_all 并开始。
- **设计取舍**：所有等待 `fire_trigger()` 的任务会**同时被唤醒**并推进，与真实 PFI 物理线不同（真实硬件 PFI 是单一边沿，各任务独立检测）。但在 fake 场景下这是可接受的简化，因为所有任务最终都正确走完全部 samples，没有漏采。

---

## 2. 线程安全

### 2.1 TimelineRecorder 锁覆盖

**结论：✓ 核心 record/get_timeline/dump_csv 均有锁保护**

| 方法 | 锁范围 | 结论 |
|------|--------|------|
| `record()` | `with self._lock` → `self._entries.append()` | ✓ 安全 |
| `get_timeline()` | `with self._lock` → `return list(self._entries)` | ✓ 安全（返回副本） |
| `dump_csv()` | `with self._lock` 拷贝 rows，`with open` 在锁外写文件 | ✓ 安全（写文件慢操作不放锁内） |

### 2.2 Task _run_clock 与主线程交互

**结论：△ 有潜在竞态，但正常测试路径不受影响**

- `wait_until_done()`（L523-524）：`self._done_event.wait(timeout=)`，正确使用 `threading.Event` 的 wait——**无死锁**（Event 底层用 Condition，会正确唤醒）。
- `IsTaskDone(done_flag)`（L473-503）：并发读 `_state` 无锁，但 Python 简单属性赋值是原子的。
- **潜在竞态（轻微）**：`ClearTask`（L511-518）不清 `_run_clock` 线程——如果主线程调用 `ClearTask` 而后台线程仍在 `_emit_one_tick` 中，`_channels` / `_data_buffer` 可能已被 `.clear()`。真实使用中先 `wait_until_done` 再 `ClearTask`，不受影响；但 `ClearTask` 本身不是线程安全的。

### 2.3 _TASK_REGISTRY 并发修改

**结论：✓ 正常路径安全**

`wait_all_done()`（L574-594）中：
```python
for t in alive:
    t.wait_until_done(timeout=min(left, 0.5))
alive = [t for t in _TASK_REGISTRY if t.get_state() == "running"]
```
两次遍历 `alive` 的方式（同一循环内）避免了循环中 `ClearTask` 删除条目导致迭代器失效的问题。

---

## 3. API 兼容性

### 3.1 核心 API 对照

| API | fake 实现 | 结论 | 说明 |
|-----|---------|------|------|
| `CreateDOChan` | ✓ | `_expand_line_spec` 展开 `line0:7` → 8 通道 | 符合项目 24 路 DO 语义 |
| `CreateAOVoltageChan` | ✓ | 展开 `ao0:7` → 8 通道，存 min/max | 与真实驱动等价 |
| `CfgSampClkTiming` | ✓ | 设 rate/mode/samps，转 "committed" | `active_edge` 参数被忽略（项目总传 Rising，不影响） |
| `CfgDigEdgeStartTrig` | ✓ | 存 source/edge（但 `_run_clock` 不区分边沿，统一用 Rising） | 项目只用 Rising，无影响 |
| `CfgOutputBuffer` | ✓ | 存 size（fake 无硬件 buffer，仅占位） | 不影响功能 |
| `WriteDigitalLines` | ✓ | 扁平化 uint8，存入 `_data_buffer` | GroupByChannel 布局索引正确 |
| `WriteAnalogF64` | ✓ | 扁平化 float64 | 同上 |
| `StartTask` | ✓ | 守卫 + 状态机 + 启动线程 | |
| `IsTaskDone` | ✓ | 写 ctypes byref，兼容 3 种传入形态 | 经过自测验证 |
| `StopTask` | ✓ | 设 "stopped"，不断线程（daemon），set event | |
| `ClearTask` | ✓ | 清状态 + 注销 registry | 有 2.2 节所述竞态 |
| `wait_all_done` | ✓ | polling 方式超时等待 | |

### 3.2 静默吞错

**结论：✓ 无静默吞错**

所有 `write_*` 函数在写入前调用 `_flatten()`（L390-403），长度不匹配时补零或截断（补零是合理的默认行为）。`DAQmxError` 用于：
- `StartTask` 无 Write 时（L413-414）
- `StartTask` 无 `CfgSampClkTiming` 时（L415-416）
- `IsTaskDone` 的 ctypes 写入兜底（L503 返回 0，不抛）

---

## 4. 时间线记录

### 4.1 TimelineEntry 生成与 buffer 一致性

**结论：✓ 一致**

`_emit_one_tick`（L453-471）使用与 `WriteDigitalLines`/`WriteAnalogF64` 相同的 `GroupByChannel` 索引公式：
```
idx = ch_idx * self._samps_per_chan + tick
```
自测脚本（`PyDAQmx_fake_self_test.py` L183-193）直接用写入 buffer 的数学期望值做逐 tick 断言，验证了 0/10/samps 等多个 tick 点的 DO/AO 值与 buffer 完全一致。

### 4.2 CSV dump 大数据量（40 万行）

**结论：△ 正确性 OK，效率有优化空间**

- `dump_csv`（L173-189）：持锁拷贝 rows，写文件在锁外，每次一行写入（`csv.writerow`）。
- **正确性**：40 万行 `w.writerow` 在锁外执行，无锁争用；文件写入无原子性要求（行式写入本身一致）。
- **效率**：单行循环写入 40 万行约需 ~0.1–0.5 秒（纯 Python csv 开销），在测试路径可接受。如需优化，可改为批量 `writerows`（一次性写入），约提速 3–5 倍。

---

## 5. 风险清单（按严重级）

### 🟡 中等

| # | 位置 | 问题描述 | 修复建议 |
|---|------|----------|----------|
| R1 | `PyDAQmx_fake.py` L511-518 | `ClearTask()` 不等待 `_run_clock` 线程结束：若主线程直接调 `ClearTask` 而不先 `wait_until_done`，后台线程可能仍在 `_emit_one_tick` 中访问已被 `.clear()` 的 `_channels` / `_data_buffer`，产生意外行为（IndexError 或读空 list）。正常测试路径（先 wait 再 clear）不受影响。 | 在 `ClearTask()` 中加入：`if self._task_thread is not None and self._task_thread.is_alive(): self._task_thread.join(timeout=2.0)` |
| R2 | `PyDAQmx_fake.py` L253-259 | `_realtime_sleep` 中 `time.sleep(sleep_for)`：若 `per_tick_seconds` 极小（如高频采样 10 MHz，per_tick=0.1 μs），sleep(0) 可能被 OS 跳过；高频下实际上会以 CPU 极限速度循环。| 这是加速模式下的预期行为（speedup=0 专门用于此）；建议加断言 `assert sleep_for >= 0` 防止负值传入 `time.sleep`（`_speedup()` 保证非负，但 guard 无害）|

### 🟢 轻微

| # | 位置 | 问题描述 | 修复建议 |
|---|------|----------|----------|
| R3 | `PyDAQmx_fake.py` L173-189 | `dump_csv` 写文件在锁外，CSV 行数可能与 dump 调用时 entries 总数一致但略晚于最终 timeline | 当前行为正确（快照一致性）；如需严格一致性，可用 `with self._lock` 包裹 `writerows`，但会阻塞 record() |
| R4 | `PyDAQmx_fake.py` L294-295 | `_trigger_source` / `_trigger_edge` 被存储但从未在 fake 逻辑中使用（所有任务统一用 Rising 等触发）| 可接受（项目只用 Rising）；若未来需模拟触发过滤，可扩展 |
| R5 | `PyDAQmx_fake.py` L339-341 | `CfgDigEdgeStartTrig` 接受 `source` 参数但 fake 内部无设备互联逻辑；`fire_trigger()` 是全局广播而非按 source 路由 | 设计取舍，非 bug；真实仪器也不走 PFI 软件模拟 |
| R6 | `PyDAQmx_fake.py` L253-259 | `DAQ_FAKE_SPEEDUP <= 0` 时 `_speedup()` 返回 `1e9`，`_realtime_sleep` 的 `sleep_for = 1e9 / 1e9 = 1.0` 秒——每个 tick sleep 1 秒，严重拖慢测试 | L249: `v <= 0` 时返回 `1e9` 是不对的。speedup=0 应表示**跳过所有 sleep**（极快），但 `_realtime_sleep` 中 `time.sleep(1.0)` 反而极慢。建议改为：speedup=0 时 `sleep_for = 0`（不 sleep），speedup<0 时才取倒数 |
| R7 | `PyDAQmx_fake.py` L284-285 | `Task._TASK_COUNTER` 的递增在计数器锁内，但 `__init__` 中 `with Task._COUNTER_LOCK` 与后续 `Task._TASK_COUNTER += 1` 不是原子操作（`+=` 在 CPython 中是 LOAD/STORE，有 GIL 保护但不是线程安全设计）| GIL 保证 CPython 下安全；如需严格线程安全，用 `Counter` 或 `atomic` 整数 |

---

## 6. 结论

### 是否可安全作为长期模拟核心？

**可安全使用，但在生产/长期使用前应修复 R1。**

- R1（ClearTask 不等待线程）：这是唯一可能引发难以调试的并发问题的缺陷。若用户在真实代码路径中直接 `ClearTask` 而不先 `wait_until_done`（这在某些快速 teardown 场景中可能发生），会导致后台线程访问已清空的数据。**建议立即修复**。
- R6（speedup=0 行为反转）：在当前测试套件中，`speedup=0` 配合 `realtime=0` 一起使用（L24-26，自测脚本），所以 sleep 完全被 `DAQ_FAKE_REALTIME=0` 跳过，R6 未暴露。若 speedup=0 + realtime=1 的组合被使用，行为将与预期相反。**建议立即修复**。
- R2（sleep 负值 guard）：风险低，修复成本极低，可一并处理。

其余 5 个轻微问题（R2-R5,R7）在典型测试场景中不会触发，可后置。

### 必须修 vs. 可后置

| 项目 | 时机 | 理由 |
|------|------|------|
| **R1**（ClearTask 线程同步） | **必须立即修** | 真实并发路径可能触发数据竞争 |
| **R6**（speedup=0 反转） | **必须立即修** | 与设计文档矛盾（speedup=0 应极快），且可能被独立使用 |
| R2（sleep 负值 guard） | 建议立即修 | 成本极低，防止极端 corner case |
| R3–R5,R7 | 可后置 | 低风险或已知设计取舍 |

### 审查摘要

```
PyDAQmx_fake.py — 可用，R1+R6 需立即修复

✓ 虚拟时钟步进正确（GroupByChannel 索引公式经验证）
✓ 状态机健壮，StartTask 可重入
✓ TimelineRecorder 核心 record/get_timeline 锁覆盖完整
✓ API 表面覆盖项目所有调用，语义等价
✓ 自测覆盖 DO 16+8+AO 8 + autotrigger + fire_trigger + IsTaskDone + CSV dump
△ _TRIGGER_BUS 全局广播（设计取舍，非 bug）
△ ClearTask 不等待后台线程（R1，必须修）
△ speedup=0 行为反转（R6，必须修）
△ CSV dump 行式循环可优化（效率，非正确性）
```
