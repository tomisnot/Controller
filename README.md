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

启动时会自动启动或重连正式设备服务，并把 `data/app/registry.json` 中认可的 44 台设备导入正式服务。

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
| `data/` | 运行数据与预设数据。`data/device_manager` 是设备服务状态；`data/app` 是控制台布局、基础快照和本地波形采用记录 |
| `examples/` | 示例与演示夹具，不参与正式启动链 |
| `tools/` | 辅助生成工具，例如 `tools/make_base.py` |
| `check/` | 测试与验证 |
| `docs/` | 当前文档 |
| `archive/`、`backups/` | 历史归档与备份，正式启动完全不加载 |

## 关于 store

`store` 不是启动目录，而是源码里的持久化模块：

- `ctrl/app/workspace_data.py`：控制台工作目录、基础快照和布局数据访问；
- `ctrl/device_manager/store.py`：设备定义、状态、证据和命令回执的 SQLite 存储；
- `ctrl/run_snapshot/store.py`：快照、运行记录、事件和产物的 SQLite 存储。

它们都是普通源码，由 `Controller.py` 和 `ControllerService.py` 在启动时组装使用。

## 验证

```powershell
D:\python310\python.exe check/run.py
```
