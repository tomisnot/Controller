# 新架构代码简洁性审计（arch simplicity audit）

> 审计② · t57 · 审查人：or-stealth（独立于新架构代码作者）
> 标准：**代码越简洁越不容易藏 bug；逻辑不要绕弯**。只读审查，未改任何文件。
>
> **范围调整说明（队长并行策略）**：t57 最终审查范围**收窄为 `bridge/` + `experiment/`**
> （本报告第一~七章，为权威深审）。`sim/`、`gui/`、`tools/`、config.json 各章
> （第八~十八章）系范围调整前已完成的全量初审快照，结论仍有效；
> 这些区域的**简化执行权已移交 aly-qwen37flash2**（直接改代码），
> 其可参考对应章节避免重复通读。行号基于审计时刻快照，改动后以函数/类名定位。
>
> 范围：bridge/ · experiment/ · sim/ 核心 · gui/ 新组件 · config.json · tools/gates.py · tools/validate_registry.py
> （devices/adapters 与旧驱动为黑盒，不在范围内；仅作调用方证据引用。）
>
> 风险级定义：**低**=机械重构、行为显然等价；**中**=涉及行为语义或跨模块接口，需配套回归；
> **高**=动核心时序语义，建议不动或极谨慎。
>
> 所有"零调用"结论均经全仓库 grep 验证（截至审计时刻的工作区状态）。

---

## 总览

| 文件 | 行数 | 问题数 | 主要主题 |
|---|---|---|---|
| bridge/core.py | 928 | 8 | 兜底类八连抄、命令样板四连抄、硬编码地址双源漂移 |
| bridge/connection.py | 597 | 4 | 静默兜底、锁冗余 |
| bridge/ports.py | 426 | 4 | 投机抽象钩子、失效文档引用 |
| bridge/spec.py | 271 | 3 | 冗余枚举 |
| bridge/_migrate.py | 297 | 5 | 静态查表配锁缓存、实例标志传参 |
| experiment/scheduler.py | 320 | 4 | 双路径转发、死 API、for 变量泄漏 |
| experiment/executor.py | 221 | 4 | 死方法、反馈硬编码 sim、配置双源 |
| sim/scpi_engine.py | 572 | 5 | 前缀启发式混乱（含真 bug）、死别名 |
| sim/scpi_devices.py | 864 | 7 | BB 成对复制 ~120 行、手工注册族 ~110 行、parser 三元怪物 |
| sim/wiring.py | 329 | 4 | 透传分支五连抄、只写不读的 fd 表 |
| sim_bootstrap.py（根） | 454 | 5 | 手工导出清单、死函数 |
| PyDAQmx_fake.py | 604 | 4 | 少量硬编码（整体质量高） |
| gui/device_window.py | 321 | 2 | O(n) 刷新查询 |
| gui/device_panel.py | 512 | 4 | 参数"大锅饭"、格式化重复 |
| gui/config.py | 254 | 2 | 三兄弟方法、双轨访问 |
| gui/registry.py | 151 | 1 | 死函数含分隔符 bug |
| config.json | 120 | 2 | 重复键、devices 段双源漂移 |
| tools/gates.py | 216 | 1 | 微项 |
| tools/validate_registry.py | 430 | 0 | 未发现需简化项 |

---

## 一、bridge/core.py

### C1 八个 _Generic*Adapter 兜底类近乎完全相同 【冗余·重点】
- **位置**：`bridge/core.py:268-469`
- **现状**：`_GenericSCPIAdapter / _GenericSerialAdapter / _GenericPulseStreamerAdapter / _GenericKeysightAdapter / _GenericSDGAdapter / _GenericDGAdapter / _GenericEOMAdapter / _GenericVSGAdapter` 共 8 个类约 200 行，每个都是同一模板：`__init__(name, **_)`、`name` property、no-op `open/close`、`status()` 返回 `DeviceStatus(connected=True)`（内部各自重复延迟导入 DeviceStatus）、部分加 no-op `set/get/send`。彼此唯一差异是构造签名默认值和有无 set/get/send。
- **建议**：合并为一个类：
  ```python
  class _NullAdapter:
      """未知设备兜底：所有操作 no-op，仅保证装配不崩。"""
      def __init__(self, name, **_: Any): self._name = name
      @property
      def name(self): return self._name
      def open(self): ...          # close/status 同
      def set(self, param, value, unit=""): ...
      def get(self, param, unit=""): return 0.0
      def send(self, cmd, encoding="ascii"): ...
  ```
  `_infer_class` 的 family_map 直接全部指向 `_NullAdapter`（或干脆删掉 family_map，兜底分支统一走它）。省 ~170 行。
- **风险**：低（兜底路径仅在装配失败/未知设备时触发；行为等价）。
- 附：`_GenericSCPIAdapter.__slots__` 里的 `_spec`（L270/L274）赋值后从未读取 → 歗代码一并消失。

### C2 set/get/upload_waveform/trigger 四连 try/log/re-raise 样板
- **位置**：`bridge/core.py:633-752`
- **现状**：四个公共方法各 ~30 行，结构完全相同：取 adapter → 记 port_kind/ts → try 业务调用 except 存 exc → `_log_cmd(...)` → re-raise。约 120 行中 ~80 行是复制。
- **建议**：提取
  ```python
  def _call_logged(self, name, action, param, value, unit, fn):
      adapter = self._get_adapter(name); ts = time.time(); err = None; result = None
      try: result = fn(adapter)
      except Exception as e: err = e
      self._log_cmd(name, type(adapter).__name__, param, value, unit, ts, err is None, str(err) if err else "")
      if err: raise err
      return result
  ```
  四个方法各缩成 3-5 行。省 ~80 行。
- **风险**：低。

### C3 `ALL_PARAM_NAMES` 死代码
- **位置**：`bridge/core.py:51-69`
- **现状**：frozenset 定义（注释称"用于 validate"），全仓库无任何引用；对应的 validate 函数不存在。
- **建议**：删除（19 行）。若日后需要参数名校验，应从 `docs/bridge_param_names.md` 或 gui/device_panel 的 `_PARAM_META` 单源生成，而不是第三处手抄。
- **风险**：低。

### C4 `_get_generic_adapter_module` 死代码
- **位置**：`bridge/core.py:262-265`
- **现状**：定义后零调用。
- **建议**：删除。
- **风险**：低。

### C5 `_prepopulate_factory` 硬编码地址与 registry 双源，且已发生漂移 【旧风格影响·重点】
- **位置**：`bridge/core.py:836-904`
- **现状**：34 个设备的 ip/port/address/channel 全部硬编码在代码里，而 `DeviceSpec`（来自 instrument_registry.json）本来就携带这些数据、`_build_kwargs()` 也具备从 spec 提取的能力。双份事实来源已经漂移：
  - `"RB2"` 硬编码 `ip="192.168.1.23"`，registry 中 RB2 是 `192.168.1.24`；
  - `"AWGGenerator"` 硬编码 `ip="192.168.1.22"`，registry 是 USB 地址 `USB0::0x0957::0x5407::...`；
  - `"VSG_RohdeSchwarz_SMM100A"` 硬编码 `ip="192.168.1.28"`，registry 是 USB 地址，且 1.28 这个 IP 任何其他地方都不存在；
  - `"PushOP"/"AddressingRF"` 等名字在 registry instruments 中无对应条目（GUI 名与设备名混用）。
  这是典型的"照搬旧代码把配置复制进程序"风格——正是本次重建要消除的。
- **建议**：预登记表只保留"设备名 → (adapter 类, 构造特异参数如 channel/device_name)"，网络地址一律从 spec 取（`_build_kwargs` 已支持）；对 registry 无条目的 GUI 名（PushOP/AddressingRF 等）建一条 spec 或显式别名表。这样 registry 改地址即时生效，不再有第二份会腐烂的副本。
- **风险**：中（需逐个核对适配器构造签名与现网行为；建议改完跑 G1b + config_bridge_equivalence 回归）。

### C6 `NormalizedCommand.scpi_cmd` 恒为空串
- **位置**：`bridge/core.py:88`（docstring 称"adapter._send 实际发送的命令"）、`L92/L105/L117-128`
- **现状**：字段存在、进 `to_dict()`，但 `_log_cmd()` 根本没有该参数——所有日志记录的 scpi_cmd 恒为 `""`。"记录原始 SCPI 命令"的设计承诺未接线。
- **建议**：要么删字段（诚实暴露能力边界——命令日志记录的是 bridge 层调用而非 SCPI 原文），要么在 adapter 侧回填。倾向删：sim 模式下 SCPI 原文已在 Engine 命令日志里，双份记录本身冗余。
- **风险**：低。

### C7 `_AdapterFactory.create(spec, sim_mode=...)` 的 sim_mode 未使用
- **位置**：`bridge/core.py:162`（签名）— 方法体内无引用
- **建议**：删参数（调用方 assemble 传了也收不到效果）。
- **风险**：低。

### C8 杂项
- `status()` L763：`from bridge.ports import DeviceStatus` 导入未使用（`_build_device_state` 内部自己导入）。
- `assemble()` L541 / `open()` L612：`import sys as _sys` 局部重复导入——模块顶部已有 `import sys`。
- L200 注释 "始终传入 name（positional positional…）"：重复词 + 与事实不符（实为 kwargs）；L229 提到的 `_create()` 方法不存在（实为 `create()`）且"name 由其作为 positional arg 传入"同样不实。
- **建议**：顺手清理。**风险**：低。

---

## 二、bridge/connection.py

### N1 未使用的 TYPE_CHECKING 导入
- **位置**：`bridge/connection.py:46-47`
- **现状**：TYPE_CHECKING 下导入 `DevicePort`，全文未使用（entry.backend 类型是 ConnectionBackend）。
- **建议**：删除整个 TYPE_CHECKING 块。**风险**：低。

### N2 `_resolve_backend` 未知驱动静默兜底成 socket 【正确性】
- **位置**：`bridge/connection.py:337-344`
- **现状**：driver 只识别 pyvisa/socket/DummySerial；`FreezingPulse` 的 driver 是 `"Serial"`（registry 原文），会落进 else 分支被当成 socket 设备（ip=""、port=5025）。目前靠调用方总是显式 `register()` 掩盖，但 registry 驱动路径一旦走到就是静默错路由。"未知驱动，默认 socket"是藏 bug 的写法。
- **建议**：补 `"Serial": serial` 映射（读 `serial_port` 字段）；else 分支改为 `raise ValueError(f"unknown driver {driver!r} for {name}")` 或至少 print WARNING。让错误在注册期爆出来而不是连接期。
- **风险**：中（把静默错误变成显式错误，可能让现在"碰巧能跑"的路径开始报错——这正是目的，但需观察 G1b）。

### N3 `status_all()` 循环内反复抢锁
- **位置**：`bridge/connection.py:473-489`
- **现状**：先 `with lock` 取 names，再对每个 name 再进一次 lock 取 entry。RLock 下无害但是绕。
- **建议**：第一次持锁时直接快照 `list(self._entries.items())`，循环里不再拿锁。**风险**：低。

### N4 VisaBackend.read/query 的 timeout 暂存-恢复样板
- **位置**：`bridge/connection.py:116-138`（与 SerialBackend.read L261-273 同型）
- **建议**：提取 `_with_timeout(resource, seconds, fn)` 上下文助手。收益小，优先级低。**风险**：低。

---

## 三、bridge/ports.py

### P1 文档引用不存在的模块
- **位置**：`bridge/ports.py:22`（"见 docs/bridge_param_names.md"这条是对的）、**L187**："param: 统一参数名（见 bridge/param_names.py CANONICAL_PARAMS）"
- **现状**：`bridge/param_names.py` 不存在（glob 证实）；规范文档实际是 `docs/bridge_param_names.md`。
- **建议**：改为指向 docs 文档。**风险**：低。

### P2 `DevicePort._instances` 注册表只有写没有读
- **位置**：`bridge/ports.py:124-164`（`get_instance` L157 零调用；`register_instance` 被 9 个适配器文件调用）
- **现状**：全局注册表持续积累 Port 实例，但没有任何消费方——write-only 内存泄漏式设计（进程生命周期内不清空，调试期无害）。
- **建议**：二选一：(a) 删除整套机制（同时要去 devices/adapters 各文件摘掉调用——跨出本审范围，需协调）；(b) 保留但在 docstring 明示"仅调试内省用途，不参与业务"。倾向 (a)。
- **风险**：低（机制本身无业务依赖）。

### P3 `SetpointPort.set_multiple` 零调用零覆写
- **位置**：`bridge/ports.py:211-218`
- **建议**：删除（YAGNI；真需要事务性写入时再按需求设计）。**风险**：低。

### P4 投机的可选钩子
- **位置**：`bridge/ports.py:262-264`（select_waveform）、`372-378`（start_now/is_running）、`420-426`（write_bytes/read_bytes）
- **现状**：5 个"可选实现"钩子，当前没有任何适配器实现、也没有调用方（start_now 只是 start 的别名）。
- **建议**：删 `start_now`；其余若确为对接真实驱动的预留位，保留但加注释"暂无实现者/调用者"。**风险**：低。

---

## 四、bridge/spec.py

### S1 `_INTERNAL_KEYS` 枚举冗余
- **位置**：`bridge/spec.py:84-89`
- **现状**：手工列出 11 个下划线开头键，但 L103 的过滤条件 `not k.startswith("_")` 已经覆盖所有下划线键——枚举完全多余。
- **建议**：删掉 `_INTERNAL_KEYS`，条件保持不变。**风险**：低。

### S2 KNOWN_FIELDS 含 "name" 却又在循环里跳过
- **位置**：`bridge/spec.py:77-78` 与 `99-100`
- **建议**：从 KNOWN_FIELDS 移除 "name"，删掉 `if k == "name": continue`。**风险**：低。

### S3 `from_json` 对非 dict 输入无守卫
- **位置**：`bridge/spec.py:72-106`
- **现状**：registry 混入字符串注释键时（t35 事故场景），`load_specs` 靠 L210 的 isinstance 过滤保护；但任何人直接调 `from_json(name, "oops")` 就 `.items()` 崩溃。
- **建议**：函数首行加 `if not isinstance(info, dict): raise ValueError(...)`——一行防御，错误信息可读。**风险**：低。

---

## 五、bridge/_migrate.py

### M1 为静态查表配"带锁缓存"——纯绕弯 【绕弯·典型】
- **位置**：`bridge/_migrate.py:185-208`（`__slots__` 的 `_cache/_lock`、`_resolve()`）
- **现状**：`_PARAM_MAP` 是模块级常量 dict，永不变化；`_resolve()` 却给它建了一层带线程锁的实例缓存。更绕的是 L204-207：`if entry is None or isinstance(entry, str): cache=entry else: cache=entry` ——两个分支做的是**同一件事**（缓存命中判断 `if key not in self._cache` 也是多余的：dict.get 本身 O(1)）。
- **建议**：`_resolve()` 一行：`return _PARAM_MAP.get(key)`；删除 `_cache/_lock/__slots__` 对应槽位。省 ~20 行，少一个锁对象。
- **风险**：低。

### M2 `__import__("threading")`
- **位置**：`bridge/_migrate.py:190、288`
- **建议**：顶部正常 `import threading`。**风险**：低。

### M3 ramp 意图经实例标志传递——非线程安全的绕弯
- **位置**：`bridge/_migrate.py:243-252`
- **现状**：`config(ramp=True)` 时临时把 `adapter._ramp` 置 True、finally 恢复——用一个可变实例标志向下游 set() 传调用意图。两个线程并发 ramp 会互相覆盖标志（实验线程虽单线程，但这是埋雷式契约）；读代码的人也看不出 set 的行为受三行之外的标志控制。
- **建议**：改为显式参数 `adapter.set(param, value, unit, ramp=True)`（需要 EOM 适配器签名加参——跨出到 devices/adapters，属跨界改动，交由适配器作者执行）。
- **风险**：中（接口变更 + 回归 EOM despacito 冒烟）。

### M4 `_convert` 的死分支
- **位置**：`bridge/_migrate.py:165-168`
- **现状**：`unit_hint=="raw"` 分支 raise，但 raw 在 `config()` L233 已提前拦截到不了这里；`"skip"` 值在 _PARAM_MAP 中根本不存在（skip 用 None 表达）。
- **建议**：删两个分支。**风险**：低。

### M5 `"Raman": "COMPOSITE"` 是静默 no-op
- **位置**：`bridge/_migrate.py:86` 与 `273-275`
- **现状**：generic COMPOSITE 分支是 `pass`——若有代码调用 `config("Raman", v)`，什么都不会发生且无任何提示。注释说"structure allows expansion"但扩展从未发生。
- **建议**：删掉该条目 + generic 分支（或把 pass 改为 raise/print WARNING）。**风险**：中（先 grep 确认无调用方再删）。

---

## 六、experiment/scheduler.py

### E1 `oneSLIteration` 包装器的双路径转发
- **位置**：`experiment/scheduler.py:21-41`
- **现状**：wrapper 先查 `sys.modules.get('experiment.ThreadRunExperiment16_...')` 转发，查不到再延迟 import 转发。两条路径最终调用同一个函数；sys.modules 分支的唯一作用是规避循环导入，但延迟 import 本身就能做到。
- **建议**：删 sys.modules 分支，保留单一函数内 lazy import：
  ```python
  def oneSLIteration(*args):
      from experiment.ThreadRunExperiment16_Le_withelectrode import oneSLIteration as _f
      return _f(*args)
  ```
  **风险**：低（import 图不变）。

### E2 `next_step/_do_step/current_state/iterations_left` 死 API 半成品
- **位置**：`experiment/scheduler.py:126-160、287-299`
- **现状**：四个公开方法全仓库零调用（D2 设想的"细粒度控制"未接线）。`_do_step` 更是自曝短板：注释写"x 未知，从调用方传入"，实现却硬编码 `x=0`。
- **建议**：整体删除（~55 行）。将来真需要步进式调度时按当时的需求重新设计。**风险**：低。

### E3 `between_loop_flag/start` 的跨对象契约可疑 【需核实】
- **位置**：写入方 `experiment/scheduler.py:108-109、173、258-259`（写 `self.between_loop_flag` / `self.between_loop_start`）；读取方 `experiment/executor.py:117-121`（读 `self.parent.between_loop_flag/between_loop_start`）
- **现状**：scheduler 把标志写在 **scheduler 实例**上，executor 却从 **parent（ExpControl）** 上读。除非线程接线层做了实例属性同步（ExpControl 与 scheduler 并非同一对象），否则 executor 的"循环间隔时间"打印永远不会触发。这属于拆分时产生的隐式断链候选。
- **建议**：核实 D2 接线代码是否存在属性桥接；若无，把这对标志收敛到一个对象（建议 executor 自己持有，因为它是计时消费者），scheduler 只负责在正确时机回调。**风险**：中（涉计时语义，改前先用现有 G2 时间线输出对比验证）。

### E4 `_run_superloop` 依赖 for 循环变量 x 泄漏
- **位置**：`experiment/scheduler.py:187-218`（循环）与 `230-236`（循环外使用 x）
- **现状**：`for x in range(indexLoopMax, -1, -1)` break 后，循环外的普通步进继续用残留的 x——这是 [MOVED] 保真的旧语义，但可读性差、极易在未来重构中被破坏。
- **建议**：**不建议现在动**（核心嵌套进位逻辑，行为等价改写风险大于收益）；仅建议加一行注释钉住"x 为最近一次进位处理的层级（继承原实现语义）"。**风险**：高（若重构）。

---

## 七、experiment/executor.py

### X1 `wait_done()/stop()` 死方法且与前文重复
- **位置**：`experiment/executor.py:202-221`
- **现状**：两方法全仓库零调用；`wait_done` 的轮询循环与 `execute_once` 内 L144-154 的等待循环几乎相同。
- **建议**：删除。**风险**：低。

### X2 FeedbackLoop 硬编码 `sim_mode=True`【行为缺口】
- **位置**：`experiment/executor.py:74-79`
- **现状**：注释自称"[HW 模式：需 photoDiode 数据源]，此处留 sim_mode=True"——即 HW 模式下反馈闭环也永远 no-op。这是占位实现冒充接线完成。
- **建议**：从环境/parent 显式推导（如 `sim_mode=os.environ.get("SIM_MODE") != None`），并在 HW 分支真正接线前打 WARNING "feedback not implemented in HW mode"。诚实优于静默。
- **风险**：中（HW 行为变化——目前 HW 本来就没跑过反馈，改了也不会更坏，但要明示）。

### X3 `self.parent.parent.processEvents()`
- **位置**：`experiment/executor.py:125`
- **现状**：双跳引用（parent=ExpControl，parent.parent≈QApplication），继承旧代码的隐式耦合。
- **建议**：构造参数注入 `process_events: Callable`（线程接线时传 `app.processEvents`）。**风险**：低-中。

### X4 `DIR_INFO_EXCHANGE` 硬编码双源
- **位置**：`experiment/executor.py:22`
- **现状**：`'D:/Controller_Share/InfoExchange'` 与 config.json `paths.dir_info_exchange` 重复定义。
- **建议**：`from gui.config import cfg; DIR_INFO_EXCHANGE = cfg.path("dir_info_exchange")`（gui.config 无 Qt 依赖，experiment 引它无循环风险）。**风险**：低。

---

## 八、sim/scpi_engine.py

### G1 `_derive_prefix()` 启发式混乱，含一处永假比较 【绕弯+bug】
- **位置**：`sim/scpi_engine.py:354-390`
- **现状**：36 行的多层启发式：
  - L365 `if "bswv" in s.lower(): return "amp"` 提前返回，导致 L370 token 匹配里的 `"BSWV"` 分支**永不可达**（死代码）；
  - L370 元组里写的 `"BursTWaVe"` 与 `t.upper()` 比较——混合大小写字面量 upper 之后是 "BURSTWAVE"，`t.upper()` 永远不会等于 "BursTWaVe" → burst 波形命令的前缀派生落到后面的兜底逻辑（**潜伏 bug**，恰因兜底碰巧可用而未暴露）；
  - L378-385 白名单里 "SOURce"/"OUTPut"、"BSWV/SWWV/OUTP/WVDT" 各出现两次，且与 L370 列表重叠。
- **建议**：重写为一张有序规则表（正则特征 → 前缀），例如：
  ```python
  _PREFIX_RULES = [(re.compile(r"C\d+:(\w+)"), lambda m: m.group(1).lower()),   # Siglent C1:BSWV...
                   (re.compile(r":?SOUR(?:ce)?\d*:(\w+)"), lambda m: _keysight_key(m.group(1)))]
  ```
  规则表 ≤10 行、可测；顺带消灭大小写 bug。改完跑 scpi_engine_self_test + G1b 全量比对 state key 名。
- **风险**：中（state key 名是断言面；必须以现有自测为基线）。

### G2 `ACTION_RECORD/RESPOND/CAPTURE/LOG` 兼容别名零引用
- **位置**：`sim/scpi_engine.py:62-66`
- **现状**：注释称"兼容外部旧名"，但全仓库（含 scpi_devices、smokes）都直接用 `ActionKind.X`；别名只在本文档字符串示例中出现。
- **建议**：删别名，docstring 示例同步改 `ActionKind.RECORD`。**风险**：低。

### G3 `Engine.write/query` 的 log entry 构造重复
- **位置**：`sim/scpi_engine.py:185-190 / 257-262`
- **建议**：`_make_entry(kind, cmd, matched)` 小助手。**风险**：低。

### G4 `parse_freq` 后缀表大小写双份
- **位置**：`sim/scpi_engine.py:333-335`
- **现状**：同一组后缀列 GHz/GHz.lower() 两遍来绕大小写敏感。
- **建议**：`s_l = s.lower()` 后单份小写表。**风险**：低。

### G5 `_ScpiTCPHandler.engine` 类属性注入
- **位置**：`sim/scpi_engine.py:402、499`
- **现状**：server.start() 把 engine 写到 handler **类属性**上——同进程起第二个 ScpiTCPServer 挂不同 Engine 时会互相覆盖。当前全程单 Engine 无事，但这是隐形全局。
- **建议**：改用 handler 工厂闭包或 `server.engine` 实例属性 + handler 里 `self.server.engine`。**风险**：低-中（协议行为不变，仅注入路径变）。

---

## 九、sim/scpi_devices.py

### D1 BB 系列"带通道版 + 无通道全局版"成对复制 ~15 对 【冗余·重点】
- **位置**：`sim/scpi_devices.py:120-186`（WAVeform/TRIGger:SEQuence/SLENgth/SOURce/SYNC:OUTPut/DELay/INHibit/STATe）及 SWITCH（L244-252）等
- **现状**：每条 BB 命令几乎都写两个 PatternSpec：`(?P<ch>\d+)` 版写 `bb_xxx_ch{ch}`，无 ch 版写 `bb_xxx`。两版仅差通道捕获与 state key 拼法，~120 行是复制粘贴。
- **建议**：helper 生成：
  ```python
  def _bb_pair(body: str, key: str, parse) -> List[PatternSpec]:
      return [
          PatternSpec.make(rf"^:?SOUR(?:ce)?(?P<ch>\d+):{body}$", ActionKind.RECORD,
                           parser=lambda m, k=key, p=parse: {f"{k}_ch{m['ch']}": p(m)}),
          PatternSpec.make(rf"^:?SOUR(?:ce)?:{body}$", ActionKind.RECORD,
                           state_key=key, parser=lambda m, p=parse: p(m)),
      ]
  ```
  每对缩成 1 行调用。省 ~110 行。**风险**：低（生成结果与手写逐条等价，用 self_test 回归）。

### D2 手工注册函数族与 registry 驱动重复 ~110 行 【旧风格影响】
- **位置**：`sim/scpi_devices.py:752-864`（register_mw_carrier / register_delay_generators / register_awg_voltage / register_awg_electrodes / register_eom_devices / register_raman_mod_awg / register_all / _register_new_devices）
- **现状**：t4 时代"按族手工注册"的 API 把设备名单+IP 注释再次硬编码一遍；t35 之后 `register_all_from_registry(engine, registry)` 才是唯一权威。现存调用方只有两个：`scpi_engine_self_test.py`（test_register_all）与 `verifier/instr_assert.py:70`（register_all）。`register_awg_electrodes` 甚至已零调用。
- **建议**：把上述两处调用方改为 `register_all_from_registry(engine, json.load(registry))`，然后整块删除 L752-864（保留 `register_3d_electrode_devices`——wiring.py 在用）。省 ~100 行并消灭一份会漂移的设备名单。
- **风险**：低-中（两个调用方切换注册路径后跑 G1b/G2 回归；state 初值略有差异需对齐——如 mw 三件套 state 多一个 amp_dbm 键，确认无断言依赖）。

### D3 parser 嵌套三元怪物（同一条件判三遍）
- **位置**：`sim/scpi_devices.py:214`（FS 命令）、`275`（SRATe 命令）
- **现状**：L275 形如 `{...parse_freq(v)...} if not any(c.isalpha()...) else {...parse_freq(v+"Hz")} if not any(...) else {...parse_freq(v)...}`——三层条件、其中第 1、3 分支表达式相同，纯属补丁摞补丁。L214 同款。
- **建议**：提取具名函数：
  ```python
  def _parse_freq_unit(s: str) -> float:
      return parse_freq(s if any(c.isalpha() for c in s) else s + "Hz")
  ```
  两处 parser 各缩成一行。顺带修 L211 正则里 `(?:kHz|Hz|Mhz|GHz)?` 的 "Mhz" 大小写不一致（应为 MHz）。**风险**：低（parse_freq 对带单位串的处理需单测一例）。

### D4 所有 `*_table(state=None)` 的 state 形参是死的
- **位置**：`sim/scpi_devices.py:45-47`（及 siglent/dg535/eom/vsg 等 6 处 `s = state or {}`）
- **现状**：参数收进来、`s` 赋值后从不使用——所有表工厂都是无状态的。
- **建议**：删 state 参数与 `s = state or {}`（调用方 `entry[0]()` 均不传参，无需改）。**风险**：低。

### D5 频率 mode 五层三元嵌套
- **位置**：`sim/scpi_devices.py:56-61`
- **建议**：`{"CW": "freq_cw", "START": "freq_start", ...}[mode.upper().lstrip(":")]` 字典映射。**风险**：低。

### D6 `vsg_slvs44a_table` 纯包装
- **位置**：`sim/scpi_devices.py:531-532`
- **建议**：`vsg_slvs44a_table = keysight_awg_table` 直接别名。**风险**：低。

---

## 十、sim/wiring.py

### W1 `_patched_create_connection` 五处透传分支复制
- **位置**：`sim/wiring.py:171-218`
- **现状**：`if _ORIG_CREATE_CONNECTION is None: return socket.create_connection(...); else: return _ORIG(...)` 这对分支原样出现 **5 次**。
- **建议**：函数第一行 `_orig = _ORIG_CREATE_CONNECTION or socket.create_connection`，之后所有透传统一 `_orig(address, *args, **kwargs)`。省 ~20 行，patch 逻辑一眼读懂。
- **风险**：低。

### W2 `Wiring._socket_to_device / _socket_buffers` 只写不读
- **位置**：`sim/wiring.py:136-137`（初始化）、`215-217`（写入）
- **现状**：fd→device 映射与 buffer 全仓库无读取方——早期设计（socket 层解析设备）被 TCP handler 的 "DEVICE <name>" 首行协议取代后的残骸。
- **建议**：删除两字典、`_socket_lock` 及写入段。省 ~10 行 + 一个锁。**风险**：低。

### W3 注释与代码顺序矛盾
- **位置**：`sim/wiring.py:297`
- **现状**：注释"_wiring 赋值在 patch 之前"，实际 L299-304 是 patch 在前、L304 `_wiring = wiring` 在后。
- **建议**：修正注释（顺序本身是对的：先 patch 后发布实例）。**风险**：低（仅注释）。

### W4 `enable = install / disable = uninstall` 别名疑似无引用
- **位置**：`sim/wiring.py:328-329`
- **现状**：sim_bootstrap 走 `wiring.install/uninstall`；别名未见调用方。
- **建议**：grep 确认后删除（若外部脚本有用则保留）。**风险**：低。

---

## 十一、sim_bootstrap.py（项目根）

### B1 `_EXPORTS` 手工枚举易漂移
- **位置**：`sim_bootstrap.py:157-170`
- **现状**：PyDAQmx fake 的导出符号手工列了 20 个——PyDAQmx_fake.py 每加一个公共符号都要记得同步这里，漏了就是运行期 AttributeError。
- **建议**：改为自动导出 + 黑名单：
  ```python
  for name in dir(fake):
      if not name.startswith("_"):
          setattr(pkg, name, getattr(fake, name))
  ```
  （fake 模块是受控的自家代码，全量导出安全。）**风险**：低-中（导出面变大，理论遮蔽风险低）。

### B2 `enable_pulser_stubs_in_parallel` 死函数
- **位置**：`sim_bootstrap.py:306-316`
- **现状**：零调用（enable_wiring_all 已内联 pulser 启动）。
- **建议**：删除。**风险**：低。

### B3 `enable_all` 与 `enable_wiring_all` 组合逻辑半重复
- **位置**：`sim_bootstrap.py:255-261 / 319-332`
- **建议**：`enable_wiring_all` 内部复用 `enable_all(force)` 再追加 wiring/pulser 两键。省 ~8 行。**风险**：低。

### B4/B5 微项
- `_import_pulse_streamer_stub` L59：`_root = os.path.join(_THIS_DIR)` 就是 `_THIS_DIR`，直写。
- L107-109 与 L252-254：节注释 `# 4) 一次性启用全部（便利函数）` 重复出现（前者应为别的编号）。
- **风险**：低。

---

## 十二、PyDAQmx_fake.py（整体质量高，仅微项）

- **Y1** `dump_csv` 表头手写 24 个列名 + pad 到 24 双处硬编码（`PyDAQmx_fake.py:178-189`）→ `N_CH = 24` 常量 + `["tick","time_s","kind"] + [f"ch{i}" for i in range(N_CH)]`。风险低。
- **Y2** `reset_all()` 直接摸 `_TRIGGER_BUS._cond / ._rising_edge` 私有成员（L554-555）→ 给 TriggerBus 加 `reset()` 公有方法。风险低。
- **Y3** `wait_all_done` 内 `import time as _time`（L587）——顶部已有 time，删别名导入。风险低。
- **Y4** `_expand_line_spec` 函数内 `import re`（L95）→ 提升到模块顶部。风险低。

---

## 十三、gui/device_window.py

### U1 排序 lambda 重复计算
- **位置**：`gui/device_window.py:149-152` 与 `228-231`
- **现状**：同一 `sorted(..., key=lambda s: (0 if fake else 1, s.name))` 写两遍。
- **建议**：构造时算一次 `self._specs_sorted` 复用。**风险**：低。

### U2 刷新路径 O(设备数 × 全量日志拷贝)
- **位置**：`gui/device_window.py:244-250`
- **现状**：每 2 秒对每台设备调 `bridge.command_log(device=name)`——每次调用都在锁内**全量拷贝**日志列表再过滤，32 台 × 每 2 秒。设备多、日志长时 UI 刷新成本线性膨胀。
- **建议**：bridge 增加 `last_command(name)`（锁内取 `self._log[-1]` 反向找该设备第一条即可）；或 DeviceBridge 维护 `{device: last_cmd}` 增量表。**风险**：低。

---

## 十四、gui/device_panel.py

### V1 `_infer_active_params` 固定 16 参数"大锅饭"【过度猜测】
- **位置**：`gui/device_panel.py:275-311`
- **现状**：只要设备是 socket/pyvisa 就展示同一组 16 个参数（frequency/power/phase/offset/voltage/arb_state/iq_state/waveform_name/waveform_type/delay/modulation_type/modulation_frequency/clock_frequency/ramp_time/burst_count/output_state）——DG535 会显示"波形名称"，串口 FreezingPulse 显示"ARB 使能"。与 docstring 承诺的"规格驱动"不符，实为"猜测驱动"，用户面对大量无效行。
- **建议**：能力应由适配器声明（跨界建议）：`class XxxAdapter: SUPPORTED_PARAMS = ("frequency", "power")`，面板读 adapter 能力集；过渡期可先按 cmd_table 粗分组缩小集合。
- **风险**：中（UI 行为变化，需人工过目各设备面板）。

### V2 float 格式化逻辑两处重复
- **位置**：`gui/device_panel.py:358-362` 与 `439-443`
- **建议**：提取 `_format_val(val)` staticmethod。**风险**：低。

### V3 `lbl_sim` 别名绕写
- **位置**：`gui/device_panel.py:175-177`
- **现状**：`lbl_sim = QtWidgets.QLabel(""); self.lbl_mode = lbl_sim`——中间变量无意义。
- **建议**：直接 `self.lbl_mode = QtWidgets.QLabel("")`。**风险**：低。

### V4 `_on_refresh` 全参数轮询
- **位置**：`gui/device_panel.py:352-374`
- **现状**：每次刷新对每个参数发一次 `bridge.get()`（16 次 I/O），手动刷新尚可，若未来挂自动刷新会放大。
- **建议**：与 V1 联动——只轮询适配器声明的可读参数。**风险**：低。

---

## 十五、gui/config.py

### F1 path/serial/network 三兄弟结构重复
- **位置**：`gui/config.py:101-142`
- **现状**：三个方法同为"取 section → 取 entry → env_key/default → _env"流程，仅 section 名不同。
- **建议**：私有 `_get(section, name)`，三个公开方法各一行委托。省 ~30 行。**风险**：低。

### F2 模块常量快照 vs property 动态值的双轨
- **位置**：`gui/config.py:195-254`
- **现状**：`cfg.DIR_INFO_EXCHANGE`（property，每次动态解析 ENV）与模块常量 `from gui.config import DIR_INFO_EXCHANGE`（import 时刻快照）并存——ENV 在 import 后变化时两者行为不同，是隐蔽的不一致源。
- **建议**：短期保留（向后兼容承诺）；长期统计旧式导入的使用点，清零后删除 L239-254 整段注入。**风险**：低-中。

---

## 十六、gui/registry.py

### R1 `window_module()` 死函数 + 分隔符 bug
- **位置**：`gui/registry.py:147-151`
- **现状**：零调用；且 `path.rsplit(":", 1)[0]` 用冒号分隔——WINDOWS 值是 `"gui.dao.DAOControl_1.ControlDAO"` 点分隔格式，函数恒返回整串而非模块路径。死代码 + 潜伏 bug 双重身份。
- **建议**：删除。**风险**：低。

---

## 十七、config.json

### J1 `dir_sequences` 键重复定义
- **位置**：`config.json:16-20` 与 `21-25`
- **现状**：同名键出现两次（内容几乎相同，后者 description 带"ControlExp_v20.py L113"）。JSON 规范上重复键行为未定义，Python json.load 静默取后者——能跑但属数据缺陷。
- **建议**：删除第一个。**风险**：低。

### J2 `devices` 段与 instrument_registry.json 双源且已漂移
- **位置**：`config.json:79-111`
- **现状**：25 台设备的地址在 config.json 与 registry 各存一份，已经漂移：`AWG_Vx` 这里是 `GPIB::10`、registry 是 `GPIB0::10::INSTR`；`VSG_Sinolink` 键名与 registry 的 `VSG_SinolinkSLVS44A` 对不上（`cfg.device_address("VSG_SinolinkSLVS44A")` 查不到）；BlueEOM 等写成 `TCPIP::ip::port` 非 VISA 标准格式。加上 core.py `_prepopulate_factory` 的第三份硬编码（见 C5），同一台设备最多有三份地址。
- **建议**：config.json devices 段瘦身为**纯 mode 开关**（`{"MWCarrier": {"mode": "fake"}}`），地址类信息以 registry 为唯一事实源；`device_address()` 改为查 registry（或直接废弃——real 模式尚未启用）。
- **风险**：中（牵动 gui/config API 语义，建议与 C5 打包成一个"配置单源化"专项，分三步走并全程 G1b 回归）。

---

## 十八、tools/gates.py / tools/validate_registry.py（自审）

- **T1** `tools/gates.py:33-35`：`GATES` 列表与 `EXIT_CODES` dict 并存，门禁顺序与退出码的一致性靠人工维持（新增门禁须改两处）。可由单一有序 dict `{name: exit_code}` 派生两者。风险低。
- validate_registry.py：未发现需简化项（级别映射 META/PLACE 语义绕但有注释锚定；cmd_table 白名单与消费方 import 同源，不存在过期问题）。

---

## 十九、横向主题（跨文件系统性观察）

### H1 配置三源问题（最大系统性冗余）
instrument_registry.json（权威）、config.json devices 段、core.py `_prepopulate_factory` 硬编码——同一台设备的地址/mode 最多三份，且**四处已发现实际漂移**（RB2 的 IP、AWGGenerator/VSG_SMM100A 的地址形态、AWG_Vx 的 GPIB 写法、VSG_Sinolink 键名）。建议立项"配置单源化"：registry 唯一事实源，core 预登记只留类+特异参数，config.json 只留 mode 开关。涉及 C5/J2/U 系，风险中，收益最大。

### H2 桥接层静默 no-op 风格
`_GenericSCPIAdapter.set()` pass、`"Raman": COMPOSITE` pass、`_resolve_backend` 未知驱动默认 socket、engine UNMATCHED 返 OK——模拟器宽容是特性，桥接层宽容是藏 bug。原则：**sim 层可以宽容，bridge 层必须吵闹**（至少 WARNING）。涉及 N2/M5/C1。

### H3 死代码一次性清理清单（合计约 350-400 行，全部零调用，风险低）
core.ALL_PARAM_NAMES(19) + core._get_generic_adapter_module(4) + core.scpi_cmd 字段 + create(sim_mode) 参数 + ports.set_multiple(8) + ports.get_instance(4) + ports.start_now 等 5 钩子(18) + spec._INTERNAL_KEYS(6) + migrate._convert 死分支(4) + scheduler.next_step 族(55) + executor.stop/wait_done(20) + engine.ACTION_* 别名(5) + wiring.fd 表(10) + bootstrap.enable_pulser_stubs_in_parallel(11) + registry.window_module(5) + devices 手工注册族(100，需迁 2 调用方)。

---

## 二十、最值得做的 10 个简化项（排名）

| # | 简化项 | 位置 | 预计削减 | 风险 | 备注 |
|---|---|---|---|---|---|
| 1 | 八个 `_Generic*Adapter` 合并为一个 `_NullAdapter` | core.py:268-469 | ~170 行 | 低 | 兜底路径，行为等价改写 |
| 2 | BB 命令表 `_bb_pair()` 生成器消灭成对复制 | scpi_devices.py:120-252 等 | ~110 行 | 低 | self_test 回归即可 |
| 3 | 四连 try/log/re-raise 样板提取 `_call_logged` | core.py:633-752 | ~80 行 | 低 | 纯机械 |
| 4 | 删除手工注册函数族，两调用方切 `register_all_from_registry` | scpi_devices.py:752-864 | ~100 行 | 低-中 | 消灭第三份设备名单 |
| 5 | 配置单源化：core 硬编码地址 / config.json devices 收敛到 registry | core.py:836-904, config.json:79-111 | ~50 行 + 消除漂移 | 中 | **已发现 4 处实际漂移**，含 RB2 IP 错误；建议专项分步做 |
| 6 | 死代码批量清除（H3 清单） | 多文件 | ~150 行 | 低 | 一次 PR 完成，grep 可复核 |
| 7 | `_derive_prefix` 重写为有序规则表 | scpi_engine.py:354-390 | ~20 行 + 修 1 bug | 中 | "BursTWaVe".upper() 永假比较是潜伏 bug |
| 8 | `_patched_create_connection` 透传分支一行化 | wiring.py:171-218 | ~20 行 | 低 | 可读性收益大 |
| 9 | `_migrate._resolve` 去缓存去锁直查静态表 | _migrate.py:185-208 | ~20 行 | 低 | 顺手删 `__import__("threading")` |
| 10 | GUI 刷新路径：`last_command(name)` + 适配器声明参数能力 | device_window/device_panel + core | n/a（性能/体验） | 中 | 2 秒 × 32 台 × 全量日志拷贝的现状不可扩展 |

**落选说明**：scheduler E4（for 变量泄漏）值得改但属核心时序语义，风险高收益低，建议只加注释；executor X2（反馈硬编码 sim）是行为缺口而非简洁性问题，单独走功能任务更合适。

---

## 审计方法附注
- 逐文件通读全部在审代码（合计 ~7,600 行）；所有"零调用"结论均经 ripgrep 全仓库模式匹配复核（含 sim/ 冒烟脚本、verifier/、main/、experiment/ 线程文件的调用面）。
- 行号基于审计时刻工作区（含 minimax27-g1 t54 修复与 minimax27 rf_extra 格式修复之后的未提交状态）；后续提交可能使行号小幅偏移，定位以函数/类名为准。
```