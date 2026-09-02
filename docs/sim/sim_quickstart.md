# sim 模式快速上手指南

> 目标：在本机无硬件条件下，跑通实验控制程序的模拟调试。3 步验证 + GUI 使用 + 产物查看。

---

## 环境准备

### 最小依赖

```bash
pip install numpy matplotlib scipy
```

- `numpy` — Fake PyDAQmx buffer 操作
- `matplotlib` — verifier 绘图（缺则跳过 PNG）
- `scipy` — load_params / build_expected 必需

PyDAQmx、pyvisa、pyserial **不需要**安装真实驱动——stub 会自动注入。若环境中已有这些包，stub 不会覆盖（fail-soft）。

### Python 版本

Python 3.8+（项目未做兼容性声明，实测 3.10/3.12 均正常）。

---

## 第一步：SCPI 引擎自测

```powershell
cd "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller"
$env:PYTHONIOENCODING='utf-8'
python -m sim.scpi_engine_self_test
```

**期望输出：**

```
=== test_engine_basic === ... PASS
=== test_unmatched_fallback === ... PASS
=== test_siglent_sdg_table === ... PASS
=== test_keysight_awg_table === ... PASS
=== test_dg535_table === ... PASS
=== test_capture_waveform === ... PASS
=== test_register_all === ... PASS
=== test_register_all_from_registry === ... PASS
=== test_tcp_server === ... PASS
=== test_pulse_streamer_jsonrpc === ... PASS
=== test_concurrent_thread_safety === ... PASS
=== test_keysight_awg_voltage (t12) === ... PASS
=== test_keysight_awg_abbreviation_coverage (t13) === ... PASS
=== test_vsg_bb_commands (t23) === ... PASS

ALL TESTS PASSED [OK]
```

共 14 个测试，全部 PASS 后 SCPI 引擎可视为正常工作。

---

## 第二步：端到端时间线验证

### 用标准样例

```powershell
python -m verifier.run_verification ./params/1expParams_test
```

**流程：**

1. **load_params** — 读 `params/1expParams_test/*.txt`，解析 39 step / 600 iteration
2. **build_expected** — 构建预期 DO/AO 数据矩阵
3. **driver.run** — Fake PyDAQmx Task 端到端推进（无 GUI），数据写入 timeline
4. **assert_timeline.check_all** — A1..A11 断言检查
5. **plot + dump_csv** — 生成 PNG + CSV

**期望输出：**

```
>>> [1/5] load_params
  nb_steps=39, nb_iter=600, DO=(25, 39), AO=(8, 39)
>>> [2/5] build_expected
  samp_per_seq_do=400632, samp_per_seq_ao=200314
>>> [3/5] driver.run (Fake PyDAQmx 端到端)
  data_do1.shape=(16, 400632), ...
>>> [4/5] assert_timeline.check_all

RESULT: [PASS]
  [OK]  A1   shape
  [OK]  A2   first_sample
  ...
  [OK]  A11  plot_optional

报告写入 ...\verifier\sim_output\report_t3.json
```

11/11 assertions 全部 [OK] 即代表验证通过。

### 用 mini 回归样例（更快）

```powershell
python -m verifier.run_verification ./verifier/expParams_mini --tag mini
```

### 看产物

验证结束后产物在 `verifier/sim_output/`：

| 文件 | 内容 |
|------|------|
| `report_{tag}.json` | JSON 报告（passed 布尔值 + n_total/n_failed + failures 列表） |
| `timeline_{tag}.png` | 32 通道阶梯图（需 matplotlib） |
| `timeline_{tag}.csv` | 完整时间线 CSV（tick/time_s/kind/ch0...ch23） |

JSON 报告结构示例：
```json
{
    "passed": true,
    "n_total": 11,
    "n_failed": 0,
    "failures": []
}
```

---

## 第三步：GUI 模拟模式运行

```powershell
$env:SIM_MODE='1'
python main/ControlExp_v20.py
```

**效果：**

- 所有 `import PyDAQmx` → 虚拟 Task
- 所有 `import pyvisa` → StubResourceManager + StubInstrument
- 所有 `import serial` → DummySerial
- GPIB/USB socket 连接被重定向到本地 SCPI 引擎（enable_wiring）
- DAQmx AI/AO 读数来自内存 buffer

**程序入口点：**
- `main/ControlExp_v20.py` L45-L53 含 SIM_MODE 引导块，自动调用 `enable_all(force=True)`

**重要限制：**

- **缺少 PyQt5 时 GUI 无法启动**（`QtVersion` 检查失败，报错 `PythonQtVersion is not installed`）。但命令行验证不受影响。
- **缺少 PyQt6** 时同样无法显示窗口。如需 GUI 调试：
  ```powershell
  pip install PyQt6
  # 或
  pip install PyQt5
  ```

---

## 产物查看与解读

### report JSON

```powershell
Get-Content verifier\sim_output\report_t3.json
```

关键字段：
- `passed`: `true` = 全部通过，`false` = 有断言失败
- `n_total`: 断言总数
- `n_failed`: 失败数
- `failures[]`: 失败详情数组

### Timeline CSV

CSV 第一行是标题：`tick,time_s,kind,ch0,...,ch23`

每行一个虚拟时钟 tick 的快照。可以用 pandas/matplotlib 二次分析：

```python
import pandas as pd
df = pd.read_csv('verifier/sim_output/timeline_t3.csv')
print(df.head(10))
print(f"Total samples: {len(df)}")
```

---

## 常见坑

### 1. PowerShell 编码警告

PowerShell 默认 GBK 编码导致 matplotlib CJK 字符缺失警告：

```
UserWarning: Glyph 38454 (\N{CJK UNIFIED IDEOGRAPH-9636}) missing from font(s) DejaVu Sans.
```

不影响功能，解决：在运行前设置 UTF-8 编码：
```powershell
$env:PYTHONIOENCODING='utf-8'
```

### 2. CJK 字体缺失

Plot 中文标注需要中文字体。若无：

```powershell
# 检查 matplotlib 可用字体
python -c "import matplotlib.font_manager; print([f.name for f in matplotlib.font_manager.fontManager.ttflist if 'SimHei' in f.name])"
# 若有 SimHei 等中文字体则没问题；若无可下载 msyh.ttc 放 matplotlib 字体缓存目录
```

### 3. scipy 缺失

`load_params` 内部使用 scipy 的矩阵操作。缺失时报 ImportError：

```powershell
pip install scipy
```

### 4. 重复注入警告

同一进程多次调用 `enable_all()` 不会有问题（内部有 `_DONE` 标志守卫），但建议在主程序入口只调用一次。

### 5. 端口冲突

多实例并行运行时 `ScpiTCPServer` 使用动态端口（port=0），不会有 TCP 端口冲突问题。

### 6. 时间线不记录

确认 `DAQ_FAKE_TIMELINE` 未设为 `"0"`：

```powershell
python -c "from sim_bootstrap import enable_all; d=enable_all(force=True); print(d)"
```

### 7. fake vs pip-installed pyvisa

如果已通过 pip 安装了 pyvisa，stub 不会覆盖。此时 pyvisa stub 中的 wiring 路由无效。解决方法：先卸载再启用 force=True：

```powershell
pip uninstall pyvisa pyserial -y
python -c "from sim_bootstrap import enable_all; print(enable_all(force=True))"
```

或在代码中手动 `sys.modules.pop("pyvisa", None)` 后再 `enable_all()`。

---

## 故障排查速查

| 症状 | 诊断 | 解法 |
|------|------|------|
| `import PyDAQmx` 失败 | check `enable_all(force=True)` 返回 | 确认 `SIM_MODE=1` 或 force=True |
| stub 不生效，报真实驱动错误 | 已加载了 pip 版 | `force=True` 或卸载 pip 包 |
| SCPI 命令 UNMATCHED | engine log 中有 warn | 加 pattern 到对应表 |
| Timeline 空 | `get_timeline()` 返空列表 | 确认 `StartTask()` 后被调用了 |
| `wait_all_done` timeout | 返回 False | 检查 `DAQ_FAKE_SPEEDUP > 0`，调高 timeout |
| Plot 空白 PNG | 无数据或 font 缺失 | 先看 CSV 是否有行数 |
| GUI `QtVersion` 检查失败 | 缺 PyQt | `pip install PyQt6` |
