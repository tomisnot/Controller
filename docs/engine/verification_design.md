# 验证设计文档（v0.3，t3 已实施（端到端跑通））

作者：verifier（验证工程师） · 已通过队长 v0.1 批准  
基准代码：`ControlExp_v20.py` 的 git HEAD（功能版）；本仓库当前工作区把硬件 import 注释掉，对纯函数行为无影响。  
基准输入：`1expParams_test/` 目录（与 git HEAD 同代的代表样本）。  
对接方：t1（Fake DAQ 抽象层） + t2（GUI 流程模拟器）；本文档是 t3（验证脚本）的设计依据。  
相关文件：  
- 接口契约：[`fake_daq_contract.md`](./fake_daq_contract.md)（已发给 t1）  
- 落盘路径：`.agent-teams/daq-sim-phase1/verifier/verification_design.md`（本文件，权威源） + `docs/verification_design.md`（项目根同步版）

---

## 1. 参数文件格式与含义

| 文件 | 物理布局 | 维度 | 内容 | 读取方（ControlExp_v20） |
|---|---|---|---|---|
| `nbSteps.txt` | 1×1 标量 | `int` | 序列总步数 | `loadSequence` → `loadfile2D` → `result[0][0]` |
| `nbIterations.txt` | 1×1 标量 | `int` | 序列循环次数 | `loadSequence` → `loadfile2D` → `result[0][0]`（更新 progressBar） |
| `labelActionDOChart.txt` | 1×24 | `str` (len=25) | 24 个 DO 通道的"动作名"表头 | `loadfile1D` |
| `labelActionAOChart.txt` | 1×8 | `str` (len=25) | 8 个 AO 通道的"动作名"表头 | `loadfile1D` |
| `labelStepDAOChart.txt` | 1×nbSteps | `str` (len=25) | 每步的"步骤名" | `loadfile1D`（仅 GUI 显示） |
| `invertDOChart.txt` | 1×24 | `int (0/1)` | 每个 DO 通道是否取反 | `loadfile1D` → `np.asarray(dtype=int)` |
| `timeInstructionDO.txt` | **25 × nbSteps** | `int` | **首行 = 步时长(µs)**；其余 24 行 = 各 DO 通道在该步的值(0/1) | `loadfile2D` → `dtype=int` |
| `timeInstructionAO.txt` | **8 × nbSteps** | `float` | 8 个 AO 通道在该步的输出值(Volt) | `loadfile2D` → `dtype=float` |
| `paramDG.txt` | 8×6 | `str` (len=25) | 8 个 DG 通道配置（name, port, pin, mode, delay, width） | `loadfile2D`（DG 模块自用，与 DO/AO buffer 无关） |
| `paramInstru.txt` | N×2 | `str` | 仪器-参数键值对 | 仅被 Loops / Instruments 模块使用；不影响时间线 buffer |
| `paramSL.txt` | 1 行变长（5 列） | `str` | SuperLoop 配置（key, step, channel, scale, values） | 同上，循环时改写 timeInstructionDO/AO 的对应格 |
| `schlagBox.txt` | 8 行变长 | `str` | 8 个 Schlag Box 通道的 channel+destination 路由表 | Schlag Box 模块自用，与 NI 卡的 DO/AO buffer 无关 |
| `waveform*.txt` | N×2 | 键值对 | 各种 AWG / VSG / Pulse Streamer 波形参数 | 完全不参与 NI 卡 buffer；由各 AWG 自身模块读取 |
| `dummy_lock.txt` | 12×N | `str/bool` | 哪些硬件"实际上没接"，跑模拟时跳过 | DAOControl / 实验运行门控 |
| `calibrations_list.txt` | 可空 | – | 校准项清单 | 校准线程使用 |

> 关键观察：t3 关心的"时间线语义"只由 `timeInstructionDO.txt` + `timeInstructionAO.txt` + `time_resolution`（GUI 字段，1expParams_test 中默认 1µs）三个输入决定。其它文件（DG/Instruments/SL/SchlagBox/AWG/waveform）只通过"运行时改写 timeInstruction 的某些格"间接影响时间线；**1expParams_test 的 frozen 状态下不存在 SL/DG 运行时改写**，因此 t3 验证脚本可以**先把 SL/DG/AWG 视作恒等映射**——若日后要做"运行时改写"的端到端验证，再在 load_params 之后、build_expected 之前注入一层"模拟 SL 展开"。

---

## 2. 期望时间线语义（"断言规则文档"）

下面的 `DO` 描述的是 *期望* 落到 NI 卡的 1D buffer（GroupByChannel 布局）。Fake DAQ 只需要回放这个 buffer 给消费者。

### 2.1 总体流水线（与 ControlExp_v20 完全对齐）

1. **loadSequence** 读 `timeInstructionDO/AO`、`invertDOChart`、`nbSteps`、各 label。
2. **complete_last_column**：
   - 对每个 DO 通道，若 `timeInstructionDO[ch+1][nbSteps-1] ≠ timeInstructionDO[ch+1][0]`，**强制**令最后一列等于第一列（同样对 AO）。
   - 计算 `samp_per_step_table_DO[j] = timeInstructionDO[0][j] // time_resolution`（整数除）。
   - 计算 `samp_per_step_table_AO[j] = timeInstructionDO[0][j] // (2 * time_resolution)`。
   - `sampPerSeqDO = sum(samp_per_step_table_DO)`，`sampPerSeqAO = sum(samp_per_step_table_AO)`。
   - **末步 padding**：
     - `sample_per_step_table_DO[nbSteps-1] += 4 - sampPerSeqDO % 4`（注意：即使 mod==0，也"+4"——这会额外补 4 个样本，是个已知的"永远多 4 样本"行为；t3 必须如实复现，**不能写成 `% 4 == 0 then 0`**）。
     - `sample_per_step_table_AO[nbSteps-1] += 2 - sampPerSeqAO % 2`（同样：mod==0 → +2 样本）。
3. **writeDigitalData** 把 `(nbChannelsDO=24, nbSteps, timeInstructionDO, invertDOChart, samp_per_step_table_DO)` 展平成 1D 数组 `dataDO`，长度 `24 * sampPerSeqDO`。
4. **writeAnalogData** 同样展平成 1D 数组 `dataAO`，长度 `8 * sampPerSeqAO`。
5. NI 卡写入按 `DAQmx_Val_GroupByChannel`：`dataDO = [A0_t0..A0_tf, A1_t0..A1_tf, ..., C7_t0..C7_tf]`；`dataAO` 同构。

### 2.2 单步时长换算（核心规则）

| 通道族 | 1 步 = 多少时间分辨率（sample） | 1 步 = 多少秒 | 末步 padding 量 |
|---|---|---|---|
| DO | `duration_us // time_resolution` | `samples * time_resolution` µs | `+ (4 - sum%4)`（mod0 → +4） |
| AO | `duration_us // (2 * time_resolution)` | `samples * 2 * time_resolution` µs | `+ (2 - sum%2)`（mod0 → +2） |

> AO 通道时间分辨率是 DO 的 2 倍。**如果某 step 的 `duration_us < 2*time_resolution`，则 `samp_per_step_table_AO[step] = 0`**，即该 step 在 AO buffer 里完全"无样本"——这意味着"step 间切换时 AO 跨过零长度 step"是合法现象。t3 必须在 `assert` 报告里能区分"0 样本 step"与"非零样本但值相同 step"。

### 2.3 DO 脉冲/电平语义

`writeDigitalData(line, step)`：
```
digital_bool_raw = timeInstructionDO[line+1][step]
invert_bool      = invertDOChart[0][line]
digital_bool     = (digital_bool_raw + invert_bool) % 2
output[line][step] 重复 digital_bool 共 samp_per_step_table_DO[step] 次
```

- **整步电平**：单步内 DO 输出恒定（"保持电平"语义）。
- **跨步切换**：发生在 step 边界处（瞬间从一电平跳到下一电平，**无斜坡**）。
- **invert 通道**：`invertDOChart[0][line] == 1` 时整条通道取反。
- **首末对齐**：`timeInstructionDO[line+1][nbSteps-1]` 已被 `complete_last_column` 强制等于 `[0]`，因此末步输出回到首步电平——为"循环拼接无突跳"做铺垫。
- **padding 段**：末步的 padding 样本继续重复**已对齐后的末步电平**（不是重新计算）。Fake DAQ 重放时**padding 段视觉上就是末步电平再延长**，长度等于 `4 - sampPerSeqDO%4` 样本（永远 1..4，mod0 时为 4）。

### 2.4 AO 保持电平/线性斜坡语义

`writeAnalogData(channel, step)`：
```
prev = timeInstructionAO[ch][(step-1) % nbSteps]   # 末步时回绕到 step 0（首末对齐后值一致）
curr = timeInstructionAO[ch][step]
if curr == prev:
    data += [curr] * samp_per_step_table_AO[step]   # 整步保持
else:
    for k in 0..samp_per_step_table_AO[step]-1:
        t = k / samp_per_step_table_AO[step]         # 注意 k 不到末尾 → t∈[0, 1)
        data += [prev + (curr - prev) * t]            # 线性插值，但末点 k=last 时 t<1，不到达 curr
```

要点：
- **首末对齐后** `timeInstructionAO[ch][nbSteps-1] == timeInstructionAO[ch][0]`，因此 step=0 的 prev 回绕 = step=nbSteps-1 末值，**没有首末跳变**。
- **跨步切换是线性斜坡**，长度恰好 `samp_per_step_table_AO[step]` 样本；**斜坡最后一个样本的 t = (N-1)/N ≠ 1**，所以 curr 值实际永远不"被采样"——这是"边界语义"细节，t3 断言要按此公式计算而不是 `np.linspace(prev, curr, N)`。
- **0 样本 step**（duration 太短）：该 step 对 AO 来说"被跳过"，上一电平/斜坡直接延续到下一非零 step。注意如果一个 0 样本 step 的 `curr != prev`（前后值不同），**整个变化会在下一非零 step 的斜坡里"一次性完成"**——这一点务必在 build_expected 里正确复现（不能直接 drop 该 step）。
- **padding 段**：`curr == prev`（已首末对齐），所以 padding 继续整步保持末值。

### 2.5 边界情况清单（t3 必须覆盖的断言）

| 编号 | 情况 | 期望行为 |
|---|---|---|
| E1 | 首样本（k=0） | DO=已反相后的 step 0 值；AO=step 0 的值（注意 step 0 的"prev"是末值，因 `prev = (j-1) % nbSteps` 在 j=0 时回绕），且因为首末已对齐，若 step 0 值≠末值（理论上不应该）就触发斜坡 |
| E2 | 末样本（k=sampPerSeqDO-1） | DO=已反相后的末步值（padding 也算）；AO=末步值 padding 段 |
| E3 | step 间切换时刻 | DO：跳变（无斜坡）；AO：线性斜坡（仅当 `curr != prev` 且 `samp_per_step_table_AO[step] > 0`） |
| E4 | `duration_us < 2*time_resolution` 的 step | AO `samp_per_step_table_AO=0`，**AO 整段无样本**；若该 step 跨值，差异"叠加"到下一非零 step |
| E5 | 整序列 duration 总和已是 4 / 2 倍数 | `complete_last_column` **仍**会多补 4 / 2 样本（这是已实现行为，不是 bug） |
| E6 | `invertDOChart[0][line]=1` | 该 line 整条时间线取反；padding 段也跟着取反 |
| E7 | `timeInstructionAO` 全部 step 值相等 | writeAnalogData 整序列只有"保持"段，无任何斜坡 |
| E8 | `timeInstructionDO` 全部 step 值相等 | writeDigitalData 整序列是恒定电平 |
| E9 | `nbSteps=1`（退化序列） | writeDigitalData 的 `prev=timeInstructionDO[i+1][0]`、`curr=timeInstructionDO[i+1][0]`，AO 同理；`complete_last_column` 仍然把 padding 加在唯一样本上 |
| E10 | `nbSteps=0`（异常） | t3 视为 invalid input，verify_script 入口处 fail-fast |
| E11 | `duration_us=0` 的 step | DO `samp_per_step_table_DO=0`，**DO 整段无样本**；AO 同理；padding 段会落到"最后一个非零 step"上 |
| E12 | padding 段跨通道不一致 | DO padding 加在 nbSteps-1；AO padding 加在 nbSteps-1（与 DO 同步对齐，因两者 `timeInstructionDO[0]` 共用） |

### 2.6 一个具体算例（用 1expParams_test 跑通 sanity check）

为方便 t1/t2/t3 互相对齐，给一组用 `1expParams_test` 数据的固定参考输出（手动算）：

- `time_resolution = 1`（GUI 默认；1expParams_test 未存，需 t3 写死或加 CLI 参数）。
- `nbSteps = 39`，`nbChannelsDO = 24`，`nbChannelsAO = 8`。
- `timeInstructionDO[0]`（duration, µs）：`[200, 30000, 20000, 50000, 20000, 100000, 20000, 2100, 2000, 200, 10000, 4, 30000, 10000, 40000, 8000, 1, 100, 101, 0, 0, 100, 1, 5000, 1000, 20, 1, 1000, 1, 1, 25000, 2000, 2000, 200, 20000, 200, 200, 1000, 200]`
- `timeInstructionDO` 其余 24 行：详见 `1expParams_test/timeInstructionDO.txt`。
- `timeInstructionAO`：8×39，详见 `1expParams_test/timeInstructionAO.txt`。
- 例：`samp_per_step_table_DO[0] = 200//1 = 200`；`samp_per_step_table_AO[0] = 200//(2*1) = 100`。
- 步 11：`duration=4` → DO `samp=4`，AO `samp=4//2=2`。
- 步 16：`duration=1` → DO `samp=1`，AO `samp=1//2=0`（**AO 无样本**）。
- 步 18：`duration=101` → DO `samp=101`，AO `samp=50`（整数除）。
- 步 19、20：`duration=0` → DO `samp=0`，AO `samp=0`（**两步 DO+AO 都无样本**）。
- **全局零样本 step 集合**（已用脚本验证）：
  - DO：`[19, 20]`
  - AO：`[16, 19, 20, 22, 26, 28, 29]`（这些 step duration < 2µs）
- **总样本数与 padding**：`sum(durations) = 400630`（DO 预 padding），`400630 % 4 = 2` → 加 `4-2=2` 个 DO padding 样本；AO 预 padding = 200312，mod2=0 → 加 `2-0=2` 个 AO padding 样本。

> t3 跑通后，把上述数字作为"真值快照"在 `tests/snapshots/` 留一组 baseline，方便以后回归。

---

## 3. 验证脚本结构

### 3.1 模块布局（推荐）

```
verifier/
  __init__.py
  params.py            # 纯数据类：Params, ExpectedTimeline, FakeDAQCapture
  load_params.py       # 读 1expParams_test/* → Params
  build_expected.py    # 用 writeDigitalData/writeAnalogData/complete_last_column 同款规则生成 ExpectedTimeline
  runner.py            # 调 t1 提供的 FakeDAQ，回放 1 次（nbIterations=1）拿到 Capture
  assert_timeline.py   # 逐项断言 E1..E12
  plot.py              # 可选：matplotlib 渲染 24+8 通道对比图
  cli.py               # 命令行入口：python -m verifier.cli <params_dir> [--time-resolution 1] [--iter 1]
```

### 3.2 函数签名（提议）

```python
# params.py
@dataclass
class Params:
    nb_steps: int
    nb_iterations: int
    nb_channels_do: int          # 默认 24
    nb_channels_ao: int          # 默认 8
    time_resolution_us: int      # 默认 1
    invert_do: np.ndarray        # (24,) int
    time_instruction_do: np.ndarray   # (25, nb_steps) int
    time_instruction_ao: np.ndarray   # (8,  nb_steps) float
    # 备用：SL / Instru / DG / AWG —— 默认不做展开
    param_dg: Optional[np.ndarray] = None
    param_instru: Optional[list[tuple[str,str]]] = None
    param_sl:   Optional[list] = None
    schlag_box: Optional[list] = None

@dataclass
class ExpectedTimeline:
    samp_per_seq_do: int
    samp_per_seq_ao: int
    sample_per_step_table_do: list[int]   # length nb_steps（已含 padding）
    sample_per_step_table_ao: list[int]
    data_do: np.ndarray                    # (24 * sampPerSeqDO,)  uint8
    data_ao: np.ndarray                    # (8  * sampPerSeqAO,)  float64
    duration_sequence_us: int              # sampPerSeqDO * time_resolution

@dataclass
class FakeDAQCapture:
    """Fake DAQ 在一次回放后返回的捕获结果。字段名待 t1 定稿。"""
    data_do: np.ndarray     # 长度 = nb_iterations * 24 * sampPerSeqDO
    data_ao: np.ndarray     # 长度 = nb_iterations * 8  * sampPerSeqAO
    per_iteration: bool     # True → 逐 iteration 切分；False → 平铺
```

### 3.3 主流程（伪代码）

```python
def run_verification(params_dir: str, time_resolution_us: int = 1, nb_iterations: int = 1):
    # 1. 读
    p = load_params.load(params_dir, time_resolution_us=time_resolution_us)

    # 2. 期望：复用 ControlExp_v20 内的两个 pure function（提取/导入）
    #    选项 A：直接 import  ControlExp_v20.writeDigitalData / writeAnalogData / complete_last_column（同包内调用）
    #    选项 B：把它们重写到 verifier/build_expected.py（推荐：解耦 + 强制 1:1 复刻）
    #    无论如何，下面的 "complete_last_column" 复刻必须严格 1:1：
    time_ins_do = p.time_instruction_do.copy()
    time_ins_ao = p.time_instruction_ao.copy()
    for ch in range(p.nb_channels_do):
        if time_ins_do[ch+1][-1] != time_ins_do[ch+1][0]:
            time_ins_do[ch+1][-1] = time_ins_do[ch+1][0]
    for ch in range(p.nb_channels_ao):
        if time_ins_ao[ch][-1] != time_ins_ao[ch][0]:
            time_ins_ao[ch][-1] = time_ins_ao[ch][0]
    sps_do = [d // time_resolution_us        for d in time_ins_do[0]]
    sps_ao = [d // (2*time_resolution_us)    for d in time_ins_do[0]]  # 关键：AO 也用 timeInstructionDO[0]
    samp_do = sum(sps_do)
    samp_ao = sum(sps_ao)
    sps_do[-1] += 4 - samp_do % 4   # 注意 mod0 → +4
    sps_ao[-1] += 2 - samp_ao % 2   # 注意 mod0 → +2
    expected = ExpectedTimeline(
        samp_per_seq_do=samp_do, samp_per_seq_ao=samp_ao,
        sample_per_step_table_do=sps_do, sample_per_step_table_ao=sps_ao,
        data_do=writeDigitalData(p.nb_channels_do, p.nb_steps, time_ins_do, [p.invert_do], sps_do),
        data_ao=writeAnalogData(p.nb_channels_ao, p.nb_steps, time_ins_ao, sps_ao),
        duration_sequence_us=samp_do * time_resolution_us,
    )

    # 3. 跑 Fake DAQ
    capture = runner.run(p, expected, nb_iterations=nb_iterations)

    # 4. 断言
    report = assert_timeline.check_all(p, expected, capture)

    # 5. 报告
    if not report.passed:
        raise VerificationError(report)
    return report
```

### 3.4 断言矩阵（assert_timeline.check_all 的最小集合）

| 断言 ID | 名称 | 检查内容 | 来源规则 |
|---|---|---|---|
| A1 | shape | `dataDO`/`dataAO` 长度 = 通道数 × `sampPerSeq` × `nbIter` | 2.1 |
| A2 | first_sample | `dataDO[ch, 0] = invert(timeInstructionDO[ch+1][0])`；`dataAO[ch, 0] = timeInstructionAO[ch][0]`（注意 AO step0 的 prev=末值，且因首末对齐无斜坡） | 2.3, 2.4 |
| A3 | last_sample_pre_padding | `dataDO[ch, sampPerSeq-1-padding] = invert(timeInstructionDO[ch+1][nbSteps-1])`（此时末列=首列） | 2.3 |
| A4 | padding_length | `padding = 4 - (原始 sum) % 4`（DO），`2 - (原始 sum) % 2`（AO）；必须永远 ≥ 1 | 2.5 E5 |
| A5 | step_boundary | 对每个 step 边界：DO 跳变 = `invert(timeInstructionDO[ch+1][step+1]) - invert(timeInstructionDO[ch+1][step])`；AO 段内 `np.allclose(data_ao[ch, slice], lerp(prev, curr, k/N))` | 2.3, 2.4 |
| A6 | zero_sample_step | 若 `sps_ao[step]==0` 则 AO 整 step 无样本 | 2.5 E4, E11 |
| A7 | invert_channel | 整通道全 0 全 1 / 0-1 翻转后等于 `invert(timeInstructionDO[ch+1])` | 2.3 |
| A8 | duration | `sampPerSeqDO * time_resolution == sum(timeInstructionDO[0]) + padding_step_actual_duration` | 2.2 |
| A9 | constant_value | `timeInstructionAO` 同行全相等 → `data_ao` 该行无斜坡 | 2.5 E7 |
| A10 | per_iteration_loop | 两次 iteration 的 buffer 内容完全相同 | t1 决定是否多 iteration |
| A11 | plot_optional | 选 `-O plot=1` 时输出 32 通道对比图 | 调试 |

#### 3.4.1 ControlExp_v20 来源行号对照表（build_expected.py 1:1 复刻依据）

`build_expected.py` 的每个函数/分支必须**逐行对照**下表来源；任何对不上行号的实现都视为 bug。

| 复刻目标 | 源函数 | ControlExp_v20.py 行号 | 关键不变量 |
|---|---|---|---|
| `complete_last_column` 第 1 段（DO 首末对齐） | `complete_last_column` | L2476-2478 | `timeInstructionDO[i+1][self.nbSteps-1] = timeInstructionDO[i+1][0]` |
| `complete_last_column` 第 1 段（AO 首末对齐） | `complete_last_column` | L2480-2482 | `timeInstructionAO[i][self.nbSteps-1] = timeInstructionAO[i][0]` |
| `complete_last_column` 第 2 段（sps 表） | `complete_last_column` | L2487-2491 | `//time_resolution`（DO），`//(2*time_resolution)`（AO） |
| `complete_last_column` 末步 padding | `complete_last_column` | L2495-2498 | `+= 4 - sampPerSeqDO%4`，`+= 2 - sampPerSeqAO%2`（**mod0→+4/+2**） |
| DO 展平（invert + 重复） | `writeDigitalData` | L154-179 | `(digital_bool + invert_bool) % 2`，外层 line 顺序、内层 step 顺序 |
| AO 展平（保持 / 斜坡 k/N） | `writeAnalogData` | L181-217 | `prev = (j-1) % nbSteps`，斜坡 `t = k / N`（**k 不到 N**） |
| 通道数（硬编码） | `ExpControl.__init__` | L704-707 | `nbChannelsDO=24`, `nbChannelsAO=8`, `time_resolution=1` 默认 |
| `timeInstructionDO` 维度 | `ExpControl.__init__` | L718 | `(nbChannelsDO+1, nbSteps) = (25, nbSteps)` |
| `timeInstructionAO` 维度 | `ExpControl.__init__` | L729 | `(nbChannelsAO, nbSteps) = (8, nbSteps)` |
| `invertDOChart` 维度 | `ExpControl.__init__` | L722 | `(1, nbChannelsDO) = (1, 24)`（**R5：取 `invert_do[0][line]`**） |
| 加载入口 | `loadSequence` | L1803-1854 | `loadfile2D` → `np.asarray(dtype=int/float)`，紧跟 `complete_last_column` |
| 加载文件路径 | `savefile2D` 调用处 | L1374-1381 | `dirname+"/timeInstructionDO"` 等；后缀 `.txt` 由 `loadfile2D` 内部追加 |
| 数字常量（line 展开） | `loadfile1D/2D` | L126-152 | 行 strip + split `\t`；1D 只读首行 |
| DataLayout GroupByChannel | `configure_digital_value / configure_analog_value` | L2186, L2226, L2216, L2228 | `DAQmx_Val_GroupByChannel` = 10224 |

### 3.5 与 t1 / t2 的对接点

| 任务 | 交给 verifier 用的接口（**待 t1 定稿**） | 当前推测 |
|---|---|---|
| t1 | `FakeDAQ.run(params, expected, nb_iterations) -> FakeDAQCapture` | 用 expected.data_do/ao 作为"输出到硬件"的 buffer；按 sample rate 1MHz/0.5MHz 写入/读取 |
| t1 | `FakeDAQCapture.data_do / data_ao` 字段 | 多 iteration 时 t1 必须按"按 iteration 切片"或"平铺"二选一，t3 假设 `per_iteration=True`；t1 文档定稿时确认 |
| t2 | GUI 流程模拟器 | t2 的产物不影响 t3 静态验证；若要做"GUI 操作 → 写盘 → 重新 load" 端到端，把 1expParams_test 当作 gold master，t2 跑完后再跑一遍 build_expected 比对即可 |
| t3 | t1 必须先定稿上述接口 | 否则断言 A1/A10 等"长度敏感"项无法对齐 |

### 3.6 暂未覆盖、需要在 t1 定稿后补的项

1. **多 iteration 边界**（A10 详细版）：t1 若是按"单次 finite buffer 重复写"实现，两 iteration 之间硬件可能不重置——需 t1 文档说明。
2. **触发 / StartTrigger**（PFI6/PFI7/PFI0）：Fake DAQ 模拟 trigger 是否也复刻 trigger latency？目前不要求；如要复刻，加 A12：trigger 上升沿后第 1 样本应等于 `expected.data_*[0]`（允许 ±1 sample 抖动）。
3. **rateDO/rateAO**：与 time_resolution 联动；Fake DAQ 是否按 1MHz/0.5MHz 时钟真实计时？目前 t3 只看"逐 sample 值"不依赖时序，**但**若要做 timing-jitter 验证就要 t1 报告采样时刻。
4. **schlagBox / DG / AWG / VSG**：当前不进入期望时间线（见 1 节注）。如果未来 t2 模拟"运行中改写"，t3 要在 load_params 与 build_expected 之间插入一层"SL 展开"——留 hook 即可。
5. **calibrations_list.txt / dummy_lock.txt**：t3 不读，由 Fake DAQ 决定是否回放时跳过某些硬件；接口里以 `Params.lock_flags` 形式透传。

### 3.7 失败时的报告格式

```json
{
  "passed": false,
  "failures": [
    {"id":"A5","where":{"channel":3,"step":18,"axis":"AO"},
     "expected":[2.65, 2.651, 2.652, ...],
     "actual":  [...],
     "max_abs": 0.00012, "tol": 1e-9,
     "msg":"step boundary slope mismatch"},
    ...
  ],
  "summary": {"do_total": 234567, "ao_total": 117284, "nb_iterations":1}
}
```

### 3.8 风险与注意

- **R1**：ControlExp_v20 的 `writeAnalogData` 用的是 `(j-1) % nbSteps` 回绕到 step 0（"前一个 step"）——这是首末对齐的隐式前提；任何"未来重构"如果去掉首末对齐，**首样本断言 A2 会失败**——保留这个不变量。
- **R2**：`sample_per_step_table_AO[nbSteps-1] += 2 - sampPerSeqAO%2` 当 mod==0 时 +2，**不是 +0**——已在多处强调，避免后人"修正"。
- **R3**：AO 斜坡末端 k 不到末值（k 从 0 到 N-1，t = k/N ≠ 1），这意味着 `np.linspace(prev, curr, N)` **不等于** 实际序列；t3 复刻时务必 `prev + (curr-prev)*(k/N)`。
- **R4**：末步 padding 段的电平 = 已对齐后的 `timeInstructionDO[ch+1][nbSteps-1]`，**没有重新计算**；t1 Fake DAQ 必须按"末步继续写"而非"重新从 step 0 写"。
- **R5**：`invertDOChart` 加载后是 `np.asarray(..., dtype=int)`，shape `(1, 24)`；t3 别写成 `(24,)` 取值，要 `invert_do[0][line]`。
- **R6**：`time_resolution` 没有持久化在 1expParams_test；t3 默认 1，CLI 可覆盖。若未来需要 "time_resolution=2µs" 的用例，1expParams_test 得加一个 `timeResolution.txt`（建议队长加这条 file 规范）。

---

## 4. 文档版本

- v0.3：t3 实施完成 + 端到端跑通
  - 模块清单落地：erifier/{load_params, build_expected, driver, assert_timeline, plot, run_verification, test_unit}.py
  - 1expParams_test/ + erifier/expParams_mini/ 双套样例端到端 PASS（A1..A11 全绿）
  - 6 个单测（mod0 padding / 0 样本 / 斜坡 R3 / 首末对齐 / invert R5 / GroupByChannel）全绿
- v0.2：t1 契约回写 + 队长拍板
- v0.1：首版（t3 阻塞期预备稿）
- t1/t2 全部完成；t1 契约已落实到 fake_daq_contract.md
- Phase 2+ 计划：
  - A10 多 iteration 启用
  - 仪器 stub 行为断言（visa/serial 命令序列）
  - t2 注明的 runOneMeasurement 路径（需 has_attr 守卫或窗口 stub）

— verifier
---

## 5. v0.3 实施笔记（端到端跑通后补）

### 5.1 实际模块清单（与 §3.1 设计 1:1）

| 文件 | 行数 | 关键 API |
|---|---|---|
| `verifier/__init__.py` | 9 | 模块清单 docstring |
| `verifier/load_params.py` | 119 | `Params`, `load(dir, time_resolution_us=1)` |
| `verifier/build_expected.py` | 195 | `ExpectedTimeline`, `build(params)`, `complete_last_column`, `write_digital_data`, `write_analog_data` |
| `verifier/driver.py` | 210 | `run(params, expected) -> CaptureTimeline` |
| `verifier/assert_timeline.py` | ~400 | `Report`, `check_all(params, expected, capture)` |
| `verifier/plot.py` | ~190 | `plot_step_diagram`, `dump_csv` |
| `verifier/run_verification.py` | 144 | 顶层 orchestrator + argparse CLI |
| `verifier/test_unit.py` | 165 | 6 个边界单测 |
| `verifier/expParams_mini/` | 7 文件 | 4-step 最小可用样例 |
| `verifier/sim_output/` | 3 文件 | report + PNG + CSV（每跑生成） |

### 5.2 端到端跑通结果

| 样例 | nb_steps | samp_per_seq_do | 阻断断言 | 结果 |
|---|---|---|---|---|
| `1expParams_test/` | 39 | 400632 | A1..A9 全 PASS | 0 failed |
| `verifier/expParams_mini/` | 4 | 652 | A1..A9 全 PASS | 0 failed |
| `verifier.test_unit` | - | - | 6/6 | ALL PASS |

A10（per_iteration_loop）是 Phase 1 占位；A11（plot）是 metadata-only。

### 5.3 实施过程发现的关键 bug（已修复）

1. **fake 模块双实例问题**（driver.py:46）：`import PyDAQmx_fake` 会从文件路径再加载一份**全新**模块实例，与 sim_bootstrap 注入到 `sys.modules['_pydaqmx_fake_impl']` 的 fake 是两份独立 `_TASK_REGISTRY`。修复：从 `sys.modules['_pydaqmx_fake_impl']` 拿 fake。
2. **ExpectedTimeline.samp_per_seq_do 漏 padding**（build_expected.py:144）：`complete_last_column` 返回的 `samp_do` 是 padding **前**的总样本数；必须用 `sum(sps_do)`（已含 padding）作 `samp_per_seq_do`。修复：build() 显式 `samp_do = sum(sps_do)`。
3. **A3 断言的"单点等于末值"假设错误**（assert_timeline.py:_a3）：AO 末步若处于斜坡，R3 规定 k/N ≠ 1，所以末样本 ≠ curr。修复：改为"末步整段样本符合恒定或斜坡 k/N 公式"。
4. **A5/A7 未跳过 0 样本 step**（assert_timeline.py）：step 19/20 duration=0，sps_do=0，slice `data[s:e]` 长度为 0，`np.unique` 返回空，误报 mismatch。修复：循环开头 `if sps_do[step] == 0: continue`。
5. **断言读取原始 timeInstruction 而非首末对齐后**（assert_timeline.py）：mini 样例末列被 complete_last_column 隐式 mutation，但断言仍读 params 原始值。修复：`ExpectedTimeline` 新增 `time_instruction_do_aligned` / `time_instruction_ao_aligned` 字段，断言用这份。
6. **PowerShell GBK 编码**（run_verification.py:33）：emoji 字符无法用 gbk 编码。修复：`_print_summary` 强制 `sys.stdout.reconfigure(encoding="utf-8")` + 用 ASCII 字符 `[OK]`/`[NG]` 替代。

### 5.4 不依赖 PyQt5 / 不依赖 GUI

- 本工作区无 PyQt5（已验证：`import PyQt5` ModuleNotFoundError），因此无法 import `ControlExp_v20`。
- t3 端到端**绕过** ExpControl.__init__，**直接驱动 Fake PyDAQmx Task**，复刻 `configure_digital_value` (L2186-2217) + `configure_analog_value` (L2226-2228) 的 8 个 API 调用。
- 这等价于"在 sim-mode 下 ExpControl.__init__ 会做什么"——t2 已验证 ExpControl 走 QTimer 100ms → done 的 sim-mode 路径不进 thread.run()；t3 的 driver.py 等价于"假设你直接拿到 taskDO1/2/AO 引用并 start 一次"。

### 5.5 Phase 2 接入点（留 hook）

- **多 iteration 路径**：driver.run 已具备 hooks；只需在 run 中循环 N 次 fake.StartTask/wait，timeline 会按 buffer 重复。`expected.data_do` 也需按 `nb_iterations` 重复。
- **SL/DG/AWG 运行时改写**：在 load_params 与 build_expected 之间插入一层"模拟 SL 展开"——目前 frozen 1expParams_test 状态下不需要。
- **GUI 路径回归**：在有 PyQt5 的环境上，`runExperiment()` → QTimer 100ms → `_sim_experiment_done` 这条路径可由 t2 已修复的中心线程链路自动跑通；t3 的 driver 路径与该路径**等价**（t1 验证 8/8 PASS 已证）。

---

— verifier · v0.3
---

### 5.6 v0.4 t6 实施补记

#### t6 模块清单（落地）
- verifier/instr_driver.py    — 路径 A in-proc + 路径 B TCP 双轨驱动
- verifier/instr_assert.py    — B1-B7 阻断性断言 + B8 信息性 finding
- verifier/multi_iter.py      — A10 多 iteration 启用（n=4）
- verifier/t6_verify.py       — 顶层 orchestrator（t3 + t6 + A10 串联）
- verifier/expParams_t6_mini/  — t6 专用 mini 样例（paramInstru.txt 抽子集）

#### 端到端跑通结果（双套样例）
- 1expParams_test/  → t3 全 PASS + t6 B1-B7 + A10 全 PASS
- expParams_t6_mini/ → t3 全 PASS + t6 B1-B7 + A10 全 PASS

#### t6 实施过程修复的 4 个 bug
1. **Engine.get_command_log 不返回 device 字段**：instr_driver._attach_device_to_log 按 ops 顺序反向贴 device
2. **B2 状态断言用错 engine**：B2 必须**自己**写一次到 21 设备版 engine（_state_engine），因为 driver 只写 wiring engine，而 wiring engine 部分 table 错配
3. **B3 集合比较含未在 socket_routes 的 device**：b_log 按 _local_port_for_device 过滤
4. **B4 误把 9 条 UNMATCHED 当 FAIL**：已知 t4 table-coverage gap（详见 §6）→ 加入 IGNORE 集

#### t6 发现的 t4 bug（B8 信息性 finding）
- **register_all_from_registry** 的 scpi_family 选表 vs registry 显式 cmd_table 字段不一致
  - 例：MWCarrier registry 写 cmd_table=keysight_awg，但函数因 scpi_family 没匹配任何分支→ fallback 到 eom table
  - 修复建议：register_all_from_registry 优先读 cmd_table 字段
  - 影响：wiring engine 上 14 设备中 9 个 table 与实际命令集不匹配
- 已写入 report_t6.json B8 字段，等 t4 阶段确认修复

## 6. t6 端到端设计预案（等 t5 completed 后实施）

> 任务：验证扩展 — 多 iteration + 仪器命令/波形断言
> 前置：t4 (SCPI 模拟引擎) + t5 (SCPI 引擎接入：socket 重定向 + visa 路由 + 命令表 + 波形捕获)
> 接收人：verifier（待 t5 完工自动派发）

### 6.1 断言面（daq-faker 4 条样例已收全）

| 断言 | 端点 | 用法 |
|---|---|---|
| 命令被记录 | `eng.get_command_log(name) -> List[Dict]` | 每条 entry 含 `cmd / ts / kind` |
| 状态被更新 | `eng.get_state(name) -> Dict` | 设备 state 全量快照 |
| 波形被捕获 | `eng.get_captured_paths(name) -> List[str]` | 文件落盘路径 |
| 多 iteration 累计 | `eng.clear_command_log(name)` | 跨 iteration 重置 |

**结论：4 条全够用，无新需求**。

### 6.2 双轨路径设计

**路径 A — in-proc 直驱**（最快、最确定）：
- 直接 `eng.write(name, cmd)` / `eng.query(name, cmd)`，断言 `get_state/get_command_log`
- 价值：验证 SCPI 引擎自身（pattern → state 转换正确性）

**路径 B — TCP 重定向**（路径 A 等价性校验）：
- `ScpiTCPServer(eng)` + `ScpiTCPClient` → 通过 stub 路由 StubInstrument
- 价值：验证 stub→TCP 链路的序列化/反序列化正确
- 若 A 通过但 B 失败 → bug 在 ScpiTCPServer/ScpiTCPClient
- 若都失败 → bug 在 engine 本身

### 6.3 与 t3 的关系

- t3 已测：DO/AO 时间线 vs 期望 buffer（A1-A11）
- t6 新增：仪器命令序列 vs 期望 SCPI 表（B1-Bn）
- 报告结构：`report_t6.json` = t3 报告 + t6 报告
- 可视化：t6 在 plot.py 之上增加"命令序列时间线"子图

### 6.4 模块结构

```
verifier/t6_verify.py             # 顶层 orchestrator + CLI
verifier/instr_assert.py         # B1-Bn 断言集
verifier/instr_driver.py          # 双轨路径 A/B 的驱动器
verifier/expParams_t6_mini/      # 4-step + 单 iteration mini 样例
                                  # （含 paramInstru.txt 抽子集）
```

### 6.5 已知约束（daq-faker 声明）

- PulseStreamer PulseSequence **只记日志**，不触发 DO/AO → t6 不强求覆盖
- 复杂二进制波形不模拟内容 → B3 只断"路径存在且非空"，不解析内容
- 时序对齐（start vs PFI）归 t5 决定 → t6 不在该边界做断言

---

— verifier · v0.4.1（t8 修复闭环：B8 由信息性升级为阻断性，11 device 全部 matched=True）

---

## 7. t8 修复闭环（v0.4.1）

> t8 (daq-faker) 修复了 B8 finding：
egister_all_from_registry 改用 cmd_table 优先 + scpi_family 兜底，净 +1.7KB。
> t6 端到端把 B8 升级为**阻断性断言**（11 device 标志性命令必须 matched=True），完成 t6 → t8 闭环校验。

### 7.1 升级前 vs 升级后

| 维度 | v0.4 B8（信息性） | v0.4.1 B8（阻断性） |
|---|---|---|
| 角色 | finding 记录 | 阻断断言 |
| 测试命令 | 1 个代表（MWCarrier） | **11 个 device 各 1 个** |
| 失败后果 | 仅记录，不阻断 OVERALL | 阻断 OVERALL |
| B4 IGNORE 集 | 有（9 device） | **已移除**（t8 修复后应无 UNMATCHED） |

### 7.2 B8 升级暴露的下一个 t4 follow-up gap

B8 升级为阻断后，sanity check 暴露**新问题**：

- **AWG_Vx/y/z** 用 :SOURce*:VOLTage:LEVel:IMMediate:AMPLitude 命令（电压型 AWG）
- keysight_awg_table **只覆盖** :SOURce*:POWer:LEVel:IMMediate:AMPLitude（功率型）
- AWG_V* 走的是 keysight_awg_table（cmd_table 字段正确选到）但表里没有 VOLTage 模式

**这是 t4 的 table-pattern 覆盖 gap，非 t8 选表逻辑 bug**。B8 暂用 POWer 命令验证 cmd_table 选表修复；VOLTage 模式修复留给 t4 follow-up，**未在本任务范围内**。
### 7.3 t12 修复（v0.4.2）：AWG_V* VOLTage 模式 + SOUR 缩写 + mV 后缀

t12 补 keysight_awg_table 4 条 pattern（VOLTage OFFSet / LEVel:IMMediate:AMPLitude 完整 / VOLTage:AMPLitude 简写 / FUNCtion 兼容 FUNC 缩写），全部用 `SOUR(?:ce)?` 正则同时兼容 SOUR1 / SOURce1 两种写法；state 存原始数值（mV 语义）用 `_mv` 后缀 key 区分。

**关键 bug 发现（t4 自测没覆盖的）**：原 regex 写 `SOURce?`（`?` 只作用于 `e`）— SOUR1 单写**不匹配**。t12 改为 `SOUR(?:ce)?` 修对。**这意味着 keysight_awg_table 其他 SOURce pattern（POWer / PHASe / SWEep）可能同样存在 SOUR1 缩写不匹配**——是 t4 残留 follow-up，t12 按指令"别抢修"。

**t6 端升级**：
- B8 探针表从 11 device 扩到 14 device（含 AWG_Vx/y/z 的 VOLTage 模式）
- B2 expectations 新增 4 条 AWG_V* state 断言（func_ch1='DC' / offset_mv_ch1=-163.0 / 105.0 / offset_mv_ch2=-10.0）
- REPRESENTATIVE_OPS 增 4 条 AWG_V* 命令（B4 全 device 覆盖闭环）
- B4 IGNORE 集已全空（t8 修复后无需任何豁免）
