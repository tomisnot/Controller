# 运行快照：给后端开发负责人的说明

版本 0.1（讨论稿）· 2026-12-06 · 读者：后端（Controller 内核 / 执行层）负责人

前端这边先按“配置即主战场”在做设备参数界面，参数配完必须落到一个**运行快照**上。这份文档只谈这个机制：它是什么、由哪些槽构成、如何规范化与取哈希、与现有内核差什么、接口怎么给、怎么验收。界面怎么呈现不在本文范围。

---

## 1. 一句话

> **一次运行快照是一份自包含、不可变、可寻址的值。给定它和声明的环境，系统要做什么就是唯一的。**

三个词都要落到实处，缺一个就不叫快照：

| 词 | 含义 | 反例 |
| --- | --- | --- |
| **自包含** | 不出现“指向会变的东西的引用”；引用要么内联，要么解析成内容寻址的不可变对象 | `registry_file: "devices.yaml"`（文件会被改） |
| **不可变** | 提交即冻结；后续编辑产生新快照，旧的不动 | 编辑配置后旧 run 的“配置”跟着变 |
| **可寻址** | 规范化序列化后取内容哈希；“同一份快照”= 哈希相同 | 两次提交同样配置得到两个不同 id，无法判等 |

## 2. 三条准则

1. **唯一**：快照 + 环境 ⇒ 每台设备在什么时刻做什么、输入什么、输出到哪，唯一确定。
2. **完备**：影响执行的东西一样不缺；缺一样就执行不出来，或执行出来和预期不同。
3. **诚实**：无法唯一确定的部分（外部程序是否按时就绪、人手是否按了按钮）必须**显式标为不可控**，不假装确定。

## 3. 三类东西必须分开

| | 是什么 | 谁产生 | 可变性 |
| --- | --- | --- | --- |
| **快照** | 应然：这次实验**要**发生什么 | 提交时冻结 | 不可变 |
| **运行记录** | 实然：实际发生了什么（事件流 + 终态 + 读数） | 执行层追加 | 只追加 |
| **产物** | 结果：数据、图像、文件 | 采集/计算 | 先落盘再登记，不可覆盖 |

三者用 `run_id` 绑定。**设备的实时状态（在线、读数、当前输出）不进快照**——那是实然。快照里只有“期望状态”与“停止策略”。

## 4. 槽位（封闭清单）

“完备”不是“包含一切”，而是“包含影响执行的每一样东西”。下列 11 个槽构成封闭集：任何影响执行的数据都必须能归到其中一个槽，归不进去就是设计缺陷。

### 0 头

```json
{"schema_version": 1, "snapshot_id": "...", "hash": "sha256:...",
 "parent": null, "created_at": "2026-12-06T10:00:00+08:00",
 "author": {"kind": "human|ai|program", "id": "..."}, "reason": "为什么跑这一次"}
```

### 1 设备集

只存**注册修订**（内容寻址），不存注册文件路径。

```json
{"devices": [{"id": "vsg", "revision": "sha256:...", "label": "VSG",
   "driver": {"entry": "ctrl.devices.vsg", "version": "3.2.1"},
   "endpoint": {"kind": "tcp", "address": "192.168.1.20:5025"},
   "category": "complex", "capabilities": ["waveform", "trigger"],
   "channels": [{"id": "rf_out", "kind": "analog", "unit": "dBm", "range": [-120, 20]}],
   "resources": [{"kind": "chassis", "id": "pxie-1", "slot": 3}]}]}
```

要求：驱动**版本**、地址、能力、单位与范围都要在。换驱动版本或换地址，就是另一次实验。

### 2 参数

```json
{"parameters": [{"path": "vsg.carrier", "device": "vsg",
   "target": 16742.45, "unit": "MHz", "source": "扫描点 7",
   "expression": "trap_freq + detuning", "expanded": 16742.45}]}
```

公式与展开结果**都要**：`expression` 给人看、用于 diff；`expanded` 给执行。两者不一致时以 `expanded` 执行，并在诊断里报出差异。

### 3 任务与波形

```json
{"tasks": [{"id": "trap_ramp", "source_sha256": "...", "public": {"duration_us": 200},
   "device": "awg", "slots": ["ch1"], "calibration": "sha256:..."}]}
```

任务源码、公开参数绑定、校准链版本三者缺一不可。

### 4 时序

```json
{"timing": [{"device": "daq", "clock": "internal@1GHz", "resolution_ns": 1,
   "channels": [{"id": "do_mot", "kind": "digital", "initial": 0,
     "intervals": [{"start_ns": 0, "end_ns": 200}, {"start_ns": 110200000, "end_ns": 110220000}]}],
   "triggers": [{"source": "detector.e", "target": "daq.start"}]}]}
```

量化声明（`resolution_ns`、模拟分辨率）必须在这里，编译要用它判断越界。

### 5 编译产物

```json
{"compiled": [{"device": "daq", "channel": "do_mot", "samples": "sha256:...",
   "edges": [[0, 1], [200, 0], [110200000, 1]], "error_budget_ns": 1}]}
```

冻结“实际会发什么”，让人能核对。中间结果可标 `derived: true`（可丢弃重算），但冻结后必须与实际下发一致。

### 6 外部参与者

```json
{"externals": [{"id": "detector", "protocol": {"kind": "tcp", "address": "..."},
   "declares": ["ready", "armed", "done"], "timeout_ns": 2000000000,
   "on_timeout": "abort"}]}
```

它们不在我们的控制里，但决定成败。声明、超时与降级策略都要进快照。

### 7 扫描与批次

```json
{"plan": {"axes": [{"path": "vsg.detuning", "values": [-10, 0, 10]}],
   "points": [{"point_id": "p07", "overrides": {"vsg.detuning": 0}}],
   "repeat_per_point": 3, "order": "forward"}}
```

### 8 停止策略

```json
{"stop": {"intent": "keep|sink", "on_abort": "...", "last_output": {...}}}
```

### 9 环境

```json
{"environment": {"core": "0.4.2", "modules": {"compiler": "1.1.0"},
   "machine": "lab-pc-2", "firmware": {"daq": "2.3"}, "calibration": "sha256:..."}}
```

### 10 预期

```json
{"expect": {"points": 3, "repetitions": 3, "artifacts": ["frames", "summary.csv"],
   "terminal_state": "completed"}}
```

没有它，“跑完了”就没有定义。

## 5. 规范化与哈希

顺序：**规范化 → 序列化 → sha256**。三条规则必须先定死，否则同样配置会得到两个哈希：

1. **键序**：对象键按字典序；数组顺序有意义，不排序。
2. **数值**：时间一律**整数纳秒**；模拟量用十进制字符串（`"16742.45"`）或规范浮点，二选一并写进规范；禁止 NaN/Inf。
3. **引用**：所有外部对象（注册修订、任务源码、资产、校准）替换为内容哈希，存进 `objects` 表，`hash` 计算覆盖整张表。

```json
{"schema_version": 1, "objects": {"sha256:ab12...": "<原始内容>"}, "...": "..."}
```

## 6. 两级粒度

- **批次快照**：一次 plan 冻结一次，含轴、点序列、重复次数。
- **点快照**：由批次快照 + 该点覆盖派生，只存差异（`parent` 指批次快照），可独立复现，不依赖父快照的活对象。

500 个扫描点不需要 500 份完整拷贝；但每个点必须能单独拿出来重跑。

## 7. 静态校验（提交前必须全过）

| # | 缺陷 | 判据 |
| --- | --- | --- |
| 1 | 缺设备 | 参数/时序引用了不存在的设备 ID |
| 2 | 缺资产 | 任务源码、波形、校准的哈希在 `objects` 里找不到 |
| 3 | 悬空引用 | 触发源、通道绑定、扫描路径指向不存在的对象 |
| 4 | 越界/量化 | 值超出注册声明的范围，或落在不可实现的量化格点上 |
| 5 | 资源冲突 | 同一物理资源被两处写（同一机箱槽位、同一触发线） |
| 6 | 不可达触发 | 触发链成环，或永远等不到源 |

六类都要**定位到具体对象与路径**，且**拒绝提交**（R18：被拒的编辑不改文档）。

## 8. 不可控清单

快照里显式记录“这次实验有哪些事不归我们决定”：

```json
{"uncontrolled": [{"what": "detector.ready", "why": "外部程序自行决定"},
   "{"what": "operator.start", "why": "人工按下"}]}
```

有这张表，复现性才是诚实的：不是“保证一样”，而是“说清楚哪些地方可能不一样”。

## 9. 与现有内核的差距

已有：

- 注册修订与摘要（`device_manager/kernel.py` 的 revision / digest）
- 任务源码 sha256（`waveform_editor/tasks.py`）
- 命令请求指纹与去重（`kernel.py` 的 `request_id` + `fingerprint`）
- 文档与编译（`ctrl/workspace/document.py`、`compile.py`）

缺的是把它们**拼成一个值**：

| 缺口 | 说明 |
| --- | --- |
| 没有快照对象 | 目前是散落的活对象，没有冻结的整体 |
| 没有规范化与哈希 | 无法判等、无法 diff |
| 引用仍指向活对象 | 注册文件、任务对象、计划文档都可能被改 |
| 运行记录未与快照绑定 | run_id 与配置没有稳定的关联 |
| 没有两级派生 | 扫描点没有各自可复现的快照 |

## 10. 接口草案

命令（有副作用，需写权）：

| 接口 | 语义 |
| --- | --- |
| `snapshot.preview(spec)` | 编译 + 校验 + 估算，**无副作用**，返回产物摘要与诊断 |
| `snapshot.commit(spec, reason)` | 冻结，返回 `snapshot_id` + `hash`；同输入再提交应得到同 hash |
| `snapshot.derive(parent, overrides)` | 派生点快照 |

查询（无副作用）：

| 接口 | 语义 |
| --- | --- |
| `snapshot.get(id)` | 完整快照（可按槽分页） |
| `snapshot.compiled(id)` | 编译产物；未冻结的返回 preview |
| `snapshot.diff(a, b)` | 按槽 diff，指出“哪一次实验和哪一次不一样” |
| `snapshot.list(filter)` | 按设备、作者、时间检索 |

## 11. 验收

1. **判等**：同一配置提交两次 ⇒ 相同 hash；只改呈现（布局、颜色、选中项）⇒ hash 不变。
2. **规范化**：浮点写法、键序、单位写法变化 ⇒ hash 不变。
3. **完备**：故意删掉一个资产 ⇒ 提交被拒，诊断定位到该资产。
4. **不可变**：提交后改注册文件/任务源码 ⇒ 旧快照仍可完整读出并重跑。
5. **两级**：N 点扫描 ⇒ 1 个批次快照 + N 个点快照，点快照不含完整重复内容。
6. **独立复现**：单独拿一个点快照，不需要父快照的活动对象即可重跑。
7. **诚实**：外部参与者的不确定性出现在 `uncontrolled` 里。

## 12. 待定

1. **数值规范**：模拟量用十进制字符串还是规范浮点？建议字符串（避免二进制浮点歧义），但编译内部仍用浮点。
2. **对象表粒度**：整个注册修订作为一个对象，还是每台设备一个对象？（建议后者，diff 更细）
3. **编译产物的存放**：进快照（大）还是引用 + 摘要（小，但要保证可重算）？建议内联摘要 + 可重算，冻结时校验一致。
4. **派生的边界**：点快照允许覆盖哪些字段？建议只允许参数值与扫描轴，不允许设备集、时序结构。

## 13. 建议的落地顺序

1. 先定义 `CanonicalSnapshot` 数据结构与规范化函数（纯函数，无 IO），配一组判等测试。
2. 把现有 `Document` + 编译产物 + 注册修订接进去，产出**只读**快照；`snapshot.preview`。
3. 加 `objects` 表与内容寻址，切断对注册文件/任务对象的活引用。
4. 加 `commit` 与哈希，冻结；运行记录绑定 `snapshot_id`。
5. 加两级派生与 `diff`。
6. 静态校验六类逐条补测试。

## 14. 前端会怎么用（只作接口压力测试）

- 每次参数改动：`snapshot.preview` 拿诊断与估算，**不冻结**。
- 点“提交”：`snapshot.commit`，拿到 hash 与 id；界面显示“本次运行 = 这一份快照”。
- 运行中与结束后：`snapshot.get` + 运行记录，回答“当时到底用了什么”。
- 扫描：`snapshot.derive` 出点快照，界面只显示差异。

如果这套接口在界面上用起来别扭，说明槽位或粒度有问题，那时候改比实现完再改便宜。

## 15. 后端 v1 实装 · 2026-12-06

服务启动时装配 `ctrl.run_snapshot.RunSnapshots`。其请求为版本化领域数据，通过 Python 或现有本机 HTTP 客户端调用。设备定义取自设备服务的生效注册表。写入沿用现有写权和 AI 控制代次。带草稿提交时需要传入预览返回的 `registry_revision`。提交阶段在设备服务的锁内复核该修订，并在一次运行数据库事务中发布批次、所有点及运行回执。

### 冻结格式

- `snapshot_id` 和 `hash` 均为 `sha256:<摘要>`。摘要覆盖版本、槽位和完整对象表。提交人、时间、理由单独记在发布记录中。同一内容可被多次提交，多个运行可引用同一快照。
- 时间使用整数纳秒。参数、模拟量和采样率使用去掉多余零的十进制字符串。受支持的 SI 单位先换到统一基准，程序同时保存驱动要求的原生单位和数值类型。数组保持原顺序。
- 每台设备一份注册定义资产。设备条目保存稳定 ID 和定义摘要。驱动版本由装配时的 `DriverRegistry.register(..., version=...)` 提供。设备定义有变更时，对比结果会定位到变更字段。
- `objects` 接受 `{摘要: {"encoding": "json|utf-8|base64", "data": 内容}}`。`object_entry(value, encoding=...)` 可构造这对值。源码用原始 UTF-8 字节取哈希，二进制按解码后的字节取哈希，JSON 资产按规范化 JSON 取哈希。资产及内部内容引用都会在提交前核对。
- 点快照存父快照哈希、点 ID、发生变化的参数及对应的已编译写值。读取时从不可变父内容展开，一次只保留该点的计划。已冻结的编译值与资产可以在服务重启后直接读取。

### 提交输入

| 方式 | 输入 |
| --- | --- |
| 服务上的领域草稿 | `spec.devices` 给出登记 ID 列表，如 `["dc", "timing_demo"]`。其余字段按本规范的槽填写。参数和端口使用 `设备ID/参数或端口ID`，无歧义时也接受点分写法。 |
| 离线 Python | `prepare(spec)` 或独立的 `RunSnapshots(directory)` 接受内联的设备定义，或由 `objects` 解析的设备修订。端点使用现有注册表的 `transport` 形态。 |

可选的 `presentation` 对象仅携带布局、颜色或选中态，规范化时忽略。在线、读数和实际输出归运行记录。

每份 `timing` 记录声明设备、时钟、分辨率和通道。各通道接受区间或绝对边沿。模拟量化步长可来自注册声明或通道的 `analog_resolution`。编译固定窗口、输出初值、边沿和斜坡。分辨率格点不符会拒绝提交。触发按具体端口校验，程序启动方式记录在时序槽。

波形任务要提供源码、公开参数、校准资产，以及 `compiled` 中各槽已生成的 `{device, channel, samples, sample_rate_hz}`。预览解析任务的字面量元数据，核对波形资产和量程，然后固定标准单位的样本。波形生成由上游任务执行环境负责。公式支持用随行的 `bindings` 对简单算术复核，诊断列出差异，编译始终采用已提供的 `expanded`。

扫描点覆盖设备参数。轴的笛卡尔积或显式点序列在提交时固定，并保存每点重复数和遍历顺序。任务与时序结构复用批次冻结值。改动这两类输入时可重新提交一个批次。

### 接口与验收

正式入口使用 `python -m ctrl.device_manager --demo --data data/device_manager/snapshot-demo`。通过该数据目录的 `endpoint.json` 连接服务后，可以提交一个设置虚拟直流源的快照。

```python
from ctrl.device_manager import DeviceClient

client = DeviceClient.from_endpoint("data/device_manager/snapshot-demo/endpoint.json")
spec = {
    "devices": ["dc"],
    "parameters": [{"device": "dc", "path": "dc/ch1.voltage", "target": 1.25, "unit": "V"}],
    "environment": {"core": "1", "modules": {}, "machine": "virtual-lab"},
    "expect": {"artifacts": [], "terminal_state": "completed"},
    "stop": {"intent": "keep", "on_abort": "sink"},
}
preview = client.call("snapshot.preview", spec=spec)
assert preview["ok"], preview["diagnostics"]
run = client.call("experiment.submit", spec=spec, reason="验证虚拟设备快照",
                  request_id="example-submission-1",
                  expected_registry_revision=preview["registry_revision"], expected_hash=preview["hash"])
frozen = client.call("snapshot.get", id=run["snapshot_id"])
```

- `snapshot.commit` 发布快照。`experiment.submit` 同时创建排队中的持久运行，也可用已冻结的批次或单点 `snapshot_id` 提交重跑。同请求 ID 和同载荷重试返回原回执。
- `snapshot.get(id, slots=[...])` 可只取指定槽。对单点设置 `expand=False` 查看紧凑差异。`snapshot.derive(parent, point_id=...)` 也可按完整 `overrides` 定位已冻结的点。`snapshot.diff` 按槽返回字段差异。`snapshot.list` 可按 `device / author / since / until / kind` 筛选。
- `experiment.status` 和 `experiment.events` 读取关联运行。执行层可在进程内通过 `RunSnapshotStore` 追加证据、登记落盘产物和提交终态。登记为完成需要所有点、重复和必需产物均有记录。
- 数据目录下的 `runs/runs.sqlite3` 保存快照、资产与运行日志。结果文件先落到 `runs/artifacts/`，用内容摘要寻址，再登记到对应的 `run_id`。运行记录和产物更新不会改变配置哈希。

使用 `python check/run.py run_snapshot` 验收。覆盖判等、量纲与格点、六类静态拒绝、原子发布、500 点派生、持久重试、注册变更隔离、外部不确定性及 localhost RPC。本版提供设备无关的冻结程序和排队记录。执行器消费队列、驱动专用编码与硬件下发属于执行层接入。
