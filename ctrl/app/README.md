# 实验室控制台（ctrl/app）

一个窗口，三页。设备配置是主战场（网格 + 翻页），实验编排放时序编辑器，设备管理放注册表。

| 页 | 放的是什么 |
| --- | --- |
| 设备配置 | 4×3 网格上的设备块，拖动、翻页、布局本地保存（`ctrl/app/device_config.py`） |
| 实验编排 | DAQ 编辑器 + DG/PS 编辑器，顶部“提交快照…” |
| 设备管理 | 类别树、卡片、注册信息侧栏（`ctrl/device_panel`） |

要点：**时序页不是两套界面**。DG、PulseStreamer、DAQ 都是同一个模板的实例，差别只在数据（通道数、跨度、单位、边是否是相对的）。胶囊的高度也不固定，跟着行高按比例变——8 路的 DG 页自然比 32 路的 DAQ 页粗。

## 起始状态：一份固定的基础配置

`data/app/` 里放两样东西，控制台只负责显示，不做任何“自动播种”：

- `registry.json`：**统一的设备表**（42 台）= 原来的 9 台演示设备 + DAQ 自己 + 32 台时序负载（MOT 光闸、泵浦 AOM、RB1 射频、三轴电极……）。设备页和时序页用的是同一份 id，所以在时序页右键看到的“当前设备”，在设备页能找到同一张卡。
- `base_snapshot.json`：由 `make_base.py` 编译并冻结的一份 batch 快照，DAQ 页启动时就从它还原。

重新生成（改完示例数据时手动跑一次）：

```
D:\python310\python.exe ctrl\app\make_base.py
```

它做三件事：从 `data/device_panel_demo/registry.json` 起步、补齐 DAQ 与 32 台负载、提交快照并把冻结体写到 `data/app/base_snapshot.json`。

```
D:\python310\python.exe ctrl\app\launch.py
D:\python310\python.exe ctrl\app\launch.py --page 2          # 直接看“时序 · 其它”
D:\python310\python.exe ctrl\app\launch.py --shot out.png
```

`--registry` 换设备注册表（默认 `data/device_panel_demo/registry.json`），`--data` 换快照存放目录。

## 还差什么（按优先级）

1. **任务调度**：现在只有“提交快照 + 列表”，没有执行器、没有扫描/批次、没有运行记录与结果。`ctrl/run_snapshot` 的 `submit` 与 store 的 `runs` 表已经在了，缺的是把它们接上一个会跑的循环。
2. **波形/相机/SLM 的专用页**：`waveform_editor` 还在，但控制台里没有入口；设备的 presenter 是 wave/iq 时应当能打开。
3. **跨页联动**：设备页选了某台设备，时序页应当能定位到接它的那条通道（现在两页各看各的）。
4. **标题栏与状态**：现在只有一行页名；该显示当前方案修订、写权在谁手里、上次提交的哈希。