# 从注册到前端：机制清单与硬编码审计

2026-12-06 · 依据 `ctrl/device_manager/catalog.py`、`ctrl/device_panel/`、`ctrl/timing_ui/`、`ctrl/app/`、`ctrl/run_snapshot/compiler.py`。

## 1. 现在有哪些“注册 → 前端”的机制

| 机制 | 入口 | 产出 | 用在哪 |
| --- | --- | --- | --- |
| 内核投影 | `catalog.describe(spec)` | `identity`（id/label/category/kind/driver/endpoint/evidence）+ `description`（parameters/channels/timing/timed_by/status_source） | 工作台画布（`workspace/registry.py`） |
| 设备页投影 | `ServicePorts._device_rows` | `id/name/category/driver/address/kind/parameters[]` | 设备页卡片（**不带 settings/channels/timing**） |
| 块入口 | `settings.block` → `device_blocks.entry_factory` | 一个 `QWidget` | 设备页复杂设备、浮窗 |
| 时序页设备 | `timing_ui/picker.devices_from_registry`（直接读面板 JSON） | `Device(id,label,kind,params)` | 时序页的绑定菜单与浮窗 |
| 计划 → spec | `timing_ui/snapshot.to_spec` | 设备/通道/参数/时序/停止/期望 | 提交快照 |
| spec → 冻结 | `run_snapshot/compiler._device` 白名单 | 设备定义、通道、参数、设置、类别 | 快照库 |
| 类别规则 | `catalog.validate_specs(strict=True)` | 简单→参数、时序→timing+通道、独立→无命令通道 | 登记校验 |

这些是“机制”：输入是注册（或注册的投影），输出是界面元素或编译产物，规则可枚举、可测。

## 2. 硬编码清单（按性质分三类）

### 2.1 呈现常量：可以硬编码，但应集中

| 东西 | 位置 | 值 |
| --- | --- | --- |
| 卡片宽、网格边距 | `device_panel/panel.py` | `CARD_WIDTH = 250` 等 |
| 图例、提示、树根文案 | `panel.py` | “全部设备 N”“能力类别”“黄：草稿…” |
| 车道高、表头宽、胶囊基高 | `timing_ui/widget.py` | `ROW_H=26`、`MIN_ROW=18`、`HEADER_W=148`、`BAR_H=18` |
| 颜色 | `widget.py:colour_for` | 按 id 哈希取调色板 |
| 模式按钮文案 | `widget.py:1155` | 区间 / 表格 / 信号 |
| 块内控件宽度 | `device_blocks.py` | 标签 38、输入 74、单位 30 |
| 占位文案 | `device_blocks.py` | “复杂设备 · 自带面板”“打开专用面板” |
| 控制台标题、页签、表头 | `app/shell.py` | “实验室控制台”“设备/时序·DAQ/时序·其它/运行”“快照/点/作者/时间” |
| 字体、样式、默认尺寸 | `app/launch.py` | 1440×940、Microsoft YaHei 15px |
| 选择器标题 | `timing_ui/picker.py` | “接一台设备” |
| 波形编辑器页签 | `waveform_editor/workbench.py` | “01 快捷…04 专用” |
| 波形默认能力 | `waveform_editor/model.py` | 1 V、1 GSa/s、200k 点 |

这些不影响“系统做什么”，只影响“看起来怎样”。问题是**散落**：同一个宽度在多处、同一句提示重复。

### 2.2 编造的事实：应该来自注册，现在写死

| 事实 | 位置 | 现在写死成 |
| --- | --- | --- |
| DAQ 设备身份 | `timing_ui/snapshot.py:to_spec` | `id="daq"`、`label=plan.name`、`category="时序"`、`driver=ctrl.daq.device v1`、`endpoint=sim/daq`、`simulated=True` |
| 负载的触发通道 | `to_spec` / `_load` | `binding="<load>/gate"`、`channels={"gate": trigger_input}`、`driver=ctrl.daq.loads v1`、`endpoint=sim/<id>` |
| 时序时钟 | `to_spec` | `clock="internal"` |
| 停止策略 | `to_spec` | `stop={sink, sink}` |
| 期望产物 | `to_spec` | `artifacts=("summary.csv",)`、`terminal_state="completed"` |
| 环境 | `to_spec` | `core="0.1"` |
| 演示计划的 32 路 | `timing_ui/demo.py`、`demo_devices.py` | 通道名、设备名、参数值、12 个步骤 |
| 控制台注册表 | `app/make_base.py` | 类别 “时序/时序负载”、DAQ 驱动 `ctrl/daq/sim.py`、地址 `sim://daq`、每路驱动 `ctrl/timing_ui/sim.py` |
| 演示任务块 | `app/demo_blocks.py` | 任务名 “example.aom_tone · v1”、字段 amplitude/frequency、值 0.6 / 1.0 |
| 演示设备表 | `device_panel/demo_backend.py` | 7 台设备的名称、频率、单位 |

这些是**真问题**：前端在替注册表说“这台设备是什么”。快照里的设备定义因此不是注册的投影，而是前端拼的。

### 2.3 两套 schema 并存（结构性问题）

- 内核：`DeviceSpec`（结构化 endpoint、identity、channels、actions、settings）；
- 面板/时序页：`id/name/driver/address/category/kind/parameters[]`（扁平，无 channels/timing）；
- `timing_ui/picker.devices_from_registry` 同时兼容 dict 与 list 两种参数格式——两套共存的直接证据。
- `app/make_base.py` 生成的是扁平 schema，再手工补 `kind`/`settings.block`，是混合体。

## 3. 前端里“没有机制、只有约定”的地方

| 东西 | 现在的约定 | 风险 |
| --- | --- | --- |
| 通道与设备的绑定关系 | `binding = "<device>/gate"` 字符串 | 换通道名或换触发口就断 |
| 参数单位 | `to_spec` 里 `unit or plan_unit`，其余地方信任声明 | 负载参数可能带空单位 |
| 块工厂签名 | `build_block(device, ports, parent)` | 没有类型约束，只能靠约定 |
| 时序页的设备来源 | 面板 JSON 文件 | 内核服务里改的设备，时序页看不到 |
| 演示数据 | 控制台直接用 `demo_plan()` | 用户以为那就是注册表里的东西 |

## 4. 清理顺序（按影响排）

1. **控制台改吃内核口径**：`data/app` 从 `DeviceSpec` 生成（或直接接服务），删掉 `make_base` 里的扁平 schema；时序页从同一份数据取设备与通道。
2. **`to_spec` 不再造设备**：DAQ 与负载都按 id 引用注册项；绑定用注册的通道 id；clock/stop/artifacts 进计划或实验声明，不从函数默认值来。
3. **一份投影**：`describe()` 之外不再有第二套字段映射；`_device_rows` 至少带上 `channels/timing/settings`，让面板与 `describe()` 同源。
4. **演示数据出生产路径**：`demo.py` 只做测试夹具；控制台从快照/注册构造初始计划。
5. **常量集中**：尺寸、颜色、文案进一个 `theme.py`；不是机制，但能让“哪些是呈现”一眼可见。
6. **退役 `workspace`**：它的 `_device_kind`、`presenter` 字段、块样式都与 `timing_ui` 重复。
