# GUI 深度探讨议程（待与用户逐题过）

> 状态：草稿 v0.1（队长准备，四线 t60-t63 进行中，未动 gui/）
> 目的：把"之后 GUI 方面我还要跟你大量探讨"落成可逐题决策的清单。
> 原则（沿袭项目铁律）：简洁优先、sim 先行、黑盒纪律（GUI 只走 bridge API）、
> 决策标准 = 每个主题给 A/B/C 选项，选最简且不动旧驱动。

---

## 0. 当前 GUI 状态速览（事实基线，探讨前先对齐）

| 项 | 现状 |
|---|---|
| 主窗口 | `main/ControlExp_v20.py`，9 个 tab：DAO Control / Delay Generator / Instruments / Loops / AWG / VSG / Schlag Box / Calibrations / **Devices（仅 sim 模式加载）** |
| sim 模式 | `_SIM_MODE` 默认 "1"；窗口类经 Null Object（`_NullWindow`）兜底，250 处 `self.xxxWindow` 引用零改动 |
| 窗口体系 | `gui/registry.py` WINDOWS 字典 22+ 项：windows/（5 主窗）+ dao/（3 面板）+ common/（3）+ awg/（8）+ vsg/（3）+ C6 新增 DeviceWindow/DevicePanel |
| 基类 | `gui/base.py` BaseWindow（QWidget） |
| 配置 | `gui/config.py` Config 单例：ENV > config.json > 默认值；paths/serial/network/devices/sim 五段 |
| C6 设备 UI | DeviceWindow（表格 32 台：名称/型号/接口/地址/模式/连接/最近命令/错误；刷新 + 2s 自动刷新 + 双击开面板）→ DevicePanel（规格驱动参数表，走 bridge.set/get） |
| 已知瑕疵 | `registry.window_module()` 是死函数且分隔符 bug（WINDOWS 用 "."，它 rsplit(":")）——t57 已记录，待处置 |

---

## 1. sim 模式主窗口形态：真实窗口 vs Null Object？

- **现状**：sim 下 DAO/AWG/VSG 等 tab 是空壳（Null Object），只有 Devices tab 是真的。
- **探讨点**：
  - A. 保持现状（空壳 + Devices 真窗）——最简，模拟只服务"线程可跑可验证"。
  - B. 让 DAO/AWG/VSG 等真实窗口在 sim 下也能实例化，绑到 fake 设备——可以练习操作流程，但每窗口要过 sim 兼容关，工作量大。
  - C. 折中：先只真化"参数类"窗口（DAO/Instruments），波形类（AWG/VSG）留空。
- **我的倾向**：A 起步，B 按需。问用户：模拟器要不要承担"操作演练"角色？

## 2. Devices tab 深化

- **现状**：只读表格 + 自动刷新；双击 → DevicePanel（set/get 走 bridge）。
- **探讨点**：
  1. HW 模式要不要也启用 Devices tab？（现在仅 sim 加载；真机走 bridge 统一入口其实可以）——真机零改动承诺 vs 白嫖一个统一设备状态台。
  2. 表格交互：加"设备族"过滤（EOM / MW / RF / 电极 / 波形）？按连接状态着色（绿=OK/红=ERR）？
  3. "最近命令"列要不要升级成可展开的命令日志（每次 set/get 留痕，sim 下即测试记录）？
  4. 双击面板里 ramp/despacito 这类高级参数要不要暴露？（现在面板只走 set/get 单值）

## 3. DevicePanel 参数面板

- **现状**：`_PARAM_META` 表驱动通用表格（参数名/当前值/单位/设置/回读）；无 spec 参数时用 status() extra 兜底。
- **探讨点**：
  1. 通用表格 vs 按设备类型专用布局（频率/幅度/通道分区的精致面板）？——通用省代码，专用好看但每类一套。
  2. 单位：面板显示 MHz 还是 Hz？（bridge 语义是 Hz SI，`_migrate.py` 有换算）——建议面板显示友好单位、内部 SI。
  3. 批量/序列操作（如 FSK 5 步、EOM ramp）要不要在面板上做成按钮？

## 4. 实验运行可视化（最可能的高价值项）

- **现状**：线程在 sim 下可完整跑（Write→Start→迭代），但 GUI 侧没有运行过程视图；timeline CSV 是离线的（`tools/timeline_analyzer.py` 命令行）。
- **探讨点**：
  1. 运行中进度条/当前 step/当前指令 显示？（线程信号已接 scheduler/executor，加个监听即可）
  2. **timeline 实时图**：sim 跑完自动出 DO/AO 时序图（matplotlib 嵌入 tab）？——这是模拟器最直观的价值。
  3. 运行控制（暂停/继续/停止）在 sim 下要不要开放按钮？

## 5. 配置 GUI

- **现状**：config.json 手改；Config 单例只读。t60（进行中）做完配置单源化后，core.py 硬编码地址收敛进 config.json。
- **探讨点**：
  1. 要不要一个"设置"tab（可视化编辑 paths/serial/network/devices/sim，保存写回 config.json）？
  2. 显示 env 覆盖指示（哪个字段被环境变量顶掉）？
  3. 还是保持"配置文件 + 文档"路线，不做 GUI 编辑器？（简洁优先的话倾向这个）

## 6. 日志 / 状态条 / 模式标识

- **现状**：无统一日志面板；命令留痕只在 DeviceWindow 的"最近命令"列。
- **探讨点**：
  1. 主窗口底部状态条：sim/HW 徽标 + 当前连接设备数 + 最近错误？
  2. 全局命令日志 dock（级别过滤：cmd/state/error）？——sim 下就是免费测试记录。
  3. 窗口标题加 "SIM" 前缀防误操作？（真机误操作代价高，值得谈）

## 7. 遗留窗口与 registry 处置

- **现状**：registry 里仍登记 VSG_KSWVSG02 / VSG_SMM100A（legacy）+ 8 个 AWG 窗口（sim 均不实例化）；`window_module()` 死函数带分隔符 bug。
- **探讨点**：
  1. legacy VSG 两个条目删不删？（t56/t58 已删过一批旧版，原则"删到只剩一个版本"）
  2. `window_module()` 修复还是删除？（没人调用 → 删）
  3. WINDOWS 里 AWG 8 个窗口名要不要精简（项目实际只用一个？）

## 8. 外观细节

- **探讨点**：深色主题（暗室友好）？全局字体/DPI？对话框统一（DialogExpName 风格）？——低优先级，最后谈。

---

## 建议讨论顺序

1. 先定**第 1 题**（sim 下窗口真化程度）——它决定后续所有题的工作量盘子。
2. 再定**第 4 题**（运行可视化，价值最高）。
3. 然后 2/3（Devices 交互深度）、6（日志/标识）、5（配置 GUI）、7（清理）、8（外观）。

> 讨论产出格式：每题落一个决定（A/B/C + 一句话理由），攒齐后作为下一阶段 GUI 施工任务清单（沿用 dependencies 地图 + 门禁验收）。
