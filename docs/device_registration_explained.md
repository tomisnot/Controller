# 设备管理与设备注册

[设备注册表](../data/registry.json)定义已登记设备的身份、端点、类别、能力和扩展入口。每台设备使用稳定 ID。名称和类别可在管理页编辑，分类和顺序随登记一起保存。

## 文件与发布

`data/registry.json` 使用 `version: 2`，包含 `registry_revision`、`categories` 与 `devices`。启动时服务读取文件。运行时，设备配置页从服务的生效修订读取定义。设备状态、命令回执、占用和写权保存在运行数据中。

- 手工编辑文件后通过管理页「载入文件修改」预览和提交。脚本可调用 `registry_preview`，再用返回的摘要执行 `registry_apply_file`。
- 设备管理页的注册信息编辑使用 `registry_apply`。服务校验基准修订与文件摘要，保存后写回同一文件。
- 修改端点、驱动或能力前，需释放受影响的设备资源。设备 ID 退役后，更换物理设备时重新登记新 ID。

## 设备声明

| 字段 | 用途 |
|---|---|
| `id`、`label`、`category`、`kind` | 身份、显示名、归类与设备块类型。 |
| `driver`、`endpoint`、`identity`、`resource_id` | 驱动模块路径、设备端点、物理身份与共享资源。 |
| `parameters`、`actions`、`channels` | 参数和动作的类型、单位及范围，以及通道方向和类型。参数可带 `widget` 提示用哪种编辑控件，见下。 |
| `settings.timing` | 时序设备的窗口、分辨率与角色等硬件能力。 |
| `settings.waveform_profile` | 波形输出能力。 |
| `settings.waveform_parameters` | 从所采用的波形获得参数目标，例如将采样率映射到 AWG 的 `rate`。 |

简单设备的参数按类型与 `widget` 提示选控件：`scientific`/`line`（数值/单行）、`combo`（有 `choices` 或用 `widget` 指定）、`multiline` 与 `richtext`（弹出多行/富文本编辑器）、`color`（颜色选择）。`widget` 只是呈现提示，不改变值，也不进快照哈希；留空表示自动选择。字符串值仍按 4096 字限制校验。复杂设备使用内置占位块或按 `waveform_profile` 使用波形块。独立设备可使用 `endpoint.transport: "none"` 和可选状态源，以观察角色参与实验。任务脚本不属于注册：脚本选择是运行参数，保存在当前快照的波形参数里。

发布与运行细节见 [设备管理内核](device_manager.md)。设备在实验中的参数和能力版本由 [运行快照](run_snapshot_spec.md) 保存。
