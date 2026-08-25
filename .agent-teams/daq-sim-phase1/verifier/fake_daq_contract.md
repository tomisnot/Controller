# t3 (verifier) ↔ t1 (daq-faker) 接口契约 v0.1

> 起草：verifier · 抄送：captain
> 基准：`PyDAQmx_fake.py`（已落地于仓库根）+ `sim_bootstrap.py` + `PyDAQmx_fake_self_test.py`
> 目标：让 t1 在收尾前锁定 verifier 消费端，**避免返工**。
> 反馈窗口：见文末"待 t1 确认/不接受的项"。

---

## 0. 已落地的现状（基于读 `PyDAQmx_fake.py` 的事实陈述）

下列符号已经存在并通过 `PyDAQmx_fake_self_test.py` 验证：

- 模块：`PyDAQmx_fake.py`（单文件，仓库根）
- Bootstrap 入口：`sim_bootstrap.py` 提供 `enable(force=...)` / `disable()` / `status()`
- 环境变量：`SIM_MODE=1` 触发，`DAQ_FAKE_SPEEDUP` / `DAQ_FAKE_REALTIME` / `DAQ_FAKE_AUTOTRIG` / `DAQ_FAKE_TIMELINE` 控制行为
- 全局单例时间线：`PyDAQmx_fake._TIMELINE: TimelineRecorder`
- 每 tick 写入一条 `TimelineEntry{tick, time_s, kind, channel_values: List[float]}`
- `kind` 字段：`"DO"` 或 `"AO"`，按 task 创建顺序混合
- timeline 不可区分同一 kind 的多个 task（taskDO1 / taskDO2 都会写 `"DO"`），只能靠**位置顺序**或**起止 tick 区间**推回

---

## 1. verifier 需要的"消费端"接口（请 t1 维持现状或微调即可）

### 1.1 必需的"假"PyDAQmx 符号（已落地）
- `PyDAQmx.Task`（fake 版的 Task，含 `tid` / `get_state()` / `get_tick()` / `wait_until_done()` / `ClearTask()`）
- `PyDAQmx.bool32`、`PyDAQmx.byref`
- `PyDAQmx.DAQmx_Val_Rising / Falling / FiniteSamps / ContSamps / ChanPerLine / ChanForAllLines / Volts / GroupByChannel / GroupByScanNumber`
- `PyDAQmx.DAQmxError`（项目目前未用，但保留无害）

### 1.2 timeline 记录器（已落地，建议**保持原签名**）
- 模块级：`PyDAQmx_fake.get_timeline() -> List[TimelineEntry]`
- 模块级：`PyDAQmx_fake.dump_timeline_csv(path: str) -> None`
- 模块级：`PyDAQmx_fake.reset_timeline() -> None` / `reset_all() -> None`
- 模块级：`PyDAQmx_fake.fire_trigger() -> None`
- 数据类：`PyDAQmx_fake.TimelineEntry(tick: int, time_s: float, kind: str, channel_values: List[float])`

> **verifier 承诺**：只读 `tick / kind / channel_values` 三个字段；`time_s` 只用于人类可读报告。**不**依赖 `kind` 区分 taskDO1 vs taskDO2（verifier 端会按 `tick` 范围切片 + 与 expected DO1/DO2 buffer 长度对齐）。

### 1.3 SIM_MODE 加载入口（已落地）
- 主程序入口最顶：`from sim_bootstrap import enable; enable()`
- verifier 自己的脚本会**复用同一入口**（不需要新接口），但**需要你这边保留** `force=True` 跳过环境变量检查的能力（自测里已有 `enable(force=True)` 路径）

---

## 2. verifier 需要 t1 提供的"分析辅助"接口（**新增** / **若已有则无需新写**）

下面是我目前**没有**在 `PyDAQmx_fake.py` 看到、但 t3 跑得舒服需要的小工具；**多数情况下用现有 API 自己拼就够了**，请你确认每条是否需要 t1 暴露，还是 t3 自己从 `get_timeline()` 派生：

| ID | 我想要的小工具 | 我能不能从已有 API 派生？ | 需要 t1 暴露吗？ |
|---|---|---|---|
| F1 | `split_timeline_by_kind() -> (do_entries, ao_entries)` | ✅ yes（按 `kind` 过滤） | ❌ 不需要 |
| F2 | `split_do_by_task(do_entries, expected_dos_per_task: dict[int,int]) -> dict[tid, entries]` | ⚠️ 部分——`TimelineEntry` 没有 `tid`，只能**按顺序 + buffer 长度**切片 | **🟡 可选**：若 t1 愿意给 `TimelineEntry` 加 `tid: int` 字段（task_id），verifier 端会简单很多；**否则** verifier 用"FIFO 切片"也能跑 |
| F3 | `get_timeline_for_task(tid_or_kind_seq: int) -> List[TimelineEntry]` | ❌ 没有 task 标签时不可能 | 同 F2 |
| F4 | `dump_timeline_csv_per_task(dirpath: str) -> dict[tid, str]`（按 task 拆分 csv） | ✅ 可以事后用 pandas split | ❌ 不需要 |
| F5 | `wait_all_done(timeout: float) -> bool`（跨多 task 等全部 done） | ❌ 没有 | **🟢 推荐**：verifier 需要在断言前"等所有 task 走完"，目前要逐个 `wait_until_done`；一个小工具就够 |
| F6 | `summary() -> dict`（返回总 entry 数 / 各 kind 计数 / 起止 tick） | ✅ 可以从 `get_timeline()` 算 | ❌ 不需要 |
| F7 | `iter_by_kind_pair()`（DO 和 AO 按时钟对齐 zip 起来） | ✅ 假设两个 task 共享软件时钟且同步启动，按 tick 配对 | ❌ 不需要 |

> **结论**：除 F2 之外 verifier 都能自己写；**F2 我建议 t1 给 `TimelineEntry` 加 `tid: int` 字段**（单字段加，不破坏现有 API），回报是 verifier 不需要写"按 buffer 长度切片"这种脆弱逻辑。**但 t1 若觉得侵入大，verifier 用 FIFO 切片也 OK**，只是断言代码稍丑。

---

## 3. per-iteration 切片方式（**请 t1 拍板**）

`ThreadRunExperiment16_Le_withelectrode.py` 会在一个线程循环里反复 StartTask / wait / StopTask 多次（nbIterations 次）。**Fake DAQ 端如何组织 timeline**？

**我推荐方案 A（与现有代码最兼容）**：

> - Fake DAQ 把所有 iteration 的所有 tick 追加到同一份 `TimelineRecorder`（不区分 iteration）
> - `TimelineEntry` 暂时**不**带 iteration 字段
> - verifier 端用"已知 `sampPerSeqDO/AO` + `nbIterations` 推回：每 `nbIterations` 个连续 chunk 是 1 个 iteration 的 buffer"做切片

**如果 t1 更想加 iteration 字段**（侵入更大但语义更清晰）：

> - `TimelineEntry` 新增 `iteration: int`（0-indexed）
> - `dump_timeline_csv` 的 header 增列
> - 已有 `PyDAQmx_fake_self_test.py` 的断言可能需要更新

**请 t1 选一个**（默认 = A，回邮件 = B）。

---

## 4. 一组消费端的最小用例（用于 t1 自验"verifier 跑得通"）

下面这段伪代码是 t3 最终会跑的；**若 t1 改动 timeline 结构导致这段跑不通，请第一时间反馈**：

```python
# 假定 ControlExp_v20 已经做完 complete_last_column + writeDigitalData + writeAnalogData
# 且已经在 SIM_MODE=1 下导入 PyDAQmx_fake

from sim_bootstrap import enable
enable()
import PyDAQmx
import PyDAQmx_fake as _fake

# 期望数据（verifier 自己算）
expected_do = [...];  # 长度 = 16 * sampPerSeqDO  (taskDO1 16 路)
expected_do2 = [...]; # 长度 = 8  * sampPerSeqDO  (taskDO2  8 路)
expected_ao = [...];  # 长度 = 8  * sampPerSeqAO  (taskAO   8 路)

# 跑一次（ControlExp_v20 已写过 buffer 并 StartTask）
# ... 等所有 task 走完 ...
# _fake.wait_all_done(timeout=...)  # 如果 t1 暴露 F5
for t in [taskDO1, taskDO2, taskAO]:
    t.wait_until_done(timeout=10.0)

# 拉取
timeline = _fake.get_timeline()                # List[TimelineEntry]
do_entries = [e for e in timeline if e.kind == "DO"]
ao_entries = [e for e in timeline if e.kind == "AO"]

# 按创建顺序切片（FIFO 切分）
samp = expected_samp_per_seq_do
do1 = do_entries[:samp]
do2 = do_entries[samp:2*samp]
dox = do_entries[2*samp:]  # 应为空（无多余 DO 任务）

# 重组为 buffer：每个 entry.channel_values 是一次 tick 的全通道快照
# 因此重组 = np.array([e.channel_values for e in do1]).T  (shape: 16 × samp)
import numpy as np
got_do1 = np.array([e.channel_values for e in do1]).T  # (16, samp)
got_ao  = np.array([e.channel_values for e in ao_entries]).T  # (8, samp_ao)

# 断言
assert got_do1.shape == (16, samp)
np.testing.assert_array_equal(got_do1, np.asarray(expected_do).reshape(16, samp))
np.testing.assert_allclose(got_ao, np.asarray(expected_ao).reshape(8, expected_samp_per_seq_ao), atol=1e-9)
```

> t1 的 `PyDAQmx_fake_self_test.py:174-184` 已经把"D1 buffer 反查"的语义写对了，verifier 的需求与之一致，**没有歧义**。

---

## 5. 时间线记录器返回结构的最终约定

**当前（已落地）**：
```python
@dataclass
class TimelineEntry:
    tick: int
    time_s: float
    kind: str            # "DO" | "AO"
    channel_values: List[float]  # DO: 0/1（cast 成 int 即可），AO: 伏特
```

**t1 推荐保持现状**。**t1 若加 tid 字段（见 §2 F2）请加在最后并提供默认值**，避免破坏现有 dataclass 实例化点。

**verifier 端**只用 `tick / kind / channel_values` 三个字段；`time_s` 仅在生成可视化报告时使用。

---

## 6. 性能 / 内存预算（verifier 跑测试用例的预期量级）

- 1expParams_test：sampPerSeqDO ≈ 400632，sampPerSeqAO ≈ 200314
- `nbIterations = 1`：timeline 长度 ≈ 600946 条 entry
- 1entry × 4 字段 × (8 or 24 通道 float) ≈ < 100 MB 内存，verifier 端 OK
- 单次完整 run 期望耗时（`DAQ_FAKE_REALTIME=0`）< 5 s
- **请 t1 在 `wait_all_done(timeout=...)` 默认 timeout 给到 30 s**（多 iteration 时留余量）

---

## 7. 待 t1 确认/不接受的项

| # | 项 | 我的建议 | t1 的决定 |
|---|---|---|---|
| Q1 | §2 F2 `TimelineEntry.tid` 字段 | **建议加** | ⬜ |
| Q2 | §3 per-iteration 切片方案 | **方案 A**（不加 iteration 字段） | ⬜ |
| Q3 | §2 F5 `wait_all_done()` | **建议加** | ⬜ |
| Q4 | `wait_all_done` 默认 timeout | 30.0 s | ⬜ |
| Q5 | 任何对 `dump_timeline_csv` header 的改动 | 尽量不动；若必须改，header 改列名而不是改列数 | ⬜ |

> 若 Q1/Q3 都不做，verifier 用 FIFO 切片 + 逐个 `wait_until_done` 也能跑——只是断言代码稍长。**这不是阻塞项**，可以延后到 t3 实施时再回来补。

---

## 8. 收尾自检清单（t1 完成前自查）

- [ ] `python PyDAQmx_fake_self_test.py` 仍 PASS
- [ ] `python sim_bootstrap.py --enable` 输出 `bootstrap_done: true`
- [ ] `PyDAQmx_fake.dump_timeline_csv(...)` 生成的 csv 第一行仍是 `tick, time_s, kind, ch0..ch23`
- [ ] 若 Q1 加了 `tid`：csv header 是否同步增列 + 自测脚本是否仍通过

---

verifier · 起草于 2025-XX-XX
