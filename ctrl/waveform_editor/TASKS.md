# 专用波形任务协议与接入

专用模式是操作面板组件。任务定义决定公开自由度，注册表记录设备与任务的关联，驱动继续负责硬件通信。编辑和生成均不自动上传或播放波形。

## 文件职责

| 文件 | 职责 |
| --- | --- |
| tasks.py | 无 Qt 的任务协议、静态元数据解析、编译和生成 |
| task_session.py | 独立于 QWidget 的草稿、修订号和后台进程状态 |
| specialized.py | 紧凑参数表单、代码编辑、预览和采用 |
| task_bindings.py | 任务源码发布与注册表关联，无设备 I/O |
| task_binding_dialog.py | 可选的注册表文件和设备选择界面 |
| workbench.py | 四种视图的装配与单向展开 |
| ../../examples/waveform_tasks/ | 独立具体示例，核心模块不导入它们 |

## 任务代码

每个任务为一个 UTF-8 Python 文件，包含一个字面量字典 `TASK = {...}` 和 `build(parameters, profile)`。元数据加载只解析 AST，不执行顶层代码；GUI 生成时在可取消、默认 8 秒超时的后台 Python 进程执行可信代码。进程不是权限沙箱。

`TASK` 必填字段：`schema_version: 1`、`id`、`version`、`name`、`kind`（AWG/VSG）和 `parameters` 列表。每个参数含 `key`、`label`、`type`、`default`，可选 `unit`、`description`、`minimum`、`maximum`。类型为 `number`、`integer`、`boolean`、`enum`；枚举另外声明字符串列表 `choices`。默认值和输入值必须符合声明，不接受未知参数。

参数值使用声明的显示单位，例如 MHz、µs；任务代码负责转换为通用生成器的 SI 单位。`profile` 是 DeviceProfile 的字典，包含输出类型、幅度上限、最大采样率和点数。`build` 返回现有 `schema_version=2` 波形定义，可以是配方，也可以是脚本。任意内部公式、固定系数和跨参数约束写在该函数中；约束失败应抛出带说明的 ValueError。返回值继续通过通用引擎的硬件范围校验。

可直接参考 `examples/waveform_tasks/aom_tone.py` 与 `corrected_gaussian.py`。前者公开频率和电压幅度，后者公开峰值和宽度；高阶系数保留在代码内。它们用于演示，并非实验室校准数据。AOM 示例假设能使用所需采样率，真实设备的离散时钟及循环播放约束仍需宿主适配。

## 嵌入与状态

```python
from ctrl.waveform_editor import DeviceProfile, SpecializedWaveformEditor

block = SpecializedWaveformEditor(DeviceProfile(kind="AWG"))
layout.addWidget(block)
block.load_task_file(task_path)
block.adopted.connect(on_adopted)
# 宿主卸载时调用 block.shutdown()
```

也可传入 `session=TaskSession(profile)`，由宿主持有会话。借用会话的视图 shutdown 只解除自身连接；会话所有者负责最终 shutdown。会话是真值，控件呈现草稿与状态。参数编辑使旧结果失效；仅当前修订生成成功后可采用、预览或展开。`adopted` 包含 definition、result、revision，由宿主决定如何提交实验或下发设备。

完整工作台使用 `WaveformEditor.load_task_file(path)` 自动进入第四个视图。通用和专用草稿分别保留。“展开到通用工作台”使用当前已生成的 v2 定义并附上任务来源；后续通用编辑不会反向改变专用任务。

## 注册表关联

```python
from ctrl.device_panel.registry import RegistryDocument
from ctrl.waveform_editor import RegistryTaskBindings, SpecializedWaveformEditor

bindings = RegistryTaskBindings(RegistryDocument(registry_path))
block = SpecializedWaveformEditor(profile, bindings=bindings,
                                  device_id="awg-main", slot="CH1")
block.load_bound_task(reload=True)
```

注册表中对应 device 的可选字段为：

```json
{"waveform_tasks": {"CH1": {
  "id": "example.aom_tone",
  "version": "1",
  "sha256": "<64 位源码摘要>",
  "source_file": "waveform_tasks/<摘要>.py"
}}}
```

设备 ID 加槽位标识一条关联。槽位由宿主约定，例如 default、CH1；不根据设备类别或驱动文件猜测。参数值属于实验方案，不写入此关联。当前适配 RegistryDocument 文件接口；生产设备管理服务尚未接入此功能。其他宿主可提供等价的 path、data、device、commit、reload 接口。

“应用代码”只替换当前任务草稿，参数恢复新定义默认值；“另存任务代码”保存可编辑文件；“更新关联”则在当前版本成功生成后，发布按 SHA256 命名的源码并提交注册表引用。“刷新”显式重新读取注册表，没有文件轮询。已有绑定保持旧内容，只有主动更新关联才切换版本；即使 version 文本不变，源码摘要仍能区分修改。已发布文件遭改写会报错。注册表提交失败可能留下未引用的源码文件，但不会自动删除历史版本。

## 实验快照与无 GUI 生成

专用方案使用 `schema_version=3`，保存完整任务源码、ID、版本、摘要及参数。会话还保存设备能力快照；生成后包含 resolved v2 定义。载入方案后需重新生成才可采用。普通 `generate(definition, profile)` 支持专用方案；在无 GUI 调用中同步执行可信任务代码。

当前快照完整保存单文件任务，外部文件、第三方库版本和校准资产尚不自动打包。任务应尽量自包含、确定性生成，避免读取 GUI 状态或控制设备。未来实验提交层还需保存实际设备设置、执行结果及环境信息。

## 检查

`test_tasks.py` 覆盖静态加载、两项示例数值、参数与设备约束、源码快照、实际后台进程、取消/超时/过期结果、自动表单、代码错误、注册表版本固定与工作台展开。测试采用离屏 Qt，不包含视觉检查或真实设备验证。
