# 注册信息 ↔ 设备页侧边栏：字段映射

2026-12-06 · 实现：`ctrl/device_panel/registration_view.py`（`registration_record` + `RegistrationSidebar`）。

## 1. 原则

注册里的每个字段在侧边栏有且只有一个位置，并明确标注“可改”还是“只读”。只读不是省略：要么显示值，要么显示“未声明”。

## 2. 映射表

| 注册字段 | 来源 | 侧边栏 | 可改 | 校验 |
| --- | --- | --- | --- | --- |
| `id` | 设备记录 | 身份 · ID | 否 | 不可变 |
| `label` | 设备记录 | 身份 · 名称 | 是 | 非空 |
| `category` | 设备记录 | 身份 · 类别（标签） | 是 | 必须在 `categories` 里 |
| `kind` | 设备记录 | 身份 · 设备类别 | 是 | 四类；发布时按类检查（简单→参数、时序→timing+通道、独立→无命令通道） |
| `simulated` | spec | 身份 · 模拟设备 | 否 | — |
| `identity` | spec | 身份 · 身份（人工/仅端点/自报） | 否 | 改址走端点对话框 |
| `resource_id` | spec | 身份 · 物理资源（有才显示） | 否 | — |
| `endpoint` | spec / 记录 | 连接 · 端点 / 地址 | 经改址对话框 | 传输形态与字段由 `addressing` 校验 |
| `driver` | spec | 连接 · 驱动（入口 · v版本） | 否 | 驱动版本随登记冻结 |
| `parameters` | spec | 参数 · N（每行：键 · 名称 · 类型 · 单位 · 范围 · 初值 · 读写） | 否 | 以注册表为准 |
| `channels` | spec | 通道 · N（每行：键 · 类型/方向 #号 · 单位 · 范围 · 初值） | 否 | 同类通道路号唯一 |
| `actions` | spec | 动作 · N（每行：键 · 名称 · 参数数 · 副作用） | 否 | — |
| `settings.timing` | spec | 类别声明 · timing | 否 | 时序设备必需 |
| `settings.timed_by` | spec | 类别声明 · timed_by | 否 | — |
| `settings.block` | spec | 类别声明 · block + 块入口输入框 | 是 | 格式 `module` 或 `module:callable` |
| `settings.waveform_profile` | spec | 类别声明 · waveform_profile | 否 | — |
| `settings.initial` | spec | 类别声明 · initial | 否 | — |
| `status_source` | spec | 类别声明（独立设备） | 否 | — |
| 运行状态/证据 | 服务 | 运行证据区 | 否 | — |

## 3. 组件怎么来（按 key + 值类型）

`RegistrationEditor` 不写死控件，而是按值/键选择：

| 值 / 键 | 控件 |
| --- | --- |
| `bool` | 复选框 |
| 枚举键（`kind`、`direction`、`transport`、`identity.kind`） | 下拉框，取值为注册里的键 |
| `int` / `float` | 输入框 + 数字校验器 |
| `str` | 输入框 |
| `dict` | 递归分组（一行一个键） |
| `parameters` / `channels` | 表格（键、名称、类型、单位、范围、初值、可写），可增删行 |

参数表的类型列是下拉（number/integer/boolean/string/samples），通道表的类型列取自 `PORT_KINDS`、方向取 in/out/inout。

## 4. 保存路径

编辑器产出**整份 spec**，交给 `registry.apply_spec(uid, spec)`：

- 演示后端：`RegistryDocument.apply_spec` 把它映射回扁平记录（name/category/kind/driver/parameters 列表/channels/settings）；
- 接服务：`ServiceRegistry.apply_spec` 用服务快照里的其它设备 + 这份 spec 组文档，发 `registry_apply`，服务端按原规则校验（类别已声明、kind 与能力相符、通道号唯一…），失败即拒绝。

可编辑的字段：名称、类别、设备类别、身份类型、模拟标记、端点（传输形态与字段）、驱动入口/版本、参数表、通道表、设置（含块入口）。

动作目前只列出（键 · 名称 · 参数数 · 副作用），动作自己的参数表还没做成可编辑。
