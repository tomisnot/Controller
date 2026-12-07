# 独立设备管理内核

设备卡、注册绑定、连接、占用和参数证据由本服务统一维护。卡片页通过 ServicePorts 接入，主前端可读取同一份设备快照。本包的表格窗口用于诊断。[设备管理交接说明](../../docs/device_management_handoff.md)

2026-11-12 首版。内核、存储、传输和虚拟驱动只使用 Python 3.10+ 标准库，不依赖 Qt、旧 Controller 主窗、旧 bridge 或 mecha。GUI 是独立客户端，波形窗口复用已有组件。

默认部署装配虚拟驱动、虚拟枚举器及本地 HTTP 服务。实验时序执行器、真实驱动与 mecha 工具装配还有各自的接入工作。

## 启动

作为后台服务启动（无界面）；默认数据在 `Controller/data/device_manager/`，已加入 Git 忽略。

```powershell
D:/python310/python.exe -m ctrl.device_manager --demo
D:/python310/python.exe ctrl/device_manager/launch.py --service-only
# 请求服务停止输出、收尾并退出
D:/python310/python.exe Controller/ctrl/device_manager/launch.py --stop-service
```

GUI 需要 PyQt5；波形窗口另外需要 NumPy、pyqtgraph。内核及 HTTP 服务没有这些依赖。

独立控制台服务入口：

```powershell
python -m ctrl.device_manager --demo --data ./data/device_manager
```

首次空库会登记四个虚拟设备：双通道直流源、微波源、AWG、采集卡。后续启动不会覆盖定义、自动连接或恢复输出。删除全部设备后，带 `--demo` 再启动会重新填充示例；不需要此行为时不用该参数。

关闭 GUI 窗口时服务继续运行。需要退出服务时用窗口右上角“关闭服务”或上面的命令；这会尝试停止输出并保存收尾状态。服务日志为数据目录的 `service.log`。不要通过删除运行中的数据库重置服务。

## 注册表与主前端

从 Controller 仓库根目录运行下面的命令，可以用单独的数据目录检查 24 路 DO、8 路 AO 和一个没有命令通道的观察设备。
