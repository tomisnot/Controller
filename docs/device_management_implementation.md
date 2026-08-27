# 设备管理架构重构实施蓝图（B 类：说明书单表 + 三件事 + 派生一切）

> 依据：docs/device_management_principles.md（原则一~八，用户拍板）
> 目标：新增设备=写 驱动/适配器/UI 三件事，其余框架从"设备说明书"自动派生。
> B 做完后回看 A 类 bug（别名/路由/命令表缺口）——多数应自然消解，最后统一验收。

---

## 一、设备说明书结构（P0 定稿核心）

每个设备一个**自包含目录**：

```
devices/<name>/
  driver.py   ① 驱动（黑盒，跟硬件/协议对话；不改）
  adapter.py  ② 适配器（翻译 + 说明书）
  ui.py       ③ UI（可选；模板 or 手写）
  __init__.py    （导出 ADAPTER/UI/DEVICE_META）
```

**说明书 = 适配器类内的元信息**（写 adapter.py 时一并写，属正常部分）：

```python
class XxxAdapter(...):
    DEVICE_META = dict(
        name="BlueEOM",
        kind="simple",                    # simple | complex | independent（开发者硬编码）
        connection=dict(driver="socket", ip="192.168.1.19", port=5025, channel=None),
    )
    # 参数单表：规范名 → {别名/类型/单位/可时序}
    _PARAMS = {
        "frequency": dict(aliases=("freq",), type="float", unit="Hz", timing=True),
        "power":     dict(aliases=("pow",), type="float", unit="Vpp", timing=True),
        "modulation":dict(aliases=("mod",), type="enum", options=("ON","OFF")),
    }
    # 命令知识（setpoint 类：命令模板声明；复杂类：保留 Python set + 命令模式）
    _COMMANDS = {
        "frequency": "{ch}:BSWV FRQ,{value}Hz",
        "power":     ("{ch}:OUTPut LOAD,50", "{ch}:BSWV AMP,{value}Vpp"),
    }
```

**要点**：
- `_PARAMS` 单表派生：支持集（GUI 显示）、别名解析（提交）、可时序标记（时序接入）、类型/单位（控件）
- `_COMMANDS`（简单 setpoint）或 Python `set()` + 暴露 `COMMAND_PATTERNS`（复杂设备）——命令知识只写一处
- `kind` 由开发者硬编码；UI 模板 or 手写自选

## 二、框架派生（消灭手工登记）

| 派生 | 从说明书 | 替代的旧物 |
|---|---|---|
| GUI 参数表/块/指示灯 | `_PARAMS` + `kind` | 现有声明驱动（已近似） |
| bridge 自动装配 | 扫描 `devices/*/adapter.py` | `limb_map.py` / core.py 硬编码 |
| sim 路由 | `connection` + channel | registry `_t5_socket_routes`（改 (ip,port,channel) 三元 key） |
| sim 引擎命令表 | `_COMMANDS`/`COMMAND_PATTERNS` | `scpi_devices.py` 命令表 |
| 时序参数项 | `_PARAMS[timing=True]` | `configInstru` 手工 + `_migrate.py` |

**要砍**：registry.json 设备登记（退化最小清单/省略）、scpi_devices 命令表、limb_map、_migrate 映射。
**保留**：sim/ 引擎本体（Engine/PatternSpec 机制不变，命令表来源改适配器声明）。

## 三、三级形态（P2）

- **simple**：模板参数表，多台进设备页网格（现状已基本成形，迁到说明书驱动）
- **complex**：单开大块（AWG/VSG——波形编辑/独立窗口入口，接 f2 谋划）
- **independent**：入口块（相机/SLM——状态灯 + 打开外部程序入口，**新实现**）

## 四、热加载全通（P3）

设备插件（driver+adapter+ui+说明书）整体 reload：扫描发现 → 校验 → 注册 → 装配 → 建块；
卸载对称（sys.modules 清理/引用释放/UI 拆除）。现仅 UI 类热加载，扩展到整包。

## 五、时序自动接入（P4）

从 `_PARAMS[timing=True]` 自动生成 configInstru 参数项 → 时序步按参数名 `bridge.set(device, param, value)`。
新设备连入时序不再手写 paramInstru 类型 / _migrate 映射。

---

## 六、兼容迁移策略（不破坏现有功能，门禁绿为硬门槛）

1. **渐进迁移**：先落 `_PARAMS` 单表（说明书画到现有适配器），保留兼容层（旧属性→新表派生），G1b 全绿
2. **按族迁移**：simple setpoint 族（eom/mw/rf/serial）先迁（命令模板化）；complex 族（awg/vsg）保留 Python set + 命令模式
3. **registry/命令表双轨过渡**：新设备用说明书，旧登记逐步移除；validate_registry 校验说明书一致性（声明↔别名↔路由↔命令）
4. **A 类 bug 自然消解点**：
   - RB1 别名缺失 → _PARAMS 单表（无别名表可漂移）
   - 同 IP 路由冲突 → connection+channel 三元路由
   - RamanEOM modulation 命令表缺口 → 命令知识在适配器（真机+sim 同源）

## 七、分步实施（每步验收按团队规范三段式）

- **P0** 说明书结构定稿 + `_PARAMS` 单表落地到现有适配器（含兼容层）→ G1b 绿
- **P1** 扫描发现 + 自动装配（替代 limb_map/registry 登记）→ G1b 绿
- **P2** 三级 UI 容器（含 independent 入口块）→ GUI 冒烟绿
- **P3** 设备插件热加载全通 → 加载/卸载无残留断言
- **P4** 时序参数自动接入 → 新设备连入时序演示 + 等价验证

最后统一验收（B+A）：全量 gates + 新设备走查 + A 类 bug 复测。
