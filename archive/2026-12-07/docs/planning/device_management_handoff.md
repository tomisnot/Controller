# 设备管理模块交接与复用清单

后续接续以[新版任务书](nextgen_taskbook.md) B01/B02/B10 为准。2026-12-05 已完成注册服务、设备卡和主前端的虚拟闭环。本轮验收依据见[设备管理缺口与需求](device_management_gaps.md)。

> 2026-11-13 架构补充：接续同时遵循[分层热更新与 AI 架构](nextgen_architecture.md)和任务书 B13。现有内核将提供设备工作进程/物理资源交接边界；已有任务源码固定版本只是发布机制的一部分。下述组件完成度不等于新实验主干或热更新系统完成。

2026-11-12。设备页布局本轮暂停调整，代码已包装为可嵌入组件。下一轮先读本文，不重新编写已有内核、界面或波形编辑器。

2026-11-13 补记：设备页默认入口与连接灯已收归 `ctrl/device_panel/widgets.py`；波形输出契约为 `ctrl/waveform_editor/waveform.py`，通过 `result.to_waveform(definition)` 获取。新组件已解除对旧 `ctrl/gui`、`ctrl/bridge` 的依赖，旧九文件不再是保留例外。具体迁移名单见 [保留清单](new_code_keep_manifest_20261113.md)。这不代表下文的正式注册、状态端口与真实驱动接线已完成。

## 三项已有资产

| 资产 | 唯一实现入口 | 已有能力 |
|---|---|---|
| 设备执行内核 | `ctrl/device_manager/` | 设备定义、虚拟驱动、命令串行化、读写证据、租约、控制模式、版本检查、请求去重、恢复、SQLite 与 HTTP 服务 |
| 设备管理页面 | `ctrl/device_panel/` → `DevicePanel` | 普通 QWidget、注入数据与命令接口、固定宽度卡片、分类拖动、注册改名、状态灯操作、独立草稿、宿主专用页信号、自定义内容工厂 |
| 波形编辑器 | `ctrl/waveform_editor/` → `WaveformEditor` | 已完成的多档波形配置与生成组件；宿主接收采用结果 |

界面连接和参数演示在 `device_panel/demo_backend.py`。它不等于设备内核，也不处理真实 I/O、租约或崩溃恢复。正式硬件工作必须继续使用 `device_manager`；不要把演示计时器扩展成另一套执行内核。

## 后端接续入口

- 进程内：`from ctrl.device_manager import DeviceManager, DeviceSpec, DriverRegistry, Backend`。
- 服务客户端：`from ctrl.device_manager import DeviceClient`；复用 `snapshot()`、`execute()`，不另写第二套 HTTP 协议。
- 真实驱动接线：遵循 `backend.py::Backend`，原始驱动放在适配层后面，保留其协议行为；同设备 I/O 由内核串行管理。
- 虚拟验证：复用 `sim.py::virtual_drivers()` 与 `seed_demo()`。
- 开发诊断窗口：`ctrl/device_manager/launch.cmd` 仍使用已有的服务客户端表格 UI。它是内核诊断工具，不是本轮定下来的最终页面；不要为接入新页删除它的服务能力。
- 详细契约与限制：[设备内核 README](../ctrl/device_manager/README.md)。

## 本轮接线

1. `registry.json` 可用文本编辑器编辑。在设备页主动载入后查看差异、填写理由并提交。SQLite 保存生效修订、设备定义与绑定事件。后台文件编辑在显式提交前保留为草稿。
2. 设备卡 `version: 1` 合并身份、自述、状态和命令。设备按稳定 ID 引用。连接地址、物理身份证据和会话分别记录。改址沿用设备 ID，重连重新核对已登记的自报身份。
3. 手动提出或枚举的端点进入候选区。人工确认复用当前写权。注册、改绑和认领事件保存操作人、时间、前后绑定、证据与理由。占用或在途设备的绑定须等到资源可释放。
4. 设备页使用 `ServicePorts` 异步提交命令和同步事件增量。每个参数的反馈由该项证据决定。服务失联时连接与参数显示降级，重连后从当前快照恢复。
5. 主画布用 `ctrl/workspace/launch.py --endpoint` 从同一份设备卡生成新方案。既有方案继续保留原来的编辑内容，注册表变化触发悬空 ID 或通道规格变化诊断。

真实驱动装配、硬件枚举、时序程序下发、实验快照和结果归档、mecha/MCP 工具仍待接入。启动步骤和 RPC 契约见[设备内核说明](../ctrl/device_manager/README.md#注册表与主前端)。

## 已定下的 UI 约束

- 单一设备能力分类，用户可自由调类；不按驱动强制联动分类。
- 卡片固定 250 个 Qt 逻辑像素，自动换行；不折叠。
- 格内沿用旧版排布，不添加额外预览图、摘要、当前值列和提交工具条。
- 简单设备显示参数名/输入框/单位；复杂设备和独立程序默认轻量入口，可由宿主工厂替换内容。
- 连接灯表示连接状态，输入颜色表示编辑/提交状态，二者分开；运行事实不绑定组件。
- 界面与数据模型分离；移除界面不关闭设备或清空草稿。

旧版调查依据与演进记录见 [界面设计记录](gui/device_panel_proposal.md)。旧页只读预览工具已移入 `ctrl/tools/preview_legacy_devices.py`，不是正式应用入口。

## 清理与数据边界

- 原 `ctrl/device_panel_demo/` 迁移并拆分，删除旧实现副本。
- `ctrl/device_panel/preview.py` 只是演示启动入口，不再放业务代码。
- 保留 `data/device_panel_demo/registry.json`，不重置用户已经调整的分类与名称。
- 保留原始驱动、旧系统、参考备份、既有 AI 开发资产与内核数据库；它们不是本次演示残留。
- 未替用户提交、暂存或覆盖原有 Git 改动。

## 检查

```powershell
# 设备页与嵌入生命周期
D:/python310/python.exe -m unittest check.test_device_panel check.test_device_panel_embedding -v
D:/python310/python.exe Controller/ctrl/device_panel/preview.py --smoke
# 已有设备内核与服务
D:/python310/python.exe check/run.py device_manager
```

当前用例覆盖结构化端点、编辑文件的摘要与修订冲突、注册事务回滚、身份复核、候选确认、外部读回失败、服务失联、32 路通道编译和悬空引用。全量入口为 `python check/run.py`，其中 HTTP 和服务进程组需要 localhost。

2026-12-05 全量 291 项通过。使用临时目录启动独立服务后，两个 GUI 共读取 6 台设备，主画布编译了示例时序卡的 32 路输出。

测试使用临时注册文件和临时数据库，不能用正在运行的实验服务数据。没有进行真实硬件测试。
