# 电平图案模块（数字 + 模拟）

与 `ctrl/waveform_editor` 同级、**与设备/驱动无关**的多通道输出编辑器。DO（电平网格）、DG（单沿）、PulseStreamer（多脉冲边沿）是它的数字实例；带模拟输出的设备用同一份文档描述"电压台阶"。差别只在宿主注入的**能力参数**。

```powershell
D:\python310\python.exe D:\code-nosync\实验室控制代码\Controller\ctrl\ttl_pattern\preview.py
D:\python310\python.exe -m unittest check.test_ttl_pattern_model check.test_ttl_pattern_views -v
```

双击本目录的 `preview.cmd` 也行。演示里有四种设备形状：电平网格 24 路 / 1 µs、边沿列表 8 路 / 1 ns、单沿 8 路 / 5 ps、**数字 8 路 + 模拟 4 路 / 1 µs / ±10 V / 0.01 V**。

## 1. 一份文档，两个视图

| | 表格模式 | 信号模式 |
| --- | --- | --- |
| 数字通道 | 格子填 0/1（点击翻转） | 高低电平 + 脉冲 |
| 模拟通道 | 格子填**电压数字**（双击改） | **电压台阶**（阶梯线） |
| 编辑对象 | 段边界 + 格内值 | 单个跳变（时刻、电压） |
| 隐含操作 | 改一段时长 ⇒ 后面整体平移 | 拖一个沿 ⇒ 只动它和跟随它的沿 |

两个视图读写**同一个** `TTLPattern`；切换模式不改变任何数值。

![表格模式](../../docs/ttl_pattern/shots/mixed_table.png)

![信号模式](../../docs/ttl_pattern/shots/mixed_signal.png)

## 2. 交互

**信号模式**

- 拖数字沿 = 改时刻（相对沿保留引用，只改延时）
- 拖模拟沿 = **横拖改时刻、竖拖改电压**（电压吸附到设备精度）
- **Ctrl+点两个沿** = 建立**关系**（第二个沿在时间上跟随第一个，实线 `⇥`）；上游一动下游跟着动
- **Shift+点两个沿** = 派生**标注**（虚线灰，只量不改）
- 双击尺寸标签 = 输入时间差；`Del` 删除；方向键微调 1 tick（Shift = 10）；`F` 适应窗口；滚轮缩放；中键平移
- 绝对时刻/电压写在通道内，两个沿之间的关系放在顶部尺寸条

**右侧边栏（信号模式）**

- 下拉选通道，列出该通道**全部跳变**：时刻 / 值（0-1 或 V）/ 关系（`绝对` 或 `← 参考 +延时`）
- 双击"时刻"或"值"直接改；`+ 新增` 在末尾加一个跳变（模拟通道自动取一个不同的电压）；`− 删除`
- 画布与列表双向选中同步

**表格模式**

- 点数字格子翻转该段电平；相邻段保持原样（自动补上升/下降两个沿）
- 模拟格子直接显示电压，双击输入（自动吸附到精度格、夹在设备范围内）
- "时长"行直接改数字，后面所有边界跟着平移
- 插入/删除段 加减列边界（`markers`），不改变任何值
- 反转通道 = 数字通道 0/1 全部取反（模拟通道拒绝）

## 3. 模型

一个通道 = **初始值 + 有序跳变**，通道有类型：

```
channel = { id, kind: digital | analog, name, initial_value, edges[] }
edge    = { value, at }  |  { value, ref, delay }
pattern = { timebase(unit_ps, origin), window, channels[], dimensions[], markers[] }
```

- 数字通道 `value ∈ {0,1}`；模拟通道 `value` 是电压（V）。
- `at` 与 `(ref, delay)` 二选一；相对引用构成 DAG，成环直接拒绝。
- 完备性：类型 + 初始值 + 有序跳变 + 窗口 + 量化 ⇒ 每个通道在任意时刻的值唯一确定。
- 所有编辑走"复制 → 校验 → 提交"，被拒绝的编辑不会破坏文档。

公开的编译出口（给后端用，模块自己不碰设备）：

| 方法 | 产物 | 适配 |
| --- | --- | --- |
| `samples()` | 每通道每 tick 一个值（0/1 或 V） | 采样型设备、波形生成 |
| `segments()` | 段 + 每通道值 | 表格视图 / 逐段下发 |
| `single_edges()` | 每通道唯一跳变的 tick | 单沿设备（DG） |
| `absolute_edges(ch)` | `[(tick, value, edge)]` | 边沿型设备（PS） |

## 4. 数据格式

薄规范见 [docs/ttl_pattern_format.md](../../docs/ttl_pattern_format.md)（v2：`kind` + `value`），机器实现在 `spec.py`：严格 JSON、版本化、无设备信息，`origin` 未接入前保持 `null`。

```python
from ctrl.ttl_pattern import spec
text = spec.dumps(pattern)                 # 导出
result = spec.loads(text)                  # 导入：result.ok / result.issues
```

## 5. 设备能力（宿主注入）

```python
from ctrl.ttl_pattern import TTLPatternEditor
from ctrl.ttl_pattern.capabilities import MIXED

capability = MIXED   # 示例；真实值由设备声明给出
editor = TTLPatternEditor(capability.make_pattern(window=970), capability)
editor.changed.connect(mark_dirty)
editor.messageRaised.connect(status_bar.showMessage)
```

| 字段 | 作用 |
| --- | --- |
| `digital_channel_ids` / `analog_channel_ids` | UI 按声明建通道（可以同时有） |
| `analog_range_v` | 模拟范围，决定竖直映射与越界判定 |
| `analog_resolution_v` | 模拟精度，输入与拖动都吸附到这格 |
| `unit_ps` | 时间量化 |
| `max_edges_per_channel` | 每通道边沿预算（单沿设备 = 1） |
| `max_window_ticks` | 最大时长 |
| `default_initial_level` / `default_initial_voltage` | 新通道初值 |

模块不创建 `QApplication`、不起线程、不发任何命令；`Capability` 里没有驱动逻辑，只有"能表达什么形状"。原点与下发时机属于上层调度。

## 6. 文件

| 文件 | 用途 |
| --- | --- |
| `model.py` | 纯模型：数字/模拟通道、解析、结构编辑、校验、编译出口 |
| `spec.py` | 文档格式 v2：字段表、严格解析、错误/警告 |
| `capabilities.py` | 能力注入与四个示例预设（数值必须由设备覆盖） |
| `signal_view.py` | 信号视图：数字电平 / 模拟阶梯、可拖沿、尺寸线 |
| `table_view.py` | 表格视图：段列、0/1 格、电压格 |
| `edge_list.py` | 右侧跳变列表：查看/新增/删除/改时刻/改值 |
| `widget.py` | 可嵌入组件：两视图切换、状态、导入导出 |
| `samples.py` | 四种设备形状的示例图案 |
| `demo.py` | 独立演示宿主 |
| `preview.py` / `preview.cmd` | 独立演示入口 |

验证在 `check/test_ttl_pattern_model.py`、`check/test_ttl_pattern_views.py`（70 项）。

## 7. 已知边界

- **列边界来自 `markers`**：某一步既无值变化又无 marker 时不会单独成列。
- **不允许负时刻**：文档拒绝 `t<0`；需要负值时由上层用 `shift_to_origin()` 平移原点。
- **模拟通道只描述"段内恒定的台阶"**：段间要不要线性插值、采样率多少，由后端编译决定，模块不承诺。
- **数字通道才有 invert**；模拟通道的"反转"没有物理定义，直接拒绝。
