# 设备块：注册只给入口，块里是什么由设备决定

2026-12-06 · 实现：`ctrl/device_blocks.py`、`ctrl/app/demo_blocks.py`。

## 1. 契约

```json
"kind": "complex",
"settings": {"block": "ctrl/devices/blocks/awg.py:build_block"}
```

- 入口写法：`module:callable`，或 `module`（默认 `build_block`）；
- 工厂签名：`build_block(device, ports, parent) -> QWidget`；
- 返回的块发三个信号：`draftChanged(device, key, text)`、`changed(device, key, value)`、`editRequested(device)`；
- 没有入口、入口解析失败、工厂抛异常：回落 `ComplexBlock` 占位（显示原因）。
- 块里的任务行就是打开编辑器的按钮（`QPushButton#deviceBlockLink`），不再另放一个“编辑任务…”大按钮。
- 设备页主视图里的卡片可以点选：点卡片任意空白处、标题或“任务”链接以外的区域都会选中它，左侧列表同步高亮，右侧显示注册信息。

## 2. 宿主做什么

```python
from ctrl.device_blocks import block_for
block = block_for(device_record, ports, parent)
```

宿主不读 `settings` 的内容、不画任务行、不猜参数——只把设备记录和端口交给工厂，然后把返回的 widget 放进浮窗 / 卡片 / 配置页。

## 3. 谁负责什么

| 事 | 谁 |
| --- | --- |
| 声明有没有块、入口在哪 | 注册（`settings.block`） |
| 块里画什么、提交什么 | 设备自己的块 |
| 把块放进界面 | 宿主 |
| 简单设备的块 | 宿主内置 `ParamBlock`（按 `parameters` 画） |

## 4. 现状

- 控制台 `data/app/registry.json` 给 `awg`、`vsg` 写了 `settings.block`，指向 `ctrl/app/demo_blocks.py:build_block`（演示用的紧凑任务块）；
- 没有入口的复杂设备（如 DAQ）显示占位块 + “打开专用面板”；
- 时序页的通道表头浮窗仍用宿主 `factory` 注入（`DaqEditor.set_block_factory`），最终会改成同一条入口解析。

## 5. 还没做

- 时序页从注册表取 `settings.block`（现在靠宿主注入）；
- 服务型注册表的资产库接口（块里的“发布任务”要用）；
- 块内的提交目前落到 `state.stage`，还没有接 `configure` 的多值提交。