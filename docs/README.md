# 文档索引

当前版本（2026-12-07 收束）保留的文档。探索性文档与旧前端设计已移到 `archive/2026-12-07/docs/`。

## 顶层

- [系统骨架](system_skeleton.md)：五个概念、六条定理、前后端分工。**先读这一篇**。
- [时序系统设计](timing_system.md)：整个项目的当前设计（注册、当前快照、plan、布局、时序、波形、运行）。
- [时序系统设计](timing_system.md) 第八节：复杂设备与接入协议（机制推导要求、注册是写入点、失败与接入步骤）。
- [设备/参数/命令模型](logic_model.md)：参数是槽、配置是全赋值、命令是赋值的执行形态。
- [命令模型](command_model.md)：命令结构、约定槽、证据与快照。

## 契约与机制

- [运行快照规范](run_snapshot_spec.md)：11 个槽位、规范化与哈希、两级粒度、静态校验。
- [设备管理与设备注册：机制说明](device_registration_explained.md)：内核与设备页、DeviceSpec 字段、注册事务。
- [注册信息 ↔ 设备页侧边栏](device_sidebar_mapping.md)：每个注册字段在编辑器里的唯一位置与保存路径。
- [前端阶段的五条逻辑](frontend_principles.md)：阶段性收束时的实现原则。

## 组件手册

- [设备块](gui/device_blocks.md)：块由注册的 `frontend` 模块决定，宿主只放不渲染。
- [设备配置页](gui/device_config_page.md)：8×6 网格、翻页、拖动避让、布局本地保存。
- [波形专用模式](gui/waveform_specialized_mode.md)：任务协议与专用编辑器。
- [波形任务协议](waveform_tasks.md)：任务源码、参数声明、生成会话；任务选择属于运行参数。

## 归档

- `archive/2026-12-07/ctrl/`：`daq`、`workspace`、`ttl_pattern`、`legacy_timing`、`gui`、`bridge`。
- `archive/2026-12-07/check/`：以上模块的测试。
- `archive/2026-12-07/docs/`：规划文档、探索性前端设计、旧分析与交接材料。
