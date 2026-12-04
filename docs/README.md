# 新版文档索引

2026-11-13 更新。建设依据为以下四份相互对应的文件：

1. [功能需求基线 1.1](nextgen_functional_requirements.md)：105 项能力；包含旧功能覆盖与用户新增的模块化、热更新和 AI 要求。
2. [架构方案 2.0](nextgen_architecture.md)：稳定主干、可更新区域、版本固定与交接、mecha/CodeAct 责任边界。
3. [开发任务书 1.1](nextgen_taskbook.md)：13 个工作包、30 个集成场景；M0–M3 的施工顺序。
4. [覆盖台账](nextgen_coverage.json)：责任包、验收入口、实现与验证状态。规划更新不提升实现完成度。

## 已有实现与交接

- [设备管理交接与复用清单](device_management_handoff.md)
- [设备内核](../ctrl/device_manager/README.md)
- [可嵌入设备页](../ctrl/device_panel/README.md)
- [波形编辑器](../ctrl/waveform_editor/README.md)及[专用任务契约](../ctrl/waveform_editor/TASKS.md)
- [TTL 图案模块](../ctrl/ttl_pattern/README.md)：与设备无关的多通道数字电平编辑器（表格/信号双视图）
- [集中验收套件](../check/README.md)：所有组件的验证代码都在 `check/`
- [TTL 图案文档格式](ttl_pattern_format.md)与[TTL 信号模型](ttl_signal_model.md)
- [设备页设计记录](gui/device_panel_proposal.md)
- [波形专用模式设计](gui/waveform_specialized_mode.md)

## 时序专题

- [时序 UI 的硬件要求](timing_ui_hardware_requirements.md)：以器件物理能力为准的 UI 强制项与验收口径。
- [两页时序 UI 的任务分析](timing_pages_analysis.md)：旧版 DAO / 延时发生器两页各自承担什么任务（仅作线索）。
- [旧版时序两页搬运](../ctrl/legacy_timing/README.md)。

## 来源与迁移

- [旧功能抽象及取证](legacy_functional_map_20261112.md)：功能证据，不要求继承旧结构。
- [新代码保留清单](new_code_keep_manifest_20261113.md)与[逐文件名单](new_code_keep_manifest_20261113.json)。
- 工作区原始讨论：[总体构想](../../新一代实验控制系统-设计构想.md)、[波形需求调查](../../波形组件-需求调查与扩展方案.md)、[波形模型与 GUI](../../波形组件-通用模型与GUI设计.md)。这些为历史背景，当前实施以新版需求/任务书/架构为准。

下一步：实现 B01 与 B13 的最小契约，用 E07/E23 验证“当前模拟实验固定 v1 运行，后台发布 v2，下一次提交采用 v2”。本轮架构设计不代表该闭环已经实现。
