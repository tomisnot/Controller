# 波形任务的前端融合（不是新机制）

2026-12-06 · 修正稿。上一版提的 `generator` 是重复发明——现有机制已经是“任务 + 公开参数 + 绑定”。

## 0. 现有机制（已具备）

- `SpecializedWaveformEditor` 按任务 `TASK.parameters` **自动生成极简表单**，只暴露声明过的参数（`specialized.py:79-107`）；
- 任务有身份：`id / version / sha256`，源码按摘要存放（`task_bindings.py`）；
- 绑定写在设备的 `waveform_tasks` 里，按槽位（`CH1`/`default`）；
- 设备卡、参数控件、通道都由注册表投影（`device_panel/panel.py`）；
- 复杂设备的专用界面由宿主挂：`DevicePanel(body_factory=…)` 或 `openDeviceRequested`。

所以“极简 + 本质是脚本”已经是机制本身。缺的是**前端把这几件接起来**。

## 1. 四个断点（代码依据）

### 1.1 提交只带回 label/category

`ctrl/device_panel/service_ports.py:29-38`：

```python
def commit(self, candidate):
    for device in candidate["devices"]:
        definition = deepcopy(self.ports.records[device["id"]]["spec"])
        definition.update(label=device["name"], category=device["category"])
```

候选里的其它字段（`settings.waveform_tasks`、参数镜像、能力）**全被丢弃**。所以从面板“更新关联”不会生效。

### 1.2 投影里没有 settings

`service_ports.py:182-193` 只投影 `id/name/category/driver/address/kind/parameters`。卡片拿不到任务引用，也拿不到能力。

### 1.3 复杂设备卡片只有一个按钮

`panel.py:216`：`elif device["kind"] in ("complex", "timing"):` → `DeviceEntry`（“前往独立页”）。没有参数行，没有任务行。

### 1.4 编辑器打开时没接注册表

`ctrl/device_panel/demo.py:57-60`：

```python
profile = (device.get("settings") or {}).get("waveform_profile", "AWG")
editor = WaveformEditor(DeviceProfile(kind="VSG" if profile == "VSG" else "AWG"))
```

`DeviceProfile` 是硬编码的，`bindings`/`device_id` 都没传。编辑器里的“关联…”只能自己去选一个文件，且 `RegistryTaskBindings` 假定 `registry.path` 是文件、源码写 `<root>/waveform_tasks/<sha>.py`；服务型注册表没有这个路径。

## 2. 接法（不新增机制）

1. **投影带 settings**：`_device_rows` 增加 `"settings"` 或至少 `"tasks"`（`waveform_tasks` 摘要）与 `"capability"`；
2. **提交不丢字段**：`ServiceRegistry.commit` 改为“以候选的 devices 为准”，除 `name→label` 外，允许 `settings`、`parameters` 的合法字段一起提交（走 `registry_apply` 的既有校验）；
3. **卡片**：complex 设备像 simple 一样显示参数（来源见 3），加一行“任务 `example.aom_tone` v1 · `<摘要>`”，双击打开专用编辑器；
4. **打开编辑器**：`DeviceProfile` 由设备能力构造（`settings.generator_capability`，名字待定）；`bindings=RegistryTaskBindings(service_registry_adapter)`；`device_id`、`slot` 从卡片带过去；
5. **绑定走服务**：`RegistryTaskBindings` 抽出一个 `asset_store` 接口（文件或 `run_snapshot.objects`），`bind()` 提交 `settings.waveform_tasks` 而不是顶层键。

## 3. 参数从哪来（关键一步）

要让卡片显示“那两三个旋钮”，参数必须在**设备参数**里。两种做法：

- **A 绑定时镜像**：`bind()` 把任务的公开参数拷进设备的 `parameters`（带 kind/unit/range/default）。注册 diff 可见；卡片直接画；换任务时参数集变化会被看见。
- **B 读时解析**：卡片现场读任务源码的 AST 取参数。需要资产可读、要处理解析失败，且卡片渲染依赖代码。

我倾向 A：注册表因此“给足信息”，前端只用投影，不执行代码就能画卡片。

## 4. 和“统一设备管理”的关系

- 绑定与参数镜像都在同一个 `registry_apply` 事务里：修订号 +1、写权检查、绑定事件；
- AWG 没有任何专属通道；“换任务/发布新版本”就是改设备登记；
- 快照冻结 `waveform_tasks` 的摘要 + 参数值 + 编译结果摘要，不冻结源码本体（源码进资产库）。

## 5. 仍需你定的

1. 能力块的名字与字段（`settings.waveform`？）——我倾向 `settings.waveform = {profile, max_sample_rate_hz, max_samples, amplitude_limit}`，由宿主（设备驱动）自己解释；
2. 参数值算设备还是方案：注册存声明与初值；每次实验的值进方案。AOM 的幅度/频率若要求“常驻”，就按设备参数写入；若按方案，就冻结进快照；
3. 任务源码进 `run_snapshot.objects` 还是继续放注册表目录（我倾向前者，但要给编辑器的“另存/发布”一条路径）。
## 6. 更正：没有“进方案”这回事

上一版把 AWG 的旋钮分成“设备参数”和“方案输入”，是我想复杂了。

**AWG 的旋钮就是设备参数**：走 `configure(device, values={...})`，有证据槽，提交后由驱动负责“重新生成并装载”这一副作用。

- `configure` 本来就接受**多个参数一次提交**，驱动可以用 `validate_configuration` 做跨字段校验（先后顺序、联合约束）——联合生效不需要新模型；
- 一次提交多个旋钮，证据仍按参数各记一条；驱动如果愿意，也可以在动作结果里回一个产物摘要；
- 没有“方案参数”这个类别。方案只有时序计划与快照；AWG 的旋钮不属于它们。

## 7. 那“复杂”到底复杂在哪

只在两处，且都不影响提交路径：

1. **UI**：块内部自己排版——几个旋钮、还是任务行 + 旋钮 + 按钮；
2. **注册**：设备绑定哪个任务、哪个版本，是注册表的事（`waveform_tasks`），改它走 `registry_apply`，不是运行时 `configure`。

所以块的契约只需要两个信号：`changed(device, key, value)` 与 `editRequested(device)`。上一轮提的 `scope` 撤回。

## 8. 提交语义只有一种

和设备页的卡片完全一样：**输入时记草稿，回车或失焦提交**（`textEdited` → 草稿；`editingFinished` → 提交）。没有“应用”按钮，没有批量提交。

块为此发三个信号：`draftChanged(device, key, text)`、`changed(device, key, value)`、`editRequested(device)`。宿主需要草稿就接第一个，不需要就只接第二个。

需要联合校验的设备（一次改几个参数才合法）由驱动的 `validate_configuration` 处理，而不是界面上加一个“应用”。
