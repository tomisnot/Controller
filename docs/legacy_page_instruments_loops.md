# 旧版功能逻辑·Instruments 页与 Loops 页

> 任务：t19（u1）  
> 角色：桥接工程师（minimax27-g1）  
> 目的：功能完整性基准文档——新版完成后逐条勾选防功能缺失  
> 状态：只读研读，未改代码  

---

## 目录

- [§A：Instruments 页功能逻辑](#a-instruments-页功能逻辑)
- [§B：Loops 页功能逻辑](#b-loops-页功能逻辑)

---

## §A：Instruments 页功能逻辑

### A0. 页面职责一句话

> **Instruments 页负责：用户动态配置本次实验使用的仪器集合（类型、地址、参数值），生成 `paramInstru` 列表，在每次实验运行前通过 `configInstru()` 将参数写入各物理设备。**

---

### A1. 功能点清单

#### F1：动态添加仪器

**是什么**：用户按需添加实验所需仪器，每台独立配置。

**用户操作**：
1. 点击 "Add one Instrument" 按钮 → 创建新行
2. 从 ComboInstru 下拉框选择仪器类型
3. 输入参数值（Raman 仪器有 FRE + AMP 两个输入框）

**数据写到哪**：
```
self.paramInstru[j] = [仪器类型名(str), 参数值(float)]
  或 [仪器类型名, [FRE值(float), AMP值(float)]]（Raman）
```
存储位置：`WindowAddInstruments8_kj1_withelectrode.py` L60，`self.paramInstru: list`

**消费点**：
- `main/ControlExp_v20.py` L1319：`addInstrumentsWindow.setInstruParamSignal.connect(self.createParamInstru)`
- `main/ControlExp_v20.py` L1516：`self.paramInstru = self.addInstrumentsWindow.paramInstru`
- `experiment/ThreadRunExperiment16_Le_withelectrode.py` L678：`self.nbInstru = len(self.parent.paramInstru)`

---

#### F2：仪器类型动态选择（ComboInstru 下拉框）

**是什么**：59 种仪器类型的下拉框，选择类型后动态决定需要几个参数输入框。

**来源**：`ComboInstru.INSTRUMENT_UNITS`（L166–225）

| 类型分类 | 数量 | 参数特点 |
|---------|------|---------|
| EOM（Blue/Red Freq + Amp） | 4 | 单参（Freq）+ 单参（Amp） |
| MW（MW Gen 1/2, Carrier） | 3 | 单参 |
| AWG | 1 | 单参 |
| Raman | 1 | 双参（FRE + AMP） |
| 电极 Vx/Vy/Vz + V1-8offset | 12 | 单参 |
| RF/AOM（trap/tweezer/coolmot/coolpush/repump/raman_repump） | 14 | 单参 |
| OP（Push/OpticalPumping） | 4 | 单参 |
| RB1/2/3（F/FSK） | 9 | RB1 有 FSK carrier+hop |
| Addressing | 4 | Addressing 有 FRE/AMP 但从未被 dispatch（L141-142） |
| Rydberg（已从 configInstru 移除） | 4 | 下拉框保留但无效 |
| FreezingPulse | 2 | 单参 |
| Choose（空） | 1 | 占位 |

**动态控件创建**（`on_activated_comboInstru`，L239–293）：
- Raman：创建 `leFreq` + `leAmp` 两个输入框
- 其他：创建 `leFreq` 一个输入框

**消费点**：`experiment/ThreadRunExperiment16_Le_withelectrode.py` L683–L876，`configInstru()` 中 `for j in range(nbInstru): instru_name = self.parent.paramInstru[j][0]`，按名字分发配置命令。

---

#### F3：仪器参数值编辑（内存缓冲）

**是什么**：用户输入的参数值先写入 `paramInstru`，不立即发送到设备。

**关键代码**：
```
whichFreq(text) → paramInstru[index][1] = float(text)（L295–312）
whichAmp(text)  → paramInstru[index][1][1] = float(text)（L314–329）
```

**设计意图**：先编辑，确认后再写入 ExpControl（避免中途发送到设备）。

---

#### F4：OK 按钮 → 写入 ExpControl（setInstruParamSignal）

**是什么**：用户完成所有仪器配置后，点击 OK，将 `paramInstru` 写入 `ExpControl.paramInstru`。

**信号链**：
```
点击 OK（WindowAddInstruments8_kj1_withelectrode.py L55）
→ setInstruParam() → self.setInstruParamSignal.emit()（L110-111）
→ ExpControl.createParamInstru()（main/ControlExp_v20.py L1319, L1510-1517）
→ self.paramInstru = self.addInstrumentsWindow.paramInstru
```

**注意**：这一步只是内存复制，不发 SCPI 命令到设备。

---

#### F5：删除仪器

**是什么**：用户输入编号删除已添加的仪器。

**用户操作**：
1. 在 `removeInstrumentLE` 输入要删除的仪器编号（1-indexed）
2. 点击 "Remove" 按钮

**关键代码**：`removeInstrument(index)`（L88–108）：
- 从 `self.paramInstru.pop(index)` 删除对应行
- 更新后续仪器的控件索引
- 清理已删除行的 widget（`clean_layout_instru`，L331–339）

---

#### F6：configInstru——实验运行时配置仪器

**是什么**：每次实验运行（每个 step 开始前），读取 `paramInstru` 配置所有仪器参数。

**消费点链**：
```
scheduler.run() → scheduler._run_superloop() → scheduler._do_step()
→ self._config_instru()  # = configInstru（scheduler.py L312）
→ ThreadRunExperiment16.configInstru()（L676）
→ 对每个 paramInstru[j] 分发到 bridge.set()（_migrator.config()）
```

**关键细节**：
- EOM（Blue/Red Frequency）：使用 `ramp=True` 参数（despacito 渐进调频，`configInstru` L688–695）
- EOM Amplitude：普通 `bridge.set()`（L697–705）
- MW/AWG/RF/OP/RB：全部走 `bridge.set()` via `_migrator.config()`
- Vx/Vy/Vz：写入 `_V[]` 数组（静电偏置，L720–734）
- V1-8offset：写入 `_V_offset` 字典（电极 offset，L735–774）
- 电极实际更新：在 `configInstru` 末尾统一调用 `_update_electrodes()`，根据变化标志决定是否重新生成所有 8×3 个 AWG 电极电压向量

**电极更新机制**（`configInstru` L680–681, L876–920）：
```python
self._electrode_update_flag = False  # Vx/Vy/Vz 改变 → 重新计算所有电极
self._offset_update_labels = set()     # 单个 offset 改变 → 只更新对应电极
```

---

#### F7：Instruments 与 Loops 的联动（仪器参数作为扫描对象）

**是什么**：Loops 页可以扫描仪器参数（如 Blue Frequency），每次迭代在 `oneSLIteration` 中更新 `paramInstru[j][1]`。

**数据流**：
```
Loops 扫描 → oneSLIteration(paramInstru[j][1] = new_value)（ThreadRunExperiment16 L114-146）
→ configInstru 读取更新后的 paramInstru → bridge.set(BlueEOM, frequency, new_value)
```

**关键代码**：`oneSLIteration` L114（Blue Frequency）、L119（Red）、L124–L128（MW）、L136（L139，AWG）——对每台仪器扫名匹配后更新对应参数值。

---

### A2. 隐藏功能 / 易遗漏点

| 遗漏项 | 位置 | 说明 |
|--------|------|------|
| Rydberg 选项 | ComboInstru L221–224 | 下拉框有 Rydberg 4项，但 configInstru 中无处理分支，旧版已废弃 |
| Addressing FRE/AMP | L141–142（_migrate.py） | `Addressing fre/amp → None`，永不 dispatch |
| 参数值类型不验证 | whichFreq/whichAmp | `try float() parse`，输入非数字不报错，静默忽略（L297, L327） |
| 删除时索引不越界检查 | removeInstrument L92 | `if 0 <= index < self.nbInstru`，有检查，但越界时静默不操作 |
| Raman 的 FRE 和 AMP 分开存储 | paramInstru[j][1] 是列表 | `whichFreq` 写 `paramInstru[j][1][0]`，`whichAmp` 写 `paramInstru[j][1][1]` |
| configInstru 中 Vx/Vy/Vz 与 Vijk 矩阵冲突 | ThreadRunExperiment16 L720–734 | Vx/Vy/Vz 同时存在两套体系：静电偏置（Keysight AWG_Vx）和电极矩阵（ElectrodeAdapter V100），`_migrate.py` 映射时两者冲突 |
| "Choose" 占位 | ComboInstru L167 | 用户误选 Choose 时 paramInstru 存 `["Choose", 0]`，configInstru 中无分支处理，静默跳过 |

---

### A3. 与新版映射

| 功能点 | 旧版位置 | 新版（A/B 稿）对应 | 遗漏风险 |
|--------|---------|-------------------|---------|
| 动态添加仪器 | WindowAddInstruments8 L68-82 | Devices 表格 + AddInstrumentDialog（B 稿方案 B / t17 研究） | ⚠️ 新版可能只展示 registry 固定设备，不支持动态添加 |
| 59 类型下拉框 | ComboInstru L166-225 | AddInstrumentDialog 复用 INSTRUMENT_UNITS | ⚠️ Rydberg/Addressing FRE/AMP 等废弃选项需清理 |
| paramInstru 内存缓冲 + OK 提交 | WindowAddInstruments8 L54-111 | DevicePanel 行内编辑（B 稿 Layer1B）或 registry 两阶段提交 | ✅ 新版 registry 已有对应机制 |
| configInstru 消费 | ThreadRunExperiment16 L676-920 | bridge.set() via DeviceBridge | ⚠️ despacito ramp=True 行为（EOM 渐进调频）需在新版保留 |
| 电极 Vx/Vy/Vz 双重身份 | ThreadRunExperiment16 L720-734 + _migrate.py L67-77 | Devices 表格分开呈现 AWG_Vx/Vy/Vz 和 Vijk 矩阵 | ⚠️ t14 高危：Vx→V100 和 V5offset→V100 冲突需在新版解决 |
| 仪器参数作为扫描对象 | oneSLIteration L114-146 | Loops 页中仪器参数 SL 类型可继续使用 | ⚠️ 需要 Loops 页继续支持扫描仪器参数类型 |
| 删除仪器 | WindowAddInstruments8 L88-108 | Devices 表格右键删除 | ✅ 新版可实现 |

---

## §B：Loops 页功能逻辑

### B0. 页面职责一句话

> **Loops 页负责：用户定义 SuperLoop 扫描实验——每行是一个扫描维度（参数类型 + 扫描范围 + 步数），实验运行时由 scheduler 驱动嵌套进位，在每次迭代中更新对应配置数组（timeInstruction / paramInstru / paramDG）。**

---

### B1. 功能点清单

#### F1：SuperLoop 动态添加（Add one loop）

**是什么**：用户添加扫描维度（一个 loop = 一个参数扫描）。

**用户操作**：点击 "Add one loop" → 在 SL 区域滚动区域新增一行。

**数据写到哪**：`self.paramSL[i] = [0]*9`（9字段，L214），`self.list_widgets_per_SL`（控件列表，L215），`self.despacito_list`（L216）。

**9字段结构**：
```
paramSL[i][0]: key_parameter  (str)  ← 参数类型名，如 "Blue Frequency"
paramSL[i][1]: step_n°        (str)  ← 要修改的 step 编号（如 "all" 或 "1,3,5"）
paramSL[i][2]: channel_n°     (str)  ← 通道编号（如 "1"），DO/AO/DG 扫描用
paramSL[i][3]: scale          (str)  ← "linear scale" / "log scale" / "at will" / "at will better"
paramSL[i][4]: list_to_get    (str)  ← 数值列表或 Python 代码字符串
paramSL[i][5]: start_value    (float) ← 起始值（linear/log 用）
paramSL[i][6]: step_value     (float) ← 步进值（linear/log 用）
paramSL[i][7]: nb_steps       (int)   ← 步数
paramSL[i][8]: initial_step   (int)   ← 起始索引（默认0）
```

---

#### F2：扫描参数类型选择（ComboParameter 下拉框）

**是什么**：45 种扫描参数类型，决定扫描作用于哪个配置数组。

**来源**：`ComboParameter.list_parameter`（L468–515）

| 参数分类 | 控制目标 | 配置数组 |
|---------|---------|---------|
| Duration Step | 实验 step 时长 | `timeInstructionDO[0][step]` |
| State DO | DO 电平 | `timeInstructionDO[ch][step]` |
| Value AO | AO 电压 | `timeInstructionAO[ch][step]` |
| Delay Generator | DG 延迟 | `paramDG[line][col]` |
| 仪器参数（Blue/Red Freq, MW, Raman, AWG, Vx/Vy/Vz, Voffset, RF/AOM, OP, RB, Addressing, FreezingPulse） | 仪器频率/功率/电压 | `paramInstru[j][1]` |

**参数→配置数组映射**（oneSLIteration L47–77）：完全靠 if-elif 硬编码扫名匹配，无泛型抽象。

---

#### F3：扫描范围配置（四种 scale）

**Linear scale**：`start_value` + `step_value` + `nb_steps` → `np.linspace(start, start+(n-1)*step, n)`

**Log scale**：`start_value` + `step_value` + `nb_steps` → `np.logspace(log_start, log_start+(n-1)*log_step, n)`

**At will**（自定义列表）：用户直接在 `QTextEdit` 中输入逗号分隔的数值列表（L647–655）。

**At will better**（Python 代码）：用户输入 Python 代码生成 `list_to_get`（L657–730）：
- 支持 `import numpy as np`
- 支持任意表达式
- 附有 "Show" 按钮 + matplotlib 实时绘图预览（L712–731）
- 带 Python 语法高亮（`_PyHighlighter`，L678–709）

---

#### F4：SuperLoop 嵌套进位（scheduler._run_superloop）

**是什么**：多个 SL 行支持嵌套扫描，内层完成后进位到外层。

**来源**：`experiment/scheduler.py` L166–267，`ThreadRunExperiment16` L592–681

```
scheduler._run_superloop() 核心逻辑：
  length = len(list_params_SL)  ← SL 行数
  indexLoopMax = length - 1    ← 最内层索引
  
  # 进位逻辑（scheduler.py L220–256）：
  for x in range(indexLoopMax, -1, -1):
      if self.compteurSL[x] >= nb_steps(x):
          self.compteurSL[x] = 0          # 复位当前层
          if x > 0:
              self.compteurSL[x-1] += 1    # 进位到外层
          else:
              endLoop = True               # 全部完成
              break
      else:
          break  # 当前层未完成，内层继续
  
  # 发射 GUI 更新信号
  if changed:
      self._emit_update_SL(x)  # L193：x = 最内层索引
      self._emit_update_GUI(x)
```

**计数器结构**：`self.compteurSL: list[int]` 每层一个计数器，`compteurSL[0]` 最外层。

---

#### F5：oneSLIteration——每次迭代更新配置数组

**是什么**：每次 SL 迭代执行时，根据当前 `compteurSL` 更新对应的配置数组。

**来源**：`ThreadRunExperiment16_Le_withelectrode.py` L29–L355

**核心数据流**：
```
compteurSL[x]  →  当前层 x 的迭代索引
value_list[x]  →  list_params_SL[x][4]  ← 完整扫描序列
paramChanged    →  value_list[compteurSL[x]]  ← 本次要写入的值

if key_parameter == "Blue Frequency":
    for j in range(nbInstru):
        if paramInstru[j][0] == "Blue Frequency":
            paramInstru[j][1] = float(paramChanged)  ← 更新仪器参数
```

**四类写入目标**：

| 参数类型 | 写入目标 | 索引方式 |
|---------|---------|---------|
| Duration Step | `timeInstructionDO[0][step-1]` | `list_step_index` |
| State DO / Value AO | `timeInstructionDO[ch][step]` / `timeInstructionAO[ch][step]` | `list_step_index` + `list_channel_index` |
| Delay Generator | `paramDG[line][col]` | `line=4*(step-1)+(ch-1)//2`, `col=2*((ch-1)%2)+3` |
| 仪器参数 | `paramInstru[j][1]` | 按名称在 paramInstru 中搜索匹配 |

---

#### F6：OK 按钮 → setSLParameters → createSLPanel

**是什么**：用户完成 SL 配置后点击 OK，生成 `list_params_SL` 并创建 SL 进度条。

**信号链**：
```
点击 OK（WindowAddLoops11 L297–299）
→ setSLParameters() → create_list_params_SL() → self.setSLParamSignal.emit()
→ ExpControl.createSLPanel()（main/ControlExp_v20.py L1319, L1519-1545）
→ 生成 SLPanel（CountIterations.IterationsSL）
→ 添加到主窗口顶部 sublayout（self.sublayout）
```

**create_list_params_SL**（L370–403）：将 `paramSL` 的 9 字段展开为 `list_params_SL`：
```
paramSL[i][0] → key_parameter
paramSL[i][1] → step_n°（"all" → range(nbSteps)）
paramSL[i][2] → channel_n°
paramSL[i][3] → scale
paramSL[i][4] → list_to_get（从文本解析或 exec("at will better")）
paramSL[i][5/6/7/8] → start/step/nbSteps/initialStep
```

---

#### F7：Dummy Lock 信息栏

**是什么**：右侧独立面板，读取 `D:/Controller_Share/InfoExchange/dummy_lock.txt` 显示 Dummy Lock 的状态信息。

**来源**：`WindowAddLoops11` L35–36（L35: `self.dummy_lock_list=[]`）和 L196–209（L196: `initDummyInfoPanel`）

**文件路径**：
```
DIR_INFO_EXCHANGE = 'D:/Controller_Share/InfoExchange'（main/ControlExp_v20.py L25）
dummy_lock_path = DIR_INFO_EXCHANGE + '/dummy_lock.txt'
```

**刷新机制**：启动时读取（L196–209），定时刷新（如果实现了 QTimer）。

**显示内容**：`QListWidget` 每行显示一个 Dummy Lock 项目（L204）。

**注意**：旧版有 `dirnameforDummyLock`（`main/ControlExp_v20.py` L23，L1078 模拟），新版需要保留此文件读取机制。

---

#### F8：Loop 切换（Switch）

**是什么**：交换两个 SL 行的顺序（即交换扫描优先级）。

**用户操作**：
1. 在 `switchLoopLE1/2` 输入两个编号
2. 点击 "Switch" 按钮

**关键代码**：`switchLoops()`（L244–259）：
- 交换 `self.paramSL[i]` 和 `self.paramSL[j]`
- 重新激活两个 `ComboParameter`（`activateComboParameter`，L256–257）

**设计意图**：内层/外层扫描顺序可以交换，影响嵌套进位顺序。

---

#### F9：Remove Loop

**是什么**：删除一个 SL 行。

**用户操作**：在 `removeLoopLE` 输入编号，点击 "Remove"。

**关键代码**：`removeLoop(index)`（L268–295）：
- `self.paramSL.pop(index)`（L277）
- 更新后续行索引
- 清理 widget（`removeWidget`/`deleteLater`，L286–290）

---

#### F10：Erase SL（清除全部）

**是什么**：清除所有 SL 配置。

**关键代码**：`eraseSL()`（L405–406）：
- 发射 `eraseSLSignal`
- `ExpControl.eraseSLPanel()`（main/ControlExp_v20.py L1547–1557）清除 `paramSL`/`list_params_SL` 和 SLPanel 控件

---

### B2. 隐藏功能 / 易遗漏点

| 遗漏项 | 位置 | 说明 |
|--------|------|------|
| **Dummy Lock 信息栏完全未提** | WindowAddLoops11 L35-36, L196-209 | t10（群评P3）发现：A/B 稿均遗漏此功能！ |
| Despacito EOM 渐进调频 | oneSLIteration L114 + configInstru L688-695 | Blue/Red Frequency 扫描时使用 ramp=True 渐进调频，不是立即跳频 |
| "at will better" Python 代码执行 | ComboParameter L657-730 | `exec(code, namespace)` 执行用户输入代码，有安全风险 |
| step_n° 为 "all" 时 | oneSLIteration L84-85 | `range(nbSteps)`，自动填充所有 step |
| step_n° 支持逗号分隔 | oneSLIteration L87 | `list_step_index = list_params_SL[x][1].split(",")` |
| SL 嵌套顺序可切换 | WindowAddLoops11 L244-259 | Switch 功能可以改变嵌套顺序 |
| Dummy Lock dirname | main/ControlExp_v20.py L23 | `dirnameforDummyLock` 定义在 main 层，实验运行时从文件读取 |
| SLPanel 动态重建 | main/ControlExp_v20.py L1537-1545 | 每次 setSLParameters 后，如果已有 SLPanel，先 removeWidget 再重建 |
| `SLUsed` 标志 | main/ControlExp_v20.py L1533 | 标记是否使用了 SL，scheduler.run() 根据此标志决定走哪个分支 |
| `eraseSLPanel` 清除 SLPanel | main/ControlExp_v20.py L1547-1557 | removeWidget + hide + 重置 SLPanelCreatedFlag |

---

### B3. 与新版映射

| 功能点 | 旧版位置 | 新版（A/B 稿）对应 | 遗漏风险 |
|--------|---------|-------------------|---------|
| SuperLoop 嵌套扫描 | scheduler._run_superloop | experiment/scheduler.py（已重构） | ⚠️ scheduler 的嵌套进位逻辑已抽取，需确认与旧版行为一致 |
| oneSLIteration 参数更新 | ThreadRunExperiment16 L29-355 | experiment/scheduler.py 调用链（待确认） | ⚠️ oneSLIteration 中硬编码 if-elif 逐参数分发，新版是否保留相同分支？ |
| 45 种扫描参数类型 | ComboParameter L468-515 | 新版 Loops 面板 | ⚠️ "Selected rois" SL 类型（Python 代码 ROI 编辑，L595-613）是否保留？ |
| At will better（Python 代码执行） | ComboParameter L657-730 | 新版是否有等效能力 | ⚠️ exec() 能力可能因安全原因被移除 |
| Despacito ramp=True | configInstru L688-695 + oneSLIteration L114 | 新版 EOM 扫描 | ⚠️ ramp=True 行为需在 oneSLIteration 新版中显式保留 |
| SL 进度条（SLPanel） | CountIterations.IterationsSL | 新版复用 CountIterations_Cheng | ✅ t4 gui_design_principles M4 已有 |
| Dummy Lock 信息栏 | WindowAddLoops11 L196-209 | ❌ **新版完全未提！** | 🔴 高危遗漏：dummy_lock.txt 读取机制在新版消失 |
| Switch Loop | WindowAddLoops11 L244-259 | 新版 Loops | ⚠️ Switch 功能是否保留？ |
| Linear/Log/At will/At will better | ComboParameter L616-776 | 新版 SL 配置 | ⚠️ 4种 scale 全部保留？at will better 最复杂 |
| paramSL 9字段结构 | WindowAddLoops11 L214 | 新版数据结构 | ⚠️ 新版需要兼容或提供迁移路径 |

---

## 附录：关键代码位置索引

### Instruments 页

| 功能 | 文件:行号 |
|------|----------|
| paramInstru 数据结构 | WindowAddInstruments8 L60 |
| addOneInstrument | WindowAddInstruments8 L68-82 |
| ComboInstru 59类型下拉 | WindowAddInstruments8 L166-225 |
| on_activated_comboInstru | WindowAddInstruments8 L239-293 |
| whichFreq / whichAmp | WindowAddInstruments8 L295-329 |
| removeInstrument | WindowAddInstruments8 L88-108 |
| setInstruParam → 信号 | WindowAddInstruments8 L54-111 |
| createParamInstru | main/ControlExp_v20.py L1510-1517 |
| configInstru | ThreadRunExperiment16 L676-920 |
| oneSLIteration 仪器参数更新 | ThreadRunExperiment16 L114-198 |
| initTab_Instruments | main/ControlExp_v20.py L1310-1319 |
| Vx/Vy/Vz 双重身份 | ThreadRunExperiment16 L720-734 + _migrate.py L67-77 |

### Loops 页

| 功能 | 文件:行号 |
|------|----------|
| paramSL 9字段 | WindowAddLoops11 L214 |
| ComboParameter 45类型 | WindowAddLoops11 L468-515 |
| addOneLoop | WindowAddLoops11 L212-234 |
| setSLParameters | WindowAddLoops11 L297-299 |
| create_list_params_SL | WindowAddLoops11 L370-403 |
| SwitchLoops | WindowAddLoops11 L244-259 |
| removeLoop | WindowAddLoops11 L268-295 |
| eraseSL | WindowAddLoops11 L405-406 |
| Dummy Lock init | WindowAddLoops11 L196-209 |
| initDummyInfoPanel | WindowAddLoops11 L163-196 |
| "at will better" Python exec | WindowAddLoops11 L657-730 |
| createSLPanel | main/ControlExp_v20.py L1519-1545 |
| eraseSLPanel | main/ControlExp_v20.py L1547-1557 |
| initTab_Loops | main/ControlExp_v20.py L1337-1350 |
| scheduler._run_superloop | scheduler.py L166-267 |
| oneSLIteration | ThreadRunExperiment16 L29-355 |

---

*本研读文档为只读研读，未修改任何源代码。所有引用标注文件:行号。*
