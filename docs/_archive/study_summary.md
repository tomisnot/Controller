# 研读对答案汇总（Q2-Q5 + 功能完整性基准）

> 队长汇总 · 2026-08-26 · 输入 = 9 份研读文档（t15-t22）
> 状态：供用户核对理解是否正确；确认后修订 GUI 方案（A/B 稿 + 融合稿）

---

## Q2 对答案：实验运行逻辑与时间层次（t15）

**6 级时间层次**（全部文件:行号证据，详见 docs/study_experiment_runtime.md）：

```
SuperLoop（外层参数扫描，list_params_SL 嵌套进位）
  └─ SL step（SuperLoop 每步：oneSLIteration→rewrite_tasks→configInstru→configDG→execute_once）
      └─ iteration（DAQ burst 重复 nbIterations 次）
          └─ DAQ 整条序列（硬件 finite burst，400k tick ≈ 400ms @tr=1）
              └─ DAO step（µs 级：duration//time_resolution 个 DO sample）
                  └─ Schlag/PulseStreamer 序列（ns 级，1ns 分辨率）
```

**你的"小格"判断定量成立**：2µs Schlag 序列占 50µs DAO step 的 4%。

**关键澄清（纠正团队此前错误理解）**：
- 运行时**不是软件嵌套**——没有任何代码在 DAO step 内启动 PulseStreamer
- 两者靠**硬件触发并行同步**：DAQ 等 PFI6/7/0 上升沿（ControlExp L2316/2321/2332），PulseStreamer 等 HARDWARE_RISING + AUTO rearm（WindowSchlag L63-67）——AUTO rearm 使每个 DAQ 周期固定位置重放一次 ns 序列
- `are_alldevices_ready` 保证 Schlag 上传后才开跑（L1441-1443）
- 外层=DAQ µs 粗框架，内层=Schlag ns 细节

**执行流程**：Start → runExperiment（performMeasurement=True）→ thread → scheduler._run_superloop → 每步参数更新+数组重写+仪器配置+延时配置+execute_once → 内层 iteration：StartTask×3 → Arduino 'r' → 等就绪 → 轮询 IsTaskDone → StopTask×3。停止=performMeasurement=False 协作式退出。

**step/iteration**：step=表格一列（µs）→ sps_do=duration//tr、sps_ao=duration//(2tr)，末步 padding +4/+2；整条序列=一个硬件 finite burst；nbIterations=burst 重复次数。

**GUI 硬修正**：①DAO µs 编辑器与 Schlag ns 编辑器必须**分置+各自时间轴**（组合视图用"小格放大镜"）②暂停粒度=iteration 或 SL-step（step 在硬件 burst 内部，不可暂停）③**重大前置**：sim GUI 点 Start 只跑 100ms 假完成（L2903-2908），真实循环只在 verifier 无头驱动跑——新版实时进度/TTL 图必须先补"sim GUI 跑真实循环"。

---

## Q3 对答案：旧版暂停机制（t16）

**诚实结论：旧版没有名为 pause 的独立机制**（8 个 archive 线程全搜过，无 threading.Event、无 Pause 按钮、无 resume）。但有 3 种"类似暂停"行为：

| 机制 | 位置 | 行为 | 粒度 |
|---|---|---|---|
| **Stop 按钮** | ControlExp L3244 | performMeasurement=False | iteration 级（当前 iteration 结束后停，最长延迟 10-100ms） |
| **OKrestart 按钮** | L2922 | Stop + setInstruParam + setSLParameters + writeSequence + runExperiment | 改参后从当前步起点重来（"改参版 resume"） |
| **processEvents 等待** | executor L129 | are_alldevices_ready 循环中 processEvents，stop 在等待阶段立即响应 | 可中断的等待 |

**对新版 TimingControlBar 的含义**：
- pauseButton 应复刻 stopExperiment 语义（performMeasurement=False + 等待当前 iteration 完成）
- OKrestart 做不到"从精确停止点继续"（会丢数据）——新版可增强"从停止点继续"（iteration 级断点，配合 sim 真实循环）

---

## Q4 对答案：躯干/肢体架构（t18 + t17）

**SLM 已实现**（docs/study_slm_torso_limbs.md）：
- 躯干 = SLMGui（registry 状态管理 + pipeline 数据/时序 + conn_mgr）；肢体 = src/components/ 8 模块
- 解耦 = **InstallContext DI 协议** + **PANEL_SPECS 注册表**（provides/consumes，组件零硬编码依赖）
- **热更新真实可用**：reload_component 五步闭环（快照→卸载→importlib.reload→重装→恢复）+ HotReloadDialog + RELOAD_DEPENDENCIES 解决"reload 不递归刷新依赖"坑
- 崩溃隔离：SLM 是 try/except+状态条标 error；**Controller 已有更强基础**（适配器黑盒 + open_all 逐设备 try + _NullAdapter 兜底）

**对 Controller 的落地设计**：
- 躯干 = bridge 核心 + 线程引擎（scheduler/executor）+ 状态管理（registry 移植）
- 肢体 = devices/adapters + 设备面板（gui/）
- 新增：**LimbSpec 数据驱动注册表**（替代 core.py L723-810 硬编码 import 列表）+ **reload_limb 热加载**（三大坑：模块缓存/引用持有/UI 两阶段重建）+ **线程引擎 fail-safe**（设备错误→状态标记，不传播崩溃）
- 已有 7 项基础 vs 新增 6 项（注册表/热更新/fail-safe 为 P1）

**Instruments 动态添加包容**（t17）：旧版 paramInstru 缓冲 + ComboInstru 59 类型下拉 + OK 写入。新版用 **Devices 表格包容**：方案 B（双击开面板 + 页顶"添加仪器"按钮，与现有 DevicePanel 双击机制兼容）。

---

## Q5 对答案：电极（t17）

- 旧版电极排布：Vx/Vy/Vz + V1-8offset 在 ComboInstru 下拉混合，configInstru 顺序 Vx→Vy→Vz→V1-8offset
- **Vx/Vy/Vz 双身份冲突实锤**：Vx→V100 与 V5offset→V100 撞车（同一物理设备两个写入路径）——新版必须隔离为两套独立设备（AWG_Vx/Vy/Vz 静电偏置 vs Vijk 电极矩阵）
- **按你的指示：电极维持旧版**——新版其他部分完成后再处理电极页

---

## 荒废页确认（t22）：Calibrations 是第 8 页

- DAO/DelayGen/Instruments/Loops/AWG/VSG/Schlag 全部有效（sim 注释是 t2 安全改造）
- **Calibrations = 半荒废**：CalibrationThread 创建被注释（L836-837）、sim 下 _NULL（L971）、executor L184-202 只做 performMeasurement=False 不驱动校准 UI、协议值 1 vs 2/3/4 不一致
- 需决策：**完整复活**（统一协议值）vs **显式降级为文件夹管理器**

---

## 7 页功能完整性基准（新版验收勾选清单）

| 页 | 功能点 | 文档 | 高危易漏项 |
|---|---|---|---|
| DAO Control | F1-F12 | legacy_page_dao_delaygen.md | **invert 复选框**、AO 斜坡绘制（非阶跃）、空格批量操作、时长行第 3 行、get_task_changes 增量重配 |
| Delay Generator | D1-D10 | 同上 | **16 路双沿+参考链**、add offset、预览图（P2-5 必做） |
| Instruments | F1-F7 | legacy_page_instruments_loops.md | 动态添加工作流、Rydberg 废弃项、Addressing FRE 未 dispatch |
| Loops | F1-F10 | 同上 | **Dummy Lock 信息栏**（A/B 稿均漏）、**Despacito ramp=True**（oneSLIteration 必须保留）、**at will better exec() 安全风险** |
| AWG | 14+12 点 | legacy_page_awg_vsg.md | **Lock from Dummy + SuperLoop 联动**（两稿均漏）、dynamic waveform module import、Amplitude Feedback 闭环 |
| VSG | 12 点 | 同上 | .wv 格式、双路径通信、三型号兼容 |
| Schlag | 多组 | legacy_page_schlag_calib.md | **HARDWARE_RISING 外部触发**（两稿均漏）、链式边沿引用、Lock from Dummy 外部锁频 |

**通用语义修正**（t20）：所有参数页都是"编辑即写内存 + 显式触发下发"——SLM 黄绿移植必须把"提交"重新定义为"下发"，否则绿=已写内存但硬件未生效。

---

## 下一步

1. 用户核对以上答案
2. 按 Q1-Q5 指示 + 功能完整性基准修订方案（A 稿修正项已列：暂停粒度/波形组件/实施清单/Calibrations 决策）
3. 实施从 Layer1 起步（registry 移植 + DevicePanel 行内编辑 + "sim GUI 跑真实循环"前置）
