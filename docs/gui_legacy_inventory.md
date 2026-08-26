# GUI 旧版习惯基线清单

> 文档用途：供新版 GUI 设计原则 3「照顾旧版本用户习惯，还原旧版本参数意义和位置」使用。  
> 只读盘点，不改代码。数据来源：main/ControlExp_v20.py (3293行) 及 gui/ 下各窗口类。  
> 产出时间：基于当前仓库只读扫描。

---

## 1. 主窗口整体结构

**文件：** `main/ControlExp_v20.py`  
**主窗口类结构（行 855–1290）：**

```
ExpControl (QMainWindow)
├── 顶部控制栏（QVBoxLayout → sublayout）：
│   ├── subsublayout2  →  writeButton / startButton / stopButton
│   ├── subsublayout2bis →  OKrestartButton（"OK loops and Instru + Stop + Write all + Start"）
│   ├── subsublayout3  →  isreadylabel（红色"not ready :("/绿色"ready!"）
│   ├── subsublayout4  →  time_resolution_label + time_resolution_LE
│   └── controlIterations →  IterationsControl widget
│
└── 底部 QTabWidget → 9 个 tab 页
```

### 顶部栏控件清单

| 控件名 | 类型 | 行号 | 说明 |
|--------|------|------|------|
| `writeButton` | QPushButton | ~1215 | 写序列到 DAQ |
| `startButton` | QPushButton | ~1180 | 开始实验 |
| `stopButton` | QPushButton | ~1180 | 停止实验 |
| `OKrestartButton` | QPushButton | ~1186 | 复合按钮：OK loops + Stop + Write all + Start |
| `isreadylabel` | QLabel | ~1198 | 状态标签，红色"not ready :("/绿色"ready!"，字体 Times 12pt |
| `time_resolution_label` | QLabel | ~1208 | "Time resolution (us)" |
| `time_resolution_LE` | QLineEdit | ~1209 | 时间分辨率输入框，默认值 `self.time_resolution` |
| `controlIterations` | IterationsControl | ~1213 | 实验迭代进度控制 widget |

### 9 个 Tab 页

**行 1250–1268：** QTabWidget，addTab 顺序：

| Tab 索引 | tab 对象 | tab 名称 | 实际初始化（sim 模式） |
|----------|----------|----------|----------------------|
| 0 | `tab_DAOcontrol` | "DAO Control" | ✅ initTab_DAOcontrol (1271) |
| 1 | `tab_DelayGenerator` | "Delay Generator" | ✅ initTab_DelayGenerator (1272) |
| 2 | `tab_Instruments` | "Instruments" | ❌ 注释掉 (1273) |
| 3 | `tab_Loops` | "Loops" | ❌ 注释掉 (1274) |
| 4 | `tab_AWG` | "AWG" | ❌ 注释掉 (1275) |
| 5 | `tab_VSG` | "VSG" | ❌ 注释掉 (1276) |
| 6 | `tab_Schlag` | "Schlag Box" | ❌ 注释掉 (1277) |
| 7 | `tab_Calibrations` | "Calibrations" | ❌ 注释掉 (1278) |
| 8 | `tab_DeviceOverview` | "Devices" | ✅ 仅 sim 模式 (1283-1284) |

---

## 2. Tab 1 — DAO Control

**窗口文件：** `gui/dao/DAOControl_1.py` (308行)  
**窗口类：** `ControlDAO` (继承 `QtWidgets.QWidget`，**不是** BaseWindow)  
**父级引用：** `self.controlDAO`，在 `initTab_DAOcontrol()` (行 1292–1308) 创建  
**信号：** 无自定义信号（直接修改父窗口共享的 numpy 数组）

### 职责
数字（DO）+ 模拟（AO）时序编辑器，Excel 表格风格，点击切换电平状态。

### 主要控件

| 控件 | 类型 | 位置 | 说明 |
|------|------|------|------|
| `leStep` | QLineEdit | 顶部操作栏 | Nb Steps 步数，默认 21 |
| `editPanelButton` | QPushButton | 顶部操作栏 | "Edit" |
| `leStepAR` | QLineEdit | 顶部操作栏 | Step N°（插入位置） |
| `AddStepButton` | QPushButton | 顶部操作栏 | "Add" |
| `RemoveStepButton` | QPushButton | 顶部操作栏 | "Remove" |
| `DOPanel` | `PanelDO` 子 widget | 下方主区域 | 24 通道 DO 表 |
| `AOPanel` | `PanelAO` 子 widget | 下方主区域 | 8 通道 AO 表 |

### DOPanel (`gui/dao/DOPanel_1.py` 行 109，526行)

**布局：** QVBoxLayout → QTableWidget  
**表结构：** 行数 = `4 + nbChannelsDO` (24) = 28；列数 = `1 + nbSteps + 2`

| 行区域 | 内容 |
|--------|------|
| 行 0 | 左上角 "Action" 合并格 |
| 行 1 | 左 "Step"，右侧 nbSteps 列步骤号标签 |
| 行 2 | 预留空白 |
| 行 3 | 通道 0 标签 + nbSteps 列状态块（可点击染色） |
| … | … |
| 行 3+23 | 通道 23 标签 + nbSteps 列状态块 |
| 倒数第 2 列 | 每通道的 invert checkbox |
| 最后列 | 预留 |

**关键参数（`__init__` 行 109–125）：**
- `nbChannelsDO = 24`（固定，`main` 行 855）
- `nbSteps = 21`（默认，可编辑，`main` 行 856）
- `timeInstructionDO`: `np.zeros((25, nbSteps), dtype=int)` — 25=24通道+1行为 Step
- `invertDOChart`: `np.zeros((1, 24), dtype=int)`

**表格特色：**
- 状态块颜色：红/橙/黄/绿/蓝/紫（6色循环，`colorChart`）
- `UnifiedDelegate` 自定义委托：状态格染色、拖动批量编辑
- 点击块切换 0/1，未选中白色，选中高亮

### AOPanel (`gui/dao/AOPanel_1.py` 行 62，383行)

**布局：** QVBoxLayout → QTableWidget  
**表结构：** 行数 = `nbChannelsAO` (8)；列数 = `nbSteps + 2`

| 列区域 | 内容 |
|--------|------|
| 列 0 | 每行 AO 通道标签 |
| 列 1 ~ nbSteps | 电压值（float，范围 -10.0~10.0，6位精度） |
| 最后列 | 预留对齐 DO |

**关键参数：**
- `nbChannelsAO = 8`（固定，`main` 行 857）
- `timeInstructionAO`: `np.zeros((8, nbSteps), dtype=float)`
- `AODelegate`：双击编辑，QLineEdit + QDoubleValidator

### 参数规模评估

| 维度 | 数值 | 规模等级 |
|------|------|---------|
| DO 状态块 | 24 通道 × 21 步 = **504 格** | **>30** |
| AO 电压格 | 8 通道 × 21 步 = **168 格** | **>30** |
| 核心参数 | nbSteps, nbChannelsAO, nbChannelsDO | 3 个 |

> **适合单独建页**（参数密集，DO/AO 双表是整个 GUI 最大数据区）

---

## 3. Tab 2 — Delay Generator

**窗口文件：** `gui/windows/WindowDelayGenerator_v2_Cheng.py` (375行)  
**窗口类：** `DelayGenratorWindow` (继承 `BaseWindow`)  
**父级引用：** `self.delayGeneratorWindow`  
**信号：** `editParamDGSignal` (行 54)

### 职责
配置 2 台 DG535（各 4 通道，共 8 通道 A-H）的脉冲延时，支持级联参考。

### 主要控件（行 77–189）

**DG1 + DG2 各 4 通道**，结构完全相同，并列两个 QGridLayout：

| 控件 | 类型 | 说明 |
|------|------|------|
| `labelDG` | QLabel | "Delay Generator X (in ns)" |
| `labelPulseName` | QLabel | "Name" |
| `labelOffset` | QLabel | "Offset" |
| `labelReference1` | QLabel | "Ref." |
| `labelReference2` | QLabel | "Ref." |
| `labelDelay1/2` | QLabel | "Delay" |
| 每通道 `PulseNameLineEdit` | 自定义 QLineEdit | 脉冲名称 |
| 每通道 `OffsetLineEdit` | 自定义 QLineEdit | 偏移量 (ns) |
| 每通道 `ComboReference` | QComboBox | 参考通道（T0/A1/B1...） |
| 每通道 `DelayLineEdit` | 自定义 QLineEdit | 延时值 (ns) |

**底部（layout3）：**
| 控件 | 类型 |
|------|------|
| `editParamDGPushButton` | QPushButton "Edit" |
| `add_offset_check` | QCheckBox "add offset" |
| `resolution_label` | QLabel "Resolution (ns):" |
| `resolution_LE` | QLineEdit "1" |

**matplotlib 波形图（layout2）：**
- `FigureCanvasQTAgg` + `NavigationToolbar2QT`
- 2×1 子图，每子图 4 通道 GH/EF/CD/AB 脉冲时序
- X 轴：Time (ns)，Y 轴：通道标签，彩色线条

### paramDG 数据结构

```python
paramDG = np.asarray([['0']*6]*8, dtype=str)   # 8通道 × 6列
# 列: [pulse_name, offset, ref1, delay1, ref2, delay2]
# 每 2 行共享同一 DG 单元（奇偶行配对）
```

### 参数规模评估

| 参数 | 数量 |
|------|------|
| 通道数 | 8 |
| 每通道字段 | Name + Offset + Ref1 + Delay1 + Ref2 + Delay2 = **6** |
| **总计字段** | **48** |
| matplotlib 参数 | resolution, tmin, tmax 等 |
| 规模等级 | **10–30**（中间，8通道各6字段） |

> **适合单独建页**，但 UI 紧凑（只有表格+图），可考虑与 DAO 合并为同一"时序控制"父tab下的子页。

---

## 4. Tab 3 — Instruments（sim 模式未启用）

**窗口文件：** `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` (340行)  
**窗口类：** `AddInstrumentsWindow` (继承 `BaseWindow`)  
**父级引用：** `self.addInstrumentsWindow`  
**信号：** `setInstruParamSignal` (行 21)

### 职责
动态添加/删除仪器，配置其参数值（频率/幅度/偏移等）。

### 主要控件（行 32–66）

| 控件 | 类型 | 位置 | 说明 |
|------|------|------|------|
| `addOneInstrumentButton` | QPushButton | 第 0 行 | "Add one Instrument" |
| `removeInstrumentLabel` | QLabel | 第 0 行 | "Remove Instrument n°" |
| `removeInstrumentLE` | QLineEdit | 第 0 行 | 仪器编号输入 |
| `removeInstrumentButton` | QPushButton | 第 0 行 | "Remove" |
| `setInstruParamButton` | QPushButton | 第 0 行 | "OK" |
| 每仪器行 (nbInstru+1) | QLabel | 第 col 0 | "Instrument N" |
| 每仪器行 | `ComboInstru` (QComboBox) | 第 col 1 | 仪器类型选择 |
| 每仪器行 | QLabel + QLineEdit | col 3/4 | 参数标签 + 值输入 |

**paramInstru 数据结构（动态列表）：**
```python
# 普通仪器：[name, value, unit] 或 [name, [freq_val, amp_val]] (Raman)
self.paramInstru = []   # 动态增删
```

### 仪器类型清单（59项，ComboInstru.INSTRUMENT_UNITS 行 166–225）

| 类别 | 仪器名（部分） | 单位 |
|------|--------------|------|
| EOM | Blue Frequency, Red Frequency | MHz |
| EOM 幅度 | Blue amplitude, Red amplitude | dBm |
| MW | MW Generator 1/2, MW Carrier | MHz |
| AWG | AWG Generator, Freq AWG | MHz |
| Raman | Raman frequency/modulation/amplitude, Raman | MHz/Hz/dBm |
| 3D Electrode | Vx, Vy, Vz | mV |
| Electrode Offsets | V1offset(V001)...V8offset(V111) | mV |
| RF Generators | 840 trap AOM/FRE, moving tweezer AOM/FRE, coolmot AOM/FRE, coolpush AOM/FRE, repump AOM/FRE, raman_repump AOM/FRE | mV/MHz |
| OP | Push for OP fre/amp, Optical Pumping fre/amp | MHz/mV |
| RB Synth | RB1/2/3 fre/amp | MHz/mV |
| RB FSK | RB1 FSK carrier/hop | MHz |
| Addressing | Addressing fre/amp | MHz/mV |
| Addressing XY | Addressing offset_x/y | um |
| Rydberg | Rydberg Blue/Red AOM fre/amp | MHz/mV |
| Freezing | freezing pulse freq/amp | MHz/(0-63) |

### 与 bridge/_migrate.py 的对应关系

`configInstru` 的 32 个 key（`bridge/_migrate.py` 行 50–148）**不是** Instruments tab 的全部——Instruments tab 的 59 种仪器类型中，只有**已迁移到 bridge 的 32 key** 会被 `ThreadRunExperiment16` 使用。未迁移的（如 Rydberg、Addressing fre/amp）保留旧函数调用。

### 参数规模评估

| 参数 | 规模 |
|------|------|
| 仪器类型数 | 59 |
| 每仪器参数 | 1（普通）或 2（Raman） |
| 用户自定义仪器数 | 动态（0~N） |
| 规模等级 | **<10**（单仪器平均 1–2 参数） |

> **适合列表合并**，每行一个仪器，可折叠显示。

---

## 5. Tab 4 — Loops（sim 模式未启用）

**窗口文件：** `gui/windows/WindowAddLoops11_Le_withelectrode.py` (1089行)  
**窗口类：** `AddLoopsWindow` (继承 `BaseWindow`)  
**父级引用：** `self.addLoopsWindow`  
**信号：** `setSLParamSignal` (行 23), `eraseSLSignal` (行 24)

### 职责
配置 SuperLoop（SL）参数扫描序列，支持 45 种参数类型，线性/对数/任意值扫描。

### 主要布局（行 48–136）

**主布局：** `QHBoxLayout`（水平：SL滚动区 + Dummy信息栏）

**SL 滚动区（占 80% 宽度）：**
- `QScrollArea` → 内部 `sl_widget` → `QGridLayout`
- **15 列网格**（行 69–72 列拉伸因子）：

| 列索引 | 内容 |
|--------|------|
| 0 | SL 序号标签 |
| 1 | "Parameter:" 标签 |
| 2 | `ComboParameter` 下拉框 |
| 3~4 | Step index（当需要时） |
| 5~6 | Channel（当需要时） |
| 7 | Scale 下拉框 |
| 8 | Direction 下拉框 |
| 9~10 | Start value / Step value |
| 11 | Nb steps |
| 12 | Initial step |
| 13 | "Remove" 按钮 |
| 14 | "OK" 按钮 |

**Dummy Lock 信息栏（占 20% 宽度，固定 280px）：**
- `QListWidget` — 显示 `dirnameforDummyLock` 文件内容
- "刷新Dummy列表" 按钮
- `QCheckBox` "显示Dummy Lock信息栏"（控制显隐）

### SL 参数类型清单（45项，ComboParameter.list_parameter 行 468–515）

```
Duration Step, State DO, Value AO, Blue Frequency, Delay Generator,
MW Generator 1, MW Generator 2, Dummy, Freq AWG, Red Frequency,
MW Carrier, Raman frequency, Raman amplitude, Raman modulation,
raman_repump FRE, raman_repump AOM(amp),
Vx, Vy, Vz, V1offset(V001)...V8offset(V111),
Selected rois, Raman FRE, Raman AMP,
Push for OP fre, Optical Pumping amp, Push for OP amp, Optical Pumping fre,
RB1 fre, RB1 amp, RB2 fre, RB2 amp, RB3 fre, RB3 amp,
Addressing offset_x, Addressing offset_y,
RB1 FSK carrier, RB1 FSK hop, freezing pulse freq, freezing pulse amp
```

### paramSL 数据结构（per-loop，9元素数组）

```python
[key, step_index, channel_index, scale, direction, start_value, step_value, nb_steps, initial_step]
```

### 参数规模评估

| 参数 | 规模 |
|------|------|
| 每 Loop 参数字段 | 9 |
| 典型 Loop 数 | 1~5 |
| **总计字段** | 9 × N（N=loop数） |
| Dummy 信息栏 | 文件路径显示 |
| 规模等级 | **10–30**（5 loops ≈ 45字段） |

> **适合单独建页**，但也可与 Instruments 合并为"参数配置"父tab。

---

## 6. Tab 5 — AWG（sim 模式未启用）

**窗口文件：** `devices/awg/WindowAWG_with_Siglent_Cheng.py`  
**父级引用：** `self.awgWindow`  
**信号：** 无直接信号

### 职责
AWG 波形编辑面板，8 个子 AWG 窗口独立操作。

### 子窗口清单（8个，行 1369–1390）

| 子窗口变量 | 类 | 文件 | 说明 |
|-----------|---|------|------|
| `awgWindow` | `AWG_window` | WindowAWG_with_Siglent_Cheng | 主 AWG（蓝/红 Rydberg 激发） |
| `awgWindow_addressing` | `AWG_window` | AWG_AOM_Addressing_Cheng / _Cheng_1 | 寻址 AOM |
| `awgWindow_singleAddressing` | `AWG_window` | AWG_singleAddressing_Cheng | 单寻址 250MHz |
| `awgWindow_singleAddressing_250MHz` | `AWG_window` | AWG_singleAddressing_250MHz_Cheng | 单寻址 250MHz |
| `awgWindow_SP` | `AWG_window` | AWG_SP_MW_Cheng | SP MW |
| `awgWindow_SP_DC` | `AWG_window` | AWG_SP_MW_DC_Cheng | SP MW DC |
| `awgWindow_PD` | `AWG_window` | AWG_PD_MW_Cheng | PD MW |

> 所有子窗口以**独立窗口**形式打开（`parentGUI=self`），不在 tab 内占位。

### 参数规模评估

| 参数 | 规模 |
|------|------|
| 子 AWG 窗口 | 8 |
| 每窗口参数 | 波形序列数据（复杂，与具体 AWG 类型相关） |
| 规模等级 | **>30**（波形编辑参数密集） |

> **适合独立窗口**（不在 tab 内），新版 GUI 保持独立窗口模式。

---

## 7. Tab 6 — VSG（sim 模式未启用）

**窗口文件：** `devices/vsg/VSG_SinolinkSLVS44A_Tab_Le_v1/`（活跃）, `legacy/`（归档）  
**父级引用：** `self.awgWindow_VSG`

### 子窗口清单（3个，行 1397–1414）

| 子窗口变量 | 类 | 文件 | 状态 |
|-----------|---|------|------|
| `awgWindow_VSG` | `VSG_Tab` | VSG_SinolinkSLVS44A_Tab_Le_v1.VSG_Tab | 活跃（实际使用） |
| — | `VSG_Tab` | VSG_KSWVSG02_Tab_guo_kj.VSG_Tab | legacy |
| — | `AWG_window` | VSG_SMM100A_Tab_Cheng.AWG_window | legacy |

> VSG 同样以**独立窗口**形式打开（`parent=self, tab=self.tab_VSG`），tab 内仅占位。

### 参数规模评估

> 独立窗口模式，参数结构复杂，**适合独立窗口**。

---

## 8. Tab 7 — Schlag Box（sim 模式未启用）

**窗口文件：** `gui/windows/WindowSchlag_Cheng.py` (163行)  
**窗口类：** `Schlag_window` (继承 `BaseWindow`)  
**父级引用：** `self.schlagWindow`  
**设备：** PulseStreamer (IP: `WINDOWSCHLAG_IP`，默认 10.117.48.117)

### 职责
脉冲序列配置，控制 PulseStreamer 输出的模拟+数字脉冲时序。

### 主要控件（行 79–96）

| 控件 | 类型 | 说明 |
|------|------|------|
| `analog_control_1` | `Analog_pulese_Cheng.One_analog_channel` | 模拟通道 0 |
| `analog_control_2` | `Analog_pulese_Cheng.One_analog_channel` | 模拟通道 1 |
| `digital_control` | `Digital_pulese.Digital_channel` | 数字通道 |
| `area` | `pyqtgraph.dockarea.DockArea` | dock 布局容器 |

**analog_control_X：** 每通道独立面板（脉冲名称、延时、幅度等）  
**digital_control：** 数字脉冲控制（时序块编辑）

### 参数规模评估

| 参数 | 规模 |
|------|------|
| 模拟通道 | 2 |
| 数字通道 | 1（PulseStreamer 8路 DO） |
| 每通道参数 | 脉冲序列数据 |
| 规模等级 | **10–30**（双模拟+数字脉冲编辑器） |

> **适合单独建页**（脉冲时序编辑器，与 DAO 互补但独立）。

---

## 9. Tab 8 — Calibrations（sim 模式未启用）

**窗口文件：** `gui/windows/WindowCalibrations_v2_Cheng.py` (449行)  
**窗口类：** `CalibrationWindow` (继承 `BaseWindow`)  
**父级引用：** `self.calibrationsWindow`  
**路径：** `DIR_CALIBRATIONS = "D:/Controller/Calibrations"`, `DIR_INFO_EXCHANGE`

### 职责
选择和管理校准序列（autocalibrations 模式），与 Detektor 外部程序联动。

### 主要控件（行 53–91）

**顶部工具栏（sublayout_top，QGridLayout）：**

| 控件 | 类型 | 说明 |
|------|------|------|
| `addcalibration_combobox` | QComboBox | 校准文件夹选择 |
| `addcalibration_button` | QPushButton | "Add calibration" |
| `savecalibration_label` | QLabel | "Folder name :" |
| `savecalibration_LE` | QLineEdit | "newcalibration" |
| `savecalibration_button` | QPushButton | "Save as a calibration" |

**校准行区域（sublayout_line，QVBoxLayout）：**
- 动态添加，每个校准一行（`CalibrationLine` widget）
- 通过 `calibration_start_signal` / `calibration_load_signal` / `calibration_stop_signal` 与主线程通信

### 参数规模评估

| 参数 | 规模 |
|------|------|
| 校准文件夹 | 动态列表 |
| 每校准参数 | 由具体校准脚本决定 |
| 规模等级 | **<10**（主要是选择和文件夹管理） |

> **适合列表合并**或独立 tab（取决于用户使用频率）。

---

## 10. Tab 9 — Devices（仅 sim 模式）

**窗口文件：** `gui/device_window.py`  
**窗口类：** `DeviceOverviewWindow` (继承 `BaseWindow`)  
**父级引用：** `self.deviceOverviewWindow`

### 职责
实时显示所有注册设备的 bridge API 状态（sim 模式专用）。

### 参数规模评估

> **适合独立 tab**（设备状态总览）。

---

## 11. Common 对话框

### 11.1 IterationsControl (`gui/common/CountIterations_Cheng.py` 行 21)

**位置：** 主窗口顶部控制栏（`self.controlIterations`）  
**布局：** QVBoxLayout

| 控件 | 类型 | 说明 |
|------|------|------|
| `durationSeqLabel` | QLabel | "Duration of one cycle: X ms" |
| `nbIterationLabel` | QLabel | "Nb of iterations:" |
| `nbIterationLineEdit` | QLineEdit | 迭代次数，默认 5 |
| `progressBarIterations` | QProgressBar | 迭代进度条 |
| `progress_iterations_label` | QLabel | "current/max" |
| `calibrationLabel` | QLabel | "No calibration running now" |

### 11.2 IterationsSL (`gui/common/CountIterations_Cheng.py` 行 83)

**位置：** 实验运行时动态创建于 SL 控制区  
**布局：** QVBoxLayout + per-SL HBox

| 控件 | 类型 | 说明 |
|------|------|------|
| 每 SL `progressBarSL[i]` | QProgressBar | SL i 进度条（6色循环） |
| 每 SL `progress_SL_label[i]` | QLabel | "current/max" |

### 11.3 DialogExpName (`gui/common/DialogExpName_Cheng.py` 行 19)

**位置：** 实验名称设置弹窗（`TestDialog`）或实验保存弹窗（`Dialog_window`）  
**Dialog_window (QDialog)：**

| 控件 | 类型 |
|------|------|
| `exp_name_label` | QLabel "Name of experiment:" |
| `exp_name_LE` | QLineEdit |
| 每 SL `name_LE[i]` | QLineEdit（SL 参数扫描名称） |
| 日期目录 | `dateDirectory = S:/YYYY/MM/DD` |

---

## 12. 参数规模统计总表

| Tab | 窗口类 | 参数规模 | 密集度 | 建议归类 |
|-----|--------|---------|--------|---------|
| DAO Control | ControlDAO | **>30**（504+168 表格格） | 极高 | **独立页**（DO/AO 双表） |
| Delay Generator | DelayGenratorWindow | **10–30**（8ch×6字段） | 中 | **独立页**（紧凑） |
| Instruments | AddInstrumentsWindow | **<10**（均1–2参数） | 低 | **列表合并**（动态增删） |
| Loops | AddLoopsWindow | **10–30**（9字段/loop） | 中 | **独立页**（滚动+Dummy栏） |
| AWG | 8×AWG_window | **>30**（波形编辑） | 极高 | **独立窗口**（保持原样） |
| VSG | VSG_Tab | **>30** | 高 | **独立窗口**（保持原样） |
| Schlag Box | Schlag_window | **10–30** | 中 | **独立页**（dockarea） |
| Calibrations | CalibrationWindow | **<10** | 低 | **列表合并**或独立页 |
| Devices | DeviceOverviewWindow | — | — | **独立页**（sim 专用） |
| 顶部控制栏 | ExpControl 直接控件 | **<10** | 低 | **固定不变**（顶层操作区） |

---

## 13. configInstru 32 key → 仪器参数映射（bridge/_migrate.py 权威版）

以下为 `bridge/_migrate.py` 第 50–148 行定义的 `configInstru` key → bridge 设备/参数映射：

| configInstru key | bridge 设备 | bridge 参数 | 单位换算 |
|-----------------|------------|-----------|---------|
| Blue Frequency | BlueEOM | frequency | MHz→Hz |
| Blue amplitude | BlueEOM | power | dBm |
| Red Frequency | RedEOM | frequency | MHz→Hz |
| Red amplitude | RedEOM | power | dBm |
| MW Generator 1 | MWGenerator_1 | frequency | MHz→Hz |
| MW Generator 2 | MWGenerator_2 | frequency | MHz→Hz |
| MW Carrier | MWCarrier | frequency | MHz→Hz |
| AWG Generator | AWGGenerator | frequency | MHz→Hz |
| Vx | V100 | offset | mV |
| Vy | V010 | offset | mV |
| Vz | V001 | offset | mV |
| V1offset(V001) | V001 | offset | mV |
| V2offset(V011) | V011 | offset | mV |
| V3offset(V000) | V000 | offset | mV |
| V4offset(V010) | V010 | offset | mV |
| V5offset(V100) | V100 | offset | mV |
| V6offset(V110) | V110 | offset | mV |
| V7offset(V101) | V101 | offset | mV |
| V8offset(V111) | V111 | offset | mV |
| Raman frequency | RamanEOM | frequency | MHz→Hz |
| Raman modulation | RamanEOM | modulation | — |
| Raman amplitude | RamanEOM | power | dBm |
| 840 trap AOM(amp) | TrapRF | amplitude | mV→Vpp |
| 840 trap FRE | TrapRF | frequency | MHz→Hz |
| moving tweezer AOM(amp) | MovingTweezer | amplitude | mV→Vpp |
| moving tweezer FRE | MovingTweezer | frequency | MHz→Hz |
| coolmot AOM(amp) | CoolmotAOM | amplitude | mV→Vpp |
| coolmot FRE | CoolmotAOM | frequency | MHz→Hz |
| coolpush AOM(amp) | CoolpushAOM | amplitude | mV→Vpp |
| coolpush FRE | CoolpushAOM | frequency | MHz→Hz |
| repump AOM(amp) | Repump | amplitude | mV→Vpp |
| repump FRE | Repump | frequency | MHz→Hz |
| raman_repump AOM(amp) | RamanRepump | amplitude | mV→Vpp |
| raman_repump FRE | RamanRepump | frequency | MHz→Hz |
| Push for OP fre | PushOP | frequency | MHz→Hz |
| Push for OP amp | PushOP | amplitude | mV→Vpp |
| Optical Pumping fre | OpticalPumpingRF | frequency | MHz→Hz |
| Optical Pumping amp | OpticalPumpingRF | power | mV→Vpp |
| RB1 fre | RB1 | frequency | MHz→Hz |
| RB1 amp | RB1 | power | mV→Vpp |
| RB1 FSK carrier | RB1 | FSK (composite) | MHz→Hz 5步序列 |
| RB1 FSK hop | RB1 | FSK (composite) | MHz→Hz 跳频 |
| RB2 fre | RB2 | frequency | MHz→Hz |
| RB2 amp | RB2 | power | mV→Vpp |
| RB3 fre | RB3 | frequency | MHz→Hz |
| RB3 amp | RB3 | power | mV→Vpp |
| Addressing offset_x | AddressingXY | offset_x | mV×1e-6 |
| Addressing offset_y | AddressingXY | offset_y | mV×1e-6 |
| freezing pulse freq | FreezingPulse | frequency | kHz→Hz |
| freezing pulse amp | FreezingPulse | power | dBm |

**[MIGRATE-LATER]（未迁移，保留旧函数）：** Addressing fre, Addressing amp, Rydberg Blue fre/amp, Rydberg Red fre/amp

---

## 14. 旧版布局惯例总结

### 14.1 Tab 内布局

| 窗口 | 主布局 | 子布局 |
|------|--------|--------|
| ControlDAO | QVBoxLayout | topLayout(QHBox) + sublayoutPanel(QVBox: DOPanel+ AOPanel) |
| DelayGenratorWindow | QVBoxLayout | layout(QVBox: 2×DG Grid) + layout2(mpl figure) + layout3(bottom) |
| AddInstrumentsWindow | QGridLayout | 第0行按钮区，第1+N行仪器动态行 |
| AddLoopsWindow | QHBoxLayout | ScrollArea(SL Grid) + Dummy容器(固定280px) |
| CalibrationWindow | QVBoxLayout | sublayout_top(grid) + sublayout_line(vbox) |
| Schlag_window | QVBoxLayout | DockArea(pyqtgraph) |

### 14.2 参数命名位置（用户习惯）

| 参数名 | 所在 Tab | 控件类型 | 位置 |
|--------|---------|---------|------|
| Time resolution | 顶部栏 | QLineEdit | OKrestartButton 下方 |
| Nb Steps | DAO Control | QLineEdit | 顶部操作栏最左 |
| 迭代次数 | 顶部栏 | QLineEdit | IterationsControl 内 |
| 仪器参数 | Instruments | QLineEdit | 仪器行 col 4 |
| SL 参数 | Loops | ComboParameter | SL 行 col 2 |
| DG 延时 | Delay Generator | QLineEdit | DG Grid 内 |
| DG 参考 | Delay Generator | QComboBox | DG Grid 内 |
| 校准文件夹 | Calibrations | QLineEdit | 顶部工具栏 |

### 14.3 用户操作流

```
启动 → DAO Control 编辑时序 → (Instruments 配置仪器) → (Loops 配置扫描)
     → (Delay Generator 配置延时) → (Calibrations 选择校准)
     → 顶部: OK loops + Stop + Write all + Start
```

### 14.4 旧版状态反馈

| 反馈方式 | 控件 | 状态 |
|---------|------|------|
| 就绪状态 | `isreadylabel` (QLabel) | 红色"not ready :("/绿色"ready!" |
| 迭代进度 | `progressBarIterations` (QProgressBar) | current/max |
| SL 进度 | `progressBarSL[i]` (QProgressBar) | 每 SL 一个，6色 |
| 校准状态 | `calibrationLabel` (QLabel) | "No calibration running now" |

---

## 15. WINDOWS 清单完整版（gui/registry.py）

```
WINDOWS = {
    # gui/windows/（BaseWindow 子类）
    "AddInstruments":    "gui.windows.WindowAddInstruments8_kj1_withelectrode.AddInstrumentsWindow",
    "AddLoops":         "gui.windows.WindowAddLoops11_Le_withelectrode.AddLoopsWindow",
    "Calibration":       "gui.windows.WindowCalibrations_v2_Cheng.CalibrationWindow",
    "WindowDelayGenerator": "gui.windows.WindowDelayGenerator_v2_Cheng.DelayGenratorWindow",
    "Schlag":           "gui.windows.WindowSchlag_Cheng.Schlag_window",

    # gui/dao/（QWidget，非 BaseWindow）
    "DAOControl":       "gui.dao.DAOControl_1.ControlDAO",
    "AOPanel":          "gui.dao.AOPanel_1.PanelAO",
    "DOPanel":          "gui.dao.DOPanel_1.PanelDO",

    # gui/common/
    "CountIterations":   "gui.common.CountIterations_Cheng.IterationsControl",
    "CountIterationsSL":  "gui.common.CountIterations_Cheng.IterationsSL",
    "DialogExpName":      "gui.common.DialogExpName_Cheng.TestDialog",

    # devices/awg/（独立窗口）
    "AWG_with_Siglent":  "devices.awg.WindowAWG_with_Siglent_Cheng.AWG_window",
    "AWG_AOM_Addressing": "devices.awg.AWG_AOM_Addressing_Cheng.AWG_window",
    "AWG_AOM_Addressing_Cheng_1": "devices.awg.AWG_AOM_Addressing_Cheng_1.AWG_window",
    "AWG_singleAddressing": "devices.awg.AWG_singleAddressing_Cheng.AWG_window",
    "AWG_singleAddressing_250MHz": "devices.awg.AWG_singleAddressing_250MHz_Cheng.AWG_window",
    "AWG_SP_MW":         "devices.awg.AWG_SP_MW_Cheng.AWG_window",
    "AWG_SP_MW_DC":      "devices.awg.AWG_SP_MW_DC_Cheng.AWG_window",
    "AWG_PD_MW":         "devices.awg.AWG_PD_MW_Cheng.AWG_window",

    # devices/vsg/
    "VSG_SinolinkSLVS44A": "devices.vsg.VSG_SinolinkSLVS44A_Tab_Le_v1.VSG_Tab",
    "VSG_KSWVSG02":        "devices.vsg.legacy.VSG_KSWVSG02_Tab_guo_kj.VSG_Tab",
    "VSG_SMM100A":         "devices.vsg.legacy.VSG_SMM100A_Tab_Cheng.AWG_window",

    # C6 设备管理（新增）
    "DeviceWindow":    "gui.device_window.DeviceOverviewWindow",
    "DevicePanel":     "gui.device_panel.DevicePanel",
}
```

---

*文档结束 — 基于 `main/ControlExp_v20.py`、`gui/windows/`、`gui/dao/`、`gui/common/`、`bridge/_migrate.py` 的只读扫描，不修改任何代码。*
