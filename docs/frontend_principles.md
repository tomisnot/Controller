# 前端阶段的五条逻辑

2026-12-07 · 阶段性收束。这五条是代码的组织原则，不是功能清单。

## 一、事实只有一份：注册；其余都是投影

- 设备的身份、端点、能力（参数/动作/通道）、类别声明只写在注册里；
- 前端只做投影：`kind` 决定形态、`parameters` 决定控件、`channels` 决定车道、`category` 只决定分组；
- 前端不发明设备、不发明通道、不猜能力；没有注册就没有卡片和块；
- 快照冻结的是注册修订（驱动版本、端点、通道、参数），不是界面状态。

代码：`device_manager/catalog.py`（describe）、`device_panel/service_ports.py`（投影）、`run_snapshot/compiler.py`（冻结）。

## 二、一个设备就是一个块，块里是什么由设备决定

- 契约只有三样：一个工厂（`settings.block` → `module:callable`）、一个 QWidget、三个信号（`draftChanged / changed / editRequested`）；
- 简单设备的块由宿主内置（`ParamBlock`），复杂设备的块由设备自己给；
- 宿主只负责解析入口、把块放进浮窗/网格/卡片，不读 settings、不画任务行、不猜参数；
- 入口失败回落占位块，并显示原因，不静默。

代码：`ctrl/device_blocks.py`、`ctrl/app/demo_blocks.py`、`device_config.py`（格子）。

## 三、参数就是设备参数，提交就是 configure

- 没有“方案输入”这种第二类参数；AWG 的旋钮和设备电压一样，走同一条写参数路径，各自有证据槽；
- 一次可提交多个值，联合约束交给驱动的 `validate_configuration`，界面不加“应用”按钮；
- 提交语义统一：输入记草稿，回车或失焦提交，同值不重复提交；
- 任务选择/版本属于注册（`settings`），不是运行时参数。

代码：`device_manager/kernel.py`（configure）、`device_blocks.py`（信号）、`device_panel/panel.py`（submission）。

## 四、时序前端是同一模板的实例，布局与事实分离

- 时序设备由 `settings.timing` + `channels` 声明；`timing_ui` 按通道画车道，DAQ/DG/PS 只是数据不同的实例；
- 编辑器可分离：同一份实例放进设备配置的整屏格子，不再有“第几页写死 DAQ”；
- 位置、大小、页码只是布局：存本地 `layout.json`，不进快照；
- 布局变更不影响运行事实，呈现性修改（名称、类别）与命令无关。

代码：`ctrl/timing_ui/`、`ctrl/app/device_config.py`、`ctrl/app/shell.py`。

## 五、先满足意图，再最小避让

- 拖动落点以用户指的那一格为准；压住别人时，被压的块滑到离原位最近的空位，而不是把用户弹开；
- 翻页要停留（0.45s）才触发，避免快速划过连翻；有边缘高亮与页码反馈；
- 拖动时有虚影：空位蓝、压住红色；松手后一次 settle 解决连锁让位；
- 这条是交互原则：**用户的落点优先，其他元素让路且尽量少动**。

代码：`device_config.DeviceCanvas`（settle / nearest_free / _turn_edge / preview）。

## 与之配套的几条硬规则

1. 类别四档（简单/复杂/独立/时序）由人填，决定“注册必须填什么”；`category` 是惰性标签，不影响任何行为；
2. 独立设备没有命令通道，因此不能声明可写参数；时序设备必须声明 timing 与逐路通道；
3. 被拒的编辑不改文档；注册修改一次事务发布，修订号 +1；
4. 动作只列出，不冒充可编辑；做不到的能力显示“未声明/未接入”，不假装有；
5. `workspace` 是过时草稿，不作为规则来源；现行规则在 `timing_ui` 与 `device_manager`。
