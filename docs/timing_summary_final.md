# 时序功能梳理最终汇总（双机时序总纲）

> 任务：t36（最终汇总·flash）｜作者：chenlab-flash-v2（t15/t24/t30 作者，用户指定 flash 汇总方）
> 输入：t31 `timing_review_comm.md`（通信触发）/ t32 `timing_review_engine.md`（执行引擎）/ t33 `timing_review_gui.md`（GUI 需求）/ t34 `timing_review_audit.md`（完整性审计）/ t35 `timing_review_device_data.md`（设备数据）+ 自著 t30 `study_runtime_dual_machine.md`（双机时序 v2）
> 性质：**只读融合，未改任何代码**；全部论断标注 `文件:行号` 或来源文档 §节。
> 定位：时序理解阶段的**最终交付**——把"编辑→引擎→硬件→触发→相机→反馈"全链路固化为一页总纲 + 共识 + 必修 bug + 必补清单 + GUI 定稿要点 + 用户决策输入。

---

## 0. 一页看懂：双机时序总纲（编辑→引擎→硬件→触发→相机→反馈）

```
【编辑面（GUI）】
┌─ DAO 表编辑器（µs）24×21 DO + 8×21 AO + 时长行 + invert    ──► timeInstructionDO/AO [25][n]
├─ Schlag ns 面板（1ns）8DO+2AO 边沿链式引用                    ──► Sequence (count_ns,...)
├─ DelayGen（ns）8×6 双沿 参考链 + add_offset                   ──► paramDG[8][6]
├─ Instruments（59 类型）缓冲 + OK                             ──► paramInstru[][]
├─ Loops（45 类型 SL）9 字段 + Dummy Lock 栏                    ──► list_params_SL
└─ AWG/VSG（波形模块导入 + 幅度反馈面板）                       ──► waveform_*.txt / args

【引擎（Controller）】scheduler._run_superloop（L166-267）→ 每 SL 步：
   oneSLIteration(改数组) → rewrite_tasks(重写 NI) → configInstru(bridge.set, despacito)
   → configDelayGenerator(GPIB) → executor.execute_once（L89-204）
   └─ for iter: StartTask×3 → 等就绪 → 写 'r'（L138-142）→ poll IsTaskDone → StopTask×3
      → [P1 暂停点·iteration 末 L168] → iter_done → FeedbackLoop（L178）→ 校准检查（L184-202）

【硬件/触发链（双机互锁）】
   'r'(executor L138-142) → 同步 Arduino pin5 10ms TTL → Det 触发盒 pin6 → 'r' 到 Det PC
   → Det doExperiment 等 'r'（PyCam3 L4023-4040，超时=between_loop_addTime）→ 发 'e'（L4047）
   → 触发盒 pin12 → NI PFI → DAQ burst 播放（µs 级）＋ NI 相机触发线 → interrupt0
   → (iXon ARM interrupt1) → pin13 → iXon 外部触发曝光（exposure_sequence 20ms）
   ★ Detector 掌握 NI 序列最终触发权；触发链单向无 ack（t31 §3.1/§4.2）

【相机/反馈（Detector）】waitForExperimentalFrames（L3466-3613）→ 四类帧
   initial/assembled/recapture/reference → ROI 分析 → Refiller 搬原子（L3576-3610）
   → saveFrames npy + anacondata/data.dat（L4106-4109）→ [pause 点 L4177-4179]
   → 原子检测（L4192）→ 下一帧再等 'r'
   反馈闭环：Pixel_perfect 示波器→coeff→TCP 10085→executor 迭代末 FeedbackLoop→AWG（下一迭代生效）
   anacon 闭环：data.dat→Controller AnaconFOM（L3080-3126）→RedCRAB→重跑（DoExperiment.dat 1/2）

【时间层次（t15/t30）】Schlag ns ⊂ DAO step µs ⊂ DAQ burst ⊂ [L3.5 相机曝光] ⊂ 双机周期 ⊂ SL step ⊂ SL
【节奏关键路径】'r'→'e' 硬握手（同步）+ 曝光 + 读出 + ROI 分析 + Refiller（t31 §2/t30 §4）
【sim 边界】NI/PulseStreamer/DG535/Arduino 可测；相机/Detektor 链路 HW-ONLY（t35 §4）
```

---

## 1. 五视角融合表

| 视角 | 文档 | 核心结论 | 独特发现（他视角没有的） | 对总纲的贡献 |
|---|---|---|---|---|
| **通信触发**（t31） | `timing_review_comm.md` | 触发链单向无 ack；TCP/文件全异步非时序关键路径；4 类同步点（iteration 'r' / 实验文件握手 / 校准 TCP / 暂停 Det 单边） | **DoExperiment.dat anacon 启动延迟 1.1~1.6s**（0.5s 轮询+0.1s+0.5s sleep 链，L85/L1698/L1700）；Arduino 'c' 命令无 PC 端发送点（死代码候选）；双机无 NTP/PTP 时基 | 通信维度：哪条通道影响节奏（只有 'r'→'e'）、哪条纯异步 |
| **执行引擎**（t32） | `timing_review_engine.md` | 3 层循环 + 5 个 performMeasurement 检查点；**pause 点 = executor L168（iteration 末）**；反馈在 StopTask 后、校准前（L178）；DAO 硬实时 vs 其他软延迟 1 SL 步 | **校准 value=1 静默忽略 bug**（TCP 只处理 2/3/4，文件只处理 1，两通道覆盖值集合不重叠）；5 检查点中仅 L168/L226 适合暂停（L148 强行退出=数据丢失） | 引擎内部时序骨架：可中断点分类、反馈/校准的精确位置 |
| **GUI 需求**（t33） | `timing_review_gui.md` | "一表一图一栏三显示"框架；6 按钮双机语义表；Detector 状态面板 8 项；P0-P2 分级；协议扩展 #5-8 | Dummy Lock 信息栏两稿共同遗漏（t10 发现）；sim 数据源第一性原则（编辑器本地数组，t8 §2.1-8）；Pause 键 UI 提示语建议 | GUI 落位：控件/显示/状态面板逐项数据源与优先级 |
| **完整性审计**（t34） | `timing_review_audit.md` | **总覆盖度 58/100**；T1-T74 勾选清单；七高危复核（R1-R7）；M1-M10 必补 | **Schlag HARDWARE_RISING 未覆盖（实验级事故风险）**；Lock-from-Dummy 后台服务族整体缺失；expParams copytree 静默失效风险；校准半荒废（CalibrationThread 轮询被注释 L836-837） | 运行时视角补全：谁触发谁/谁等谁/断链会怎样；M1-M10 分级清单 |
| **设备数据**（t35） | `timing_review_device_data.md` | 6 类 8 台时序设备清单；四路数据流；sim 覆盖度（NI✅/PS✅/DG✅/Arduino✅/**相机❌**）；数据缺口 | timeline CSV 24 个历史文件无统一归档；相机帧数据 Controller 无接口；config/registry 地址权威源 | 设备角色与 sim 边界：哪些可测、哪些 HW-ONLY、数据归档缺口 |
| **双机时序 v2**（t30，本作者） | `study_runtime_dual_machine.md` | 时间层次升级（L3.5 曝光层/L4 双机周期）；完整触发链 ASCII；暂停不对称；双机生命周期状态机 | 双机周期速率由 Detector 环节支配（'r' 滞留缓冲+flushInput 容忍漂移）；暂停=周期边界联动建议 | 总纲的骨架：双机互锁视图与生命周期 |

---

## 2. 共识与分歧

### 2.1 五视角交叉验证后的一致性结论（可写进方案的事实）

| # | 共识 | 证据链 |
|---|---|---|
| C1 | **pause 点 = iteration 末（executor L168）**：Controller 唯一不丢数据的暂停检查点；Detector 暂停粒度（每帧实验后，PyCam3 L4177-4179）与它落在同一周期边界 | t32 §2.4（检查点分类）+ t30 §2.2 + t24 §5 + t31 §4.1 |
| C2 | **Det 是触发链的被动响应方 + 最终触发权持有者**：'r' 由 Controller 发（单向无 ack），但 NI DAQ 实际播放由 Detector 'e' 触发；Det 还可自主触发实验（DoExperiment.dat/原子数条件） | t31 §3.1/§4.2 + t34 R6/D6 + t24 §4.2 + t30 §1.2 |
| C3 | **sim 模式不跑真实循环**：`runningThread=None`（ControlExp L966-967）+ 100ms 假完成（L2903-2908）；A/B 稿"sim 跑真实循环"假设错误，新 GUI 实时显示必须先解此结 | t15 §5.3 + t32 §6.2 + t35 §4.2 |
| C4 | **通信非时序关键路径**：TCP（校准 1/2/3/4）与文件（0.5s 轮询）全异步；节奏关键路径 = 'r'→'e' 硬握手 + 曝光 + 分析 + Refiller | t31 §2 全表 + t30 §4 |
| C5 | **DAO 硬实时 vs 其他软延迟 1 SL 步**：DAO 表格 Write 即生效；DelayGen/Instruments/SL 参数下个 SL 步生效；反馈 2 iteration 生效 | t32 §5.4 + t20/t19 |
| C6 | **Schlag HARDWARE_RISING 是双机同步安全件**：运行控制条不得接管 PulseStreamer 的 startNow；触发模式只读 + 手动测试按钮单独标注 | t34 R5/M5 + t22 §4 + t30 §1.2 |
| C7 | **触发链无反向 ack**：Con 只能靠 IsTaskDone（~400ms 内 True）间接推断 Det 状态；Det 错误/暂停 Con 完全无感知 | t31 §1.3/§4.2 + t32 §7.2 |

### 2.2 仍存在的分歧/待决（跨视角建议不同）

| # | 议题 | 视角分歧 | 建议裁决 |
|---|---|---|---|
| D1 | **校准协议双轨混乱修复方向** | t32：统一 4 值语义（TCP/文件一致）；历史行为：TCP 2/3/4 + 文件 1 各管一段 | 统一为"TCP 全值 + 文件只作 value=1 fallback"（t32 建议 + t34 M7 决策前置） |
| D2 | **暂停实现路径** | t31/t33/t34 均推荐 TCP 扩展（#5/#6）；但需 Detector（外部程序）配合升级，依赖外部 | 推荐 TCP 扩展；最低成本替代 = 文档化约束"Con 暂停 ≤ Det 等待超时"（t34 M6a 方案 b） |
| D3 | **'r' 反向 ack 必要性** | t31 推荐 #8/#9（Det 回执）；t32 指出现状靠 IsTaskDone 够用（观测性 vs 协议复杂度） | P1 做"Det 状态心跳"（含 SL/iter/pause/error），不做逐 iteration ack（t31 §4.4 心跳方案） |
| D4 | **at-will-better exec** | t34 D8：保留+受限执行（推荐）vs 移除 | 保留+隔离执行（沙箱/白名单），交用户确认 |
| D5 | **相机曝光相对 DAQ burst 的位置** | det4 称"r 在 DAQ 后"；executor 实际顺序 'r' 在 StartTask 后（L109→L138）；t30 采用后者 | 需真机验证（示波器量 NI 相机触发线相对 PFI 的位置）；GUI 标注"估算"（t35 §6.2） |

---

## 3. 新发现 bug 汇总（"必须修"清单）

| # | Bug | 来源 | 证据 | 影响 | 修复建议 |
|---|---|---|---|---|---|
| B1 | **校准 value=1 静默忽略**：Con TCP `messageFromDetektorReceived`（L1459-1482）只处理 2/3/4，Det "加载完成"消息（value=1，PyCam3 L3144）走 TCP 被**静默忽略**；文件路径 `executor`（L184-202）只认 value=1，2/3/4 被忽略——两通道覆盖值集合不重叠 | t32 §6.3 | ControlExp L1459-1482 vs executor L184-202 | 校准流程状态机缺一环（Det 以为 Con 收到"加载完成"，Con 无动作）；多步校准可能失步 | 统一协议值语义；TCP 处理全部 4 值；文件仅作 value=1 fallback |
| B2 | **sim 假完成**：sim 模式点 Start 走 `QTimer.singleShot(100, _sim_experiment_done)`（L2903-2908），scheduler/executor 完全不跑；进度条不动、TTL 图无数据 | t15 §5.3 + t32 §6.2 | ControlExp L2903-2908, L966-967 | 新 GUI 的实时进度/波形在 sim 下全是假的；sim 演练价值打折 | sim 下真实例化 runningThread（fake DAQ 任务），feedback stub 已就绪（feedback.py L48-51） |
| B3 | **anacon 启动延迟 1.1~1.6s**：DoExperiment.dat 0.5s 轮询 + AnaconLaunch 内 0.1s+0.5s sleep（PyCam3 L85/L1698/L1700） | t31 §2.2 | PyCam3 L68-98, L1694-1702 | 自动实验再触发慢（对 RedCRAB 分钟级优化可忽略，但 UI 反馈显得"卡"） | 非致命；可去掉 0.5s sleep 缩短至 ~0.6s；或 UI 显示 anacon 状态 |
| B4 | **Arduino 'c' 命令无 PC 端发送点**：grep PyCam3 主循环无 `ser.write('c')`；固件注释"set exposure"与代码 `cameraToFire=true` 不符 | t31 §4.3 | PyCam3 L2201-2205 注释 vs 代码 | 'c' 是死代码或调试路径残留；注释误导 | 翻老版本确认；加权威注释或删除 |
| B5 | **暂停超时未定义触发**：若 Con 新暂停键使暂停时长 > Det 等 'r' 超时（between_loop_addTime），Det 超时后仍发 'e' 触发未 armed 的 NI——行为未定义 | t34 R6 | PyCam3 L4023-4040 + executor L148-158 | 新暂停键制造硬件竞态 | 做暂停必须配 M6a（TCP pause 消息或超时约束） |
| B6 | **触发链无 ack 致 Det 错误对 Con 不可见**：Det 端 `ser.read()`（L4035）未 try/except，串口未开直接抛异常退出 doExperiment，Con 端只能等 IsTaskDone 超时 | t31 §4.2/§1.3 | PyCam3 L4035 | 故障诊断靠猜 | Det 串口读写加异常处理 + Con 端状态心跳（t31 §4.4） |
| B7 | **Det 暂停时数据静默缺失**：Det 暂停期间 Con 继续发 'r'，flushInput 清掉（L4039），Det 不会"补拍"——用户无感知的数据缺失 | t31 §4.1 | PyCam3 L4039 | 实验数据不完整但无提示 | 暂停恢复后显示"错过 N 个 iteration"计数 |

---

## 4. 必补功能清单（整合 M1-M10 + 协议扩展 + 引擎缺口 + P0 六项）

> 编号统一为 **F1-F20**，标注来源（t34 M# / t31 # / t32 / t33 P#）；每项 = 是什么 / 现状 / 建议落点。

### P0 — 必须修（不改不可用 / 安全级）

| # | 功能 | 是什么 | 现状 | 建议落点 | 来源 |
|---|---|---|---|---|---|
| F1 | **Schlag HARDWARE_RISING 保留** | PulseStreamer 序列由 Det 硬件上升沿启动，非 GUI 点火 | 两稿未提；运行控制条若接管 startNow 即破坏双机同步（实验级事故） | 运行控制条作用域限定 NI 链路；触发模式只读显示；手动测试按钮标"测试用（startNow）"；P3 验收项 | t34 M5 |
| F2 | **双机契约包** | 'r'/'e' 触发权不变量 + InfoExchange 文件集冻结 + expParams UNC 路径冻结（"新增不改名"） | 三稿零覆盖；改存档路径即静默破坏 Det 归档（错误发生在另一台机器） | 方案新增"跨机契约"节：① DAQ 播放起点 = 'e' 非 Start；② 文件集（DoExperiment/Done/TalkToCondeTrol/InfoCounter1/anacondata）语义冻结；③ `\\CONTROLLER\Control_exp\expParams` 存在性/格式/刷新时机冻结 | t34 M6/M6b |
| F3 | **校准协议一致化** | TCP 与文件两通道处理同一 4 值集 | value=1 走 TCP 被静默忽略（B1）；CalibrationThread 轮询被注释（L836-837）半荒废 | 统一 value 语义（1=加载请求/2=完成/3=停止/4=重载）；TCP 全值；文件仅 value=1 fallback；与 M7 决策绑定 | t32 §6.3 + t34 M7 |
| F4 | **sim 跑真实循环** | scheduler/executor 在 sim 下真实运行（fake DAQ） | runningThread=None + 100ms 假完成（B2） | sim 下真实例化线程；`DAQ_FAKE_REALTIME` 加速；feedback stub 已就绪 | t32 §6.2 + t15 §5.3 + t33 P0 M6 |
| F5 | **延时页规格补全** | 双沿 16 路 + 参考链累加（加环检测）+ add_offset + 每 SL 步重下发 + 脉冲预览升必做 | A 稿"8×6 字段"易被实现成单沿；参考链/add_offset 零展开 | 延时页规格节显式写明五项；脉冲预览 = 第二个 ns 级视图必做 | t34 M2 + t20 Part B |
| F6 | **DAO 细节四件套** | invert 复选框（输出 `(state+invert)%2`）、空格批量（DO 翻转/AO 赋值）、时长行表内位置、AO 斜坡预览 | 三稿均未点名（T7/T8/T10/T17） | 采用 t20 Part C2 清单为验收门禁基线；TTL 图需支持 AO 折线/斜坡模式 | t34 M1 |

### P1 — 应该有（工作流/双机协同完整性）

| # | 功能 | 是什么 | 现状 | 建议落点 | 来源 |
|---|---|---|---|---|---|
| F7 | **暂停键双机语义** | Controller pause（executor L168 检查点）+ Detector pause 联动 | 无 pause 代码（仅 performMeasurement 二态）；Det 单边 pause | TCP 扩展 #5=pause/#6=resume → Det pauseExperimentChkbx 自动勾选；UI 提示"本周期结束后暂停（不丢数据）"+"仅 Con 暂停→Det 可能空转" | t33 §3.2 + t31 #5/#6 + t32 §2.4 + t34 M6a |
| F8 | **Lock-from-Dummy 服务族保留** | AWG×7/VSG/Schlag LockThread 0.1s 轮询 dummy.txt → 参数更新 → 波形重发（SL 扫描波形的物理通路） | 两稿+融合稿均未提（后台服务最易被"只做界面"遗忘） | 架构图占位"不可删除后台服务"；总览卡片显示 lock_active（复用 collectDeviceStatus）；sim stub | t34 M3 |
| F9 | **Detector 状态心跳 + 暂停反向通知** | Det → Con 状态（SL/iter/pause/error/last_error）+ 帧计数；Det 暂停时通知 Con | 完全无反向通知（B6/B7） | TCP 扩展 #7=帧计数/#8=refill；心跳 1s 间隔；Con GUI 状态条显示 | t31 §4.1/#4.4 + t33 #7/#8 |
| F10 | **反馈状态面板** | coeff/bool/时间戳 + 手动触发 + 消息留痕 + 消费 ack | coeff 在内存无 GUI；反馈无 ack（t32 §6.4） | 仪器页/设置区反馈面板；FeedbackLoop emit 后状态信号；sim 显示"HW-ONLY" | t34 M9 + t32 §6.4 + det6 §5.2 |
| F11 | **Calibrations 二选一** | 完整复活（统一协议值+恢复轮询+executor 联动 UI）vs 显式降级（管理器+存档+告知用户） | 半荒废（B1 + L836-837 注释） | 新增用户决策题（§7 D2）；选复活则执行 F3 | t34 M7 |
| F12 | **is_ready 12 项门禁迁移** | Schlag×3 + 8×AWG + VSG 就绪位 → 新版"实验可启动"判断 | are_alldevices_ready（L1437-1456）黑盒内 | 总览/启动门禁设计数据源映射表（不丢项） | t34 M8 |
| F13 | **sim 相机/Detektor 边界透明 + stub** | sim 下明确标注"相机/Detektor 链路 HW-ONLY"；可选 sim_detector_stub（DoExperiment.dat + TCP 消息模拟） | 无 sim 相机（t35 §4.2）；用户可能误以为 sim 全覆盖 | 时序页 sim 徽标；stub 按需（P3 后期） | t35 §6.5 + t33 §5.1 |

### P2 — 可以有（体验/数据层）

| # | 功能 | 是什么 | 现状 | 建议落点 | 来源 |
|---|---|---|---|---|---|
| F14 | **存档格式兼容声明** | saveSequenceAuto 7 数组 + paramDG + schlagBox.txt + calibrations_list.txt + waveform_*.txt 旧档可读 | A 稿 session 快照概念未兼容旧格式 | 存档设计节声明"旧档可读"；新增 experiment_meta.json（参数快照+timeline 路径） | t34 M10 + t35 §5.4 |
| F15 | **timeline CSV 自动归档** | 每实验 `dirname/timeline_<timestamp>.csv` + 元数据 | 24 个历史文件无统一归档 | 随 saveSequence 一起存；GUI 可回放 | t35 §5.4 |
| F16 | **'r' 触发计数 + 握手超时指示** | TimingControlBar 显示触发计数与 r-e 延迟超时 | 数据源存在（executor L138-142）未暴露 | 计数器暴露 + 超时红色闪烁 | t33 S7 + t31 §2.1 |
| F17 | **相机曝光窗口标注** | TTL 图上 'r' tick + 10ms 后灰色曝光区（估算） | 无 | TimelinePlot 灰带；标注"估算"（D5 未真机验证） | t33 E1 + t35 §6.2 |
| F18 | **at-will-better 保留+隔离** | SL scale=exec Python 表达能力 | 未点名（安全争议） | 保留 + 沙箱/白名单执行；交用户确认（§7 D4） | t34 D8 |
| F19 | **黑盒断言补注** | oneSLIteration/configInstru 函数体列为 GUI 改造禁区（despacito 扫描路径） | 无红线 | 实施纪律一句话 | t34 M4 |
| F20 | **Detector 四类帧显示/FOM 历史** | 相机帧图 + FOM 折线 | 需 bridge adapter / Controller 已有读取逻辑 | P2 后期；adapter 新建 | t33 E6/E3 |

---

## 5. 对 GUI 方案的最终修订建议（定稿要点）

### 5.1 时序页（"一表一图一栏三显示"，t33 §0）

```
时序 tab：
├─ 上部：DAO DO/AO 表编辑器（P3-4 红线原样：点击染色/拖动/空格/invert/表内时长行）
├─ 中部：Schlag ns 序列面板（独立时间轴；触发模式 HARDWARE_RISING 只读显示 + startNow 测试按钮）
├─ 下部：TTL 24ch + AO 8ch 图（pyqtgraph，step 边界红虚线 + AO 斜坡模式 + 相机曝光灰带标注）
└─ 右部：Detector 状态子区（连接灯/校准进度/触发计数/暂停状态/帧计数[需协议扩展]）
```

- **两个时间粒度编辑器分置**（t30 §7.1）：DAO µs 轴与 Schlag ns 轴绝不共轴；组合视图 = DAO 周期图 cell 着色 + 点击放大到 ns 视图。
- **运行控制条作用域 = NI DAQ 链路**（F1）：不接管 PulseStreamer 触发；Start/Stop 语义 = performMeasurement。

### 5.2 暂停键（双机联动定稿，F7）

```
[Pause]  → Controller: pause_requested=True（executor L168 后检查，本 iteration 播完即停）
          → TCP #5 → Detector: pauseExperimentChkbx 自动勾选（帧后阻塞）
[Resume] → Controller: pause_requested=False（不重置 compteurIterations）
          → TCP #6 → Detector: 解除阻塞
UI 提示："按此键将在本周期结束后暂停（不丢数据）"
单侧暂停后果明示："仅 Con 暂停 → Det 可能空转一轮；仅 Det 暂停 → Con 继续发 'r'（错过 N 轮）"
```

### 5.3 Detector 状态面板（8 项，t33 §4.1 定稿）

| 项 | 数据源 | 实现 |
|---|---|---|
| Detector 连接灯 | ExternalComDetektor receiver/sender_initialized（L325-342） | ✅ 直接做 |
| 校准进度 current/total | messageFromDetektorSignal（L1459-1482） | ✅ 直接做 |
| 反馈系数 coeff/bool | ExpControl L849-853 + FeedbackLoop | ✅ 直接做（F10） |
| 'r' 触发计数 | executor L138-142 计数器 | 🟡 暴露变量即可（F16） |
| Detector 暂停状态 | TCP #5 扩展（回执） | ⚠️ 需 Detector 配合 |
| 相机帧计数 | TCP #7 扩展 | ⚠️ 需 Detector 配合 |
| Refiller 搬移计数 | TCP #8 扩展 | ⚠️ 需 Detector 配合 |
| loaded_traps/原子数 | PyCam3 L4192 阈值 | ⚠️ 需 Detector 配合 |

### 5.4 TimingControlBar 定稿

`[Write][Start][Stop][Pause][Resume]` + SL 进度 + Iter 进度 + `TriggerCount: N | r-e 握手超时指示 | DAQ running 灯` + sim/HW 徽标 + Detector 状态迷你行（t33 §3.1/§2.1）。

### 5.5 对 A/B 稿的最终修正清单（整合 t30 §6.4 + t34 §5）

| 原表述 | 定稿修正 |
|---|---|
| A 稿暂停=软暂停 scheduler 检查点 | 落点 executor L168（iteration 末）+ Detector 联动（F7） |
| A 稿时序页共享 timeline | 两时间轴分置 + 放大镜组合（t30 §7.1） |
| B 稿"暂停不做" | 双机证据（Det 已有 pause 先例）→ 做，前置 M6a |
| 两稿"sim 跑真实循环"隐含假设 | 错误——需 F4 先行 |
| 两稿均未提 invert/空格/时长行/斜坡 | F6 验收门禁 |
| 两稿均未提 HARDWARE_RISING | F1 安全红线 |
| 两稿均未提 Lock-from-Dummy | F8 后台服务占位 |

---

## 6. 对用户的决策输入（时序相关拍板项）

> 与 t8 融合稿 Q 清单衔接；t34 建议维持 5+1 题结构。

| # | 决策 | 选项 | 建议 |
|---|---|---|---|
| **U-T1**（=Q3 暂停键） | 新版是否做暂停/继续？ | A. 做（双机联动，需 Detector 配合升级 TCP #5/#6）／ B. 不做（维持 Stop）／ C. 只做 Con 侧+文档化超时约束 | **A**（前置接受 F7 双机语义设计；Det 侧已有 pause 先例） |
| **U-T2**（t34 M7 新增） | Calibrations 校准流程？ | A. 完整复活（统一协议值+恢复轮询+executor 联动）／ B. 显式降级为"管理器+存档" | 取决于 PI 是否还在用 Detektor 校准流程——**团队无人能替答，必须问用户** |
| **U-T3**（协议扩展） | 是否接受 TCP 协议扩展（#5-9：pause/resume/帧计数/refill/心跳）？ | A. 接受（双机同步升级，Detector 需改）／ B. 拒绝（保持现有协议，状态面板只做已有数据源项） | A（P1 功能的前提）；扩展时双机版本配对 |
| **U-T4**（t34 D8） | SL 的 at-will-better（exec Python）？ | A. 保留+沙箱/白名单执行 ／ B. 移除并给迁移说明 | A（用户表达力）；安全由隔离执行保障 |
| **U-T5**（sim 投资） | sim 双机模拟程度？ | A. 仅 Controller 侧真实循环（F4）／ B. +sim_detector_stub（DoExperiment.dat+TCP 模拟） | A 起步（P3 门禁），B 按需 |
| **U-T6**（数据层） | 存档改造范围？ | A. 新增 experiment_meta.json + timeline 归档（保持旧档可读，F14/F15）／ B. 维持现状 | A（可复现性）；严守"新增不改名"（F2 契约） |

---

## 7. 引用索引

| 事实/结论 | 来源 |
|---|---|
| 时间层次 6 级 + L3.5/L4 双机周期 | `study_experiment_runtime.md`（t15）+ `study_runtime_dual_machine.md`（t30）§1 |
| 触发链全图 + 单向无 ack + 4 同步点 | `timing_review_comm.md`（t31）§1/§3 + `detector_comm_protocol.md`（det3） |
| 3 层循环 + 5 检查点 + pause 点=L168 | `timing_review_engine.md`（t32）§1/§2 |
| 校准 value=1 静默忽略 | t32 §6.3 + `ControlExp_v20.py` L1459-1482 / `executor.py` L184-202 |
| DoExperiment 1.1-1.6s 延迟 | t31 §2.2 + `PyCam3_112_KJ_Le.py` L68-98/L1694-1702 |
| sim 假完成 | t15 §5.3 + t32 §6.2 + `ControlExp_v20.py` L2903-2908 |
| 一表一图一栏三显示 + P0-P2 | `timing_review_gui.md`（t33）§0/§6 |
| T1-T74 清单 + 58/100 + M1-M10 | `timing_review_audit.md`（t34）§1/§5 |
| 6 类 8 台设备 + sim 覆盖度 | `timing_review_device_data.md`（t35）§1/§4 |
| Detector 主程序机制（触发盒/暂停/采集） | `detector_main_program.md`（t24）+ `PyCam3_112_KJ_Le.py` 行号 |
| 反馈闭环（Pixel_perfect→AWG） | `detector_feedback_roi.md`（det6）§3 + `feedback.py` L42-67 |
| 暂停不对称（Det 单边） | t24 §5 + det3 §4 + t16 |
| 暂停超时未定义触发风险 | t34 R6 + `PyCam3_112_KJ_Le.py` L4023-4040 |

*本稿为只读融合汇总，未修改任何源代码。*
