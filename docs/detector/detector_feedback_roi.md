# Detector Pixel_perfect 反馈与 ROIfinder 研读（t28）

> 任务：t28（det6）——研读 Detector 的实时反馈（Pixel_perfect）与 ROI 识别（ROIfinder）模块
> 研读人：chenlab-flash2-v2（设备参数分析师）
> 研读对象：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector`
> 状态：只读研读，未改任何代码
> 关联：Controller 侧 `main/ControlExp_v20.py` L1485-1502、`experiment/feedback.py`、`devices/awg/*addressing*.py`

---

## 0. 结论速览（TL;DR）

1. **Pixel_perfect = Detector 侧振幅/位置自动反馈工具**：用示波器（LeCroy）测 addressing 光束强度（PD 电压）→ 计算校正系数 → **经 TCP socket（10.117.48.32:10085）发给 CondeTrol（Controller）** → Controller 存为 `coeff_feedback_amplitude_*` 变量 → 实验线程（executor 迭代末）经 `FeedbackLoop` 触发 AWG `updateAmplitudeAWG()` 应用系数。
2. **反馈消息格式**：`"feedbackAmplitudeAddressingAWG" + str(value)`（全局 addressing）/ `"feedbackAmplitudesingleAddressingAWG" + str(value)`（单点 addressing），字符串前缀匹配（ControlExp L1487/L1495）。
3. **ROIfinder = Detector 侧 ROI 自动识别**：荧光差分图（前后帧差）→ fake ROI 网格内找最亮像素 → 阈值对比度 0.5 聚类 → 5×5 ROI 保存 `rois.dat`；选中陷阱存 `selected_trap.npy`。
4. **反馈闭环完整链路**：Detector 示波器测 PD → Pixel_perfect 计算系数 → TCP → Controller 存 flag → executor 迭代末 `FeedbackLoop.check_and_apply()` → emit 信号 → GUI `updateAmplitudeAddressingAWG()` → AWG `C1:WVDT AMPL` 写新波形（含 1.0/0.35 安全限幅）。
5. **版本链**：Pixel_perfect v1→v12（v12 新增 Take reference）；ROIfinder v9_3D→v18_wt（3D 陷阱、equalization socket 线程）。测试版/conflicted 副本可清（§4）。
6. **对 GUI 方案的含义**：新版 GUI 的 "Amplitude Feedback 闭环" 在 Detector 侧已存在（Pixel_perfect 独立程序），Controller 侧只需保留 `FeedbackLoop` + AWG `updateAmplitudeAWG` 两个消费点——GUI 需提供"反馈状态显示 + 系数显示 + 手动触发"面板。

---

## 1. Pixel_perfect 功能（实时荧光/强度反馈）

### 1.1 程序定位（Pixel_perfect_v12_RM.py L7-8）

```
Program allowing the alignement of trap and addressing beams by comparing positions on back cameras.
主窗口控制测量与 SLM 光栅反馈 + 两个后相机窗口（addressing 相机 + trap 相机）
```

- 主窗口：`PixelPerfectGui`（L409）——自动反馈控制、参考文件管理、示波器测量
- 相机窗口：`Pixel_perfect_addressing_v4.CameraGui`（L426）、`Pixel_perfect_trap_v3.CameraGui`（L427）——位置反馈（ROI 拟合）
- 示波器：`LecroyScope`（L28-29，IP 10.117.48.152）——强度测量

### 1.2 与 Controller 的联动消息（重点）

**三类外部通信线程**（均为 TCP socket 双通道）：

| 线程 | 对端 | receiver | sender | 消息 |
|---|---|---|---|---|
| `ExternalComSLMTraps`（L99） | SLM Traps 程序 | 10.117.50.241:10050 | 10.117.48.201:10055 | `addGratings+hor,ver`（L1342） |
| `ExternalComSLMAddressing`（L约200） | SLM Addressing 程序 | — | — | 位置反馈 |
| `ExternalComCondetrol`（L302） | **CondeTrol（Controller）** | 10.117.50.241:**10080**（收） | 10.117.48.32:**10085**（发） | **振幅反馈** |

**发送机制**（ExternalComCondetrol.send_message L359-372）：消息按 4080 字符切片发送（`sliced` 后缀标记非尾包，接收端拼接，L384-390）——协议与 Controller 端 `messageFromDetektorReceived` 兼容。

### 1.3 振幅反馈计算（autoFeedbackIntensity L913-955）

```
measureIntensity()（L823-855）：
  示波器 C1 通道取波形 → 取 >0.8*max 的点均值 = measured_intensity_V
  有效性校验（L834-850）：
    - 有效点 < MIN_PTS_FOR_FEEDBACK(100) → 无效
    - 强度 < 0.2*VPDtarget 或 > 2.0*VPDtarget → 无效
    - 饱和点 > MAX_FOR_DETECT_SATURATION(50) → 无效
    - 波形与上次相同（scope 未更新）→ 无效

saveIntensity()（L858-862）：存 addressing_intensity_PD_<time>.dat

校正系数（L922-942）：
  calculated_new_VAWG = arcsin(sqrt(V_meas/VPDmax)) / (π/2 * VAWGmax)
  calculated_target_VAWG = arcsin(sqrt(VPDtarget/VPDmax)) / (π/2 * VAWGmax)
  value = 1 / (((calculated_new - calculated_target) * gain + calculated_target) / calculated_target)

发送（L945-951）：
  if performFeedbackIntensity and isMeasurementValid:
    if comboBoxFeedback == "Global addressing":
      writeToCondetrolSignal.emit("feedbackAmplitudeAddressingAWG" + str(value))
    elif comboBoxFeedback == "Single addressing":
      writeToCondetrolSignal.emit("feedbackAmplitudesingleAddressingAWG" + str(value))
```

- 定时器：`autoFeedbackTimerIntensity`，间隔可配（分钟级，L892-898）
- 安全限幅：`value` 不超过 VAWGmax（L925/L934）
- v12 新增：`Take reference` 按钮（L10/L959-964）——保存当前相机位置为参考

### 1.4 位置反馈（trap/addressing 相机）

- `triggerFitRecords()`（L约1359-1383）：在 trap 相机与 addressing 相机各取当前记录文件
- `center_hor/ver_shift` 计算（L1287-1328）：参考文件 vs 当前文件中心偏移均值 → `gratingShift_hor/ver`（带标定系数 9.5/10、9.6/10）
- 发送：`writeToSLMTrapsSignal.emit("addGratings"+str(shift_hor)+','+str(shift_ver))`（L1342）→ SLM 程序加光栅

---

## 2. ROIfinder 功能（ROI 自动识别）

### 2.1 程序定位（ROIfinder_v17_Le.py L7-9）

```
In this module, we take care of the ROIs (Region Of Interest)
It is a zone of a few pixel of the camera where fluorescence of a single atom is imaged.
```

- 单原子荧光成像区域（ROI）= 相机上几像素的小区域
- `nb_planes = 3`（L157）：3D 陷阱用 3 个平面（z 层）

### 2.2 ROI 自动识别算法（find_rois L529-583）

```
1. removeROI() + 清空 rois
2. 对每个 fake_roi（粗网格）：
   a. 取该平面差分均值图 np_image_diff_avg_list[Z]
   b. 在 fake_roi 邻域内找最亮像素（getMaximumPosition_2D）
   c. 以最亮像素为中心取 5×5（ROI_WIDTH=5）小窗
   d. contrast = (roi - min)/(max - min)，取 contrast > 0.5 的像素为原子信号（阈值聚类）
   e. 标记像素（×10 max 强化显示）→ addROI（5×5, z_plane）
3. saveROIs(filename='rois.dat')
```

- **阈值/聚类**：差分图（当前帧 − 参考帧）→ 最亮像素定位 → 对比度 >0.5 聚类
- **fake ROI 粗定位**：`FAKE_ROI_WIDTH = 5`（v17，L37）；v9_3D 为 4（L29）
- **3D 版本差异**（v9_3D）：`nb_planes=3` 三维陷阱，ROI 带 z_plane 索引（v17 L576）；v9_3D 用 `scipy.ndimage.measurements.label`（旧），v17/v18 用 `scipy.ndimage.label`（新）

### 2.3 输出文件

| 文件 | 内容 | 位置 |
|---|---|---|
| `rois.dat` | ROI 位置：#Index X Z Xwidth Zwidth plane + pixel_list | saveROIs L1557-1580（find_rois 自动存 L583） |
| `selected_trap.npy` | 选中陷阱布尔列表 | saveSelected L822-823 / loadSelected L825-831 |
| `selected_rois.dat`（saveSelectedROIs） | 选中 ROI 索引 | L1582-1592 |
| `file_intensity.dat` | 均衡强度（写入 Detector_Share/Exchange_SLM） | L1067/L1370 |
| ROI 荧光均值数据 | `saveAllROIMeanFlData(folder)`（连续保存） | L1695 |

- 交换目录：`D:\Detector_Share\Exchange_SLM\message.txt`（指令）/ `file_intensity.dat`（强度）——Detector 与 Controller/SLM 共享文件夹协议

### 2.4 阈值计算（analyseFluorescenceSignal_oneROI L2194-2266）

```
cutted_meanFL_list = roi.meanFl_list[-threshold_avg_length:]
阈值 = min 与 max 的均值（L2226-2227）
更新阈值（L2240-2266）：信号足够则重估，否则沿用上一阈值或手动 spinbox 值
```

- `threshold_list` 记录每帧阈值（长度 200，L718）

### 2.5 v18_wt 新增（ROIfinder_v18_wt.py）

- `import socket, struct`（L34-35）+ **socket 服务线程**（L91-108）——equalization 启动时创建 socket server 监听 SLM 连接（L931 "启动equal — 创建 socket 线程，监听 SLM 连接"）
- 其余结构同 v17_Le（ROI 识别/均衡/强度测量框架一致）

---

## 3. 反馈闭环：Pixel_perfect → Controller → AWG 完整链路

### 3.1 链路图（Detector 侧 + Controller 侧）

```
[Detector 侧]                               [Controller 侧]
LeCroy 示波器 C1 测 PD 强度                    main/ControlExp_v20.py
  ↓                                             L1485-1502 messageFromPixelPerfectReceived
PixelPerfectGui.autoFeedbackIntensity()         L1487: message[:30]=="feedbackAmplitudeAddressingAWG"
  L945-951: 计算校正系数 value                      → coeff_feedback_amplitude_addressing_PhotoDiode = float(message[30:])
  ↓ writeToCondetrolSignal.emit(...)               → bool_..._PhotoDiode = True
ExternalComCondetrol.send_message()            （L1489-1490）
  L359-372: TCP 切片发送 10.117.48.32:10085     L1495: "feedbackAmplitudesingleAddressingAWG"
                                                    → coeff_..._singleaddressing_PhotoDiode
                                                    → bool_..._singleaddressing_PhotoDiode = True

  下一实验迭代执行到 executor.execute_once() 末尾：
    experiment/feedback.py FeedbackLoop.check_and_apply()（L42-67）
      L56: if bool_feedback_amplitude_addressing_PhotoDiode:
              coeff = coeff_feedback_amplitude_addressing_PhotoDiode
              emit_amp()  → updateAmplitudeAddressingAWG_signal.emit()
              bool = False（复位）
      L63: 同 singleaddressing 路 → updateAmplitudesingleAddressingAWG_signal.emit()

  ControlExp_v20 L1094-1101:
    updateAmplitudeAddressingAWG → awgWindow_addressing.AWG_window_1.updateAmplitudeAWG()
    updateAmplitudesingleAddressingAWG → awgWindow_singleAddressing.AWG_window_1.updateAmplitudeAWG()

  devices/awg/newAWG_control_AOM_addressing_Le_1.py L848-872 updateAmplitudeAWG():
    coeff_recalculated = coeff_feedback_amplitude_addressing_PhotoDiode
    amplitude_AWG = 2 * min(args['amplitude'] * coeff, 1.0)   # 安全限幅
    args['amplitude'] = amplitude_AWG / 2
    更新 GUI 文本框 → visa 写 "C1:WVDT AMPL,{amp},WAVEDATA,{data}"（L867）
    bool = False；is_ready 复位 True（L853/L872）
```

### 3.2 关键点

1. **反馈不是立即生效，而是在下一实验迭代末应用**——`bool` flag 由 executor 迭代循环消费（feedback.py L42-67，D3 设计 docs/engine_feedback_d1.md）。
2. **sim 模式 stub**：feedback.py L49-51 `if self.sim_mode: return`——sim 下 coeff=1.0/bool=False 完全不触发（sim/feedback_smoke.py 验证）。
3. **安全限幅**：addressing AWG 限 1.0（Le_1 L857），singleAddressing 限 0.35（newAWG_control_singleAddressing_Cheng.py L878）——防烧 RF 放大器。
4. **旧版 archive 线程**（ThreadRunExperiment11-15）：直接在循环里检查 bool 并调 updateAmplitudeAWG（L1057-1063 等）——新版已重构为 FeedbackLoop 统一消费。

---

## 4. 版本链与可清理文件

### 4.1 Pixel_perfect 版本演进

| 版本 | 说明 | 可清? |
|---|---|---|
| v1 | 初版 | 可清 |
| v2-v5 | 迭代（v5 有 GE/BG 变体） | 可清 |
| v6-v9 | 迭代（v7/v8/v9 有 BG/GB/GBBG 变体） | 可清 |
| v10 | 迭代 | 可清 |
| v11 | GB 变体 + not_working 版 | 可清（not_working 明确废弃） |
| **v12_RM / v12_ROM** | **最新**（v12 新增 Take reference，RM/Rom 双人变体） | **保留**（RM 有 v12 注释 L10） |
| v12.py | 基础版 | 保留或清（被 RM/ROM 取代） |
| Pixel_perfect_addressing/trap/plot v1-v4 | 相机/绘图辅助模块 | 保留最新（addressing_v4/trap_v3/plot_v2 被 v12 import） |

### 4.2 ROIfinder 版本演进

| 版本 | 说明 | 可清? |
|---|---|---|
| v9_3D + 变体（2ndcycle/PS/histo/GB/equal 等 16 个文件） | 3D 陷阱早期探索 | **测试版可清**（保留 v9_3D 主文件作 3D 基线） |
| v10-v14 | 迭代（v13 有 BG/GB test 变体） | 可清 |
| v15 / v15_Cheng | 迭代 | 可清 |
| v16 / v16_Le | 迭代 | 可清 |
| **v17_Le** | 较新（Le 变体） | 保留 |
| **v18_wt** | **最新**（wt 变体，加 socket equal 线程） | **保留** |

### 4.3 清理建议（原则：只留每个功能线的最新版）

1. Pixel_perfect：保留 v12_RM + v12_ROM（双人线），清 v1-v11 全部 + 所有 conflicted copy + v12.py（如被替代）。
2. ROIfinder：保留 v17_Le + v18_wt，清 v10-v16；v9_3D 系列 16 个测试变体可清，保留 v9_3D.py 本体（3D 基线）+ 最新 2ndcycle 变体（如仍在使用，需用户确认）。
3. 所有 `(conflicted copy ...)` 文件可清（git 冲突残留）。

---

## 5. 对 GUI 方案的含义（Amplitude Feedback 闭环）

### 5.1 现状：闭环在 Detector 侧独立运行，Controller 侧只消费

- **Detector 侧**：Pixel_perfect 是独立 GUI 程序（不在 Controller 内），用户需单独启动；示波器测量 + 系数计算 + TCP 发送全在 Detector 机器。
- **Controller 侧**：仅 3 个消费点——`messageFromPixelPerfectReceived`（收系数）、`FeedbackLoop.check_and_apply`（迭代末应用）、AWG `updateAmplitudeAWG`（写波形）。
- **无 GUI 可视化**：当前 Controller 无任何反馈闭环的显示/控制面板（系数变化只有 print）。

### 5.2 新版 GUI 需提供的（旧版功能基准"高危项"对应）

1. **反馈状态显示面板**（建议放总览页或 Addressing/AWG 设备面板）：
   - 当前校正系数 `coeff_feedback_amplitude_addressing/singleaddressing_PhotoDiode` 实时显示（读 ExpControl 变量或 bridge 状态）；
   - `bool_..._PhotoDiode` 标志 → "反馈待应用/已应用" 状态灯；
   - 上次反馈时间戳/系数值（可从 command_log 或新增信号）。
2. **手动触发按钮**（可选）：`updateAmplitudeAddressingAWG()` 手动执行一次（现有方法可复用）。
3. **消息留痕**：`messageFromPixelPerfectReceived` 收到的消息应进统一命令日志（现仅 print L1486）。
4. **sim 模式**：FeedbackLoop 已是 stub（no-op）——新版 GUI 在 sim 下显示"反馈数据源不可用（HW-ONLY）"即可。
5. **协议文档化**：TCP 端口（10080/10085）、消息格式（`feedbackAmplitude*`+value）、切片协议（4080/sliced）——新版如需改走 bridge 层需保留兼容。

### 5.3 架构建议（结合 t18 躯干/肢体）

- 反馈闭环是**跨机器**的（Detector↔Controller），不属于 GUI 躯干；但**系数状态**（coeff/bool）应进 Controller 状态管理（已是 ExpControl 属性，可考虑并入 DeviceStatus）。
- AWG 幅度更新是**肢体动作**（设备适配器级）——新版应抽象为 `awg_adapter.update_amplitude(coeff)` 走 bridge（当前是 GUI 直连 visa L865-868，可黑盒化）。
- GUI 只需"反馈面板"消费状态 + 触发动作，不实现 Detector 侧计算（保持 Pixel_perfect 独立）。

---

## 参考文件索引

| 文件 | 关键行号 |
|---|---|
| `Detector\Pixel_perfect_v12_RM.py` | L7-8（定位）、L28-29（示波器）、L64-65（反馈安全阈值）、L99-150（ExternalComSLMTraps）、L302-401（ExternalComCondetrol TCP）、L409-427（主窗口+相机）、L605-617（自动反馈 UI）、L820-855（measureIntensity）、L858-862（saveIntensity）、L866-898（自动反馈定时器）、L913-955（autoFeedbackIntensity 计算+发送）、L959-964（Take reference v12）、L1282-1328（位置偏移计算）、L1342（addGratings 发送） |
| `Detector\Pixel_perfect_v12_ROM.py` | 同 RM（无 Take reference 注释，双人线） |
| `Detector\Pixel_perfect_addressing_v4.py` / `trap_v3.py` / `plot_v2.py` | 相机与绘图辅助（被 v12 import L43-45） |
| `Detector\ROIfinder_v17_Le.py` | L7-9（定位）、L37-38（ROI 尺寸）、L42-45（交换目录）、L123-142（ROIfinder 类）、L157（nb_planes=3）、L529-583（find_rois 算法）、L1554-1580（saveROIs）、L1582-1592（saveSelectedROIs）、L1594-1631（loadROIs）、L2194-2266（阈值计算）、L822-831（selected_trap.npy）、L1067/L1370（file_intensity.dat） |
| `Detector\ROIfinder_v18_wt.py` | L34-35（socket/struct）、L91-108（socket server）、L931（equal 启动 socket 线程） |
| `Detector\ROIfinder_v9_3D.py` | L29-31（FAKE_ROI_WIDTH=4/ROI_WIDTH=3/TRAP_FILE 9x9）、L53（QtGui 旧版） |
| `Detector\addressing_Camera_v0.py` | L1-29（版本注释：v2 插值函数/v4 3D）、L47（IC_ImagingControl 相机库）、L57-60（Optotune/3D 模块） |
| `Controller\main\ControlExp_v20.py` | L849-853（coeff/bool 初始化）、L1094-1101（updateAmplitude*AWG）、L1485-1502（messageFromPixelPerfectReceived） |
| `Controller\experiment\feedback.py` | 全文（FeedbackLoop L17-67，D3） |
| `Controller\devices\awg\newAWG_control_AOM_addressing_Le_1.py` | L848-872（updateAmplitudeAWG：限幅+visa 写波形） |
| `Controller\devices\awg\newAWG_control_singleAddressing_Cheng.py` | L869-891（singleAddressing 限幅 0.35） |
| `Controller\sim\feedback_smoke.py` | 全文（sim stub 验证） |
| `Controller\experiment\archive\ThreadRunExperiment11-15*.py` | L1057-1063 等（旧版循环内反馈消费） |

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t28 Detector Pixel_perfect 反馈与 ROIfinder 研读） |
