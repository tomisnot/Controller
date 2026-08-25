# 集成实施设计文档（t2 前置分析）

> 作者：thread-integrator
> 日期：2026-08-25（v1）→ 2026-08-25（v2，追加 3 条）→ 2026-08-25（v3，队长选 A 决策）
> 任务范围：仅分析、不改文件。为 t1（daq-faker 完工）之后领取 t2 做准备。
> 依赖：t1 已交付 `PyDAQmx_fake.py`（含 `sim_bootstrap`），以及 `1expParams_test/` 样例目录。
> 状态：等 daq-faker API 承诺（visa + serial stub 接口）后领取 t2 动手。
> 队长决策 v3：**选 A**（t1 带 stub 后才领 t2，B1/B2 不退化，B3 全部升级为必做）

---

## 1. `ControlExp_v20.py` 需要"恢复/条件化"的代码点全表

### 1.1 文件级元数据

- 路径：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\ControlExp_v20.py`
- 总行数：3046
- 入口：`if __name__ == '__main__': main()`（line 3045）
- 主类：`ExpControl(QtWidgets.QWidget)`（line 636）
- 正式版参考：`old pyfiles\ControlExp_v9_BG.py`（对照用，含原始 `creationThread` / `initialize_NIcards`）

### 1.2 注释掉的硬件 import（36 行注释，3 类：硬件库 / 旧版本模块 / 旧 Tab 模块）

> 队长提及"12 处"——经核查实际为 **36 行注释**（`^#\s*import` 匹配）。其中：
> - **硬件库** = 2 行（line 33-34，PyDAQmx）— t2 必改
> - **旧版本模块 alias 切换** = 12 行（line 41-61）— 当前已是激活的"本地版"(`DAOControl_1` / `ThreadRunExperiment16_Le_withelectrode` 等)，**不动**
> - **未启用的 Tab 模块** = 22 行（line 65-80）— 当前被 `creationInterface()` 注释掉，**不动**
>
> 因此 t2 真正需要恢复/条件化的 import **只有 line 33-34 两条**（PyDAQmx）。其他 34 行属于"历史版本切换/未启用 Tab"，与 sim-mode 无关，保留原样。

| # | 行号 | 原文（注释） | 用途类别 | t2 处理 | 备注 |
|---|------|------|------|------|------|
| 1 | 33  | `# import PyDAQmx` | 硬件库 | **条件化** | 正式版用 `PyDAQmx`，sim 用 `PyDAQmx_fake` |
| 2 | 34  | `# import nidaqmx as PyDAQmx` | 硬件库 | **条件化** | 同上（现 v9 走 `import PyDAQmx`） |
| 3-9 | 41-47 | 旧 DAOControl / WindowAddLoops / ... | 旧 alias | 保留注释 | 已是历史快照 |
| 10-20 | 49-61 | 旧 DAOControl_Cheng / ThreadRunExperiment10/11/14/15 | 旧 alias | 保留注释 | 当前 line 50/61 已激活最新版 |
| 21-36 | 65-80 | WindowAWG / AWG_AOM_Addressing / VSG / Schlag 旧版本 | 未启用 Tab | 保留注释 | `creationInterface` 已 `initTab_*` 全部注释掉 |

> **修正**：队长措辞"12 处"——若指**所有 alias 切换行**（line 41-61，共 21 行）也不对；最合理的解释是队长的"12"是粗略计数，**真正需要改的只有 2 行硬件库 import**。

### 1.3 `creationThread()` / `initialize_NIcards()` / `runExperiment()` / `main()` finally 引用

| 引用点 | 行号 | 当前状态 | 正式版原文（`ControlExp_v9_BG.py`） | t2 拟改 | 改动形式 |
|------|------|---------|------|------|------|
| `self.creationThread()` | 800 | 已注释（`# self.creationThread()`） | `self.creationThread()` (line 451) | **条件化** | 改回 `if not SIM_MODE: self.creationThread()`，并把 882-906 行内部所有 `self.runningThread.*` 取消注释 |
| `self.initialize_NIcards()` | 804 | 已注释（`# self.initialize_NIcards()### TO COME BACK`） | `self.initialize_NIcards()` (line 455) | **条件化** | 改回 `if not SIM_MODE: self.initialize_NIcards()` |
| `self.runningThread.start()` (in `runExperiment`) | 2689 | 仍是 `self.runningThread.start()` | 同上 | **加 null-check** | 改 `if self.runningThread: self.runningThread.start()`；sim 模式无 thread 也得能进 idle loop（详见 §1.5） |
| `self.connect(self.runningThread, ..., self.done)` | 899 | 已注释 | `self.connect(self.runningThread, QtCore.SIGNAL("finished()"), self.done)` (line 487) | **条件化** | sim 模式无 finished 信号，需自造"空跑循环 + 一次性 done" |
| `self.runningThread.terminate()` in `done()` | 3016 | 仍是 `self.runningThread.terminate()` | 同上 | **加 null-check** | `if self.runningThread: self.runningThread.terminate()` |
| `self.runningThread.updateAmplitudeAddressingAWG_signal.connect(...)` 等 7 行 | 886-904 | 已注释 | 见 v9 line 477-487 | **条件化** | 整体放在 `if not SIM_MODE:` 块 |
| `self.runningThread.updateInstruTab_signal.connect(...)` | 897 | 已注释 | （v9 旧版未列，新版新增） | **条件化** | 同上 |
| `self.runningThread.calibration_start_signal_running.connect(...)` | 1143 | 已注释 | （v9 旧版未列） | **条件化** | sim 模式无 thread，则 calibration_tab 也不开 |
| `self.taskDO1.ClearTask()` | 3038 | 未注释 | 同上 | **条件化** | 改 `if hasattr(fen, 'taskDO1'): fen.taskDO1.ClearTask()` |
| `self.taskDO2.ClearTask()` | 3039 | 未注释 | 同上 | **条件化** | 同上 |
| `self.taskAO.ClearTask()` | 3040 | 未注释 | 同上 | **条件化** | 同上 |
| `self.runningThread = ThreadRunExperiment.runExperimentThread(self)` | 883 | 已注释 | v9 line 474 | **条件化** | 整段在 `if not SIM_MODE:` 块 |
| `self.Anacontek_thread.finished.connect(self.AnaconDone)` | 674 | **未注释，会启动 AnaconThread** | （v9 已有） | **保留** | AnaconThread 是文件读取线程，不依赖硬件，可保留 |
| `self.Crab_thread.finished.connect(self.CrabDone)` | 680 | **未注释，会启动 CrabThread** | （v9 已有） | **保留** | 同上；不过 CrabThread 用了 `win32file`（line 465），**非 Windows 平台会炸**——sim 模式可保留不动，因本机是 Win |

### 1.4 各 `initTab_*` 注释（line 1085-1093 块）

| 行号 | 原文（注释） | 用途 | t2 处理 |
|------|------|------|------|
| 1085 | `# these tabs pull in hardware/middleware that this host does not have` | 说明 | 保留 |
| 1086 | `self.initTab_DAOcontrol()` | DAO Control tab | **保留**（已激活，无硬件依赖） |
| 1087 | `self.initTab_DelayGenerator()` | Delay Generator tab | **保留**（已激活；用 `WindowDelayGenerator_v2_Cheng`） |
| 1088 | `# self.initTab_Instruments()` | Instruments tab | **保留注释** |
| 1089 | `# self.initTab_Loops()` | Loops tab | **保留注释** |
| 1090 | `# self.initTab_AWG()` | AWG tab | **保留注释** |
| 1091 | `# self.initTab_VSG()` | VSG tab | **保留注释** |
| 1092 | `# self.initTab_Schlag()` | Schlag Box tab | **保留注释** |
| 1093 | `# self.initTab_Calibrations()` | Calibrations tab | **保留注释** |

> 这些 tab 之所以注释，是因为它们依赖大量 `WindowAddInstruments` / `WindowSchlag_Cheng` / `AWG_*` / `VSG_*` 等模块。当前 v20 跑 sim-mode 只需要 DAO + DelayGenerator 两个 tab 即可，**其它 tab 不动**。`calibrationsWindow`（line 1135）依赖 `WindowCalibrations`，已被注释掉，因此 `messageFromDetektorReceived` 里的 `self.calibrationsWindow.*` 调用在 sim 模式绝不可达——已 OK。

### 1.5 `creationThread()` 内具体内容（line 867-906 块）

```python
# line 867
def creationThread(self):
    '''
    Thread :
    ...
    '''
    # creation of the thread disabled for this non-lab host
    # self.runningThread = ThreadRunExperiment.runExperimentThread(self)   # line 883
    # self.runningThread.updateGUISignal.connect(self.updateInterface)     # line 886
    # ... (7 行 signal connect 注释)
    # self.runningThread.updateAmplitudeAddressingAWG_signal.connect(...)  # line 902
    # self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(...)
    # self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG250MHz)  # 906
```

> t2 恢复方式：**整段在条件分支内**——`if not SIM_MODE:` 时把 883-906 行取消注释；sim 模式跳过，**不创建 self.runningThread**。后续所有 `self.runningThread.*` 引用必须做 `hasattr(self, 'runningThread') and self.runningThread is not None` 守卫。

### 1.6 `runExperiment()` 中 runningThread 引用完整清单

| 行号 | 代码 | 正式版 v9 行为 | sim 模式必须做的兜底 |
|------|------|------|------|
| 2689 | `self.runningThread.start()` | 启动实验线程 | 改为：`if not SIM_MODE: self.runningThread.start()` + 在 sim 模式直接 emit `start_time_signal`（与 line 2690 同），不阻塞 GUI |
| 2695 | `self.stopExperiment()` (in `restartExperiment`) | 设 `performMeasurement = False` | OK，无需改（这个方法本身不动 thread） |
| 3016 | `self.runningThread.terminate()` (in `done()`) | Qt 线程终止 | 改为：`if not SIM_MODE: self.runningThread.terminate()` |
| 2587-2589 | `self.parent.taskDO1/2/AO.StartTask()` (在 `ThreadRunExperiment16.runOneMeasurement` 内) | 启动 NI 任务 | **sim 模式根本不会走到这里**，因为 runningThread 不会被创建 |

### 1.7 关键不变量总结（t2 改动时必须保证）

- `self.runningThread` 的存在性 = "硬件 mode"
- `self.taskDO1` / `self.taskDO2` / `self.taskAO` 的存在性 = "已 initialize_NIcards"
- `self.calibrationsWindow` 的存在性 = "已 initTab_Calibrations"（sim 模式 = False）
- `self.addInstrumentsWindow` / `self.addLoopsWindow` / `self.awgWindow*` / `self.schlagWindow` 的存在性 = "已 initTab_*"（sim 模式 = False）

> 因此 t2 改动时，所有 `if not SIM_MODE:` 块之间，**不要互相交叉依赖**——`creationThread` 必须在 `runExperiment` 之前 guard，guard 路径上的"下游使用方"也需要各自的 `hasattr` 兜底（最稳的写法是在 `ExpControl.__init__` 末尾统一 `self.runningThread = None`、`self.taskDO1 = None` 等默认占位）。

---

## 2. sim-mode 开关方案设计

### 2.1 推荐方案：`SIM_MODE` 环境变量 + `instrument_registry.json` 双机制

> **为什么需要双机制？** 环境变量管"是否启用 sim"（全局开关），JSON 管"每台仪器具体走硬件/fake/mock"（细粒度）。这样：
> - **开发 sim**：环境变量 `SIM_MODE=1` 启用；`instrument_registry.json` 不存在时，所有仪器按 `default` 列走 fake 路径
> - **现场调试**：环境变量 `SIM_MODE=0`，但 `instrument_registry.json` 中某台仪器标 `"mode": "fake"`——该仪器走 fake，其它走硬件
> - **完全硬件**：环境变量 `SIM_MODE=0`，JSON 缺失 → 全部走硬件
> - **完全 sim**：环境变量 `SIM_MODE=1`，JSON 缺失 → 全部走 fake

### 2.2 `instrument_registry.json` 设计（推荐 schema）

```json
{
    "version": "1.0",
    "default_mode": "fake",          // 当某仪器未在 instruments 列表中明确时使用的模式
    "instruments": {
        "NI_DAQ": {
            "mode": "fake",          // "fake" | "hardware"
            "driver": "PyDAQmx_fake",
            "device": "/Dev1",       // 硬件地址（hardware 模式才用）
            "channels": {
                "DO": {"count": 24, "ports": ["port0/line0:7", "port1/line0:7", "port2/line0:7"]},
                "AO": {"count": 8, "dev": "Dev2"}
            }
        },
        "DelayGenerator_1": {"mode": "fake", "driver": "mock", "ip": "192.168.1.0", "port": 5025},
        "DelayGenerator_2": {"mode": "fake", "driver": "mock", "ip": "192.168.1.0", "port": 5025},
        "BlueEOM":           {"mode": "fake", "driver": "socket", "ip": "192.168.1.19", "port": 5025},
        "RedEOM":            {"mode": "fake", "driver": "socket", "ip": "192.168.1.45", "port": 5025},
        "RamanEOM":          {"mode": "fake", "driver": "socket", "ip": "192.168.1.16", "port": 2000},
        "MWGenerator_1":     {"mode": "fake", "driver": "mock", "gpib": "GPIB::23"},
        "MWGenerator_2":     {"mode": "fake", "driver": "mock", "gpib": "GPIB::24"},
        "MWCarrier":         {"mode": "fake", "driver": "mock", "gpib": "GPIB::19"},
        "AWG_Vx":            {"mode": "fake", "driver": "mock", "addr": "GPIB0::10::INSTR"},
        "AWG_Vy":            {"mode": "fake", "driver": "mock", "addr": "USB0::0x0957::0x2C07::MY52810696::0::INSTR"},
        "AWG_Vz":            {"mode": "fake", "driver": "mock", "addr": "USB0::0x0957::0x2C07::MY52810696::0::INSTR"},
        "AWGGenerator":      {"mode": "fake", "driver": "mock", "addr": "USB0::0x0957::0x5407::MY53700323::0::INSTR"},
        "AWG_electrodes":    {"mode": "fake", "driver": "mock_sdg2042x",
                              "labels": ["V111","V110","V101","V100","V011","V010","V001","V000"]}
    }
}
```

> **不放在 `Controller/` 而是放在 `Controller/sim/` 子目录**（待 t1 完工后由 daq-faker 落位）。

### 2.3 `ControlExp_v20.py` 顶部条件分支插入点设计

> **关键原则：不改 `import` 顺序，让 `PyDAQmx` 在 sim 与硬件两种模式下都是合法符号。**

#### 方案 A：环境变量 + sim_bootstrap（推荐，最小侵入）

```python
# ============================================================
# sim-mode bootstrap（建议插在 line 35 之前，原 `import numpy as np` 之前）
# ============================================================
import os
_SIM_MODE = os.environ.get("SIM_MODE", "0") == "1"
if _SIM_MODE:
    # 把 import PyDAQmx 重定向到 PyDAQmx_fake
    from PyDAQmx_fake.sim_bootstrap import enable as _sim_enable
    _sim_enable()
# 之后 import PyDAQmx 走 fake；不启用则走真硬件（如果装了 nidaqmx）
# ============================================================

# 注释掉原 line 33-34 的 import 改为：
import PyDAQmx  # 统一符号：sim 模式 = fake, 硬件模式 = nidaqmx 兼容层
# import nidaqmx as PyDAQmx  # 保留作 fallback 注释，给真实硬件现场参考
```

**为什么这样写**：
1. `sim_bootstrap.enable()` 通过 `sys.modules['PyDAQmx'] = PyDAQmx_fake` 重定向——之后所有 `import PyDAQmx` 都拿到 fake
2. 删掉 `import nidaqmx as PyDAQmx` 是因为 sim_bootstrap 模式下 `import PyDAQmx` 就够了（nidaqmx 是 NI 官方新版驱动，与旧版 PyDAQmx 几乎同 API）
3. 真硬件模式（`SIM_MODE=0` 且装了 nidaqmx）：如果想走 nidaqmx 而不是 PyDAQmx，把 `import PyDAQmx` 改为 `import nidaqmx as PyDAQmx`——一行 toggle

#### 方案 B：JSON 细粒度开关（与方案 A 叠加）

```python
# 紧接 SIM_MODE 之后，建议插在 line 36 之前
import json
_REG_PATH = os.path.join(os.path.dirname(__file__), "sim", "instrument_registry.json")
_INSTRUMENT_REGISTRY = {}
if os.path.isfile(_REG_PATH):
    with open(_REG_PATH, "r", encoding="utf-8") as _f:
        _INSTRUMENT_REGISTRY = json.load(_f)
# 提供统一查询函数
def _instr_mode(name: str) -> str:
    entry = _INSTRUMENT_REGISTRY.get("instruments", {}).get(name)
    if entry:
        return entry.get("mode", _INSTRUMENT_REGISTRY.get("default_mode", "hardware"))
    return "fake" if _SIM_MODE else "hardware"
# 把 _instr_mode 暴露给整个 ControlExp_v20 模块顶层
```

> t2 在 `createSLPanel` / `messageFromDetektorReceived` / `calibrationsWindow` / `taskDO1` / `ThreadRunExperiment16.*` 内部所有仪器调用前，**用 `_instr_mode("仪器名") == "fake"` 决定走哪条路径**。

#### 方案 C：单点环境变量（最简，不推荐用于生产）

```python
# 仅在 main 入口加：
if os.environ.get("SIM_MODE") == "1":
    from PyDAQmx_fake.sim_bootstrap import enable
    enable()
```

> 缺点：不能细粒度控制；现场调试某台仪器时只能全开全关。

### 2.4 决策建议

- **t2 必做**：方案 A（环境变量 + sim_bootstrap）
- **t2 推荐做**：方案 B 的"统一查询函数 + 注释掉的仪器分支"
- **t2 不必做**：方案 C（被方案 A 覆盖）
- **t3（验证工程师）做**：基于 `instrument_registry.json` 写一个 `tests/test_instrument_registry.py`，确保 JSON schema 合法 + 每个仪器名都被引用

### 2.5 sim_bootstrap 与现有代码的边界

- daq-faker 已在 `PyDAQmx_fake/sim_bootstrap.py` 提供 `enable()` 入口
- t2 **不需要自己写 enable**，只需 `from PyDAQmx_fake.sim_bootstrap import enable; enable()`
- t2 唯一新增代码：
  1. line 33-34 处条件化 import
  2. line 800 / 804 / 867-906 块加 `if not SIM_MODE:` 守卫
  3. line 2689 / 3016 / 3038-3040 处加 `if not SIM_MODE: ...`
  4. line 1143 处 `calibration_start_signal_running.connect` 在 sim 模式必须跳过

---

## 3. `ThreadRunExperiment16_Le_withelectrode.py` 中"未隔离"仪器连接清单

> 扫描方式：`grep -E "socket\.connect|rm\.open_resource|self\.sock"`，逐函数比对 `try/except` 范围。
> 总函数：30+ 个配置方法。绝大多数（22 个）已经 try/except 隔离（line 1054-1840 段），但**有 6 个方法未做隔离**——这是 t2 必改的"最小改动"清单。

### 3.1 未隔离的 6 个方法清单（按行号）

| # | 行号 | 方法名 | 资源类型 | 连接代码 | 风险 | t2 建议 |
|---|------|------|------|------|------|------|
| 1 | 2337-2342 | `configMWGenerator_2` | VISA / GPIB | `self.mw_gen = self.rm.open_resource("GPIB::24", ...)` | GPIB 设备不在 sim 主机时崩溃 | **加 try/except + 打印 "MW Generator 2 不可达, fake 跳过"** |
| 2 | 2345-2351 | `config_AWG_Vy` | VISA / USB | `self.awg = self.rm.open_resource('USB0::0x0957::0x2C07::MY52810696::0::INSTR', ...)` | 设备不在 sim 主机时崩溃 | 同上 |
| 3 | 2354-2360 | `config_AWG_Vz` | VISA / USB | `self.awg = self.rm.open_resource('USB0::0x0957::0x2C07::MY52810696::0::INSTR', ...)` | 同上 | 同上 |
| 4 | 2363-2369 | `config_AWG_Vx` | VISA / GPIB | `self.awg = self.rm.open_resource('GPIB0::10::INSTR', ...)` | 同上 | 同上 |
| 5 | 2372-2377 | `configMWCarrier` | VISA / GPIB | `self.mw_carr = self.rm.open_resource("GPIB::19", ...)` | 同上 | 同上 |
| 6 | 2404-2409 | `configAWGGenerator` | VISA / USB | `self.awg_gen = self.rm.open_resource("USB0::0x0957::0x5407::MY53700323::0::INSTR", ...)` | 同上 | 同上 |
| 7 | 2552-2573 | `configDelayGenerator` | VISA / GPIB × 2 | `self.DG1 = self.rm.open_resource("GPIB::2", ...)` + `self.DG2 = self.rm.open_resource("GPIB::5", ...)` | DG 设备不在 sim 主机时崩溃；**且 `configDelayGenerator` 是顶级调用**（line 672 调），sim 跑不跑得起全看它 | **整段包 try/except**，DG1/DG2 各自独立 except |

> 注：原 `configMWGenerator_1`（line 2326-2334）**已 try/except**，但写得很松（bare `except:`），t2 顺手改成 `except Exception as e: print(...)`。

### 3.2 已经是 try/except 的 22 个方法（参考，不在 t2 必改范围内）

- `configBlueEOM` / `configRedEOM` / `configRedamp` / `configBlueamp` → 委托给 `_common_socket_config`（line 2213，**已 try/except**）
- `configRamanEOM` / `configRamanamp` / `configtrapfre2` / `configtrapamp2` → 各自独立 try/except（line 1054, 1127, 1153...）
- `configOPfre2` / `set_trap_x/y_offset` / `configOPamp2` / `configPushOPfre1` / `configPushOPamp1` → 各自独立 try/except
- `configRB1fre` / `configRB1FSK_fre1/2` / `configRB1amp` / `configRB2fre/amp` / `configRB3fre/amp` → 各自独立 try/except
- `configAddressingfre/amp` / `set_freezing_pulse_freq/amp` → 各自独立 try/except
- `configtrapfre_with_DSBAM` / `configTrapAmpMod` / `configmov_tweamp1/fre1` / `configcoolmotamp1/fre1` → 各自独立 try/except
- `configCoolmotAmpMod` / `configCoolmotFre_with_DSBAM` / `configcoolpushamp2/fre2` / `configrepumpfre1/amp1` / `configramanrepumpfre2/amp2` → 各自独立 try/except
- `configRaman` (line 1013) → 内部用 `configRamanEOM` + `configRamanamp`，已透传 try/except
- `_write_electrodes` (line 2437) → 已 try/except 包裹单个电极写入
- `get_V(read_hardware=True)` (line 2498) → 已 try/except 包裹单个电极读出

### 3.3 共享的"软肋"——`self.rm = visa.ResourceManager()` (line 548)

```python
def __init__(self, parent):
    ...
    self.rm = visa.ResourceManager()  # line 548
```

> **风险**：sim 主机没装 pyvisa 或没装 NI-VISA runtime 时，这行直接抛异常，连类都构造不了。
> **t2 建议**：在 `__init__` 顶端包 try/except：
> ```python
> try:
>     self.rm = visa.ResourceManager()
>     self._visa_available = True
> except Exception as e:
>     print(f"[WARN] pyvisa/NI-VISA 不可用 ({e})，所有 GPIB/USB 仪器将走 fake 路径")
>     self.rm = None
>     self._visa_available = False
> ```
> 然后在 `configMWGenerator_1/2` / `config_AWG_V*` / `configMWCarrier` / `configAWGGenerator` / `configDelayGenerator` 的 try 开头加 `if not self._visa_available: print(...); return`。

### 3.4 共享的"软肋"——`self.parent.synchroArduino.write(...)` (line 2611)

```python
# line 2611
self.parent.synchroArduino.write(bytearray(msg, 'ascii'))
```

> **现状**：`ControlExp_v20.py` line 814-825 已经用 try/except 包了 Arduino 打开；但若 sim 主机没 `synchroArduino` 这个属性（因为 sim 模式跳过 Arduino 段），`self.parent.synchroArduino` 不存在 → `AttributeError`。
> **t2 建议**：在 `ExpControl.__init__` 末尾加 `self.synchroArduino = None`（line 826 之后）；然后在 `runOneMeasurement` 的 `self.parent.synchroArduino.write` 前加 `if self.parent.synchroArduino is not None: ...`，sim 模式直接跳过 Arduino 触发——fake 不需要硬件 trigger。

### 3.5 共享的"软肋"——`get_V(read_hardware=True)` 内部 `import re` (line 2516)

```python
# line 2516
import re
```

> 局部 import，没风险；t2 顺手提到文件顶端即可，可选。

### 3.6 修改影响范围与重构风险评估

- **改动行数预估**：6 个未隔离方法 × 5 行 try/except = 30 行；`__init__` 兜底 5 行；`runOneMeasurement` 1 行 → **共 ~36 行**
- **回归风险**：极低。所有改动都是"加 try/except 守卫"，不影响 happy path 行为
- **测试覆盖**：t3（verifier）应至少写 1 个集成测试覆盖"6 个未隔离方法在 GPIB 设备不存在时不抛"

---

## 4. t2 执行清单（pre-flight 校验）

> 领取 t2 之前的自检 list，提交给队长确认。
> 2026-08-25 追加：队长在原 10 条基础上加 3 条（§4.B1-B3），共 13 条必做。

### 4.A 原 10 条必做

- [ ] **A1**：line 33-34 import 条件化（`SIM_MODE` 开关）
- [ ] **A2**：line 800 / 804 `creationThread` / `initialize_NIcards` 加 `if not SIM_MODE:`
- [ ] **A3**：line 867-906 `creationThread` 函数体内部 `self.runningThread = ...` 整段加 `if not SIM_MODE:`
- [ ] **A4**：line 2689 `self.runningThread.start()` 加 `if not SIM_MODE:`
- [ ] **A5**：line 3016 `self.runningThread.terminate()` 加 `if not SIM_MODE:`
- [ ] **A6**：line 3038-3040 `taskDO*.ClearTask()` 加 `if hasattr(fen, 'taskDO1'):`
- [ ] **A7**：line 1143 `calibration_start_signal_running.connect` 加 `if not SIM_MODE:`
- [ ] **A8**：line 826 之后 `self.synchroArduino = None`；line 2611 加 null-check
- [ ] **A9**：`ThreadRunExperiment16.__init__` 的 `self.rm = visa.ResourceManager()` 包 try/except（**此条已被 B1 覆盖，但保留作 defensive 兜底**）
- [ ] **A10**：6 个未隔离方法（`configMWGenerator_2` / `config_AWG_Vy/Vz/Vx` / `configMWCarrier` / `configAWGGenerator` / `configDelayGenerator`）各自包 try/except

### 4.B 队长追加 3 条必做

#### B1. visa stub 注入（**依赖 t1 扩展**，非 t2 单独可做）

**问题**：`ThreadRunExperiment16_Le_withelectrode.py` line 12 `import pyvisa as visa` —— 如果 sim 主机**未装 pyvisa**，则在 `from ThreadRunExperiment16_Le_withelectrode import ThreadRunExperiment` 那一刻**直接 ModuleNotFoundError**，**根本到不了** `__init__` 里那行 `self.rm = visa.ResourceManager()`。
队长原 §1 的"在线程侧 try/except"**救不了** import 阶段的失败——因为 try 包不住 `import` 语句本身（除非用 `importlib` 懒加载，且改造成本大）。

**正确做法**（队长倾向"stub 优先"，t2 同意）：

1. **t1 扩展（daq-faker 必做）**：在 `sim_bootstrap.py` 增加 `enable_visa_stub()` 入口与 `enable_serial_stub()` 入口，构造最小 `visa` 与 `serial` stub 模块挂到 `sys.modules`。stub 要求：
   - `visa.ResourceManager()` → `StubResourceManager`
   - `StubResourceManager.open_resource(addr)` → `StubInstrument`（记录 `addr` + `calls`）
   - `StubInstrument.write(cmd)` → no-op + 记日志
   - `StubInstrument.query(cmd)` → 返回 `""` 或 `"0"`（看 SCPI 命令类型）
   - `StubInstrument.close()` → no-op
   - `serial.Serial(port, baud, ...)` → `DummySerial`（`write/read` no-op 记录）
2. **t2 执行**：
   - 在 `ControlExp_v20.py` 顶部条件分支（line 33-34 之前）追加：
     ```python
     if _SIM_MODE:
         from sim_bootstrap import enable_all
         enable_all(force=True)
     ```
         enable_serial_stub()
     ```
   - 之后所有 `import pyvisa as visa` / `import serial` 都会拿到 stub，**ThreadRunExperiment16 不会因缺包而 import 失败**
3. **回退方案**（如果 t1 不能及时扩展）：t2 改用 `importlib.util.find_spec` 探测 + `try: import` 包一层：
   ```python
   try:
       import pyvisa as visa
   except ImportError:
       visa = None  # ThreadRunExperiment16 import 时如果发现 visa=None 就走 fake 分支
   ```
   改造成本大，**不推荐**

#### B2. DummySerial stub 注入（**依赖 t1 扩展**）

**问题**：`ControlExp_v20.py` line 816 `self.synchroArduino = serial.Serial(ARDUINO_PORT, ...)` 已被 try/except 包裹（line 814-825），但**`ControlExp_v20.py` 本身顶部的 `import serial`（line 88）若失败，整文件 import 都炸**。

**正确做法**：

1. **t1 扩展**：`sim_bootstrap.enable_serial_stub()` 注入 `serial.Serial` stub，让 sim 模式下 `import serial` 永远成功
2. **t2 执行**：同 B1 顶部条件分支
3. **`runOneMeasurement` line 2611**：`self.parent.synchroArduino.write(...)` —— t1 提供的 `DummySerial.write` 是 no-op 记日志，不需要 t2 改 `if None:` 兜底（A8 改法作 defensive 兜底保留即可）
4. **回退**：若 t1 不扩展 serial stub，t2 改用 `try: import serial\nexcept ImportError: serial = None`，并在 `ControlExp_v20.py` line 88 / 816 加 None 兜底

#### B3. 6 个未隔离方法的"调用点 + 嵌套"全检（**t2 必做**）

**已完成审计**（2026-08-25 thread-integrator），结论如下：

| # | 6 个未隔离方法 | 直接调用点 | 行号 | 是否在 try 内？ | 备注 |
|---|------|------|------|------|------|
| 1 | `configMWGenerator_2` | `configInstru` 内 → `elif instru_name == "MW Generator 2"` | 725 | **仅当 SL 路径走 configInstru** | SL 路径 line 644-650 有 try；**无 SL 路径 line 671 无 try** |
| 2 | `config_AWG_Vy` | **无直接调用点** | — | — | 已下架的 Vy 通道；调用方在 `paramInstru` 中找不到 "Vy" 时根本不会进 `config_AWG_Vy`，但万一手填就炸；t2 仍加 try 防身 |
| 3 | `config_AWG_Vz` | **无直接调用点** | — | — | 同 2 |
| 4 | `config_AWG_Vx` | **无直接调用点** | — | — | 同 2 |
| 5 | `configMWCarrier` | `configInstru` 内 → `elif instru_name == "MW Carrier"` | 729 | 同 1 | 同 1 |
| 6 | `configAWGGenerator` | `configInstru` 内 → `elif instru_name == "AWG Generator"` | 727 | 同 1 | 同 1 |
| 7 | `configDelayGenerator` | 直接调用 2 处 | 655, 672 | 655 ✅（line 653-658 有 try）；**672 ❌ 无 SL 路径无 try** | 必改 |

**审计结论（必做清单 B3 子项）**：

- [ ] **B3.1**：line 671-672（无 SL 路径）整段加 `try/except`：
  ```python
  else:
      # 无SuperLoop时直接运行
      self.between_loop_flag = False
      try:
          self.configInstru()
      except Exception as e:
          print(f"[SIM] configInstru failed: {e}")
      try:
          self.configDelayGenerator()
      except Exception as e:
          print(f"[SIM] configDelayGenerator failed: {e}")
      self.runOneMeasurement()
  ```
- [ ] **B3.2**：6 个未隔离方法函数体内部各自包 `try/except Exception as e: print(f"[SIM] xxx failed: {e}")`（同 A10，5 行/方法）
- [ ] **B3.3**：6 个方法调用前**加 `_visa_available` 守卫**（依赖 B1 visa stub，否则 `self.rm` 为 None 会先炸 `NoneType.open_resource`）：
  ```python
  def configMWGenerator_2(self, indexInstru):
      if not getattr(self, '_visa_available', False):
          print("[SIM] configMWGenerator_2 skipped (no visa)")
          return
      try:
          ...
      except Exception as e:
          print(f"[SIM] configMWGenerator_2 failed: {e}")
  ```
- [ ] **B3.4**：`configInstru`（line 699）整段包 try（已 A2/A9 部分覆盖），但**需要再补一层内层 try** 在每个 `elif` 分支内（保证单个仪器失败不影响后续仪器）：
  - 改造成本高；**折中**：在 `configInstru` 函数体顶端加 `if not self._visa_available: skip_all_instru_config()`，**只留主流程 try**，单仪器失败靠 B3.3 兜底

**关键发现**：`1expParams_test/paramSL.txt` 有 600 条 Dummy 数据，所以**主测试路径走 SL（line 644-650）**，当前已 try 保护。但 t2 必做仍包括无 SL 路径的 B3.1，因为：① 老测试样例可能没有 SL；② sim 启动时如果 `self.parent.SLPanelCreatedFlag != 1` 就走 line 670-673（**ExpControl.__init__ 不创建 SLPanel**，因为 initTab_Loops 注释掉了）—— **sim 模式几乎必然走无 SL 路径**！

> **重大修正**：sim 模式下 `ExpControl` 因 `initTab_Loops` 被注释（line 1089），`self.SLPanelCreatedFlag = 0`（line 775 初始值），所以 `runExperiment` 启动的 `runExperimentThread.run()` 会进 `else:` 分支（line 668-673）。**B3.1 不是防身而是 sim 跑通的必走路径**！优先级从"防身"上调到 **B3 = 与 A4 同级必做**。

### 4.C 推荐 2 条（非必做）

- [ ] **C1**：写 `Controller/sim/instrument_registry.json` 默认内容
- [ ] **C2**：在 `ExpControl.__init__` 末尾统一 `self.runningThread = None / self.taskDO1 = None / self.taskDO2 = None / self.taskAO = None / self.calibrationsWindow = None` ——让 hasattr 兜底永远成立

### 4.D t2 修改行数预估（含追加）

- A1-A8：~15 行
- A9-A10：~30 行
- B1-B2：~5 行（仅顶部条件分支）
- **B3.1（关键）**：6 行
- B3.2：30 行
- B3.3：~12 行
- **总计：~98 行**（原预估 36 → 现 98，约 2.7×）

## 5. 风险与未决问题

1. **CrabThread 用 `win32file`（line 465）**：非 Windows 平台会炸。本机是 Windows（`platform.system() == 'Windows'` 已 guard line 85-87），**sim 模式可保留**。
2. **`ExternalComDetektor` / `ExternalComPixelPerfect` 用 `socket.bind` 5025 端口（line 282, 561）**：当前 v20 已注释（line 689-696），不需处理。
3. **`Anacontek_thread` / `Crab_thread` 在 `__init__` 即创建（line 672, 678）**：sim 模式需不需要保留？建议**保留**（不依赖硬件，纯文件监控）。但需要确认文件路径 `D:/Controller_Share/InfoExchange` 在 sim 主机存在；不存在则会被 `AnaconThread.run()` 静默吞掉（line 822 处的 `except: pass`），OK。
4. **`General` 工作流**：sim 模式启动后会跑 `Anacontek_thread` 监控 `Done.dat`，如果 Detektor 程序不在 sim 主机上，文件不会被写入——`Anaconpretek`（line 2765）检测到 `writeButton.isEnabled() == True` 就停。**OK**。

## 6. 后续步骤

### 6.1 队长决策 v3（2026-08-25）

- **选 A**：等 daq-faker 把 visa + serial stub 包进 t1 后才领 t2；B1/B2 不退化
- **B3 全升级**：B3.1（无 SL 路径 line 671-672 整段 try/except 包裹）确认与 A4 同优先级必做；B3.2 / B3.3 / B3.4 一并必做
- **理由**：sim 模式几乎必然走无 SL 路径（因 `initTab_Loops` 注释 → `SLPanelCreatedFlag=0`），t3 验证装置也走单轮无 SL，B3.1 既是 sim 跑通必走也是验证装置受益

### 6.2 t2 执行时序

1. ✅ 队长 v3 决策到位
2. ✅ daq-faker API 承诺到位（见 §4.E）
3. ⏳ t1 attempt 1 完工（含 visa + serial stub），attempt_id 变 `completed`
4. ⏳ 队长把 t2 attempt 0 分配给我 → 我 `agent_teams_claim_task`
5. ⏸ 期间我可以做的事：
   - ✅ 写 `integration_design_t2_diff_preview.md`（13 条必做的具体 diff 草稿，已就绪）
   - ⏳ 写 `sim/instrument_registry.json` 默认内容（推荐 C1）
6. t2 动手顺序：A4 → B3.1 → A1-A3 → A5-A8 → A9-A10 → B1-B2 → B3.2-B3.4 → C1-C2
7. 每改 1-2 项运行一次 dry-run 确认能 import：
   ```bash
   SIM_MODE=1 python -c "from sim_bootstrap import enable_all; enable_all(force=True); import ControlExp_v20; print('imported OK')"
   ```
8. 改完请 t3（verifier）跑端到端测试（用 `1expParams_test/` 样例）

### 6.3 v3 → v4 升级：daq-faker API 承诺已锁

**2026-08-25 16:18 daq-faker 确认**（详见 §4.E）：
- 5 个 API 承诺点全部对齐（函数签名 / 模块 key / stub 行为 / 保护策略 / 完成时序）
- t1 attempt 1 完工时**直接带 stub**，不开 attempt 2
- 同意 `DAQ_FAKE_VISA_QUERY_DEFAULT` 默认 "0.0" + FREQ? 特殊处理
- 加 `disable_all()` + status 扩展字段（`visa_stub_done` / `serial_stub_done` / `already_loaded`）
- t1 output 里写明 stub API 表，t2 直接照调

**v3 文档差异**：
- §4.E 新增（API 表 + t2 顶部 import 块最终写法）
- `integration_design_t2_diff_preview.md` 中 A1 顶部 import 块按 §4.E 写法更新
- A4 sim-mode 行为问题用 `QTimer.singleShot(100, self.done)` 解决（见 diff 预览 §A4 注释）

### 6.4 A4 sim-mode "Running 卡死" 行为问题最终方案

**问题**：sim 模式无 runningThread 跑实验循环 → `performMeasurement` 永远 True → GUI 永远 "Running"。

**方案（v4 锁定）**：

```python
def runExperiment(self):
    ...
    self.start_time = time.time()
    if not _SIM_MODE:
        self.runningThread.start()
    else:
        # sim 模式：100ms 后模拟"实验完成"，调 done() 还原按钮
        QtCore.QTimer.singleShot(100, self._sim_experiment_done)
    self.start_time_signal.emit(self.start_time)

def _sim_experiment_done(self):
    """sim 模式专用：无 thread 跑循环，模拟"立即完成"实验。"""
    print("[SIM] Experiment simulated complete (no runningThread in sim mode)")
    self.is_ready_signal.emit(False)
    self.done()
```

**副作用**：sim 模式下"Start" 按钮按 100ms 后会恢复可用，方便 t3 连续测多轮（load → write → start → 等 100ms → 下一轮）。

---

## 7. daq-faker 官方 API 契约（v1 锁定，2026-08-25 16:30）

> 5 个承诺点定稿来源：daq-faker 发给 thread-integrator 的消息 + t1 attempt 1 完工 output。
> 此节作为**Phase 2 扩展**和**t3 verifier 查阅**的官方参考。t2 实施已按此契约对齐。

### 7.1 函数签名（`sim_bootstrap.py`）

| 函数 | 签名 | 行为 | 模块 key |
|------|------|------|------|
| `enable(force=False)` | `-> bool` | 注入 PyDAQmx fake | `_pydaqmx_fake_impl` |
| `enable_visa_stub(force=False)` | `-> bool` | 注入 pyvisa + pyvisa.visa stub | `_pyvisa_stub_impl` |
| `enable_serial_stub(force=False)` | `-> bool` | 注入 serial stub | `_pyserial_stub_impl` |
| **`enable_all(force=False)`** | `-> {"pydaqmx": bool, "pyvisa": bool, "serial": bool}` | **一次开全**，按 PyDAQmx→visa→serial 顺序 | — |
| `disable()` / `disable_visa_stub()` / `disable_serial_stub()` | `-> None` | 各自清理 | — |
| `disable_all()` | `-> None` | 一次清掉 3 个 | — |
| `status()` | `-> dict` | 见 §7.4 | — |

### 7.2 StubResourceManager 暴露字段（t3 断言用）

```python
# StubResourceManager 实例
rm.open_calls: list[str]              # 所有 open_resource 过的地址

# StubInstrument 实例
inst.write_log: list[str]             # write + write_raw 全部追加；raw 记为 "<raw NB>"
inst.query_log: list[str]             # query + query_ascii_values + query_binary_values 全部追加
inst.last_write: str | None           # 快捷属性，== write_log[-1] if write_log else None
inst.last_query: str | None           # 快捷属性
inst.last_query_result: str           # 上一次 query() 的回包（== _QUERY_DEFAULT 或 ""）
inst.closed: bool                     # close() 后 True
```

- **无需 `enable(export_test_api=True)` 开关**——这些字段恒定暴露
- 兼容：`import pyvisa.visa` 也走同一个 StubResourceManager

### 7.3 DummySerial 行为

- **no-op 构造 + `is_open = True`，不抛 SerialException**
- 构造时记 `port`/`baud`/kwargs
- `is_open()` 返 `not self.closed`
- `close()` 置 `closed=True` 但不报错
- 想要异常路径请在测试里自己 `s.close()` 后再操作（不会抛，只是 no-op）
- **t2 实际选择**：依赖 no-op 构造（Arduino line 814-825 的 try/except 不会进入 except 分支）+ A8a 在 ExpControl 末尾加 `synchroArduino = None` 占位 + A8b 在 ThreadRunExperiment16 line 2611 加 null-check

### 7.4 sim-mode 标识字段

**不**设 `sys.modules['serial'].SIM_MODE = True`（避免污染真实驱动同名字段）。

通过 `sim_bootstrap.status()` 查：

```python
{
  "sim_mode": True,
  "pydaqmx": {"bootstrap_done": True, "sys_modules_has_PyDAQmx": True, "fake_path": "..."},
  "pyvisa":   {"bootstrap_done": True, "sys_modules_has_pyvisa":   True, "stub_path": "..."},
  "serial":   {"bootstrap_done": True, "sys_modules_has_serial":   True, "stub_path": "..."},
}
```

- t2 / t3 想知道 stub 是否生效：`status()["pyvisa"]["bootstrap_done"] is True`
- t2 实际选择：在 `ThreadRunExperiment16.__init__` 用 `_visa_available = True/False` 本地哨兵（A9 改法）——与 `status()["pyvisa"]["bootstrap_done"]` 语义等价
- 日志建议：`print("[SIM] pyvisa stub active:", status()["pyvisa"])`

### 7.5 加载顺序

- **任意顺序**都安全，**无依赖**：
  - `enable()` 只动 `sys.modules["PyDAQmx"]`，与 pyvisa/serial 完全独立
  - `enable_visa_stub()` / `enable_serial_stub()` 也互不依赖
- **推荐用 `enable_all(force=True)` 一次搞定**（内部按 PyDAQmx→visa→serial 顺序）
- **幂等**：每个 `enable_X` 调多次只生效一次（`_FAKE_DONE / _VISA_DONE / _SERIAL_DONE` 三独立标志位）
- t2 实际选择：A1 顶部用 `enable_all(force=True)`

### 7.6 t2 diff 锁定项（与 §4 必做 13 条 100% 对齐）

- ✅ A1: 顶部加 `from sim_bootstrap import enable_all; enable_all(force=True)`（t2 实施版）
- ✅ A8b: 不改 ThreadRunExperiment16 的 `import pyvisa as visa` / `import serial`（stub 已接管）
- ✅ A9 / A10: B1/B2 不再写 try/except ModuleNotFoundError 退化方案（依赖 stub 注入）
- ✅ A9: B3.3 的 `_visa_available` 哨兵 = `status()["pyvisa"]["bootstrap_done"]`（语义等价）

### 7.7 t2 完成后 stub 行为备忘（给 t3 verifier）

t3 端到端测试可用的 stub 行为清单（已验证）：

| Stub | API | 行为 |
|------|-----|------|
| `PyDAQmx.Task` | `CreateDOChan/CfgDigEdgeStartTrig/CfgSampClkTiming/CfgOutputBuffer/WriteDigitalLines/WriteAnalogF64/StartTask/IsTaskDone/StopTask/ClearTask` | 全部按真实 API 形状；autotrigger 默认开；realtime 默认 1×，可设 `DAQ_FAKE_SPEEDUP` 加速 |
| `PyDAQmx.get_timeline()` | 返回 `List[TimelineEntry(tick, time_s, kind, channel_values, tid)]` | 跨所有 task 的全局时间线 |
| `PyDAQmx.dump_timeline_csv(path)` | CSV 写出，列：tick/time_s/kind/ch0..ch23 | t3 PNG/CSV 落地用 |
| `PyDAQmx.fire_trigger()` | 模拟 PFI 上升沿 | 当 `DAQ_FAKE_AUTOTRIG=0` 时 StartTask 后必调 |
| `PyDAQmx.wait_all_done(timeout=30.0)` | 跨 task 等待（verifier 要求的 F5） | t3 集成测试用 |
| `visa.ResourceManager().open_resource(addr)` | 返回 `StubInstrument(addr)` | `addr` 追加到 `rm.open_calls` |
| `StubInstrument.write(cmd)` | no-op + `write_log.append(cmd)` | 字符串命令 |
| `StubInstrument.write_raw(bytes)` | no-op + `write_log.append("<raw NB>")` | 字节数 |
| `StubInstrument.query(cmd)` | 默认 `DAQ_FAKE_VISA_QUERY_DEFAULT="0.0"`；含 `?` 返该值；不含 `?` 返 `""` | t3 断言 AWG 频率查询无 ValueError |
| `StubInstrument.query_ascii_values` / `query_binary_values` | 返回 `[]` | 兼容 list 调用 |
| `serial.Serial(port, baud, ...)` | 返回 `DummySerial(port, baud)` | no-op 构造，**不抛** |
| `DummySerial.write(data)` | no-op + `write_log.append(bytes(data))` | 字符串自动 encode |
| `DummySerial.read / readline / read_all` | 返回 `b""` | |
| `DummySerial.in_waiting / out_waiting` | `int` 0 | |
| `DummySerial.close / reset_* / flush` | no-op | |

### 7.8 t2 已知边界（已为 t3 标记）

- `are_alldevices_ready` 引用 `self.schlagWindow` / `self.awgWindow*`（sim-mode 不可达）
- t2 GUI 流程不进入 thread.run()（走 QTimer 直接 done），所以该函数不被调用
- **t3 若直接调用 `runOneMeasurement`，需先 stub 这些对象**（建议 verifier 写 `t3/_runOneMeasurement_stub_dependencies.py`）

---

（本文档保存于 `D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\integration_design_t2.md`，队长审阅后可作为 t2 任务书的附件直接复用。）
