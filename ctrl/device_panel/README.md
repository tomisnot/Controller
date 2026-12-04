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

准确的接口在 [contracts.py](contracts.py)：

- `RegistryPort`：`data/path/changed`，查询设备、保存名称类别顺序、完整提交、主动载入文件。
- `StatePort`：连接状态、参数快照、草稿、在途操作与回执的呈现模型，提供 stage/submit/connection_action 和 changed 信号。

所有视图快照与信号应在 Qt 主线程更新；端口命令必须及时返回。网络/驱动 I/O 在宿主适配层异步运行，完成后投递结果。注册表变化应先完成状态对象的设备增删协调，再通知视图重建。不要直接把同步 HTTP 客户端当 StatePort 使用。

此接口是 **GUI 的数据与命令接口**，不是第二套设备驱动协议。真正的执行、占用、控制代次、状态证据、持久日志归 `ctrl/device_manager/`。目前尚未提供 DeviceClient → StatePort 的正式适配器，不能声称新页已连接设备服务。

## 自定义设备内容

```python
def body_factory(device, state, parent):
    if device["id"] == "camera_main":
        return CameraSummary(state=state, device_id=device["id"], parent=parent)
    return None  # 使用现有默认内容

page = DevicePanel(registry_port, state_port, body_factory=body_factory)
```

返回 QWidget 或 None。自定义 QWidget 可以实现幂等 `shutdown()` 来解除自己的信号/任务；注册更新导致卡片重建和面板关闭时都会调用。组件保留固定宽度、名称、状态灯、驱动路径和上一条指令；内容区由宿主提供。

默认 AWG/VSG 与独立程序入口、连接灯由本包 `widgets.py` 提供，不依赖旧 GUI、bridge 或原始驱动。`DeviceEntry.openRequested(device_id)` 仅请求宿主打开页面/程序；`ConnectionIndicator` 只显示传入状态并发送连接操作意图，在菜单执行时复核状态和锁，后端仍负责最终权限与连接状态校验。注册文档目前接受 simple/wave/iq/camera/slm 五种展示声明；工厂可按稳定 ID 覆盖它们。更一般的能力声明/插件格式尚未定稿。

## 文件归属

| 文件 | 用途 |
|---|---|
| `panel.py` | 正式可嵌入的 UI 组件与内部卡片控件 |
| `contracts.py` | 宿主适配接口，纯 Python 类型约定 |
| `registry.py` | 可复用 RegistryDocument：Qt 通知、完整校验、显式载入、摘要冲突检查、QSaveFile 原子写入 |
| `demo_backend.py` | 示例注册数据与模拟状态，禁止作为真实驱动层复用 |
| `demo.py` | 独立演示宿主；独立窗口、模拟更新按钮、波形窗口均在这里 |
| `test_panel.py`、`test_embedding.py` | 交互、文件保存、连接状态及嵌入生命周期检查 |

`RegistryDocument(path)` 默认只加载已有文件，不自动创建示例设备；显式给 `initial=...` 才允许创建新文件。它目前的参数模式仍是数值型演示声明；不要误当成包含完整驱动配置的生产注册协议。正式注册协议与设备内核的同步仍待完成。摘要检查不提供多进程事务锁。

## 演示与检查

```powershell
D:/python310/python.exe Controller/ctrl/device_panel/preview.py
D:/python310/python.exe Controller/ctrl/device_panel/preview.py --smoke
D:/python310/python.exe -m unittest check.test_device_panel check.test_device_panel_embedding -v
```

`preview.py` 仅转发到 `demo.main()`；同目录的 `preview.cmd` 是便捷启动器。

纯演示宿主也可以这样接入（必须由调用方先创建 QApplication）：

```python
from ctrl.device_panel import DevicePanel
from ctrl.device_panel.demo_backend import create_demo_backend

registry, state = create_demo_backend(registry_path)
page = DevicePanel(registry, state)
# 宿主退出：page.shutdown()，随后 state.shutdown()
```

历史数据目录 `data/device_panel_demo/registry.json` 保留，避免覆盖用户已经调整的名称和分类。包名已迁移为 `ctrl.device_panel`，旧 `ctrl.device_panel_demo` 不再保留副本。

全项目的接续入口见 [设备管理交接说明](../../docs/device_management_handoff.md)。
