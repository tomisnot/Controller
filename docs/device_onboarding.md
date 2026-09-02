# 新设备从零接入 ctrl 系统 — 完整指南（t117）

> 本文档回答一个问题：**实验室来了一台全新设备，如何把它接入本项目 ctrl（Controller）系统，
> 让 GUI 能调参数、时序能自动驱动、sim 模式能全链路验证？**
>
> 配套实证：`devices/adapters/demo_source.py`（DemoSource 演示信号源，192.168.9.99:5025）+
> `sim/adapter_smoke_demo_source.py`（全套测试）。照本文操作即可接入第二台设备。
>
> 红线（黑盒纪律）：**不改** `devices/` 老驱动、**不改**现有适配器行为；只加新文件 +
> 适配器说明书声明（t118：limb_map / instrument_registry.json / scpi_devices.py 已删，
> 说明书 = 唯一事实源）；G1b 门禁必须全绿。

---

## 〇、架构总览（先理解三层）

```
┌────────────────────────────────────────────────────────────────────┐
│ GUI（gui/base_device_ui.py 模板参数表 / device_page.py 块）          │
│   └─ 按适配器说明书 _PARAMS 自动生成参数表 + 两阶段提交（黄/绿/红）    │
├────────────────────────────────────────────────────────────────────┤
│ DeviceBridge（bridge/core.py 统一入口 set/get/status/open/close）    │
│   └─ _AdapterFactory：登记表 _REGISTRY → 实例化适配器                 │
│       ├─ 说明书驱动发现（bridge/device_discovery.py 扫描适配器类）     │
│       └─ 等价基线（bridge/limb_map.py，S5 门禁比对）                  │
├────────────────────────────────────────────────────────────────────┤
│ 适配器（devices/adapters/<family>.py，薄翻译层 = 新设备主要工作点）    │
│   └─ DevicePort 子类 + _PARAMS 说明书单表 + DEVICE_META + DEVICE_NAMES│
│       └─ socket.create_connection / visa / serial 连设备             │
├────────────────────────────────────────────────────────────────────┤
│ 黑盒驱动（devices/ 老代码）——不改                                    │
└────────────────────────────────────────────────────────────────────┘
```

sim 模式（`SIM_MODE=1` / `enable_all(force=True)`）：
`socket.create_connection` 被 `sim/wiring.py` monkey-patch → (ip, port) 命中
说明书派生的路由表（`load_specs` ← `DEVICE_META.connection`）→ 重定向到本机
ScpiTCPServer → 命令进 `sim/scpi_engine.Engine`（命令表由适配器
`CMD_TABLE`/`COMMAND_PATTERNS` 经 `sim/device_tables.py` 机械生成）。

**接入一台新设备 = 只写适配器**：① 写适配器（含 `COMMAND_PATTERNS` 协议声明）→
② 跑门禁验证 → ③ 写冒烟测试。spec / sim 引擎 / wiring / GUI / 时序接入全部
自动派生——**无需任何人工登记**（limb_map / registry / 命令表已删除）。

---

## 一、写适配器（主要工作）

在 `devices/adapters/` 新建 `<family>.py`（如 `demo_source.py`），定义一个
`DevicePort` 子类。**最简单的形态 = SetpointPort 子类**（参数设定型设备，如信号源）。

必须声明三样东西 + 实现四个方法：

### 1.1 设备说明书单表 `_PARAMS`

参数名 → 元信息 dict，**GUI 参数表、提交解析、时序可调、单位显示全部派生自这张表**：

```python
_PARAMS: Dict[str, dict] = {
    "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
    "power":     dict(aliases=("pow",),  type="float", unit="dBm", timing=True),
}
```

字段含义：
| 字段 | 说明 |
|---|---|
| `aliases` | 别名元组（"freq" → "frequency"），提交/校验自动解析 |
| `type` | `"float"` / `"int"` / `"enum"` / `"bool"` → 决定 GUI 控件（scientific/spinbox/combobox/checkbox） |
| `unit` | 显示单位（Hz/Vpp/dBm/...），空=无单位 |
| `timing` | `True` → 该参数自动接入时序（experiment/timing_config.py 声明驱动，见 §四） |
| `options` | 仅 enum 用：合法选项元组 |

由 `_PARAMS` 派生的类方法（bridge/ports.py DevicePort 基类提供，无需自己写）：
`_declared_param_names()`（显示序）、`_supported_params()`、`_resolve_param(name)`（别名→规范名）、
`_timing_params()`（timing=True 列表）、`_param_meta(name)`（单表元信息）。

### 1.2 连接信息 `DEVICE_META`

```python
DEVICE_META: Dict[str, Any] = dict(
    name="DemoSource",           # 设备名（declared_names 解析优先级低于 DEVICE_NAMES）
    kind="simple",               # simple/complex/independent → 统一路由（§三）
    connection=dict(driver="socket", ip="192.168.9.99", port=5025, channel=None),
)
```

| 字段 | 说明 |
|---|---|
| `kind` | `"simple"`（模板参数表页）/ `"complex"`（AWG/VSG 独立页+launcher 块）/ `"independent"`（外部程序入口块） |
| `connection.driver` | `"socket"` / `"pyvisa"` / `"Serial"` — sim 路由依据 |
| `connection.ip/port/channel` | 连接三元；channel 非空时发现器会作为构造特异 kwargs 传入 |

### 1.3 登记名 `DEVICE_NAMES`

```python
DEVICE_NAMES: Tuple[str, ...] = ("DemoSource",)
```

- 发现器名字解析顺序：`DEVICE_NAMES` → `DEVICE_META["name"]` → `DEVICE_NAME` → `device_name`
- **多台设备复用一类**：在元组里加登记名即可（如 BlueAWGAdapter → AWGGenerator/AWG_BlueAOM）

### 1.4 实现 SetpointPort 抽象方法

```python
def open(self) -> None:      # 建连接（幂等；socket 用 socket.create_connection——sim 重定向依赖它）
def close(self) -> None:     # 关连接（幂等）
def status(self) -> DeviceStatus:  # 快照（connected/last_error/extra）
def set(self, param, value, unit="") -> None:  # 设定参数 → 发命令
def get(self, param, unit="") -> ...:          # 回读（无回读路径时返回本地缓存）
```

set() 内部：`key = self._resolve_param(param)` → 按 key 归一单位 → 拼命令串 →
`self._write(cmd)` 发到底层后端。参考 `devices/adapters/demo_source.py`（精简自含后端）与
`devices/adapters/rf.py`（连接池 + 重连模式）。

**注意**：sim 模式下 socket 必须走 `socket.create_connection`（wiring 只 patch 它），
不要用 `socket.socket().connect()`（绕过了重定向，sim 会真连 192.168.x.x 失败）。

---

## 二、协议声明（`COMMAND_PATTERNS` + `CMD_TABLE`；sim 引擎命令表派生源）

适配器类声明 `CMD_TABLE`（协议族键）+ `COMMAND_PATTERNS`（族命令表声明）：

```python
# devices/adapters/protocols.py 的 PROTOCOLS 表已含各族命令声明
# （siglent_sdg / keysight_awg / keysight_eom / dg535 / vsg_slvs44a /
#   addressing_xy / kdt259420 / demo_source ...）——**一条命令知识一处**。
from devices.adapters.protocols import PROTOCOLS

class DemoSourceAdapter(SetpointPort):
    CMD_TABLE: str = "demo_source"
    COMMAND_PATTERNS = PROTOCOLS["demo_source"]
```

- 复用现有协议族（如 Siglent SDG `siglent_sdg`）→ 一行 `CMD_TABLE` 指向即可
- **新协议** → 在 `devices/adapters/protocols.py` 加一族声明（record/respond/
  capture/log + parser/responder 声明；详见该模块 docstring 契约），适配器引用之
- `sim/device_tables.py` 机械地把声明构建成引擎 `PatternSpec` 表——协议声明与
  适配器命令串**逐字对齐**（大小写不敏感，构建默认 re.IGNORECASE）

---

## 三、登记（自动——无需任何人工表）

`bridge/device_discovery.py` 扫描适配器类即全量登记：spec（`load_specs`）、
sim 引擎注册、wiring 路由全部从说明书派生。带 `DEVICE_META.connection` 的登记名
= registry 等价设备（进 DevicePage / 引擎 / wiring）；无 connection 声明
（如 AWG_BlueAOM 这类 AWG 页卡片）只进装配表不进 spec——与旧行为一致。

`tools/validate_registry.py`（t118 S4 起）改为"发现自洽"校验：发现器非空、
每个登记名可实例化、cmd_table ∈ PROTOCOLS、`COMMAND_PATTERNS` 声明齐全 +
说明书一致性（声明名可解析、别名无碰撞）。

---

## 四、时序接入（timing=True 自动）

`experiment/timing_config.py` 声明驱动：`_PARAMS[timing=True]` 的参数，在 paramInstru 里用
**直接名 `"Device:param"`**（如 `"DemoSource:frequency"`）即可自动识别，免 _PARAM_MAP /
if-elif 手写：

```python
resolve_timing_entry("DemoSource:frequency", bridge)
# → ("DemoSource", "frequency", "", False)   # 声明驱动元组
```

- 校验链：直接名 → `_resolve_param` 别名解析 → `_timing_params()` 含该参数 → 返回元组
- 旧 paramInstru 名（"Blue Frequency"）仍走 `_PARAM_MAP`（bridge/_migrate.py）——新设备用
  直接名即可，无需改 _PARAM_MAP
- 复合操作（一次设多个参数/批量）可用 `_COMPOSITE_OPS` / `_COMPOSITE_BULK` 类声明
  （参考 awg/rf_extra 族）

---

## 五、统一路由（自动）

`bridge/device_discovery.py` 的 `device_kind` / `device_page` 按 `DEVICE_META.kind` 定档：

| kind | device_kind | device_page | GUI 形态 |
|---|---|---|---|
| `simple` | simple | `"instruments"` | 模板参数表（base_device_ui 按 _PARAMS 自动生成） |
| `complex` | complex | `"awg"` / `"vsg"`（VSG_ 前缀判页） | 独立页卡片 + launcher 块 |
| `independent` | independent | `"independent"` | 外部程序入口块（devices/independent.py） |

无需手写路由；`DemoSource`（kind=simple）自动落 Instruments 页模板参数表。

---

## 六、验证与测试（必做）

### 6.1 结构门禁

```bash
D:\python310\python.exe tools/validate_registry.py
```

- **发现自洽**：发现器非空、登记名可实例化、cmd_table ∈ PROTOCOLS、
  COMMAND_PATTERNS 声明齐全
- **说明书一致性**：声明名可解析、别名无碰撞（39 个适配器类全过）

### 6.2 适配器冒烟（照 `sim/adapter_smoke_demo_source.py` 写）

骨架（仿 adapter_smoke_rf.py）：

```python
import sim_bootstrap
sim_bootstrap.enable_all(force=True)          # 主程序同款一键全量
from sim import wiring
eng = wiring.get_wiring().get_engine()        # 引擎
from devices.adapters.demo_source import DemoSourceAdapter
adapter = DemoSourceAdapter()
adapter.open()
adapter.set("frequency", 100e6)               # → 引擎 state freq_hz
log = eng.get_command_log("DemoSource")       # matched=True / 命令形制断言
st = eng.get_state("DemoSource")              # freq_hz == 100e6
```

建议覆盖断言：
1. **事实断言**：registry/工厂 `_REGISTRY`/`device_kind`/`_PARAMS` 全链路正确；
   `set` 命令进引擎状态（freq_hz/pow_dbm）；matched=True 无 parse_error
2. **生产路径**：`get_bridge(sim_mode=True).adapter("DemoSource")` 真实装配 → set → 引擎状态
   （测"经 bridge 装配"而非类默认构造）
3. **时序识别**：`resolve_timing_entry("DemoSource:frequency", bridge)` 返回声明元组
4. **两阶段提交闭环**：`gui.param_registry.ParamRegistry` 绑定 write_fn → bridge.set →
   引擎状态（触摸黄/提交绿/失败红 状态机）
5. **GUI 模板表**（PyQt5 可用时）：`DeviceUIBase("DemoSource")` 生成行数 == _PARAMS 声明数
6. 末行输出 `DEMO_SOURCE_SMOKE_RESULT=PASS`，exit 0

### 6.3 收编进 G1b 门禁

`tools/gates.py` 的 `DEVICE_SMOKES` 加一行（当前 23 项 → 24 项）：

```python
("sim/adapter_smoke_demo_source.py", "DEMO_SOURCE_SMOKE_RESULT=PASS"),
```

### 6.4 全量回归

```bash
D:\python310\python.exe tools/gates.py --gate G1b
```

24 项全绿 = 接入成功。新增 registry 条目会使设备块数 +1，若 GUI 冒烟脚本硬编码了
设备数（如 gui_block_grid_smoke 的 32），需同步更新（32 → 33）。

---

## 七、验收清单（照抄即用）

- [ ] `devices/adapters/<family>.py`：DevicePort 子类 + `_PARAMS` + `DEVICE_META` + `DEVICE_NAMES`
      + open/close/status/set/get；socket 用 `socket.create_connection`
- [ ] `sim/instrument_registry.json`：条目（driver/engine_name/cmd_table/ip/port/mode）
- [ ] `sim/scpi_devices.py`：命令表 + `_CMD_TABLE_FACTORIES` 注册（新协议时）
- [ ] `bridge/limb_map.py`：`LIMB_ADAPTERS` 加条目（S5）
- [ ] `python tools/validate_registry.py` → PASS（S4/S5 含新设备）
- [ ] `sim/adapter_smoke_<device>.py` → PASS（含生产路径/时序识别/两阶段提交）
- [ ] `tools/gates.py --gate G1b` → 全绿（24 项）
- [ ] GUI 冒烟（gui_block_grid_smoke 等）设备数断言同步

---

## 八、踩坑速查

| 症状 | 原因 | 修法 |
|---|---|---|
| sim 下 set 超时/连不上 | 后端用了 `socket.socket().connect()`，绕过了 wiring patch | 改用 `socket.create_connection((ip, port))` |
| 引擎日志 matched=False | 适配器命令串与命令表 pattern 不一致 | 逐字对齐协议；注意 `_fmt_num` 形制（如 `100000000Hz`） |
| S5 红（多余/缺失登记） | 发现器扫描到新类但 limb_map 未同步 | limb_map 加对应条目 |
| GUI 参数表空/占位 | `_PARAMS` 未声明或类未被发现器收集（下划线前缀类名会被排除） | 检查类名不以 `_` 开头 |
| 时序不识别 | 参数未标 `timing=True`，或直接名拼写不符 | `_PARAMS[param]["timing"]=True`；paramInstru 用 `"Device:param"` |
| validate_registry cmd_table 红 | registry `cmd_table` 值不在 `_CMD_TABLE_FACTORIES` | scpi_devices 注册命令表键 |

---

## 附：DemoSource 接入全景（本步实证）

| 环节 | 文件 | 内容 |
|---|---|---|
| 适配器 | `devices/adapters/demo_source.py` | DemoSourceAdapter(SetpointPort)，frequency/power，kind=simple |
| 说明书 | 同上 `_PARAMS` | 2 参数、别名 freq/pow、单位 Hz/dBm、双 timing=True |
| sim 登记 | `sim/instrument_registry.json` | DemoSource 192.168.9.99:5025，cmd_table=demo_source |
| 命令表 | `sim/scpi_devices.py` | demo_source_table（FREQ/POW/IDN）+ 工厂注册 |
| 基线 | `bridge/limb_map.py` | `"DemoSource": (DemoSourceAdapter, {})` |
| 测试 | `sim/adapter_smoke_demo_source.py` | 全链路（§6.2 六类断言），DEMO_SOURCE_SMOKE_RESULT=PASS |
| 门禁 | `tools/gates.py` | DEVICE_SMOKES 24 项收编 |

对照本指南，把 `<family>`/`DemoSource` 换成你的设备名、协议换成真机命令串，即可接入第二台。
