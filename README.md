# Controller · 实验室控制台

正式启动入口在项目最外层，不需要进入 `ctrl` 找启动脚本。

## 启动

双击：

```text
启动.bat
```

或运行：

```powershell
D:\python310\python.exe Controller.py
```

启动时自动启动或重连设备服务，并同步 [设备注册表](data/registry.json) 的文件变更；若设备正被占用而无法安全同步，会明确报错。当前登记 60 台虚拟设备。首次启动没有实验草稿时，从 [启动基准快照](data/initial_snapshot.json) 填入设备参数；快照同时导入运行库。运行中手改注册表文件后，也可在设备管理页使用「载入文件修改」校验并提交。

停止设备服务：

```powershell
D:\python310\python.exe ControllerService.py --stop-service
```

## 目录职责

| 目录/文件 | 职责 |
|---|---|
| `Controller.py` | 正式 GUI 入口：起服务、装设备、开主窗口 |
| `ControllerService.py` | 正式设备服务入口与生命周期管理 |
| `ctrl/` | **纯源码包**。只放可组装、可测试的 Python 模块，不放 README、启动器、演示脚本或生成工具 |
| `data/` | 设备注册表和任务源文件。`data/runtime` 保存设备服务数据、实验草稿及 GUI 布局 |
| `examples/` | 示例与演示夹具，不参与正式启动链 |
| `check/` | 测试与验证 |
| `docs/` | 当前文档 |
| `archive/`、`backups/` | 历史归档与备份，正式启动完全不加载 |

## 关于 store

`store` 不是启动目录，而是源码里的持久化模块：

- `ctrl/device_manager/store.py`：设备定义、状态、证据和命令回执的 SQLite 存储；
- `ctrl/run_snapshot/store.py`：快照、运行记录、事件和产物的 SQLite 存储。

两个持久化模块由 `ControllerService.py` 组装。设备块布局和草稿由控制台单独保存。

## 验证

```powershell
D:\python310\python.exe check/run.py
```
