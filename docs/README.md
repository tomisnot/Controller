# docs/ 文档索引（按主题归档）

> 生成于 t5：把平铺在 `docs/` 根的 70+ 篇 md 按主题归入子目录，**`_archive/` 与 `detector_survey/` 保持原位未动**。
> 归类规则：按文件名前缀/语义判断，docstring 中 "docs/xxx.md" 的纯文本引用未改（纯移动）。

## 目录地图

| 子目录 | 主题 | 篇数 | 典型入口 |
|--------|------|------|----------|
| `gui/` | GUI 设计/评审/提案/AWG/VSG 页 | 22 | `gui_design_principles.md`（先看原则） |
| `device/` | 设备层/桥/适配器/独立设备/onboarding/配置单源化 | 9 | `device_layer_design.md`（架构） |
| `timing/` | 时序触发链/参数时序清单/各子系统时序评审 | 8 | `timing_summary_final.md`（最终结论） |
| `detector/` | 探测器通信协议/反馈/ROI/强度相机 | 8 | `detector_summary.md`（一页总览） |
| `camera/` | 相机 app/SDK/总览/外部库盘点 | 4 | `camera_overview.md` |
| `study/` | 实验运行时/双机/老仪器/SLM 实验 | 5 | `study_experiment_runtime.md` |
| `legacy/` | 旧版仪器页（AWG/VSG/DAO/schlag/loops） | 4 | `legacy_page_awg_vsg.md` |
| `sim/` | 模拟器速通/模拟器 README/sim 诊断 | 3 | `sim_README.md` |
| `param/` | 参数规格/参数快照持久化 | 2 | `param_spec_sheet.md` |
| `engine/` | 验证引擎/重构/调试范式/验证设计 | 5 | `verifier_README.md` |
| `_archive/` | 审计/评审/重构日志/早期文档（**未动**） | 19 | — |
| `detector_survey/` | 探测器子系统调查（**未动**） | 4 | `E1_camera_subsystem.md` |

## docs/ 根留根文档（高频打开/全局规范，不进子目录）

| 文件 | 用途 |
|------|------|
| `README.md` | 本索引 |
| `device_management_principles.md` | 设备管理六大原则（用户原创，高频） |
| `device_management_implementation.md` | 原则落地映射 |
| `device_onboarding.md` | 新设备接入指南（docstring 大量引用） |
| `team_workflow_rules.md` | 团队工作流与交付规范 |
| `task_dependency_map.md` | 任务依赖图 |
| `pending_fixes.md` | 待修清单（含已知 bug / 重构项） |

## 主题归类理由（存疑项）

| 文件 | 归入 | 理由 |
|------|------|------|
| `bridge_param_names.md`、`bridge_facade_plan.md` | `device/` | 桥与外观模式属于设备层（虽被 docstring 频繁引用，但纯文本注释无功能影响） |
| `device_layer_design.md` | `device/` | 同 device 前缀规则（docstring 引用，纯文本） |
| `param_spec_sheet.md` | `param/` | 参数规格表主文档 |
| `param_persistence_design.md` | `param/` | 设备参数快照保存/加载协议——属 param 主题 |
| `param_timing_inventory.md` | `timing/` | "参数 × 时序"清单，触发链/时序审查主入口 |
| `gui_legacy_inventory.md` | `gui/` | 旧 GUI 盘点（属于 GUI 设计），不放 legacy/（legacy/ 限仪器页） |
| `ui_restore_control_inventory.md` | `gui/` | UI 还原对照清单（不以前缀 `gui_` 开头但语义属 GUI 设计） |
| `t68_acceptance.md` | `device/` | AWG/VSG 复杂族适配器参数迁移验收——属设备适配器层 |
| `bug_winerror10053.md` | `sim/` | sim GUI 提交 WinError 10053 根因诊断，主修 sim wiring |
| `debugging_paradigm.md` | `engine/` | 验证门禁范式（G0/G1/G1b/G2/G3），与 `verifier_README` / `verification_design` 配套 |
| `config_single_source.md` | `device/` | 配置三源漂移审计 → 设备配置单源化 |
| `independent_devices.md` | `device/` | independent 型设备入口（设备管理原则六落地） |

## docstring 引用说明

本次只移动文档文件，**未修改任何 `.md` 内容**，**未修改代码 docstring**。
代码 docstring 中形如 "docs/device_layer_design.md" 的纯文本引用仍指向原文件名字，新路径为 `docs/device/device_layer_design.md`。
本任务纪律明确："docstring 中 'docs/xxx.md' 引用是纯文本注释，无需修改（本任务只归档文档，不修 docstring）"，
按规范保持不变。后续若需统一改为相对路径，可在独立任务中处理。

## 移动方式

- 全部使用 `git mv`，保留文件历史可追溯
- 一个任务一个 commit（t5 提交）
- 未使用 `git clean -X / -fdx`，未删除任何被忽略文件