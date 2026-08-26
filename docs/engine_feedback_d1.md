# D3：反馈接通设计文档

> **目标**：在 TimingExecutor 的迭代循环末尾接入 photoDiode 反馈闭环，更新 Addressing AWG 幅度。  
> **阶段**：D3 = 最小闭环实现 + sim 冒烟 + 回归验证。

---

## 1. 现有反馈语义（代码核实）

### 1.1 数据流

```
PixelPerfect（外部软件）
    ↓ socket 消息（messageFromPixelPerfectReceived）
    ↓
ControlExp_v20.py（ExpControl）
    coeff_feedback_amplitude_addressing_PhotoDiode = float(...)
    bool_feedback_amplitude_addressing_PhotoDiode = True     ← 触发器标志
    coeff_feedback_amplitude_singleaddressing_PhotoDiode = float(...)
    bool_feedback_amplitude_singleaddressing_PhotoDiode = True
    ↓
线程（应该做）：
    if bool_feedback_XXX:
        updateAmplitudeAddressingAWG_signal.emit()
        updateAmplitudesingleAddressingAWG_signal.emit()
        bool_feedback_XXX = False
    ↓
GUI slot（已连接）：
    updateAmplitudeAddressingAWG() → AWG_window_1.updateAmplitudeAWG()
    updateAmplitudesingleAddressingAWG() → AWG_window_1.updateAmplitudeAWG()
    ↓
AWG 设备：
    coeff = parent.coeff_feedback_amplitude_addressing_PhotoDiode
    amplitude_new = 2 * min(args['amplitude'] * coeff, 1.0)  ← 安全上限
    写 C1:WVDT AMPL,amplitude_new,WAVEDATA,data 到 AWG
    bool_feedback = False
```

### 1.2 当前状态（v16 ThreadRunExperiment16）

- **Signals 已定义**（L544-545）：`updateAmplitudeAddressingAWG_signal`、`updateAmplitudesingleAddressingAWG_signal`
- **Signals 从未 emit**：反馈逻辑完全注释掉
- **GUI slot 已连接**（ControlExp_v20.py L1087-1091）
- **AWG.updateAmplitudeAWG() 已实现**（devices/awg/）

### 1.3 两路反馈

| 反馈路 | bool flag | coeff | AWG 安全上限 |
|---|---|---|---|
| Addressing（Le 用） | `bool_feedback_amplitude_addressing_PhotoDiode` | `coeff_feedback_amplitude_addressing_PhotoDiode` | 1.0 V |
| SingleAddressing（Cheng 用） | `bool_feedback_amplitude_singleaddressing_PhotoDiode` | `coeff_feedback_amplitude_singleaddressing_PhotoDiode` | 0.35 V |

---

## 2. D3 实现方案

### 2.1 新模块：`experiment/feedback.py`

```python
class FeedbackLoop:
    """
    photoDiode 反馈闭环。

    在 executor 每次迭代结束后检查 bool_feedback 标志，
    若为 True 则通过信号触发 GUI → AWG 幅度更新。

    [HW-ONLY] photoDiode/PixelPerfect 数据源在 sim 模式不存在，
    sim 模式提供 stub（coeff=1.0，不触发反馈）。
    """

    def __init__(self,
                 parent,          # ExpControl（读写 coeff/bool flags）
                 emit_amp=None,  # updateAmplitudeAddressingAWG_signal.emit
                 emit_single=None,# updateAmplitudesingleAddressingAWG_signal.emit
                 sim_mode=True,  # sim 模式 stub
                 ):
        ...

    def check_and_apply(self) -> None:
        """
        在每次迭代结束后调用（TimingExecutor.execute_once() 内，
        StopTask 之后、校准检查之前）。

        [HW-ONLY] sim 模式：coeff=1.0，bool=False，不触发。
        """
        ...
```

### 2.2 接线到 executor

在 `TimingExecutor.execute_once()` 的 StopTask 之后（校准请求检查之前）插入：

```python
# [D3] photoDiode 反馈闭环
if self._feedback_loop is not None:
    self._feedback_loop.check_and_apply()
```

### 2.3 sim stub 行为

sim 模式下：
- `coeff_feedback_amplitude_addressing_PhotoDiode` = 1.0（不调整）
- `bool_feedback_amplitude_addressing_PhotoDiode` = False（不触发）
- `_feedback_loop.check_and_apply()` 是 no-op

---

## 3. 行为不变清单

| # | 行为 | 状态 |
|---|---|---|
| FB1 | 反馈在每次迭代结束后（StopTask 后）检查 | executor._feedback_loop.check_and_apply() |
| FB2 | bool_feedback=True → 触发信号 | FeedbackLoop.check_and_apply() |
| FB3 | 信号触发后 bool 复位 | FeedbackLoop.check_and_apply() |
| FB4 | sim 模式反馈 stub（coeff=1.0，不触发） | FeedbackLoop sim_mode=True |
| FB5 | 反馈在校准请求检查之前 | executor.execute_once() 插入位置 |
| FB6 | 两路反馈（addressing / singleaddressing）各自独立 | FeedbackLoop 两路分支 |

---

## 4. 风险与回滚

### 风险 1：sim 模式无 photoDiode

**缓解**：`sim_mode=True` 参数传入，`check_and_apply()` 在 sim 模式是 no-op。

### 风险 2：反馈时机破坏时间线

**缓解**：反馈在 StopTask 之后执行，不在 NI 任务执行窗口内。

### 回滚策略

删除 `experiment/feedback.py` + 从 `executor.py` 移除 `_feedback_loop` 引用即可恢复。

---

## 5. 验证

1. `sim/feedback_smoke.py`：[SIM-VERIFIED] 喂假 coeff=0.8，断言信号被触发一次
2. `verifier A1-A11`：`--tag d3` → PASS（时间线不变，因为反馈在 StopTask 后）
3. `gates G0-G2` → 全绿

---

*文档版本：v1.0 | 2025-06-01 | D3 设计*
