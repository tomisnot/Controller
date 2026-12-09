# 命令模型（补完第 1 条）

2026-12-07 · 依据 `run_snapshot/compiler.py`、`device_manager/kernel.py`、`timing_ui`。

## 1. 命令的结构

> 命令 = （时间，设备，通道或参数，值，归属）

分两类，都是“运行前配置”的产物：

| 类型 | 字段 | 例子 |
| --- | --- | --- |
| 参数命令 | `device`，`parameter`，`target`，`unit`，可选 `expression/bindings` | `rb1/frequency = 6834 MHz` |
| 时序命令 | 时序 `device`，`channel`，`interval[start_ns,end_ns)` 或边沿，`value`，可选 `binding` | `do_mot: [200µs, 52.4ms) = 1` |

再加两样把命令连成系统：

- **触发关系**：`(source, target)`，如相机 `exposure` → DAQ `start`；
- **计划**：开始方式、停止意图、`on_abort`、重复/扫描。

快照里的实际形态（`compiler.prepare` 的槽）：

```json
{"parameters": [{"path": "rb1/frequency", "target": ..., "unit": "MHz"}],
 "timing": [{"device": "daq", "form": "edges", "clock": "internal", "resolution_ns": 1,
             "channels": [{"id": "do_mot", "initial": 0,
                           "edges": [{"id": "do_mot:1", "at_ns": 200000, "value": 1},
                                     {"id": "do_mot:2", "at_ns": 52400000, "value": 0}]}],
             "triggers": [{"source": "camera.exposure", "target": "daq.start"}]}]}
```

**时间的两种写法**：编辑时允许“参考某条边 + 延时”（相对），编译后快照里固定为绝对 ns。关系是命令的来源，不是命令的最终形态。

## 2. 命令集不等于系统行为：还有四个约定槽

`prepare` 的槽：`devices / parameters / tasks / timing / compiled / externals / plan / stop / environment / expect / uncontrollable`。其中：

- `externals`：外部程序（Detector/SLM）不是命令驱动，靠“声明 + 就绪 + 超时”参与；
- `stop`：停止意图与中止策略；
- `environment`：核心版本、模块、机器；
- `expect`：产物、终态；
- `uncontrollable`：编译时识别出的不可控项。

所以“命令集唯一确定系统干什么”要改成：**快照唯一确定**——命令集 + 这些约定槽，才算可复现。

## 3. 配置的“完成”由编译判定

界面说“配好了”不算数。编译期检查：量程、分辨率格点、同类通道号唯一、时序角色不成环、无命令通道不能有可写参数、外部门控必须有 ready 声明。任何一条不过，快照提交就被拒。

## 4. 命令与证据

- 命令有 `request_id` + 指纹，重放不重复执行；
- 执行留下 `setpoint / dispatched / confirmed / observed` 四段证据；
- 快照是“要发生什么”，运行记录是“实际发生了什么”。两者不能混，也不能互相替代。

## 5. 名称与身份

- 命令用设备 `id` 与通道 `id` 引用；`id` 退役不复用；
- 改名、改类别属于呈现变更，不该改变命令集（快照哈希应排除 label/category——待办）；
- 换端点、换驱动版本、换通道、换参数范围，都是新的命令集，必须是新快照。

## 6. 两个未定

1. **重复与扫描**：快照有 `plan/expect`，但“重复几次、扫哪些点”的语义还没写进命令模型；扫描点目前靠外部批次。
2. **时间零点的断言**：DG 的 T0 与 DAQ 的 t=0 只靠接线绑定，注册里没有“它们同源”的声明；跨设备时间关系目前靠人保证。
