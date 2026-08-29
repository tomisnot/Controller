# Detector 功能与运转逻辑调查清单（相机联动为核心）

> 任务：t102（D5）｜性质：**只读调查 + 调查清单文档**（未改任何 Detector 代码）
> 产出位置：因执行沙箱仅覆盖 Controller 工作区，本文落在 Controller/docs/——
> **需复制到 Detector/docs/detector_operation_inventory.md**（队长/委托方执行）。
> 定位：清理后梳理 Detector 项目"功能与运转逻辑，尤其是相机和其他设备如何联动"，
> 供 GUI/双机改造前吃透 Detector 侧。
> 依据：PyCam3_112_KJ_Le.py（4469 行主程序）+ AndorCamera/ + Refiller/ + ROIfinder
> （legacy/ROIfinder_old/ROIfinder_v17_Le.py）+ TheImagingSourceCamera_273/ +
> Controller/docs/detector_*.md（t24/t25/t27/t28/t30 研读）+ timing_device_trigger_chain.md。
> 全部论断标注 `文件:行号`（PyCam3 = PyCam3_112_KJ_Le.py；RF = Refiller_v17_Cheng.py）。

---

## 一、一页总览（相机联动为核心）

```
Controller ──'r'(串口)──► 同步 Arduino ──TTL pin6──► Detector 触发盒（Arduino 固件）
                                                       │ 收到 'r' 上升沿 → Serial 'r'（L2183）
Detector 主循环 ──读 'r'（L4035-4040）── flushInput（L4039）
   ──写 'e'（L4047）──► pin12 ──► NI PFI ──► DAQ burst 播放
   ──► NI 相机触发线 ──► 触发盒 interrupt0（L2173 NIinterrupt → cameraToFire）
   ──► iXon ARM（interrupt1 L2174 → cameraArmed）
   ──► tryTriggerCamera（L2143-2154）：双条件满足 → pin13 1ms HIGH
   ──► iXon 外部触发曝光（SetTriggerMode(1) L2247；曝光 exposure_sequence=0.020s L661/L4135）
   ──► waitForExperimentalFrames（L4050）→ grabAllExperimentalFrames（L4081）
   ──► 每 plane roiFinder.analyseExperimentalFrames（L4087）
   ──► 原子检测 → Refiller 填充（L3828/L3898/L3925-3926）或 SLM assemble（L3847-3855）
   ──► 结果写数据文件（L4106）+ 反馈/等化辅助
   ──► 等下一 'r'（L4035）——双机按周期重同步
```

---

## 二、主程序结构与生命周期（PyCam3_112_KJ_Le.py）

### 2.1 类结构

| 类 | 行号 | 职责 |
|---|---|---|
| `AnaconThread(QThread)` | L68 | 原子数/分析辅助线程 |
| `ExternalComCondetrol(QThread)` | L101 | 与 Controller 的外部通信线程（TCP 10025/10013） |
| `ResetThread(QThread)` | L205 | 复位函数包装（软复位相机等） |
| `AlarmWindow(QDialog)` | L220 | 报警窗口（超时/异常提示） |
| `LineEditWithPrecision(QLineEdit)` | L242 | 高精度数值输入框 |
| `CalibrationThread(QThread)` | L262 | 校准流程线程 |
| `RealTimePlot(QMainWindow)` | L360 | 实时绘图窗口（MOT 优化用） |
| `MOT_optimization_Thread(QThread)` | L434 | MOT 优化线程 |
| `CameraThread(QThread)` | L543 | **相机采集线程**：`keepAcquiringImages`（L567）视频帧轮询（L568-592）+ 实验帧转发（L594-597） |
| `PyCam(QMainWindow)` | L605 | **主窗口**：装配全部模块（refiller/roiFinder/optotune/camera），驱动实验流程 |

### 2.2 实验生命周期（'r' 触发 → 实验 → 采集 → 分析 → 'e' 应答 → 等下一 'r'）

```
frameAcquired（L4127，相机帧到达主回调）：
  ① SetExposureTime(exposure_sequence)（L4135）——切实验序列模式
  ② cameraThread.video_running=False（L4136-4137）
  ③ optotune 下一 plane 准备（L4141-4148，已注释）
  ④ flushOutput（L4165）——清串口保同步
  ⑤ triggerExperimentChkbx → sendInfoArduino_MOT('exp')（L4168-4169，MOT 相机实验态）
  ⑥ latestVideoIndex = doExperiment(...)（L4172）

doExperiment（L3979）：
  ① VCO on（L3997，Refiller 高压使能）
  ② 等 'r'（L4035-4040，超时 between_loop_addTime；收到后 flushInput 清缓冲）——**双机握手**
  ③ 写 'e'（L4047）——**NI 触发权在 Detector**
  ④ waitForExperimentalFrames（L4050）——等相机帧数到齐（超时则重置相机 L4065-4068）
  ⑤ grabAllExperimentalFrames（L4081）——抓全部实验帧 + 组图
  ⑥ 每 plane roiFinder.analyseExperimentalFrames（L4087-4096）——原子检测
  ⑦ mode=='SLM assemble' → refiller.pleaseRefillSLM('sequence end')（L4099-4102）
  ⑧ roiFinder.appendResultToDataFile（L4106）——结果写数据文件
  ⑨ updateSuperloop（L4121）——Detector 侧 SL 计数
```

---

## 三、相机联动（核心）

### 3.1 iXon 原子相机（AndorCamera/Andor_iXon_Ultra_Cheng.py，AndorIdus 类 L42）

| 功能 | 行号 | 说明 |
|---|---|---|
| `SetExposureTime` | Andor L429 | DLL 调用，曝光时长（实验序列 0.020s，PyCam3 L661） |
| `SetTriggerMode(1)` | Andor L540 / PyCam3 L2247 | **外部触发模式**（iXon 外部触发曝光） |
| `GetNumberNewImages` | Andor L558 | 新帧索引查询（视频轮询 + 实验等待帧用） |
| `GetImages` | Andor L643 | 帧数据拉取 |
| `StartAcquisition` | Andor L928 | 开始采集 |

**曝光窗口 vs DAQ burst**：iXon 曝光（exposure_sequence=20ms）发生在 DAQ burst 播放期间——
触发盒 pin13 1ms（L2150-2152）在 NI 相机触发线（interrupt0）与 iXon ARM（interrupt1）双条件
满足时发出；**相机曝光与 DAQ burst 硬件同步**（t30 L3.5 层）。

### 3.2 MOT 相机（TheImagingSourceCamera_273/）

- TIS DMK 33GX273 光强/陷阱相机（SDK 封装 IC_* + trapCamera_v2.py；主程序 trapCamera_v14_Test.py）
- Detector 实验中的角色：`sendInfoArduino_MOT('exp')`（PyCam3 L4169）通知 MOT 相机实验态；
  MOT 优化线程（L434）用 RealTimePlot（L360）实时显示——**辅助对准/光强监视，非主采集路径**

### 3.3 相机↔实验时序同步

- 每 iteration：'r'→'e'→DAQ burst→相机触发线→pin13→iXon 曝光→帧到达（frameAcquired）→分析
- **Detector 掌握最终触发权**（'e' 由 Detector 发，L4047）；相机曝光窗口 = DAQ burst 内部（t30）

---

## 四、与其他设备联动

| 设备 | 联动点 | 行号 |
|---|---|---|
| **同步 Arduino**（触发盒固件） | pin6 输入 synchro（Controller TTL）→ 上升沿 Serial 'r'；写 'e'→pin12→NI；interrupt0/1→pin13 | PyCam3 L2134-2189（固件段） |
| **Refiller**（Refiller_v17_Cheng.py，类 L59） | 4 模式（do nothing/fill arbitrary/benchmarking/SLM assemble，L165-168）；实验后原子检测 → pleaseRefill（L3898）/ startRefilling 双 Arduino（L3925-3926）/ SLM assemble（L3847-3855）；VCO 使能（L3997/L3944）；movesToArduino（L429） | PyCam3 + RF |
| **ROIfinder**（ROIfinder_v17_Le.py，类 L123） | analyseExperimentalFrames（L2391）/ getAtomsPresenceFromInitialImage（L2299）/ getAtomsPresenceFromVideo / appendResultToDataFile（L2494）/ updateROITraces / update_diff_image | 原子检测+ROI 荧光统计 |
| **Optotune**（Optotune/） | 多平面扫描（nb_planes）；plane 切换准备（PyCam3 L4141-4148） | 3D 电极/寻址平面 |
| **equalization**（强度均衡） | Equalization_intensity_thread（ROIfinder L68）；阈值均值（PyCam3 L2997 threshold_avg_length） | 光强波动补偿 |
| **feedback**（photoDiode/ROI 反馈→Controller 写回） | 见 Controller/docs/detector_feedback_roi.md（t28：measureIntensity/autoFeedbackIntensity，Pixel_perfect 侧） | 寻址强度闭环 |

---

## 五、双机链路（与 Controller）

| 通道 | 机制 | 行号/来源 |
|---|---|---|
| **串口 'r'/'e' 握手** | Controller 写 'r' → 同步 Arduino → 触发盒 → Serial 'r' → Detector 读（L4035-4040）→ 写 'e'（L4047）→ pin12 → NI PFI | 本节 + t30 |
| **TCP 10025/10013** | ExternalComCondetrol 线程（L101）；Controller↔Det 双向 socket（消息 1/2/3/4：校准加载/完成/停止） | t25 detector_comm_protocol.md |
| **InfoExchange 共享盘** | InfoCounter1.dat（L1909 '//CONTROLLER//Controller_Share//InfoExchange//'）；TalkToCondeTrol.dat / expParams 等 | t25/t39 |
| **暂停/校准** | pauseExperimentChkbx（每帧实验后阻塞）；校准请求（TalkToCondeTrol.dat） | t25/t30 |

---

## 六、数据流

```
iXon 采集（外部触发）→ CameraThread 轮询 GetNumberNewImages → frameAcquired
  → grabAllExperimentalFrames 组图（np_image_initial/assembled_n/recapture/reference/video_frame 各列表）
  → 每 plane roiFinder.analyseExperimentalFrames（原子检测+荧光统计）
  → 原子存在 → Refiller 填充决策（selectedTrap_list L3839）
  → appendResultToDataFile（experimentDirectory 数据文件 L4106）
  → ROI/等化辅助（updateROITraces/update_diff_image/equalization）
  → 反馈写回 Controller（feedback 路径，t28）
```

---

## 七、缺口/待确认

1. **MOT 相机实验路径**：`sendInfoArduino_MOT('exp')` 后的 MOT 相机侧处理细节未逐行核实
   （trapCamera_v14_Test.py 的 'exp' 消息消费点）——待确认
2. **equalization 具体触发点**：threshold_avg_length 设置（L2997）与均衡线程调用点未穷举
3. **反馈写回精确路径**：PyCam3 内 feedback 写回 Controller 的调用点未在本文件逐行定位
   （t28 已在 Pixel_perfect 侧核实 measureIntensity/autoFeedbackIntensity）
4. **Optotune plane 切换**：L4141-4148 已注释（2025-10-07 阮乐）——当前实际 plane 切换机制
   待确认（optotune_fluo.opto_planes 手动/自动）
5. **expParams 契约**：InfoExchange expParams 读写细节（Controller 侧 configInstru 相关）
   见 t39/t34，Detector 侧消费点待补

---

## 八、自检断言

- ✅ 主程序结构与生命周期（§2：类表 + 'r'→'e' 循环行号证据）
- ✅ 相机联动核心（§3：iXon 触发/曝光行号 + MOT 相机 + 曝光 vs burst 同步）
- ✅ Arduino/Refiller/ROIfinder/equalization/feedback（§4 表）
- ✅ 双机链路（§5：串口/TCP/InfoExchange/暂停校准）
- ✅ 数据流（§6 全链路）
- ⚠️ 缺口 5 项（§7，待后续任务确认）

*本文档仅供读取，未改任何 Detector 代码。*
