# 独立设备管理内核

设备注册、连接、占用、操作回执和参数证据由设备服务维护。GUI 通过 `ServicePorts` 投影服务数据。当前装配使用虚拟驱动，既可从 GUI 启动，也可作为本机后台服务运行。

## 启动和退出

```powershell
D:/python310/python.exe ControllerService.py --service-only
D:/python310/python.exe ControllerService.py --stop-service
```

配置文件为 `data/registry.json`。服务运行数据位于 `data/runtime/service/`，包括 `endpoint.json`、`service.log` 和 SQLite 数据库。关闭 GUI 后服务继续运行。停止服务时，内核会尝试停止已连接设备的输出，并保留收尾回执。

可用 `--registry` 与 `--data` 提供隔离的配置和数据目录。测试用例使用自己的目录。

## 注册表发布

`data/registry.json` 的设备条目使用 `DeviceSpec` 字段。端点、驱动、参数、通道与扩展入口在文件中声明。SQLite 记录已生效的修订和设备状态，服务可以从中恢复连接证据和处理未完成的请求。

- 设备管理页把改动发给 `registry_apply`，服务核对基准修订并提交，再写入同一份 JSON。
- 手改文件后，通过 `registry_preview` 校验差异。用返回的 `file_digest` 调用 `registry_apply_file`，或通过管理页的「载入文件修改」完成这两步。
- 服务运行期间，文件改动等显式提交才生效。发现文件有未提交改动时，管理页保存会提示先处理文件修改。
- 停机期间可直接编辑当前修订的文件。服务启动时读取、校验并生效。已在数据库提交但尚未写回文件的版本，会在重启时尝试完成写回。
- 设备名称和类别可在线编辑。驱动、端点等能力变更会检查连接、租约和物理资源的占用情况。

设备块由注册的 `frontend` 模块决定：声明了就载入该模块的 `build_block()`；未声明时按 `kind` 取默认（时序编辑器、参数块、占位块）。注册不再保存块入口、摘要参数或任务绑定。维护指令走设备操作接口，实验参数在设备配置页编辑并随实验提交。
