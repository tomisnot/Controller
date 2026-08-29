# E1 相机子系统调查（iXon / MOT / 触发同步）

> 任务：t103（E1）｜性质：**只读调查 + 调查报告**（未改任何 Detector 代码）
> 基础：docs/detector_operation_inventory.md（t102）+ detector_*.md（t24-t30）+
> detector_intensity_camera.md（t27）+ camera_sdk_inventory/camera_app_inventory/
> camera_overview.md（t94-t97）
> 主文件：PyCam3_112_KJ_Le.py（4469 行）+ AndorCamera/Andor_iXon_Ultra_Cheng.py
> 全部论断标注 `文件:行号`（PyCam3 = PyCam3_112_KJ_Le.py；Andor = Andor_iXon_Ultra_Cheng.py）。

---

## 一、iXon 原子相机：SDK 调用链

### 1.1 初始化/配置链（PyCam3 L2236-2285）

```
SetTemperature（L2237）→ SetShutterEx(1,1,50,50,1)（L2238，快门开/关+延时）→ CoolerON（L2239）
→ SetReadMode(4) Image mode（L2242）→ SetFrameTransferMode(0)（L2243，非 FT）
→ SetAcquisitionMode(5) Run-till-abort（L2246）
→ SetTriggerMode(1) External（L2247）★外部触发
→ SetKineticCycleTime(0)（L2248）
→ EMCCD 分支：SetOutputAmplifier/SetPreAmpGain(2)/SetHSSpeed(0)/SetEMCCDGain（L2252-2261）
→ SetExposureTime(exposure_video)（L2265，视频曝光）
→ SetImage(hbin/vbin/hstart/hend/vstart/vend)（L2267-2274，ROI）
→ SetCameraLinkMode(1)（L2282）→ startVideo()（L2285）→ getTemperature（L2288）
```

SDK 封装（AndorIdus 类 Andor L42）：
| 方法 | 行号 | 说明 |
|---|---|---|
| `SetExposureTime` | Andor L429 | c_float DLL 调用 |
| `SetTriggerMode(mode)` | Andor L540 | 外部触发（1） |
| `GetNumberNewImages` | Andor L558 | 新帧索引（first,last） |
| `GetImages` | Andor L643 | 帧数据拉取（imageArray, first, last） |
| `StartAcquisition` | Andor L928 | 开始采集（Run-till-abort 常驻采集） |
| `WaitForAcquisition` | PyCam3 L3636 | 实验前等相机就绪 |

### 1.2 采集模式（Run-till-abort 常驻）

- `startVideo`（L2307）：开 MOT 串口（L2310）→ 开 Refiller 双 Arduino（L2317-2318）→
  Optotune×3 connect（L2324-2336）→ **StartAcquisition()**（L2338）——视频常驻采集开始
- `CameraThread.keepAcquiringImages`（L567-600）：视频模式轮询 GetNumberNewImages →
  GetImages → 显示帧（L568-592）；实验模式转发帧（L594-597）
- 实验时 `frameAcquired`（L4127）切实验序列模式：SetExposureTime(exposure_sequence)（L4135）、
  cameraThread.video_running=False（L4136）

## 二、触发与曝光（外部触发链）

```
Controller 'r' → 同步 Arduino TTL pin6 → 触发盒（Arduino 固件）Serial 'r'（L2183）
Detector 读 'r'（L4035-4040）→ flushInput（L4039）→ 写 'e'（L4047）→ pin12 → NI PFI → DAQ burst
burst 播放中：NI 相机触发线 → 触发盒 interrupt0（L2173 NIinterrupt → cameraToFire）
           iXon ARM 输出 → interrupt1（L2174 iXonARMinterrupt → cameraArmed）
tryTriggerCamera（L2143-2154）：cameraToFire && cameraArmed → pin13 1ms HIGH → iXon 外部触发
iXon 曝光（exposure_sequence=0.020s，L661；SetExposureTime L4135）
→ 帧到达 → CameraThread/waitForExperimentalFrames 轮询 GetNumberNewImages 检测
```

- **曝光窗口 = DAQ burst 内部**（硬件同步，无软件介入——t30 L3.5）
- `waitForExperimentalFrames`（L3466）活动段（L3543-3613）：每 image 轮询
  GetNumberNewImages 等到 target_image_index（L3549-3557，超时 exp_length）→ 写 't'（L3567，
  Refiller 时序）→ 逐帧 analyseNewImage（L3578/3597，无倾倒/倾倒模式）→ VCO off（L3598）
  ——旧版"每 plane 触发相机"循环（L3501-3540）已注释（触发权转移到 doExperiment 'e' 路径）

## 三、多 plane 采集与组图

`grabAllExperimentalFrames`（L3615）：
- 每 plane（L3639）：帧索引 = trigger+1 + i×nb_planes + plane_index（L3643）——**帧序按
  image_type × plane 交错**（每类图像在相机中按 plane 排布）
- 组图：np_image_initial_list（L3653）/ assembled_n（L3662）/ recapture（L3663）/
  reference（L3664-3667，不取参考帧则用背景）→ 去背景 + GUI 显示（L3681-3699）
- 每 plane 分析：doExperiment 内 roiFinder.analyseExperimentalFrames（L4087-4096）

## 四、MOT 相机（TIS DMK 33GX273）角色

- **独立 GUI**：trapCamera_v14_Test.py（MOT 光强/对准，t27/t94-97：TIS SDK IC_* 封装 +
  数据流三条路径）——**非主采集路径**
- **实验联动**：`sendInfoArduino_MOT(MOT_state)`（L1733-1750）——写 **MOT Arduino 串口**
  `'v'+value\n`（steady→MOT_steady 值 / exp→MOT_exp 值，L1742-1750），即实验期间切 MOT
  模拟输出档位；frameAcquired 中 triggerExperimentChkbx → `sendInfoArduino_MOT('exp')`
  （L4168-4169），实验结束回 'steady'
- **『exp 消费点』（t102 缺口 #1 追查结论）**：`'v'` 命令的消费方是 **MOT Arduino 固件**
  （grad_MOT_control.ino，t37 确认为活动 MOT 梯度固件）——不在 Detector Python 代码内；
  MOT 相机本身（TIS）由 trapCamera GUI 独立控制，Detector 主程序不直控其采集（仅切
  MOT 模拟电压档位以同步光强）。⚠️ 固件 ino 的 'v' 解析分支待真机核对

## 五、相机↔实验时序同步（结论）

| 环节 | 同步方式 | 行号 |
|---|---|---|
| iXon 曝光触发 | 硬件（触发盒 pin13 1ms，双条件 AND） | L2143-2154 |
| 曝光窗口 | = DAQ burst 内部（Detector 发 'e' 后） | L4047 + t30 |
| 帧到达检测 | 软件轮询 GetNumberNewImages | L3549-3557 / L570-574 |
| 多 plane | 帧序交错（image_type×plane）+ 组图索引 | L3643 |
| MOT 光强档位 | MOT Arduino 'v' 命令（exp/steady） | L1742-1750 |

## 六、缺口/待确认

1. **MOT Arduino 固件 'v' 命令解析分支**（grad_MOT_control.ino）——真机核对
2. **waitForExperimentalFrames 旧注释循环**（L3501-3540 每 plane 触发）——触发权转移后的
   死代码，可归档（不影响行为）
3. **iXon 帧率/读出耗时**——SetHSSpeed(0)=17MHz（L2255），实际帧率未测
4. **trapCamera_v14 与 MOT Arduino 的交互**（t27 提 TCP peer 通信）——Detector 主程序
   是否触发 trapCamera 取帧未证实（当前仅切 MOT 电压档位）

---

*本文档仅供读取，未改任何 Detector 代码。*
