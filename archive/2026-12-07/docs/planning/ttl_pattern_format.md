# TTL / 电平图案文档格式（v2）

> 这是 `ctrl/ttl_pattern/` 背后那层"薄数据规范"：一个 JSON 对象，严格、版本化、**不含任何设备信息**。
> 机器校验在 `ctrl/ttl_pattern/spec.py`（`load_document` / `pattern_from_dict`），字段表由 `spec.documentation()` 生成。
> v2 相对 v1 的改动：通道多了 `kind`（digital / analog），`initial_level` → `initial_value`、`edges[].level` → `edges[].value`（数值，数字通道仍限 0/1）。

## 1. 设计原则

1. **只描述输出，不描述设备**：通道数、模拟范围与精度、分辨率、边沿预算由宿主注入（`Capability`），文档里没有。
2. **原点可空**：`timebase.origin` 在接入主程序前保持 `null`；没有原点时所有时刻都是"相对"，UI 显示"原点未定义"。
3. **跳变是原子**：一个边沿 =（时刻，跳变后的值）。数字通道的值是 0/1；模拟通道的值是电压（"台阶"：到那个时刻就变成这个电压）。
4. **相对优先**：边沿可以写成"参考另一个边沿 + 延时"，这是延时类硬件的原生形式；绝对时刻是退化情形。
5. **未知字段只警告**：方便向前兼容；结构错误才拒绝。

## 2. 完整示例

```json
{
  "format": "ttl-pattern",
  "version": 2,
  "timebase": {"unit_ps": 1000000, "origin": null},
  "window": 600,
  "channels": [
    {"id": "A", "kind": "digital", "name": "EOM 420", "initial_value": 0, "next_index": 3,
     "edges": [{"id": "A:0", "value": 1, "at": 100},
               {"id": "A:1", "value": 0, "at": 160},
               {"id": "A:2", "value": 1, "at": 300}]},
    {"id": "B", "kind": "digital", "name": "VSG", "initial_value": 0, "next_index": 2,
     "edges": [{"id": "B:0", "value": 1, "ref": "A:0", "delay": 10},
               {"id": "B:1", "value": 0, "ref": "A:0", "delay": 40}]},
    {"id": "Vx", "kind": "analog", "name": "Vx", "initial_value": 0.0, "next_index": 2,
     "edges": [{"id": "Vx:0", "value": 3.4, "at": 120},
               {"id": "Vx:1", "value": -1.5, "at": 420}]}
  ],
  "dimensions": [
    {"kind": "link", "a": "A:0", "b": "B:0", "label": ""},
    {"kind": "note", "a": "A:0", "b": "A:1", "label": ""}
  ],
  "markers": [100, 160, 300]
}
```

这段的含义：A 通道在 100 µs 上升、160 µs 下降、300 µs 再上升；B 通道的两次跳变分别"跟着 A:0"各偏 10 µs 和 40 µs；Vx 在 120 µs 变成 3.4 V、420 µs 变成 −1.5 V；窗口 600 µs。

## 3. 字段表

| 字段 | 类型 | 必需 | 说明 |
| --- | --- | --- | --- |
| `format` | string | 是 | 固定 `"ttl-pattern"` |
| `version` | int | 是 | 当前 `2` |
| `timebase.unit_ps` | int > 0 | 是 | 一个 tick 等于多少皮秒（设备分辨率） |
| `timebase.origin` | string \| null | 是 | 原点声明；接主程序前保持 `null` |
| `window` | int > 0 | 是 | 窗口长度（tick），半开区间 `[0, window)` |
| `channels[]` | array | 是 | 顺序即界面顺序 |
| `channels[].id` | string | 是 | 通道标识，稳定唯一 |
| `channels[].kind` | `"digital"` \| `"analog"` | 否 | 缺省 `"digital"` |
| `channels[].name` | string | 否 | 显示名 |
| `channels[].initial_value` | number | 是 | t=0 时的值：数字 0/1，模拟电压（V） |
| `channels[].next_index` | int ≥ 0 | 否 | 下一个边沿序号；缺省按已有 id 推导 |
| `channels[].edges[]` | array | 是 | 按时间递增（可按引用相对定位） |
| `edges[].id` | string | 是 | 通道内稳定唯一，惯例 `通道:序号` |
| `edges[].value` | number | 是 | 跳变后的值：数字 0/1，模拟电压（V） |
| `edges[].at` | int | 二选一 | 绝对时刻（tick） |
| `edges[].ref` | string | 二选一 | 参考边沿 id |
| `edges[].delay` | int | 二选一 | 相对参考的延时（tick，可为负） |
| `dimensions[]` | array | 否 | 尺寸标注，纯显示 |
| `dimensions[].kind` | `"link"` \| `"note"` | 是 | 约束型 / 派生型 |
| `dimensions[].a` / `.b` | string | 是 | 起止边沿 id |
| `dimensions[].label` | string | 否 | 自定义文字 |
| `markers[]` | int | 否 | **只用于编辑的列分隔**，不产生值变化 |

## 4. 语义

- **值函数**：`value(t)` = 初始值，之后依次取"时刻 ≤ t 的最后一个边沿"的值。
  - 数字通道：0/1，画成高/低电平；`invert` 由把 0/1 全部取反表达，不另设字段。
  - 模拟通道：电压（V），画成阶梯；相邻台阶之间的"跳变"由边沿时刻定义，**段内恒定**（要不要硬件插值是适配层的事）。
- **解析**：绝对边沿直接取值；相对边沿沿 `ref` 链累加 `delay`，必须收敛到绝对边沿。链上成环 → `CycleError`。
- **窗口**：定义在 `[0, window)`；`window` 之外没有意义。
- **列边界**：表格视图的列 = `{0, window} ∪ 所有边沿时刻 ∪ markers`。markers 让"某一步没有任何值变化"也能占一列。
- **尺寸标注**：`link` 与真实数据同步（`b.ref = a`、`b.delay = t_b - t_a`），删掉标注会解除引用；`note` 只是量一下，不可编辑。

## 5. 校验

**错误（拒绝加载）**：`format`/`version` 不符；`timebase` 缺失或 `unit_ps ≤ 0`；`window ≤ 0`；`channels` 为空或 id 重复；通道类型未知；数字通道的值不是 0/1；边沿 id 重复；`at` 与 `ref+delay` 同时给或都不给；值不是有限数；边沿时刻重合/递减/越界/为负；边沿不改变值；标注引用不存在的边沿；引用成环；markers 越界。

**警告（照常加载）**：未知字段（已忽略）；模拟值不在设备精度格上（由 `Capability.warnings` 报告，文档本身不拒绝）。

## 6. 设备能力（不在文档里，由宿主注入）

| 项目 | 说明 |
| --- | --- |
| `digital_channel_ids` / `analog_channel_ids` | 设备声明的通道；UI 按声明建通道 |
| `analog_range_v` | 模拟范围（如 ±10 V） |
| `analog_resolution_v` | 模拟精度（台阶量化） |
| `unit_ps` | 时间量化 |
| `max_edges_per_channel` | 每通道边沿预算（单沿设备 = 1） |
| `max_window_ticks` | 最大时长 |
| `default_initial_level` / `default_initial_voltage` | 新通道初值 |

`Capability.check(pattern)` 把这些对不上时变成可读的告警（例如"通道 Vx 的 12 V 超出 -10..10 V"），`Capability.quantize_voltage()` 负责把用户输入吸附到精度格上。
