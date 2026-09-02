# UI 还原对照清单：老 AWG/VSG 窗口全集 vs 新独立页（t91 U-RESTORE）

> 背景：用户指出"UI 效果跟旧版差不多"未满足——t76/t88 把 Lock 组/动态参数表/
> Save-Load/连接管理划出 v1。本清单**逐控件**盘点，供用户勾选还原范围后重做页面。
> 盘点人=aly-qwen38flash（t76 执行者）。纯文档，不改代码。
>
> 老代码坐标：
> - 老 VSG 窗口壳：`devices/vsg/VSG_SinolinkSLVS44A_Tab_Le_v1.py`（QSplitter 左 OneAWG 右 matplotlib）
> - 老 VSG 控件主体：`devices/vsg/VSG_SinolinkSLVS44A_control_MW_v6_Le.py::OneAWG`（1266 行）
> - 老 AWG 族：`devices/awg/newAWG_control_*.py`（×7 窗口同模板）+ 壳 `WindowAWG_with_Siglent_Cheng.py`（Blue+Red 双 OneAWG）
> - 新页现状：`gui/widgets/vsg_page_ui.py`（t76 + t90 U-FIX 后）/ `gui/widgets/awg_page_ui.py`（t88）
>
> 标记：✅ 新页已有 ｜ 🔁 等价改造（功能在、交互形态变） ｜ ❌ 缺失 ｜ ⏸ 老版自身隐藏/废弃
> 结构：**表一** 老控件全集（VSG 逐项 + AWG 族差异）→ **表二** AWG 多窗口全景（含 F-1/F-2
> 两个前置事实）→ **表三** 新页现状（读码核实）→ **表四** 对照缺失 + A/B/C 分层 + 勾选问题。

---

## 表一：老界面控件全集（逐项）

### VSG OneAWG（v6_Le）

| # | 控件（行号） | 类型 | 功能 | 旧动作路径 | 深消费? |
|---|---|---|---|---|---|
| V1 | label_w1 设备标题 | QLabel | "--VSG SinolinkSLVS44A--" | 静态 | 否 |
| V2 | info_AWG_label + info_AWG（L280-282） | QLabel×2 | 设备 IDN 展示 | initUI 直连 `visa.ResourceManager().open_resource(awg_name)` 发 `*IDN?` | 否 |
| V3 | usual_set_AWGBtn "Steady State"（L289） | QPushButton | 一键下发稳态频率+功率 | usual_setting_AWG → 直连 TCP 写 | 否 |
| V4 | steady_state_frequency_label/LE（L292） | QLabel+QLineEdit | 稳态频率（MHz） | 值入参 → V3/Update | 否 |
| V5 | steady_state_amp_label/LE（L294） | QLabel+QLineEdit | 稳态功率（dBm） | 同 V4 | 否 |
| V6 | load_waveform_button "Load Waveform:"（L314） | QPushButton | 文件对话框选波形模块 | get_name_waveform_to_load（QFileDialog→DIR_WAVEFORM）→ load_waveform：`importlib.import_module(name)` → create_interface_for_waveform（重建 w3+loop 下拉） | 否 |
| V7 | waveform_name_label（L316） | QLabel | 当前波形名 | load_waveform 更新 | 否 |
| V8 | update_AWG_btn "Update values"（L319） | QPushButton | **核心：参数→计算→上传** | updateAWG：收集 w3 参数 → module.compute(I,Q,S,t) → create_VSG_waveform 生成 .wv（16bit 编码）→ TCP/HISLIP 上传 + verify | 否 |
| V9 | save_params_btn（L322） | QPushButton | 参数存文件 | save_params → params_dir `<波形名>_para.txt`（\t 分隔） | 是（副）| 
| V10 | load_params_btn（L325） | QPushButton | 从文件载参数 | load_params → 回填 w3 textBox + steady LE | 是（副）|
| V11 | loop_label + parameter_loop_comboBox（L330） | QLabel+QComboBox | 选 SuperLoop 扫描的波形参数 | 条目=module.parameter_list（load_waveform 时填充） | **是**：主程序存取 currentIndex |
| V12 | lock_from_ext_button "Lock from Dummy"（L332） | QPushButton | 开后台参数跟踪 | launch_lock_thread：LockThread(QThread) 0.1s 轮询 dummy.txt → 变化值写回对应参数 textBox → 触发 updateAWG | **是**（H4）|
| V13 | stop_lock_button（L334） | QPushButton | 停 LockThread | stop_lock | **是**（H4）|
| V14 | lock_compute_previously_button（L340） | QPushButton | "compute previously"（预算下一波形） | toggle_lock_next_thread（Lock_nextThread）+ status_label 进度 | **是**：实验参数存档记 perform_lock 态 |
| V15 | status_label（L342） | QLabel | 计算/锁定状态文本 | 线程回调更新（"compute done with value x"） | 否 |
| V16 | vsg_connect_btn "Connect VSG"（L351） | QPushButton | 建立 VSG 持久连接 | connect_vsg：VISA 持久 handle + `*IDN?` → vsg_status_label 绿 | 否 |
| V17 | vsg_disconnect_btn（L353） | QPushButton | 断连 | disconnect_vsg | 否 |
| V18 | vsg_status_label（L356） | QLabel | 连接状态文本 | V16/17 回调 | 否 |
| V19 | power_label 'P0' + power_LE（L348/375） | QLabel+QLineEdit | （隐藏）默认幅度覆盖 | `setVisible(False)`——**老版自己就没显示** | ⏸ |
| V20 | w3 动态参数表（L456-479） | N×(QLabel+QLineEdit) 双列 | **波形参数编辑器**（每模块参数一格） | create_interface_for_waveform 按 module.parameter_list/initial 建；V8 从这里读值 | 否 |
| V21 | 右 matplotlib I/Q/S 三子图 | FigureCanvas | 波形预览 | waveform_data_signal → update_waveform_plot | 否 |
| V22 | （无控件）QTcpServer localhost:9999 | 后台 | "外部计算器"双路径收计算结果 | on_tcp_received → np.load(DATA_LOAD_FILE) → I/Q/S_next | 是（配 V14）|
| V23 | （无控件）is_ready 旗标 | 属性 | 总览门禁 12 项之一 | are_alldevices_ready 直读 `self.awgWindow_VSG.AWG_window_1.is_ready` | **是** |
| V24 | （无控件）save_params_auto_bis | 方法 | 实验结束自动存参 | 主程序 L1668/1746/1826 直调 | **是** |

### AWG 族 OneAWG（×7 窗口同模板）差异项

| # | 项 | 说明 | 深消费? |
|---|---|---|---|
| A1 | 稳态=**2 参**（Freq MHz + Amp Vpp） | 非 4 参（新页按 _PARAMS 给 freq/volt/offset/phase 反而超集） | 否 |
| A2 | V16-V18 Connect 组**无**（VSG 特有） | AWG 老窗口直连无按钮 | — |
| A3 | **Amplitude Feedback**（addressing/single 族，`update_amplitude_from_feedback`） | 光电二极管反馈系数改 AWG 幅度，带防烧钳位（`2*min(amp*coeff, 1.0/0.35)`）——**运行中自动改波形幅度** | **是**（父层 coeff/bool 由 Detektor 反馈链写）|
| A4 | V6-V15/V20-V22 同 VSG | 同模板 | 同 |
| A5 | 壳=双 OneAWG（Blue+Red 并排） | WindowAWG_with_Siglent_Cheng；**新页无此**（awg_page_ui 实为单设备表单，见"表三"的核对）→ 记为缺失 A0 | V23/V24 双实例直调 |
| A6 | 7 窗口 × V11-V14/V23/V24 | 主程序 L1895-2082 对 **11 个窗口实例**逐个读 perform_lock/存取 combo index/实验后重 launch_lock_thread | **是（全体）** |

---

## 表二：AWG 多窗口全景（t91 扩展·用户点名必须逐窗口完整盘点）

> 旧版形态：**7 个活跃独立浮动窗口 + 1 废弃**（QMainWindow，f2 H1 红线：用户习惯
> 多窗口**并发打开并排看波形**，如 SP MW 与 PD MW 同开对比）。全部共用
> `newAWG_control_*.py` 的 OneAWG ~900 行模板（控件集 = 表一 VSG 同款，差异见下）。
>
> ⚠️ 两个先于勾选必须知道的事实：
> **F-1 旧窗口现已完全不可达**：`initTab_AWG`（ControlExp L1282）整体注释停用，且
> t90 U-FIX 删除了新页退出按钮与 `_on_open_window`（launcher 改导向 tab）——WINDOWS
> 注册（gui/registry L82-89）成了**无入口的死注册表**。当前 Lock-from-Dummy（H4）
> 物理通路在 UI 层实际已断，"保留旧窗口路径"是空承诺——还原范围若不覆盖某窗口，
> 该窗口的功能就是**真没了**。
> **F-2 桥层只装配 6 个 AWG 设备名，覆盖不了 7 窗口**：limb_map/说明书装配 =
> AWGGenerator、AWG_BlueAOM、AWG_RedAOM、AddressingAWG、SPMW_AWG、PDM_AWG；
> **singleAddressing / singleAddressing_250MHz / SP_MW_DC 三窗口对应的设备桥层无登记**
> （无适配器实例→无 set/get/upload 承载面）。另 awg_page_ui docstring 所列
> "AWG_BlueAOM_CH2/AWG_Addressing/AWG_SPMW/AWG_PDMW" 四名**与装配实名不符**
> （真名 AWG_RedAOM/AddressingAWG/SPMW_AWG/PDM_AWG），且新页只装配了 AWGGenerator
> 一个实例——其余 5 个在册设备目前无任何 UI 入口。

| # | 老窗口（文件/行） | OneAWG 实例（地址·通道） | 功能/波形场景 | 特有控件 | 桥层设备（实名） | 新页现状 | **还原建议（四选）** |
|---|---|---|---|---|---|---|---|
| W1 | **AWG_blue_red** `WindowAWG_with_Siglent_Cheng`（L33-34 双实例） | TCPIP 192.168.1.22 · ch1=Blue 420nm / ch2=Red 1013nm | Rydberg 双激光主波形（gaussian_v2 / gaussian_plus_deexc_v10），**实验核心高频** | 双实例并排（唯一双通道窗口） | AWGGenerator+AWG_BlueAOM（ch1）、AWG_RedAOM（ch2）✅ | tab_AWG 仅 1 实例（AWGGenerator）；双通道标签页**宣称有实无**（表三 A0） | **进 tab_AWG 分区**：补真双通道（CH1/CH2 子 tab 或双列），覆盖 3 设备名 |
| W2 | **AWG_AOM_Addressing** `_Cheng`（L66/71） | TCPIP0 192.168.1.24 · ch1 | 电极寻址微波（microwave_four_pulses_v2），寻址实验主力 | ⚡ A3 Amplitude Feedback（光二反馈→幅度钳位 2*min(...,1.0)） | AddressingAWG ✅ | ❌ 无入口（名不符） | **进 tab_AWG 分区**：第二实例；A3 反馈是运行期行为非控件，UI 还原仅需面板，反馈挂接单独议（Detektor 链现状⏸） |
| W3 | **AWG_SP_MW** `_Cheng`（L63/67） | USB SDG6XEBX5R0397 · ch1 | MW 里德堡 SP 激发 | 无 | SPMW_AWG ✅ | ❌ 无入口 | **进 tab_AWG 分区**（第三实例）；若并发对比习惯强（H1），支持窗口化弹出 |
| W4 | **AWG_PD_MW** `_Cheng`（L62/66） | USB SDG6XEBX5R0395 · ch2 | MW PD 激发（常与 SP **并排对比**——f2 H1 实证场景） | 无 | PDM_AWG ✅ | ❌ 无入口 | **进 tab_AWG 分区**（第四实例）；与 W3 同屏对比布局优先 |
| W5 | **AWG_SP_MW_DC** `_Cheng`（L63/67） | USB SDG6XEBX5R0397 · **ch2** | MW SP **DC 模式**（与 W3 同盒异通道） | 无 | ❌ **无登记**（SPMW_AWG 只占 ch1） | ❌ | **待定**：先问用户该模式是否仍在用→在用则补装配（AWG_DC 设备+ch2）再进分区；不用则保留 legacy（文件在、永不装配——即现状） |
| W6 | **AWG_singleAddressing** `_Cheng`（L64/68） | USB SDG6XEBX5R0395 · ch2 | 单点寻址 | 钳位 0.35 版 Feedback | ❌ 无登记 | ❌ | **待定**：同 W5 流程问用途；注意与 W4 **同地址同通道**（R0395 ch2）——两窗口实为一盒一通道，疑历史迁址遗留，须用户裁决哪个现役 |
| W7 | **AWG_singleAddressing_250MHz** `_Cheng`（L62/66） | USB SDG6XFCQ6R0607 · ch2 | 高速单点寻址（250MSa/s 采样） | 高采样率编码差异 | ❌ 无登记 | ❌ | **待定**：设备若现役需专用适配器（采样率参数）；否则 legacy |
| W8 | ~~AWG_ionization~~ | — | 电离（废弃） | — | ❌ | ❌ | **不还原**（t21 已确认废弃，registry 无登记） |
| — | **VSG_SinolinkSLVS44A**（对照行，详见表一） | TCPIP 192.168.1.27 · ch1（HISLIP） | MW→IQ 上变频 | Connect 组（AWG 族无） | VSG_SinolinkSLVS44A ✅ | ✅ tab_VSG 单实例（t76） | 已进新页（缺项见表四） |

### 多窗口并发习惯（H1 红线）的处理选项（勾选）

| 方案 | 说明 | 代价 |
|---|---|---|
| ① 纯 tab 分区 | W1-W4 各成 tab_AWG 内子面板（或 QTabWidget 通道/设备两级） | **破坏并发并排**——f2 明载"SP/PD 并排看波形"习惯；最简单 |
| ② tab 分区 + 窗口化弹出（推荐） | 页内子面板带"弹出为窗口"（同一 UI 类 reparent/QWidget 独立顶层），并发习惯保留 | 中：需处理双父级生命周期与 Lock 属性唯一性 |
| ③ 维持 7 独立窗 + 页内只放入口（launcher 现状） | 还原=把 WINDOWS 死注册表重新接活（U-FIX 反悔） | 与新页方向冲突，须用户明确取舍 |

### 表二小结与还原优先级建议

- **确定进页（桥层有设备，成本=多实例装配+H1 方案）**：W1（补双通道 A0）/ W2 / W3 / W4 → tab_AWG 从 1 实例扩到 **4 窗口位 6 设备名**。
- **先问用户再定（桥层无登记，还原前置=适配器装配缺口）**：W5 / W6 / W7——三问：①该实验场景现在还用吗？②W4/W6 同址同通道的现役归属是谁？③250MHz 是否需专用采样率参数？答"不用"即正式 legacy（连同 W8 与死注册表一起出清理清单）。
- **并发习惯（H1）**：建议方案②（页内分区+可弹出），由用户在③项勾选。
- 表四 A/B/C 分类对 W1-W7 **逐窗口同样适用**（每窗都带 w3 参数表/Lock/Save-Load 那套缺失），B/C 类的承载面决策一次做、七窗共享。

---

## 表三：新页现状（U-FIX/S4 后）

### vsg_page_ui.py（我的 t76 经 t90 修订）
- 标题行：设备名 + lbl_conn（bridge.status 只读）+ 刷新状态按钮
- 稳态组：frequency/power 两阶段提交（🔁 覆盖 V3-V5：按钮式→回车式）
- 开关组：output_state/arb_state/iq_state 下拉（**新增**——老版无独立开关控件，随 Update 隐式）
- 波形组：波形名输入 + ①本地生成演示 IQ + ②upload_waveform + List + ③preview_waveform + ④*TRG（🔁 部分覆盖 V6-V8 的"上传/预览"，**无参数编辑与计算**）
- 预览：pyqtgraph I/Q/S（✅ 等价 V21）
- 动作日志行
- ~~退出按钮~~（t90 U-FIX 主动删除：launcher 块导向本 tab，不再从新页进旧面板）

### awg_page_ui.py（队友 t88 同构）
- 稳态 4 参（frequency/voltage/offset/phase，_PARAMS 驱动超集）+ output/waveform_type 枚举 + 同款波形流（sine 演示）+ pyqtgraph 预览
- ⚠️ **事实核对**（读码非读注释）：其 docstring 自称"双通道标签页 CH1 Blue/CH2 Red + 两通道各自状态灯"，但代码**无 QTabWidget/addTab**——实为单设备表单（`device_key=AWGGenerator` 一个通道，三组+预览）。故：
  - 老 `WindowAWG_with_Siglent_Cheng` 的 **Blue+Red 双 OneAWG 并排 → 新页缺位（记为 AWG 缺失项 A0）**
  - "本页面以第一个注册的设备为准"是设计现状，多通道设备（Blue/Red/Addressing 等 6 台）各自需独立实例装配才有面板

---

## 表四：对照缺失表 + 还原建议（用户勾选页）

判定键：**bridge 承载面**=W1 三方法/set/get 之外无任何 Lock/compute/IDN/文件/计算器 API（grep 零命中已证）；**深消费**=runExperiment/参数存档直调旧窗口属性（L1895-2082 等，覆盖 11 实例）。

| 老控件 | 新页状态 | 缺什么 | 还原方式建议 |
|---|---|---|---|
| V2 IDN info | ❌ | IDN 字符串展示 | **A 类**：bridge 加 `idn(name)` 或复用 get 面；纯显示易做 |
| V3-V5 Steady 组 | 🔁 | 交互形态（按钮一键 vs 逐行回车） | 可选加"Steady 一键应用"按钮还原老手感（低成本） |
| V6 Load Waveform 文件选择 | 🔁 部分 | 文件对话框选模块 + 模块参数集加载 | **B 类**：bridge 加 `list_waveform_modules()/waveform_params(name)` 只读面 → 下拉/对话框可还原 |
| V7 波形名 label | ✅ | —（le_wf_name 承担） | — |
| V8 Update values 计算上传 | ❌（半） | 参数→compute→编码→上传闭环（现仅本地演示 sine/IQ） | **B 类**：需 compute 承载面（module.compute 上移到 bridge/adapter 或 UI 侧 importlib——涉沙盒安全评估） |
| V9/V10 Save/Load params | ❌ | 参数文件存取 | **A 类**：纯 UI+文件（不碰设备），可直接还原（沿用 params_dir 格式保持互通） |
| V11 loop comboBox | ❌ | 扫描参数选择 | **C 类**：随 V12 一起（combo 只是锁的表座） |
| V12/V13 Lock from Dummy/Stop | ❌ | dummy.txt 轮询→参数写回→update 通路 | **C 类（H4 红线）**：还原=新页须提供 perform_lock/parameter_loop_comboBox/launch_lock_thread/stop_lock 同构属性 **且** runExperiment 存/取/重挂三段的 11 处直调改向新页——工程与风险最大，收益=实验期扫描不重启即可视化 |
| V14/V15 compute previously + status | ❌ | 预计算 + 状态文本 | **C 类**：绑 V12 + 9999 双路径（V22）；若计算器机制保留则整套搬 |
| V16-V18 Connect/Disconnect/状态 | ❌（半） | 主动连/断按钮（现只读+刷新） | **A 类**：bridge open/close/reconnect 语义映射两按钮（注意与 P3b detach 块态协同） |
| V19 P0 隐藏输入 | ⏸ | 老版本来不显示 | **不还原**（省一笔） |
| V20 w3 动态参数表 | ❌ | 每波形参数一格编辑 | **B 类核心**：依赖 V6（参数列表）+V8（compute）面；三件套一起还 |
| V21 I/Q/S 预览 | ✅ | — | — |
| V22 QTcpServer:9999 双路径 | ❌（后台） | 外部计算器进程回写通道 | **C 类**：评估"计算器是否还活着"——若已废直接砍；若在用须原样搬（协议别动） |
| V23 is_ready 门禁 | ❌（属性） | 总览 12 项就绪位 | C 类附属：新页需给出等价就绪位（哪怕恒 True 占位+文档） |
| V24 自动存参 | ❌ | 实验结束批量存 | A 类可做（复用 V9 文件面），但触发点在 runExperiment=与主程序一处接线 |
| A1-A3（AWG 特有：稳态 2 参/Connect 无/Feedback） | A3 ❌ | 光二反馈自动调幅运行通路 | **C 类**：A3 无 UI 控件但地址族窗口行为依赖——还原前查 Detektor 反馈链是否激活（挂起项⏸相关） |

### 缺失规模与分层小结（按表四逐行清点）

- **VSG 老全集 24 项**：✅3（V1 标题/V7 波形名/V21 预览）｜🔁5（V3-V5 稳态组/V6 模块选择半覆盖/V18 状态文本半覆盖）｜⏸1（V19 P0）｜❌**15**
- **AWG 页**：同模板映射 ❌15 中的 V16-V18 不适用（老版无）→ **❌约 12 项 + A0 双通道壳 + A3 Feedback 行为通路**
- **❌15 的 A/B/C 分层**：A 类 5（V2 IDN、V9/V10 Save-Load、V16/V17 Connect/Disconnect——bridge open/close 语义映射）+ V24 自动存参（A 半，触发点接主程序一处）；B 类 2（V8 计算上传闭环、V20 动态参数表；V6 文件选择并入 B 配套）；C 类 7（V11 combo、V12/V13 Lock、V14/V15 previously+status、V22 9999、V23 is_ready）
- **A 类（无 bridge 依赖，可直接还原）**：**6 项，低风险，建议全还**
- **B 类（需 bridge/适配器新承载面）**：**3 项一体（V6+V8+V20），中等工作量，是"跟旧版差不多"观感差距的主凶**
- **C 类（实验逻辑深消费，还原则须改主程序 11 处直调点）**：**7 项，高风险高成本；不还则 SuperLoop 扫描物理通路（H4）在新页缺位，实验期该功能仅旧窗口可用**

### 请用户拍板的问题（还原范围勾选·两表合并版）

1. **B 类三件套**（波形参数表+模块选择+计算上传）是否全还？（不还=新页永远只能"演示波形"，真波形编辑无处可用——见问题 6 前提修正）
2. **C 类 Lock 体系**要不要进新页？三个子问：(a) 计算器 QTcpServer:9999 机制现在还在用吗？(b) 若还，接受"新页暴露同构属性+runExperiment 11 处直调改向"的改造范围吗？(c) ⚠️ 原"实验期开旧窗口作现状保底"**已失效**——表二 F-1：旧窗口在 UI 层已完全不可达（initTab 注释+U-FIX 去入口），Lock 还原只剩"进新页"或"重接旧窗口"二选一，不存在第三条现状。
3. A 类 5-6 项默认全还（低风险老手感），有异议只勾例外。
4. ⏸ P0/power_LE 与 ionization（W8）死代码确认**不还原**。
5. **（表二新增）W5 SP_MW_DC / W6 singleAddressing / W7 250MHz 三窗口**：场景现在还用吗？（W4/W6 同址同通道——若都"用"请指明现役归属；答不用即正式 legacy 并出清理清单）
6. **（表二新增）多窗口并发习惯（H1）**：方案①纯 tab 分区 / ②页内分区+可弹出窗口（推荐）/ ③回到 7 独立窗+页内入口（=承认新页方向回退）——勾一个。
7. **（表二 F-2 连带）W1-W4 进页=tab_AWG 从 1 实例扩到 4 窗口位（6 设备名）**：确认这 4 个是"AWG 页还原"的范围基线？（W2 addressing 的 A3 Feedback 挂接是否同期考虑，或随 Detektor 挂起项一并裁决）

> 下一轮建议拆单：R-A（A 类一次做完）→ R-B（bridge 波形面扩 API + 参数表三件套）→ R-C（用户确认 Lock 去留后单独立项，含主程序联动改造）。
