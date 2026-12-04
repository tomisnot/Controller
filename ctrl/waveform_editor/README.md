# 波形工作台

独立 PyQt5 组件，提供快捷、组合、自定义和专用四种视图。当前生成器支持 AWG 实数输出与 VSG 复数基带，采用结果由宿主接收。

2026-11-12 已实现专用模式：独立任务代码定义公开参数和内部公式，既能作为第四个视图使用，也能单独嵌入操作面板。见 [任务协议与接入说明](TASKS.md)。组件独立于设备管理页。

## 启动

双击本目录的 [preview.cmd](preview.cmd)，或直接执行：

```powershell
D:/python310/python.exe Controller/ctrl/waveform_editor/preview.py
```

依赖 Python 3.10+、PyQt5、NumPy、pyqtgraph。示例窗口默认 600×480。菜单“专用模式示例”提供 AOM 和修正高斯任务。控件间距 2–3 px、组合表行高 21 px、快捷区高 93 px。组合/自定义区与输出预览之间可拖动分隔条，右侧属性可折叠、滚动。

## 四种操作视图

- **快捷**提供单脉冲、回波、往返扫频、四音、脉冲列和主链加自由脉冲。宽度、间隔、强度、频率、扫宽/音间距和次数作为共享参数。公共包络可一次修改所有叶脉冲。
- **组合**提供接续、叠加、成组、复制、删除。Ctrl/Shift 多选后点“成组”，选组后点“进入组”，点“上层”返回。组属性可设置顺序/并行、组间隔、重复次数、周期与重复时相位策略。顺序组中每项的起点表示相对上一项结束的延时；并行组中的起点相对组开始。接续操作创建顺序关系，前项宽度修改会带动后项。
- **自定义**提供可信本地 Python，接收 `np,t,fs,duration,params`，设置 `samples` 返回数组或通道字典。“配方 → 脚本”保留已生成语义，“启用脚本”切换生成来源，“使用组合配方”恢复可视配方。仅切换视图保持当前来源。
- **专用**加载独立任务 Python 文件，仅呈现任务公开参数。可编辑代码、生成预览、保存方案和显式更新设备关联；成功生成后可以展开到通用视图。专用任务与通用草稿各自保留，展开后不反向推导任务参数。

组合表数值使用 SI 单位，也可填写 `width + gap` 等算术表达式。快捷栏按 µs、MHz 显示。参数关系窗口允许新增参数并用字符串表达派生关系，例如 `"gap": "2 * width"`。派生参数在快捷栏只读，可在参数关系中修改或恢复为独立数值。循环依赖和未知引用会产生诊断。

## 信号与相位

包络支持平顶、高斯、平顶高斯、线性边沿、指数和控制点。直接电平输出支持正负值；调制输出支持幅度包络、频偏和相位。属性中可编辑终频，或分别打开包络、频偏 Hz、附加相位 ° 的控制点编辑器。

控制点使用归一化位置 0–1，线性插值。导入两列 CSV/TXT 时要求数值、时间递增且无表头，时间归一化到 0–1，实际时长由信号块决定，幅度保留原数值。数据点随 JSON 保存。

四种相位策略如下。

| 策略 | 语义 |
| --- | --- |
| 每次重置 | 每个实例从其初相开始 |
| 全局单音参考 | 在局部积分之外加入起始频率相对全局时间的相位 |
| 连续累计 | 同名参考跨脉冲累计，空闲期间按上一个脉冲末端频率继续演化 |
| 空闲保持累计 | 同名参考跨脉冲累计，空闲期间保持相位 |

每个块可设置参考名，默认 main。不同参考名独立。共享累计参考的块发生重叠时报告冲突。初相与附加相位曲线是当前块的偏移，频率积分进入后续累计。光移项以 `light_shift × 校准后包络²` 加到频偏后积分，包含在 Nyquist 校验内。

块/组的“重复时新建相位参考”使每个实例使用独立参考作用域。组内块仍可共享该作用域中的参考。计算使用量化后的样本边界，频率曲线以梯形积分累计到终点，随后传递历史。

## 校准链

入口为“包络校准链”“块 / 组输出校准”和顶部“总线校准”。步骤按列表从上到下执行，支持启用、禁用、排序、名称和版本。配置随配方与 NPZ 保存。

支持增益/偏置、平方、平方根、多项式、查表、AOM 逆映射、I/Q 矩阵、FIR、显式限幅九类变换。多项式系数按常数项到高次项排列。数组、映射点及矩阵以 JSON 数值编辑。

- 包络链在调制前作用于实数包络，适用于目标量到驱动幅度的映射。
- 块输出链在该块生成后作用，组输出链在组内求和后作用，因此可区分先平方再求和与先求和再平方。
- 总线校准作用于最终合成输出。采用和导出使用校准后的样本。
- FIR 为因果卷积、零初态，完整尾部计入输出时长和顺序组排程。放在重复组内部时每次组实例独立初始化，放在外层时处理整个合成信号。
- AOM、查表和平方根检查输入域。I/Q 矩阵需要复数基带。复数信号的实数域校准应放入包络链。最终硬件范围检查独立于显式数学限幅。

实际路径的校准参数由用户或宿主提供。当前内置值用于演示数学处理流程。

## 保存、兼容与宿主接口

schema_version=2 保存层级配方、参数关系、曲线数据、校准链、脚本及输出配置。打开旧 schema_version=1 方案时转换为可生成相同数据的脚本来源，保留原始频率、相位和分段行为。旧组件类仍可通过 `ctrl.waveform_editor.widget` 导入，新组件通过包入口或 workbench 导入。

```python
from ctrl.waveform_editor import WaveformEditor, DeviceProfile, preset, generate

profile = DeviceProfile(kind="AWG", name="微波 AWG")
editor = WaveformEditor(profile)
layout.addWidget(editor)
editor.adopted.connect(on_waveform_adopted)

definition = preset("AWG", "echo")
definition["parameters"]["amplitude"] = 0.4
editor.set_definition(definition)
editor.generate_preview()

# 离线生成使用相同模型
result = generate(definition, profile)
```

GUI API 在 Qt GUI 线程调用。`definition_changed`、`waveform_ready`、`adopted` 供宿主连接。采用包含配方、结果与修订号。CSV 导出时间与 Y 或 I/Q，NPZ 同时保存完整配方。无效草稿、生成失败及过期结果禁用采用与导出。卸载组件前调用 `shutdown()`。

脚本在独立进程运行，默认超时 8 秒，可取消，具有当前 Python 的本机权限。生成上限由设备配置控制，示例为 1 V/1 FS、1 GSa/s 和 200000 点。层级最多 8 层，每层最多 200 项，展开最多 4096 个实例，累计计算预算 800 万样本。

VSG 采用 `RF = I*cos(2πf₀t) - Q*sin(2πf₀t)`，RF 载波与 dBm 元数据独立于基带。设备上传、触发和物理时钟同步由宿主衔接。真实硬件验证仍需在实验环境完成。

## 波形输出契约（2026-11-13）

`waveform.py::Waveform` 是独立于 Qt、旧 bridge 和驱动的输出快照。生成仍由现有 `model.py`、`recipe.py`、`engine.py` 和专用任务完成，不重复实现生成算法。

```python
# definition 与 result 应来自同一次 adopted 信号；或已校验的离线生成配置。
waveform = result.to_waveform(definition)
samples = waveform.channels["Y"]  # AWG，单位 V；VSG 为 I/Q，单位 FS
fs = waveform.sample_rate_hz
```

快照保存名称、设备类型、采样率、样本、警告、完整配置 JSON，以及 VSG 独立的 `carrier_hz` / `power_dbm`。时间轴从样本数与采样率推导，时长为 N/fs。交接时校验通道、实数有限值、长度、时间轴、采样率及射频设置；样本拥有独立只读存储，`definition` 返回配置副本。硬件幅度/内存限制仍由生成时的 DeviceProfile 与驱动校验，不在数据容器内写死。

专用模式必须提供生成时的 `resolved` 配置；转换过程不执行任务代码。配置/结果是否属于同一修订仍由编辑会话保证，数据校验不能证明任意两份数据具有相同来源。

旧 `to_bridge_waveform()` 已移除，调用方改用 `to_waveform()`。旧类型的自由 `params` 字典由明确字段替代；不提供伪装成旧 bridge 的兼容入口。GUI 的 CSV/NPZ 导出及设备诊断窗口上传已使用新契约；原有导出文件字段保持兼容。已有 v1/v2/v3 波形配置及生成功能继续保留。原始设备的专有二进制编码由未来驱动适配层完成。

隔离回归：`python -m unittest check.test_isolation -v`。该检查只把新组件、`check/` 和任务示例复制到临时目录后重跑，确认没有反向依赖旧 GUI/bridge。

## 验证

```powershell
D:/python310/python.exe -m unittest check.test_waveform_editor check.test_waveform_workbench check.test_waveform_engine check.test_waveform_tasks -v
```

测试覆盖旧生成接口、实际后台进程、三档配方一致性、嵌套组、校准顺序、FIR 尾部、相位累计/保持/重置、参数依赖、旧方案迁移及紧凑布局属性。
