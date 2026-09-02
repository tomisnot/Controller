# 设备页肢体块设计评审（gdb3 / t43）

> 评审人：chenlab-flash2-v2（设备参数分析师，t14/t28/t35 作者）
> 评审对象：`docs/gui_device_block_design.md`（gdb1 架构，**v2 371 行版**）+ `docs/gui_qt_block_tech.md`（gdb2 Qt 调研）
> 对照：用户蓝图 7 条 + 补充约束（失败自动折叠禁用/成功自动展开可编辑）+ 现有 bridge 实现（`bridge/core.py`）+ registry 32 台设备数据（t5 v0.2 / t14）
> 性质：只读评审，未改设计文档与代码
> 状态：评审稿 v0.2（含 v0.1 全量 + v2 增量评审）

---

## 0. 评审结论（TL;DR）

**总体评分：8.5 / 10** —— 架构设计质量高：蓝图 7/7 全覆盖 + 补充约束 2/2 落实，模板方法 + 数据驱动网格 + SLM 三坑对策移植均扎实；gdb2 的 Qt 技术选型（自定义 QWidget 折叠块、QGridLayout 动态列数、paintEvent 状态灯）与 gdb1 契合。

**必须改（4 项，阻塞 P3 交付）**：
1. 🔴 **bridge 并发护栏缺失**（detach 与实验线程竞态——最严重）
2. 🔴 **热加载模块清理语义不清**（独立命名模块替换时旧模块/旧类泄漏）
3. 🔴 **折叠暂停轮询与指示灯矛盾**（折叠块 header 灯仍需轮询）
4. 🟠 **status() 轮询 I/O 风险**（32 块 × 2s 若触发真机查询会打爆）

**可选改（5 项）**：build_body 模板语义矛盾、LimbSpec 替换 _AdapterFactory 的归属期、首次全部展开刷屏、failed/disconnected 视觉区分弱、M/L 档设备模板面板适配。

**设备数据契合度专项**：1 个高危缺口（**AWG_electrodes 1 条记录 vs 8 控制点**的设备块粒度冲突，源自 t14 P1），3 个中低（Vx/Vy/Vz 双身份、VSG legacy 备选显示、DG535 8ch 模板拥挤）。

---

## 1. 用户蓝图覆盖度核对（7 条 + 补充约束）

| # | 用户蓝图 | gdb1 响应 | 判定 |
|---|---|---|---|
| 1 | 可折叠设备块、折叠后完美对齐 | §4 统一 28px header + 折叠定高 + QSettings 记忆 | ✅ |
| 2 | 外沿指示灯：绿=连接/红=失败；点绿→断连/删除、点红→重连/删除；删除=热卸载 | §2 IndicatorButton 状态机 + 点击菜单 + detach_adapter | ✅ |
| 3 | 底部加号选 py 热加载 | §3 BlockFactory + 加号 7 步流程 + SLM 三坑 | ✅（清理语义见 P2） |
| 4 | 展开=全部控件 | §5 body（模板 or 自定义） | ✅ |
| 5 | UI 类继承基类、模板化、可覆盖 | §5.1 模板方法（default/custom/body 三层） | ✅（边界见 P5） |
| 6 | 模板含实时命令显示 + UI 文件名 | §5.3 footer（command_log 过滤 + `__module__`） | ✅ |
| 7 | 多列不硬编码位置；AWG/VSG 例外 | §4 数据驱动 QGridLayout + §6 启动器块 | ✅ |
| 补充 | 失败/断开→自动折叠+不可开+不可编辑 | §2.4 生命周期状态表（折叠+禁用+箭头拒） | ✅ |
| 补充 | 成功→自动展开+可任意开闭+可编辑 | §2.4（自动展开 + QSettings 生效） | ✅（首次全展开刷屏见 P6） |

**覆盖度：9/9 全落实。** 补充约束的"块形态联动"被提升为 §2.4 完整生命周期状态表，是设计亮点。

---

## 2. 必须改（P0/P1）

### 🔴 P1. bridge 并发护栏缺失（最严重）

**事实**：`bridge/core.py` `_adapters` 是**无锁 dict**（L351）；实验线程 `ThreadRunExperiment16` 经 `get_bridge()` **单例**大量调用 `bridge.set`（L688-865 configInstru 迁移全走它）；`_call_adapter_method`（L389-403）在调用期从 `_adapters` 取 adapter 后执行 socket I/O。

**风险**：实验运行时（scheduler/executor 正在 set/get）用户点「删除」→ `detach_adapter` pop `_adapters`：
- `_get_adapter(name)` 抛 `KeyError`（L704-706）→ 实验线程崩溃；
- 或正在进行的 socket I/O 被 `adapter.close()` 打断 → 半写命令。

**必须改**：
1. `_adapters` 加 `threading.RLock`（set/get/attach/detach/reconnect 同锁）；
2. **实验运行中（`performMeasurement=True`）UI 层禁用「删除/卸载」菜单**（P3 阶段实现），bridge 层加锁兜底；
3. `detach_adapter` 语义改为「标记 removed → `adapter.shutdown()`（不立即 close 正在用的连接）→ 延迟清理」而非裸 pop；
4. `set/get` 对 removed/未装配设备返回**错误态**而非抛异常（t18 §4.4 fail-safe：`raise_on_error=False` 路径已建议，此处是同一护栏）。

### 🔴 P2. 热加载模块清理语义不清

**事实**：gdb1 §3.1 用 `device_ui_{ts}` **独立命名**加载（`spec_from_file_location`）；§3.4 说替换加载"reload 依赖 + reload 组件模块"。

**问题**：独立命名模块 `importlib.reload(mod)` 后，**旧 ts 命名的模块仍留在 `sys.modules`**（内存泄漏）；旧 UI 类实例被旧块 widget 持有，若只 `deleteLater` 而旧模块仍被 `sys.modules` 引用，类定义不会 gc。gdb2 的 `DynamicModuleLoader.unload()`（L408-414）能删 `sys.modules`，但 **gdb1 §3 加载流程没接 unload**。

**必须改**：替换/删除时显式 `del sys.modules[old_ts_name]` + 旧块 `deleteLater` 后确认无引用（gdb2 unload 接入 §3.3/§3.4）；或改用**固定模块名 + reload**（SLM 原方案），二选一写清。

### 🔴 P3. 折叠暂停轮询与指示灯矛盾

**事实**：gdb1 §9 问"折叠块是否暂停轮询"；但折叠块 **header 仍显示指示灯**（§1.1）——指示灯需要状态源持续驱动（P1-1 红线）。

**必须改**：明确**两个节奏**——①指示灯轮询：折叠/展开**都做**（低成本，只读 `status()` 缓存，复用 DeviceWindow 2s，device_window.py L65）；②body 回读刷新：仅展开块做（折叠时暂停控件值刷新）。设计里"折叠暂停轮询"应措辞为"折叠暂停 body 刷新"，指示灯轮询不可停。

### 🟠 P4. status() 轮询 I/O 风险

**事实**：`status()`（L633-649）→ `_build_device_state`（L441）→ `adapter.status()`——**是否触发真机 I/O 取决于适配器 DeviceStatus 实现**（`bridge/ports.py` L149）。若真机路径 status 做查询（如 `*IDN?`），32 块 × 2s 轮询会打爆真机。

**必须改**：①确认/约定 `DeviceStatus` 是**本地缓存**（连接时更新，status() 只读缓存不 I/O）；②若做不到，轮询周期可配置 + failed 块加速/connected 块放慢；③指示灯数据源用 `bridge.status()` 的**缓存层**，不直接碰 adapter。

---

## 3. 可选改（P2）

### 🟡 P5. 模板方法 build_body 语义矛盾

§5.1 注释"build_body 是模板方法（子类不覆写）"与用法 C"覆写 build_body 完全自定义"**自相矛盾**。建议：`build_body` 保持模板（final 语义，保证 footer 必现），完全自定义走独立入口（如 `build_entire_widget()`，覆写者负责 footer 或声明跳过）；或明确"覆写 build_body 即放弃模板契约（含 footer）"。

### 🟡 P6. 首次连接全部自动展开刷屏

补充约束"连接成功自动展开"——首次加载 32 台全 connected 会**全部展开**，违背蓝图 #1"全折叠完美对齐"。建议：自动展开**仅在状态转换时**生效（failed/disconnected→connected 才展开该块）；首次装配保持折叠（QSettings 记忆）。

### 🟡 P7. LimbSpec 替换 _AdapterFactory 的归属期未定

gdb1 §1.2 说 `_REGISTRY` 硬编码登记（core.py L720+）"由 LimbSpec 生成替换"，但 P1-P4 分期**没有这一步**。热加载（P2）要 `attach_adapter` 就必须先能按 spec 装配——建议 P2 前置子步骤"LimbSpec → _AdapterFactory 数据驱动改造"，否则 P2 门禁无法过。

### 🟡 P8. failed vs disconnected 视觉区分弱

两者同为红 + 折叠禁用 + 菜单（重连/删除），仅 disconnected 加角标。建议：failed 红 + `last_error` tooltip（P1-4 常驻反馈），disconnected 灰红 + "已断连"角标；连接态颜色直驱 `state.connected`（P1-1）不变。

### 🟡 P9. 特殊块与自定义块的分工

§6 只列 AWG/VSG 特殊块；但 M/L 档（t5 v0.2：DG535×2 8ch 表格、电极 8 控制点、PulseStreamer 序列编辑器、NI_DAQ 24DO/8AO、VSG 波形）模板参数表**放不下**。建议 LimbSpec 增加 `kind: 'template'|'custom'|'matrix'|'special'` 显式标注，matrix 类（DG/电极）默认自定义 UI，避免 P1 验收时模板面板撑爆块。

---

## 4. 设备数据契合度专项（设备参数分析师视角）

### 🔴 D1. AWG_electrodes 设备块粒度冲突（高危，源自 t14 P1）

**事实**：registry 32 条中 `AWG_electrodes` 是 **1 条记录**，物理展开 **8 个电极控制点**（t5 §2.5 注 / t14 §1.2）；gdb1 §1.2 说"LimbSpecs 从 load_specs() 生成"= **32 块**。

**问题**：设备页是 32 块（1 块 AWG_electrodes，body 内做 8 电极矩阵）还是 39 控制点块（每电极一块）？蓝图 #4"每设备一块"——按 registry 语义"设备"=32 条，但用户对电极的认知是 8 个控制点（V000-V111）。**设计未声明**。

**建议**：32 块 = 1 块 `AWG_electrodes`（body 内 8 电极矩阵/热力图，P2-2 机会），**不要**拆 8 块（否则与 Vx/Vy/Vz 基座块叠加为 11 块，t14 P1 双身份冲突未解前更乱）；LimbSpec 加 `matrix_of: 8` 元数据标注。

### 🟡 D2. Vx/Vy/Vz 双身份待确认（t14 P1 遗留）

gdb1 块标题 = registry 设备名（P3-1 ✅），但 `AWG_Vx/Vy/Vz`（registry 独立 Keysight 设备）与 `bridge/_migrate.py` L67-69（Vx→V100 电极映射）冲突——设备页建块时按哪个？建议：**跟随 registry 32 条**（建 AWG_Vx/Vy/Vz 三块），并在文档标注"Vx/Vy/Vz 物理归属待 bridge 确认"（t14 P1 同一挂起项，不阻塞 P1-P2）。

### 🟡 D3. VSG legacy 备选显示

t5 §6 数据缺口③：`VSG_KSWVSG02` legacy 备选"是否显示由 t8 定"。设备页按 registry 32 条会显示它——**需与 t8 决策同步**（若 t8 裁定不显示，设备页过滤；gdb1 §1.2 说"顺序=registry 定义序"没提过滤机制）。建议加 `LimbSpec.enabled` 或 `hidden` 标记。

### 🟢 D4. DG535 8ch 模板拥挤

`DelayGenerator_1/2` 的 `delay×8 + delay_reference + trigger_source`（t5 M 档）——模板参数表 10+ 行放 320px 块内很挤。`ScrollableParamGroup`（t1 §1.3）可兜底，或按 P9 的 `kind='matrix'` 走 8ch 表格自定义 UI。

### 🟢 D5. 参数全名与存档键

模板参数行 `f'{device}.{param}'`（§5.2）与 t1 移植的 registry 存档键规范一致 ✅（`registry.collect/load` 天然对齐）。

---

## 5. gdb2 Qt 调研补充评审

| gdb2 方案 | 判定 | 备注 |
|---|---|---|
| 自定义 QWidget + setVisible 折叠（§1.2） | ✅ | 零动画延迟性能最优，与 gdb1 §4.3 一致；动画仅单块可选 |
| QGridLayout 动态列数（§2.3） | ✅ | `scroll.setWidgetResizable(True)` 关键配置正确 |
| DynamicModuleLoader（§3.2） | 🟡 | 独立命名 + AST 预检 + 异常隔离 ✅；**缺 unload 在 gdb1 流程的接入**（P2）；`hash(file_path)` 同进程稳定但跨进程不可复现（次要） |
| paintEvent 状态灯（§4.1） | ✅ | P1-1 直驱写法示例正确 |
| 右键菜单（§4.2） | 🟡 | gdb1 用"点击灯弹菜单"（蓝图 #2），右键菜单是补充；两者并存需定义主交互（建议：点击灯=菜单，右键 header=同菜单） |
| 性能清单（§5.1） | ✅ | 32 块全折叠 ~5ms 估合理；懒加载 visible blocks 与 P3（折叠暂停 body 刷新）呼应 |

---

## 6. 实施分期评审（P1-P4）

| Phase | 判定 | 门禁可测性 | 建议 |
|---|---|---|---|
| P1 块容器+模板 | ✅ | "全折叠对齐/展开参数表/网格表格切换"可 sim 验证 | 加"32 块全折叠像素级对齐"截图验收 |
| P2 热加载 | ✅ | "加载→改→替换→生效/错误被拒 UI 无损"可测 | **前置子步骤：_AdapterFactory 数据驱动改造**（P7）；补"替换后 sys.modules 无旧模块残留"断言 |
| P3 指示灯+操作 | ⚠️ | "sim 断连→灯红+块折叠禁用→重连→展开可编辑"可测 | **加"实验运行中删除被拒"门禁**（P1 护栏）；补"断开后 set 返回错误态不崩线程"（t18 fail-safe） |
| P4 排版 | ✅ | 自适应列数/AWG-VSG 窗口可测 | 加"折叠块指示灯仍更新、body 不刷新"性能断言（P3） |

分期整体合理，每期独立可回退 ✅。P3 是并发护栏的落点，建议 P3 门禁表补 2 条。

---

## 7. 修改建议汇总（给 gdb1 作者）

**必须改（4）**：
1. bridge `_adapters` 加锁 + detach 延迟清理语义 + 实验运行中禁删（P1）
2. 热加载替换/删除时显式清理旧 `sys.modules` 模块（P2，接 gdb2 unload）
3. "折叠暂停轮询"改为"折叠暂停 body 刷新"，指示灯轮询 2s 常开（P3）
4. status() 轮询只读 DeviceStatus 缓存，不触发真机 I/O（P4）

**可选改（5）**：build_body 语义澄清（P5）、首次保持折叠仅转换时展开（P6）、_AdapterFactory 改造入 P2 前置（P7）、failed tooltip/disconnected 角标（P8）、LimbSpec.kind 显式标注 M/L 设备（P9）

**设备数据专项（3）**：AWG_electrodes 1 块 + body 8 矩阵（D1）、Vx/Vy/Vz 跟随 registry + 标注挂起（D2）、VSG legacy 与 t8 决策同步（D3）

---

## 参考文件索引

| 事实 | 位置 |
|---|---|
| DeviceBridge `_adapters` 无锁 dict / assemble / status / _call_adapter_method | `bridge/core.py` L351/L364-383/L389-403/L633-649 |
| `status()`→`adapter.status()` 可能 I/O | `bridge/core.py` L441、`bridge/ports.py` L149 |
| _AdapterFactory._REGISTRY 硬编码 | `bridge/core.py` L153-234, L720+ |
| 实验线程经 get_bridge() 单例 set | `experiment/ThreadRunExperiment16_Le_withelectrode.py` L586/L688-865 |
| DeviceWindow 2s 轮询/最近命令 | `gui/device_window.py` L65/L133/L257 |
| t14 设备数据评审（Vx/Vy/Vz 双身份、39 控制点） | `docs/gui_group_review_device_data.md` §1.2/§2.1 |
| t5 参数分类 v0.2（M/L 档） | `docs/gui_device_parameter_scale.md` §2.5/§2.6 |
| t18 热更新三坑 + fail-safe | `docs/study_slm_torso_limbs.md` §2.3/§4.3/§4.4 |
| gdb2 DynamicModuleLoader unload | `docs/gui_qt_block_tech.md` L408-414 |

---

## 附：v2 增量评审（gdb1 更新至 371 行后）

### 已落实确认（v0.1 问题 → v2 状态）

| v0.1 问题 | v2 状态 | 判定 |
|---|---|---|
| 补充约束未成体系 | **§2.4 块生命周期状态表**（6 状态：unknown/connecting/connected/failed/disconnected/removed × 块形态 × 可操作性 × UI 操作集）+ 合并状态图（L146-161）+ 转换联动规则 5 条（L139-144） | ✅ 完整落实，设计亮点 |
| P3 门禁无块形态联动 | P3 门禁已更新："sim 断连→灯红+**块自动折叠禁用**→重连→灯绿+**块自动展开可编辑**"（L333） | ✅ 可测 |
| 折叠记忆与强制折叠冲突 | 规则 2 明确"QSettings 仅在 connected 态生效，failed/disconnected 强制折叠覆盖记忆值"（L141） | ✅ 已澄清 |
| 手动展开被拒 | 规则 4：failed/disconnected 箭头禁用/点击忽略（L143） | ✅ |

### 仍未解决（v0.1 必须改项复核）

| # | 问题 | v2 复核 | 结论 |
|---|---|---|---|
| P1 | bridge 并发护栏 | §3.3 ②仍写 `detach_adapter` = "pop _adapters + close/shutdown"（L206）；§3.4 引用持有仍 `_adapters.pop`（L217）——**无锁 + 无实验运行护栏** | 🔴 **仍未解决，必须改** |
| P2 | 热加载模块清理 | §3.1 ③仅"import 期副作用异常时 sys.modules 清理"（L179）；替换加载旧 `device_ui_{ts}` 模块残留仍无显式 `del sys.modules` | 🔴 **部分，替换路径仍漏** |
| P3 | 折叠暂停轮询矛盾 | §9 评审点仍问"折叠块是否暂停轮询"（L347）——未定论 | 🟠 仍未定，需写死"灯轮询常开、body 刷新暂停" |
| P4 | status() 轮询 I/O | 全文未提 DeviceStatus 缓存约定 | 🟠 未解决 |

### 新增评审点（队长指定 3 项）

**① 批量自动展开的干扰性（N1）**
- 风险：规则 1"connect 成功→自动展开"在**启动批量装配**（32 台全 open 成功）时全部展开 → 刷屏 + 布局跳动 + 用户正在看的块被挤走 + 与蓝图 #1"全折叠对齐"冲突。
- 建议：区分**首次装配批量**（unknown→connected 保持折叠，只更新灯色；折叠记忆生效）与**运行中单块重连**（failed/disconnected→connected 才展开该块，提示恢复）；或自动展开仅对"用户主动发起的重连"生效。§2.4 规则 1 需加"批量 open 例外"。

**② failed 折叠隐藏错误详情的折中（N2）**
- 风险：failed 自动折叠 + body 禁用后，`last_error` 被折叠隐藏——用户看不到失败原因（P1-4 常驻反馈打折）。
- 建议折中（三选一或组合）：
  a) **header 常驻错误摘要**：设备名旁小字"连接失败: <last_error 截断>"（只读，不占 body）；
  b) **灯/名悬停 tooltip** 显示完整 `last_error`（零布局成本）；
  c) **失败详情只读区**：failed 态 header 下加一行只读错误行（可展开查看，不可编辑），重连成功后自动消失。
- 推荐 a+b（低成本）+ c 可选。P1-4"物理状态常驻可见"要求 failed 原因可见，纯折叠隐藏不达标。

**③ 禁用态提示方式（N3）**
- 风险：body `setEnabled(False)` + header 灰底（L144）——用户不知道"为什么禁用"（灰=不可用 vs 红=失败 vs 断连=用户主动）。
- 建议：
  a) 禁用态**明确三分**：failed=红底+错误 tooltip；disconnected=灰红+「已断连」角标；unknown=灰+「未装配」文字——不只靠灯色，header 加状态文字标签；
  b) 禁用态点击块体 → 一次性提示"设备未连接，请点指示灯重连"（或 header tooltip 常驻）；
  c) 灯色仍直驱 `state.connected`（P1-1），但 header 文字/角标由状态机补充——不违反直驱（同源派生）。

### v2 增量结论

- **评分维持 8.5/10**（§2.4 落实加分，但 P1 并发仍未解决扣分抵消）。
- **必须改优先级**：P1（并发护栏）> N2（错误详情可见）> N1（批量展开例外）> P2（模块清理）> N3（禁用态三分）> P3/P4（轮询定论）。

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t43 gdb3 设备页肢体块设计评审） |
| 2026-08-25 | chenlab-flash2-v2 | v0.2 增量评审（gdb1 371 行版）：确认 §2.4 落实、复核 P1-P4、新增 N1-N3 评审点 |
