# DAQ 模块

一台只做开关的时序设备。**编辑的对象是区间**：一条通道是一行车「车道」，车道上的色条就是它开着的那段时间。设备参数直接印在车道头上（`频率 80 MHz`），点数字就能改——参数属于设备，不属于哪一次开启。

这个模块是**独立**的：不 import `ctrl.workspace`，不依赖任何画布。给它一个 `Plan`，它画出编辑器；改它，它交回一个新的 `Plan`。所以它能原样嵌进更大的窗口。

```python
from ctrl.daq import Plan, Line, Device, Param, to_pattern
from ctrl.daq.widget import DaqEditor

plan = Plan(span_ns=419_628_000.0, resolution_ns=1000.0, lines=[
    Line("do_mot", "MOT 光", 0, "do",
         device=Device("mot", "MOT 光闸", params=[Param("delay", "延时", "ns", 0.0, 0, 1e6)])),
])
plan = plan.with_interval("do_mot", 0, 200_000)
pattern = to_pattern(plan)          # 交给 ctrl.ttl_pattern，或者交给快照的时序槽
editor = DaqEditor(plan)            # 嵌进任意 Qt 窗口
```

## 契约

| 名字 | 作用 |
| --- | --- |
| `Plan` / `Line` / `Interval` / `Device` / `Param` | 数据。所有编辑都是纯函数：`with_interval`、`with_interval_moved`、`without_interval`、`with_param`，改完自己校验 |
| `to_pattern(plan)` | 编译成 `ctrl.ttl_pattern` 的图案（数字置 0/1、模拟保留电压），越界/重叠返回 `DaqError` |
| `edges_of(line, plan)` | 一路的全部电平变化，供预览与测试 |
| `DaqEditor(plan)` | 可嵌入的编辑器：细工具栏 + 车道 + 胶囊参数面板 |
| `DaqEditor.planEdited(plan)` | 每次编辑后交回新的 `Plan`，调用方决定要不要提交 |

## 启动器

```
D:\python310\python.exe ctrl\daq\launch.py                 # 32 路示例
D:\python310\python.exe ctrl\daq\launch.py --lines 8         # 只看前 8 路
D:\python310\python.exe ctrl\daq\launch.py --shot out.png    # 渲染一张
```

窗口里有「文件 ▸ 重新载入示例（Ctrl+R）」和状态栏提示；所有编辑都在内存里，不会写盘。

## 连着的区间会合成一条

**同一路、同一电平、首尾相接**的区间自动合并——这是编译前的规范化，不是显示技巧。所以「MOT 开」和「MOT 光」两步里都亮着的 MOT 光，在图上是一条 50.4 ms 的条，而不是两条贴着的小条。

有间隔就不合并（差 1 ns 也是两个区间）；不同电平（模拟量 1 V 接 2 V）不合并。拖动一条区间靠上另一条时，松手就合并；想分开，拖走一条的边界即可。

## 三种视图，同一份计划

工具栏右侧 `区间 | 表格 | 信号`，只换画法，不换布局：一样的车道、一样的表头、一样的刻度、一样的滚动与缩放。

- **区间**：胶囊条。时间就是宽度，拖动与吸附；点一段冒出起点/终点/时长三个小框。
- **表格**：同样的行，右边变成格子。列宽等宽，列头是**这一列的时长**（双击可改，改完后面整体平移）；点格子是开/关。
- **信号**：同样的行，每条通道画成电平轨迹（高的地方是开着），开着的段带一层浅色；拖动仍然按时间算，边沿就是区间边界。

三种模式读写同一个 `Plan`，切换互不丢失。

## 接设备

右键通道头 → 「接设备…」，弹出可搜索的设备列表（来自 `--registry` 的设备注册表，复用设备页的注册格式）；选中即绑定，它的参数会立刻出现在该通道的悬停浮窗里。右键菜单里还有「解除绑定」。

```
D:\python310\python.exe ctrl\daq\launch.py --registry data\device_manager\registry.json
```

## 两种视图，同一份计划

工具栏右上角 `区间 | 表格` 一切换：

- **区间**：车道 + 胶囊，拖动与吸附，看的是节奏；
- **表格**：一行一段，列是 `通道 / 设备 / 起点 / 终点 / 时长`，起点和终点可以直接输入（µs），删改按行。

两者读写同一个 `Plan`，切换不丢东西：在表格里改完切回区间，条已经跟着动了；反过来一样。非法输入被拒并回弹。

## 编辑方式

| 动作 | 结果 |
| --- | --- |
| 空白处横向拖 | 新建区间，拖动时显示虚线预览和起止时刻 |
| 条中间拖 | 整体移动 |
| 条两端 7 px 内拖 | 改边界，光标变成左右箭头 |
| 拖到别的区间边界附近 | 自动吸附，显示一条竖直虚线 |
| 空白处双击 | 建一个默认长度的区间 |
| 选中后 Delete | 删除 |
| 起点 / 终点 | 直接输入数字（µs，三位小数 = 1 ns），非法输入被拒并回弹 |
| 时长 | 改它，起点不动、终点跟着走 |
| 上一段 / 下一段 | 在同一条车道里换选中的段 |
| Ctrl + 滚轮 | 以光标为中心缩放 |
| Shift + 滚轮 | 平移 |
| − / ＋ / 适应 | 缩放按钮；「适应」回到整段 |
| 行首参数 | 直接可编辑，鼠标悬停有底色，回车或失焦提交 |

## 密度

行高 26 px、表头 176 px：32 路在 1360×900 的窗口里一屏放完，时间轴拿到几乎全部宽度。条形只填行高的 16 px，空白就是关着——一眼看的是**节奏**，不是表格。

## 为什么参数在行首而不是行内

DAQ 的 32 路里，AOM/EOM/射频类设备的参数是 **2 个**（频率、幅度/功率），电极 5 个，相机 1 个；参数量大的（VSG、AWG）不是 DAQ 的开关对象，它们由触发唤醒。所以「胶囊 + 小面板」对绝大多数路够用，又不会把车道挤成表单。

## 与快照：编译出去，读回来

```python
from ctrl.daq.snapshot import to_spec, from_body, dump_spec, load_plan
from ctrl.run_snapshot.compiler import prepare

spec = to_spec(plan)                    # 前端 → 快照 spec（devices/parameters/timing/...）
prepared = prepare(spec)                # 后端编译、冻结、取哈希
body = json.loads(prepared.snapshot.payload)
restored = from_body(body)              # 快照 → 前端（区间、格式、参数都在）
```

启动器里对应 `Ctrl+S` 导出 spec、`Ctrl+O` 打开 spec（也接受已冻结的 batch 快照）。

**只复原有意义的东西**：区间、通道参数、时间跨度、分辨率、设备身份。视图缩放、选中、滚动这些临时状态既不在 spec 里，也不在快照哈希里——它们本来就该每次重算。

一条通道对应一台负载设备：DAQ 的 DO/AO 通道通过 `binding: "<load>/gate"` 指向负载的触发输入，负载侧只声明参数和 `gate` 输入。参数的单位（MHz、V）在快照里按基准单位存，读回时按 `native_unit` 还原。

## 与快照的关系

`to_pattern()` 的产物是快照 `timing` 槽的输入；`Line.device.params` 是 `parameters` 槽的输入。这一层只管「哪一路什么时候高」，不管参数怎么下发。

## 测试

```
D:\python310\python.exe check\run.py daq      # 16 项：计划校验、合并规则、编译、拖拽与参数
```
