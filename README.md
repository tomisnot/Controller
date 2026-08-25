# Controller

原子物理实验时序控制程序（Chadoq / ConDeTrol 平台）。

> 仪器包括：NI 数据采集卡（DAO）、2 台延时发生器、Schlag 脉冲盒、Rydberg 激发的 2 台 AWG、
> Rydberg addressing 单台 AWG、微波激发 2 台 AWG、单 addressing AOM 1 台、矢量信号源（VSG）。
> 全部时序在主控上做 PC 端编排，再下发到 AWG/DAQ/VSG/Schlag。

本仓库是 R1–R8 阶段重构后的稳定结构：所有源码按职责归类到顶层分类目录，
运行时通过 `path_setup.py` 把这些分类目录统一注册进 `sys.path`，使
`import DAOControl_1`、`import generalFunc`、`from sim_bootstrap import enable_all`
等裸名 import 在新结构下继续生效。

## 目录结构

```
Controller/                              项目根
├── README.md                            本文件
├── path_setup.py                        注册所有分类目录到 sys.path（自动 import）
│
├── main/                                入口程序
│   └── ControlExp_v20.py                主程序（PyQt5 GUI 入口，SIM_MODE 感知）
│
├── sim/                                 仿真引擎
│   ├── __init__.py
│   ├── sim_bootstrap.py                 入口引导：enable_all(force=True) 注 fake/stub
│   ├── wiring.py                        接线核心：visa 路由 + socket monkey-patch + ScpiTCPServer
│   ├── scpi_engine.py                   通用 SCPI 引擎（按键-值路由表）
│   ├── scpi_devices.py                  各仪器 SCPI 设备实现
│   ├── scpi_engine_self_test.py         SCPI 引擎自检（13 项）
│   ├── instrument_registry.json         15 仪器注册表（v1.1：含 engine_name / cmd_table）
│   ├── pulse_streamer_stub.py           Pulse Streamer 桩
│   ├── test_*.py                        各种回归测试
│   └── verify_*.md                      评审报告
│
├── verifier/                            实验时序验收（独立模块）
│   ├── README.md                        验收器使用说明
│   ├── run_verification.py              入口：A1–A11 验收步骤
│   ├── driver.py / instr_driver.py      时序驱动
│   ├── assert_timeline.py               时序断言
│   ├── build_expected.py                期望时序生成
│   ├── load_params.py / multi_iter.py   参数装载
│   ├── instr_assert.py / plot.py        仪器断言 / 绘图
│   ├── t6_verify.py / test_unit.py      单元 / T6 测试
│   └── expParams_mini / expParams_t6_mini / sim_output
│
├── experiment/                          实验执行后端
│   ├── ThreadRunExperiment16_Le_withelectrode.py   线程执行体（含 sim 模式隔离层）
│   └── archive/                         旧版本（保留）
│
├── gui/                                 PyQt5 GUI 组件
│   ├── windows/                         主窗口（ControlExp 主窗、Loops、Instruments、Calibrations、AWG、Schlag、DelayGen、…）
│   ├── dao/                             DAO（数字/模拟控制）面板
│   │   └── legacy/                      旧 DAO 窗口
│   └── common/                          通用控件 / 样式
│
├── devices/                             仪器驱动
│   ├── awg/                             AWG（Tektronix / Siglent / 单 addressing …）
│   │   └── legacy/                      旧 AWG 面板
│   ├── vsg/                             矢量信号源
│   │   └── legacy/                      旧 VSG 面板
│   ├── analog/                          模拟脉冲（Analog_pulese / Digital_pulese_v3 …）
│   ├── pulse/                           Pulse Streamer（jrpc）
│   └── legacy/                          旧设备驱动
│
├── lib/                                 通用库
│   ├── generalFunc.py                   通用函数（被各模块裸名 import）
│   └── barbutils.py                     barbu 工具
│
├── tools/                               辅助脚本
│   ├── long_waveform_calculator*.py     长波形计算（含 GUI 版）
│   ├── raman_fre.py                     拉曼频移
│   ├── Siglent_AWG_TEST.py              Siglent AWG 调试
│   └── Sinolink-MMEM_2.py               Sinolink 测试
│
├── params/                              实验参数（运行时生成/数据）
│   ├── 1expParams_test/                 A1–A11 验收参数
│   ├── Dummy/                           哑数据（保留）
│   ├── Raman_sweep_tests/               拉曼扫描测试
│   └── intensity/                       强度标定
│
├── waveforms/                           波形生成（数百个 .py，被参数文件动态 import）
│   ├── waveform_dir/                    波形脚本（按实验命名）
│   └── *.npy                            缓存的 numpy 数组（.gitignore 已含 waveform_data）
│
├── legacy/                              历史归档（仅保留，不维护）
│   ├── old_pyfiles/                     早期重构前的散落脚本
│   ├── untitled0.py                     一次性脚本
│   └── __pycache__/                     （运行残留，提交时已忽略）
│
├── sim_output/                          sim 模式运行输出（每会话一目录）
│
├── docs/                                设计/验收文档
│   ├── refactor_r6_gui_eval.md
│   ├── verification_design.md
│   └── verifier_README.md
│
├── integration_design_t2.md             R2 集成设计（v5：SIM_MODE 集成基线）
├── integration_design_t2_diff_preview.md
├── waveform_read_call_chain.md
├── diff_uncommitted.txt                  diff 摘要（过程产物）
├── fake_timeline_dump.csv                verifier 假时序（过程产物）
│
├── sim_bootstrap.py                     仿真引导单文件（在根，ControlExp_v20 顶部 import）
├── stubs_pyvisa.py                      pyvisa 单文件桩（在根，sim_bootstrap 加载）
├── stubs_pyserial.py                    pyserial 单文件桩（同上）
├── PyDAQmx_fake.py                      PyDAQmx 单文件假实现（在根）
├── PyDAQmx_fake_self_test.py            PyDAQmx 假实现自检（8 项）
│
├── vendored/                            第三方 vendored 代码（保留为只读）
│   ├── PyDAQmx/                         NI nidaqmx 兼容包（保留）
│   ├── pulsestreamer/                   Swabian Pulse Streamer 客户端（保留）
│   ├── serial/                          pyserial 兼容（保留）
│   ├── TheImagingSourceCamera/          相机 SDK（保留）
│   └── barbutils/                       barbu 工具（保留）
│
├── .vscode/settings.json
├── .gitignore
└── .agent-teams/                        AgentTeams 协作元数据（read-only）
```

## 启动方式

### 最简单：直接运行（带模式选择弹窗）

```bash
python run.py
```

首次会弹出小窗让你选「模拟模式 / 正式模式」，选完自动启动。
- 模拟模式：无硬件，NI卡/仪器全用本地模拟器（推荐开发调试）
- 正式模式：连接实验室真实设备

已设置 `SIM_MODE` 环境变量时跳过弹窗直接启动（适合脚本/命令行）：

```bash
# PowerShell
$env:SIM_MODE='1'; python run.py        # 模拟模式
$env:SIM_MODE='0'; python run.py        # 正式模式
# cmd
set SIM_MODE=1 & python run.py
```

等价写法：`python main\ControlExp_v20.py`（需自行设置 SIM_MODE）。

模拟模式下，设备访问被替换为：
- `import PyDAQmx` → `PyDAQmx_fake.py`（单文件假实现）
- `import pyvisa as visa` → `stubs_pyvisa.py`（v1）
- `import serial` → `stubs_pyserial.py`（v1）
- 网络端口被 `sim/wiring.py` 拦截到本地 `ScpiTCPServer` 桩

> 主程序入口 `main/ControlExp_v20.py` 顶部会自动 `_ROOT = ...` 把项目根
> 注入 `sys.path`，然后 `import path_setup` 注册所有分类目录，**所以无需
> 把项目根加到 PYTHONPATH**，直接 `python main\ControlExp_v20.py` 即可。

### 正式模式（真机）

- 弹窗选「正式模式」或 `SIM_MODE=0`；需要安装真实驱动：PyQt5、nidaqmx、pyvisa、pyserial、pandas、scipy、pywin32（win32file）
- 仪器需已上电并联网/接好线

## 验证命令

仓库自带的 3 套自检 + 时序验收器均可在模拟环境运行：

```bash
# 1) SCPI 引擎自检（13 项）
python -m sim.scpi_engine_self_test

# 2) 实验时序验收（A1–A11；mini 样例同）
python -m verifier.run_verification ./params/1expParams_test --tag final

# 3) PyDAQmx 假实现自检（8 项）
python PyDAQmx_fake_self_test.py
```

## 已知环境缺口

本仓库在开发机上未必装齐所有依赖；以下缺失不会阻塞 3 套自检（它们
只走 sim 路径），但会阻塞真机模式 GUI 启动：

| 依赖              | 影响模块                            | 阻塞范围                         |
| ----------------- | ----------------------------------- | -------------------------------- |
| `PyQt5`           | `gui/*` `main/ControlExp_v20.py`    | 真机 GUI 启动                    |
| `pandas`          | `main/ControlExp_v20.py`            | 真机 GUI 启动                    |
| `scipy`           | `main/ControlExp_v20.py`            | 真机 GUI 启动                    |
| `pywin32 (win32file/win32con)` | `main/ControlExp_v20.py`（仅 Windows） | 真机 GUI 启动     |
| `pyvisa` (PyVISA) | 真实仪器通信                        | 真机硬件模式                     |

`numpy` / 标准库 OK。3 套自检（scpi_engine / verifier / PyDAQmx_fake）走的是
完全 sim 化的路径，不依赖上述缺失项。

## 重构里程碑

- **R1–R7**：源码按 `main / experiment / gui / devices / lib / tools / legacy` 归类、
  数据目录入 `waveforms / params`、全代码路径引用已修复、`path_setup.py` 在项目根
  注册所有分类目录（git checkpoint: `ec11ee7`）。
- **R8（本阶段，最终收尾）**：
  - `ControlExp_v20.py` 归位 `main/` 并加路径引导
  - `old pyfiles/` 归位 `legacy/old_pyfiles/`
  - 根目录清单干净
  - 写本 README
  - 跑 3 套自检 + 时序验收全 PASS

详细设计见 `integration_design_t2.md`（R2/R8 集成基线）与 `docs/verification_design.md`。
