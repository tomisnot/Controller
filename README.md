# Controller

原子物理实验时序控制程序（Chadoq / ConDeTrol 平台）。

> 仪器包括：NI 数据采集卡（DAO）、2 台延时发生器、Schlag 脉冲盒、Rydberg 激发的 2 台 AWG、
> Rydberg addressing 单台 AWG、微波激发 2 台 AWG、单 addressing AOM 1 台、矢量信号源（VSG）。
> 全部时序在主控上做 PC 端编排，再下发到 AWG/DAQ/VSG/Schlag。

本仓库经过 R1–R8（结构归类）+ P1–P2（归档/清理）+ P3（源码包迁 ctrl）重构：
所有活动源码统一在 `ctrl/` 下，运行时入口为项目根 `ControlExp_v20.py`（取代旧 run.py）。
通过 `path_setup.py` 把 ctrl/ 下各分类目录注册进 `sys.path`，使
`import DAOControl_1`、`import generalFunc` 等裸名 import 在新结构下继续生效。

## 目录结构

```
Controller/                              项目根
├── ControlExp_v20.py                    唯一入口（取代 run.py，默认模拟模式）
├── path_setup.py                        注册所有分类目录到 sys.path
├── README.md                            本文件
│
├── ctrl/                                活动源码包
│   ├── main/                            入口程序（ControlExp_v20.py 已移项目根，本目录留 .gitkeep）
│   ├── bridge/                          设备桥接层（DeviceBridge / AdapterFactory / DeviceSpec）
│   ├── devices/                         仪器驱动
│   │   ├── adapters/                    新链路适配器（说明书驱动唯一事实源）
│   │   ├── awg/legacy/                  旧 AWG 直连面板（P2-2 归档）
│   │   ├── vsg/legacy/                  旧 VSG 直连面板（P2-2 归档）
│   │   ├── analog/legacy/               旧 Schlag 驱动（P2-2 归档）
│   │   ├── pulse/legacy/                旧 Pulse Streamer 驱动（P2-2 归档）
│   │   └── independent.py               外部程序入口（Detector/trapCamera/SLM）
│   ├── sim/                             仿真引擎（SCPI Engine / wiring / device_tables / stubs）
│   ├── gui/                             PyQt5 GUI 组件
│   │   ├── windows/                     主窗口（WindowDelayGenerator；停用窗口在 windows/legacy/）
│   │   ├── widgets/                     新页体系（DevicePage / AWG/VSG 独立页）
│   │   ├── dao/                         DAO 面板
│   │   └── common/                      通用控件
│   ├── experiment/                      实验执行后端
│   ├── tools/                           辅助脚本与门禁（gates.py / validate_registry.py）
│   ├── verifier/                        实验时序验收
│   └── legacy/                          历史归档（仅保留，不维护）
│
├── vendor/                              第三方 vendored 代码（PyDAQmx / pulsestreamer / serial / ...）
├── lib/                                 通用库（generalFunc.py / barbutils.py）
├── params/                              实验参数（运行时生成/数据）
├── waveforms/                           波形生成（数百个 .py，被参数文件动态 import）
├── docs/                                设计/验收文档（P1 按主题归档）
├── data/                                项目数据（P1 清理后剩余）
│
├── sim_output/                          sim 模式运行输出（各文件自行清理，.gitignore 已含）
├── .vscode/settings.json
├── .gitignore
└── .agent-teams/                        AgentTeams 协作元数据（read-only）
```

## 启动方式

### 直接运行（默认模拟模式）

```bash
D:\python310\python.exe ControlExp_v20.py
```

默认以**模拟模式**启动（无硬件，NI卡/仪器全用本地模拟器，推荐开发调试）。
正式上线（接真机）时再切正式模式：

```bash
# PowerShell
$env:SIM_MODE='0'; python ControlExp_v20.py     # 正式模式
Remove-Item Env:SIM_MODE                        # 恢复默认（模拟）
# cmd
set SIM_MODE=0 & python ControlExp_v20.py
```

> 环境要求：GUI 需要 PyQt5（本机在 python310 环境）。

模拟模式下，设备访问被替换为：
- `import PyDAQmx` → `ctrl/sim/PyDAQmx_fake.py`（sim_bootstrap 注入）
- `import pyvisa as visa` → `ctrl/sim/stubs_pyvisa.py`
- `import serial` → `ctrl/sim/stubs_pyserial.py`
- 网络端口被 `ctrl/sim/wiring.py` 拦截到本地 `ScpiTCPServer` 桩

### 正式模式（真机）

- 弹窗选「正式模式」或 `SIM_MODE=0`；需要安装真实驱动：PyQt5、nidaqmx、pyvisa、pyserial、pandas、scipy、pywin32（win32file）
- 仪器需已上电并联网/接好线

## 验证命令

仓库自带的全部门禁（G0–G3）可在项目根直跑：

```bash
# 全部门禁
python ctrl/tools/gates.py

# 只跑某一门
python ctrl/tools/gates.py --gate G1b

# 跳过 G3（无 PyQt5 环境）
python ctrl/tools/gates.py --no-g3
```

各门：G0 语法/ G1 单元/ G1b 设备层冒烟（24 项）/ G2 时序/ G3 GUI。

## 重构里程碑

- **R1–R8**：源码按职责归类、全代码路径引用修复、`path_setup.py` 注册
- **P1**：vendored 库归位 vendor/、docs 99 篇按主题归档、sim 输出 1GB+ 清理、
  waveforms 草稿脱库归 data/
- **P2**：gui/windows 停用 4 窗口下沉 legacy/、devices 老直连面板整族归档、
  registry.py 清 inert 条目、path_setup 同步
- **P3**（当前）：`bridge/devices/sim/gui/experiment/tools/verifier/legacy/main`
  源码包全部迁入 `ctrl/`；入口改为根 `ControlExp_v20.py`（取代 run.py）；
  消费方 import 替换由后续并行分片完成
