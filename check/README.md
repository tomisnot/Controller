# check · 集中验收

所有组件的验证代码都放在这里，不再散落在各自的包里。模块目录里只有实现。

```powershell
cd D:\code-nosync\实验室控制代码\Controller
D:\python310\python.exe -m unittest discover -s check -p "test_*.py" -t . -v
```

也可以单独跑某一块：

```powershell
D:\python310\python.exe -m unittest check.test_ttl_pattern_model check.test_ttl_pattern_views -v
D:\python310\python.exe -m unittest check.test_device_panel check.test_device_panel_embedding -v
D:\python310\python.exe -m unittest check.test_device_manager_kernel check.test_device_manager_service -v
D:\python310\python.exe -m unittest check.test_waveform_model check.test_waveform_engine -v
D:\python310\python.exe -m unittest check.test_legacy_timing -v
D:\python310\python.exe -m unittest check.test_isolation -v
```

`python check/run.py` 会依次跑完全部用例并打印一张分组汇总表。

## 分块

| 文件 | 覆盖 |
| --- | --- |
| `test_ttl_pattern_model.py` | 电平图案模型：数字/模拟通道、跳变与引用、窗口与标记、结构编辑、校验、文档往返 |
| `test_ttl_pattern_views.py` | 两个视图（含模拟台阶）、右侧边栏、导入导出、模式切换 |
| `test_legacy_timing.py` | 旧版两页原样搬运后的行为（含与备份文件的逐字节比对） |
| `test_device_panel*.py` | 可嵌入设备页：面板交互、嵌入生命周期、状态灯与卡片 |
| `test_waveform_*.py` | 波形编辑器：模型、引擎、任务、工作台、交互 |
| `test_device_manager_*.py` | 设备内核：服务、GUI、内核协议、独立进程生命周期 |
| `test_device_registry.py` | 结构化端点、绑定证据、事务、候选和时序通道契约 |
| `test_device_panel_service.py` | 正式设备页和主画布的离屏集成、逐参数反馈、服务失联与恢复 |
| `test_run_snapshot.py` | 运行快照判等、资产固定、静态校验、500 点派生、运行记录及 RPC |
| `test_isolation.py` | 只把新组件 + `check/` 复制到临时目录后重跑，确认不反向依赖旧 GUI/bridge |

## 约定

- 检查只依赖 `ctrl/` 与 `examples/`，不依赖 `参考备份/`（`test_legacy_timing` 里的逐字节比对在备份缺失时自动跳过）。
- 需要 Qt 的用例自己设 `QT_QPA_PLATFORM=offscreen`，可以无显示环境运行。
- `test_isolation` 需要一个可写的数据目录（默认 `data/device_panel_demo/`），它自己会建临时子目录。
