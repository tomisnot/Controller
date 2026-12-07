# 前端由注册编译出来：现状梳理

2026-12-06 · 依据 `ctrl/device_manager/catalog.py`、`ctrl/workspace/registry.py`、`ctrl/timing_ui/picker.py`、`ctrl/timing_ui/snapshot.py`、`ctrl/device_panel/panel.py`、`ctrl/app/`。

## 0. 这条规矩到底在说什么

> 注册表是唯一的**因**，前端是**果**。前端只能**投影**注册里已经存在的事实，不能自己发明；投影的规则必须写下来、能测。

推论三条：

1. 注册里没有的设备，前端不显示（可以显示“未登记”占位，但不能伪造一台）；
2. 前端可以**派生**（由 `kind` 选形态、由 `channels` 画车道、由 `parameters` 生成控件），但派生规则是固定的、可枚举的；
3. 派生出来的东西（块、车道、卡片）不回流成新事实——布局、颜色、坐标都不进注册表，也不进编译。

## 1. 现在的投影地图

| 前端产物 | 由注册的什么投影出来 | 代码 |
| --- | --- | --- |
| 设备页分类树 | `categories` + `devices[].category` | `device_panel/panel.py` |
| 设备卡片 | `id / label / category / kind / parameters` | `panel.py`、`registry.py` |
| 参数控件 | `parameters[].kind / unit / minimum / maximum / writable` | `panel.py` |
| 画布块的类型 | `kind`（timing/independent/complex/simple） | `workspace/registry.py:_device_kind` |
| 画布块的参数 | `parameters`（初值、量程、choices） | `workspace/registry.py:_device_parameters` |
| 时序区域 | `settings.timing`（role/span/resolution/parent/trigger） | `registry.py:timing_block` |
| 时序车道 | 时序设备的 `channels`（kind/number/unit/initial） | `registry.py:_timing_channels` |
| 时序页可绑设备 | 注册表的 `id / label / parameters`（兼容两种 schema） | `timing_ui/picker.py:devices_from_registry` |
| 运行快照的设备段 | 快照时的注册修订 + 驱动版本 + 端点 + 通道 + 参数 | `timing_ui/snapshot.py:to_spec` → `run_snapshot` |

## 2. 已经确定的（建议写进契约）

1. **注册是唯一来源**；每次发布是一个事务，修订号 +1，文件摘要防手改。
2. **前端只投影，不新增事实**：没有注册的设备不画卡片、不画块。
3. **参数是自描述的**：key、label、kind（number/integer/boolean/string/samples）、unit、minimum/maximum、choices、readable/writable。控件由这些字段唯一决定。
4. **通道是物理的**：kind、direction、number、unit、initial、minimum/maximum。车道由这些字段唯一决定，同类通道号不重复。
5. **类别四档由人填**：简单/复杂/独立/时序；它决定“注册时必须填什么”（简单→参数、时序→通道、独立→无命令通道、时序→settings.timing）。
6. **时序设备由 `settings.timing` 声明**，通道必须是时序信号类型；区域之间的父子关系不能成环。
7. **布局不进编译**：x/y/颜色/顺序只属于呈现。
8. **快照冻结注册修订**：设备、驱动版本、端点、通道、参数、时序都进快照；换注册就是另一次实验。
9. **被拒的编辑不改文档**；显式提交才生效。
10. **独立设备没有命令通道**，因此不能声明可写参数或动作（内核已强制）。

## 3. 不确定的（要定的问题）

### 3.1 哪张注册表是真相
**已定**：内核服务（`DeviceSpec`）。设备页的 `data/device_panel_demo/registry.json` 是演示夹具，不是真相。控制台目前用了夹具（`data/app/registry.json` 同格式），属于要修的接线，不是待定的设计。

### 3.2 车道从哪来
**已定**：时序设备的 `channels` 就是车道，`timing_ui` 是通用前端，按通道画，不发明。真正的问题是 `ctrl/timing_ui/demo.py` 这套夹具在自造 32 路，以及 `to_spec` 把 DAQ 的 id/driver/endpoint 写死。改法：车道与设备都按注册表里的 id 和 channels 生成，夹具只做测试数据。

### 3.3 派生规则写在哪
**已定**：`timing_ui` 是现行规则；`workspace` 是过时的草稿，不参与。剩下的只是让 `timing_ui` 从 `describe()` 产物取设备与通道，而不是从面板夹具文件。

### 3.4 复杂设备的能力块
**已定**：让复杂设备自己定制，不搞中央 schema。**现状**：机制只有四个——`DevicePanel(body_factory=…)` 返回自定义 widget、`openDeviceRequested` 开独立窗口、spec 上的 `parameters/actions/channels`、`settings` 自由 dict。没有“能力块”的类型、校验或投影；复杂设备的扩展都裸放在 `settings` 里，谁写谁读。

### 3.5 生成器/任务绑定放哪
`waveform_tasks` 现在写在设备的顶层键，由 `RegistryTaskBindings` 直接改面板文件；没走服务。
**选项**：A 进 `settings`，走 `registry_apply`；B 保持顶层但补进服务。A 能复用修订、阻塞、绑定事件。

### 3.6 多槽位（撤回）
没有这个需求，是我编的。现在只有 `waveform_tasks` 的槽位字符串（`CH1`/`default`），没有“每槽能力”。

### 3.7 资产（任务源码/校准表）怎么进快照
现在：注册表旁 `<sha>.py` + 快照里另存一份源码。
**选项**：A 统一进 `run_snapshot.objects`（内容寻址）；B 各自为政。A 才能做“同一摘要在注册与快照里是同一份”。

### 3.8 载频/功率归谁
波形定义里有 `carrier_hz/power_dbm`，注册表参数里也有“载频/功率”。
**待定**：设备参数（常驻、可写、有证据）还是方案参数（每次不同、冻结进快照）。二者只能有一个主人。

### 3.9 类别（分组）
**已定**：`category` 是人为了方便打的长期标签，不影响命令、不影响校验，只用于树、搜索和发布时的类别清单。`kind`（四档）另说：它只决定“注册必须填什么”。

### 3.10 前端编译的边界
**已定**：前端把“注册里的设备 + 计划里的值”投影成 spec：设备按 id 引用、通道按 channel id 引用、参数写值。`to_spec` 现在的写死（`id="daq"`、driver、endpoint）和 `gate` 字符串都属于接线没接好，不是设计边界问题。

### 3.11 单位换算
µs/ns、MHz/Hz 谁负责？现在 `timing_ui` 内部用 ns，`to_spec` 写 µs，注册表写 ns。
**待定**：注册表统一 SI（ns/Hz/V），前端显示时换算。

## 4. 脏的地方（现状清单）

| 位置 | 问题 |
| --- | --- |
| `data/app/registry.json` | 面板 schema（`name/address/parameters[]`），却被控制台当唯一真相 |
| `ctrl/timing_ui/demo.py` | 演示夹具自造 32 路 `Device`，绕开注册表（测试数据可以，控制台不该用） |
| `ctrl/app/make_base.py` | 生成的是面板 schema，还补 `kind`，是两种格式的混合体 |
| `ctrl/timing_ui/snapshot.py:to_spec` | DAQ 的 id/driver/endpoint 写死，未按注册表引用 |
| `ctrl/timing_ui/picker.py` | 同时兼容 dict 与 list 两种参数格式——两种 schema 并存的证据 |
| `ctrl/workspace/registry.py:_device_kind` | 除 `kind` 外还按 `waveform_output` 通道推断，规则重叠 |
| `ctrl/workspace/document.py` | 字段仍叫 `presenter`，实际装的是 `kind` |
| `settings.waveform_profile` | 临时补的键，没有对应能力声明 |
| `ctrl/waveform_editor/task_bindings.py` | 直接写注册表文件，绕过服务 |
| `docs/device_registration_explained.md` | 之前把运行数据写成注册内容，已改，但读者可能还记得旧版 |

## 5. 建议的最小契约（一页）

**注册必须给**：

- 身份：`id`、`label`、`category`、`kind`、`identity`；
- 连接：`endpoint`、`driver`（+版本）、`simulated`、`resource_id`；
- 能力：`parameters`、`actions`、`channels`；
- 类别声明：时序→`settings.timing`；复杂→能力块（波形）；独立→`status_source`；
- 资产：任务/校准的摘要（不放源码本体）。

**前端只做五件事**：

1. 按 `categories/category` 列设备；
2. 按 `parameters` 生成控件；
3. 按 `kind` 选形态（卡片/块/区域）；
4. 按 `channels` 画车道；
5. 按参数值 + 注册声明生成执行用的 spec。

**固定派生表**：

| 输入 | 输出 |
| --- | --- |
| `kind=timing` | 时序区域，车道来自 channels |
| `kind=independent` | 外部块，只读状态 |
| `kind=complex` | 波形/图像/相位专用面板 |
| `kind=simple` | 参数卡片 |
| `channel.kind` | 车道几何（digital/analog/edge/waveform/rf） |
| `parameter.kind` | 控件（number/integer/boolean/string/samples） |
## 6. 呈现性的变更应当兼容

内核已经区分了“仅呈现”：`_only_presentation` 里改 `label/category` 不生成绑定事件。但快照侧没有这个区分——`to_spec` 把 label/category 写进 spec，spec 参与哈希，改名就换哈希。

**该改**：快照只冻结影响命令的部分（id、endpoint、driver+版本、channels、parameters 的量程/初值/单位）；label/category 作为呈现字段单独存，不参与哈希。这样改名、调分类不会让已有快照“作废”。

## 7. 真实的四个接线缺口（代码位置）

1. `ServiceRegistry.commit`（`service_ports.py:29-38`）只把 `label/category` 写回 spec，其它字段（含 `waveform_tasks`）被丢弃——通过面板“更新关联”实际不生效。
2. `_device_rows`（`service_ports.py:182-193`）投影里没有 `settings`——卡片拿不到任务引用与能力。
3. `DeviceCard` 对 `complex` 只放“前往独立页”（`panel.py:216`），不显示参数，也不显示任务行。
4. `ctrl/device_panel/demo.py:60` 打开编辑器时用硬编码 `DeviceProfile` 且未传 `bindings`——编辑器和注册表没接上。
