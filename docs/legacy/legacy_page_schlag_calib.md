# 旧版 Schlag/Calibrations 页功能逻辑研读 + 荒废页确认（t22）

> 任务：t22（u4）——捋清旧版 Schlag Box 页与 Calibrations 页的功能逻辑 + 确认"荒废的第 8 页"
> 研读人：chenlab-flash2-v2（设备参数分析师）
> 研读对象：`gui/windows/WindowSchlag_Cheng.py`、`gui/windows/WindowCalibrations_v2_Cheng.py`、`devices/analog/Digital_pulese_v3_Cheng.py`、`devices/analog/Analog_pulese_Cheng.py`、`main/ControlExp_v20.py`、`experiment/executor.py`
> 状态：只读研读，未改任何代码

---

## 0. 结论速览（TL;DR）

1. **Schlag Box 页是功能完整的真页**：PulseStreamer 8/2 的 digital（8 通道）+ analog（2 通道）序列编辑器，ns 级脉冲序列构建 → `pulser.stream()` 上传 → `startNow()` 启动，触发模式 `HARDWARE_RISING + AUTO rearm`（由 Detektor 硬件触发同步）。`is_ready` 标志参与 `are_alldevices_ready()` 门禁。
2. **Calibrations 页是"功能半残 + 交互死链"的页**：UI 逻辑完整（标定文件夹管理、savetab/loadtab、calibrationStart/loadCalibration/stopCalibration 状态机），但**触发链路在旧版主窗口就是断的**——`CalibrationThread` 创建被注释（ControlExp_v20 L836-837），`initTab_Calibrations` 依赖 `self.Calibration_Thread` 会被 `_NULL` 占位吞掉（L971/L1330-1335）。真机走 `ThreadRunExperiment` 的 `calibration_start_signal_running`（L1334-1335 连接），但**旧版主窗口里这行连接被 `if not _SIM_MODE` 守卫**——真机模式才连。**结论：Calibrations 页不是"完全荒废"，而是"低频使用 + 强依赖外部 Detektor 驱动"的页，用户感知为"基本没用/形同虚设"。**
3. **荒废页确认：第 8 页 = Calibrations**（旧版 8 tab 中排第 8 位）。证据：①唯一一个"交互入口完全依赖外部文件信号（TalkToCondeTrol.dat）"的页，无任何本地按钮能主动触发核心流程；②其支撑线程 `CalibrationThread` 在旧版被注释（L836-837）；③sim 模式下整个校准交互是 `_NULL` 占位；④executor L185-202 虽消费校准请求，但**只终止线程、不驱动校准 UI**（见 §4.3 关键发现）。
4. **Schlag 页与新版 A 稿"时序页"映射直接**：digital_control/analog_control 面板 = A 稿时序页 PulseStreamer 面板 + TTL 实时图的数据源；`HARDWARE_RISING` 同步语义是新版时序页必须保留的 P3 红线。
5. **易遗漏点**：Schlag 的 `Lock from Dummy` 外部锁频线程（Digital_pulese L76-100/L659-684）、`are_alldevices_ready` 的 12 项门禁（ControlExp L1437-1456）、Calibrations 的 `TalkToCondeTrol.dat` 双向协议（value 1/2/3/4）。

---

## 1. Schlag Box 页功能逻辑

### 1.1 窗口结构（WindowSchlag_Cheng.py）

| 组成 | 类/对象 | 职责 | 位置 |
|---|---|---|---|
| 窗口 | `Schlag_window(BaseWindow)` | 主窗口，DockArea 三面板布局 | L31-39 |
| PulseStreamer 连接 | `self.pulser = PulseStreamer(ip)` | 连接 8/2 脉冲序列器，失败不崩（记日志 + `pulser=None`） | L49-58 |
| 触发模式 | `setTrigger(start=HARDWARE_RISING, rearm=AUTO)` | **由 Detektor 硬件上升沿同步启动**，AUTO 重触发 | L61-71 |
| 序列容器 | `self.seq = Sequence()` | 共享给 digital/analog 面板写入 | L77 |
| Analog 0/1 面板 | `Analog_pulese_Cheng.One_analog_channel(self, 0/1)` | 2 路模拟输出通道编辑 | L79-80 |
| Digital 面板 | `Digital_pulese.Digital_channel(self)` | 8 路数字输出通道编辑 | L81 |
| 布局 | DockArea：Analog_0 | Analog_1 | Digital | L107-117 |

**关键**：PulseStreamer 连接失败**不崩溃**（L53-57 try/except），`is_connected` 公开给外部查询（L58）——这是"设备坏了不让躯干崩"的既有实践。

### 1.2 Digital 面板（Digital_pulese_v3_Cheng.py）

**8 通道 ns 序列编辑**：
- `table_pulses = np.zeros((8, t_max))`，`sampling_rate = 1000`（1 GHz 名义，L39/L109）
- 每通道：名称、Offset(ns)、Invert 开关、Nb_Pulses（<5，L699-706）、每边沿 reference 下拉（`T0` 或 `A0`-`H3` 引用其他通道边沿）+ delay(ns)（L201-239）
- **链式引用解析**：`compute_table_from_gui()`（L515-570）递归解析边沿引用（`while ref != 'T0'` 沿引用链累加 delay，L529-539），支持通道间时序依赖

**序列构建与上传**（`send_waveform()` L440-505）：
```python
for index_channel in range(8):
    channel_seq.append((time_edge - time_edge_before, steady))   # (duration_ns, level)
    self.parentGui.seq.setDigital(index_channel, channel_seq)     # 写 Sequence
final = (0, final_state, 1, 1)
final_1 = (final_state, 0.0, 0.0)   # 最后两位 = Analog0/1 最终状态
self.parentGui.pulser.stream(self.parentGui.seq.getData(), n_runs, final_1)  # 上传
self.parentGui.pulser.startNow()                                     # 立即启动
```

**is_ready 机制**：`write_values()`（L507-513）在 write 后置 `self.is_ready = True`——与 `are_alldevices_ready()` 门禁联动。

**外部锁频（隐藏功能，易遗漏）**：
- `LockThread`（L76-100）：轮询 `params/Dummy/dummy.txt`，值变化 → `new_value_signal` → `new_value_loop()` 更新所选参数并 `write_values()` 重发（L673-684），同时 `is_ready=False`（L98）
- `Lock from Dummy` 按钮启动（L174/L659-663）——实验运行时外部程序改 dummy 值 → 序列实时更新

### 1.3 Analog 面板（Analog_pulese_Cheng.py）

**2 路模拟输出**（`One_analog_channel`，L111）：
- `send_waveform(table_AWG)`（L730-756）：每 tick 采样 `(1000/sampling_rate, value)` → `seq.setAnalog(channel, channel_seq)` → `pulser.stream(...)` → `startNow()`
- `change_waveform(args)`（L760-766）：`create_waveform` → `plot_waveform` → `send_waveform` → 双图预览（DockArea + 主图）
- 稳态模式：`n_runs = -1`（无限循环，L688）；脉冲模式 `n_runs = 1`（L680）

### 1.4 与实验运行的关系

- **HARDWARE_RISING 同步**：Schlag 序列由 Detektor 硬件触发启动（L63-67），与 NI DAQ 的 `is_ready` 标志协同——实验开始时 DAQ 发触发，Schlag 同步跑。
- **are_alldevices_ready 门禁**（ControlExp_v20 L1437-1456）：12 项 ready 检查含 `is_schlagDO_ready + is_schlagAO1_ready + is_schlagAO2_ready`（L1441-1443）——Schlag 三个面板的 `is_ready` 是实验可启动的必要条件。
- **序列保存**：`saveSequence_with_folder` 时写 `dirnameforSchlag + "\\schlagBox.txt"`（ControlExp L1602/L1680）——experiment 目录归档 Schlag 配置。

---

## 2. Calibrations 页功能逻辑

### 2.1 窗口结构（WindowCalibrations_v2_Cheng.py）

| 组成 | 类 | 职责 | 位置 |
|---|---|---|---|
| 窗口 | `CalibrationWindow(BaseWindow)` | 标定文件夹管理 + 校准执行状态机 | L30-374 |
| 标定行 | `CalibrationLine(QWidget)` | 单条标定：名称 checkbox + Remove + Load parameters | L380-426 |

**UI 功能点**：
1. **添加标定**：`addcalibration_combobox` 列出 `DIR_CALIBRATIONS` 下文件夹 → `Add calibration` 按钮添加（L65-80/L95-109）
2. **保存标定**：`Save as a calibration` → `parent.saveSequence_with_folder(dirname)`（L111-114）——把当前实验序列存为标定文件夹
3. **移除标定**：`Remove calibration`（L116-119/L420-421）
4. **加载标定参数**：`Load parameters` → `parent.loadall_sequence(with_file=True, dirname_param=dirname, load_calibrations=False)`（L423-425）
5. **标定列表存档**：`savetab_calibration(file)` / `loadtab_calibration(file)`（L318-369）——tab 文件名 + 激活布尔写入 tab 分隔文件（experiment 目录 `calibrations_list.txt`，ControlExp L1638-1639）

### 2.2 校准执行状态机（calibrationStart → loadCalibration → calibrationEnd）

```
calibrationStart(exp_current_step)          # L137-152
  ├─ 数 activated_calib 数量 → numberCalibrationsToDo
  ├─ 保存当前参数 → DIR_INFO_EXCHANGE/current_params_calibration
  └─ loadCalibration(exp_current_step)      # 递归

loadCalibration(exp_current_step)           # L159-231
  ├─ 全部完成 → 恢复主序列（loadall_sequence）→ calibrationEnd
  ├─ 本行未激活 → current_calib_index++ → 递归
  └─ 本行激活 →
      ├─ 加载主序列（paramsChanged 时）
      ├─ calibration_sequences() → loadcalib_button_clicked（L242-247）
      ├─ parent.restartExperiment()        # Stop-Write-Start
      ├─ writeToDetektorSignal.emit("1\t<name>\t<counter>\t<total>")  # L219 通知 Detektor 开始
      └─ current_calib_index++ → 等待 Detektor 下次请求

calibrationEnd(exp_current_step)            # L250-315
  ├─ 读 current_params_calibration/paramSL.txt → 恢复 SL 起点（at will/linear/log scale）
  ├─ parent.restartExperiment()            # 恢复主实验
  ├─ calibrationLabel → "No calibration running now"
  └─ writeToDetektorSignal.emit("2")       # L310 通知 Detektor 校准结束

stopCalibration(exp_current_step)           # L234-239
  └─ current_calib_index = 10000 → loadCalibration → 直接跳结束恢复主序列
```

**双向协议（TalkToCondeTrol.dat）**：Detektor（CondeTrol）写文件请求，GUI 侧响应：
- value=4（Detektor 请求开始加载校准序列）→ `calibrationStart`
- value=2（Detektor 完成一个校准，请求下一个）→ `loadCalibration`
- value=3（Detektor 请求停止当前校准并恢复主序列）→ `stopCalibration`
- GUI 侧回写：`writeToDetektorSignal.emit("1...")`（开始）/`emit("2")`（结束）

### 2.3 交互入口（旧版主窗口）

- **两条触发链**：
  1. `CalibrationThread`（ControlExp L390-438）轮询 `DIR_INFO_EXCHANGE/TalkToCondeTrol.dat`（0.5s 间隔）→ 三个 signal → `initTab_Calibrations` 连接（L1330-1332）→ 但 **L836-837 `Calibration_Thread` 创建/启动被注释** → 这条链在旧版是死的。
  2. `runningThread.calibration_start_signal_running`（ThreadRunExperiment L541/L608）→ `initTab_Calibrations` L1334-1335 连接（`if not _SIM_MODE`）→ 真机模式下 ThreadRunExperiment 内部读校准请求并 emit。

---

## 3. 荒废页确认（核心结论）

### 3.1 逐页检查（旧版 8 tab 装配 ControlExp_v20 L1261-1268）

| tab 序 | 名称 | initTab 调用（L1271-1278） | 窗口 import（L74-104） | 功能判定 |
|---|---|---|---|---|
| 0 | DAO Control | ✅ `initTab_DAOcontrol()`（L1271） | ✅ `DAOControl_1`（L74） | ✅ 有效（DO/AO 表编辑 + 时序） |
| 1 | Delay Generator | ✅ `initTab_DelayGenerator()`（L1272） | ✅ `WindowDelayGenerator_v2_Cheng`（L75） | ✅ 有效（8ch×6 字段 + matplotlib） |
| 2 | Instruments | ⚠️ sim 注释（L1273） | ⚠️ sim 注释（L80） | ✅ 真机有效（59 仪器类型动态增删） |
| 3 | Loops | ⚠️ sim 注释（L1274） | ⚠️ sim 注释（L78） | ✅ 真机有效（SL 参数表） |
| 4 | AWG | ⚠️ sim 注释（L1275） | ⚠️ sim 注释（L90-97） | ✅ 真机有效（8 独立子窗口） |
| 5 | VSG | ⚠️ sim 注释（L1276） | ⚠️ sim 注释（L99-103） | ✅ 真机有效（Sinolink tab） |
| 6 | Schlag Box | ⚠️ sim 注释（L1277） | ⚠️ sim 注释（L104） | ✅ 真机有效（PulseStreamer 编辑，§1 全功能） |
| **7** | **Calibrations** | ⚠️ sim 注释（L1278） | ⚠️ sim 注释（L81） | **⚠️ 半荒废（见 §3.2）** |

> 注：sim 模式下 Instruments/Loops/AWG/VSG/Schlag/Calibrations 全部注释是 sim 安全改造（t2）——真机（`_SIM_MODE=0`）会恢复 initTab。**荒废判定以"交互闭环是否完整"为准，不是看 sim 注释。**

### 3.2 Calibrations = 第 8 页（荒废/半荒废）的证据

1. **唯一"核心流程无本地主动入口"的页**：DAO 有 Write/Start 按钮、Schlag 有 Write 按钮、Instruments/Loops/AWG/VSG 有各自编辑按钮——Calibrations 的 `calibrationStart/loadCalibration/stopCalibration` **全部由外部 TalkToCondeTrol.dat 文件信号驱动**（L219/L310 回写），本地 UI 只能"选标定/保存标定"，不能主动跑校准。
2. **支撑线程被注释**：`CalibrationThread` 创建/启动在旧版主窗口 **L836-837 被注释**（`# self.Calibration_Thread = CalibrationThread(self)` / `# .start()`）→ 轮询文件的那条链（L390-438）从未运行。只剩 `runningThread` 内部 emit（真机 L1334-1335 连接）一条路。
3. **sim 下完全空转**：`self.calibrationsWindow = _NULL`（L971）→ 校准交互在 sim 模式是 Null Object，无任何可见行为。
4. **executor 消费但不驱动 UI（关键发现）**：`experiment/executor.py` L184-202 每步检查 `TalkToCondeTrol.dat`，读到 value==1 时：`emit_calibration(step)` + **`performMeasurement = False`（终止当前实验线程）**——即**校准请求的实际效果 = 中止实验**，并没有联动校准 UI 的"加载下一组标定"流程（那是 ThreadRunExperiment 的 `calibration_start_signal_running` 连接，sim 下不连）。
5. **文件协议 value 不一致**：CalibrationThread 轮询 value∈{2,3,4}（L419-435），executor 读 value==1（L190）——**两处协议值不同**，进一步说明校准链路在旧版已是"断的、各写各的"状态。
6. 用户感知佐证：`paramsChanged/calibrationLabel` 状态全程依赖 Detektor 驱动，"选中标定 → 实验里自动插入"在无人跑 Detektor 时就是死功能。

**结论：旧版第 8 页 Calibrations 是"半荒废页"**——UI 骨架完整（文件夹管理/存档），但核心校准执行链路（轮询线程被注释 + 协议值不一致 + 无本地主动入口）实际不可用，用户体感"这页没用"。**不是**完全空壳（savetab/loadtab/文件夹管理仍工作），而是"执行功能荒废、管理功能残存"。

---

## 4. 隐藏功能 / 易遗漏点

1. **Schlag 的 Lock from Dummy 外部锁频**（Digital_pulese L76-100/L659-684）：实验运行时外部程序（Dummy 文件）实时改 Schlag 参数并自动重发——新版如果砍掉会破坏"外部控制"能力。
2. **are_alldevices_ready 12 项门禁**（ControlExp L1437-1456）：Schlag 3 项（DO/AO1/AO2）+ 8 个 AWG + VSG——新版总览页的状态灯数据源应覆盖这些 ready 位。
3. **Calibrations 双向协议**（value 1/2/3/4 + 回写 1/2）：新版若保留校准功能，必须统一协议值（现 1 vs 2/3/4 冲突）并明确"谁轮询文件"。
4. **Schlag 序列引用链**（边沿引用其他通道边沿，Digital L529-539）：通道间时序依赖解析——新版序列编辑器若简化会丢能力。
5. **Analog 稳态模式 n_runs=-1**（Analog L688）：模拟通道可无限循环输出——波形预览组件需支持该模式。
6. **Calibrations 的 loadtab/savetab**：experiment 目录 `calibrations_list.txt` 归档标定选择（ControlExp L1638-1639）——旧版习惯（P3）之一。

---

## 5. 与新版（A/B 稿）映射与遗漏检查

| 旧版功能 | A 稿落点 | B 稿落点 | 遗漏风险 |
|---|---|---|---|
| Schlag digital 8 通道序列编辑 | 时序页"旧 DAO DO/AO 表 + PulseStreamer 面板"（A §1.3/§4.2） | DAO Control tab 增强（B §5.1） | ⚠️ A 稿把 Schlag 并入时序页，但 **PulseStreamer 的链式边沿引用编辑**（Digital L529-539）未被显式提及——新版序列编辑器必须保留 |
| Schlag analog 2 通道（含 n_runs=-1 稳态） | 时序页 PulseStreamer 面板 + IQ 预览 | DAO tab matplotlib 预览 | ⚠️ Analog 稳态模式易被简化成"仅脉冲模式" |
| HARDWARE_RISING 触发同步 | A 稿未显式提 | B 稿未提 | 🔴 **红线遗漏**：Schlag 由 Detektor 硬件触发启动（L63-67）——新版时序页若直接 startNow() 会破坏实验同步；必须保留外部触发选项 |
| Schlag is_ready → 门禁 | A 稿总览状态灯（§6.1）覆盖 | B 稿 Devices 卡片 | ⚠️ 12 项门禁的语义（含 Schlag 3 项）需在新版"实验可启动"判断中保留 |
| Lock from Dummy 外部锁频 | 未提及 | 未提及 | ⚠️ 可能遗漏（外部控制能力） |
| Calibrations 文件夹管理 + savetab/loadtab | A 稿 Calibrations tab"原样保留"（A §1.2） | B 稿 Calibration tab"文件夹管理 UI 不变 + 状态灯"（B §2.1） | ✅ 两稿都保留管理面 |
| Calibrations 执行状态机（TalkToCondeTrol 协议） | A/B 稿均未深入 | 同上 | 🔴 **两稿都没设计**：若用户仍用 Detektor 校准，新版必须统一协议值 + 明确触发链（谁轮询、谁驱动 UI）；若弃用，需显式告知用户 |
| Calibrations calibrationLabel 状态显示 | A 稿未提 | B 稿"校准状态 label"（B §2.1） | ⚠️ B 稿保留了 label，但驱动它的状态机未设计 |

**给 t8 融合稿的关键提醒**：
1. Schlag → 时序页合并时，**保留 HARDWARE_RISING 外部触发**（P3 红线，Detektor 同步依赖）。
2. 新版序列编辑器需支持**边沿链式引用**（通道间依赖），不能退化成每通道独立时间轴。
3. Calibrations 页**决策点**：要么完整复活（统一协议值 1/2/3/4 + CalibrationThread 恢复 + executor 联动 UI），要么显式降级为"文件夹管理器 + 存档"（管理面保留、执行面废弃并告知用户）——**不能维持现状的"半荒废"**（线程注释 + 协议不一致 + 只终止实验不驱动 UI）。
4. are_alldevices_ready 12 项门禁与新版总览状态灯合并时，Schlag 3 项不能丢。

---

## 参考文件索引

| 文件 | 关键行号 |
|---|---|
| `gui/windows/WindowSchlag_Cheng.py` | L46-58（PulseStreamer 连接失败不崩）、L61-71（HARDWARE_RISING/AUTO）、L77-81（seq + 三面板）、L107-117（DockArea 布局） |
| `devices/analog/Digital_pulese_v3_Cheng.py` | L39/L109（1GHz 采样率）、L76-100（LockThread）、L440-505（send_waveform 序列构建/上传/startNow）、L507-513（is_ready）、L515-570（compute_table 链式引用解析）、L659-684（外部锁频） |
| `devices/analog/Analog_pulese_Cheng.py` | L680-689（n_runs 1/-1）、L730-756（send_waveform）、L760-766（change_waveform 三连） |
| `gui/windows/WindowCalibrations_v2_Cheng.py` | L65-114（UI + 添加/保存）、L137-247（calibrationStart/loadCalibration）、L250-315（calibrationEnd/协议回写）、L318-369（savetab/loadtab） |
| `main/ControlExp_v20.py` | L74-104（import 区）、L390-438（CalibrationThread 轮询 value 2/3/4）、L836-837（**Calibration_Thread 创建注释**）、L971（sim 占位 _NULL）、L1261-1268（8 tab 装配）、L1271-1278（initTab 调用）、L1321-1335（initTab_Calibrations 连接）、L1334-1335（真机 runningThread 连接）、L1437-1456（are_alldevices_ready 12 项）、L1602/L1638-1639（schlagBox.txt/calibrations_list.txt 归档） |
| `experiment/executor.py` | L184-202（校准请求读取：value==1 → emit + performMeasurement=False） |
| `experiment/ThreadRunExperiment16_Le_withelectrode.py` | L541（calibration_start_signal_running 信号）、L608（emit_calibration 注入） |

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t22 旧版 Schlag/Calibrations 研读 + 荒废页确认） |
