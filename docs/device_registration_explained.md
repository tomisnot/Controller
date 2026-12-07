# 设备管理与设备注册：机制说明

2026-12-06 · 依据 `ctrl/device_manager/`、`ctrl/device_panel/`、`data/device_manager/registry.json`。

## 0. 一句话

> 注册表是**唯一的事实来源**：设备的身份、端点、能力、通道在这里定义一次；设备页显示它，时序页引用它，快照冻结它。

注册之后系统才知道“有哪些设备、它们能干什么、哪一路接哪台”。所以框架搭完之后，主要工作就是**把设备登记对**。

## 1. 两层，别混

| | 设备管理内核 `ctrl/device_manager` | 设备页 `ctrl/device_panel` |
| --- | --- | --- |
| 角色 | 真相：注册表 + 运行状态 + 命令 + 证据 | 编辑器：注册表的草稿与提交界面 |
| 存什么 | 注册表（`DeviceSpec` + 类别 + 修订号 + 退役 ID）+ 运行数据（状态、事件、租约、写权） | 一份 `registry.json` 草稿 |
| 碰硬件吗 | 是（驱动、连接、写参数、执行动作） | 否（只编辑与提交） |
| 生效方式 | 一次事务发布，修订号 +1 | 显式提交，交给内核去发布 |

### 1.1 草稿和 DeviceSpec 到底是不是同一份

设备页有两条路，**只有第一条连着内核**：

1. **接服务**（`ServicePorts`）：面板拿到的“注册表数据”就是服务快照里的 `records[uid]["spec"]`，即 **DeviceSpec 本身**；提交时 `ServiceRegistry.commit()` 直接 `deepcopy(spec)` 组一份内核格式的文档，发 `registry_apply`。所以这条路上**没有额外的转换层**——草稿就是 DeviceSpec 的深拷贝，改的就是 spec 字段。
2. **离线演示**（`RegistryDocument` + `data/device_panel_demo/registry.json`）：本地一份简化 schema（`id/name/driver/address/presenter/parameters[]`），只写文件、不进内核。这是演示壳自己的格式，也是**我们控制台现在用的那份**。

所以“草稿 ↔ DeviceSpec 没有转换”这个说法要修正：**接服务时它们本来就是同一份**；错位只发生在离线演示格式上。DeviceSpec 后来确实长出了 `endpoint / identity / actions / channels / settings / resource_id`，演示 schema 没跟——但这不影响服务路径。

设备页改的东西不会自己生效；`registry_preview` 先算 diff 与阻塞，`registry_apply` 才发布。文件被手改也不会静默生效——内核比对 digest。

### 1.2 注册 vs 运行：内核里到底存了什么

| 表 | 内容 | 属于注册吗 |
| --- | --- | --- |
| `devices.spec` | `DeviceSpec` | **是** |
| `registry_metadata` | 修订号、类别、退役 ID、文件 digest | **是** |
| `candidates` | 发现到的端点，等人认领 | 半：注册**之前**的队列，认领后才变成设备 |
| `devices.state` | 连接状态、读回值、上次动作、证据槽 | 否，运行数据 |
| `events` | 追加的事件流 | 否，运行数据 |
| `operations` | 请求 ID → 指纹 → 回执（幂等） | 否，运行数据 |
| 内存里的 leases / write authority | 租约、写权代次 | 否，运行数据 |

**结论**：注册只包含“定义”（设备身份、端点、能力、通道、设置）+ 类别/修订号/退役 ID。状态、事件、租约、候选（未认领的）、写权都是运行期的东西，只是和注册表住在同一个 store 里。

## 2. 注册表长什么样（内核口径）

```json
{"version": 1, "registry_revision": 0, "categories": ["射频源", "时序", "时序负载"],
 "devices": [ {DeviceSpec}, ... ]}
```

`DeviceSpec` 的字段，按“注册时必须想清楚”的顺序：

### 2.1 身份（不可变）

| 字段 | 说明 | 注意 |
| --- | --- | --- |
| `id` | 稳定标识，如 `mot_aom` | 退役后进 `retired_ids`，不能指向另一台设备 |
| `label` | 显示名 | 可改 |
| `category` | 类别（设备页左侧树） | 可改 |
| `kind` | `simple / complex / independent / timing`：设备类别，人填 | 决定注册时必须声明什么、界面按什么方式呈现 |
| `identity` | `manual / endpoint_only / reported` + 指纹 | 防止同一台物理设备被登记两次；已登记的指纹不能被覆盖 |

### 2.2 连接

| 字段 | 说明 |
| --- | --- |
| `endpoint` | 结构化：`{"transport": "vxi11", "host": …}`；`transport: none` = 没有命令通道（外部程序） |
| `driver` | 驱动入口 + 版本（装配时固定） |
| `simulated` | 虚拟/真机 |
| `resource_id` | 共享物理资源（机箱、总线）；同资源不能同时被两台设备占用 |

### 2.3 能力

- `parameters{}`：每个可配置量 = `label / kind(number|integer|boolean|string|samples) / unit / minimum / maximum / choices / readable / writable / max_items`。**时序页浮窗里能改的就是这些**。
- `actions{}`：设备操作 = `label / parameters / mutates`（如 `upload`、`identify`）。
- `channels{}`：物理输出/输入 = `kind(digital_output|analog_output|edge_output|waveform_output|rf_output|trigger_input|…) / direction / number / unit / minimum / maximum / initial / resolution / ramp`。**同一设备内同类通道路号不能重复**（DO 0 与 AO 0 可以并存）。

### 2.4 设置

- `settings.initial`：参数初值。
- `settings.waveform_tasks`：波形槽位 → 任务引用（AWG/VSG）。
- `settings.timing`：**时序设备的声明**——`{role, kind: grid|edges, span_ns, resolution_ns, parent_role, trigger}`；通道必须落在时序信号类型且有 `number`。
- `settings.timed_by`：负载设备属于哪个时序区域。
- `status_source`：外部程序（Detector/SLM）的只读状态来源；`transport: none` 的设备**不能声明可写参数或动作**。

## 3. 注册那一步发生了什么

1. **编辑草稿**（设备页）：改名称/类别/顺序、拖卡片换类别、打开注册信息改参数、改端点（`EndpointDialog`）。都是改文件，不生效。
2. **预览** `registry_preview`：解析 → 全量校验 → diff（added/changed/removed/order/categories）→ 阻塞项：
   - 设备还连着（先断开再改绑定）；
   - 目标物理资源仍被占用；
   - 身份指纹与已登记的不一致；
   - ID 已退役；
   - AI 写入时存在待人工确认的候选端点。
3. **发布** `registry_apply`：一个事务里对所有变更加锁、校验绑定、生成绑定事件（before/after/证据）、修订号 +1、写库并把 `registry.json` 镜像出去（带 digest）。
4. **登记之后**：连接/识别/读回/写参数/执行动作都走内核的命令门（写权、租约、证据槽）；运行状态不进注册表，进事件流。

候选端点（discovery）只有**人**能认领；AI 只能提议。

## 4. 都要注册啥（按设备类型）

### 通用底子

**必填**：`id`、`label`、`category`、`kind`、`endpoint`、`driver`、`identity`、`simulated`、`settings`（`parameters`、`actions`、`channels`、`resource_id`、`status_source` 按类别填）。

**`parameters` 不是通用必填**：它只是**简单设备**的界面（频率、功率、延时、曝光这类标量）。复杂设备注册的是任务与专用内容，独立设备注册的是状态来源，时序设备注册的是通道与时序结构。内核里 `parameters`、`actions`、`channels` 默认都是空字典，`parse_registry` 的严格模式也只对**时序设备**强制要求通道。

**四类设备是人填的，不是推导的**：注册时人指定这台设备属于哪一类，然后按类填不同的东西：

| 类型（人填） | 注册时要填的 | 不要填的 |
| --- | --- | --- |
| **简单** | `parameters`（标量：频率/功率/延时/曝光…）+ `endpoint` + `driver` | 通道（除非接了某一路） |
| **复杂** | `presenter`（wave/iq/camera/slm）+ 任务绑定（`settings.waveform_tasks`）+ 少量摘要参数 | 逐路时序通道、时序声明 |
| **独立** | `endpoint: {transport: none}` + `status_source` | 可写参数、`actions`——内核强制：无命令通道不许声明可写能力 |
| **时序** | `settings.timing`（role/kind/span/resolution/parent/trigger）+ 逐路 `channels` | 大量标量参数 |

**注册表里现在有 `kind`**（`simple / complex / independent / timing`，人填，默认 `simple`）。发布时按它检查：独立 ⇒ 端点必须 `none`；时序 ⇒ 必须有 `settings.timing`；简单 ⇒ 以 `parameters` 为界面；复杂 ⇒ 以任务/专用内容为界面。旧的 `presenter` 已经删除——它同时承担“分类”和“用哪个面板”两件事，含混且会被推断错。
## 2. 注册表长什么样（内核口径）

```json
{"version": 1, "registry_revision": 0, "categories": ["射频源", "时序", "时序负载"],
 "devices": [ {DeviceSpec}, ... ]}
```

`DeviceSpec` 的字段，按“注册时必须想清楚”的顺序：

### 2.1 身份（不可变）

| 字段 | 说明 | 注意 |
| --- | --- | --- |
| `id` | 稳定标识，如 `mot_aom` | 退役后进 `retired_ids`，不能指向另一台设备 |
| `label` | 显示名 | 可改 |
| `category` | 类别（设备页左侧树） | 可改 |
| `presenter` | `simple / wave / iq / camera / slm / timing / external` | 决定打开哪种面板 |
| `identity` | `manual / endpoint_only / reported` + 指纹 | 防止同一台物理设备被登记两次；已登记的指纹不能被覆盖 |

### 2.2 连接

| 字段 | 说明 |
| --- | --- |
| `endpoint` | 结构化：`{"transport": "vxi11", "host": …}`；`transport: none` = 没有命令通道（外部程序） |
| `driver` | 驱动入口 + 版本（装配时固定） |
| `simulated` | 虚拟/真机 |
| `resource_id` | 共享物理资源（机箱、总线）；同资源不能同时被两台设备占用 |

### 2.3 能力

- `parameters{}`：每个可配置量 = `label / kind(number|integer|boolean|string|samples) / unit / minimum / maximum / choices / readable / writable / max_items`。**时序页浮窗里能改的就是这些**。
- `actions{}`：设备操作 = `label / parameters / mutates`（如 `upload`、`identify`）。
- `channels{}`：物理输出/输入 = `kind(digital_output|analog_output|edge_output|waveform_output|rf_output|trigger_input|…) / direction / number / unit / minimum / maximum / initial / resolution / ramp`。**同一设备内同类通道路号不能重复**（DO 0 与 AO 0 可以并存）。

### 2.4 设置

- `settings.initial`：参数初值。
- `settings.waveform_tasks`：波形槽位 → 任务引用（AWG/VSG）。
- `settings.timing`：**时序设备的声明**——`{role, kind: grid|edges, span_ns, resolution_ns, parent_role, trigger}`；通道必须落在时序信号类型且有 `number`。
- `settings.timed_by`：负载设备属于哪个时序区域。
- `status_source`：外部程序（Detector/SLM）的只读状态来源；`transport: none` 的设备**不能声明可写参数或动作**。

## 3. 注册那一步发生了什么

1. **编辑草稿**（设备页）：改名称/类别/顺序、拖卡片换类别、打开注册信息改参数、改端点（`EndpointDialog`）。都是改文件，不生效。
2. **预览** `registry_preview`：解析 → 全量校验 → diff（added/changed/removed/order/categories）→ 阻塞项：
   - 设备还连着（先断开再改绑定）；
   - 目标物理资源仍被占用；
   - 身份指纹与已登记的不一致；
   - ID 已退役；
   - AI 写入时存在待人工确认的候选端点。
3. **发布** `registry_apply`：一个事务里对所有变更加锁、校验绑定、生成绑定事件（before/after/证据）、修订号 +1、写库并把 `registry.json` 镜像出去（带 digest）。
4. **登记之后**：连接/识别/读回/写参数/执行动作都走内核的命令门（写权、租约、证据槽）；运行状态不进注册表，进事件流。

候选端点（discovery）只有**人**能认领；AI 只能提议。

## 4. 都要注册啥（按设备类型）

### 通用底子

**必填**：`id`、`label`、`category`、`presenter`、`endpoint`、`driver`、`identity`、`simulated`、`parameters`、`actions`、`settings`（`resource_id`、`status_source`、`channels` 可空）。

**`channels` 只在有信息可写时才填**：声明了 `settings.timing` 的时序设备必须逐路登记（前端要靠它建车道、快照要靠它记边走哪一路）；负载设备可选（接了某一路开关就登记一个 `trigger_input`）；外部程序没有。`DeviceSpec.channels` 默认就是空字典，校验也允许空——只有 `parse_registry` 的严格模式对**时序设备**要求逐路通道。

**四类设备不是注册字段，是推导出来的**：

| 类型 | 怎么推 |
| --- | --- |
| 时序 | `settings.timing` 非空 |
| 独立 | `endpoint.transport == none`（没有命令通道，如 Detector/SLM 软件） |
| 复杂 | `presenter` 是 `wave` / `iq`（专用面板） |
| 简单 | `presenter == simple` |

`category` 是**用户自己的分组**（射频源/AWG/时序/时序负载…），和这四类正交。所以注册时不填“类型”；界面上应当**显示**推导出来的类型（“时序（因为它声明了 timing）”），而不是让人选——选了就可能和实际能力对不上，变成第二份事实。

### 时序设备（DAQ / DG / PulseStreamer）

- `settings.timing`：角色名、类型（grid 或 edges）、跨度、分辨率、父区域、触发源；
- 逐路 `channels`：`digital_output` / `analog_output` / `edge_output`，带 `number`、`direction`、`unit`、`initial`、`resolution`；
- `presenter: timing`。

### 时序负载（AOM/EOM/射频/线圈/相机）

- `parameters`：时序页浮窗里能改的那几个（频率、幅度、延时、曝光、Vx/Vy…）；
- 一个 `trigger_input` 通道（如果要被某一路开关）；
- `settings.timed_by` 指向所属时序区域。

### 外部程序（Detector / SLM / 相机软件）

- `endpoint: {transport: none}` + `status_source`；
- 不能声明可写参数或动作；快照里以 `externals` 出现（协议、声明信号、超时、超时策略）。

### 波形设备（AWG / VSG）

- `waveform_output` 通道 + `settings.waveform_tasks` 槽位 + `actions.upload`；`presenter: wave/iq`。

## 5. 现在控制台的缺口（必须知道）

`data/app/registry.json` 用的是**设备页的简化 schema**（`id/name/category/driver/address/presenter/parameters[]`），**不是内核的 DeviceSpec**：

- 没有结构化 `endpoint`、`identity`、`channels`、`actions`、`settings.timing`；
- 所以设备页能显示、能编辑草稿，但**发布不到内核**，时序页也只能拿到名字和参数。

要真正“统一的虚拟环境”，`make_base.py` 应当生成**内核口径**的注册表（`DeviceSpec` + `channels` + `settings.timing`），用 `parse_registry` / `validate_specs` 校验；设备页的草稿作为编辑视图，提交时转换成 DeviceSpec。