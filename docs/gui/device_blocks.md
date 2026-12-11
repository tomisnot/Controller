# 设备块

块由设备在注册表里声明的 `frontend` 模块决定：项目内的 `.py`，与驱动同一套路径校验，需导出 `build_block(device, ports, parent, values)`。未声明时按 `kind` 取默认：

- 声明了 `frontend` → 载入该模块并调用它的 `build_block()`；
- `kind=timing` → `TimingBlock`，编辑器的边沿与负载引用转成设备的时序配置；
- `kind=simple` 或声明了参数 → `ParamBlock`；
- `kind=complex` 未声明 → 占位块（发布时会被拒绝）；
- 其余 → `ComplexBlock`。

`WaveformBlock` 的极简/完整形态是快照参数 `parameters.view`，`waveformAdopted` 只把采用的定义送入当前快照，不保存 samples。模块载入或构建失败时给占位块和原因，不静默换成别的块。

普通参数使用 `ParamBlock`，按注册类型验证，`changed(device_id, key, value)` 发出验证后的目标值。控件由 `ctrl/parameter_editors.py` 按参数类型与 `widget` 提示生成：布尔是勾选框、有选项是下拉、数值是带校验的科学计数法输入、多行与富文本用弹窗编辑、颜色用取色按钮。配置页将目标值写入当前快照，已登记的时序输出和波形通道由专用块编辑。

## 选取扫描参数

宿主调用 `block.set_pick_mode(True)` 进入选取态。块通过 `pick_fields()` 报告哪些控件各代表一个可扫参数；点中时发出 `slotPicked`：

```json
{"device": "dc", "parameter": "voltage", "path": "dc/voltage",
 "value": 2.75, "unit": "V", "display_unit": "V", "type": "number"}
```

- 简单设备用默认制度：每个**可写**参数自动成为一个槽，点它的控件即可；值类型来自注册（数字、布尔、字符串、样本都行），只读参数不可选。
- 槽的 `value` 与 `unit` 是**存储单位**下的值与单位，`display_unit` 是控件当前的换算单位（如 GHz、µs）。扫描行按 `display_unit` 输入并标出单位，写入快照前换算回存储单位。
- 复杂设备覆盖 `set_pick_mode()` / `slot_at()`，自己决定什么可点。时序块在表格模式点格子或列头、在信号模式点边沿或尺寸线；波形块的极简模式把每个任务参数控件接上了同一套协议。
- 选取态下块吞掉点击，不会进入编辑；退出后恢复原样。
- 已选中的变量会一直带黄色光晕：简单设备是那个输入控件，波形块是那个任务参数控件，时序块是那条边沿/那个格子/那一列的黄色描边——退出选取态也保留。编排页的每一行是同一份选择的严谨视图：地址、类型、取值方式、扫描值、状态，可移除；扫描值就是 `plan.axes`，随快照保存。

槽由 `ctrl/pick.py` 的 `Slot` 描述：`device`、`path`、`kind`、`key`、`value`、`unit`、`display_unit`、`label`、`type`。`path` 由块自己给，主干当作不透明字符串，原样交给注册表 `values` 声明的解析模块；`kind` 只是诊断标签，不是派发键。当前种类：

| kind | path 例子 | 可扫描 |
|---|---|---|
| `param` | `dc/voltage` | 是 |
| `timing.edge.at` / `.delay` | `dg/timing/edge[dg_a:2].delay` | 是 |
| `timing.cell` | `daq/timing/cell[do_mot][3]` | 是 |
| `timing.column.duration` | `daq/timing/column[3].duration` | 是 |
| `waveform.task_param` | `awg/waveform[Y].frequency_mhz` | 是：前端把每个扫描值写进任务参数；定义可带 `resolved`，也可只带任务脚本和参数值 |

地址能不能落到快照由 `ctrl/protocol.py` 解析：主干只写三条通用地址（`parameters[key]`、`mode`、`view`），其余交给注册表 `values` 声明的无 Qt 解析模块。`apply()` 失败抛 `SlotError`，`check()` 在编排页和运行前逐轴检查；失败的轴行标红、运行被拦下。块只提供 `ctrl/pick.py` 里标为可扫描的 kind。完整契约见 [时序系统设计](../timing_system.md) 第八节。

波形任务参数是个例外：它的“解析”发生在提交时——轴带 `definitions`，每个值一份前端生成好的完整定义。服务端不执行任务源码，只校验定义与参数值一致，再按点保存定义和程序。

设备管理的复杂卡片从运行证据渲染。需要独立状态控件时，设备管理页的宿主可传入 `body_factory`。通过卡片菜单的「设备配置」定位对应的配置块。
