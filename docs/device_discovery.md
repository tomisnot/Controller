# 设备扫描发现与自动装配（P1a）

> 依据：docs/device_management_implementation.md §二/§六（B 类架构 P1）
> 实现：`bridge/device_discovery.py`（t69）+ `_prepopulate_factory` 装配切换
> 状态：v0.1（P1a 落地，P1b 三元路由并行中，P1c 联调）

---

## 一、机制

### 1. 扫描（发现器）

`bridge/device_discovery.py`：

```
discover_adapter_classes()     扫描 devices/adapters/*.py → {类名: 适配器类}
discover_device_registrations() 类说明书 → 装配清单 {登记名: (类, 构造特异 kwargs)}
compare_with_baseline()        与 limb_map 装配基线比对（等价门禁用）
```

扫描规则：
- 只收 **DevicePort 子类**、类名不以 `_` 开头、且**本模块定义**（排除 import 进来的
  SetpointPort 等）
- **基类过滤**：被其他发现类继承且**无自身真实设备名**的类剔除
  （SiglentSDGAdapter 的 DEVICE_META.name="AWG" 是占位 → 剔除；
  VSGAdapter 的 DEVICE_NAME="VSG_SinolinkSLVS44A" 是真设备 → 保留）

### 2. 名字来源（解析顺序）

| 来源 | 类属性 | 适用 |
|---|---|---|
| 1 | `DEVICE_NAMES`（tuple） | 多实例类（BlueAWGAdapter → AWGGenerator/AWG_BlueAOM） |
| 2 | `DEVICE_META["name"]` | awg/vsg 复杂族 |
| 3 | `DEVICE_NAME` | eom/rf/rf_extra/serial/pulse |
| 4 | `device_name`（小写类属性） | mw |
| 5 | 电极 labels 协调（`_registry_labels()`） | ElectrodeAdapter → V000-V111 |

### 3. 构造特异 kwargs

- `device_name`：类 `__init__` 接受时传（electrode/awg/mw）
- `channel`：`DEVICE_META.connection.channel` 非空时传（rf/rf_extra）
  - registry 设备：`_build_kwargs` 会用 `spec.channel` 覆盖（现状不变）
  - registry 外设备：类 `DEFAULT_CHANNEL` 兜底（与旧显式表一致）

### 4. 装配（core.py `_prepopulate_factory`）

1. **① 说明书驱动登记**：`discover_device_registrations()` → 注册（替代 limb_map 显式表；
   LIMB_ADAPTERS 仅作等价基线，不一致时 WARNING）
2. **② 数据驱动分支**：`build_adapter_registrations()`（registry 协调，保留）
3. **③ 等价核对** + **S5 门禁**（validate_registry）：发现结果键集/类映射 == LIMB_ADAPTERS

## 二、等价性

- 发现登记 **38 项 == LIMB_ADAPTERS 38 项**（键集 + 类映射，S5 断言）
- kwargs 行为等价由 G1b 适配器冒烟（C4A-C4E2 + bridge_smoke）运行时把关
- `_REGISTRY` 键集不变 → 装配后 status/连接行为不变

## 三、新增设备如何被自动识别（用户流程）

1. 在 `devices/adapters/<family>.py` 定义适配器类（DevicePort 子类）
2. 写说明书：
   ```python
   class NewDeviceAdapter(SetpointPort):
       DEVICE_NAMES = ("NewDevice",)                      # 或 DEVICE_META.name / DEVICE_NAME
       DEVICE_META = dict(kind="simple", connection=dict(
           driver="socket", ip="192.168.1.99", port=5025, channel="C1"))
       _PARAMS = {"frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True)}
   ```
3. **无需改 limb_map / registry 人工登记**——扫描即登记（冒烟 D6 演示：加临时模块 →
   扫描出现 → 删除 → 消失）
4. 门禁：`python tools/validate_registry.py`（S4 说明书一致性 + S5 发现等价）过

## 四、与 P1b（三元路由）分工

- **P1a（本步）**：bridge 侧装配读说明书 connection（`DEVICE_META.connection`，
  ip/port/channel 三元已就位）
- **P1b（并行）**：sim/wiring 路由 + 适配器后端连接携带 channel
- **P1c**：统一联调（装配 × 路由 × sim 引擎）

## 五、冒烟

`sim/device_discovery_smoke.py`（DISCOVERY_SMOKE_RESULT=PASS）：
D1 扫描/等价 / D2 电极 8 名 / D3 AWG 额外登记类 / D4 RF channel 语义 /
D5 运行时 _REGISTRY + status / D6 新设备目录识别（加即现、删即消，无残留）
