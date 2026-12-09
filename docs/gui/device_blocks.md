# 设备块

`ctrl/device_blocks.py` 不再解析注册表里的工厂字符串。块形态由设备能力决定：

- `kind=timing` → `TimingBlock`，编辑器的边沿与负载引用转成设备的时序配置；
- 声明 `settings.waveform_profile` → `WaveformBlock`，极简/完整形态是快照参数 `parameters.view`，`waveformAdopted` 只把采用的定义送入当前快照，不保存 samples；
- 其余 → `ParamBlock` 或 `ComplexBlock`。

普通参数使用 `ParamBlock`，按注册类型验证，`changed(device_id, key, value)` 发出验证后的目标值。控件由 `ctrl/parameter_editors.py` 按参数类型与 `widget` 提示生成：布尔是勾选框、有选项是下拉、数值是带校验的科学计数法输入、多行与富文本用弹窗编辑、颜色用取色按钮。配置页将目标值写入当前快照，已登记的时序输出和波形通道由专用块编辑。

## 选取扫描参数

宿主调用 `block.set_pick_mode(True)` 进入选取态。块通过 `pick_fields()` 报告哪些控件各代表一个可扫参数；点中时发出 `slotPicked`：

```json
{"device": "dc", "parameter": "voltage", "path": "dc/voltage",
 "value": "2.75", "unit": "V", "type": "number"}
```

- 简单设备用默认制度：每个**可写**参数自动成为一个槽，点它的控件即可；值类型来自注册（数字、布尔、字符串、样本都行），只读参数不可选。
- 复杂设备覆盖 `set_pick_mode()` / `slot_at()`，自己决定什么可点。时序块在表格模式点格子或列头、在信号模式点边沿或尺寸线；波形块的极简模式把每个任务参数控件接上了同一套协议。
- 选取态下块吞掉点击，不会进入编辑；退出后恢复原样。
- 已选中的变量会一直带黄色光晕：简单设备是那个输入控件，波形块是那个任务参数控件，时序块是那条边沿/那个格子/那一列的黄色描边——退出选取态也保留。编排页的每一行是同一份选择的严谨视图：地址、类型、取值方式、扫描值、状态，可移除；扫描值就是 `plan.axes`，随快照保存。

槽由 `ctrl/pick.py` 的 `Slot` 描述：`device`、`kind`、`key`、`value`、`unit`、`label`、`type`，以及派生的 `path` 与 `freezable`。当前种类（“可扫描”指后端能不能把它变成扫描点里的一份赋值；不可扫描的种类块根本不提供选择）：

| kind | path 例子 | 可扫描 |
|---|---|---|
| `param` | `dc/voltage` | 是 |
| `timing.edge.at` / `.delay` | `dg/timing/edge[dg_a:2].delay` | 是 |
| `timing.cell` | `daq/timing/cell[do_mot][3]` | 是 |
| `timing.column.duration` | `daq/timing/column[3].duration` | 是 |
| `waveform.task_param` | `awg/waveform[Y].frequency_mhz` | 是：前端把每个扫描值写进任务参数；定义可带 `resolved`，也可只带任务脚本和参数值 |

能不能扫描由 `ctrl/run_snapshot/slots.py` 的解析器注册表决定。块只提供 `ctrl/pick.py` 里标为可扫描的 kind；没有解析器的 kind 在前端直接不响应。加一个复杂设备种类 = 在块里发槽 + 在那里加一个解析器 + 把 kind 标为可扫描。

波形任务参数是个例外：它的“解析”发生在提交时——轴带 `definitions`，每个值一份前端生成好的完整定义。服务端不执行任务源码，只校验定义与参数值一致，再按点保存定义和程序。

设备管理的复杂卡片从运行证据渲染。需要独立状态控件时，设备管理页的宿主可传入 `body_factory`。通过卡片菜单的「设备配置」定位对应的配置块。
