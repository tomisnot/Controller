# 新设备从零接入 ctrl 系统 — 完整指南（t117）

> 本文档回答一个问题：**实验室来了一台全新设备，如何把它接入本项目 ctrl（Controller）系统，
> 让 GUI 能调参数、时序能自动驱动、sim 模式能全链路验证？**
>
> 配套实证：`devices/adapters/demo_source.py`（DemoSource 演示信号源，192.168.9.99:5025）+
> `sim/adapter_smoke_demo_source.py`（全套测试）。照本文操作即可接入第二台设备。
>
> 红线（黑盒纪律）：**不改** `devices/` 老驱动、**不改**现有适配器行为；只加新文件 +
> `limb_map`/`registry` 条目；G1b 门禁必须全绿。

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
`sim/instrument_registry.json` 路由 → 重定向到本机 ScpiTCPServer → 命令进
`sim/scpi_engine.Engine`（按 `cmd_table` 命令表模拟 + 命令日志 + 状态）。

**接入一台新设备 = 5 步**：① 写适配器 → ② sim 登记 → ③ limb_map 基线 →
④ 跑门禁验证 → ⑤ 写冒烟测试。GUI/时序接入是自动的（说明书驱动）。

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

## 二、sim 登记（两步）

### 2.1 `sim/instrument_registry.json` 加条目

`instruments` 段加：

```json
"DemoSource": {
    "mode": "fake",
    "driver": "socket",
    "engine_name": "DemoSource",
    "ip": "192.168.9.99",
    "port": 5025,
    "sim_port": 0,
    "cmd_table": "demo_source",
    "scpi_family": "DEMOSOURCE",
    "role": "Demo RF source",
    "config_method": "FREQ <Hz> / POW <dBm>",
    "protocol": "FREQ <val>Hz\\r\\n, POW <val>dBm\\r\\n, *IDN?"
}
```

关键字段：`driver`（socket/pyvisa/Serial）、`engine_name`（必须唯一，wiring 路由键）、
`cmd_table`（命令表键，见 2.2）、`mode="fake"`。

若设备是 TCP socket 且走 `_t5_socket_routes` 审计表，同步加一行路由（可选但推荐）。

### 2.2 `sim/scpi_devices.py` 加命令表

新协议 → 新命令表函数 + 注册进 `_CMD_TABLE_FACTORIES`：

```python
def demo_source_table(state: Dict[str, Any] = None) -> List[PatternSpec]:
    return [
        PatternSpec.make(r"^FREQ\s+(?P<val>[-+0-9.eE]+(?:Hz|kHz|MHz|GHz)?)$",
                         ActionKind.RECORD, state_key=None,
                         parser=lambda m: {"freq_hz": parse_freq(m["val"])}),
        PatternSpec.make(r"^POW\s+(?P<val>[-+0-9.eE]+)(?:dBm)?$",
                         ActionKind.RECORD, state_key=None,
                         parser=lambda m: {"pow_dbm": parse_voltage(m["val"])}),
        PatternSpec.make(r"^\*IDN\?$", ActionKind.RESPOND,
                         responder=lambda st, m: "DemoSource,DS-2000,SN-DEMO-001,1.0"),
    ]

_CMD_TABLE_FACTORIES["demo_source"] = (demo_source_table, lambda: {})
```

- `ActionKind.RECORD`：写命令，parser 返回值写入引擎 state（命令日志 matched=True）
- `ActionKind.RESPOND`：读命令回包；`LOG`：仅记日志
- 协议与适配器命令串**逐字对齐**（大小写不敏感，`PatternSpec.make` 默认 re.IGNORECASE）
- 若复用现有协议（如 Siglent SDG 的 `C1:BSWV FRQ,...`）则无需新表，`cmd_table` 直接指向
  已有键（`siglent_sdg` 等）

---

## 三、limb_map 基线（S5 门禁必须）

`bridge/limb_map.py`：import 适配器类 + `LIMB_ADAPTERS` 加条目：

```python
from devices.adapters.demo_source import DemoSourceAdapter
...
"DemoSource": (DemoSourceAdapter, {}),
```

为什么：`bridge/device_discovery.py` 扫描即登记，`validate_registry.py` **S5** 断言
"发现结果 == 装配基线（键集+类映射）"——新增适配器必须同步加基线条目，否则 S5 红。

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

- **S4**：说明书一致性（声明名可解析、别名无碰撞）——35 个适配器类全过
- **S5**：发现 == 基线（新增设备必须 limb_map 同步）——33 项全过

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
