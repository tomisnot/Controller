# 时序设备通用前端模板（timing_ui）

这是一个**模板**，不是 DAQ 专属：通道数、单位、设备、初始电平全来自数据。DAQ 只是第一个实例。

## 已经就位的

- **边是真值**：`Line = 初值 + 有序的边`，每条边要么绝对时刻，要么 `ref + delay`（关系）。`Plan.resolve()` 沿引用链算绝对时刻，成环即拒（`TimingError`）。
- **视图是派生的**：胶囊、表格列、信号轨迹都从同一份边渲染；`Plan.intervals()` 返回“开着的那几段”，带着两端的边 ID。切换视图不会丢关系——关系根本不在视图里。
- **三种模式**：`区间`（胶囊）、`表格`（等宽列 + 列头时长）、`信号`（电平轨迹）。布局相同：同样的车道、表头、刻度、自适应行高（`可用高度 ÷ 通道数`）。
- **接设备**：右键通道头 →「选择设备」，弹窗默认选中当前设备，关掉无事，选别的就换；解除绑定在弹窗里。
- **编译**：`to_pattern(plan)` 把边解析成 `ctrl.ttl_pattern` 的图案（同刻度去重、t=0 并进初值）。
- **快照**：`snapshot.to_spec/from_body` 仍然按硬件口径（绝对边沿）出入；关系是前端内部逻辑，暂不导出。

```
D:\python310\python.exe ctrl\timing_ui\launch.py --registry data\device_manager\registry.json
```

## 关系怎么改

信号模式里点到一条边，浮窗给出三样东西：**参考**（绝对 / T0 / 任意其它边）、**延时**、**绝对时刻**。

- 选参考 + 延时 → `with_relation`：关系保留，绝对时刻由参考算出来；
- 改成绝对 → `with_edge_absolute`：断开参考，钉死时刻；
- 拖动/改端点 → `with_edge_time`：有参考的边改的是**延时**，不是时刻。

表格里改列时长、胶囊里拖边沿，走的都是同一条路，所以关系不会因为换视图或拖动而丢。

## 还没做完的（别当成品用）

1. 关系与边在三种视图里一致，但**表格的列头还没有“关系”标记**（哪一列是 ref+delay 的产物看不出来）。
2. 快照只按硬件口径存绝对边沿；关系不出差旅，重载后所有边都是绝对的。
3. 测试 51 项已接入 `check/run.py timing_ui`。

## 定位

给 DG（边沿型）、PulseStreamer（整段序列型）、DAQ（区间型）共用：三种参数化都是同一份边的不同画法。
## 设备块：一个设备就是一个块

```python
from ctrl.timing_ui.blocks import build_block, ParamBlock, ComplexBlock
block = build_block(device, values={}, parent, factory=host_factory)
block.changed.connect(on_value)      # (device_id, key, value)
block.editRequested.connect(on_edit) # (device_id) 打开专用面板
```

- **简单设备** → `ParamBlock`：一行一个参数（label / 输入 / 单位）。
- **复杂设备** → 宿主的 `factory(device, values, parent)` 返回它自己的块；没有 factory 时用 `ComplexBlock` 占位（“打开专用面板”）。
- 通道表头悬停 → 浮窗里放的就是这个块（`BlockPopup`），表头会高亮。
- 未来的设备参数配置页放同一个块：宿主只拿到 `QWidget` 和两个信号，不需要知道里面是什么。
- 快照与注册都带着 `kind`，所以块的分派不靠猜。
