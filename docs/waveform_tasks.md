# 专用波形任务协议与接入

专用模式是操作面板组件。任务定义决定公开自由度，任务源码、版本、参数和摘要作为运行参数进入草稿/快照；注册表只声明设备能力。驱动继续负责硬件通信。编辑和生成均不自动上传或播放波形。

## 文件职责

| 文件 | 职责 |
| --- | --- |
| tasks.py | 无 Qt 的任务协议、静态元数据解析、编译和生成 |
| task_session.py | 独立于 QWidget 的草稿、修订号和后台进程状态 |
| task_dialog.py | 任务弹窗：一个任务的参数（通道只是输出）、确认写入、代码与方案、波形预览 |
| minimal.py | 极简页：通道芯片下的任务框（一套参数 + 通道徽记） |
| block.py | 设备块：持有会话与定义、显隐页签、快照与选取契约 |
| workbench.py | 01/02/03 三页通用编辑器的装配 |
| ../../examples/waveform_tasks/ | 独立具体示例，核心模块不导入它们 |

## 任务代码

每个任务为一个 UTF-8 Python 文件，包含一个字面量字典 `TASK = {...}` 和 `build(parameters, profile)`。元数据加载只解析 AST，不执行顶层代码；GUI 生成时在可取消、默认 8 秒超时的后台 Python 进程执行可信代码。进程不是权限沙箱。

`TASK` 必填字段：`schema_version: 1`、`id`、`version`、`name`、`kind`（AWG/VSG）和 `parameters` 列表。每个参数含 `key`、`label`、`type`、`default`，可选 `unit`、`description`、`minimum`、`maximum`。类型为 `number`、`integer`、`boolean`、`enum`；枚举另外声明字符串列表 `choices`。默认值和输入值必须符合声明，不接受未知参数。

参数值使用声明的显示单位，例如 MHz、µs；任务代码负责转换为通用生成器的 SI 单位。`profile` 是编辑器传给任务的一小组边界：`kind`、`unit`、`channel`、`amplitude_limit`、`max_sample_rate`、`max_samples`；多通道任务按每个物理通道分别生成，`channel` 告诉任务当前块对应哪个通道。它们来自编辑器自己的守卫常量，不是注册表项；真实上限由驱动在编译时判定。`build` 返回现有 `schema_version=2` 波形定义，可以是配方，也可以是脚本。任意内部公式、固定系数和跨参数约束写在该函数中；约束失败应抛出带说明的 ValueError。返回值继续通过通用引擎的硬件范围校验。

可直接参考 `examples/waveform_tasks/aom_tone.py` 与 `corrected_gaussian.py`。前者公开频率和电压幅度，后者公开峰值和宽度；高阶系数保留在代码内。它们用于演示，并非实验室校准数据。AOM 示例假设能使用所需采样率，真实设备的离散时钟及循环播放约束仍需宿主适配。

## 嵌入与状态

设备块是唯一入口（`ctrl/waveform_editor/block.py`），AWG 与 VSG 共用同一份代码：kind 与通道集合来自驱动模块的 `WAVEFORM_PROFILE`。块自己持有每通道一个 `TaskSession`；任务弹窗只借用这些会话，不拥有也不关闭它们。

```python
from ctrl.device_blocks import block_for

block = block_for(device, None, parent)   # 注册表 frontend 指向 ctrl/waveform_editor/block.py
block.assign_task(["1", "2"], source)     # 脚本入口：把任务装到指定通道
block.generate_task(["1", "2"])
block.adopt_task(["1", "2"])              # 写回块并请求提交
block.set_view("full")                    # 极简 / 完整
# 宿主卸载时调用 block.shutdown()
```

会话是真值，控件呈现草稿与状态。「确认」直接把定义写入设备并提交，不执行任务代码；只有「查看当前波形」和实际运行才执行 `build` 与采样生成。**参数属于任务，通道只是任务的输出**：一套参数同时写进该任务的每个通道切片（`task.group` 标识同一任务实例，`task.channel` 是物理通道），灯的键也按这一套参数算，不按通道重复。

完整态就是同一台编辑器的页签视图：01 快捷 / 02 组合 / 03 自定义 / 04 极简。进入完整态时会按当前通道已有的 resolved 定义装载通用页；通用页的编辑不反向改变任务参数。极简页的参数就是任务的一套参数：框里直接改、回车提交；点空通道新建任务、点任务框改任务，都在任务弹窗里完成确认写入、代码与方案读写、波形预览和删除。任务声明几个通道就占几个：载入任务文件时，弹窗按声明的通道数占用已选空通道及其后的邻近空通道，设备没有足够空通道时明确报错。`data/waveform_tasks/four_tone.py` 是四通道示例（相位差 0/90/180/270）。

## 任务选择

任务不属于设备注册。用户从文件载入任务代码，确认后，任务源码、ID、版本和摘要**作为波形参数**写进实验草稿/快照。注册表只声明设备的输出通道与前端模块（`frontend`），不保存任务默认值、槽位或源码路径。

## 实验快照与无 GUI 生成

专用方案使用 `schema_version=3`，保存完整任务源码、ID、版本、摘要及参数。确认写入时不含 resolved；预览或运行时才执行任务代码并生成 resolved。载入方案后可直接确认。普通 `generate(definition, profile)` 支持专用方案；在无 GUI 调用中同步执行可信任务代码。

当前快照完整保存单文件任务，外部文件、第三方库版本和校准资产尚不自动打包。任务应尽量自包含、确定性生成，避免读取 GUI 状态或控制设备。快照保存任务定义、源码摘要和参数；`resolved` 可选。没有 `resolved` 时，采样率和点数在导入或执行时生成，不保存 samples。运行结果经运行记录保存。

## 检查

`test_tasks.py` 覆盖静态加载、两项示例数值、参数与设备约束、源码快照、实际后台进程、取消/超时/过期结果、自动表单、代码错误、注册表版本固定与工作台展开。测试采用离屏 Qt，不包含视觉检查或真实设备验证。
