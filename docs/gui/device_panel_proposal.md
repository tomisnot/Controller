# 设备管理页：能力分类树与旧版设备格

2026-11-12 修订并收口。布局暂定，现已包装为 `ctrl.device_panel.DevicePanel`，尚未替换独立设备内核的诊断 GUI。后续集成请读 [组件接入说明](../../ctrl/device_panel/README.md) 与 [模块交接说明](../device_management_handoff.md)。本文保留设计与旧版调查记录。

## 当前要求

- 只有一种分类，按设备能力分组。类别由注册表明确声明，用户可以自由调整；每台设备独立归类，驱动路径不参与分类约束。
- 拖动只改变选中设备的类别和顺序，不改其他设备。改名保留稳定设备 ID，注册编辑保存回独立 JSON 文件。
- 外部修改文件后，主动点击“载入文件修改”；不监听或轮询文件，不扫描设备。
- 单格内容参照旧版，不增加摘要图、预览图、重复当前值列或提交工具条。
- 真值、草稿、提交状态留在模型里，输入组件只负责呈现与发送编辑事件；颜色仍表达修改状态。

## 当前示例布局

外部保留能力分类树、网格、搜索和按需打开的注册详情。设备格内部调整为：

```text
  设备名称                         ●
  参数名        [数值]           单位
  参数名        [数值]           单位
  上条  最近一条指令
  驱动  文件路径
```

- 标题栏采用旧版的 36px 高度，只保留名称和可点击的连接状态灯；没有折叠箭头、类别徽标、额外状态文字行和省略号按钮。双击左树设备或右键设备格打开注册详情。
- 卡片宽度固定为 250 个 Qt 逻辑像素，约为原默认三列布局的四分之三。窗口变化自动换行，不拉伸卡片；去掉列数选择器。
- 简单设备只显示“参数名 / 输入框 / 单位”。回车或失焦提交当前参数，不显示提交、撤销按钮和当前值列。当前快照与错误说明可通过悬停和详情查看。
- AWG/VSG 直接复用旧 `LauncherUI`，设备格只有“前往独立页”入口；示例打开已有离线波形编辑器，不上传设备。
- 相机、SLM 直接复用旧 `IndependentUI`，显示“未配置状态源”和“打开程序”。示例没有外部启动路径，点击只提示未配置，不启动程序。
- 删除前版新增的合成波形、相机点阵、SLM 相位示意图和摘要显示代码。
- 页脚保留用户此前明确要求的驱动路径和上一条指令。注意：这两项并非当前旧代码页脚的原样复制，详见下面的核对。
- 所有卡片内容常显，已删除卡片折叠按钮、点击折叠及折叠状态存储。离线、失败和连接中也不隐藏参数与页脚。布局更新、改名不清空未提交草稿。

颜色：黄为未提交，蓝为等待模拟回执，绿为模拟回读一致，红为失败；状态灯和悬停文字提供补充信息。当前值不是从组件读取回来的事实，模型更新不会覆盖已有草稿。

## 状态灯与重连

旧版调用链已核对：`IndicatorButton` 点击建立菜单 → 发出 `actionRequested` → `DevicePage._on_block_action()` 检查实验锁 → 调用 bridge → 从连接状态刷新指示灯。指示灯自身不连接设备。

- 已连接：旧菜单为断连、删除；断连走 `detach_adapter()`，移除适配器并尝试 shutdown，保留设备格与 spec。它并不保证没有 shutdown 的驱动立即释放连接。
- 断开或失败：菜单提供重连、删除。重连先走 `bridge.reconnect()` 的 close → open；失败后页面会尝试按 spec 重建适配器、attach、open。
- 未装配：重试加载，页面按重连路径处理。
- 正在连接：没有可执行菜单；实验运行时菜单置灰，页面和 bridge 再次检查锁。
- 外部独立程序：旧页面拒绝本地连接动作。

新版组件复用旧 `IndicatorButton` 的按钮、圆灯、菜单和信号机制，仅提供本次需要的断连 / 重连 / 重试加载，不引入删除注册记录。动作发往宿主注入的 `StatePort.connection_action()`；演示实现位于 `demo_backend.DemoDeviceState`。连接状态和参数编辑状态分别存储：输入非法值不会把连接灯变红。

| 连接状态 | 灯色与操作 |
|---|---|
| connected | 绿，点击断连 |
| disconnected | 灰，点击重连 |
| failed | 红，悬停看原因，点击重连 |
| unknown | 灰，点击重试加载 |
| connecting | 黄，禁用重复操作 |

连接动作有模型层校验：有参数提交或连接任务在途、宿主锁定时拒绝；菜单同时置灰。重连经过延迟模拟回执才变绿，失败保留原因；只连接，不提交草稿、不恢复输出。连接期间禁止提交参数。相机/SLM 无本地连接，灯只显示未知状态，保持“打开程序”入口。

默认可用 Trap RF 的灰灯测试重连，变绿后再测试断连。示例仅支持 `demo://` 地址，其他地址返回失败且不尝试真实网络；正式驱动接入及实验锁来源仍属于设备内核集成工作。

## 旧版实现调查：自由度存在于哪里

本节基于当前仓库旧 GUI 的实际调用链，未启动真实设备。

### 1. 普通设备与扩展接口

`ctrl/gui/base_device_ui.py` 的 `DeviceUIBase` 提供：

- `build_default()`：按适配器声明生成参数行。
- `build_custom()`：返回自定义 QWidget，替换默认参数表。
- `build_entire_widget()`：绕过模板 body 构建，返回完整自定义内容；VSG 专用页实际使用了这个接口。

`ctrl/gui/device_page.py` 的 `device_ui_factory(name, spec, bridge)` 可为普通路由提供自定义 body。动态加载的 UI 类还可以按设备 key 替换已有 body。

**边界：完整自定义 body 不等于自动替换设备格外壳。** 页面仍由 `_assemble_block()` 包装 `BlockWidget`，保留标题栏和外层页脚。`skip_footer` 虽然还出现在注释/类属性中，但基类初始化将其实例值设为 False，外层装配也未读取该标志；不能据此声称已能取消整个外壳或页脚。

### 2. 复杂设备（AWG/VSG）

`ctrl/bridge/device_discovery.py::device_kind()` 读取适配器的 `DEVICE_META.kind`，区分 simple / complex / independent。这是呈现路由档位，与 AWG、VSG 等能力类别不是同一个维度。

`DevicePage._make_body()` 对 complex 优先创建 `LauncherUI`，这一步在 `device_ui_factory` 之前。因此内置 complex 设备格的默认内容是固定的入口按钮，**不会自动调用任意自定义卡片工厂**。

完整操作界面另行实现：

- `ctrl/gui/widgets/vsg_page_ui.py::VSGPageUI.build_entire_widget()` 自定义参数、开关、预览和动作记录。
- `ctrl/gui/widgets/awg_page_ui.py::AWGPageUI` 是普通 QWidget，独立组织 AWG 卡片与编辑内容。

所以复杂设备确有充分的专用界面自由度，旧 Device 页本身只保留轻量入口。

### 3. 独立设备（Detector / trapCamera / SLM）

`ctrl/devices/independent.py` 单独声明这些外部程序。旧版不把它们放进常规 registry/bridge；设备页固定创建 `IndependentUI`，只显示状态文字和打开程序入口。实际控制与布局由外部应用负责。

这意味着“独立应用的界面完全自由”，但不意味着“旧设备格已支持随意嵌入外部应用全部 UI”。旧实现还把独立设备追加在普通设备网格之后，不参与普通设备的拖动顺序。

还有一个旧代码限制：外部程序停止或状态源未配置时，页面把块设为 disconnected / unknown，`BlockWidget` 随之强制折叠并禁用 body，会把打开程序按钮也藏起来。本次只参考排布，不复制这一行为。

### 4. 页脚与历史注释不一致

`BlockWidget._build_footer()` 实际只创建 `UI: 模块名`。`DevicePage._assemble_block()` 传入的是 UI 类的 `__module__`，不是驱动文件路径。

`DeviceUIBase.build_body()` 获取最近命令后仅打印到控制台，并未把它加到可见布局。文件开头仍有“最近命令 + UI 模块文件名”的旧注释，但与当前实现不符。

因此本次遵循旧的标题/内容/页脚排布，并保留用户明确要看的驱动路径与上一条指令；不把旧注释当成已经实现的界面行为。

## 运行与验证

双击 `Controller/ctrl/device_panel/preview.cmd`，或执行：

```powershell
D:/python310/python.exe Controller/ctrl/device_panel/preview.py
```

示例注册表：`Controller/data/device_panel_demo/registry.json`。本次不改已有用户注册数据；旧文件中的展示参数、summary 等额外字段可保留，但不再在复杂设备格显示。

注册提交先校验再用 QSaveFile 替换，保存前检查外部修改。该检查不是多进程事务锁；生产版仍需独立注册服务串行应用配置。

验证命令：

```powershell
D:/python310/python.exe -m unittest check.test_device_panel check.test_device_panel_embedding -v
D:/python310/python.exe Controller/ctrl/device_panel/preview.py --smoke
```

示例不访问现有设备服务、不加载真实驱动。未进行视觉验收，供用户实看反馈。
