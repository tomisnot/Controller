# 配置单源化方案

> t60 · 2026-08-26 · minimax27
> 基于 t57 审计（docs/arch_simplicity_audit.md H1 节 + C5/J2 节）

---

## 一、问题陈述

**配置三源漂移（审计 H1 / C5 / J2）**：

同一台设备的地址数据同时存在于三处，且已发生实际漂移：

| 来源 | 内容 | 状态 |
|---|---|---|
| `sim/instrument_registry.json` | ip/port/VISA 地址 + cmd_table + mode | **唯一事实源（拟确立）** |
| `config.json` devices 段 | mode + address | 待瘦身为"仅 mode 覆盖" |
| `bridge/core.py` `_prepopulate_factory` | ip/port/channel 硬编码 | 待删除（第4节清单） |

**已发现的漂移**：

| 设备 | core.py 硬编码 | registry（正确） | config.json（部分） |
|---|---|---|---|
| `RB2` | `ip="192.168.1.23"` ❌ | `ip="192.168.1.24"` ✅ | 无条目 |
| `AWGGenerator` | `ip="192.168.1.22"` ❌（USB设备无IP） | `address=USB0::...` ✅ | `TCPIP::192.168.1.22::inst0` |
| `VSG_RohdeSchwarz_SMM100A` | `ip="192.168.1.28"` ❌ | `address=USB0::...` ✅ | 无条目 |
| `AWG_Vx` | 无条目 | `GPIB0::10::INSTR` ✅ | `GPIB::10`（缺::INSTR） |
| `VSG_Sinolink`（config.json） | — | 正确名：`VSG_SinolinkSLVS44A` | 键名错位 |

---

## 二、单一数据源方案

### 2.1 确立原则

```
registry（instrument_registry.json）= 设备元数据唯一权威
    ├── ip / port / address（网络/VISA 地址）
    ├── driver（socket/pyvisa/Serial/PulseStreamer/...）
    ├── channel（SDG 通道号）
    ├── cmd_table / scpi_family（协议族）
    ├── mode（fake/real）
    └── labels（AWG_electrodes 子设备）

config.json devices 段 = 运行配置覆盖层（仅 mode）
    └── {"<device>": {"mode": "fake|real"}}  # 可选，无则继承 registry 默认

core.py _prepopulate_factory = 设备类型注册（仅 adapter 类 + 特异参数）
    └── register(name, AdapterClass, channel=1, device_name="...")  # 无地址
```

### 2.2 各来源职责

**registry（事实源）**：设备元数据，不含业务逻辑
- sim 模式：`_build_kwargs()` 从 spec 提取 ip/port/address
- wiring：`instrument_registry._t5_socket_routes` / `_t5_visa_routes` 均来自 registry
- adapter：`RB1Adapter._lookup_registry_address()` 读 registry
- **结论**：所有实际消费者已从 registry 读地址，core.py 硬编码是冗余的事实源

**config.json devices 段**：本应只管 mode 覆盖
- `device_mode(name)`：返回 `config["devices"][name]["mode"]`，无则 fallback 到 registry
- `device_address(name)`：废弃（零外部调用，仅 1 条注释示例）；`gui/config.py:19` 注释示例保留

**core.py `_prepopulate_factory`**：只注册 adapter 类，不含地址
- `register(name, Class, channel=N, device_name=name)` — 无 ip/port/address
- 地址由 `DeviceBridge._build_kwargs(spec)` 从 spec 动态提取
- 需要确认：`ElectrodeAdapter(device_name=name)` 的 `device_name` 是 adapter 内部参数，不是 registry key——registry 中的 AWG_electrodes 子设备（V000-V111）是 wiring 层的路由，与 adapter 工厂无关

### 2.3 迁移路径（零停机）

1. **修改 `config.json` devices 段**：删除 address，保留 mode（可选）
2. **删除 core.py 硬编码地址**：改 `register(name, Class, ip=..., port=...)` → `register(name, Class, channel=..., device_name=...)`
3. **验证**：G0-G3 + G1b（18项冒烟）+ `validate_registry.py` 全绿

---

## 三、数据侧实施

### 3.1 config.json 修正

**修正项（与 registry 比对）：**

| 设备 | registry 地址 | config.json 原地址 | 修正后 |
|---|---|---|---|
| `dir_sequences` 键重复 | J1 删除项2 | 第1个 `{default: C:/Users/CHADOQ/...}` | 删除第1个 |
| `AWG_Vx` | `GPIB0::10::INSTR` | `GPIB::10` | **修正为 `GPIB0::10::INSTR`** |
| `AWG_Vy` | `USB0::0x0957::0x2C07::MY52810696::0::INSTR` | `USB::0x0957::0x2C07::MY52810696` | **补全 INSTR 后缀** |
| `AWG_Vz` | 同 AWG_Vy | 同上 | 同上 |
| `BlueEOM` | `192.168.1.19:5025`（registry用ip/port分开） | `TCPIP::192.168.1.19::5025` | **改为 ip/port 分离格式** |
| `RedEOM` | `192.168.1.45:5025` | `TCPIP::192.168.1.45::5025` | 同上 |
| `RamanEOM` | `192.168.1.16:2000` | `TCPIP::192.168.1.16::5025` | **修正 port=2000** |
| `V000-V111` | 从 `AWG_electrodes.labels` 来 | `TCPIP::192.168.1.{33,32,34,35}::5025` | **改为 ip/port** |
| `AWGGenerator` | `USB0::0x0957::0x5407::MY53700323::0::INSTR` | `TCPIP::192.168.1.22::inst0` | **修正为 USB 地址** |
| `VSG_Sinolink` | `VSG_SinolinkSLVS44A` + `192.168.1.27` | 键名错 | **改为 `VSG_SinolinkSLVS44A`** |
| `PulseStreamer` | `192.168.1.5:8050` | `TCPIP::192.168.1.5::8050` | 同 BlueEOM 修正 |
| `NI_DAQ` | `Dev1/Dev2` | 同 | 无需修正 |

**设计决策：**

`device_address()` API 保留（注释示例需要），但数据从 config.json 读：
- **理由**：`device_address()` 仅在 config.json 有定义；无外部调用方（grep 零引用）
- registry 的地址才是真机引用；config.json 仅在 real 模式下参考
- 两份数据完全对齐后，`device_address()` 查询 config.json 与 registry 一致

### 3.2 registry 确认

| 设备 | 审计问题 | 结论 |
|---|---|---|
| `RB2` | core.py 硬编码 `.23`，registry `.24` ✅ | registry 正确；core.py 错误 |
| `AWGGenerator` | core.py 硬编码 `.22`，registry USB ✅ | registry 正确；core.py 错误 |
| `VSG_SMM100A` | core.py 硬编码 `.28`，registry USB ✅ | registry 正确；core.py 错误 |
| `VSG_SMM100A` | `.28` IP 全库无第二出处 | IP `.28` 应从 core.py 删除；USB 地址保留 |
| `VSG_KSWVSG02` | registry `192.168.1.27` 与 VSG_SinolinkSLVS44A 同一 IP | ✅ 两台不同设备同 IP（双连接）合理 |
| `RamanModAWG` | ip = "TBD" | ✅ 标注 IP 待定，sim 模式不受影响 |

---

## 四、core.py 修改清单（t61 执行）

> **注意**：以下修改由 t61（minimax27-g1）执行，t60 仅产出清单。
> 纪律：不碰 core.py；只做数据侧统一 + 方案文档。

### 4.1 删除硬编码地址（L836–L904）

**L843–L845**（EOM）：

```python
# 删除（地址从 spec 提取）：
_AdapterFactory.register("BlueEOM",  BlueEOMAdapter,  ip="192.168.1.19", port=5025)
_AdapterFactory.register("RedEOM",   RedEOMAdapter,   ip="192.168.1.45", port=5025)
_AdapterFactory.register("RamanEOM", RamanEOMAdapter, ip="192.168.1.16", port=2000)   # ← port 也要改

# 保留（adapter 类）：
_AdapterFactory.register("BlueEOM",  BlueEOMAdapter)
_AdapterFactory.register("RedEOM",   RedEOMAdapter)
_AdapterFactory.register("RamanEOM", RamanEOMAdapter)
```

**L849–L851**（MW）：

```python
# 删除 address：
_AdapterFactory.register("MWCarrier",    MWCarrierAdapter,    address="GPIB::19")
_AdapterFactory.register("MWGenerator_1", MWGenerator1Adapter, address="GPIB::23")
_AdapterFactory.register("MWGenerator_2", MWGenerator2Adapter, address="GPIB::24")
```

**L862–L867**（AWG，蓝/红 AOM）：

```python
# 删除 ip/port：
_AdapterFactory.register("AWGGenerator",   BlueAWGAdapter, device_name="AWGGenerator", ip="192.168.1.22", port=5025, channel=1)  # ← IP 错误
_AdapterFactory.register("AWG_BlueAOM",   BlueAWGAdapter, device_name="AWG_BlueAOM", ip="192.168.1.22", port=5025, channel=1)    # ← IP 错误
_AdapterFactory.register("AWG_RedAOM",    BlueAWGAdapter_CH2, device_name="AWG_RedAOM", ip="192.168.1.22", port=5025, channel=2)  # ← IP 错误
```

**L871**（VSG）：

```python
_AdapterFactory.register("VSG_RohdeSchwarz_SMM100A", SM100AAdapter, ip="192.168.1.28", port=5025)  # ← .28 无出处，删除
# 保留：register("VSG_SinolinkSLVS44A", VSGAdapter)  # 无 ip/port → 从 spec 取
```

**L892–L904**（RF 设备，RB2 IP 是主要漂移）：

```python
# 修正 RB2：
_AdapterFactory.register("RB2", RB2Adapter, ip="192.168.1.23", port=5025, channel=2)  # ← 错：.23
# 应为：_AdapterFactory.register("RB2", RB2Adapter, ip="192.168.1.24", port=5025, channel=2)

# 其余 RF 设备（ip/port 多数正确，但应统一删除）：
_AdapterFactory.register("TrapRF",           TrapRFAdapter,       ip="192.168.1.18", port=5025, channel=2)
_AdapterFactory.register("MovingTweezer",    MovingTweezerAdapter, ip="192.168.1.18", port=5025, channel=1)
_AdapterFactory.register("CoolmotAOM",       CoolmotAOMAdapter,   ip="192.168.1.11", port=5025, channel=1)
_AdapterFactory.register("CoolpushAOM",      CoolpushAOMAdapter,  ip="192.168.1.11", port=5025, channel=2)
_AdapterFactory.register("Repump",            RepumpAdapter,       ip="192.168.1.2",  port=5025, channel=1)
_AdapterFactory.register("RamanRepump",      RamanRepumpAdapter,  ip="192.168.1.2",  port=5025, channel=2)
_AdapterFactory.register("OpticalPumpingRF", OPAdapter,          ip="192.168.1.31", port=5025, channel=2)
_AdapterFactory.register("PushOP",           PushOPAdapter,       ip="192.168.1.31", port=5025, channel=1)
_AdapterFactory.register("RB1",             RB1Adapter,          ip="192.168.1.23", port=5025, channel=1)
# RB2 ← 已修正
_AdapterFactory.register("RB3",             RB3Adapter,          ip="192.168.1.24", port=5025, channel=1)
_AdapterFactory.register("AddressingRF",     AddressingAdapter,   ip="192.168.1.24", port=5025, channel=1)
_AdapterFactory.register("AddressingXY",      AddressingXYAdapter, ip="192.168.1.7", port=5025)
```

### 4.2 修改后 register 签名

所有 `_AdapterFactory.register()` 调用统一为：

```python
_AdapterFactory.register("<registry_key>", <AdapterClass>)
# adapter 类内部通过 spec（从 registry 加载）获取 ip/port/channel
```

**无需传递 channel/device_name 的设备**（adapter 自己读 spec）：
- BlueEOMAdapter / RedEOMAdapter / RamanEOMAdapter
- MWCarrierAdapter / MWGenerator1Adapter / MWGenerator2Adapter
- VSGAdapter / SM100AAdapter
- PulseStreamerAdapter
- ArduinoSyncAdapter / FreezingPulseAdapter

**需要传递 channel 的设备**（SDG 通道）：
```python
_AdapterFactory.register("RB1",             RB1Adapter,          channel=1)
_AdapterFactory.register("RB2",             RB2Adapter,          channel=2)
_AdapterFactory.register("RB3",             RB3Adapter,          channel=1)
_AdapterFactory.register("CoolmotAOM",      CoolmotAOMAdapter,   channel=1)
_AdapterFactory.register("CoolpushAOM",     CoolpushAOMAdapter,  channel=2)
# ... 其余 SDG 设备
```

**ElectrodeAdapter**（device_name 参数）：
```python
for name in ("V000", "V001", "V010", "V011", "V100", "V101", "V110", "V111"):
    _AdapterFactory.register(name, ElectrodeAdapter, device_name=name)
```

---

## 五、验证方案

### 5.1 数据侧验证
- `python tools/validate_registry.py` → PASS
- `python tools/gates.py --gate G1b` → 18/18 PASS

### 5.2 core.py 修改后验证（t61 执行）
- `python tools/gates.py` → G0–G3 ALL GREEN
- `python sim/bridge_smoke.py` → PASS
- `python sim/config_bridge_equivalence.py` → PASS

---

## 六、附：VSG_SMM100A IP `.28` 考证

审计发现 `core.py` 硬编码 `VSG_RohdeSchwarz_SMM100A ip="192.168.1.28"`，
但：
- `instrument_registry.json` 中该设备 `driver="pyvisa"` + `address=USB0::0x0AAD::0x0277::101586::0::INSTR`
- registry 的 `_t5_visa_routes` 中无 SMM100A 条目
- 全仓库 grep 无第二处 `.28` 引用

**结论**：`192.168.1.28` 是误填，真实 SMM100A 通过 USB TMC 连接，无以太网 IP。
core.py 中的 `ip="192.168.1.28"` 应删除。
