# trapCamera 整体架构汇总（块 4 · C4）

> 状态：**汇总文档**（不实施任何代码改动）  
> 任务：t97 C4（依赖 t94/t95/t96 全部 completed）  
> 项目：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller`  
> 范围：trapCamera（TheImagingSourceCamera TIS DMK 33GX273 光强相机）整体架构
> 引用：docs/camera_sdk_inventory.md（块 1 · SDK 封装）/ docs/camera_app_inventory.md（块 2 · 应用）/ docs/camera_vendored_inventory.md（块 3 · vendored 驱动）

---

## 0. 摘要

trapCamera 在 Controller 内是**自包含、零耦合**的"独立入口型"相机（devices/independent.py +
gui/widgets/independent_ui.py 形态，t89 S3 落地）。整条链路三层：

1. **TIS C DLL**（`tisgrabber_x64.dll` + `TIS_DShowLib10_x64.dll` + `TIS_UDSHL10_x64.dll`，2.94 MB）→
2. **Python 封装层**（`TheImagingSourceCamera/IC_*.py` 7 文件，~3 MB 源码，ctypes windll 绑定）→
3. **应用层**（`TheImagingSourceCamera/trapCamera_v2.py` 1041 行，3 类 + 1 main；外部 `Detector/trapCamera_v14_Test.py` 才是 Controller 实际 launch 的版本）

Controller 端与 trapCamera 的唯一接触面 = 设备页的一个 independent 入口块（状态灯 + 打开程序按钮）。
**没有任何 import、socket、共享文件**（块 2 §3.1 grep 21 条命中已证实）。

冗余/可裁可清：
- **vendored 驱动** 6.7 MB 中 ~1.1 MB 绝对可清（安装器残留 + 编译/文档），~2.7 MB win32 DLL 视未来 32 位 Python 需求定。
- **SDK 封装层** ~58 个 ctypes 绑定中 ~22 个 trapCamera 实际未用（TV 制式/帧率/颜色增强/旧 VCDProperty 通用接口），但**保留 = future-proof**（trapCamera 是独立进程，未来扩展可能用到）。
- **trapCamera_v2.py** 25 条事实问题（P1-P25），其中 P9 是确认 bug（gain 滑条改的是 exposure）；P2/P3/P4 三类 import 不可解析意味着**v2 在当前 Controller 工作目录下不可直接启动**——必须走外部 Detector 路径。
- **唯一真入口** = 外部 `Detector/trapCamera_v14_Test.py`（PyQt5 + pyqtgraph），由 `devices/independent.py` 的 `launch=["trapCamera_v14_Test"]` 字段指向。

与 Detector 边界：
- **本目录 trapCamera_v2 = 光强/陷阱相机**（TIS DMK 33GX273，独立 PyQt4 GUI）。
- **Detector 目录 = 原子相机**（Andor iXon Ultra / Zyla / hik 备选，主程序 PyCam3_112 + trapCamera_v14_Test + ROIfinder + Pixel_perfect + Refiller），与 Controller 通过 TCP 10013/10025 + 串口 Arduino 协同。
- 两者**目录内同名 `TheImagingSourceCamera/`**（独立 Driver SDK 副本，结构/版本基本一致）+ 各自 vendored 一份 `tisgrabber_x64.dll`（Controller 链只走 `IC_GrabberDLL`，Detector 链走 native AndorCamera SDK 完全不同）。

---

## 1. 整体架构图

### 1.1 三层堆栈

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Layer 3: 应用层（独立进程·独立 GUI 窗口）                                       │
│                                                                              │
│  ┌─────────────────────────────────────────────┐  ┌────────────────────────┐  │
│  │ Controller 内 vendored（PyQt4·旧）           │  │ Detector 内（PyQt5·新） │  │
│  │ TheImagingSourceCamera/trapCamera_v2.py     │  │ trapCamera_v14_Test.py │  │
│  │ 1041 行 / 3 类 + 1 main                     │  │ ← Controller 实际       │  │
│  │  TrapCamera + CameraThread + TrapCamGUI     │  │   launch 指向 (t89)     │  │
│  │  ⚠️ 当前环境 ImportError 不能直接启动         │  │ ✅ 真入口                 │  │
│  └──────────────────┬──────────────────────────┘  └────────┬───────────────┘  │
└─────────────────────┼──────────────────────────────────────┼─────────────────┘
                      │ from TheImagingSourceCamera.IC_ImagingControl
                      ▼                                       ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ Layer 2: Python 封装层（7 文件 · 全部在 Controller 内 vendored）               │
│                                                                              │
│  TheImagingSourceCamera/                                                       │
│   ├── IC_ImagingControl.py     91 行   门面 (init/close + 设备列举+缓存)      │
│   ├── IC_Camera.py            471 行   单设备业务核心（13/~45 方法 trapCamera 用）│
│   ├── IC_Property.py          189 行   17 个属性抽象（2/17 trapCamera 用）      │
│   ├── IC_GrabberDLL.py       2203 行   ctypes windll 绑定（~58 个 IC_* 函数）   │
│   ├── IC_Structures.py          9 行   GrabberHandle ctypes Structure          │
│   ├── IC_Exception.py          50 行   错误码 → 文本                            │
│   └── __init__.py               7 行   包标记                                  │
│                                                                              │
│  实际使用率（块 1 §8）：                                                       │
│   - IC_ImagingControl  4/4  = 100%                                             │
│   - IC_Camera         13/~45 ≈ 29%                                            │
│   - IC_Property        2/17  ≈ 12%                                            │
│   - IC_GrabberDLL      0（直接）/ ~30 个（间接）                                │
└─────────────────────┬────────────────────────────────────────────────────────┘
                      │ ctypes windll.LoadLibrary('tisgrabber_x64.dll')
                      ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ Layer 1: TIS C DLL（vendored · %USERPROFILE%\Documents\...\TIS Grabber DLL\） │
│                                                                              │
│  bin/x64/                                                                     │
│   ├── tisgrabber_x64.dll         245.5 KB   主 DLL（IC_GrabberDLL 加载点）    │
│   ├── TIS_DShowLib10_x64.dll    1383.5 KB   DirectShow 媒体框架                │
│   └── TIS_UDSHL10_x64.dll       1313.5 KB   通用 UDSHL 支持库                  │
│                                                                              │
│  运行时必需 2.94 MB；win32 副本 2.69 MB（当前 64-bit Python 不需要）          │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Controller 端入口（独立块 · t89 落地形态）

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Controller GUI（主程序）                                                        │
│                                                                              │
│  DevicePage (gui/device_page.py)                                              │
│   └─ IndependentUI (gui/widgets/independent_ui.py)                          │
│        ├─ 状态灯: trapCamera → 灰(unconfigured) [status_source=None]          │
│        ├─ 状态文本: "未配置状态通道"                                           │
│        └─ 「🪟 打开程序」按钮 → openProgramRequested('trapCamera')            │
│                                                                              │
│  装配源: devices/independent.py L29-35:                                       │
│   "trapCamera": dict(                                                         │
│       kind="independent", program="trapCamera",                              │
│       launch=["trapCamera_v14_Test"],    ← 外部 Detector 目录                  │
│       status_source=None,                                                    │
│   )                                                                           │
│                                                                              │
│  launch 行为: subprocess.Popen(['python', 'Detector/trapCamera_v14_Test.py'])  │
│   （sim 模式: print 日志 + 不真启动）                                          │
│                                                                              │
│  ─── 边界: 不调用 trapCamera_v2 任何代码 ───                                  │
│   grep 证据: Controller 仓库 0 处 import trapCamera_v2 或 IC_ImagingControl   │
│   （块 2 §3.1, §3.2）                                                          │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 1.3 Detector 端（与 Controller 协同的另一台机器/程序）

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Detector 程序（外部独立 · Controller 通过 TCP/串口 协同）                       │
│                                                                              │
│  PyCam3_112_KJ_Le.py  (主程序·原子相机 Andor iXon Ultra)                       │
│   ├─ AndorCamera/Andor_iXon_Ultra_Cheng.py  ← Andor SDK                      │
│   ├─ Refiller/  (Refiller_v17 + Arduino_forRefiller + orderingFunc)         │
│   ├─ equalization_files/  (运行期配置)                                       │
│   └─ TCP 10013 listen ← Controller → 写消息（4=加载校准/3=停止/2=校准完成）   │
│                                                                              │
│  trapCamera_v14_Test.py (光强相机·与 PyCam3 并列运行)                          │
│   └─ TheImagingSourceCamera/ (Detector 端 vendored 副本)                      │
│                                                                              │
│  ROIfinder_v17_Le.py / Pixel_perfect_v*.py  (分析工具·按需启动)                │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. 数据流（采集 → 处理 → 保存/通信）

### 2.1 trapCamera_v2 数据流（块 2 §5 提炼）

```
外部触发（Arduino 'r'，但 v2 不接 — 它用自己 enable_trigger + send_trigger）
        │
        ▼
TrapCamGUI.openCam()                          [556]
   └─→ TrapCamera.openCam()                   [122]
        ├─→ IC_ImagingControl.get_unique_device_names()  # 列举
        ├─→ IC_ImagingControl.get_device(name)          # 取 IC_Camera
        ├─→ cam.open()
        ├─→ setExposure(-12) + setGain(gmin)             # 初始化
        ├─→ list_video_formats() → set_video_format(formats[0])
        ├─→ enable_continuous_mode(True)
        ├─→ start_live(show_display=False)               # SDK live 模式
        └─→ enable_trigger(True) + register_frame_ready_callback()

─────────────────── 后续两条路径 ───────────────────

路径 A: startVideo() 连续采集 [581] ─────────────────────
   CameraThread.run()  [60] → keepAcquiringImages() [76]
     │
     ├─→ reset_frame_ready()
     ├─→ cam.send_trigger()                          # 软触发一次曝光
     ├─→ cam.wait_til_frame_ready(timeout=3000)      # 阻塞等帧
     ├─→ cam.get_image_data() → np.ndarray (H, W, depth)
     ├─→ np.flipud(img)                              # 朝向（UP DOWN 约定）
     ├─→ img[:, :, 0]                                # 取第 0 通道
     ├─→ np.rot90(img, -1)                           # 旋转 90°
     ├─→ emit('updateFrame', dataArray)              # PyQt4 SIGNAL
     └─→ QtCore.QTimer.singleShot(0, keepAcquiringImages)  # 0ms 递归

   frameAcquired(image)  [685]                       # GUI 槽
     └─→ imageVideoFrame.setImage(image)            # pyqtgraph 显示

路径 B: takeImage() 单张拍摄 [572] ─────────────────────
   cam.takeImage()  [167]
     ├─→ reset_frame_ready()
     ├─→ send_trigger()
     ├─→ wait_til_frame_ready(3000)
     ├─→ get_image_data() → flipud → [:,:,0] → rot90(-1)
     └─→ return dataArray

   showImage(image)  [578]
     └─→ imageVideoFrame.setImage(image)            # pyqtgraph 显示

─────────────────── 落盘/通信 ───────────────────

• 不存盘：trapCamera_v2 不主动存图（save_image 路径有 bug：L411 写死 'C:\filenam.jpeg'）
• 不发通信：trapCamera_v2 不与 Controller 通信（独立进程）
• Refiller 数据流（v2 内部，块 2 §3.3）:
  scanMoveTweezer  → scan.dat  (5 列: freq_h, freq_v, x, z, max)
  createInterpolatingFunction  → interp2d → interpolating_coeff_HORIZ/VERT.npy
  goToPixel  → 通过 arduino 写 sld0（不存图）
```

### 2.2 Controller 端数据流（无 trapCamera 介入）

```
Controller 设备页
   └─ IndependentUI (trapCamera 块)
        ├─ refresh_once 状态灯:
        │   └─  status_source=None → 始终 unconfigured(灰)
        │       （与 Detector 端 TCP 10013 状态不联动；独立 UI 文本）
        └─ 「打开程序」按钮:
            └─ subprocess.Popen(launch_command)  # 起外部 trapCamera_v14_Test
                ↓
            外部进程自管，Controller 不参与后续数据流
```

> **关键事实**：Controller **不**读取 trapCamera 帧、不**写** trapCamera 触发、不**同步**曝光。
> 块 2 §3.1 grep 证据：Controller 主程序 0 import trapCamera_v2；唯一耦合是"知道有个叫 trapCamera
> 的设备 + 启动它的 v14 入口"。

### 2.3 trapCamera_v14_Test（Controller 实际启动版）数据流

> ⚠️ **本目录外**：trapCamera_v14_Test.py 在 `Detector/` 下，不在本盘点范围。
> 由 det1/t27（光强相机与陷阱相机研读，docs/detector_intensity_camera.md）覆盖。
> 简述（基于该文档）：
> - 内部仍用 vendored `TheImagingSourceCamera/`（与 Controller 内 vendored 内容同源）
> - 引入 equalization 线程模型（控制 ROI 均衡化）
> - TCP peer 通信 `#{a};{b};{c}%` 协议（与 Controller 端无连接，是 PyCam3 侧联动）
> - 3D Z-scan 重构

---

## 3. 冗余 / 可裁 / 待办汇总

### 3.1 冗余维度 1：vendored 驱动 6.7 MB

| 类别 | 文件 | 大小 | 处理 | 来源 |
|------|------|------|------|------|
| ✅ 运行时必需（x64） | `bin/x64/tisgrabber_x64.dll` | 245.5 KB | 保留 | 块 3 §三 |
| ✅ 运行时必需（x64） | `bin/x64/TIS_DShowLib10_x64.dll` | 1383.5 KB | 保留 | 同上 |
| ✅ 运行时必需（x64） | `bin/x64/TIS_UDSHL10_x64.dll` | 1313.5 KB | 保留 | 同上 |
| 🔴 可安全清（安装器残留） | `removeIC.ico` / `unins000.dat` / `unins000.exe` | 727 KB | **建议删** | 块 3 §四·绝对安全 |
| 🟡 低风险（开发/文档） | `Ansi/AnsiC.c` / `doc/index.chm` / `include/*.h` / `*.def` / `bin/*/tisgrabber*.lib` | 409 KB | **建议删** | 块 3 §四·低风险 |
| 🟠 需确认 | `bin/win32/*.dll` × 3 | 2694.7 KB | 当前 64-bit Python 用不到，**评估未来是否需要 32-bit** | 块 3 §四·需确认 |

**汇总**（块 3 §五）：
- 运行时必需：**2.94 MB**
- 绝对可清：**1.11 MB**（安装器+开发文档）= 16.7% 总大小
- 评估可清：**2.69 MB**（win32 DLL，32-bit 兼容预留）= 39.8% 总大小

### 3.2 冗余维度 2：Python 封装层（块 1 §9）

| 类别 | 位置 | 数量 | 风险 | 建议 |
|------|------|------|------|------|
| 可裁·SDK 全量 trapCamera 未用 | IC_GrabberDLL.py §4.2 | ~22 个 ctypes 绑定 | 🟡 中 | **保留**（future-proof；trapCamera 是独立进程，未来可能扩展） |
| 可裁·视频格式高级 | IC_Camera.py TV/帧率/颜色 | ~8 个方法 | 🟢 低 | trapCamera 不会切 TV 制式；若瘦身可裁 |
| 可裁·属性抽象层未用 | IC_Property.py 17 个属性 - 2 个 | 15 个属性 | 🟡 中 | trapCamera 不碰，但 `__getattr__` 转发 + 静态表已定型，**不建议裁** |
| 可裁·诊断/UI | show_property_dialog / is_triggerable / reset_properties / save_image | 4 | 🟢 低 | trapCamera 走自己 GUI，不需 SDK 内置对话框 |
| 可裁·snap_image 路径 | `snap_image` (L349) | 1 | 🟢 低 | trapCamera 走 callback 路径未用 |
| 可裁·注释未生效 | IC_GrabberDLL.py L800-2199 | ~30 个 C 注释 | 🟢 低 | 仅注释，无运行时负担 |
| **不可裁**·DLL 加载 | IC_GrabberDLL.py L17-29 | 13 行 | — | 全相机 SDK 的根 |
| **不可裁**·11 个核心 API | IC_ImagingControl 4/4 + IC_Camera 13 个 + IC_Property 2 个 | — | — | trapCamera 100% 依赖（块 1 §8） |

> **整体建议**：**保留全部封装**。trapCamera 是独立进程，裁任何一项前需 grep 确认 Detector 端 v14
> 是否走之（块 1 §4.4 风险说明）。若未来明确 Detector 端只走 SDK 子集，再瘦身不迟。

### 3.3 冗余维度 3：trapCamera_v2.py 应用层（块 2 §6）

| 编号 | 行号 | 类别 | 问题 | 处理建议 |
|------|------|------|------|----------|
| **P1** | 30-33 | TODO 残留 | "CRASH WHEN CAMERA WAS UNPLUGGED" 9 年未修 | **真机注意**：拔相机必崩，需 graceful shutdown |
| **P2** | 35-46 | import 不可解析 | `PyQt4.Qt` / `pyqtgraph.dockarea` PyQt4 栈 | **v2 在当前环境无法直接启动**；走 v14（PyQt5）入口 |
| **P3** | 51-52 | import 不可解析 | `Refiller.Arduino_forRefiller_v6` + `Refiller.orderingFunc` | 同上；需 path_setup.py 注入外部 Detector 路径 |
| **P4** | 54 | import 不可解析 | `generalFunc` 绝对导入 | 需在 sys.path |
| **P5** | 60-99 | Qt4 旧 API | QThread + self.emit(SIGNAL) | 迁 PyQt5 需重写 |
| **P6** | 190-192 | `__del__` 反模式 | `del self` 在 `__del__` 中 | 风格问题，不致命 |
| **P7** | 226, 224, 225 | 初始化噪声 | `np.random.normal(size=(512,512))` 填充未初始化区 | 不致命但"未初始化" |
| **P8** | 480 | 作者自注 | `# DOES NOT WORK... DONT KNOW WHY` | 与 P9 联动 |
| **P9** | 635 | **真 bug** | `self.cam.setExposure(gain)` 应是 `setGain` | **纯笔误**：gain 滑条改的是 exposure |
| **P10** | 632-633 | 类型错误 | `int(self.sldGain.value())` 无小数兜底 | 用户输入小数时崩 |
| **P11** | 226-227 | 状态机 | `mouseBlock_bool` 关闭相机不重置 | 不致命 |
| **P12** | 609 | 资源 | `self.cameraThread = []` 占位 + 不重建 | 关闭再 start 必崩 |
| **P13** | 770-780 | 死代码 | `loadTrapsPositions()` 0 引用 | 删/留待定 |
| **P14** | 803-809 | 列表不清 | `trapsLabel.append` 不清空 | 多次 Find Traps 标签累积（ax_scatter.clear 救场） |
| **P15** | 224-238 | 硬编码 + 死字段 | n_line/n_column 默认值硬编；`'triangular'` 字段从未用 | 'triangular' 删 |
| **P16** | 213-214 | 死参数 | `conversion_vertical/horizontal` `#OBSOLETE` 注释 | 删 |
| **P17** | 1013-1018 | 重复 del | `__del__` 里 `del self` | 风格问题 |
| **P18** | 1030-1036 | 入口异常分支 | `try exec_ / except / finally del` | SystemExit 不进 except，意图与实际不一致 |
| **P19** | 多处 | 路径硬编 | `'traps.dat'` / `'scan.dat'` / `'interpolating_coeff_*.npy'` 全相对路径 | 与 cwd 强耦合 |
| **P20** | 1014-1017 | 析构顺序 | cam close 在 thread 之前 + thread 回调引用 cam | 与 P6 联动 |
| **P21** | 99 | 调度 | `QTimer.singleShot(0, keepAcquiringImages)` 递归 | CPU 与帧率耦合，可能 100% |
| **P22** | 779 | 类型链 | `astype(float).astype(int)` 等同 astype(int) | 死代码 + 截断而非四舍五入 |
| **P23** | 32 | TODO 残留 | 图像朝向 UP DOWN 约定无 README | 文档缺位 |
| **P24** | 213-221 | 死参数 | arduino_horiz_0 / arduino_vert_0 / ampl_horizontal 等硬编默认值且无 UI 入口 | 死参数 |
| **P25** | 1012-1018 | QObject 析构 | `del self` 在 QObject 子类反模式 | 关闭时偶尔段错误 |

> **P9 是唯一确认的运行时 bug**（gain 滑条改的是 exposure，10 年笔误）。其余主要是死代码/风格/
> 不可解析 import。**v2 已基本停用**（Controller launch 指向 v14），本目录保留作为历史参考。
> 若未来需重启用 v2，**最小修复清单 = P2 + P3 + P4 + P9**（4 项 import + 1 项 bug 修复）。

### 3.4 三块"缺口/待办"汇总

| 主题 | 缺口 | 建议处理 | 来源 |
|------|------|----------|------|
| vendored 安装器残留 | 727 KB | 删（绝对安全） | 块 3 §四·绝对安全 |
| vendored 开发/文档文件 | 409 KB | 删（低风险） | 块 3 §四·低风险 |
| vendored win32 DLL | 2.7 MB | 视未来 32-bit 需求定 | 块 3 §四·需确认 |
| IC_GrabberDLL 未用绑定 | ~22 个 | 保留（future-proof） | 块 1 §4.2 |
| IC_Property 未用属性 | 15 个 | 保留（__getattr__ 转发定型） | 块 1 §5.4 |
| IC_Camera 未使用方法 | ~30 个 | 保留（trapCamera 独立进程） | 块 1 §6.3 |
| trapCamera_v2 P9 bug | gain→exposure | **唯一确认真 bug**，修一行 | 块 2 §6 P9 |
| trapCamera_v2 P2/P3/P4 import | 3 类 import 不可解析 | 仅在 v2 重启用时修 | 块 2 §6 P2/P3/P4 |
| trapCamera_v2 死代码 | P13/P15/P16 等 5+ 处 | 评估删除 | 块 2 §6 |
| 真实启动版本 | trapCamera_v14_Test（外部） | **不在本目录**；Detector 端维护 | 块 2 §7 |
| trapCamera 状态通道 | 入口块始终灰（status_source=None） | 若要绿/红灯，需 Detector 端开 TCP peer 状态源 | t89 + 块 1 §7 |

---

## 4. 与 Detector 相机的边界

### 4.1 设备身份对照

| 维度 | 本目录（Controller/TheImagingSourceCamera） | Detector/（外部） |
|------|---|---|
| **设备** | TIS DMK 33GX273 光强相机 | Andor iXon Ultra 原子相机（主）/ Andor Zyla / hik 备选 |
| **波长/用途** | 420nm/1013nm 附近（光强成像） | 原子荧光成像（高灵敏度 EMCCD） |
| **SDK 链路** | TIS tisgrabber_x64.dll (DShow/UDSHL) | Andor SDK（ATDLL/Andor SDK2） |
| **Python 封装** | TheImagingSourceCamera/ 7 文件 IC_*.py | AndorCamera/Andor_iXon_Ultra_Cheng.py |
| **应用主程序** | trapCamera_v2.py (PyQt4, 已停用) + 外部 trapCamera_v14_Test.py (PyQt5) | PyCam3_112_KJ_Le.py (PyQt5, 现役) + ROIfinder + Pixel_perfect |
| **与 Controller 通信** | 0 通信（独立进程） | TCP 10013/10025 + 串口 Arduino + 共享文件 InfoExchange |
| **Controller 内形态** | independent 入口块（灰灯 + 打开程序） | independent 入口块（绿/红灯 + TCP 10013 探测） |
| **物理位置** | 与 Controller 同机（vendored 副本） | 独立 PC（192.168.1.x） |
| **触发链** | 自己 enable_trigger + send_trigger（不接外部） | Controller Arduino 'r' → Det Arduino pin6 → NI PFI → iXon external trigger |
| **数据流** | 不存图不通信 | 帧 + equalization → Refiller（实时反馈） |

### 4.2 同名 `TheImagingSourceCamera/` 目录问题

> ⚠️ **同名陷阱**：Controller/ 和 Detector/ 各有一份 `TheImagingSourceCamera/` 子目录。

- **Controller/TheImagingSourceCamera/**（本盘点对象）= 7 文件 Python 封装 + vendored TIS Grabber DLL
  - `IC_*.py` 7 文件（~3 MB 源码）
  - `The Imaging Source Europe GmbH/TIS Grabber DLL/` 6.7 MB DLL + 头 + 文档
  - 引用方：trapCamera_v2.py（已停用）
- **Detector/TheImagingSourceCamera/**（外部，**不在本盘点**）= 同源 vendored 副本
  - 由 trapCamera_v14_Test.py 引用
  - 实际承担"陷阱/光强相机"日常运行

> **结论**：两份 vendored 内容基本同源（TIS 官方 SDK Python wrapper）。**维护时只动一份
> 不够**——Controller/Detector 是两台机器，vendored 副本互不影响。**但若统一升级 SDK**，
> 需**两处同步**（块 1 §4.4 风险提示的扩展版）。

### 4.3 Controller 端为何不直接集成 trapCamera_v2 到设备页

设计依据（来自 docs/independent_devices.md + 设备管理原则 6）：

1. **运行时职责分离**：trapCamera 是个**完整 GUI 程序**（1041 行，6 dock + 2 Arduino + 阈值/排序/tweezer 流水线），不是"几个参数 + 一张图"的设备。
2. **开发节奏不同步**：trapCamera 演化（v2 → ... → v14）有自己的节奏，与 Controller 主线（t1-t97）不同步；强行集成会拖慢两边。
3. **独立故障域**：trapCamera 崩溃不该影响 Controller 时序控制（参见 §3.3 P1 拔相机必崩）。
4. **状态来源缺失**：trapCamera 暂无 TCP 状态通道给 Controller 探活（Detector 原子相机有 TCP 10013 可探），所以独立块只能是"灰灯 + 打开程序"，不能像 Detector 块那样显示 running/stopped。

> 若未来要让 trapCamera 块"真绿/真红"，需 Detector 端 trapCamera_v14_Test 加一个轻量 TCP 状态源
> （如 127.0.0.1:10026 心跳），改 `devices/independent.py` `status_source=dict(type="tcp", host="127.0.0.1", port=10026)`。

---

## 5. 矛盾/缺口检查（块 1-3 之间）

### 5.1 一致性核对

| 检查项 | 块 1 说法 | 块 2 说法 | 块 3 说法 | 一致？ |
|--------|-----------|-----------|-----------|--------|
| trapCamera_v2 引用入口 | `from TheImagingSourceCamera.IC_ImagingControl import IC_ImagingControl` | L1020-1036 入口 + L130 get_device | N/A | ✅ 一致 |
| 真实启动版本 | 不涉 | Controller launch 指向 v14（外部） | N/A | ✅ 一致 |
| IC_ImagingControl 方法数 | 4 个 | 间接（TrapCamGUI.openCam 调 get_device） | N/A | ✅ 一致 |
| DLL 加载路径 | `tisgrabber_x64.dll` | 间接（TrapCamera.__init__ 调 init_library） | `%USERPROFILE%\Documents\The Imaging Source Europe GmbH\TIS Grabber DLL\bin\x64\` | ✅ 一致 |
| 运行时 DLL 数 | 3 个（x64 bin/*.dll） | 间接 | 3 个 | ✅ 一致 |
| trapCamera_v2 状态 | 未直接评 | "已基本停用" | N/A | ✅ 一致 |
| Controller 耦合 | 不涉 | grep 0 命中 import | N/A | ✅ 一致 |
| PyQt4 vs PyQt5 | 不涉 | v2 = PyQt4，v14 = PyQt5 | N/A | ✅ 一致 |

### 5.2 缺口/不明

| 主题 | 缺口 | 影响 | 建议补做 |
|------|------|------|----------|
| trapCamera_v14_Test.py 详查 | 本盘点未涵盖 v14（外部 Detector 目录下） | Controller 实际启动版本的工作机制/数据流/通信未在本目录说明 | 单独立 v14 详查任务（建议由 det 系列同学接手，与 detector_intensity_camera.md 串联） |
| Detector 端 TheImagingSourceCamera/ 状态 | 未盘 | 与本目录 vendored 副本是否同步不明 | 简查：列文件清单 + diff 大小/行数 |
| trapCamera 状态通道 | status_source=None → 永远灰 | 入口块不能反映"程序是否在跑" | Detector 端加轻量 TCP 探活（块 4 §4.3 建议） |
| trapCamera_v2 P9 bug 修复历史 | 9 年笔误未被发现 | 无人触发 gain 滑条？或 v14 已修复？ | 问用户：v14 是否也有同 bug？ |
| 块 1 §5.4 "已知 bug L181 `raise IC_Exception(todo)`" | 不致命 | 传错名 NameError 崩 | 提议修：替换 `todo` → `IC_Exception(-100)`；3 处同 bug（块 1 §6.3 L41/L367） |
| 块 1 §6.3 "L411 save_image 写死路径" | trapCamera 不走 | 隐患 | 评估：trapCamera 不用，可保留 + 加注释；或裁 |

### 5.3 矛盾

> 经逐项核对，**块 1-3 之间无实质性矛盾**。
> - 块 1 描述 SDK 静态结构（7 文件分层 + 22 个未用绑定 + 17 个属性中 2 个 trapCamera 用）
> - 块 2 描述应用动态行为（v2 25 条问题 + Controller 0 耦合 + 真实 launch=v14）
> - 块 3 描述 vendored 二进制（6.7 MB 分级 + 1.11 MB 绝对可清）
> 三块各管一层（封装层/应用层/二进制层），互补不冲突。

### 5.4 不一致澄清（疑点 → 事实）

| 疑点 | 澄清 |
|------|------|
| "trapCamera_v2 是 Controller 实际启动版" | ❌ **错**：Controller 实际启动 trapCamera_v14_Test（外部 Detector 目录）。v2 是 vendored 旧版副本，**当前不能直接跑**（P2/P3/P4 import 不可解析）。 |
| "Controller 与 trapCamera 有数据通信" | ❌ **错**：0 通信、0 import、0 socket、0 共享文件（块 2 §3.1 grep 证据）。唯一耦合 = independent 入口块。 |
| "TheImagingSourceCamera/ 是 Controller 必需的" | 🟡 **部分对**：trapCamera_v2 需要它，但 v2 不启动 → 实际**Controller 永不加载** IC_*.py（无 import）。vendored 是历史 vendoring 残留。 |
| "trapCamera_v2 的 P9 笔误无影响" | 🟡 **部分对**：gain 滑条改的是 exposure，**但只在用 v2 时才有问题**。Controller 已 launch v14，v14 走新代码路径，P9 实际无影响。 |

---

## 6. 结论与建议

### 6.1 核心结论

1. **trapCamera 在 Controller 内 = 独立入口 + 零耦合**（t89 S3 形态）。vendor 副本只起"启动 v14"的作用。
2. **vendored 6.7 MB 中 ~1.11 MB 绝对可清**（安装器残留 + 编译/文档），~2.69 MB win32 DLL 视未来 32-bit 需求定。
3. **SDK 封装层 7 文件 + 2203 行 ctypes 绑定** 整体保留——trapCamera 是独立进程，裁任何 API 前需 grep 确认 Detector 端 v14 是否走之。
4. **trapCamera_v2 25 条问题**，P9 是确认 bug 但无影响（v2 不启动）；最小修复清单 = P2/P3/P4/P9（仅在重启用 v2 时）。
5. **与 Detector 边界清晰**：本目录 = 光强/陷阱相机（独立 GUI 程序 + vendored 驱动）；Detector = 原子相机（PyCam3 主程序 + Andor SDK + Refiller 反馈链）。

### 6.2 建议行动（优先级）

| # | 行动 | 优先级 | 工作量 | 风险 |
|---|------|--------|--------|------|
| 1 | 删 vendored 安装器残留（removeIC.ico / unins000.dat / unins000.exe，727 KB） | 🟢 高 | 1 分钟 | 零 |
| 2 | 删 vendored 开发/文档文件（AnsiC.c / doc/index.chm / include/*.h / *.def / bin/*/tisgrabber*.lib，409 KB） | 🟢 高 | 5 分钟 | 零 |
| 3 | 评估 win32 DLL 是否仍需（2.7 MB） | 🟡 中 | 10 分钟 | 需用户确认 |
| 4 | 给 IC_Property/IC_Camera 的 `raise IC_Exception(todo)` 3 处 bug 修一行（块 1 §6.3） | 🟡 中 | 5 分钟 | 低（替换常量即可） |
| 5 | Detector 端 trapCamera_v14_Test 加 TCP 状态源 → Controller 入口块变绿/红 | 🟠 低 | 跨机协调 | 中（需 v14 端配合） |
| 6 | trapCamera_v2 v2 重启用 + 修 P2/P3/P4/P9 | 🔴 低（按需） | 2 小时 | 中（需 path_setup 注入 + Qt4→Qt5 选型） |
| 7 | trapCamera_v14_Test 详查（本目录外） | 🟡 中 | 单立任务 | 由 det 系列接手 |

### 6.3 与任务边界的明确

- **本任务范围**：trapCamera 整体架构汇总 + 三块引用 + 矛盾检查 + 与 Detector 边界。
- **不在本任务范围**：
  - 实施任何代码改动（删文件、修 bug、加 TCP）
  - 详查 trapCamera_v14_Test.py（外部 Detector 目录，det 系列任务）
  - 详查 Detector 端 TheImagingSourceCamera/ 副本状态（外部）
  - PyCam3 主程序 / Andor SDK（外部 + 已有 t23-t28 det 系列覆盖）

---

## 7. 自检断言

- [x] **三块产出被正确引用**：块 1 / 块 2 / 块 3 在每节明确标注来源（§1-§5 全部用 [块 N §X] 格式）
- [x] **架构图完整**：
  - §1.1 三层堆栈（DLL → Python 封装 → 应用）含每层文件 + 行数
  - §1.2 Controller 端入口（t89 S3 形态 + devices/independent.py L29-35 + IndependentUI）
  - §1.3 Detector 端（PyCam3 + trapCamera_v14 + Refiller + ROIfinder/Pixel_perfect）
- [x] **数据流完整**：
  - §2.1 trapCamera_v2 三条路径（开相机 / startVideo / takeImage）+ 落盘/通信
  - §2.2 Controller 端独立块（无 trapCamera 介入）
  - §2.3 trapCamera_v14_Test 简述（指向 det1/t27 详查）
- [x] **冗余/可裁/待办汇总**：
  - §3.1 vendored 6.7 MB 三级（绝对可清/低风险/需确认）
  - §3.2 Python 封装层 7 文件可裁性
  - §3.3 trapCamera_v2 P1-P25 全部列出
  - §3.4 三块缺口汇总
- [x] **与 Detector 相机的边界**：
  - §4.1 设备身份对照表（设备/SDK/应用/通信/形态/位置/触发链/数据流 8 维度）
  - §4.2 同名目录陷阱（Controller/Detector 各一份 vendored）
  - §4.3 控制器为何不集成 trapCamera_v2 到设备页（4 条理由）
- [x] **矛盾/缺口检查**：
  - §5.1 一致性核对 8 项全 ✅
  - §5.2 缺口 6 项（v14 详查 + Detector 端 vendored 副本 + 状态通道 + P9 历史 + IC_* todo bug + save_image 写死路径）
  - §5.3 矛盾 = 0
  - §5.4 不一致澄清 4 项（疑点 → 事实）

---

> 文档生成路径：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\docs\camera_overview.md`  
> 块 4 汇总 = t97 产出。
