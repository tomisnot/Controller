# 旧版 AWG 页与 VSG 页 · 功能逻辑研读报告

> **任务**：t21（u3）｜作者：aly-flash2  
> **目标**：把旧版 AWG/VSG 页的功能逻辑彻底捋明白，产出功能完整性基准——新版完成后逐条勾选防功能缺失。  
> **只读研读，不改代码。**  
> **版本日期**：2025-07-14

---

## AWG 页面功能逻辑

### 一、页面职责一句话

> **AWG 页 = 管理 8 个独立 AWG 子窗口（各控制一台 Siglent SDG 任意波形发生器），每个子窗口负责：稳态频率/幅度设置 + 任意波形加载→编辑→上传到设备 → 可选"从 Dummy 锁定"自动跟踪参数变化 → 参数保存/加载。**

---

### 二、功能点清单

#### A. 主 AWG 面板 (`WindowAWG_with_Siglent_Cheng.py`)

| 编号 | 功能点 | 是什么 | 用户操作 | 数据写到哪 | 实验运行消费 |
|------|--------|--------|---------|-----------|-------------|
| **A-F1** | Blue/Red AWG 双通道控制 | 一个 DockArea 包含两个 OneAWG 实例（Channel 1 = Blue 420nm, Channel 2 = Red 1013nm），共享同一台 Siglent SDG6022X（IP: 192.168.1.22） | 打开 AWG tab 即见；两个 OneAWG 独立布局 | 直接写入硬件（pyvisa TCPIP socket） | 实验运行中 configInstru() 通过 `paramInstru["Rydberg Blue fre/amp"]` / `"Rydberg Red fre/amp"` 触发 `configRydbergBluefre1()` / `configRydbergBlueamp1()` — **但这些函数当前被注释掉了** (§1736)，实际不参与运行时配置 |
| **A-F2** | 设备连接初始化 | initUI 时创建 visa.ResourceManager 连接两台 AWG（L29-L35） | 无（自动） | `self.awg_name_1 = 'TCPIP0::192.168.1.22::inst0::INSTR'` | — |

#### B. OneAWG 核心类（所有 AWG 子窗口的通用模板，约 900 行/文件）

| 编号 | 功能点 | 是什么 | 用户操作 | 数据写到哪 | 实验运行消费 |
|------|--------|--------|---------|-----------|-------------|
| **B-F1** | **稳态(Sine)模式设置** | 设置连续正弦波输出（频率 + 幅度 + offset + 相位） | 点击 "Steady State" 按钮 | VISA 命令链：`C1:OUTP ON` → `C1:BSWV OFST,0` → `C1:BSWV PHSE,0` → `C1:BSWV WVTP,SINE` → `C1:BSWV AMP,<val>` → `C1:BSWV FRQ,<val>e6` | 实验启动前需设为稳态，但 `updateAWG()` 后切到 Arb 模式，稳态仅作为初始值参考 |
| **B-F2** | **任意波形加载** | 从 `DIR_WAVEFORM/waveform_dir/` 目录加载 Python 波形定义模块（import_module），动态生成 GUI 控件绑定波形参数 | 点击 "Load Waveform:" → 选择 `.py` 文件 | 导入的模块必须包含：`parameter_list`, `parameter_initial`, `freq_sweep(t,args)`, `power_sweep(t,args)`, `power_sweep_eff(t,args)` | — |
| **B-F3** | **波形参数编辑** | 加载波形后自动生成 N 行 QLineEdit（对应 waveform 模块的每个参数），形成 w3 区域 | 直接修改文本框输入 | `self.args[param] = float(textBox.text())`（在 get_parameters() 中收集） | 实验运行中由 `parent.configInstru()` 间接更新 `paramInstru` 数组中的对应值，但不触发 `change_waveform()`（详见 §四隐藏功能分析） |
| **B-F4** | **波形计算并上传** | 将编辑后的参数 → `create_singlet_waveform(args)` → 生成归一化幅值+相位的离散采样 → 编码为 Little-endian unsigned 十六进制二进制流 → 发送至 Siglent | 点击 "Update values" 按钮 | 三步走：① 创建.bin 波形文件 `DIR_WAVEFORM//<name>.bin` ② 发送 WVDT/WAVEDATA SCPI 命令 → ③ 回读验证 `get_singlet_waveform()` | **最关键消费路径**：实验运行时 `configInstru()` 遍历 paramInstru，某些 AOM/RB 参数变化可能触发此重算 |
| **B-F5** | **波形保存（手动）** | 将当前所有参数保存到 `DIR_PARAMS/params_dir/` 目录 | 点击 "Save values" → 选择文件名 | 文件格式：\t 分隔的多行文本 — 第1行 steady_state_amp, 第2行 steady_state_freq, 第3行 waveform_name, 后续行 <param>\t<value> | 供下次实验或他人复用 |
| **B-F6** | **波形加载（手动）** | 从 params_dir/ 读取之前保存的参数 → 恢复 GUI 状态 | 点击 "Load values" → 选择 .dat 文件 | 解析 \t 分格局部写入控件；如果波形名不同则先 re-load wave | — |
| **B-F7** | **自动保存（实验流程调用）** | parentGUI.parent.dirnameforAWG 指定文件名 → 调用 save_params_auto_bis() | **无需用户操作**，由主窗口 save/loadParams 方法在第 L1606-1635 行批量调用 | 同 B-F5 格式，文件名为 `<prefix>.txt`（addressing/SingleAddressing/SP/PD/VSG 各有专属文件） | 实验结束/切换目录时触发 |
| **B-F8** | **Amplitude Feedback 自动更新** | Addressing AWG 独有：根据父窗口的 `coeff_feedback_amplitude_addressing_PhotoDiode` 系数自动调整振幅 | 由 `updateAmplitudeAWG_signal` 槽触发（来自实验线程 L1087-1089） | 仅改 amplitude 参数值 → `awg.write("C1:WVDT AMPL,%s,WAVEDATA,%s"%(amplitude,self.data))` 增量更新 | 实验中实时闭环：光探测器信号变化 → 反推系数 → 通知 AWG 调整 |
| **B-F9** | **Lock 模式（从 Dummy 文件自动跟踪）** | 后台线程持续轮询 `params/Dummy/dummy.txt` 文件，当检测到值变化时自动更新指定波形参数并重新上传波形 | 点击 "Lock from Dummy" 按钮启动；点击 "Stop" 停止 | dummy.txt 格式：一行 <value>\t 或其他键值对 | 用于 SuperLoop 扫描期间保持某参数实时可调（如 power sweep 中调节功率） |
| **B-F10** | **波形可视化预览** | matplotlib FigureCanvas 绘制多子图：归一化功率、频率、相位、AWG 原始码值 | 通常随 update 自动刷新显示 | `np.save()` 输出中间文件 `timeGenerator.npy` 等 | — |
| **B-F11** | **设备 ID 探测** | 初始化时执行 `*IDN?` 查询并显示设备型号字符串 | 自动（initUI 时） | 写入 `self.info_AWG` QLabel | — |
| **B-F12** | **就绪状态旗标** | `self.is_ready` 布尔变量，标识 AWG 是否完成上次 upload | 由 updateAWG()/updateAmplitudeAWG()/lock_thread 更新 | — | 主窗口 `checkIsReady()` (L1444-1456) 检查每台 AWG 的 is_ready |
| **B-F13** | **Change Waveform（组合操作）** | `change_waveform(args)` = create_singlet_waveform → plot_waveform → send_singlet_waveform → get_singlet_waveform(回读确认) | 内部被 updateAWG() 调用 | — | — |
| **B-F14** | **Reset AWG** | 向设备发送 *RST, *CLS, C1:OUTP ON 初始化默认状态 | —（代码中有但未暴露给 GUI 按钮） | VISA reset | 实验重启前可能调用 |

**OneAWG 共 14 个功能点 (B-F1 ~ B-F14)**。注意这些功能在所有 7 个 AWG 子窗口之间高度复用（同一套 OneAWG 代码通过不同构造函数参数差异化）。

---

#### C. 8 个独立 AWG 子窗口详细对照

| 子窗口 | 模块 | IP 地址 | 通道 | 用途 | 关键差异 |
|--------|------|--------|------|------|---------|
| **AWG_blue_red** | `WindowAWG_with_Siglent_Cheng.py` + `newAWG_control_Rydberg_Cheng.py` | 192.168.1.22 | 2ch | Rydberg 蓝激光(420nm)+红激光(1013nm) | 内置 2x OneAWG, sampling_rate=2400, waveform: gaussian_v2 / gaussian_plus_deexc_v10 |
| **AWG_addressing** | `AWG_AOM_Addressing_Cheng.py` + `newAWG_control_AOM_addressing_Cheng.py` | 192.168.1.24 | 1ch | 寻址 AOM 控制 | sampling_rate=1200, waveform: microwave_four_pulses_v2, 有 amplitude feedback |
| **AWG_singleAddressing** | `AWG_singleAddressing_Cheng.py` + `newAWG_control_singleAddressing_Cheng.py` | TBD | 1ch | 单点寻址 AWG | — |
| **AWG_singleAddressing_250MHz** | `AWG_singleAddressing_250MHz_Cheng.py` + `newAWG_control_singleAddressing_250MHz_Cheng.py` | TBD | 1ch | 250MHz 高速单点寻址 | sampling_rate 更高 |
| **AWG_SP_MW** | `AWG_SP_MW_Cheng.py` + `newAWG_control_MW_SP_v2_Cheng.py` | TBD | 1ch | Microwave SP 激发 | — |
| **AWG_SP_MW_DC** | `AWG_SP_MW_DC_Cheng.py` + `newAWG_control_MW_SP_DC_Cheng.py` | TBD | 1ch | MW SP DC 模式 | — |
| **AWG_PD_MW** | `AWG_PD_MW_Cheng.py` + `newAWG_control_MW_PD_Cheng.py` | TBD | 1ch | Microwave PD 激发 | — |
| **AWG_ionization** | `AWG_ionization` | TBD | 1ch | 电离 AWG | ❌ 已废弃（registry 中无登记，注释掉的代码） |

> **共计 7 个活跃子窗口 + 1 个废弃**。

---

#### D. 与主窗口的交互关系

```
main/ControlExp_v20.py
│
├─ initTab_AWG()          # L1365: 实例化 7 个子窗口
│   ├─ self.awgWindow             # WindowAWG_with_Siglent → 含 Blue/Red 双通道
│   ├─ self.awgWindow_addressing  # AWG_AOM_Addressing
│   ├─ self.awgWindow_singleAddressing
│   ├─ self.awgWindow_singleAddressing_250MHz
│   ├─ self.awgWindow_SP
│   ├─ self.awgWindow_SP_DC
│   └─ self.awgWindow_PD
│   (VSG 窗口也在同一处实例化: self.awgWindow_VSG)
│
├─ initTab_VSG()          # L1397: Sinolink SLVS44A 实例化
│   └─ self.awgWindow_VSG       # VSG_SinolinkSLVS44A_Tab_Le_v1.AWG_window
│
├─ checkIsReady()         # L1444: 汇总 all is_ready flags
│   └─ returns: ...is_BlueAWG_ready && is_RedAWG_ready && ...
│
├─ saveParams()           # L1596-1635: 批量 save_params_auto_bis
│   └─ 7 个文件: waveform_addressing.txt, waveform_singleAddressing.txt, ...
│
├─ loadParams()           # L1674-1713: 批量 load
│
├─ saveParams_auto()      # L1754-1793: 另一个 save 入口
│
├─ saveAllParams()        # L1806+: 保存 addressing 参数
│
├─ updateAmplitudeAddressingAWG()     # L1094: 槽函数 → awgWindow_addressing.AWG_window_1.updateAmplitudeAWG()
├─ updateAmplitudesingleAddressingAWG(# L1097
│
├─ messageReceived()      # L1487: 解析 "feedbackAmplitudeAddressingAWG" → 调用 update
│
├─ collectDeviceStatus()  # L1836+: 遍历所有 AWG 收集 perform_lock 状态
│   └─ 格式: [["Blue AWG", lock_active], ["Red AWG", ...], ["Addressing AWG", ...]]
│
└─ restoreDeviceStatus()  # L1918-2014: stop_all_lock → load → launch_lock_thread
```

---

### 三、隐藏功能 / 易遗漏点

#### H1. ⚠️ **子窗口独立并发操作习惯**

**问题**：8 个子窗口全部是**独立浮动窗口**（QMainWindow），不是嵌入 Tab 的 widget（除了 VSG 尝试嵌入 tab）。这意味着：
- 用户可以同时打开 8 个独立窗口，各自编辑各自的波形
- 没有统一的 "AWG 总览页" 来查看所有 AWG 的当前状态
- 窗口位置和大小不被持久化（无 saveGeometry/restoreGeometry）

**风险**：新版如果把它们合并到一个页面的 panel 流中，会破坏用户"同时看 8 个窗口调参"的工作习惯。

#### H2. ⚠️ **参数保存/加载机制复杂**

- **手动保存**：各子窗口独立 `save_params()` → 用户选文件名到 params_dir/
- **实验自动保存**：主窗口 `saveParams()` 批量写 `waveform_<name>.txt`（用 parentGui.parent.dirnameforAWG 做路径）
- **加载**：同样批量 load，且如果 load 到的波形模块名与当前不同会 **re-import 整个模块并重建 GUI**

**风险**：新版的参数同步机制必须兼容这种"实验结束时自动批量保存"的模式。

#### H3. ⚠️ **configInstru 中 AWG 参数的消费方式**

关键发现：**configInstru() 并不直接调用任何 AWG 子窗口的 updateAWG()！**

```python
# ThreadRunExperiment16_Le_withelectrode.py L676-875
def configInstru(self):
    for j in range(self.nbInstru):
        instru_name = self.parent.paramInstru[j][0]
        
        if instru_name == "Rydberg Blue fre":
            self.configRydbergBluefre1(j)  # ← 但此函数已被注释掉！
        
        elif instru_name == "Addressing amp":
            self.configAddressingamp(j)    # ← 直连 TCP 写幅度命令
```

**这意味着**：实验运行时 configInstru 更新的是"稳态频率/幅度"参数（直接写 socket），而不是触发完整的波形重算。也就是说：
- `paramInstru["Addressing amp"]` → 直接 TCP 写 `C1:BSWV AMP,<val>` → **不走子窗口界面**
- `paramInstru["RB1 fre"]` → bridge → Siglent SDG 设频
- 只有**实验前准备阶段**才通过子窗口界面上传完整波形

#### H4. ⚠️ **perform_lock + LockThread 后台同步**

所有 OneAWG 都包含一个 `LockThread(QThread)` 实现后台文件监控：
1. 每 0.1 秒读一次 `params/Dummy/dummy.txt`
2. 值变 → emit `new_value_signal(value)` → 更新对应波形参数文本框 → 调用 `updateAWG()` 重算并上传
3. 同时设置 `self.is_ready = False`，在 `done()` 时重置为 True

这是实验中实现 **SuperLoop 参数扫描** 的核心机制：用户在 SuperLoop 中改变某个参数 → 写入 dummy.txt → LockThread 检测 → 自动更新波形。

#### H5. ⚠️ **is_ready 同步旗标**

所有 OneAWG 都有 `self.is_ready = True/False`，在主窗口 `checkIsReady()` 中累加检查：
```python
return (is_schlagDO_ready and is_schlagAO1_ready and is_schlagAO2_ready 
        and is_blueAWG_ready and is_redAWG_ready 
        and is_SPAWG_ready and is_PDAWG_ready and is_addressingAWG_ready 
        and is_VSGAWG_ready and is_singleaddressingAWG_ready 
        and is_SPAWG_DC_ready and is_singleaddressingAWG_250MHz_ready)
```

这意味着**任何一个 AWG 未完成 update 就会阻塞全局 isReady 状态**。

#### H6. ⚠️ **波形文件命名约定**

- 波形定义：Python 模块位于 `waveforms/waveform_dir/`，文件名 `.py`，模块名 = 波形名
- 编译后的二进制波形：`waveforms/waveform_dir/<waveform_name>.bin`（Little-endian unsigned hex）
- 参数存档：`params/params_dir/<waveform_name>.txt`（\t 分隔）
- 实验自动存档：实验目录下的 `waveform*.txt`

---

### 四、VSG 页面功能逻辑

#### 一、VSG 页面职责一句话

> **VSG 页 = 管理 Sinolink SLVS44A 矢量信号发生器（也支持 R&S SMM100A / KSWVSG02 备选），负责 IQ/BB 序列波形编辑、上传到设备、触发播放，以及 Steady State 正弦模式。**

---

#### 二、功能点清单

| 编号 | 功能点 | 是什么 | 用户操作 | 数据写到哪 | 实验运行消费 |
|------|--------|--------|---------|-----------|-------------|
| **V-F1** | VSG 设备连接 | 使用 VSG_SinolinkSLVS44A_control_MW_v6_Le.OneAWG 连接 TCP/IP device（IP: 192.168.1.27, HISLIP protocol） | 自动 | pyvisa TCPIP 连接 | 实验前预连 |
| **V-F2** | Steady State 模式 | 同 AWG 的稳态 Sine 模式（频率+幅度+offset+相位） | "Steady State" 按钮 | VISA `SOURce:N:BB:ARBitrary:STATe 0` → 基本波形模式 | — |
| **V-F3** | IQ/BB 任意波形加载 | 同 AWG B-F2：从 waveform_dir/ 导入模块 | "Load Waveform:" 按钮 | Python module import | — |
| **V-F4** | IQ 波形生成 | VSG 特有：利用 IQ 调制能力（I/Q 双路合成），不同于 AWG 的单路幅度调制 | change_waveform() 内部调用 | 通过 VSG 特有的 `SOURce{N}:BB:POFFset` / `SOURce{N}:IQ:STATe` 系列 SCPI | — |
| **V-F5** | 波形上传到 VSG | 通过 TCP socket 传输 `.wv` 格式二进制波形文件，并通过 SCPI 激活 | "Update values" 按钮 | `send_VSG_waveform()` → 两步：① FTP/socket 上传 .wv 文件 ② SCPI `SOURce{N}:BB:ARBitrary:STATe 1` 激活 | 实验前配置 |
| **V-F6** | 波形参数保存/加载 | 同 AWG B-F5/B-F6，\t 分隔文件 | Save/Load buttons | params_dir/ 或实验目录 | 实验自动 save/load |
| **V-F7** | IQ 波形可视化 | matplotlib 绘制的 I/Q 散点图 + 幅度包络 | 自动随 update 刷新 | — | — |
| **V-F8** | 设备 ID 探测 | `*IDN?` 查询 | 自动 | info_AWG label | — |
| **V-F9** | Lock 模式 | 同 AWG B-F9，从 dummy.txt 追踪 | Lock from Dummy button | — | SuperLoop 扫描 |
| **V-F10** | Perfrom_lock 状态上报 | 同 AWG，参与主窗口 isReady 判断 | — | `collectDeviceStatus()` 收集 | — |
| **V-F11** | 波形文件路径预设 | DIR_WAVEFORM = os.path.join(USUAL_DIR, 'waveforms', 'waveform_dir') | 硬编码 | — | — |
| **V-F12** | Tab 内嵌布局（新重构） | VSG_SinolinkSLVS44A_Tab_Le_v1.py 已重构为左右分割器：左 = VSG_panel, 右 = matplotlib_plot | 自动 | QMainWindow → QWidget + QSplitter | — |

---

### 五、隐藏功能 / 易遗漏点（VSG 特有）

#### VH1. **Sinolink SLVS44A 双连接模型**

在 `VSG_SinolinkSLVS44A_control_MW_v6_Le.py` 中使用了**双路径通信**：
1. **VISA-GPIB/TCP**：`rm.open_resource("TCPIP::192.168.1.27::HISLIP0::INSTR")` — 发 SCPI 命令
2. **Raw TCP socket**：独立 socket 连接用于上传 `.wv` 二进制波形文件

这与 AWG 的纯 VISA 路径不同，新版 bridge 适配器必须支持双通道。

#### VH2. **.wv 波形文件格式**

VSG 使用 SMU-WV 专有二进制格式（不同于 AWG 的 raw hex），包括：
- 文件头：`TYPE: SMU-WV,0` / `CLOCK:...` / `SAMPLES:...`
- I/Q 原始字节交错排列
- 需在上传前通过 `create_VSG_waveform(args, file_name)` 转换

#### VH3. **三种 VSG 型号的兼容性层**

legacy 目录下存在三个 VSG 实现：
- `VSG_SinolinkSLVS44A_control_MW_v6_Le.py` — **当前活跃**
- `VSG_KSWVSG02_control_MW_v2_guo_kj.py` — legacy（KuangShin 品牌）
- `VSG_SMM100A_control_MW_v2_Cheng.py` — legacy（Rohde&Schwarz 品牌）

新版需要决定是否保留这三种型号的向后兼容。

---

## 六、与新版 GUI（A/B 稿）映射 & 潜在功能缺失

### A 稿 vs B 稿覆盖度对比

| 功能类别 | A 稿覆盖 | B 稿覆盖 | 缺失风险 |
|---------|---------|---------|---------|
| **AWG 子窗口独立操作** | ✅ D8 明确保留"独立窗口按钮" | ✅ 保持独立窗口（§2.2） | ⚠️ 两稿都有退出路径但不明确默认行为 |
| **Steady State 正弦设置** | ✅ 仪器页行内编辑 | ⚠️ Layer 2 行内编辑 | B 稿未说明如何区分 Steady State vs Arb 模式 |
| **任意波形加载→编辑→上传** | ⚠️ 简化为表单编辑 | ⚠️ Layer 1 matplotlib 预览 | **严重**：两稿都没有提及 dynamic waveform module import + parameter list 的动态生成（B-F3） |
| **波形参数自动采集(get_parameters)** | ❌ 完全缺失 | ❌ 完全缺失 | **高危**：A 稿用 spec-driven 静态表单替代，丢失了 waveform 模块自定义参数的灵活性 |
| **save/load_params 批量集成** | ✅ §3.5 session 归档 | ⚠️ §3.2 Step 3 registry 接入 | A 稿有 collect/load 往返概念，B 稿不够明确 |
| **Amplitude Feedback** | ⚠️ 只在 §0 D3 提到"黄绿" | ❌ 完全缺失 | **高危**：这是 Addressing AWG 独有的实时闭环功能，两稿均未特别标注 |
| **Lock from Dummy 模式** | ❌ 完全缺失 | ❌ 完全缺失 | **高危**：SuperLoop 参数扫描的核心依赖！不保留则无法实现超循环扫描 |
| **is_ready 旗标体系** | ✅ §1.2 hasReady 检查 | ⚠️ 隐式包含 | B 稿未提及 |
| **collectDeviceStatus / restoreDeviceStatus** | ❌ 未提及 | ❌ 未提及 | **中危**：设备状态快照/恢复是实验安全关键 |
| **VSG IQ 双通道上传** | ✅ §5.2 IQDisplay | ⚠️ 降级为 matplotlib | A 稿好，B 稿性能差 |
| **VSG 双路径通信** | ❌ 未提及 | ❌ 未提及 | **中危**：bridge 适配器需要知道 TCP + VISA 双通道 |

---

### 七、关键结论与建议

#### 🔴 高危缺失（必须在 spec 设计中补充）

1. **Dynamic Waveform Parameter Import (B-F3)**
   - 旧版通过 `import_module(waveform_name)` 动态加载 Python 模块获取参数列表
   - 新版如果用 spec-driven 静态表单，将无法支持用户自定义波形模块
   - **建议**：保留 waveform_dir/ 的文件浏览 + 动态生成参数控件的能力，spec 驱动仅作为稳态参数（frequency/amplitude）的快速编辑层

2. **Lock from Dummy + SuperLoop 联动 (B-F9)**
   - 这是 SuperLoop 参数扫描的物理基础：dummy.txt ← SuperLoop ← LockThread ← 波形重算
   - 两稿均未提及此链路
   - **建议**：明确标记为"不可删除的后台服务"，至少在 sim 模式下保留其 stub

3. **Amplitude Feedback 闭环 (B-F8)**
   - Addressing AWG 的 `updateAmplitudeAWG()` 由实验线程直接触发（L1087-1089）
   - 这是 PixelPerfect ius 光电探测器反馈闭环的关键
   - **建议**：单独列为"高级功能"而非普通参数编辑

#### 🟡 中危缺失

4. **collectDeviceStatus / restoreDeviceStatus**（L1836-2014）
   - 实验前后设备状态快照
   - 建议在新版加入"实验配置 profile"功能

5. **VSG 双路径通信**
   - 需要 bridge adapter 明确支持 VISA+TCP 两种通道
   - 建议在 instrument_registry.json 的 spec 中加入 `comm_modes: ["visa", "tcp_upload"]`

6. **三型号 VSG 兼容性**
   - 建议至少保留 Sinolink 为主，另两种标记为 deprecated

#### 🟢 A 稿优势部分

- A 稿 D8（独立窗口按钮）✓ P3-5 退出路径设计较好
- A 稿 §7 三原则对照表逐项列出了 AWG/VSG 的处理
- A 稿实施四阶段的 P1→P4 节奏合理

#### 🟢 B 稿优势部分

- B 稿的 Layer 分级策略降低了一次性风险
- B 稿 §1.3 不可动清单更细致地列出了具体行号

---

## 附录 A：AWG/VSG 关键文件索引

| 文件 | 角色 | 行数 |
|------|------|------|
| `devices/awg/WindowAWG_with_Siglent_Cheng.py` | Blue/Red AWG 双通道容器 | 59 |
| `devices/awg/AWG_AOM_Addressing_Cheng.py` | AOM 寻址 AWG 容器 | 114 |
| `devices/awg/AWG_singleAddressing_Cheng.py` | 单点寻址 AWG 容器 | ~100 |
| `devices/awg/AWG_singleAddressing_250MHz_Cheng.py` | 250MHz 高速寻址 AWG 容器 | ~100 |
| `devices/awg/AWG_SP_MW_Cheng.py` | MW SP 激发 AWG 容器 | ~100 |
| `devices/awg/AWG_SP_MW_DC_Cheng.py` | MW SP DC AWG 容器 | ~100 |
| `devices/awg/AWG_PD_MW_Cheng.py` | MW PD 激发 AWG 容器 | ~100 |
| `devices/awg/newAWG_control_Rydberg_Cheng.py` | **OneAWG 基类 (Blue/Red 专用)** | 1006 |
| `devices/awg/newAWG_control_AOM_addressing_Cheng.py` | **OneAWG 子类 (Addressing 专用)** | 928 |
| `devices/awg/newAWG_control_singleAddressing_Cheng.py` | OneAWG 子类 (SingleAddr) | ~700 |
| `devices/awg/newAWG_control_MW_SP_v2_Cheng.py` | OneAWG 子类 (MW SP) | ~700 |
| `devices/awg/newAWG_control_MW_SP_DC_Cheng.py` | OneAWG 子类 (MW SP DC) | ~700 |
| `devices/awg/newAWG_control_MW_PD_Cheng.py` | OneAWG 子类 (MW PD) | ~700 |
| `devices/vsg/VSG_SinolinkSLVS44A_Tab_Le_v1.py` | VSG Tab 容器 (当前活跃) | 242 |
| `devices/vsg/VSG_SinolinkSLVS44A_control_MW_v6_Le.py` | VSG OneAWG 实现 | ~1200 |
| `devices/vsg/legacy/VSG_KSWVSG02_Tab_guo_kj.py` | K&S VSG legacy | — |
| `devices/vsg/legacy/VSG_SMM100A_Tab_Cheng.py` | R&S VSG legacy | — |
| `gui/registry.py` | 窗口注册表（含 7 AWG + 3 VSG） | 151 |
| `main/ControlExp_v20.py` 相关 | AWG 装配/initTab/save/load | L1365-1413, L1596-2014 |
| `experiment/ThreadRunExperiment16_Le_witheelectrode.py` | configInstru 消费点 | L676-875, L1003-1707 |

---

*本文档为只读研读输出，未修改任何源代码。所有行号引用基于 git rev 约 985397d 的代码快照。*
