# 探索期材料

这里保存前端设计探索过程中的中间方案与样张，**不是当前设计**。当前需求与设计见上级目录的 `frontend_requirements.md` 与 `frontend_design.md`。

保留它们是为了理解设计取舍的来源，不作为实施依据。

| 文件 | 内容 | 被什么取代 |
| --- | --- | --- |
| `main_frontend_design.md` | 第一版设计：以时序表格为主战场的三栏布局 | 主战场改为设备参数配置 |
| `configuration_workbench_schemes.md` | 三套并列方案（时序树 / 子系统台面 / 自由画布）及真实存档的规模调查 | 合并为单一画布方案 |
| `behavior_tree_canvas.md` | 行为树画布的静态样张说明 | 已实现为 `ctrl/workspace/gui/` |
| `mockups/` | 上述三份文档的静态 HTML 样张与渲染图 | `../mockups/` 中的实际界面截图 |

`configuration_workbench_schemes.md` 里的实测数据（存档规模、参数占比、两次实验差异、时间尺度、参考关系密度）仍然是当前需求的依据，已整理进 `../frontend_requirements.md` 第 4 节。
