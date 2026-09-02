# 研读：旧版 Instruments 动态添加与电极形态

> 任务：t17（s3）  
> 角色：桥接工程师（minimax27-g1）  
> 目的：为 Q4/Q5 定稿提供素材——①旧版 Instruments 动态添加机制 ②电极参数排布 ③Devices 表格包容方案 ④电极最小维持方案  
> 状态：只读研读，未改代码  

---

## 目录

1. [旧版 Instruments 动态添加完整机制](#1-旧版-instruments-动态添加完整机制)
2. [电极参数在旧版的确切排布](#2-电极参数在旧版的确切排布)
3. [Devices 表格包容动态添加的候选方案](#3-devices-表格包容动态添加的候选方案)
4. [电极维持旧版的最小方案](#4-电极维持旧版的最小方案)
5. [Vx/Vy/Vz 双身份冲突（t14 高危发现）](#5-vxvyvz-双身份冲突t14-高危发现)

---

## 1. 旧版 Instruments 动态添加完整机制

### 1.1 核心数据结构

**文件**：`gui/windows/WindowAddInstruments8_kj1_withelectrode.py`

```
paramInstru : list
  每个仪器一行，格式因类型而异：
  
  普通单参仪器（如 MW Generator 1）：
    [仪器类型名称(str), 参数值(float)]
    例：["MW Generator 1", 6800.0]

  Raman 双参仪器：
    [仪器类型名称(str), [FRE值(float), AMP值(float)]]
    例：["Raman", [1064.0, -10.0]]
    
  Choose（空选择）：
    [0]  ← 占位符，表示未选
```

### 1.2 动态添加流程（用户操作链）

```
Step 1：用户点击 "Add one Instrument" 按钮
  → addOneInstrument()（L68-82）
  → self.nbInstru += 1
  → self.paramInstru += [[0]]  ← 添加占位行
  → 创建 QLabel "Instrument N"（L74-76）
  → 创建 ComboInstru 下拉框（L79-80）
  → 将这两个 widget 加入 list_widgets_per_instru

Step 2：用户从下拉框选择仪器类型
  → on_activated_comboInstru(text)（L239-293）
  → clean_layout_instru()：清除该行的旧控件（L241）
  → 根据类型动态创建参数输入控件（L242-290）
    - Raman：创建 labelFreq + leFreq + labelAmp + leAmp（双输入框）
    - 其他：创建 labelFreq + leFreq（单输入框）
  → paramInstru[index] = [类型名, 值] 或 [类型名, [值1, 值2]]

Step 3：用户输入参数值
  → whichFreq(text)：将值写入 paramInstru[index][1]（L295-312）
  → whichAmp(text)：将 AMP 写入 paramInstru[index][1][1]（L314-329）
  → 两个方法都只写入内存，不发命令

Step 4：用户点击 "OK" 按钮
  → setInstruParam() → emit setInstruParamSignal（L110-111）
  → ExpControl.createParamInstru() 捕获信号（L1319）
  → self.paramInstru = self.addInstrumentsWindow.paramInstru（L1516）
  → paramInstru 写入 ExpControl 实例（供后续实验使用）

Step 5（删除仪器）：
  → removeInstrument(index)：删除 paramInstru[index]（L88-108）
  → clean_layout_instru() 清除控件（L331-339）
```

### 1.3 59 种仪器类型的下拉框清单

**来源**：`ComboInstru.INSTRUMENT_UNITS`（L166-225）

```
分类（按 INSTRUMENT_UNITS 出现顺序）：

[通用]
Choose (空)

[EOM/激光]
Blue Frequency         单位: MHz
Blue amplitude        单位: dBm
Red Frequency         单位: MHz
Red amplitude         单位: dBm

[MW]
MW Generator 1       单位: MHz
MW Generator 2       单位: MHz
MW Carrier           单位: MHz

[AWG]
AWG Generator        单位: MHz

[Raman]
Raman frequency      单位: MHz
Raman modulation     单位: Hz
Raman amplitude      单位: dBm
Raman (复合双参)     单位: FRE(MHz)+AMP(dBm)

[电极 Vx/Vy/Vz]
Vx                   单位: mV
Vy                   单位: mV
Vz                   单位: mV

[电极 offsets V1-V8]
V1offset(V001)        单位: mV
V2offset(V011)        单位: mV
V3offset(V000)        单位: mV
V4offset(V010)        单位: mV
V5offset(V100)        单位: mV
V6offset(V110)        单位: mV
V7offset(V101)        单位: mV
V8offset(V111)        单位: mV

[RF/AOM]
840 trap AOM(amp)     单位: mV
840 trap FRE          单位: MHz
moving tweezer AOM(amp) 单位: mV
moving tweezer FRE   单位: MHz
coolmot AOM(amp)     单位: mV
coolmot FRE          单位: MHz
coolpush AOM(amp)    单位: mV
coolpush FRE         单位: MHz
repump AOM(amp)      单位: mV
repump FRE           单位: MHz
raman_repump AOM(amp) 单位: mV
raman_repump FRE    单位: MHz

[OP]
Push for OP fre      单位: MHz
Push for OP amp      单位: mV
Optical Pumping fre   单位: MHz
Optical Pumping amp   单位: mV

[RB]
RB1 fre              单位: MHz
RB1 amp              单位: mV
RB1 FSK carrier     单位: MHz
RB1 FSK hop         单位: MHz
RB2 fre              单位: MHz
RB2 amp              单位: mV
RB3 fre              单位: MHz
RB3 amp              单位: mV

[寻址]
Addressing offset_x   单位: um
Addressing offset_y  单位: um
Addressing fre       单位: MHz（never dispatched）
Addressing amp       单位: mV（never dispatched）

[里德堡]（旧版已移除？下拉框中有但实际未用）
Rydberg Blue AOM fre 单位: MHz
Rydberg Blue AOM amp 单位: mV
Rydberg Red AOM fre  单位: MHz
Rydberg Red AOM amp  单位: mV

[Freezing]
freezing pulse freq  单位: MHz
freezing pulse amp   单位: (0-63)（整数挡位）
```

### 1.4 关键设计特征（对新版的启示）

| 特征 | 说明 | 对新版 Devices 表格的启示 |
|------|------|----------------------|
| **动态添加** | 用户自己决定加几台、哪些类型 | Devices 表格预填 32 台（registry 固定）vs 动态增删，需决策 |
| **下拉框类型选择** | 选择即决定参数数量（Raman=双参，其他=单参） | 新版如何体现"选类型→出现参数行" |
| **内存缓冲** | 参数先存 paramInstru，点击 OK 才写入 ExpControl | 新版是否保留这个"编辑缓冲"阶段 |
| **删除靠编号** | removeInstrumentLE 输入编号删除（反人类工程） | 新版应有勾选/右键删除 |
| **无连接状态** | 旧版完全不管设备是否在线 | 新 Devices 表格已有连接状态列（device_window.py L253） |

---

## 2. 电极参数在旧版的确切排布

### 2.1 旧版 Instruments 页中的电极排布

**来源**：`WindowAddInstruments8_kj1_withelectrode.py` `INSTRUMENT_UNITS` L176-186

```
在 ComboInstru 下拉框中的顺序：

Vx          → 第11项（下标10）  单位 mV
Vy          → 第12项           单位 mV
Vz          → 第13项           单位 mV
V1offset(V001) → 第14项         单位 mV
V2offset(V011) → 第15项
V3offset(V000) → 第16项
V4offset(V010) → 第17项
V5offset(V100) → 第18项
V6offset(V110) → 第19项
V7offset(V101) → 第20项
V8offset(V111) → 第21项
```

注意：Vx/Vy/Vz 与 V1offset...V8offset **都在同一下拉框中**，用户可以选择任意多台电极仪器。

### 2.2 电极在 configInstru 调用链中的顺序

**来源**：`bridge/_migrate.py` L65-77 的 `_PARAM_MAP`

```
configInstru 调用顺序（按旧代码写死顺序）：

Vx         → V100.offset       (mV)
Vy         → V010.offset       (mV)
Vz         → V001.offset       (mV)
V1offset   → V001.offset       (mV)  ← V001 与 Vz 撞车！
V2offset   → V011.offset
V3offset   → V000.offset       (mV)  ← V000 与 Vz 撞车！
V4offset   → V010.offset       (mV)  ← V010 与 Vy 撞车！
V5offset   → V100.offset       (mV)  ← V100 与 Vx 撞车！
V6offset   → V110.offset
V7offset   → V101.offset
V8offset   → V111.offset
```

**这是旧版遗留问题**：Vx/Vy/Vz 同时存在，且与 Voffset 共享同一个物理设备标签（Vijk），但在下拉框中是独立选项。

### 2.3 双身份冲突（高危，详见 §5）

```
Vx/Vy/Vz（electrostatic bias）：
  registry 独立设备 AWG_Vx/AWG_Vy/AWG_Vz（Keysight VISA，GPIB 0::10）
  下拉框选项名 "Vx" → _migrate.py 映射到 V100/V010/V001

V1offset...V8offset（electrode offset）：
  registry 无独立设备
  下拉框选项名 "V1offset" → _migrate.py 映射到 V001/V011/V000...

Vijk 矩阵（原子操控电极）：
  registry 独立设备 V000-V111（8 台 ElectrodeAdapter × 3 轴）
  无 UI 入口（旧版完全无独立电极控制面板）
```

---

## 3. Devices 表格包容动态添加的候选方案

### 3.0 现状基线

**来源**：`gui/device_window.py`（DeviceOverviewWindow）

```
列结构：设备名称 | 型号/接口 | 地址 | 模式 | 连接状态 | 最近命令 | 错误
数据源：sim/instrument_registry.json 的 32 台 DeviceSpec（固定）
双击行为：emit device_clicked(device_name) → 打开 DevicePanel（L287-294）
刷新机制：QTimer 2s 自动刷新 + 手动刷新按钮（L131-138）
```

**新版 Devices 表格的局限**：
- 只有 32 台固定设备，无法添加不在 registry 的设备
- 没有"添加仪器"按钮
- 设备参数在 DevicePanel（双击打开独立窗口），不在表格内编辑

### 方案 A：表格加"添加仪器"行为 + 行内编辑列

**思路**：在 Devices 表格底部增加一个特殊行为行（不是真实设备行），用户选择仪器类型后自动扩展为新行。

```
UI 改造：
  工具栏增加："+ 添加仪器" 按钮
  表格底部增加："────────── 添加新仪器 ──────────" 分隔行（灰色不可选）
  点击添加 → 弹出 ComboInstru（复用 INSTRUMENT_UNITS 下拉框）
  选择类型后 → 在表格末尾追加一行真实设备行（临时标记为 "未保存"）

行内编辑：
  新增行 = 未在 registry 注册的临时设备
  值列 = QLineEdit（scientific/combobox，根据仪器类型自动切换）
  确认后 → 写入 registry（增加 DeviceSpec）+ 同步 paramInstru

增删改查：
  + 添加：点击"添加仪器" → ComboInstru → 新增临时行 → 确认写入 registry
  - 删除：右键菜单 "移除此仪器" → 从 registry 删除 + 从表格移除
  改：在行内直接编辑 → 点击 OK 才写入（类似旧版 OK 按钮）
  查：点击行 → DevicePanel（已有行为）

优点：
  + 保留旧版"先加后配"的交互习惯
  + 与 registry 动态扩展机制天然对接
  + 不破坏现有 32 台固定设备的展示

缺点：
  - registry 的 DeviceSpec 动态增删需要修改 instrument_registry.json 写入逻辑
  - 临时设备（未保存）在 sim 模式下可能有适配器匹配问题
```

**改造文件**：`gui/device_window.py`
- L78-107 toolbar 增加添加按钮
- L111-123 表格新增"添加行"行为（特殊 item 类型）
- 新增 `_on_add_instrument()` / `_on_confirm_new_instrument()` 方法

---

### 方案 B：双击开面板 + 页顶"添加"按钮（更简洁）

**思路**：不做行内编辑，Devices 表格保持只读，双击/单击行跳到对应 DevicePanel。"添加仪器"作为独立操作，不进表格。

```
UI 改造：
  Devices 表格保持现状（只读，双击→DevicePanel）
  工具栏增加："+ 添加仪器" 按钮
  点击"添加仪器" → 弹出 AddInstrumentDialog（新对话框）
    ┌─ 添加仪器 ──────────────────┐
    │ 仪器类型：[ComboInstru 下拉框] │
    │ 地址: [QLineEdit]             │
    │ [确认] [取消]                │
    └────────────────────────────────┘
  确认后 → 写入 registry + 自动打开该设备的 DevicePanel

与旧版对比：
  旧版：Instruments Tab → 添加 → 设参数 → OK → paramInstru 写入 ExpControl
  新版：Devices 表格 → 添加 → 设参数 → 确认 → registry + DevicePanel

优点：
  + 实现最简单，不改表格本身
  + 与现有 DevicePanel 双击打开机制完全兼容
  + 添加流程与旧版 paramInstru 写入解耦（不需要 createParamInstru）

缺点：
  - 表格和添加操作分离，用户需要在两个地方操作
  - 新设备参数需要手动在 DevicePanel 里编辑，不如行内直观
```

**改造文件**：`gui/device_window.py`（toolbar + 新增 `AddInstrumentDialog` 类）
**复用**：`ComboInstru.INSTRUMENT_UNITS`（L166-225）直接 import 使用

---

### 方案 C：表格行内 + 右侧参数抽屉

**思路**：Devices 表格右侧增加一个可折叠的"参数编辑抽屉"，选中某行时抽屉自动展开显示该设备参数。

```
UI 改造：
  主布局改为：QMainWindow + QSplitter（水平分割）
  左侧：Devices 表格（固定宽度，可选是否隐藏）
  右侧：参数编辑抽屉（QStackedWidget，按选中设备切换内容）

  抽屉内容 = 选中设备的 DevicePanel（或等效参数表单）
  无选中时 → 抽屉显示"选择一台设备以编辑参数"

行内编辑：
  表格列"设备名称"双击 → 在右侧抽屉打开 DevicePanel
  "添加仪器" → 抽屉显示 AddInstrumentDialog（无选中设备时）

优点：
  + 选中即编辑，零导航成本
  + 避免行内控件复杂度（双击比直接编辑更安全）
  + 抽屉可折叠，不占空间

缺点：
  - 需要改造 device_window.py 主布局（QSplitter + QStackedWidget）
  - 右侧抽屉宽度需要合理设置（避免挤压表格）
  - 窗口 resize 时 splitter 比例需要持久化
```

**改造文件**：`gui/device_window.py`
- 主布局从 `QVBoxLayout` → `QSplitter`（水平）
- 新增 `_build_param_drawer()` 方法
- 改造 `_on_table_click()` / `_on_table_double_click()`

---

### 三方案对比

| 维度 | 方案 A（行内编辑） | 方案 B（双击开面板） | 方案 C（参数抽屉） |
|------|-----------------|-------------------|-----------------|
| **实现成本** | 中（需改表格行为） | 低（最简单） | 高（需改主布局） |
| **与旧版习惯相似度** | 高（加→配→OK） | 中（多了表格层） | 低（全新交互） |
| **参数编辑直观性** | 高（行内） | 中（双击跳窗） | 高（选中即见） |
| **临时设备处理** | 好（行内标记） | 好（对话框） | 一般（需抽屉特殊处理） |
| **推荐优先级** | 🟡 备选 | ✅ **首选** | 🟡 备选（长期） |

**推荐方案 B**：成本最低，与现有 DevicePanel 双击机制完全兼容，ComboInstru.INSTRUMENT_UNITS 直接复用。

---

## 4. 电极维持旧版的最小方案

### 4.1 用户指示

用户明确："电极相关不常用，维持旧版即可"。

### 4.2 旧版电极 UI 的实际形态

**Instruments Tab 内**（`WindowAddInstruments8_kj1_withelectrode.py`）：

电极参数在 ComboInstru 下拉框中作为普通选项出现。用户添加一台电极仪器（如 "Vx"）后，出现一个 mV 输入框。这是电极参数在旧版的**唯一 UI 入口**。

**无独立电极控制面板**，Vijk 矩阵完全无 UI。

### 4.3 最小维持方案：在 Devices 表格中按现状呈现

```
核心原则：不动旧版逻辑，只把旧版行为映射到新版表格

Devices 表格中电极设备的处理：

1. Vx/Vy/Vz（Electrostatic bias，registry 独立设备）
   → 在 registry 中就是 AWG_Vx / AWG_Vy / AWG_Vz（Keysight VISA）
   → 表格中正常显示（device_window.py 从 registry 加载）
   → 双击 → DevicePanel（参数：offset，单位 mV）
   → 旧版下拉框中的 "Vx" 选项在运行时映射到 V100.offset

2. V1offset...V8offset（旧版下拉框选项，无独立 registry 设备）
   → 这些选项是旧版遗留：用户选了 "V1offset"，实际写的是 V001.offset
   → registry 中没有 "V1offset" 设备，只有 V000/V001/V011 等
   → **新版不支持**：registry 没有这些设备，无法在 Devices 表格中呈现
   → 解决方案：在 AddInstrumentDialog 的 ComboInstru 中标注 "(旧版映射)"
     或直接去掉这些旧版选项（对应 _migrate.py 中 none 的那些）

3. Vijk 矩阵（V000-V111，原子操控电极，无 UI）
   → 旧版无 UI
   → 新版最小方案：只在 registry 中存在，Devices 表格正常显示
   → 双击 V001 → DevicePanel（参数：voltage/offset）
   → **不需要任何特殊 UI**，只是让 Vijk 在表格中有位置
```

### 4.4 旧版与新版的电极参数映射总结

| 旧版下拉框选项 | 新版 registry 设备 | 实际控制的物理设备 | Devices 表格 | DevicePanel 参数 |
|--------------|------------------|------------------|------------|----------------|
| Vx | AWG_Vx（Keysight VISA） | 静电偏置电压 | ✅ 正常显示 | offset(mV) |
| Vy | AWG_Vy（Keysight VISA） | 静电偏置电压 | ✅ 正常显示 | offset(mV) |
| Vz | AWG_Vz（Keysight VISA） | 静电偏置电压 | ✅ 正常显示 | offset(mV) |
| V1offset...V8offset | ❌ 无独立设备（映射到 V000-V111） | 电极偏置 | ❌ 表格无行（需 AddInstrumentDialog 特殊处理） | offset(mV) |
| Vijk（V000-V111） | ✅ ElectrodeAdapter（8台×3轴） | 原子操控电压 | ✅ 正常显示 | voltage(V)/offset(V) |

---

## 5. Vx/Vy/Vz 双身份冲突（t14 高危发现）

### 5.1 冲突描述

**来源**：`bridge/_migrate.py` L67-77 + `sim/instrument_registry.json`

```
冲突一：Vx/Vy/Vz 同时存在于两套体系

  [体系 A] registry 独立设备：
    AWG_Vx → instrument_registry.json: Keysight VISA GPIB 0::10，参数 offset
    AWG_Vy → 同上，参数 offset
    AWG_Vz → 同上，参数 offset

  [体系 B] _migrate.py 映射：
    "Vx" → (V100, offset, mV)
    "Vy" → (V010, offset, mV)
    "Vz" → (V001, offset, mV)
    
    → 下拉框选 "Vx" 时，实际写的是 V100.offset（AWG_Vx 的参数）
    → 但 Vijk 矩阵中 V100 也是一个电极设备

冲突二：Vx 与 V1offset...V8offset 撞车

  "Vx"     → V100.offset  ← AWG_Vx
  "V5offset" → V100.offset  ← Vijk V100
  
  两者写的是同一个物理设备的同一个参数！
  如果用户同时在 Instruments Tab 添加了 "Vx" 和 "V5offset"，
  configInstru 会向同一个 V100.offset 写入两个不同的值——后者覆盖前者。

冲突三：Vz 与 V3offset 撞车

  "Vz"      → V001.offset
  "V3offset(V000)" → V000.offset ← 注意：V3 标的是 V000
  "V1offset(V001)" → V001.offset
  
  Vz → V001.offset
  V1offset → V001.offset
  两者写同一个位置！
```

### 5.2 新版如何处理这个冲突

**新版 Devices 表格的天然隔离**：

```
新版 registry（32 台设备）：
  AWG_Vx / AWG_Vy / AWG_Vz → 静电偏置
  V000 / V001 / V010 / V011 / V100 / V101 / V110 / V111 → Vijk 电极矩阵

  两者是独立的 registry 设备！
  Devices 表格中有两套独立的行：
    [AWG_Vx] ← 静电偏置设备，双击打开 DevicePanel(offset)
    [V100]   ← Vijk 矩阵设备，双击打开 DevicePanel(voltage/offset)

旧版的冲突：
  下拉框选 "Vx" → _migrate 映射到 V100.offset
  但旧版没有 Vijk 矩阵的独立 UI，所以这个冲突被隐藏了
  
新版的正确做法：
  保留 AWG_Vx/Vy/Vz（静电偏置）和 Vijk（V000-V111，电极矩阵）
  两套独立，零冲突
  旧版 Instruments Tab 中的 "Vx" 选项建议在 AddInstrumentDialog 中标注：
    "Vx (静电偏置，→ AWG_Vx)" vs "V5offset (电极偏置，→ V100)"
```

### 5.3 旧版 ComboInstru 选项的清理建议

**来源**：`ComboInstru.INSTRUMENT_UNITS` L176-186

建议在新版 AddInstrumentDialog 中，对旧版电极选项做如下标注：

```
保留（带标注）：
  Vx (静电偏置)        → 映射到 AWG_Vx
  Vy (静电偏置)        → 映射到 AWG_Vy
  Vz (静电偏置)        → 映射到 AWG_Vz

建议移除（冲突项）：
  V1offset(V001)      → 与 Vz 冲突，实际映射到 V001.offset（Vijk 矩阵已有 V001 设备）
  V2offset(V011)      → V011 矩阵设备已有
  V3offset(V000)      → 标注与 Vz 冲突（V3 实际是 V000 不是 V000 的 offset）
  V4offset(V010)      → 与 Vy 冲突
  V5offset(V100)      → 与 Vx 冲突
  V6offset(V110)      → V110 矩阵设备已有
  V7offset(V101)      → V101 矩阵设备已有
  V8offset(V111)      → V111 矩阵设备已有

备选保留（如果用户确实需要单独控制电极 offset）：
  V1offset...V8offset → 保留，但标注 "(电极 Vijk 偏置)"
  ComboInstru 中的 Vx/Vy/Vz 改为单独分组
```

---

## 附录：关键代码位置索引

| 文件 | 行号 | 用途 |
|------|------|------|
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | L68-82 | `addOneInstrument()` 动态添加仪器 |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | L79-80 | `ComboInstru` 创建 |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | L166-225 | `INSTRUMENT_UNITS` 59 种仪器类型 |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | L239-293 | `on_activated_comboInstru()` 动态创建参数控件 |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | L295-329 | `whichFreq/whichAmp` 参数写入 |
| `gui/windows/WindowAddInstruments8_kj1_withelectrode.py` | L88-108 | `removeInstrument()` 删除仪器 |
| `main/ControlExp_v20.py` | L1319 | `setInstruParamSignal → createParamInstru` |
| `main/ControlExp_v20.py` | L1510-1517 | `createParamInstru()` 写入 ExpControl.paramInstru |
| `bridge/_migrate.py` | L67-77 | Vx/Vy/Vz 与 Voffset 的冲突映射 |
| `gui/device_window.py` | L78-107 | 工具栏（刷新/自动刷新） |
| `gui/device_window.py` | L111-123 | 表格列结构 |
| `gui/device_window.py` | L287-294 | `_on_table_double_click()` → DevicePanel |
| `gui/device_window.py` | L131-138 | QTimer 2s 自动刷新 |
| `gui/device_panel.py` | L194-277 | `_build_param_list()` 参数行生成 |

---

*本研读文档为只读研读，未修改任何源代码。所有引用标注文件:行号，供 Q4/Q5 定稿使用。*
