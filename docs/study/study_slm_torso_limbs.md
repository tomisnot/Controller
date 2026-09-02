# SLM 躯干/肢体与热更新架构研读（Q4 学习）

> 任务：t18（s4）——研读 SLM 的"躯干/肢体"设想实现，为 Controller 设计"肢体与躯干"分层提供学习材料
> 研读人：chenlab-flash2-v2（设备参数分析师）
> 研读对象：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\SLM`
> 状态：只读研读，未改任何代码
> 用户设想原文："时序、状态管理、数据管理是躯干，一堆设备是肢体；设备的代码没写对或设备坏了，都不让躯干直接崩溃；支持不停机热更新——修改肢体代码后可重新加载那部分代码。"

---

## 0. 结论速览（TL;DR）

1. **SLM 确实实现了躯干/肢体架构**：躯干 = `SLM1.0.py` 的 SLMGui（registry/pipeline/conn_mgr 主干服务）；肢体 = `src/components/*.py`（8 个面板/Stage 模块）；两者通过 **InstallContext DI 协议 + PANEL_SPECS 注册表** 解耦。
2. **热更新是真的、可用的**：`SLMGui.reload_component(key)`（SLM1.0.py L252-313）实现"**快照 → 卸载 → importlib.reload → 重装 → 恢复**"五步闭环，配 `HotReloadDialog` 一键触发。用的是 **importlib.reload + 模块依赖刷新**，不是子进程/插件进程。
3. **崩溃隔离是"报告 + 上抛"而非完全隔离**：pipeline.run() 每 Stage 执行 try/except → 状态条标 `error:<stage>` → **re-raise**（SLM1.0.py 管线 L345-350）。真正"不让躯干崩"靠的是 Controller 侧已有更强的黑盒：`_call_adapter_method` log+re-raise、`open_all` 逐设备 try（bridge/core.py L389-403/L487-493）。
4. **对 Controller 的启示**：Controller 已有 60-70% 的躯干/肢体骨架（adapter 黑盒、bridge 单例、DeviceSpec、GUI 窗口工厂、适配器工厂），**缺的是**：①数据驱动的肢体注册表（现适配器工厂是硬编码 import 列表）；②热更新机制（reload_component + 依赖刷新）；③面板可重建协议（init_ui 两阶段 + disconnect_signals）。
5. **importlib.reload 三大坑**（SLM 已在代码里踩过并解决）：模块缓存（sys.modules 旧代码）、依赖模块需一并 reload（RELOAD_DEPENDENCIES）、旧对象引用必须释放（pop/delattr/deleteLater）。

---

## 1. SLM 躯干/肢体架构

### 1.1 躯干（主干）— SLM1.0.py 的 SLMGui

躯干 = 主窗口 + 三个主干服务对象，全部在 `SLMGui._init_pipeline()`（L195-227）创建：

| 躯干服务 | 类型 | 职责 | 位置 |
|---|---|---|---|
| `self.registry` | `ParamRegistry` | **状态管理**：参数两阶段提交（黄/绿）、collect/load 快照 | L198 |
| `self.pipeline` | `SLMPipeline` | **数据管理**：Stage 链式管线、PipelineData、run() | L199 |
| `self.conn_mgr` | `ConnectionManager` | 外部通信（消息/连接状态） | L219-221 |
| `self._status_bar` | `PipelineStatusBar` | 管线状态条（stage 灯） | L224-227 |

**时序管理在 SLM 中是"管线顺序"**：`pipeline._stages` 有序列表 = 处理链（TrapTransform → CGH → CorrectionStack → Quantize → SLMOutput），`_entry_for` 决定入口（pipeline.py L318-324）。

### 1.2 肢体（组件）— src/components/*.py

8 个肢体模块，每个自包含、**不得 import 兄弟组件**（panel_registry.py L5-6 明令）：

| key | 模块 | kind | 挂载点 | 职责 |
|---|---|---|---|---|
| trap_stage | trap_panel.py | stage | —（纯逻辑） | Trap 坐标变换 |
| cgh | cgh_panel.py | panel | console_tab | CGH 计算 + 面板 |
| basic | basic_control.py | panel | console_tab | 基础控制（provides correction_stages） |
| correction | correction_panel.py | panel | console_tab | 校正（consumes correction_stages） |
| quantize | slm_output.py | stage | — | 量化 |
| slm_out_stage | slm_output.py | stage | — | SLM 输出 |
| equal | equalization.py | panel | console_tab | 均衡 |
| slm_panel | slm_output.py | panel | console_tab | SLM 输出面板 |

### 1.3 连接协议 — component_protocol.py（28 行）

```python
@dataclass
class InstallContext:          # 主干注入给 install() 的依赖集合
    app: object                # 主窗口（SLMGui）
    param: object              # 设备参数模块
    registry: object           # ParamRegistry
    pipeline: object           # SLMPipeline
    slm: object = None         # SLM 驱动
    splitter: object = None    # 主分割器
```

- **每个肢体模块暴露 `install(ctx)`（或 `install_xxx(ctx)`）**，签名统一，接收 InstallContext（DI 注入），返回面板/Stage 对象。
- **安装职责（创建 + 管线接入 + 参数注册 + 挂到 app）归属组件自身**（component_protocol.py L7）。
- **组件间装配（provides/consumes）由主干编排**（选项 B：主干装配，组件完全解耦，L8-9）。

### 1.4 注册表 — panel_registry.py（60 行）

```python
@dataclass(frozen=True)
class PanelSpec:               # 纯元数据，不含创建逻辑
    key: str                   # 'cgh' / 'basic' / 'trap_stage' ...
    module: str                # 模块路径（热更新 reload 目标）
    kind: str                  # 'panel'（有UI）| 'stage'（纯逻辑）
    mount: str | None          # 挂载点：CONSOLE_TAB / LEFT_PANEL / None
    stages: tuple = ()         # 该组件新增到 pipeline 的 stage 名（卸载/重装用）
    installer: str = 'install' # 模块内安装函数名
    provides: tuple = ()       # 提供的装配名
    consumes: tuple = ()       # 消费的装配名
```

- `PANEL_SPECS` 有序列表（**安装顺序 = 列表顺序 = 管线阶段顺序**，L39-55）。
- `PANEL_BY_KEY` 索引（L57）、`CONSOLE_ORDER` UI 挂载顺序（L60）。
- 注册表是**热更新的元数据来源**：每条记录模块路径、组件类型、挂载点、stage 名，据此"卸载 → reload → 重装 → 恢复参数"（L8-9）。

### 1.5 装配流程 — _init_pipeline（L201-216）

```python
ctx = InstallContext(app=self, param=self.param, registry=self.registry,
                     pipeline=self.pipeline, slm=..., splitter=self.splitter)
for spec in PANEL_SPECS:                              # 数据驱动，主干无硬编码
    module = importlib.import_module(spec.module)     # 惰性导入
    obj = getattr(module, spec.installer)(ctx)        # 调 install(ctx)
    self._components[spec.key] = obj                  # 记录
    setattr(self, attr, obj)                          # 挂到 self（如 self.trap_panel）
self._assemble()                                      # provides/consumes 装配
```

`_assemble()`（L229-247）：遍历 consumes 的组件，找 provides 的 provider，把 `provider.pipeline_stages` 注入 `consumer.accept_stages()`——组件零硬编码依赖。

### 1.6 肢体如何声明自己（以 trap_panel 与 correction_panel 为例）

**纯逻辑 Stage（trap_panel.py L981-985）**：
```python
def install_trap_stage(ctx):
    """安装 TrapTransformStage（纯逻辑）：创建 + 管线接入 + 注册。"""
    stage = TrapTransformStage()          # Stage 子类，_param_specs 声明参数
    ctx.pipeline.add(stage)               # 接管线（数据管理躯干）
    ctx.registry.register('主控页', stage) # 注册参数（状态管理躯干）
    return stage
```
Stage 的 `_param_specs`（L368-379）用 `ParamSpec` 声明 10 个参数（类型/默认值/单位/options）——**参数清单声明式**，registry 据此生成控件与提交。

**UI 面板（correction_panel.py L535-546）**：
```python
def install(ctx):
    panel = CorrectionPanel(ctx.param, ctx.app.SLM_NAME, ctx.registry, splitter=ctx.splitter)
    ctx.pipeline.add(panel.correction_stack)
    hs = panel.get('Hamamatsu'); hs.load_for_wavelength()
    return panel
```
- 构造时只接收依赖（param/registry/splitter），不 import 兄弟（L384-391）。
- `_create_stages` 内 `self.registry.register('主控页', stage)`（L402）——参数注册在构造期完成。
- `init_ui()`（L418）每次调用返回**新 widget**（QGroupBox），UI 挂载由主干做（两阶段）。
- `accept_stages(stages)`（L405-408）同名替换——**支持热更新重建**的装配口。
- equalization.py L115-122 提供 `disconnect_signals()`——热更新重建前撤销对主干信号的连接。

---

## 2. 热更新机制

### 2.1 入口与 UI

- 主窗口「开发」按钮（devBtn）→ `_open_hot_reload_dialog()`（SLM1.0.py L505-514）→ `HotReloadDialog(app).exec_()`。
- 对话框（hot_reload_dialog.py）：列出 `PANEL_SPECS`（key + module），选中 → 「更新」→ `app.reload_component(key)`（L46-51）。

### 2.2 核心：reload_component（SLM1.0.py L252-313）

**五步闭环：快照 → 卸载 → reload → 重装 → 恢复**

```python
def reload_component(self, key: str):
    """热更新单个组件：保存状态 → 卸载 → reload 模块 → 重装 → 恢复状态。"""
    snapshot = self.registry.collect()                     # ① 快照：参数
    data = self.pipeline.data.copy() if ... else None     # ① 快照：数据

    # ① 卸载
    old_idx = {}
    for name in spec.stages:
        old_idx[name] = self.pipeline.index(name)          # 记 stage 位置
        self.pipeline.remove(name)                         # 卸管线 stage
    self._unmount_ui(key)                                  # 卸 UI（disconnect_signals + deleteLater）
    self._components.pop(key, None)                        # 释放对象引用
    delattr(self, attr)                                    # 释放 self.xxx

    # ② reload 模块（新代码生效）
    for dep in RELOAD_DEPENDENCIES.get(key, ()):           # 先刷依赖模块
        importlib.reload(importlib.import_module(dep))
    importlib.reload(importlib.import_module(spec.module)) # 再刷组件本体

    # ③ 重装组件（install 协议）+ 恢复 stage 位置 + 重挂 UI
    obj = getattr(module, spec.installer)(ctx)             # 重新 install(ctx)
    for name, idx in old_idx.items():                      # 恢复 stage 原位置
        self.pipeline.insert(min(idx, len(...)), st)
    self._assemble()                                       # 重新装配
    self._rebuild_console_order()                          # 重挂 console UI

    # ④ 恢复状态
    self.registry.load(snapshot)                           # 参数恢复（无假触摸）
    self.pipeline.set_data(data)                           # 数据恢复
    self.refresh_display()
```

### 2.3 依赖刷新 — RELOAD_DEPENDENCIES（L37-42）

```python
# 组件模块 importlib.reload 只会重载组件本身，其 import 的 service 模块仍从
# sys.modules 取旧代码，导致新旧混合（如 cgh_panel 新 + cgh_engine 旧 → 维度不一致报错）。
RELOAD_DEPENDENCIES = { 'cgh': ('service.cgh_engine',) }
```

**这是 importlib.reload 的经典坑**：reload(组件) 不会递归 reload 它 import 的依赖；依赖模块从 sys.modules 拿旧代码 → 新旧混合。SLM 用显式依赖表解决。

### 2.4 热更新的前提约定（panel_registry.py L11-16 / component_protocol.py L11-15）

1. **可重放 = 可重建**：`init_ui()` 每次返回新 widget（UI 挂载两阶段，主干做）。
2. **组件构造只接收依赖**（param/registry/pipeline），不 import 兄弟组件。
3. **主干 signal 连接必须可撤销**：`disconnect_signals()`（equalization L122）。
4. **stage 同名替换**：`add_or_replace`/`accept_stages` 支持重建（correction_panel L56/L406）。
5. **主干不动**：reload 只动注册表中的肢体；registry/pipeline 对象/硬件连接保持（L255 注释）。

### 2.5 技术选型结论

- **不是**子进程/插件进程/动态库——是 **importlib.reload + 模块依赖刷新 + 对象重建**。
- 局限：同进程内 reload，新代码必须语法正确（reload 失败会抛异常留在旧模块）；无法隔离"import 时副作用"；跨模块引用（如其他模块 `from components.cgh_panel import X` 持有的旧对象）需依赖表处理。
- 优点：零进程/通信开销，UI 状态（registry 参数）天然共享，恢复即时。

---

## 3. 崩溃隔离

### 3.1 SLM 管线内：try/except + 状态条标记 + re-raise（pipeline.py L345-350）

```python
try:
    self._data = stage(self._data)
except Exception:
    if self._on_stage:
        self._on_stage('error:' + stage.name)   # 状态条标红该 stage
    raise                                        # 上抛（不吞）
```

SLM 的隔离哲学是**"报告 + 上抛"**：错误定位到具体 stage（状态条），但不吞异常——因为 SLM 管线是单线程串行数据流，stage 失败意味着数据不可继续，上抛让调用方（GUI 事件处理器）处理。

### 3.2 Controller 侧已有更强的隔离（关键参考）

**bridge/core.py 的适配器调用边界**：
- `_call_adapter_method`（L389-403）：调用 adapter 方法，**捕获异常 → 记录 NormalizedCommand（含原始 SCPI）→ re-raise**——命令留痕 + 错误可追溯。
- `open_all`（L487-493）：**逐设备 try**，单个 adapter.open 失败只 WARNING 不中断其他设备。
- `DeviceBridge.set/get`（L526-568）：走 `_call_adapter_method`，失败 re-raise 到 GUI 调用方。
- 适配器黑盒：`DevicePort` ABC（ports.py）+ `_AdapterFactory`（core.py L153-234）——未知适配器用 `_NullAdapter` 兜底（L194），不崩。
- 电极逐设备隔离（device_inventory C7）：`_write_electrodes` 循环内 try/except——单个电极失败不影响其余（设计哲学）。

### 3.3 对"不让躯干崩"的完整答案

| 层 | 机制 | 现状 |
|---|---|---|
| 适配器调用 | `_call_adapter_method` log + re-raise | ✅ Controller 已有 |
| 批量打开 | `open_all` 逐设备 try | ✅ Controller 已有 |
| 未知适配器 | `_NullAdapter` 兜底 | ✅ Controller 已有 |
| 线程主循环 | scheduler/executor 对 adapter 调用的异常边界 | ⚠️ 需确认（见 §4.4） |
| GUI 事件 | 面板内 try/except 显示错误，不崩主窗口 | ⚠️ 部分（QInputDialog 流程有） |

---

## 4. 对 Controller 的启示：肢体与躯干分层设计

### 4.1 分层映射（Controller 现状）

| 躯干（不动/少动） | 现有实现 | 职责 |
|---|---|---|
| bridge 核心 | `bridge/core.py` DeviceBridge、`bridge/connection.py` ConnectionManager 单例、`bridge/spec.py` DeviceSpec | 设备访问唯一通道（黑盒纪律） |
| 线程引擎 | `experiment/scheduler.py` + `executor.py` | 时序（SuperLoop/迭代） |
| 状态管理 | （待移植 SLM registry）→ `gui/param_registry.py` | 参数两阶段提交 + 快照 |
| 数据管理 | `sim/PyDAQmx_fake.TimelineRecorder` + 会话存档 | timeline/参数快照 |

| 肢体（可热更） | 现有实现 | 职责 |
|---|---|---|
| 设备适配器 | `devices/adapters/*.py`（10 个模块，~30 个类） | 单设备协议（set/get/upload/trigger） |
| 设备面板 | `gui/device_panel.py` + `gui/windows/*` + `gui/dao/*` | 单设备/单族 UI |
| 设备规格 | `sim/instrument_registry.json` → DeviceSpec | 静态元数据（数据驱动） |

### 4.2 肢体如何声明注册（新增设计）

**现状缺口**：Controller 的适配器装配是**硬编码 import 列表**（core.py L723-810 手写 `_AdapterFactory._REGISTRY` 登记 ~20 个类），不是数据驱动注册表；GUI 窗口有 `gui/registry.py` WINDOWS 字典（L63-99）+ get_window 工厂（L108-139，**已是 importlib 惰性导入 + _cache**），但无 installer/卸载语义。

**建议新增**（仿 SLM PanelSpec）：

```python
# bridge/limb_registry.py（新增，~60 行）
@dataclass(frozen=True)
class LimbSpec:
    key: str                # 设备逻辑名，= registry 名称（'BlueEOM'）
    adapter_module: str     # 'devices.adapters.eom'
    adapter_class: str      # 'BlueEOMAdapter'
    panel_module: str | None   # 'gui.device_panel'（None=无面板，纯后端）
    panel_class: str | None
    depends: tuple = ()     # 依赖模块（热更新一并 reload）

LIMB_SPECS = [...]          # 从 instrument_registry.json 生成（driver/engine_name 驱动）
LIMB_BY_KEY = {s.key: s for s in LIMB_SPECS}
```

- 数据源 = `sim/instrument_registry.json`（已有 engine_name/driver/cmd_table），**注册表与 DeviceSpec 同源**，不再手写 import 列表。
- 装配：主干遍历 LIMB_SPECS → `import_module(adapter_module)` → `getattr(adapter_class)` → `_AdapterFactory.create(spec)`（复用现有工厂）→ `DeviceBridge.attach(name, adapter)`。
- 面板装配：`gui/registry.py` get_window 已有惰性工厂，补 installer 语义即可。

### 4.3 热加载（importlib.reload 移植，含三大坑对策）

**移植 SLM 五步闭环到 Controller**：

```python
# bridge/hot_reload.py（新增）
def reload_limb(bridge, key):
    # ① 快照：registry.collect()（参数）+ timeline 数据（如有）
    # ② 卸载：bridge.detach_adapter(key) + 面板 disconnect_signals + deleteLater
    # ③ 刷新依赖：for dep in LIMB_BY_KEY[key].depends: importlib.reload(...)
    #    importlib.reload(adapter_module)；若面板同模块一并 reload
    # ④ 重装：_AdapterFactory.create(spec) → bridge.attach(key, adapter)
    #    → 面板 init_ui() 重建（两阶段挂载）
    # ⑤ 恢复：registry.load(snapshot)
```

**三大坑（SLM 已踩，Controller 直接抄对策）**：
1. **模块缓存**：`importlib.reload` 只重载目标模块，其 import 的兄弟/依赖模块仍从 `sys.modules` 取旧代码 → 必须维护**依赖表**（SLM RELOAD_DEPENDENCIES 同款），reload 组件前先刷依赖。
2. **引用持有**：旧对象必须释放——`bridge._adapters.pop(key)`、面板从 `_components`/`self.xxx` 移除、Qt widget `deleteLater()`（SLM L273-277/L319-322）。
3. **UI 重建**：面板必须**两阶段**（构造 = 依赖注入；`init_ui()` = 每次返回新 widget），且**信号连接可撤销**（`disconnect_signals()` 协议，SLM L325-329）——否则热更新后信号重复绑定（equalization L115 注释原话）。

**面板侧需要新增的约定**（SLM 协议抄入 Controller 文档）：
- 面板类实现 `init_ui()`（返回新 widget）+ `disconnect_signals()`（可空实现）。
- 面板构造只接收依赖（bridge/registry），不 import 兄弟面板。
- 设备面板若持有 stage/定时器，提供 `shutdown()` 清理。

### 4.4 崩溃隔离设计（适配器异常 → 状态标记，不传播到线程主循环）

**现状**：`_call_adapter_method` log + re-raise；`open_all` 逐设备 try。**缺口**：set/get 失败会 re-raise 到调用方——GUI 事件处理器还好（Qt 会捕获），但**线程主循环（scheduler/executor）若直接调 bridge.set，异常会杀死实验线程**。

**建议新增**：

```python
# bridge/core.py 强化：DeviceBridge.set 增加 fail-safe 模式
def set(self, name, param, value, unit='', *, raise_on_error=True):
    adapter = self._get_adapter(name)
    try:
        adapter.set(param, value, unit)
        return True
    except Exception as e:
        self.command_log.record(name, 'set', param, value, error=str(e))  # 留痕
        self._mark_error(name, str(e))        # 状态标记（DeviceStatus.error）
        if raise_on_error:
            raise
        return False                          # 不抛：调用方读状态
```

- **线程引擎路径**：scheduler/executor 调 `bridge.set(..., raise_on_error=False)` → 失败只标状态 + 记日志，实验线程继续（或按用户策略跳过该设备）。
- **GUI 路径**：保留 raise_on_error=True，面板 catch 后显示红态（SLM 两阶段提交红态已有设计，gui_proposal_A §3.3）。
- **设备坏了 = 状态标记**：DeviceStatus（connected/error）→ 状态灯直驱（P1-1 红线已有），GUI 不崩、其他设备不受影响。

---

## 5. 现在已有 vs 要新增（明确清单）

### ✅ 已有（Controller 现架构）

| 能力 | 位置 | 说明 |
|---|---|---|
| 适配器黑盒 | `devices/adapters/*.py` + `bridge/ports.py` DevicePort ABC | 单设备协议封装 |
| bridge 单例 | `bridge/connection.py` `get_manager()`（L582-592） | 进程内唯一 ConnectionManager |
| DeviceSpec 数据驱动 | `bridge/spec.py` load_specs（L183-213） | 从 instrument_registry.json 加载 |
| 适配器工厂 | `bridge/core.py` `_AdapterFactory`（L153-234） | spec 驱动装配 + _NullAdapter 兜底 |
| GUI 窗口工厂 | `gui/registry.py` get_window（L108-139） | importlib 惰性导入 + _cache |
| 连接/异常基础 | `core.py` _call_adapter_method（L389-403）、open_all（L487-493） | log+re-raise、逐设备 try |
| 命令日志 | `core.py` NormalizedCommand/command_log | 命令留痕 |

### 🆕 要新增（按优先级）

| 新增项 | 建议形态 | 优先级 |
|---|---|---|
| **肢体注册表**（数据驱动） | `bridge/limb_registry.py` LimbSpec，从 instrument_registry.json 生成，替代 core.py L723-810 硬编码 import 列表 | P1（热更新前置） |
| **热更新机制** | `bridge/hot_reload.py` reload_limb（五步闭环）+ 依赖表 + 面板可重建协议（init_ui/disconnect_signals） | P1 |
| **热更新 UI** | 对话框（仿 SLM HotReloadDialog），列肢体清单一键 reload | P2 |
| **线程引擎 fail-safe** | `DeviceBridge.set/get(..., raise_on_error=False)` + DeviceStatus.error 标记 | P1（崩溃隔离核心） |
| **面板两阶段协议** | device_panel 类实现 init_ui()/disconnect_signals() 约定并写进规范 | P2 |
| 会话/数据管理 | 移植 SLM SessionManager 思路（.slmz 容器）到 Controller 实验存档 | P3（t5 已提 M5 数据库化） |

---

## 6. 对 Q4 设想的直接回答

> "时序、状态管理、数据管理是躯干，一堆设备是肢体"

- **SLM 已验证**：pipeline（数据/时序）+ registry（状态）作为主干服务通过 InstallContext 注入肢体；肢体（components）自包含、install(ctx) 声明式装配、provides/consumes 主干编排。**Controller 直接可学**。

> "设备的代码没写对或设备坏了，都不让躯干直接崩溃"

- **SLM 是"报告+上抛"**（不完整）；**Controller 已有更强基础**（_call_adapter_method、open_all、_NullAdapter），补线程引擎 fail-safe（raise_on_error=False + 状态标记）即完整。

> "支持不停机热更新——修改肢体代码后可重新加载那部分代码"

- **SLM 完整实现**（reload_component 五步闭环 + HotReloadDialog），importlib.reload + 依赖刷新 + 对象重建 + 状态快照恢复。**Controller 移植关键**：肢体注册表（数据驱动）+ 依赖表 + 面板两阶段协议 + 快照恢复（registry.collect/load 正是 t1 已确认移植的 SLM registry 自带能力）。

---

## 参考文件索引

| 文件 | 关键行号 |
|---|---|
| `SLM\src\service\component_protocol.py` | 全文（InstallContext/组件约定） |
| `SLM\src\service\panel_registry.py` | 全文（PanelSpec/PANEL_SPECS/CONSOLE_ORDER） |
| `SLM\SLM1.0.py` | L37-42（RELOAD_DEPENDENCIES）、L195-227（_init_pipeline）、L229-247（_assemble）、L252-313（reload_component）、L315-344（_unmount_ui/_rebuild_console_order）、L505-514（热更新入口） |
| `SLM\src\service\hot_reload_dialog.py` | 全文（对话框） |
| `SLM\src\service\session_manager.py` | 全文（.slmz 会话容器） |
| `SLM\src\service\pipeline.py` | L239-267（add/insert/remove/get/index）、L299-355（run + 错误标记） |
| `SLM\src\components\trap_panel.py` | L365-392（TrapTransformStage._param_specs）、L981-985（install_trap_stage） |
| `SLM\src\components\correction_panel.py` | L374-414（CorrectionPanel 构造/accept_stages）、L418-516（init_ui）、L535-546（install） |
| `SLM\src\components\equalization.py` | L115-122（disconnect_signals） |
| `Controller\bridge\core.py` | L153-234（_AdapterFactory）、L389-403（_call_adapter_method）、L487-493（open_all）、L723-810（硬编码适配器登记） |
| `Controller\bridge\connection.py` | L281-350（ConnectionManager/backend 解析）、L582-592（get_manager 单例） |
| `Controller\bridge\spec.py` | L167-213（load_specs） |
| `Controller\gui\registry.py` | L63-99（WINDOWS）、L108-139（get_window 工厂） |
| `Controller\devices\adapters\electrode.py` | L16-18/L125-131（voltage/offset 双别名） |

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t18 Q4 学习：SLM 躯干/肢体 + 热更新 + 崩溃隔离） |
