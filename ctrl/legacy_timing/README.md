# 旧版时序两页 · 原样搬运

从参考备份 `参考备份\Controller_重构前_20261101_162447\01_接手前完整版本` 里把两页旧控件**原样搬过来**，只拆掉设备后端，配一个独立演示入口。新版重写的那套在隔壁 `ctrl/timing_editor/`，两者并存方便对照。

## 1. 搬了什么（文件级对照）

| 本包文件 | 旧版来源 | 改动 |
| --- | --- | --- |
| `digit_table.py` | `ctrl/gui/dao/DOPanel_1.py` | **逐字节相同**，一行未改 |
| `analog_table.py` | `ctrl/gui/dao/AOPanel_1.py` | **逐字节相同**，一行未改 |
| `dao_page.py` | `ctrl/gui/dao/DAOControl_1.py` | 只改 2 行：`import DOPanel_1/AOPanel_1` 改成包内相对导入 |
| `delay_generator.py` | `ctrl/gui/windows/WindowDelayGenerator_v2_Cheng.py` | 只改 3 处：删 `from ctrl.gui.base import BaseWindow`、`class ...(BaseWindow)` → `(QtWidgets.QWidget)`、删 `super().__init__(parent=..., tab=...)`（BaseWindow 的那行） |
| `demo.py` | `ControlExp_v20.py` L870-892 / L963 / L1274-1298 / L1353-1369 / L1413-1421 / L1504-1508 | 把这几段装配代码搬成类方法，去掉设备/线程 |

数组初始化（`nbChannelsDO=24`、`nbSteps=21`、`nbChannelsAO=8`、`np.str_,25` 的 dtype、`paramDG = np.asarray([['0']*6]*8)`）都是照抄的，包括 `timeInstructionDO` 第一行放时长这个约定。

核对自己可以跑：

```powershell
cd D:\code-nosync\实验室控制代码\Controller
fc /b ctrl\legacy_timing\digit_table.py "..\参考备份\Controller_重构前_20261101_162447\01_接手前完整版本\ctrl\gui\dao\DOPanel_1.py"
fc /b ctrl\legacy_timing\analog_table.py "..\参考备份\Controller_重构前_20261101_162447\01_接手前完整版本\ctrl\gui\dao\AOPanel_1.py"
```

## 2. 拆掉了什么

- `controlDAO` 之外的一切：主窗口、`writeSequence`、NI 卡任务、`executor/scheduler` 线程；
- 延时发生器只保留"编辑 + 解析 + 画图"，`configDelayGenerator`（GPIB::2/5 下发）没搬；
- 没有任何 `bridge` / `PyDAQmx` / `pyvisa` / `pyserial` / `pulsestreamer` 依赖。

**没改**：颜色（六色 `red/orange/yellow/green/blue/purple` 按通道号取）、列宽（100/60/40）、行序（标题 / 步号 / 步名+Action / 时长 / 24 通道）、`Invert` 勾选框、"时长行在表内第 3 行"、`Channel` 标签 `DIO A0..C7`、点击翻转、拖动框选、空格翻转、AO 空格批量赋值、AO 右键菜单、多选联动、`Edit` 一点就清空（无确认）、`Add/Remove` 列插入删除、延时发生器的 8 行×2 沿、`Ref.` 链式引用（含成环会死循环这个旧行为）、`add offset`、`Resolution (ns)`、matplotlib 预览与工具栏。

## 3. 跑起来

```powershell
D:\python310\python.exe D:\code-nosync\实验室控制代码\Controller\ctrl\legacy_timing\preview.py
```

双击本目录的 `preview.cmd` 也行。窗口里就是旧版那两个 tab：`DAO Control`、`Delay Generator`。

![搬运后的 DAO 页](../../docs/legacy_timing/shots/example_dao.png)
![搬运后的延时发生器页](../../docs/legacy_timing/shots/example_dg.png)

启动状态 = 旧版刚打开的样子（21 步全零、`Action`/`Step` 默认名、`paramDG` 全 `0`）。工具条上三个按钮是演示宿主加的：

- **载入示例**：填一份装载/MOT/斜坡骨架 + 链式引用延时表，方便看旧版填满时长什么样；
- **清空（旧版初始状态）**：回到全零；
- **说明**：文件级搬运对照。

## 4. 验收

```powershell
D:\python310\python.exe -m unittest check.test_legacy_timing -v
```

测试直接对着搬过来的控件断言：两个 tab 建起来、DO 点一下真的翻 `timeInstructionDO`、时长/步名/Action 编辑落到原数组、Invert 落到 `invertDOChart`、增删步重建后数组形状对、延时发生器的 `Ref.` 链解析与 `get_delay_table` 一致、`add offset` 生效、`载入示例` 有数据且预览画得出来。

## 5. 与原版行为的差异（只有下面这些）

| 项 | 说明 |
| --- | --- |
| 宿主 | 没有主窗口顶栏（Time resolution / Save / Write / Start 等）、没有设备页；只有这两个 tab + 演示工具条 + 状态栏 |
| 载入示例 | 演示宿主给的一份示例数据，旧版靠读实验文件夹；写的是同一批数组 |
| 启动尺寸 | 默认 1520×980；窗口压矮时 DO 表行会挤（旧版同样会挤） |
| 其余 | 无。控件逻辑、文案、配色、快捷键都没动 |

## 6. 与新模块的关系

- 本包保留的是**旧版原貌**（用于对照与取证），不要再往里加新功能。
- 新的多通道数字电平编辑器在 `ctrl/ttl_pattern/`：与设备无关、表格/信号双视图、可存 JSON。两者零共享代码。
- 验证代码统一在 `check/test_legacy_timing.py`，含与备份文件的逐字节比对。
