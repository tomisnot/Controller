# 旧版整体迁移：新版保留名单

核对日期：2026-11-13。主仓库：`D:/code-nosync/实验室控制代码/Controller`。

**这是给迁移执行者的明确保留清单。2026-11-13 已完成新版组件的旧 GUI/bridge 依赖拆除；本轮未执行旧目录搬迁或删除。** 配套 `new_code_keep_manifest_20261113.json` 展开逐文件名单并记录当前 SHA256；摘要用于交接核对，不是删除脚本。

## 1. 永久保留：本轮新代码与组件文档

以下目录完整保留源码、测试和 Markdown 文档，排除 `__pycache__`、`.pyc` 等生成缓存。

| 路径 | 当前文件数 | 用途 |
| --- | --- | --- |
| `ctrl/device_manager/` | 15 | 独立设备内核、模型、驱动协议、虚拟驱动、SQLite、HTTP 服务/客户端、诊断 GUI、测试和 README |
| `ctrl/device_panel/` | 11 | 已确认的设备管理页、自有 Qt 控件、接口、注册文档、演示后端/宿主、测试和 README |
| `ctrl/waveform_editor/` | 23 | 波形引擎、输出契约、四种编辑视图、专用任务协议/会话/关联、独立宿主、测试、README/TASKS |
| `examples/waveform_tasks/` | 2 | AOM 单音与修正高斯示例；示例必须与骨架分开保留 |

不要因为名称带 demo、sim、test 或 widget 就移走：这些是新代码的演示、虚拟验证、底层编辑器和回归检查。尤其 `waveform_editor/widget.py` 是新工作台使用的基础类，不是旧版待迁走的 GUI。

`ctrl/workspace/`、`tests/nextgen/`、`examples/nextgen/` 和 `launch_controller_next.py` 目前只是任务书中的规划，本次目录核对未发现，不应误报已有主干实现。

## 2. 永久保留：三个入口（2026-11-15 起收进各自组件目录）

```text
ctrl/device_manager/launch.py          ctrl/device_manager/launch.cmd
ctrl/waveform_editor/preview.py        ctrl/waveform_editor/preview.cmd
ctrl/device_panel/preview.py           ctrl/device_panel/preview.cmd
```

设备服务诊断窗口和设备页演示宿主职责不同，两个入口都保留。新入口不依赖旧 `path_setup.py`。此后新增入口（旧版时序搬运、TTL 图案模块）同样放在各自目录里。

## 3. 永久保留：新版设计与交接资料

```text
docs/device_management_handoff.md
docs/nextgen_architecture.md
docs/nextgen_functional_requirements.md
docs/nextgen_taskbook.md
docs/nextgen_coverage.json
docs/legacy_functional_map_20261112.md
docs/gui/device_panel_proposal.md
docs/gui/waveform_specialized_mode.md
docs/new_code_keep_manifest_20261113.md
docs/new_code_keep_manifest_20261113.json
```

`legacy_functional_map_20261112.md` 是我们新写的功能取证文档，应保留；它不是旧代码。正式施工以功能基线/任务书为准，架构和 GUI 提案作为上下文。

仓库上一级还有三份我们形成的设计资料，应保留在工作区，推荐迁移者复制到新仓库的 `docs/design_history/` 后核对，再决定是否移除原位置：

```text
D:/code-nosync/实验室控制代码/新一代实验控制系统-设计构想.md
D:/code-nosync/实验室控制代码/波形组件-需求调查与扩展方案.md
D:/code-nosync/实验室控制代码/波形组件-通用模型与GUI设计.md
```

本次没有复制这些文件。不要把仓库外的 `参考备份/` 或 mecha、Get Paper 项目纳入旧 Controller 的搬运范围。

## 4. 已解除旧依赖：不再有九文件保留例外

以下九个文件已不再被新版组件依赖，可随旧版完整归档；不用继续留在主仓库：

```text
ctrl/gui/__init__.py
ctrl/gui/widgets/__init__.py
ctrl/gui/widgets/launcher_ui.py
ctrl/gui/widgets/independent_ui.py
ctrl/gui/widgets/status_light.py
ctrl/gui/widgets/block_widget.py
ctrl/gui/widgets/context_button.py
ctrl/bridge/__init__.py
ctrl/bridge/ports.py
```

替代实现：

- `ctrl/device_panel/widgets.py`：沿用连接灯和入口按钮交互，简化为连接指示器与可选状态文字的统一入口；没有旧 spec/bridge 参数、删除菜单或空生命周期接口。
- `ctrl/waveform_editor/waveform.py`：明确 AWG/VSG 输出字段、采样率、单位、射频元数据与配置快照，校验样本和时间轴，隔离数据所有权。`WaveformResult.to_waveform()` 替代旧 bridge 转换；GUI 导出与诊断上传已采用新类型。
- `test_widgets.py`、`test_waveform.py` 与 `test_isolation.py`：覆盖状态变化时的菜单操作、输出数值/快照及无旧目录回归。

旧 `Waveform` 只有 name/time_axis/arrays/params 四个可变字段，不含生成算法，适合作为旧桥接层内部容器，但不适合作为新版长期公共契约。现有新版生成引擎与独立任务继续使用，不为去掉容器依赖而重写算法。旧物理任务/校准资产仍按功能任务书逐项导入，不等于本轮已迁完全部历史波形任务。

## 5. 保留但不当作源码：新运行数据

| 路径 | 决定 |
| --- | --- |
| `data/device_panel_demo/registry.json` | 保留用户已调整的名称、分类、顺序和任务关联；不能用示例初始化覆盖 |
| 注册文件旁的 `waveform_tasks/`（若已生成） | 随注册文件保留，包含内容摘要固定的任务源码；不能只复制注册 JSON |
| `data/device_manager/` | 保留为本地服务运行数据，不纳入普通源码提交；本次发现数据库、WAL/SHM、owner 文件、endpoint 和日志 |

数据库如果有运行中的写入，不能只复制 `devices.sqlite3`。在服务有序停止后复制完整数据目录，或使用 SQLite 一致性备份。endpoint 含本地访问凭据，搬迁后由服务重新生成，不能当成通用配置提交/分发。不得把 WAL 当可随意清掉的缓存。

这两处目录目前在 `.gitignore` 中，Git 列表不代表它们不存在。运行数据随新系统留下，和旧 `params/`、`ai_results/`、`data/_journal/` 区分。

## 6. 仓库基础文件：保留仓库本身，重整混合内容

- `.git/`：留在当前主仓库，不作为旧源码文件整体搬走、不重建或清空。需要旧仓库历史时单独做归档/克隆，不能破坏现有历史。
- `.gitignore`：保留，之后清理旧条目；保留 Python 缓存、本地服务数据/凭据、模拟输出等排除规则。
- `README.md`、`docs/README.md`：2026-11-13 已改写为新版入口，保留。指向当前需求 1.1、架构 2.0、任务书 1.1，以及三个已有组件；不再沿用旧启动说明。
- `.vscode/`：不是新版运行依赖，可随旧版归档；新仓库按需重建。
- Python 包目录骨架保留。当前 `ctrl/` 没有根 `__init__.py`，使用 namespace package，不必为迁移引入旧包入口。

新组件外部依赖：Python 3.10+、PyQt5、NumPy、pyqtgraph。设备内核自身以标准库为主。mecha 是后续独立依赖，目前不用把它源码复制进 Controller。旧 `vendor/` 不是这三块新组件的必需项。

## 7. 随旧版本迁出主仓库的内容

在完整备份已包含工作树、未跟踪文件和本地数据的前提下，下面归旧版归档，不因“未跟踪”或“最近修改”而误认为本轮新主干：

```text
ControlExp_v20.py
path_setup.py
config.json
ctrl/ai/
ctrl/experiment/
ctrl/devices/
ctrl/legacy/
ctrl/main/
ctrl/sim/
ctrl/verifier/
ctrl/tools/                  # 包括我们新写但仅服务旧版预览的 preview_legacy_devices.py
ctrl/waveforms/
ctrl/sim_output/
ctrl/gui/                    # 已无保留例外
ctrl/bridge/                 # 已无保留例外
vendor/
lib/
params/
waveforms/
sim_output/
ai_results/
ai_screenshots/
skills/                     # 旧 Controller AI 接入说明，不是新内核运行依赖
data/_journal/
.mcp-port
.agent-teams/
```

`docs/` 中除第 3 节和已改写的 `docs/README.md` 索引外，旧设计、旧 AI 接入记录、旧 PROJECT_STATE、旧测试报告随旧版归档。`.git` 历史中仍可追溯，但主仓库文档入口不继续指向旧施工方案。

`data/` 其他内容也先随旧版完整保留到归档，不能整目录删除；其中物理任务与校准资产未来按任务书导入。原始硬件驱动保存在旧归档/原始驱动基线，今后由新适配层选择性接入，不把整个旧 drivers/bridge 系统作为主干依赖。

若迁移时发现本名单之外的新文件：先记录并核对来源，不据此直接删除。此名单针对 2026-11-13 当前工作树；后续新增文件不自动归旧版。

## 8. 给迁移执行者的验收条件

1. 本清单永久保留文件完整；JSON 逐文件清单可核对 SHA256。运行数据以一致性备份方式处理。
2. 九个临时依赖已解除，替代路径见第 4 节；旧 gui/bridge 可以整体归档。
3. 三个 `.py` 入口可导入/离屏构建；虚拟设备服务可启动、查询、正常停止。
4. 新组件测试可在没有旧主窗、vendor、旧 AI 服务和旧 path_setup 的情况下执行：

```powershell
python check/run.py
python check/run.py waveform_editor device_panel
python check/run.py device_manager
python check/run.py isolation
```

测试使用临时数据库/注册文件，不占用用户服务数据；服务测试需要 localhost 通信。验证代码集中在 `check/`；隔离检查只把新组件、`check/` 与任务示例复制到临时目录后重跑，不复制旧 GUI/bridge。服务通信、真实硬件和正式主干接线应分别验收。

5. 根说明及文档索引已重写，旧入口不再作为主仓库启动方式。无需视觉检查，界面布局由用户另行检查。
