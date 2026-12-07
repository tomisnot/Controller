# 波形编辑器：机制与设备管理的接缝

2026-12-06 · 依据 `ctrl/waveform_editor/`（`TASKS.md`、`workbench.py`、`model.py`、`tasks.py`、`task_bindings.py`）。

## 0. 一句话

> 它是一个**离线波形工作台**：从“几个旋钮”一路到“一段任务代码”，产出（定义 + 采样结果 + 修订号），由宿主决定上传与否。它**不碰设备**，所以它和注册表的接缝全在“设备能力”与“任务绑定”两处。

## 1. 四档编辑，三种格式

`WaveformWorkbench` 有四个页签，对应人想要的不同自由度：

| 页签 | 人给什么 | 产出（schema） |
| --- | --- | --- |
| 01 快捷 | 一个形状 + 几个旋钮（包络、幅度、频率） | v1：`basic` |
| 02 组合 | 一串块（每块一个形状/时长/参数），可嵌套成配方 | v2：`recipe` |
| 03 自定义 | 一段 Python 脚本 + `params` 表 | v1：`script` |
| 04 专用 | 任务文件声明的**公开参数**（其余公式在代码里） | v3：`task instance` |

四种都归一到“采样结果”：`generate(definition, profile) → {sample_rate_hz, channels, time_s, warnings}`。

“专用”可以**单向展开**到通用工作台（带上任务来源），之后通用编辑不会反向改任务——这是有意的：任务代码是资产，不是可来回揉的草稿。

## 2. 硬件边界从哪来：`DeviceProfile`

```python
DeviceProfile(kind="AWG"|"VSG", amplitude_limit=1.0, max_sample_rate=1e9, max_samples=200_000)
```

- `kind` 决定输出语义：AWG 是电压（V），VSG 是归一化 I/Q（FS），脚本模板也随之不同；
- 三个上限参与校验：采样率、点数、幅度；
- 注释写得很清楚：**默认值描述的是“离线示例”，不是某台仪器**。

也就是说：这个对象是**宿主提供的**，编辑器自己不知道真实设备能到多少。

## 3. 任务协议（04 专用）

任务 = 一个 Python 文件，含字面量 `TASK = {schema_version, id, version, name, kind: AWG|VSG, parameters[]}` 和 `build(parameters, profile)`。

- 元数据只用 AST 解析，**不执行**顶层代码；
- 生成在**独立子进程**里跑，默认 8 秒超时，可取消；不是权限沙箱；
- 参数有类型（number/integer/boolean/enum）、单位、范围；值用显示单位（MHz、µs），任务代码负责换 SI；
- `build` 返回 v2 定义（配方或脚本），再走通用引擎的硬件范围校验。

**参数属于实验方案**（每次运行可以不同），不属于设备注册——`TASKS.md` 明确写了这一条。

## 4. 任务绑定：现在挂在“注册表文件”上

设备记录里可选字段：

```json
"waveform_tasks": {"CH1": {"id": "example.aom_tone", "version": "1",
                     "sha256": "<64 位>", "source_file": "waveform_tasks/<摘要>.py"}}
```

`RegistryTaskBindings` 做三件事：把任务源码按 SHA256 写到注册表目录下的 `waveform_tasks/<sha>.py`；把引用写进设备的 `waveform_tasks`；读的时候按摘要校验，文件被改就报错。

**关键限制**（文档自己写的）：“当前适配 `RegistryDocument` 文件接口；生产设备管理服务尚未接入此功能。”

## 5. 与设备管理的接缝：七处矛盾

### 5.1 硬件上限有两个来源

注册表知道通道的类型/编号/单位/初值/分辨率，但**不知道**：最大采样率、最大点数、幅度上限、通道名、上传编码。这些只在 `DeviceProfile` 里，靠宿主硬编码。

→ 编辑器算出的波形可能超出真实设备；或者反过来，本可以更快的采样被默认值卡住。

### 5.2 两个“kind”不是一回事

- 设备类别：`simple / complex / independent / timing`（人填，决定注册要填什么）；
- 波形类型：`AWG / VSG`（决定输出是电压还是 I/Q）。

任务文件也声明 `kind: AWG|VSG`，并和 `profile.kind` 比对。注册表里没有这个轴——我们临时塞了 `settings.waveform_profile`，但这是补丁，不是设计。

### 5.3 任务绑定绕过了服务

绑定走的是 `RegistryDocument`（文件），不是 `registry_apply`。所以它**不经过修订号、不经过阻塞检查、不产生绑定事件**；而设备其它设置都要过这些。AI 改一个绑定也不会触发写权检查。

### 5.4 任务源码是散落文件，不是对象

源码被写成注册表旁边的 `<sha>.py`；快照里又单独存一份源码。而 `run_snapshot` 已经有内容寻址的 `objects` 表——两套资产存放方式并存，谁是真的说不清。

### 5.5 两个“参数”

设备参数（常驻、注册、可写、有证据槽）和任务参数（每次实验的值、随方案冻结）都叫 parameters。注册表里不能存任务参数（现在也没存），但界面上很容易让人以为它们是同一层。

### 5.6 VSG 的 I/Q 在注册表里没有位置

编辑器为 VSG 产出 `I`/`Q` 两路归一化数据（FS），注册表的通道只有 `waveform_output` + 单位 V。既不能声明“这是一对 I/Q”，也不能声明归一化满量程。

### 5.7 载频/功率在两处

波形定义里有 `carrier_hz`、`power_dbm`；注册表的设备参数里也有“载频/功率”。执行时以哪个为准？现在没有规则。

### 5.8（附）上传动作的签名太窄

注册表的 `upload` 动作是 `(sample_rate_hz, samples)` 单通道数组；编辑器结果是多通道、且厂商编码不同（AWG 波形 vs VSG I/Q）。注册表无法声明“上传格式”，只能由驱动自己猜。

## 6. 我会怎么改（方向，不是定稿）

1. **在设备上加一块 `settings.waveform`**：`{profile: AWG|VSG, max_sample_rate_hz, max_samples, amplitude_limit, channels: [{name, unit, iq}], encoding, upload_action}`。`DeviceProfile` 由它构造，编辑器不再有“离线默认值”。
2. **任务绑定搬进 `settings.waveform_tasks`**，通过 `registry_apply` 提交（复用修订号、阻塞、绑定事件、写权）。
3. **任务源码进内容寻址**：注册表只存摘要，源码作为 `run_snapshot.objects` 的资产；快照引用同一摘要。
4. **明确载频/功率的归属**：要么是设备参数（常驻），波形定义只引用；要么属于每次方案，冻结进快照。不能两边都能改。
5. **VSG 用两个通道 `i`/`q`（`analog_output`，单位 FS）表达**，或者给 `PORT_KINDS` 增加 `iq_output`——这要改 `catalog`，是一次格式变更。
6. **任务实例里的“能力快照”改成指向注册修订**（revision + spec digest），避免第二份硬件真相。

## 7. 我暂时答不上来的

- 任务参数要不要也进注册表（只读声明），好让设备页知道“这台设备能跑哪些任务、每个任务有哪些旋钮”？
- 厂商编码（AWG 文件格式、VSG 打包）算驱动职责还是算资产职责？现在两边都能解释。
- 一台设备多个槽位（CH1/CH2）时，`DeviceProfile` 是每槽一份还是每设备一份？现在是一份。
