# 设备页肢体块架构设计（DeviceBlock 体系）

> 任务：t41（gdb1）→ t44（gdb4，按 t43 评审调整至 v0.2）｜作者：chenlab-flash-v2（主力设计员）｜性质：**架构设计文档，未改代码**
> 输入：用户设备页设计蓝图 7 条 + 补充交互约束（§2.4）+ `gui_device_parameter_scale.md`（v0.2 参数分类）+ `study_slm_torso_limbs.md`（t18 热更新）+ `gui_qt_block_tech.md`（gdb2 Qt 调研）+ `gui/device_window.py` / `gui/device_panel.py`（现有实现）+ `gui/base.py` + `bridge/core.py`（DeviceBridge API）
> 产出后交 or-stealth 评审（t43 已评审，8.5/10）。

---

## 版本记录

| 版本 | 日期 | 调整项（v0.2 按 t43 评审 docs/gui_device_block_review.md） |
|---|---|---|
| v0.1 | t41 | 初稿（蓝图 7 条 + §2.4 补充交互约束） |
| **v0.2** | t44 | **必须改 4 项**：①§3.5 新增"桥接并发护栏"（_adapters RLock + 实验运行中禁删 + detach 延迟清理 + set 对 removed 返回错误态）；②§3.1/§3.3/§3.4 补热加载模块清理（sys.modules 旧模块显式删除，接 gdb2 unload L408-414）；③§4.2 明确"折叠暂停 **body 刷新**、指示灯 2s 轮询常开"（P1-1 状态源直驱不中断）；④§1.2/§2.1 约定 DeviceStatus 为本地缓存（status() 只读缓存不触发真机 I/O，真机查询仅展开/主动刷新）。**可选采纳**：P6 仅状态转换时自动展开（§2.4 规则 1）；P7 _AdapterFactory 数据驱动改造入 P2 前置（§8）；P8 failed 加 last_error tooltip / disconnected 灰红角标（§2.1）；P9 LimbSpec.kind 显式标注（§1.3/§5.2）；P5 build_body 语义澄清（§5.1）。**设备数据契合 3 项**：D1 AWG_electrodes=1 块 body 内 8 电极矩阵（§1.3 matrix_of）；D2 Vx/Vy/Vz 跟随 registry 建块+挂起标注（§7）；D3 VSG legacy LimbSpec.hidden 标记（§1.3/§6）。**分期调整**：P2 前置 _AdapterFactory 改造；P3 门禁补 2 条验收（§8）。**评审增量 N1-N3（v0.2 补）**：N1 批量展开例外（首次装配/批量重连保持折叠只更新灯色，仅运行中单块重连成功才展开，§2.4 规则 1）；N2 failed 错误详情（header 常驻截断摘要+tooltip 完整 last_error+可选只读详情区，§2.4 规则 7）；N3 禁用态三分（failed 红底/disconnected 灰红角标/unknown 灰+未装配文字；点击块体提示"请重连"，§2.4 规则 5） |

---

## 0. 设计蓝图 → 设计响应总表

| # | 用户蓝图 | 设计响应 | 章节 |
|---|---|---|---|
| 1 | 设备块：每设备一块、可折叠、折叠后完美对齐 | `DeviceBlock` 统一尺寸策略（定宽 + 折叠定高）+ 折叠状态记忆（QSettings） | §4 |
| 2 | 指示灯在块外沿：绿=连接/红=失败；点绿→断连/删除，点红→重连/删除；删除=热卸载肢体 | 可点击 `IndicatorButton`（状态机驱动）+ 右键/点击菜单（断连/重连/删除）+ `bridge.detach_adapter` 新 API | §2/§3 |
| 3 | 底部加号→选 py 文件→热加载设备代码 | `BlockFactory` + 加号流程（校验→importlib→注册→建块→刷新）+ SLM 三坑对策 | §3 |
| 4 | 块展开=展示该设备所有控件 | `DeviceUIBase.build_body()`（模板默认参数表 or 自定义 UI） | §5 |
| 5 | 每设备一个 UI 类继承基类；基类模板化创建；设备可自定义覆盖 | **模板方法模式**：`DeviceUIBase`（build_default 模板 + build_custom 覆写点） | §5 |
| 6 | 模板内容：实时命令显示 + UI 代码文件名字段 | 模板底部"最近命令"行（bridge.command_log 过滤）+ "UI: <module>" 标签 | §5.3 |
| 7 | 全屏项目宽空间→多列网格；不硬编码设备位置；AWG/VSG 例外 | 数据驱动 QGridLayout（设备顺序=LimbSpecs 注册序）+ 自适应列数 + AWG/VSG 启动器块 | §4/§6 |

---

## 1. 架构图（DeviceBlock 层级 + 现有体系整合）

### 1.1 类层级

```
gui/deviceblock/
├── block_base.py      DeviceBlock(QWidget)          ← 块容器：header（名+指示灯+折叠）+ body 容器
├── block_factory.py   BlockFactory                   ← 按 LimbSpec 建块（模板块/自定义块/NullBlock 兜底）
├── indicator.py       IndicatorButton(QToolButton)  ← 外沿状态灯（可点击，状态机驱动）
├── ui_base.py         DeviceUIBase(QWidget)         ← 设备 UI 基类（模板方法模式，§5）
├── ui_template.py     TemplateDeviceUI(DeviceUIBase) ← spec 驱动默认参数面板（scientific/combobox/checkbox + 黄绿提交）
└── limbs.py           LimbSpec / LIMB_SPECS         ← 肢体注册表（数据驱动，仿 SLM PanelSpec，t18 §4.2）
```

```
DeviceBlock（块容器，一个设备一个）
├── header（固定高 28px）：
│   ├── 折叠箭头 [▸/▾]
│   ├── 设备名 QLabel（= registry 设备名，P3-1 不改名）
│   └── IndicatorButton（外沿灯：灰=未装配/黄=connecting/绿=connected/红=failed|disconnected）
├── body（展开时显示）：
│   └── DeviceUIBase 实例（模板默认 or 自定义）
└── footer（模板内置，§5.3）：
    ├── "最近命令: <最后一条 bridge.command_log 过滤>"
    └── "UI: <模块文件名>"
```

### 1.2 与现有体系整合

| 现有组件 | 整合方式 |
|---|---|
| `bridge/core.py` DeviceBridge | 块内所有读写走 `bridge.set/get`（黑盒纪律）；**新增 3 个 API**：`attach_adapter(name, spec)`（热加载装配）、`detach_adapter(name)`（热卸载，**延迟清理语义，§3.5**）、`reconnect(name)`（重开适配器）；**并发护栏（v0.2）**：`_adapters` 加 `threading.RLock`（现状 L351 无锁 dict），set/get/attach/detach/reconnect 同锁；`status()`/`command_log()` 供指示灯与"最近命令"轮询（复用 DeviceWindow 的 2s 节奏，device_window.py L65/L133）——**status() 只读 DeviceStatus 本地缓存，不触发真机 I/O（v0.2 约定，§2.1）** |
| `bridge/core.py` `_AdapterFactory` | `create()` 复用（L170）；`_REGISTRY` 硬编码登记（L720+）由 `LimbSpec` 生成替换——**列为 P2 前置子步骤（v0.2，§8）**，否则热加载的 `attach_adapter` 无装配依据 |
| `gui/registry.py` WINDOWS/get_window | 新增 `DEVICE_UIS` 注册表（设备 UI 类惰性工厂，同 get_window 模式）或并入 LimbSpec.panel_class；`window_module()` 死函数按 agenda §7 处置 |
| `gui/base.py` BaseWindow | `DeviceBlock` **不继承** BaseWindow（它是容器不是窗口）；`DeviceUIBase` 继承 QWidget（依赖注入 bridge/spec，不强制 BaseWindow 签名，与 ControlDAO 同处理） |
| sim 模式 Null Object | `BlockFactory.create` 对加载失败的 UI 类返回 `NullBlock`（灰色块：设备名+状态灯+"UI 加载失败"），沿用 `_NullWindow` 兜底哲学（ControlExp L680-690） |
| `sim/instrument_registry.json` | 设备顺序唯一权威源：`LimbSpecs` 从 `load_specs()` 生成（顺序=registry 定义序），**不写死位置**（§4） |

### 1.3 肢体注册表（LimbSpec，数据驱动）

```python
# gui/deviceblock/limbs.py（新增，仿 SLM PanelSpec，t18 §4.2）
@dataclass(frozen=True)
class LimbSpec:
    key: str                  # 设备逻辑名 = registry 名（'BlueEOM'）
    adapter_module: str       # 'devices.adapters.eom'（热加载时由新文件覆盖）
    adapter_class: str        # 'BlueEOMAdapter'
    panel_module: str | None  # 'gui.deviceblock.ui_blueeom'（None=用 TemplateDeviceUI）
    panel_class: str | None   # 'BlueEOMUI'（None=模板）
    depends: tuple = ()       # 依赖模块（热更新一并 reload，SLM RELOAD_DEPENDENCIES 同款）
    special: bool = False     # True=特殊块（AWG/VSG，§6）
    kind: str = 'template'    # v0.2（评审 P9）：'template'|'custom'|'matrix'|'special'
                              #   matrix（DG535/电极/NI_DAQ）= 默认自定义 UI，避免模板参数表撑爆块
    hidden: bool = False      # v0.2（评审 D3）：True=不在设备页显示（VSG_KSWVSG02 legacy，与 t8 决策同步）
    matrix_of: int = 0        # v0.2（评审 D1）：>1 表示该块内部承载 N 个控制点（AWG_electrodes=8，body 内矩阵，勿拆多块）

LIMB_SPECS: List[LimbSpec]    # 启动时从 load_specs() 生成（registry 顺序；hidden=True 过滤）
LIMB_BY_KEY = {s.key: s for s in LIMB_SPECS}   # 热加载/卸载的索引
```

---

## 2. 指示灯状态机

### 2.1 状态定义与颜色

| 状态 | 灯色 | 含义 | 数据源 |
|---|---|---|---|
| `unknown` | ⚪ 灰 + **"未装配"文字（v0.2-N3）** | 未装配/UI 加载失败（NullBlock） | — |
| `connecting` | 🟡 黄 | 重连中（adapter.open 进行中） | `bridge.reconnect(name)` 调用期 |
| `connected` | 🟢 绿 | 连接正常 | `DeviceState.connected=True`（core.py L442-445） |
| `failed` | 🔴 红底 + **header 常驻错误摘要（截断）+ tooltip 完整 `last_error`（v0.2-N2）** | 连接失败/命令错误 | `DeviceState.connected=False` 或 `last_error` 非空 |
| `disconnected` | 灰红（弱化色）+ "已断连"角标（v0.2-N3 三分） | 用户主动断连 | 断连操作后 |

> P1-1 红线落实：灯色**只由 `bridge.status()` 的 DeviceState 直驱**（`state.connected → indicator.set_color()`），中间无业务层转发；轮询节奏复用 DeviceWindow 2s 自动刷新（device_window.py L65）。
> **v0.2（评审 P4）**：`bridge.status()` 只读 **DeviceStatus 本地缓存**——连接/断连/命令时由 bridge 更新缓存，status() 不触发任何真机查询；指示灯轮询只读缓存；**真机查询仅在块展开或用户点"主动刷新"时发生**。若某适配器 status() 实现会 I/O（如 `*IDN?`），须先改为缓存语义（bridge/ports.py L149 现状待核）。

### 2.2 状态转换表（点击指示灯 → 操作菜单）

> ⚠️ 用户新增交互约束：连接态转换会**联动块形态**（失败/断开→自动折叠+禁用；成功→自动展开+可编辑），完整规则见 **§2.4 块生命周期状态表**。下表仅列"点击灯"操作。

| 当前状态 | 点击动作 | 操作菜单项 | 转换目标 | 执行 |
|---|---|---|---|---|
| 🟢 connected | 点击灯 | 「断连」「删除」 | 断连 → disconnected；删除 → removed | 断连 = `bridge.detach_adapter(key)`（保留 LimbSpec 与块，可重连）；删除 = 卸载肢体（§3.3） |
| 🔴 failed | 点击灯 | 「重连」「删除」 | 重连 → connecting → connected；删除 → removed | 重连 = `bridge.reconnect(key)`（重新 create+attach+open，失败回 failed） |
| 🔴 disconnected | 点击灯 | 「重连」「删除」 | 重连 → connecting；删除 → removed | 同上 |
| 🟡 connecting | 点击灯 | （禁用菜单，显示"连接中…"） | — | — |
| ⚪ unknown（NullBlock） | 点击灯 | 「重试加载」 | → connecting/unknown | 重走 §3.2 加载流程 |

```
状态机图（连接态；块形态联动见 §2.4）：
        ┌──────────┐  attach/open    ┌─────────────┐
        │ unknown  │ ──────────────► │ connecting  │ ──成功──► connected ──断连──► disconnected
        └────┬─────┘                 └──────┬──────┘              ▲   ▲               │
  重试加载 ▲ │      失败(标红)               │                      │   └──重连──────────┘
        └──┘◄────────── failed ◄────────────┘                      │
             删除（任何状态）→ removed（卸载肢体，块消失；LimbSpec 可恢复）
```

### 2.3 "删除"= 卸载肢体（与热加载对称，§3.3）

删除不是"关闭设备"，是**热卸载设备代码**：`bridge.detach_adapter` + 块 UI `disconnect_signals/deleteLater` + `LIMB_BY_KEY.pop`（LimbSpec 仍可被加号重新加载）。与 t18 的"设备坏了不让躯干崩"哲学一致——删除只影响该肢体。

### 2.4 块生命周期状态表（连接态 × 块形态 × 可操作性 × UI 操作集）——用户新增交互约束

> **用户交互约束（2026-08-26 补充，必须纳入实现）**：
> - **连接失败/断开** → 块**自动折叠** + **不可打开、不可编辑**；指示灯点击只显示「重连/删除」；块体呈禁用态；
> - **连接成功** → 块**自动展开** + **可任意开闭** + 内部组件**可编辑**；
> - **状态转换联动**：connect 成功→展开可编辑；disconnect/失败→折叠禁用；删除→卸载肢体移出网格。

**生命周期状态表（合并指示灯状态机）**：

| 连接态 | 块形态（自动） | 可操作性（body） | 指示灯菜单（UI 操作集） | 触发事件 |
|---|---|---|---|---|
| `unknown`（未装配/NullBlock） | 折叠 + 禁用态样式 | ❌ 不可开/不可编辑 | 「重试加载」 | 块创建（UI 加载失败兜底） |
| `connecting` | 保持当前形态（过渡态，禁止交互） | ⚠️ 过渡中禁用 | （无菜单，显示"连接中…"） | 首次连接 / 重连发起 |
| `connected` | **自动展开**；此后可任意开闭（折叠记忆 QSettings 生效） | ✅ 可开闭 + **可编辑**（黄绿两阶段提交） | 「断连」「删除」 | open / 重连成功回调 |
| `failed`（连接失败/命令错误） | **自动折叠** + 禁用态样式（灰底） | ❌ 不可开/不可编辑 | 「重连」「删除」 | open 失败 / set-get 错误标记 |
| `disconnected`（主动断连） | **自动折叠** + 禁用态样式 | ❌ 不可开/不可编辑 | 「重连」「删除」 | 断连操作 |
| `removed`（卸载） | **块移出网格**（占位清除、grid 重排） | — | — | 删除操作（§3.3） |

**状态转换联动规则（实现契约）**：
1. **connect 成功** → `block.set_expanded(True)` + `body.setEnabled(True)`——**自动展开仅限"运行中单块状态转换"**（如用户点「重连」后该块 failed→connected）：**v0.2-N1 批量例外**——首次装配 32 台批量连接成功、或批量重连成功时，**保持折叠、只更新灯色**（QSettings 记忆优先），避免整页刷屏、违背蓝图 #1"全折叠对齐"；
2. **disconnect / 失败** → `block.set_expanded(False)` + `body.setEnabled(False)` + 折叠箭头禁用（手动展开被拒）——自动折叠禁用；**折叠状态记忆（QSettings）仅在 connected 态生效**，failed/disconnected 强制折叠并覆盖记忆值；
3. **删除** → 卸载肢体移出网格（§3.3 五步卸载；LimbSpec 可被加号恢复）；**实验运行中（performMeasurement=True）删除被拒**（v0.2，§3.5 护栏）；
4. 手动展开尝试（点击折叠箭头）在 failed/disconnected 态**无效**（箭头禁用或点击被忽略），用户只能通过「重连」恢复 connected 后再次展开；
5. 块体禁用态呈现（**v0.2-N3 三分**）：body 整体 `setEnabled(False)` + header 样式按状态区分——failed=红底+错误摘要、disconnected=灰红+角标、unknown=灰+"未装配"文字；**点击禁用态块体 → 提示"请重连"**（QMessageBox/状态条，指向「重连」操作）；P1-4 常驻视觉反馈；
6. **指示灯轮询与折叠解耦（v0.2，评审 P3）**：折叠块**指示灯 2s 轮询常开**（只读 status 缓存，低成本，P1-1 状态源直驱不中断）；折叠暂停的是 **body 控件值刷新**（§4.2 规则 4）；
7. **failed 错误详情（v0.2-N2）**：header 常驻**截断错误摘要**（如 `ERR: <last_error[:40]>…`）+ 悬停 tooltip 显示**完整 last_error** + 展开态 body 顶部可选**只读详情区**（last_error 全文 + 最近命令）——失败信息不因折叠而丢失（P1-4）。

**状态图（连接态 × 块形态合并版）**：

```
                        connect 成功（自动展开+可编辑）
   ┌─────────────────┐ ────────────────────────► ┌─────────────────────────┐
   │ failed /        │                            │ connected               │
   │ disconnected    │ ◄──────────────────────── │ 可任意开闭；body 可编辑    │
   │ 自动折叠 + 禁用  │   disconnect / 失败        │ 折叠记忆 QSettings 生效    │
   │ 菜单:重连/删除    │   （自动折叠 + 禁用）       │ 菜单:断连/删除             │
   └───────┬─────────┘                            └────────────┬────────────┘
           │  重连（→connecting 过渡，禁用）                     │  断连
           │  删除 → removed（块移出网格）                       │  删除 → removed
           ▼                                                   ▼
        removed ◄──────────────────────────────────────────────┘
           （LimbSpec 保留，加号可恢复；恢复后从 unknown/connecting 重新走）
```

---

## 3. 热加载/卸载流程（加号 ↔ 删除）

### 3.1 加号加载流程（完整）

```
[+] 点击（设备页底部加号按钮）
  │
  ├─ ① 文件选择：QFileDialog.getOpenFileName(filter="Python (*.py)")
  │
  ├─ ② 语法校验：compile(open(f).read(), f, 'exec') → 失败弹"语法错误"（含行号），中止
  │
  ├─ ③ 模块加载（独立命名，不污染 sys.modules 常规名）：
  │     spec = importlib.util.spec_from_file_location(f"device_ui_{ts}", path)
  │     mod  = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
  │     → import 期副作用异常 → 弹错误，sys.modules 清理（del 该命名），中止
  │     → **v0.2（评审 P2）命名统一为 `_dynamic_{stem}_{hash(path)}`（gdb2 L411 同款）**，
  │       替换/删除时按同一命名 `del sys.modules[...]` 显式清理（§3.3/§3.4）
  │
  ├─ ④ 类校验：
  │     cls = getattr(mod, ui_class_name)            # 类存在
  │     issubclass(cls, DeviceUIBase)                # 继承基类（模板方法协议）
  │     → 任一失败弹"不是合法设备 UI 类"，中止
  │
  ├─ ⑤ 注册：
  │     key = cls.device_key or 文件名推断（须与 registry 设备名匹配，否则弹"设备名不匹配"）
  │     LIMB_BY_KEY[key] = LimbSpec(key, panel_module=f"...", panel_class=cls.__name__, ...)
  │     （key 已存在 → 替换 = 热更新语义，§3.4；**替换前先清理旧模块与旧块**）
  │
  ├─ ⑥ 建块：BlockFactory.create_block(spec, bridge) → DeviceBlock
  │
  └─ ⑦ UI 刷新：grid 重排（新增/替换该块，§4）；块内指示灯轮询启动
```

### 3.2 失败处理原则

- **任一步失败不破坏现有 UI**：新模块在 ⑤ 注册前不进入任何注册表；已建块失败 → 回滚（deleteLater + pop）。
- **NullBlock 兜底**：运行期 UI 类抛异常 → 块降级为 NullBlock（灰灯 + "UI 加载失败"），设备仍可通过总览表格访问（P3 退出路径）。

### 3.3 删除/卸载流程（与加载对称）

> ⚠️ **v0.2 前置（评审 P1）**：实验运行中（`performMeasurement=True`）删除菜单**禁用**（UI 层）；bridge 层 `detach_adapter` 有锁兜底（§3.5）。

```
「删除」菜单（仅实验空闲时可用）
  ├─ ① 快照：registry.collect()（参数，若有绑定）；记设备当前值
  ├─ ② bridge.detach_adapter(key)         # 新 API：标记 removed → adapter.shutdown() → 延迟清理（§3.5，非裸 pop）
  ├─ ③ block.body.disconnect_signals() + block.deleteLater()   # UI 两阶段拆除
  ├─ ④ LIMB_BY_KEY.pop(key)               # 注册表移除（恢复 = 加号重新加载）
  ├─ ⑤ **v0.2（评审 P2）：`del sys.modules[_dynamic_{stem}_{hash}]` 清理旧模块**（gdb2 unload L408-414 接入），
  │     并确认旧块 widget 无引用（deleteLater 后 grid 移除）
  └─ ⑥ grid 重排；指示灯轮询跳过该 key
```

### 3.4 热更新（替换加载）与 SLM 三坑对策（t18 §2.2/§4.3 移植）

| SLM 坑 | Controller 对策（v0.2 补充） |
|---|---|
| **模块缓存**（reload 只重载目标模块，依赖仍取 sys.modules 旧码） | `LimbSpec.depends` 依赖表：替换加载时先 `importlib.reload(每个依赖)` 再 reload 组件模块（SLM RELOAD_DEPENDENCIES L37-42 同款）；**独立命名模块另需显式 `del sys.modules[旧命名]`**（v0.2，防 ts 命名累积泄漏） |
| **引用持有**（旧对象残留） | `bridge._adapters.pop(key)`（带锁，§3.5）+ 块 `deleteLater()` + `LIMB_BY_KEY` 替换 + **旧模块 `sys.modules` 清理**（SLM L273-277/L319-322 同款 + gdb2 unload） |
| **UI 两阶段**（信号重复绑定） | 面板协议：`init_ui()` 每次返回新 widget；`disconnect_signals()` 必实现（可空）；构造只接收依赖不 import 兄弟（SLM L325-329 同款） |

### 3.5 桥接并发护栏（v0.2 新增，评审 P1——最严重项）

**背景**：`bridge/core.py` `_adapters` 是**无锁 dict**（L351）；实验线程（scheduler/executor）经 `get_bridge()` 单例大量调 `bridge.set`（ThreadRunExperiment16 L688-865 configInstru 全走它）；`_call_adapter_method`（L389-403）取 adapter 后执行 socket I/O。若运行时裸 pop `_adapters` → `_get_adapter` 抛 KeyError（L704-706）杀实验线程，或正在进行的 I/O 被 close 打断。

**护栏四件套（落进 bridge/core.py）**：

```python
# ① _adapters 加 RLock（现状 L351 无锁 dict）
self._lock = threading.RLock()
self._adapters: Dict[str, DevicePort] = {}
self._removed: set[str] = set()        # 已标记删除、待延迟清理

# ② set/get 对 removed/未装配设备返回错误态而非抛异常（t18 §4.4 fail-safe 合并）
def set(self, name, param, value, unit='', *, raise_on_error=True):
    with self._lock:
        if name in self._removed or name not in self._adapters:
            self.command_log.record(name, 'set', param, value, error='device removed')
            if raise_on_error:
                raise DeviceRemovedError(name)
            return False                 # 不抛：线程读状态继续（raise_on_error=False 路径）
        adapter = self._adapters[name]
    ...

# ③ detach_adapter = 标记 + 延迟清理（不立即 close 正在用的连接）
def detach_adapter(self, name):
    with self._lock:
        self._removed.add(name)
        adapter = self._adapters.pop(name, None)
    if adapter is not None:
        adapter.shutdown()               # 通知停止，不阻塞等待
    # 延迟清理：等实验空闲（performMeasurement=False）后再 close 连接

# ④ 实验运行中禁删（bridge 层兜底 + UI 层禁用菜单）
def is_locked(self, name):               # UI 查询：experiment running 或该设备正在被线程使用
    return self._experiment_active and name in self._in_use
```

**UI 层配合**：删除菜单在 `performMeasurement=True` 时置灰（§2.4 规则 3）；`bridge.is_locked(key)` 返回 True 时同样禁用。实验线程路径统一 `raise_on_error=False`（失败只标状态+记日志，线程继续或按策略跳过，t18 §4.4 同款）。

---

## 4. 多列排版方案（数据驱动，不硬编码位置）

### 4.1 布局结构

```
设备页（DevicePage）
├─ 顶部工具条：[网格/表格视图切换] [全部折叠/展开] [刷新] [状态计数]
├─ QScrollArea
│   └─ QGridLayout（自适应列数）
│       ├─ [块 BlueEOM] [块 RedEOM] [块 MWGenerator_1] ...
│       └─ [块 ...] （设备顺序 = LIMB_SPECS 注册序 = registry 定义序）
└─ 底部：[＋ 加载设备 UI 文件]（加号按钮，固定底栏）
```

### 4.2 数据驱动规则

1. **顺序不写死**：块列表 = `LIMB_SPECS`（从 `load_specs()` 生成，顺序=instrument_registry.json 定义序；`hidden=True` 过滤，v0.2）；新增设备/加载设备只需改注册表，布局自动重排。
2. **列数自适应**：块定宽（min 320px）；`cols = max(1, scroll_width // (320 + spacing))`，`resizeEvent` 时重算并重排（QGridLayout 清除重建，块对象复用不重建）。
3. **折叠状态记忆**：`QSettings("Controller", "DevicePage")` 存 `fold/{key}`（bool）；"全部折叠/展开"批量写。
4. **统一尺寸对齐**：展开态块 = 定宽 + 内容自适应高；**折叠态 = 统一 28px header 高**（body 隐藏）→ 全部折叠后行内对齐（用户蓝图 #1）。grid 单元格 Stretch 让块填满格宽。
5. **v0.2（评审 P3）双节奏刷新**：**指示灯轮询 2s 常开**（折叠/展开都做，只读 status 缓存，P1-1 状态源直驱不中断）；**body 控件值回读刷新仅展开块做**（折叠时暂停——避免 32 块 × 真机回读打爆）。

### 4.3 折叠/展开语义

- header 点击折叠箭头或块标题 → toggle body（QScrollArea 内块高度变化，自动滚动跟随）。
- 展开时若有未提交参数（黄态）→ 折叠前提示或强制提交/丢弃（SLM CollapseBox 思想，t1 §3.2 高亮协议可扩展）。

---

## 5. 模板方法模式（DeviceUIBase）

### 5.1 基类设计

```python
# gui/deviceblock/ui_base.py
class DeviceUIBase(QWidget):
    """设备 UI 基类：模板方法模式。
    子类三种用法（v0.2 澄清，评审 P5）：
      A. 不覆写 → 模板默认面板（spec 驱动参数表 + 最近命令 + UI 文件名）
      B. 覆写 build_custom() → 自定义控件（返回 QWidget；返回 None 则用模板）
      C. 覆写 build_entire_widget() → 完全自定义（绕过模板；**必须自行处理 footer 或显式声明
         skip_footer=True**——build_body 是模板方法（final 语义），保证 footer 必现）
    """
    device_key: str = ""          # 子类声明绑定的设备名（须与 registry 一致）
    skip_footer: bool = False     # v0.2：仅 build_entire_widget 完全自定义时置 True

    def __init__(self, bridge, spec, parent=None):
        # 只接收依赖（bridge/spec），不 import 兄弟 UI —— 热更新前提（t18 §2.4）
        ...

    # ── 模板方法（框架调用，子类不覆写；final 语义，保证 footer 必现）──
    def build_body(self):
        if self.skip_footer or self._uses_entire():
            self._body_widget = self.build_entire_widget()
        else:
            custom = self.build_custom()
            self._body_widget = custom if custom is not None else self.build_default()
        if not self.skip_footer:
            self._build_footer()                   # 最近命令 + UI 文件名（§5.3）

    # ── 覆写点（子类按需覆写）──
    def build_custom(self):  # -> QWidget | None   # 返回自定义控件；None=用模板
        return None
    def build_default(self): # -> QWidget          # 模板默认：spec 参数表（可整体替换）
        return TemplateParamPanel(self._bridge, self._spec, self).widget()
    def build_entire_widget(self): # -> QWidget    # v0.2：完全自定义入口（放弃模板含 footer，须自管）
        return self.build_default()
    def on_device_state(self, state): ...          # 状态变化钩子（指示灯/面板联动）
    def disconnect_signals(self): ...              # 热更新/卸载前撤销主干信号（可空）
    def shutdown(self): ...                        # 释放定时器/子线程（可空）
```

### 5.2 模板默认面板（TemplateParamPanel = spec 参数表）

- **参数清单**：从 `DeviceSpec`（`_PARAM_META`/`CANONICAL_PARAMS` 演进，t5 适配器版 §1）生成行——`f'{device}.{param}'` 全名。
- **控件选型**（复用 t1 移植的 param_widgets）：float→scientific lineedit、枚举→combobox、bool→checkbox、其余→lineedit；两阶段提交黄绿（registry 移植，A 稿 §3）。
- **布局**：`参数名 | 值控件 | 单位 | 状态灯` 行；ScrollableParamGroup 思想（t1 §1.3，visible_rows 折叠长参数表）。
- **v0.2（评审 P9）kind 适配**：`LimbSpec.kind='matrix'`（DG535×2 的 delay×8+ref+trigger、电极 8 控制点、NI_DAQ 24DO/8AO）**默认走自定义 UI**（8ch 表格/矩阵），不套模板参数表（避免 320px 块内 10+ 行撑爆）；`kind='custom'`（PulseStreamer 序列编辑器、VSG 波形）同样自定义。
- **提交语义**：面板级「提交/回滚」（A 稿 §3.3 提交原子=设备面板，与块边界一致）。

### 5.3 模板 footer（用户蓝图 #6）

```
┌──────────────────────────────┐
│ 最近命令: SET BlueEOM freq OK │ ← bridge.command_log() 过滤该设备最后一条（复用 DeviceWindow"最近命令"概念，device_window.py L257）
│ UI: gui/deviceblock/ui_blueeom.py │ ← self.__class__.__module__（热加载后自动更新）
└──────────────────────────────┘
```

---

## 6. AWG/VSG 例外设计（用户蓝图 #7 例外）

| 设备 | 旧版行为（t2 §6/§7） | 设备页处理 |
|---|---|---|
| AWG（8 子窗口） | 独立窗口（`parentGUI=self` 打开，不在 tab 内占位） | **启动器块**：`LimbSpec.special=True` → 块显示设备名+状态灯+「打开窗口」按钮；展开=主参快捷行（freq/power/波形类型）+「打开完整窗口」；真正编辑仍在独立窗口（P3 退出路径） |
| VSG（3 型号） | 独立窗口（`parent=self, tab=self.tab_VSG` 占位） | 同 AWG：启动器块 + 独立窗口按钮；IQ 预览可内嵌块展开区（P2-5）；**v0.2（评审 D3）`VSG_KSWVSG02`（legacy 备选）设 `LimbSpec.hidden=True`，显示策略与 t8 决策同步**（t8 裁定显示则去掉 hidden） |
| 其他 30 台 | 表格/面板 | 标准块（模板 or 自定义 UI）；**v0.2（评审 D1）`AWG_electrodes` = 1 块（registry 32 条 → 32 块），body 内 8 电极矩阵/热力图（`matrix_of=8`），勿拆 8 块** |

**特殊块实现**：`SpecialLauncherBlock(DeviceBlock)` 覆写 header 右侧（加「打开窗口」按钮）+ body 默认=快捷参数 + 窗口启动按钮；窗口类仍从 `gui/registry.py` WINDOWS 取（get_window 工厂复用）。

---

## 7. 与旧版兼容（P3）

| P3 红线 | 落实 |
|---|---|
| P3-1 设备名原样 | 块标题 = registry 设备名（`BlueEOM`/`V000` 一字不改）；UI 类 `device_key` 必须匹配 |
| P3-2 组织顺序 | 块顺序 = registry 定义序（= configInstru 序，t5 §3 结论 4 的仪器页顺序原则延伸到设备页）；模板参数行顺序 = spec 参数序 |
| P3-3 默认值继承 | 模板面板默认值读 spec 默认（不改工程合理值） |
| P3-5 渐进迁移/退出路径 | ① 表格视图保留（DeviceWindow 复用，网格/表格切换）② AWG/VSG 独立窗口保留 ③ NullBlock 兜底不阻塞其他设备 |
| **v0.2 设备粒度（评审 D1/D2）** | ① **AWG_electrodes = 1 块**（registry 32 条 = 32 块），body 内 8 电极矩阵（`matrix_of=8`），勿拆 8 块；② **Vx/Vy/Vz 双身份**：跟随 registry 建 `AWG_Vx/Vy/Vz` 三块（P3-1 设备名原样），**物理归属挂起**——`bridge/_migrate.py` L67-69 的 Vx→V100 电极映射与 registry 独立设备冲突（t14 P1 同项），标注"待 bridge 确认"，不阻塞 P1-P2 |
| 顶部操作区 | 不动（Write/Start/Stop 等，A 稿 §1.1） |

---

## 8. 实施分期（每期可独立验收）

| Phase | 内容 | 交付 | 验收门禁 |
|---|---|---|---|
| **P1 块容器 + 模板** | DeviceBlock/DeviceUIBase/TemplateParamPanel + 数据驱动多列网格 + 折叠记忆 + footer（最近命令/UI 文件名） | 32 台全块展示，模板面板可编辑（黄绿提交复用 P1 移植的 registry） | 全部折叠后块行内对齐（**加 32 块全折叠像素级对齐截图验收**，评审 §6）；展开显示参数表；网格/表格切换可用 |
| **P2 热加载** | **前置子步骤（v0.2，评审 P7）：`_AdapterFactory` 数据驱动改造**（_REGISTRY 硬编码 L720+ → LimbSpec 生成，否则 attach_adapter 无装配依据）+ LimbSpec 注册表 + BlockFactory + 加号流程（校验/加载/注册/建块/刷新）+ 删除/卸载 + SLM 三坑对策 + **sys.modules 清理（v0.2）** | 加号加载一个示例自定义 UI 类生效；删除卸载干净（bridge._adapters/注册表/UI/sys.modules 均无残留） | 加载→修改代码→替换加载→新 UI 生效；错误文件加载被拒且 UI 无损；**替换/删除后断言 sys.modules 无旧模块残留**（评审 §6） |
| **P3 指示灯与操作** | IndicatorButton 状态机 + 断连/重连/删除菜单 + bridge.attach/detach/reconnect 新 API + **并发护栏（§3.5：RLock/延迟清理/fail-safe）** + 双节奏刷新（指示灯 2s 常开、body 仅展开刷新） + 块形态联动（§2.4） | 灯色直驱 bridge.status 缓存；断连/重连/删除全路径 | sim 下模拟断连→灯红+**块自动折叠禁用**→重连→灯绿+**块自动展开可编辑**；删除后加号可恢复；**①实验运行中删除被拒（菜单置灰 + bridge 锁兜底）②断开后 set 返回错误态不崩线程**（v0.2 评审 §6 补 2 条门禁） |
| **P4 排版打磨** | 自适应列数 + AWG/VSG 启动器块（含 hidden 过滤）+ sim 边界（NullBlock）+ 性能 | 宽屏多列、窄屏单列；AWG/VSG 独立窗口入口；VSG legacy 按 t8 决策显隐 | 拉伸窗口列数自适应；特殊块打开独立窗口正常；**折叠块指示灯仍更新、body 不刷新**（v0.2 评审 §6 性能断言） |

---

## 9. 给 or-stealth 评审的接口

| 评审点 | 关注问题 |
|---|---|
| 模板方法模式边界 | build_custom/build_default/build_entire_widget（v0.2）覆写约定是否够用；自定义 UI 需要哪些额外钩子（on_device_state/构建期校验） |
| 热加载安全 | importlib 方案 vs 子进程方案（t18 §2.5 结论：同进程 reload 够用）；恶意/损坏文件的拒绝路径是否完整；sys.modules 清理（§3.3/§3.4） |
| bridge 并发护栏（§3.5 v0.2） | RLock + detach 延迟清理 + 实验运行中禁删 + set 对 removed 返回错误态——是否覆盖实验线程全部访问路径；`raise_on_error=False` 与现有 `_call_adapter_method` re-raise 语义的兼容 |
| 状态机语义 | failed vs disconnected 的区分（v0.2 加 last_error tooltip/灰红角标）是否必要；断连后实验线程行为（t18 §4.4 fail-safe 联动） |
| 块形态联动（§2.4） | v0.2 已按 P6/N1 改为"仅运行中单块状态转换时自动展开、首次装配/批量连接保持折叠只更新灯色"——是否解决刷屏问题；failed 折叠隐藏错误详情已按 N2 用 header 截断摘要+tooltip+只读详情区解决；禁用态三分（N3）与"点击块体提示请重连"的交互是否自然 |
| P3 平衡 | 设备页网格 vs 旧 Devices 表格并存是否冗余；AWG/VSG 启动器块 vs 独立窗口的交互负担；hidden 过滤（VSG legacy）与 t8 决策同步 |
| 性能 | v0.2 双节奏已定：指示灯 2s 轮询常开（只读 status 缓存）、body 仅展开刷新——32 块开销是否可接受；缓存语义（§2.1 P4）下真机查询频次 |

---

## 引用索引

| 事实 | 位置 |
|---|---|
| DeviceBridge assemble/status/command_log/_get_adapter | `bridge/core.py` L364-383/L633/L655/L701 |
| _AdapterFactory._REGISTRY 硬编码登记 | `bridge/core.py` L153-234, L720+ |
| DeviceWindow 表格/2s 轮询/最近命令 | `gui/device_window.py` L33-134, L257 |
| DevicePanel 参数表/Set-Get 按钮 | `gui/device_panel.py` L87-138, L342-468 |
| BaseWindow 约定 | `gui/base.py` L36-86 |
| gui/registry.py WINDOWS/get_window | `gui/registry.py` L63-139 |
| SLM 热更新五步闭环 | `SLM/SLM1.0.py` L252-313（t18 §2.2） |
| SLM 三坑（依赖表/引用/两阶段） | t18 §2.3/§4.3（RELOAD_DEPENDENCIES L37-42） |
| 肢体注册表建议（LimbSpec） | `docs/study_slm_torso_limbs.md` §4.2 |
| 设备参数分类 v0.2 | `docs/gui_device_parameter_scale.md` §2-§4 |
| 参数控件移植（param_widgets） | `docs/gui_slm_dependency_audit.md` §2.3/§4 |
| AWG/VSG 独立窗口习惯 | `docs/gui_legacy_inventory.md` §6/§7 |
| sim Null Object 兜底 | `main/ControlExp_v20.py` L680-690（t2） |

*本稿为架构设计文档，未修改任何源代码。*
