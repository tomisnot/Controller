# 核心机制初轮代码扫描

> 状态：讨论稿。只按三条核心机制诊断，不提出重构方案，不修改业务代码。

## 判定标准

1. **设备注册**是设备身份、端点、参数、动作、通道和扩展能力的唯一事实源。
2. **配置快照**核心是“设备集合 + 这些设备的本次完整配置”，命令是其展开。
3. **前端**只做注册/快照投影与本地布局，设备块拥有内部逻辑。

## A. 明确违背或尚未闭环

| 问题 | 证据 | 违背的逻辑 |
|---|---|---|
| 正式快照只包含 DAQ，不包含设备页参数、DG/PS、波形采用 | [shell.py:176](<../ctrl/app/shell.py#L176>) 只取 DAQ plan；[shell.py:86-101](<../ctrl/app/shell.py#L86-L101>) 只提交该 plan | 快照不是“设备集合 + 完整设备配置” |
| GUI 自建第二套快照仓库，绕过正式服务 | [shell.py:159-160](<../ctrl/app/shell.py#L159-L160>)；[workspace_data.py:8-10](<../ctrl/app/workspace_data.py#L8-L10>)；正式服务仓库在 [ControllerService.py:82-84](<../ControllerService.py#L82-L84>) | 快照机制出现两个写入口和两个事实边界 |
| 时序前端自行构造设备、端点、驱动和通道 | [timing_ui/snapshot.py:36-67](<../ctrl/timing_ui/snapshot.py#L36-L67>) | 前端发明注册能力，而不是投影注册 |
| 宿主按 daq/dg/ps 固定 ID 覆盖注册声明的块入口 | [shell.py:190-196](<../ctrl/app/shell.py#L190-L196>) | 宿主绕过注册扩展契约 |
| 宿主固定从示例创建 DG/PS 计划 | [shell.py:172-175](<../ctrl/app/shell.py#L172-L175>) | 正式前端从示例发明实验内容 |
| 布局默认尺寸写入注册 settings | [device_config.py:21-31](<../ctrl/app/device_config.py#L21-L31>)；[tools/make_base.py:34-50](<../tools/make_base.py#L34-L50>) | 布局进入注册，并可能随注册冻结进快照 |
| 波形采用记录独立写本地文件，不进入快照 | [waveform_blocks.py:185-202](<../ctrl/app/waveform_blocks.py#L185-L202>) | 采用结果没有明确归属，可能与快照 tasks 分叉 |
| 设备页参数可直接 configure，形成第二条命令路径 | [service_ports.py:365-398](<../ctrl/device_panel/service_ports.py#L365-L398>) | 命令不必是快照展开；需决定手动调试是否例外 |

## B. 核心机制内部的结构性偏差

| 问题 | 证据 | 影响 |
|---|---|---|
| 快照数据模型把 devices、parameters、timing、tasks 设为并列槽，而不是“设备 + 设备配置” | [compiler.py:620-624](<../ctrl/run_snapshot/compiler.py#L620-L624>) | “完整设备配置”只靠引用关系维持，结构本身不强制 |
| 参数槽可缺省，没有检查设备全部可写参数是否赋值 | [compiler.py:582-596](<../ctrl/run_snapshot/compiler.py#L582-L596>) | 快照可能并不是完整配置 |
| label/category 进入冻结设备定义与哈希 | [compiler.py:158-172](<../ctrl/run_snapshot/compiler.py#L158-L172>) | 改名称/类别会改变实验身份，呈现未与快照分离 |
| 自动发现的不可控项被清空 | [compiler.py:606-614](<../ctrl/run_snapshot/compiler.py#L606-L614>) | 快照丢失不确定性事实 |
| 编译器仍接受 presentation 槽 | [compiler.py:584-591](<../ctrl/run_snapshot/compiler.py#L584-L591>) | 边界已有渗漏，虽当前未写入冻结体 |

## C. 合理但尚未接进核心机制的下游支撑

| 支撑 | 证据 | 判断 |
|---|---|---|
| 运行记录、事件、点完成、产物 | [run_snapshot/store.py:69-86](<../ctrl/run_snapshot/store.py#L69-L86>) | 属于快照之后的运行事实，合理；缺执行器消费者 |
| 编译产物读取 | [run_snapshot/service.py:168-173](<../ctrl/run_snapshot/service.py#L168-L173>) | 属于快照展开，合理；尚未执行 |
| 服务生命周期、鉴权、写权、停机收尾 | [ControllerService.py:76-100](<../ControllerService.py#L76-L100>) | 属于基础设施，合理；不应塞进注册或快照 |
| GUI 草稿、在途操作、连接状态 | [service_ports.py:92-110](<../ctrl/device_panel/service_ports.py#L92-L110>) | 属于临时客户端状态，合理；不能冒充注册或快照事实 |

## D. 归属不清、重复或残留

| 项目 | 证据 | 需要明确 |
|---|---|---|
| 正式启动默认导入演示注册 | [Controller.py:57-60](<../Controller.py#L57-L60>)；[demo_registry.py:59-89](<../ctrl/app/demo_registry.py#L59-L89>) | 是一次性初始化、测试夹具，还是正式设备来源 |
| data/app/registry.json 与正式服务注册并存 | 同上 | 哪份是唯一事实源，哪份只是导入源 |
| base_snapshot.json 与服务端快照仓库并存 | [workspace_data.py:30-38](<../ctrl/app/workspace_data.py#L30-L38>) | 是模板、草稿，还是另一个快照事实源 |
| RegistryDocument v1 文件注册表与正式 v2 服务注册表并存 | [device_panel/registry.py:11-57](<../ctrl/device_panel/registry.py#L11-L57>) | 应降级为演示/测试工具，还是继续承担正式职责 |
| legacy transport / legacy_presenter 兼容逻辑散落在核心模型 | [addressing.py:25-43](<../ctrl/device_manager/addressing.py#L25-L43>)；[model.py:144-180](<../ctrl/device_manager/model.py#L144-L180>) | 是迁移层还是核心能力 |
| OtherTimingPage 旧双时序页残留 | [shell.py:33-47](<../ctrl/app/shell.py#L33-L47>) | 未使用，是否删除 |
| 实验编排占位页与“运行记录以后接执行层”文案 | [shell.py:75](<../ctrl/app/shell.py#L75-L75>)、[shell.py:178-181](<../ctrl/app/shell.py#L178-L181>) | 界面成熟度与后端能力不一致 |

## 初步结论

当前不是缺少某一个模块，而是**三条核心机制还没有形成唯一闭环**：

- 注册已经在服务端形成正式机制，但启动导入、文件注册表和前端硬编码仍在旁边提供第二来源。
- 快照编译器和存储已经存在，但 GUI 没有统一收集“设备集合 + 完整设备配置”，而是另建本地仓库只提交 DAQ。
- 前端投影大体存在，但时序设备、示例计划和布局默认值仍有宿主越权代管。

因此，后续审查代码时，最重要的问题不是“这个函数乱不乱”，而是：

> **这段代码正在产生的事实，究竟属于注册、快照、运行记录，还是仅仅是一次性初始化/临时草稿？**
