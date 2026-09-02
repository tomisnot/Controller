# verifier — 验证装置（Phase 1 t3 + Phase 2 t6）

为实验室时序控制项目搭建的"无硬件单机可跑、可验证、可可视化"验证装置。

## 模块清单

### Phase 1 — t3 时间线验证

| 模块 | 职责 | 关键约束 |
|---|---|---|
| `load_params.py` | 读 `1expParams_test/*.txt` → `Params` | 行/列数与 nbSteps 严格校验 |
| `build_expected.py` | 1:1 复刻 `ControlExp_v20.{complete_last_column, writeDigitalData, writeAnalogData}` | 行号注释；3 个不变量 R2/R3/R5 锁死 |
| `driver.py` | 端到端驱动 Fake PyDAQmx Task（无 GUI） | 通过 `sim_bootstrap.enable_all(force=True)` 注入；从 `sys.modules['_pydaqmx_fake_impl']` 拿 fake |
| `assert_timeline.py` | A1..A11 断言集 | 输出 `Report.passed` 与每条 `AssertionResult` |
| `plot.py` | matplotlib 32 通道阶梯图 + CSV dump | 缺 matplotlib 时跳过 PNG 但不阻断 |
| `run_verification.py` | t3 顶层 orchestrator + CLI | 退出码 0=PASS, 1=FAIL, 2=env error |
| `test_unit.py` | 6 个边界单测 | mod0 padding / 0 样本 / 斜坡 R3 / 首末对齐 / invert R5 / GroupByChannel |
| `expParams_mini/` | 4-step 最小可用样例 | t3 回归骨架 |

### Phase 2 — t6 仪器链路验证

| 模块 | 职责 | 关键约束 |
|---|---|---|
| `instr_driver.py` | 双轨驱动（路径 A in-proc + 路径 B TCP） | `enable_wiring_all(force=True)`；`Engine` vs `ScpiTCPClient` 走同一 engine |
| `instr_assert.py` | B1..B7 阻断 + B8 信息性 finding | `_state_engine = register_all()` 独立实例断 B2；B8 暴露 t4 table-coverage gap |
| `multi_iter.py` | A10 多 iteration 启用 | `clear_command_log()` 每 iter 边界显式调；断言 log_grows / state_accumulates / ts_monotonic |
| `t6_verify.py` | t3 + t6 + A10 顶层 orchestrator | 退出码同 t3；合并 report_t6.json |
| `expParams_t6_mini/` | 2-step mini 样例（含 paramInstru.txt 抽子集） | t6 回归骨架 |

## 用法

### 跑 params/1expParams_test 样例（t3 单独）

```bash
cd "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller"
$env:PYTHONIOENCODING='utf-8'
python -m verifier.run_verification ./params/1expParams_test
```

### 跑 params/1expParams_test 样例（t3 + t6 + A10 完整）

```bash
python -m verifier.t6_verify ./params/1expParams_test
```

### 跑 mini 回归样例（t3 单独）

```bash
python -m verifier.run_verification ./verifier/expParams_mini --tag mini
```

### 跑 t6 mini 回归（t3 + t6 + A10）

```bash
python -m verifier.t6_verify ./verifier/expParams_t6_mini --tag t6_mini
```

### 跑单测

```bash
python -m verifier.test_unit
```

## 输出

`verifier/sim_output/` 目录下：
- `report_<tag>.json` — 结构化 PASS/FAIL 报告（t3 + t6 合并）
- `timeline_<tag>.png` — 32 通道阶梯图（matplotlib 缺则跳过）
- `timeline_<tag>.csv` — 完整时间线（DO 刻度，每行 24 DO + 8 AO）

## 退出码

| Code | 含义 |
|---|---|
| 0 | 所有阻断性断言 PASS（含 t3 A1-A9 + t6 B1-B7 + A10） |
| 1 | 至少一条阻断性断言 FAIL |
| 2 | 环境错误（参数加载失败、fake/wiring 注入失败等） |

## t6 端到端断言面

| 断言 | 含义 | 源 |
|---|---|---|
| B1 | in-proc `eng.get_command_log` 含期望命令 | `Engine.write` + `get_command_log` |
| B2 | `eng.get_state` 期望值（21 设备版 engine） | `Engine.get_state` |
| B3 | 路径 A vs 路径 B 在 socket-route 设备上的 cmd 集合等价 | `Engine.get_command_log`（按 device × cmd 比对） |
| B4 | command_log `matched=True`（除已知 t4 table gap 设备） | `Engine.write` 的 `matched` 字段 |
| B5 | `eng.get_captured_paths` 返回的文件存在且非空 | `Engine.get_captured_paths` |
| B6 | paramInstru.txt 抽子集每行 device 都有 ≥ 1 条命令 | 同 B1 |
| B7 | `eng.clear_command_log` 真的清空 | `Engine.clear_command_log` |
| B8 | t8 修复闭环 — 11 device 标志性命令必须 matched=True（**阻断性**） | `Engine.write` + `matched` |
| A10 | 多 iteration（n=4）log_grows / state_accumulates / ts_monotonic | `run_n_iterations()` |

## 已知限制

### Phase 1（t3）
- 不跑多 iteration（仅 A10 占位；Phase 2 启用）
- t1 fake 是软件时钟，**不**复刻 PFI trigger latency
- GUI 路径在 sim-mode 走 QTimer 100ms → done；本验证装置不依赖 GUI，**直驱 fake Task**

### Phase 2（t6）
- t4 `register_all_from_registry` 已知 table-coverage gap（详见 B8 / §6 finding）
- Vijk 3D 电极按建议**整体断言** `AWG_electrodes`（非逐个 Vijk）
- RamanModAWG.ip 是占位
- PulseStreamer PulseSequence **只记日志**，不触发 DO/AO
- 复杂二进制波形不模拟内容
- 时序对齐（start vs PFI）归 t5 决定，t6 不在该边界做断言

## 跑通结果

| 样例 | t3 断言 | t6 断言 | A10 | OVERALL |
|---|---|---|---|---|
| `params/1expParams_test/` | A1-A11 全 PASS | B1-B7 + B8 全 PASS | PASS | **PASS** |
| `verifier/expParams_t6_mini/` | A1-A11 全 PASS | B1-B7 + B8 全 PASS | PASS | **PASS** |
| `verifier/expParams_mini/`（t3 单独） | A1-A11 全 PASS | — | — | **PASS** |
| `verifier.test_unit` | 6/6 PASS | — | — | **PASS** |
