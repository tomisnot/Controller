# Controller 接入 AI 操控 — 实地评估与施工方案

> 状态：**方案，未施工**（2026-09-11 实地调研完成）。
> 目标项目：`实验室控制代码/Controller`（活跃代码 ~131 py；入口 `ControlExp_v20.py` 3397 行；~33 台 spec 设备）。
> 参照系：Energy Level 已完成同款接入（`EL/src/ai/`，MCP 17 工具 + CodeAct）；
> SLM 已完成参数框架迁移 + ExCtrl 外部控制网关（`SLM/src/service/exctrl.py`）。

---

## 0. 实地结论先行（两处与进门假设相反）

1. **`ctrl/gui/param_registry.py` 不是独立库的"较晚版本"，是早期旁支**：
   文件头自述"从 SLM registry.py 移植 + 新增红灯（t56）"。它缺库 v1.1.1 的
   几乎全部增量：无元数据在册（ParamSpec 壳无人用）、无 `schema/search/
   describe` 查询面、无 `source` 归因/`on_op`、无 `_coerce` 校验、无来源灯、
   无防抖调度。**"Controller 已准备过这事"的准备停在半步**：`registry.set()`
   全仓 0 调用（当年就是为外部程序留的口子，从未被走通）。
2. **Controller 真正的宝藏不在注册表，在 bridge 层和 sim**：
   `DeviceBridge`（统一门面 + `command_log` 归因 + `set_locked` 锁）+
   `_PARAMS` 说明书单表（33 台设备的参数权威清单）+ 全链路仿真
   （`sim_bootstrap.enable_all` + SCPI 引擎 + socket wiring 重定向）。
   AI 接入的正确姿势是**顺着"说明书驱动 + 桥接层 + 门禁"的既有架构**，
   工具层不认识具体设备——这与作者 `docs/device_management_principles.md`
   八条原则完全同构。

**推论：参数管理迁移（换库引擎）是小手术（调用点远比 SLM 少：5 处
bind_widget vs SLM 46 处）；AI 接入面（状态聚合/实验通道/安全红线）才是主战场。**

---

## 1. 实地事实清单（方案依据，均已核到行号）

### 1.1 参数注册表现状
- 实例化：**每设备 UI 一个**（非全局单例），3 个创建点：
  `gui/base_device_ui.py:474`（模板页）、`gui/widgets/vsg_page_ui.py:149`、
  `gui/widgets/awg_dock_card.py:222`；全名 `{device}.{param}`。
  DevicePage 启动即 `_fill()` 为全部 spec 设备建 body（`device_page.py:211-223`）
  → **运行期注册表全集可从 `DevicePage.bodies()` 枚举**，聚合索引可行。
- 语义红线（t60/t61）：`write_fn = bridge.set`（纯下发硬件，不写控件）；
  `display_fn` 纯写控件；**load/初始填充绝不触发 bridge.set**；无自动回读。
  → 迁移到库时 display/write 分离必须显式保留（见 §3 C0：库 `bind_widget`
  现在写死 `display_fn = write_fn`，**须先给库加 display_fn 形参**）。
- 三处手写 seed 基准（`base_device_ui.py:276`、`awg_dock_card.py:229`、
  `vsg_page_ui.py:501`）= 库 `seed_baseline()` 的重复实现，迁移时收编。
- 存档：`gui/param_persistence.py`，JSON `schema_version=2`
  （`{devices:{BlueEOM:{frequency:1e8}}}`），目录 `params/device_snapshots/`
  **尚未创建**（功能未真实使用过）——迁移窗口干净，无历史档兼容包袱。

### 1.2 线程与事件循环
- 进程内只有 Qt 主循环 + QThread/daemon threading，**零 asyncio**
  → EL 的"专用线程 uvicorn + queued-signal 主线程派发器"模式可整体照搬。
- 实验跑 `QThread`（`experiment/ThreadRunExperiment16_Le_withelectrode.py:506`），
  已拆出纯 Python 的 `scheduler.py`（SuperLoop）+ `executor.py`（NI burst）。
- 取消 = 协作式：`performMeasurement=False`（与 Stop 按钮等价）。
- 设备 I/O 全同步阻塞（真机 bridge.set 超时 2-5s）→ 派发器超时按 10s 级；
  读类工具尽量不经主线程（bridge.status/command_log 有锁，MCP 线程可调）。

### 1.3 仿真与验证装置（AI 的开发床，现成）
- `SIM_MODE=1` 默认开：PyDAQmx fake + visa/serial stub + socket wiring 重定向
  到本机 `ScpiTCPServer`（引擎逐字记录命令、可查 state）——**全链路真跑**，
  仅两处例外：
  - **R1 拦路虎：sim 下 `runExperiment()` 是 100ms QTimer 假完成**
    （`ControlExp_v20.py:3005-3010`），scheduler/executor 只在 `ctrl/verifier/`
    无头驱动里真跑。AI 的 run_experiment 要有意义，必须先补 sim 真执行。
  - R8：硬件模式 `ThreadRunExperiment` 的 import 被注释（L97），真机 Start
    现会 NameError（一行修复，[HW-ONLY] 验证）。
- 门禁：`python ctrl/tools/gates.py`（G0 语法→G1 引擎→G1b 设备冒烟→G2 时序→
  G3 GUI），参数管理已有 3 个自测脚本可跑——**每阶段施工的回归底线**。

### 1.4 安全红线（docs 已定案，AI 层必须服从）
- **R6**：`bridge.set_locked(True)` 为"实验运行中禁改设备"而设计，**全仓无人
  接线** → AI 写工具必须自觉检查 `performMeasurement` 并主动上锁。
- **R9**：Loops 页 "at will better" 有 `exec(用户代码)` 通道（legacy 窗口，
  当前未装配但序列加载会恢复代码字符串）→ CodeAct 命名空间必须排除任何
  触达 paramSL/exec 的路径。
- 双机协议（Detektor TCP / InfoExchange 文件）**只读不写**
  （`docs/detector`：双机协同逻辑不动）。
- `__getattr__` Null Object（L795-810）使 sim 下属性探测不可信 → 状态门面
  只认 `bridge.status()`/`wiring.get_state()`，不 hasattr(ExpControl)。

---

## 2. 目标架构（AI 接入图）

```
harness(MCP) ── streamable HTTP :8766 ── ctrl/ai/server.py      [新建，照搬 EL]
                                          │ run_on_main 派发
              ┌───────────────────────────┼─────────────────────────┐
              ▼                           ▼                         ▼
      ctrl/ai/state.py 门面       ctrl/ai/registry_index.py   ctrl/ai/journal.py
      （聚合只读事实源）           （device→registry 实例索引，  （EL 移植：op→快照→undo）
       bridge.status()              AI 写走 reg.set(source=      reg.on_op 订阅
       load_specs()+_PARAMS         'ai')→灯+bridge 同路
       wiring.get_state()（sim）    ── 与 GUI 提交完全同路 ──
       ExpControl 运行态（派发读）   ▼
       InfoExchange 文件（只读）   ctrl/ai/codeact.py（run_python，红线：禁触 paramSL/exec）
```

**关键设计决策 D1：AI 写参数走注册表聚合（route B），不走 bridge 直写**。
理由：reg.set 与 GUI 提交同一条 write_fn（人机等效），自动获得校验/灯/
op 归因；bridge 直写会绕过黄绿红与紫边可视化，退化成"AI 干的事人看不见"。
registry_index 只是 `{device_name: registry}` 字典（DevicePage.bodies() 启动
时建一次），成本极低。无 UI body 的设备（independent/launcher）回退 bridge 直写
+ 状态栏日志。

**D2：undo 用 EL journal 移植**（快照回滚），不用 bridge 日志回放
（回放对 NI 卡/序列态不可逆，是伪 undo）。journal 是纯 Python（EL
`src/ai/journal.py`），落盘 `data/_journal/`。

---

## 3. 分阶段施工（每阶段独立可验收，gates 兜底）

| 阶段 | 内容 | 改动面 | 验收闸 |
|---|---|---|---|
| **C0 库侧前置** | 库 `bind_widget` 加 `display_fn=None` 形参（None=现行为 write_fn；给了则 display 通道独立）——Controller 红线的框架化落点，顺带惠及 SLM/EL | param_manager/core.py ~6 行 | 库自测 + EL/SLM 金标准回归 |
| **C1 换引擎** | `ctrl/gui/param_registry.py` 改薄适配层（继承库 ParamRegistry，保留 `bind()` 公开面 + `mark_updated` + YELLOW/GREEN/RED 常量 + 每设备实例纪律）；三处手写 seed 收编；先建 Controller 版金标准基线（同 SLM golden_registry 套路，假控件+真 registry 钉契约） | param_registry.py + 3 宿主小改 | 金标准全绿 + gates G0-G3 全绿（重点 G3 GUI 门） |
| **C2 只读通道** | 新建 `ctrl/ai/`：dispatch.py（EL 移植）+ server.py（MCP，端口 **8766** 避让 EL 8765）+ state.py 门面（§2 的 7 个事实源聚合，含 schema：`load_specs()+_PARAMS` 说明书 → AI 可发现全部 33 台设备参数）；工具先只放 `summary/get_state/list_params/get_activity/screenshot` | 纯新增 | 离屏起主窗（SIM_MODE=1），探针脚本逐工具断言 |
| **C3 写通道** | registry_index + `set_param/add_waveform` 等写工具（source='ai' 紫实线灯 + journal 快照 + undo + 状态栏流水）；**R6 接线**：写前检查 performMeasurement，run 期间自动 set_locked | 纯新增 + 主干 3 行接线 | 仿 EL ai_chain_selftest：改参数→bridge 命令日志+sim 引擎 state+GUI 灯 三方一致 |
| **C4 实验通道** | `run_experiment/stop_experiment/job_status/job_result`：派发 `writeSequence()+runExperiment()`，轮询 compteur/performMeasurement，结果读 InfoExchange（只读容错）。**前置 E2：sim 真执行**——把 verifier/driver 的 fake-DAQ 驱动接到 sim 的 runExperiment（补作者 docs §7.3 记的缺口，让 scheduler/executor 在 sim 下真跑）；R8 一行修复（[HW-ONLY] 后验） | ControlExp_v20.py sim 分支 + 新增 | sim 下：AI 发起→迭代计数真增长→Done.dat 出现→job_result 有数 |
| **C5 CodeAct + 文档** | run_python 受限命名空间（注入 C2-C4 语义入口；**红线：无 paramSL/exec/open 写路径**）；`docs/ai_control_plan.md` 落定 + SKILL.md（对端说明书，仿 EL）；全量回归 | 纯新增 | 仿 EL ai_codeact_test：一轮参数扫描一次调用完成 |

**顺序逻辑**：C0/C1 是地基（不换引擎则 source 归因/查询面全无）；C2 只读先行
（零风险建立 AI 认知）；C3/C4 写与跑逐级放开；每阶段 gates 全绿才进下一步。
C4 的 E2（sim 真执行）工作量最大且碰实验线程，**可整体后置**——C2/C3 完成后
AI 已可"看见一切 + 改一切参数"，run_experiment 未就绪前工具表里显式标注。

---

## 4. 工具表（v1 目标，映射到现成事实源）

| MCP 工具 | 落点 | 现成度 |
|---|---|---|
| `summary` / `get_state` | state.py 门面（specs+status+运行态+最近结果） | 全现成，聚合新写 |
| `list_params(prefix)` | `load_specs()` + `_PARAMS` 说明书 + registry.schema() | 说明书即 schema 蓝本（docs/param 明言） |
| `set_param(path,value,reason)` | registry_index → `reg.set(source='ai')` | C1 后即有 |
| `get_activity` | journal（C3 移植）+ `bridge.command_log()` | 双现成 |
| `undo` | journal 快照回滚 | D2 移植 |
| `save_snapshot/load_snapshot` | `param_persistence`（v2 格式） | 全现成 |
| `run_experiment/stop/job_status/job_result` | 派发 runExperiment/performMeasurement + compteur + InfoExchange | 依赖 E2 |
| `screenshot` | EL `_t_screenshot` 照搬 | 现成 |
| `run_python` | CodeAct（红线命名空间） | C5 |

单位约定沿用 `docs/device/bridge_param_names.md`（SI，frequency=Hz）——
AI 侧写进 SKILL.md，与 EL 的"G/GHz/MHz"约定并列，不混用。

---

## 5. 风险表（调研产出，施工时对照）

| # | 风险 | 缓解 |
|---|---|---|
| R1 | sim 跑实验假完成 | E2 补真执行（verifier 驱动复用）；C4 前 run 工具标注不可用 |
| R2 | Qt 主线程亲和（调用点比 EL 多） | 派发器唯一通道；读类尽量走 bridge 锁面 |
| R3 | Null Object 假属性 | 门面只认 bridge/wiring，禁 hasattr(ExpControl) |
| R4 | 无 undo | D2 journal 移植（不承诺 bridge 回放） |
| R5 | 真机同步 I/O 卡主线程 | 派发超时 10s 级；写工具带 timeout 显式失败 |
| R6 | set_locked 无人接线 | C3 强制：run 期间 AI 写自动锁 + 拒绝 |
| R7 | 硬编码路径（D:/ S:/ CRAB） | 结果读取全部存在性容错 |
| R8 | 真机 Start NameError（import 注释） | C4 一行修复 + [HW-ONLY] 真机验证 |
| R9 | Loops exec 通道 | CodeAct 命名空间白名单排除；不碰 paramSL |
| R10 | 上帝类 ExpControl 2580 行 | AI 层只经派发器调其公开方法（runExperiment/stopExperiment/saveSequence…），不重构不深入 |
| R11 | 每设备注册表实例漂移 | registry_index 单一索引点；DevicePage 重建（热加载）时刷新 |

---

## 6. 与 SLM/EL 经验的对账

- **比 SLM 迁移容易**：调用点少一个数量级、无 suggested_source_type 业务、
  存档格式新（无 v1/v2 迁移债）、每设备实例天然隔离失败域。
- **比 EL 接入难**：设备多（33 台）、写要下硬件、实验线程真跑、双机协议
  不能碰、上帝类入口。所以阶段比 EL 多（EL 当时 P0-P5，这里 C0-C5 且 C4 含 E2）。
- **库侧新收获反哺**：C0 的 `bind_widget(display_fn=)` 是"纯 UI 软件 vs
  硬件软件"分野的框架化——EL/SLM 用默认（display=write，写控件即生效），
  Controller 显式分离（write 下硬件、display 填控件）。写进库 README。

---

## 7. 需要拍板的事

1. **D1 route B（AI 写走注册表聚合）确认？**（推荐；备选 A=bridge 直写，快但丢灯）
2. **D2 journal 移植做 undo 确认？**（不做则 v1 无 undo，AI 写靠"改前显式 get"纪律）
3. **E2 sim 真执行的深度**：只到"迭代计数真增长 + Done.dat 出现"（够 AI 闭环），
   还是连 Anacon 反馈文件链也仿真？（后者工作量大，建议后置另案）
4. **真机模式 AI 是否开放**：建议 v1 仅 `SIM_MODE=1` 开放写/跑工具，真机只读
   （`_AI_HW=1` 环境变量显式解锁），首次真机联调人盯。
5. 端口 8766（EL 8765 并存）与 `.mcp-port` 文件落 Controller 根，确认。
