# 归档 2026-12-07

前端阶段性收束时移出的探索性代码与文档。当前版本不导入这里任何东西。

## ctrl/

- `daq/`：DAQ 专用前端，已被 `ctrl/timing_ui/` 取代；
- `workspace/`：v1 主工作区（画布 + 编排），过时草稿；
- `ttl_pattern/`：旧电平图案编辑器；模型部分已提取为 `ctrl/timing_ui/pattern_model.py`；
- `legacy_timing/`：旧时序页面搬运；
- `gui/`、`bridge/`：旧主界面与桥接层；
- `timing_ui_launch.py`：旧的独立启动器（指向 daq 模块）；
- `device_panel/demo.py`、`preview.py`、`preview.cmd`、`registration_view.py`：设备页的独立演示、截图入口与旧侧栏；
- `waveform_editor/demo.py`、`preview.py`、`preview.cmd`：波形编辑器的独立演示与预览入口；
- `device_manager/gui.py`、`launch.cmd`：内核的独立 GUI 与启动脚本（Qt 小工具已提取为 `ctrl/device_manager/qt_tasks.py`）。

## check/

上述模块的测试：`test_daq`、`test_workspace_*`、`test_ttl_pattern_*`、`test_legacy_timing`、`test_device_panel_service`、`test_device_manager_gui`。

## docs/

- `planning/`：nextgen 规划、旧分析、交接与审计材料；
- `gui/`：探索性前端设计（frontend_*、timing_types、波形融合等）。