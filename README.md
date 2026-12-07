# Controller · 新一代实验控制系统

独立维护状态的实验控制软件，以设备管理和时序控制为核心。目标工作方式是 dsh 中的 AI 编排实验，一个紧凑 GUI 观察与接管；实验按配置快照—结果保存。稳定主干持续运行，任务、算法、模块和视图按明确边界更新。

## 设计与施工入口

- [功能需求基线](docs/nextgen_functional_requirements.md)：105 项需求，保留旧功能覆盖，新增分层热更新和 AI 操作要求。
- [架构方案](docs/nextgen_architecture.md)：主干/模块边界、版本共存、设备交接、mecha 接入与共同状态。
- [开发任务书](docs/nextgen_taskbook.md)：13 个工作包、30 个集成场景；从 B01 + B13 最小契约和虚拟实验闭环开始。
- [覆盖台账](docs/nextgen_coverage.json)：需求、责任和验收证据；设计项不等于已实现。
- [设备管理交接](docs/device_management_handoff.md)记录注册表、设备卡、状态端口和虚拟验收。
- [运行快照后端](docs/run_snapshot_spec.md#15-后端-v1-实装--2026-12-06)记录冻结格式、两级快照和实验提交接口。
- [主前端需求](docs/gui/frontend_requirements.md)与[主前端设计](docs/gui/frontend_design.md)：主 GUI 的使用者需求、实现状态与设计思路；实现入口为 `ctrl/workspace/`。
- [时序 UI 的硬件要求](docs/timing_ui_hardware_requirements.md)：以器件物理能力为准，UI 必须实现什么、必须拒绝什么、怎么验收。
- [电平图案模型](docs/ttl_signal_model.md)：多通道输出（数字 0/1 + 模拟电压）的完备定义（初始值 + 有序跳变 + 窗口 + 量化 + 原点），表格/信号两种视图共用一份文档。
- [电平图案文档格式](docs/ttl_pattern_format.md)：`ctrl/ttl_pattern` 背后的薄数据规范（v2：数字 0/1 + 模拟电压台阶，严格 JSON、无设备信息、原点可空）。
- [两页时序 UI 的任务分析](docs/timing_pages_analysis.md)：旧版两页各自承担什么任务（仅作线索，不作为需求来源）。

## 目前可运行的组件

Python 3.10+；GUI 使用 PyQt5、NumPy、pyqtgraph。以下为独立组件入口，尚不是完整的新实验主干：

启动入口都在各自组件目录里，仓库根只有文档：

| 入口 | 用途 |
| --- | --- |
| `ctrl/device_manager/launch.cmd` / `.py` | 虚拟设备内核服务及诊断窗口 |
| `ctrl/device_panel/preview.cmd` / `.py` | 可嵌入设备管理页的演示宿主 |
| `ctrl/waveform_editor/preview.cmd` / `.py` | 快捷、组合、自定义、专用四种视图的波形编辑器 |
| `ctrl/legacy_timing/preview.cmd` / `.py` | 旧版时序两页（DAO Control / Delay Generator）原样搬运的演示，只拆后端 |
| `ctrl/ttl_pattern/preview.cmd` / `.py` | 与设备无关的多通道电平图案编辑器（数字 0/1 + 模拟电压台阶，表格/信号双视图），供 DO、DG、PulseStreamer 与模拟输出共用 |
| `ctrl/workspace/launch.py` | 动作树画布、时序编辑和块内时间轴。用 `--endpoint` 连接设备服务 |

组件文档：[设备内核](ctrl/device_manager/README.md)、[设备页](ctrl/device_panel/README.md)、[波形编辑器](ctrl/waveform_editor/README.md)、[旧版时序搬运](ctrl/legacy_timing/README.md)、[TTL 图案模块](ctrl/ttl_pattern/README.md)。任务示例独立放在 `examples/waveform_tasks/`；所有验证代码集中在 [check/](check/README.md)。

设备页和主画布共用设备服务。虚拟时序卡的登记和启动命令见[设备服务使用说明](ctrl/device_manager/README.md#注册表与主前端)。完整实验运行主干、通用模块热更新、mecha/dsh 集成和真实硬件验证仍待建设。

## 验证与数据

```powershell
python check/run.py                                    # 全部分组；可加分组名只跑一块
python -m unittest discover -s check -p "test_*.py" -t . -v
python check/run.py device_manager
```

隔离检查只把新组件、`check/` 与任务示例复制到临时目录后重跑，不依赖旧 GUI/bridge。服务测试需要 localhost 通信，不连接真实设备。用户数据根与测试临时数据分开，不能用演示初始化覆盖现有注册或数据库。

旧代码仅作为功能/驱动/数据参考，不是新版运行依赖；参见[功能提炼](docs/legacy_functional_map_20261112.md)与[迁移保留名单](docs/new_code_keep_manifest_20261113.md)。
