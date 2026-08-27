# 设备说明书单表格式（_PARAMS / _COMMANDS）— P0a 定稿

> 依据：docs/device_management_implementation.md §一/二（B 类架构）＋ 原则五（说明书驱动一切）
> 状态：v0.1（t65 P0a 定稿，供 P0b 四族迁移引用）
> 位置：适配器类内元信息（写 adapter.py 时一并写，属正常部分）

---

## 一、`_PARAMS` 单表（参数说明书）

每个适配器类声明一个 `_PARAMS` dict：**规范名 → 元信息**。

```python
class XxxAdapter(SetpointPort):
    _PARAMS = {
        "frequency":  dict(aliases=("freq",), type="float", unit="Hz",  timing=True),
        "power":      dict(aliases=("pow",), type="float", unit="Vpp", timing=True),
        "modulation": dict(aliases=("mod",), type="enum",  options=("ON", "OFF")),
    }
```

| 键 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `aliases` | tuple[str] | 否 | 别名（提交时 `_resolve_param` 归一）；无别名表可漂移 |
| `type` | str | 是 | 控件/校验类型：`float`/`int`/`bool`/`enum`/`str` |
| `unit` | str | 否 | 显示单位（如 Hz/Vpp/MHz/DBM） |
| `options` | tuple | type=enum 时 | 枚举候选（GUI combobox 选项） |
| `timing` | bool | 否 | 可时序参数（P4 时序自动接入 `configInstru`） |

### 派生方法（框架级，定义于 `bridge/ports.py::DevicePort`）

| 方法 | 返回 | 用途 |
|---|---|---|
| `_declared_param_names()` | list（有序） | GUI 参数表显示序（_PARAMS dict 序） |
| `_supported_params()` | set | 规范名集合（显示/校验） |
| `_resolve_param(name)` | str\|None | 别名→规范名；都不在 → None（调用方报"不支持"） |
| `_timing_params()` | list | `timing=True` 的参数（P4 时序接入） |
| `_param_meta(name)` | dict\|None | `{type, unit, options, timing}`（控件渲染） |

### 兼容层（渐进迁移，P0b 按族迁移前现有适配器不改也能跑）

无 `_PARAMS` 的旧适配器（仅 `_SUPPORTED_PARAMS`/`_BASE_PARAMS`/`_EXTRA_PARAMS`/
`_PARAM_ALIASES`）：
- `_declared_param_names()` 按 旧属性顺序 去重派生（与 t59 GUI 行为一致）
- `_resolve_param()` 走旧 `_PARAM_ALIASES` 别名表；无表则声明内直接命中
- `_timing_params()` 返回 `[]`（旧声明无时序信息）
- `_param_meta()` 返回 `None`（GUI 回退本地 `_PARAM_META`）

迁移顺序建议（P0b）：simple setpoint 族（eom/mw/rf/serial）先写 `_PARAMS`；
complex 族（awg/vsg）保留 Python set + `COMMAND_PATTERNS`。

---

## 二、`_COMMANDS` 命令知识（setpoint 命令模板）

```python
    _COMMANDS = {
        "frequency": "{ch}:BSWV FRQ,{value}Hz",                 # 单命令模板
        "power":     ("{ch}:OUTPut LOAD,50",                    # 多命令模板（tuple 序）
                      "{ch}:BSWV AMP,{value}Vpp"),
    }
```

- 模板占位符：`{value}`（参数值）、`{ch}`（通道）、`{unit}`（单位）
- 复杂设备（波形/序列）：不写 `_COMMANDS`，保留 Python `set()` 实现 +
  暴露 `COMMAND_PATTERNS`（显式命令模式，格式由各族自定）
- P0a 仅定义约定，**不强制迁移**；sim 引擎命令表来源切换为适配器声明属后续步

---

## 三、消费端（谁读说明书）

| 消费端 | 读什么 | 现状 |
|---|---|---|
| GUI 参数表 | `_declared_param_names` + `_param_meta` | t65 已接（base_device_ui） |
| 校验门禁 | `_resolve_param` 可解析性 + 别名唯一 | t65 已接（validate_registry S4 / G1b） |
| bridge 提交 | `_resolve_param` 归一后 dispatch | P0b（适配器 set/get 迁移） |
| sim 路由/引擎 | `connection` + `_COMMANDS` | P1/P0b |
| 时序接入 | `_timing_params` | P4 |

## 四、门禁（G1b 内 S4 校验）

validate_registry.py `check_param_specs`（S4.*）逐适配器类断言：
1. **S4.1** 每个声明名 `_resolve_param(name) == name`（防 RB1 别名缺失类：声明了却不可解析）
2. **S4.2** 每个 `_PARAMS` alias 解析回其规范名（无别名漂移）
3. **S4.3** 同一别名不映射到两个不同规范名（无碰撞）

新增/修改适配器声明后必须 `python tools/validate_registry.py` 过 S4 再提交。
