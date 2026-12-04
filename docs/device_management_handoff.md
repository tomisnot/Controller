# 设备管理模块交接与复用清单

> 后续接续以[新版任务书](nextgen_taskbook.md) B01/B02/B10 为准。下文是已有资产记录，不代表已满足正式注册、逐参数状态或新实验执行契约；合格能力复用，缺口在对应职责内修正，旧主干不作为新版依赖。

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

## 尚待完成，不能当成已实现

1. **正式注册服务**：用户要求独立文件可编辑、主动提交、不轮询、不自动扫描。现有内核的设备定义仍在 SQLite；`RegistryDocument` 已有显式加载/校验/原子写入基础，但其文件模式只覆盖本次面板样例。下一步确定正式声明结构，把 validate/diff/apply 接入内核，协调在线驱动与地址变更。
2. **StatePort 服务适配器**：把 DeviceClient 的状态/事件/命令投影为新面板需要的接口。继承内核的身份、租约、版本、控制代次、失败/未知回执，不绕过它们；Qt 主线程不直接进行阻塞 I/O。
3. **应用宿主装配**：QApplication、设备服务生命周期、mecha/MCP、专用窗口由上层主 GUI 负责。DevicePanel 已可放入其标签页，不需要再改成 QMainWindow。
4. **实验系统**：时序编译执行、实验配置快照与结果归档、真实硬件验证仍未完成。

这次任务是包装与收口，没有声称完成以上系统接线。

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

本轮结果：设备页 10 项、嵌入生命周期 2 项、内核核心 21 项、服务/诊断 GUI/进程 7 项，共 40 项通过；独立宿主构建与编译检查通过。服务相关 7 项初次被执行沙箱的 WinError 10013 限制阻断，在允许 localhost 通信的执行环境中补验通过。导入检查确认设备内核不加载 Qt，新页面不加载模拟后端或旧 bridge。

测试使用临时注册文件和临时数据库，不能用正在运行的实验服务数据。没有进行真实硬件测试。
