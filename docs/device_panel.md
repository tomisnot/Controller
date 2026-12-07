# 可嵌入设备管理页

2026-11-12 收口。固定 250px 卡片、不折叠、单一能力分类、拖动和改名保存、状态灯连接操作。以这份实现继续开发，不再从演示版重写。

## 宿主接入

```python
from ctrl.device_panel import DevicePanel

# QApplication、主窗、服务和这两个端口对象由宿主管理。
page = DevicePanel(registry_port, state_port, parent=tab_widget)
tab_widget.addTab(page, "设备")
page.openDeviceRequested.connect(open_device_editor)  # 接收稳定设备 ID
page.messageRaised.connect(main_window.statusBar().showMessage)

# 永久移除标签页前；仅切换/临时隐藏页签时不要 shutdown。
page.shutdown()
tab_widget.removeTab(tab_widget.indexOf(page))
page.deleteLater()
```

`DevicePanel` 是普通 QWidget，内含侧栏、卡片网格和按需详情区。不创建 QApplication，不启动事件循环或设备服务，不修改 QApplication 样式，不接管宿主菜单、状态栏或 dock，不打开专用编辑窗口。可以嵌入 QTabWidget、布局、QStackedWidget 或宿主自己的 dock。

信号：

- `openDeviceRequested(device_id)`：宿主决定切换专用页、打开窗口还是启动独立程序。组件不默认执行这些操作。
- `messageRaised(text)`：注册、连接操作提示，可接宿主状态栏。

`shutdown()` 幂等，断开注册表与状态订阅，清理自定义 body。关闭面板也调用它；它不关闭后端、不丢弃草稿、不停止输出。删除后新建一个面板即可继续使用同一后端。已经 shutdown 的实例不再复用。

## 端口与状态

准确的接口在 [contracts.py](../ctrl/device_panel/contracts.py)：

- `RegistryPort`：`data/path/changed`，查询设备、保存名称类别顺序、完整提交、主动载入文件。
- `StatePort`：连接状态、参数快照、草稿、在途操作与回执的呈现模型，提供 stage/submit/connection_action 和 changed 信号。

所有视图快照与信号应在 Qt 主线程更新；端口命令必须及时返回。网络/驱动 I/O 在宿主适配层异步运行，完成后投递结果。注册表变化应先完成状态对象的设备增删协调，再通知视图重建。不要直接把同步 HTTP 客户端当 StatePort 使用。

正式宿主使用 `service_ports.ServicePorts` 把 DeviceClient 的版本化快照和事件增量投影为两个端口。注册修改、参数提交和连接走设备服务，参数草稿留在 GUI，逐项读回证据决定确认色。界面重建时重新获取服务投影。

本页作为设备配置控制台的一页嵌入（`Controller.py`），不再单独启动。连接服务后可在注册信息里改址，在候选窗口主动枚举、核对冲突和确认候选。台账、通道与接入流程见[设备服务说明](device_manager.md)。

## 自定义设备内容

```python
def body_factory(device, state, parent):
    if device["id"] == "camera_main":
        return CameraSummary(state=state, device_id=device["id"], parent=parent)
    return None  # 使用现有默认内容

page = DevicePanel(registry_port, state_port, body_factory=body_factory)
```

返回 QWidget 或 None。自定义 QWidget 可以实现幂等 `shutdown()` 来解除自己的信号/任务；注册更新导致卡片重建和面板关闭时都会调用。组件保留固定宽度、名称、状态灯、驱动路径和上一条指令；内容区由宿主提供。

默认 AWG/VSG 与独立程序入口、连接灯由本包 `widgets.py` 提供。`DeviceEntry.openRequested(device_id)` 请求宿主打开页面或程序。`ConnectionIndicator` 显示服务连接投影并发送操作请求，执行时由内核核对权限和状态。正式注册表允许声明呈现器，现有视图支持 simple、wave、iq、camera、slm、external 和 timing。工厂可按稳定 ID 提供卡片内容。

## 文件归属

| 文件 | 用途 |
|---|---|
| `panel.py` | 正式可嵌入的 UI 组件与内部卡片控件 |
| `contracts.py` | 宿主适配接口，纯 Python 类型约定 |
| `service_ports.py` | 正式设备服务的注册和状态端口 |
| `registration_ui.py` | 改址、注册文件预览和候选处理对话框 |
| `registry.py` | 演示文件的 Qt 通知、校验、主动载入和原子写入 |
| `demo_backend.py` | 演示用的注册数据与模拟状态（夹具） |
| `registration_editor.py` | 注册信息编辑器：按 key/值类型生成控件 |
| `test_panel.py`、`test_embedding.py` | 交互、文件保存、连接状态及嵌入生命周期检查 |

`RegistryDocument(path)` 的输入为独立演示文件，传入 `initial=...` 可创建演示数据。主应用通过 `ServicePorts` 使用[设备内核的正式注册协议](device_manager.md#注册表与主前端)。

## 检查

```powershell
D:/python310/python.exe check/run.py device_panel
```

纯演示宿主也可以这样接入（必须由调用方先创建 QApplication）：

```python
from ctrl.device_panel import DevicePanel
from examples.device_demo import create_demo_backend

registry, state = create_demo_backend(registry_path)
page = DevicePanel(registry, state)
# 宿主退出：page.shutdown()，随后 state.shutdown()
```

历史数据目录 `data/device_panel_demo/registry.json` 保留，避免覆盖用户已经调整的名称和分类。包名已迁移为 `ctrl.device_panel`，旧 `ctrl.device_panel_demo` 不再保留副本。

全项目的接续入口见 [设备管理交接说明](../archive/2026-12-07/docs/planning/device_management_handoff.md)。