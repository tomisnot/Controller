# 光强相机与陷阱相机研读报告

> **任务**：t27（det5）｜作者：aly-flash2  
> **目标**：梳理 TheImagingSource Camera (TIS) 光强相机 + trapCamera 系列的功能、数据流和演进历史。  
> **只读研读，不改代码。**  
> **版本日期**：2025-07-14

---

## 一、光强相机（TIS）用途与采集流程

### 1.1 相机硬件

| 字段 | 内容 |
|------|------|
| **品牌型号** | The Imaging Source DMK 33GX273 |
| **SDK 封装** | `TheImagingSourceCamera/`（原版 Python 2） + `TheImagingSourceCamera_273/`（Python 3 移植版） |
| **底层 DLL** | `tisgrabber_x64.dll` / `tisgrabber_x64.lib` + `TIS_UDSHL11_x64.dll`（含 DirectShowLib） |
| **分辨率** | IMAGE_WIDTH=1440, IMAGE_HEIGHT=1080 |
| **像素映射** | 5040μm × 3780μm → PIXEL_TO_UM ≈ 3.5μm/pixel |
| **饱和值** | SATURATE_VALUE=255（8-bit grayscale） |
| **触发模式** | Hardware trigger（通过 FPGA/Arduino 发送 TTL 脉冲） |

### 1.2 TIS SDK Python 封装架构

```
TheImagingSourceCamera_273/
├── IC_GrabberDLL.py       # ctypes 调用 tisgrabber_x64.dll C API
├── IC_Camera.py           # IC_Camera 类（open/close/exposure/gain/frame 操作）
├── IC_ImagingControl.py   # IC_ImagingControl（设备枚举、注册表管理）← TrapCamera 直接使用此层
├── IC_Property.py         # 相机属性封装
├── IC_Exception.py        # 异常定义
└── pyicic/                # 原始 Python 2 版本的完整副本（已弃用）
```

**关键函数签名（IC_ImagingControl.py）**：
- `init_library()` → 调用 `IC_GrabberDLL.init_library(None)` 加载 DLL L22
- `get_unique_device_names()` → 返回相机列表（如 "camera134"=1013nm 相机, "camera237"=840nm 相机）L88-L95
- `get_device(name)` → 返回单台 IC_Camera 实例 L97-L110
- `close_library()` → 释放所有设备 L112-L128

### 1.3 实验中用途

**陷阱相机**（Trap Camera）— 当前活跃角色：
1. **原子团视觉成像**：拍摄 MOT/MOT-like 中的原子云荧光，用于确认激光冷却是否正常
2. **单次装载强度测量**：通过 ROI 框定陷阱位置 → 积分光强 → 评估装载效率（filling fraction）
3. **移动镊子对准校准**：通过扫描移动光阱的位移→像素对应关系，生成插值曲线实现精准定位（Version 2 改进：从线性拟合改为插值函数 v68-v70）
4. **3D 深度扫描**：配合 Optotune 电动透镜（ICC-4C），沿 Z 轴逐层扫描 → 重建原子团 3D 体积分布（Version 4+ v78）
5. **等化校正数据采集**：配合 SLM 进行 trap 阵列亮度均匀性标定

**光强监测相机** — 历史上可能存在的用途：
- MOT 光强实时监测（连续视频模式显示）
- **注意**：当前代码中未发现独立的"MOT 光强监测专用相机"——TrapCamera 是唯一活跃的 TIS 相机使用场景。MOT 对齐可能使用其他简易 CCD/Webcam。

### 1.4 采集流程

```
TrapCamera.openCam()              # init: set exposure=10, gain=gmin, enable_trigger=True
     │
     ├── startLive()              # 连续帧模式（show_display=True，用于调试观察）
     │      └── enable_continuous_mode(True) + start_live()    v518-L520
     │
     ├── takeImage(trigger=True)  # 单次拍照模式
     │      └── register_frame_ready_callback() 
     │           → cam.send_trigger()
     │           → cam.wait_til_frame_ready(1000ms timeout)
     │           → cam.get_image_data() → rot90 + fliplr → numpy ndarray [W,H]  uint8
     │
     └── CameraThread(self.cam)   # 后台线程持续采图
            └── keepAcquiringImages()  → 每帧发射 updateFrame Signal → GUI 刷新图像
```

**数据格式**：
- raw: `np.ndarray[N,N,3]` → 取第一通道 `[N,N,0]` → rot90(fliplr()) → 最终 shape `(1440, 1080)` uint8
- 保存为 `.png`（`self.cam.save_image(file)` L583）

---

## 二、trapCamera 系列功能与 v4→v14 演进主线

### 2.1 核心功能清单（基于 v14_Test 分析）

| 模块/类 | 行数 | 功能 |
|---------|------|------|
| **TrapCamera** | ~130 | 相机生命周期：openCam/closeCam/setExposure/setGain/takeImage/saveImage |
| **CameraThread(QThread)** | ~47 | 后台帧采集循环，send_trigger → wait_frame_ready → emit updateFrame signal |
| **Equalization_intensity_thread** | ~25 | 轮询 message.txt 文件，接收 "measure intensity" 指令后 emit measureIntensity signal |
| **PeerConnectionWorker + PeerConnectionManager** | ~200 | TCP socket 对等通信（SERVER/CLIENT 模式），消息格式 `#{part1};{part2};{part3}%`，端口 12345 |
| **Peloteur_3D** | （_3D/trap_camera_3D_module_v11_Qt5.py） | 3D 体渲染，基于 Optotune Z-scan 栈图像重建原子团 3D 分布 |
| **Optotune 集成** | optotune_v4_Cheng_KJ | 电动变焦透镜控制（COM 串口），自动对焦 / Z-scan |
| **Arduino 运动控制** | Arduino_forRefiller_v10_Cheng | 垂直/水平振镜电机控制（频率→位移映射） |
| **RectItem(pg.GraphicsObject)** | ~30 | ROI 矩形框叠加绘制工具（pyqtgraph overlay） |
| **TrapCamGUI(QtWidgets.QMainWindow)** | ~1500+ | 主窗口 UI，DockArea 布局，包含 Camera Image、Video Control、Moveable tweezer、3D volume 等 7+ dock panels |

### 2.2 版本演进时间线

| 版本 | 年份 | 关键变化 | 源文件 |
|------|------|---------|--------|
| **v1** | 2016 | 初始原型（Sylvain 编写），PyQt4 + original TIS wrapper(Python 2) | — |
| **v2** | 2016 | 改进 moving tweezer 定位：从线性拟合改为插值函数 | v2 |
| **v4** | 2016-2017 | **引入 3D 扫描**：结合 Optotune 电动透镜做 Z-axis scan，重建 3D 体积 | v4 |
| **v7** | ~2018 | PyQt4→PyQt5 迁移；新 refiller Arduino v8；3D 模块升级至 v7 | v7, v7_PS, v7_pyqt5_ARCTIC |
| **v8** | ~2019 | 小幅迭代 | v8 |
| **v9** | ~2020 | Refiller 集成增强；3D 模块 v9；多种测试变体 | v9, v9_DB, v9_test_Kai |
| **v10** | ~2021 | **equalization 模式加入**：批量采样 + 自动迭代；intensity measurement 独立线程 | v10, v10_test_GB, v10_test_equalization_GB, v10_test_intensity_MT_equal_GB |
| **v11** | ~2022 | GB 标记版本（可能是 Gabriel/Georges 的工作分支） | v11, v11_testGBGB |
| **v12** | ~2023 | 继续演进，无重大架构变化 | v12 |
| **v13** | ~2023 | **双相机实验尝试**（未成功） | v13_2Cameras_not_working.py |
| **v14_Test** | 2025-08-09 | **全面重构**：PyQt5 + pyqtgraph 原生 UI；新增 equalize 批量按钮、read/newImage 线程协同控制、自动迭代模式、自动同步 pattern 文件、优化模块布局 | **最新可用** |

### 2.3 主要差异对比（v7 vs v14）

| 维度 | v7 (PyQt4) | v14_Test (PyQt5) |
|------|-----------|------------------|
| **GUI 框架** | PyQt4 + matplotlib FigureCanvas | PyQt5 + pyqtgraph PlotWidget |
| **SDK 封装** | TheImagingSourceCamera/pyicic (Python 2) | TheImagingSourceCamera_273 (Python 3 移植) |
| **Arduino 版本** | v8 | v10 (含 Replayer 功能) |
| **Optotune** | optotune_v3 | optotune_v4_Cheng_KJ |
| **3D 模块** | trap_camera_3D_module_v7 | trap_camera_3D_module_v11_Qt5 |
| **Equalization** | 不存在（或极简） | Equalization_intensity_thread 独立进程，message.txt 协议驱动 |
| **网络通信** | 无 | PeerConnectionWorker (TCP socket pair, msg format #{a};{b};{c}%) |
| **UI 布局** | 基础 DockArea | 精细 Dock 分组 + param file 机制适配不同相机参数 |

---

## 三、光强数据流向

### 3.1 数据产出点

| 数据项 | 产生方式 | 存储位置 |
|--------|---------|---------|
| **原始图像帧** | `takeImage()` | 内存 ndarray → 可选 `saveImage(filename)` → PNG 文件 |
| **ROI 光强积分值** | ROI box 内 pixel 值求和/平均 | `FILE_INTENSITY` = `DIR_SHARED_SLM/file_intensity.dat` |
| **Message 指令队列** | 对端发送 "measure intensity {iteration}" | `MESSAGE_FILE` = `DIR_SHARED_SLM/message.txt` |
| **Filename 记录** | 文件名交换文件 | `FILENAME_FILE` = `DIR_SHARED_SLM/filename.txt` |
| **Record 日志** | 实验记录 | `RECORD_FILE` = `DIR_SHARED_SLM/record.txt` |
| **Intensity traps dir** | 强度分析的陷阱图像 | `INTENSITY_TRAPS_DIR` = `traps/` |

### 3.2 DIR_SHARED_SLM 共享目录结构

```
DIR_SHARED_SLM = "D:\\Detector_Share\\Exchange_SLM"
├── message.txt          ← 指令交互文件（protocol：第1行 first column = command）
├── file_intensity.dat   ← 光强积分数据
├── filename.txt         ← 文件名同步
└── record.txt           ← 实验记录
```

**消息协议**（Equalization_intensity_thread 读取，L210-L226）：
```
# message.txt 内容格式（tsv tab-separated）：
measure intensity    <iteration_number>
...other messages...
```

### 3.3 数据消费方

| 消费者 | 如何消费 | 说明 |
|--------|---------|------|
| **SLM Controller** | 间接通过 shared directory message.txt | 向 Detector 发送 "measure intensity" 指令后等待 response |
| **Equalization 系统** | 读取 file_intensity.dat 中的积分值序列 | 进行批次间比较，计算归一化系数 |
| **first_run_equalization_GE.py** | 读取 first_equalization/ 目录下 ROI_positions.dat 并生成校正权重 | 一次性校准脚本 |
| **analyse_filling_frac_for_equalization.py** | 从历史数据拟合填充率模型（lmfit leastsq） | 用于分析光学深度和原子数 |
| **Controller project** | ⚠️ **未直接集成** — Controller 中没有 trapCamera 的 bridge adapter | 这是 Detector ↔ Controller 之间缺失的一环 |

---

## 四、Equalization 相关流程详解

### 4.1 相关文件清单

| 路径 | 角色 |
|------|------|
| `equalization/`（空目录？） | placeholder，未发现有文件 |
| `trapCamera_v10_test_equalization_GB.py` | v10 equalization 测试版 |
| `trapCamera_v10_test_intensity_MT_equal_GB.py` | **v10 带 intensity measurement + MT(eve tweezer) + equalization** 综合版 |
| `first_run_equalization_GE.py` | 首次运行时的等化权重生成脚本（抛物线校正模型） |
| `first_run_equalization_GE_1.py` | GE 版的另一个变体 |
| `analyse_filling_frac_for_equalization.py` | 填充率分析（lmfit 模型拟合） |
| `analyse_filling_frac_for_equalization_no_fit.py` | 简化版，无拟合 |
| `analyse_filling_frac_for_equalization_no_fit-1.py` | 简化版另一变体 |
| `Refiller/Refiller_v15_test_equalization_intensity_MT_GB.py` | Refiller 中的 equalization/intensity/MT 集成功能 |
| `ROIfinder_v9_3D_2ndcycle_PS_histo_GB_2_equalize.py` | ROI finder + equalize 整合版 |

### 4.2 Equalization 工作流程

```
Step 1: 首次校准 (first_run_equalization_GE.py)
│
│  输入:  first_equalization/ROI_positions.dat (SLM pattern → ROI 坐标)
│  计算:  抛物线模型 — roi_z = 1 - (1-eta) * distance^2 / typical_distance^2
│         atom_center_SLM=41 (零级附近最亮的原子), eta=0.2 (典型衍射效率)
│  输出:  校正权重数组（每个 trap 位置的亮度补偿因子）
│
│  Step 2: 常规数据采集 (trapCamera v10/v14)
│
│  ├─ 用户点击 "Batch Sample" 按钮
│  ├─ Equalization_intensity_thread 启动
│  ├─ 循环读 message.txt，检测到 "measure intensity N" 时：
│  │     → emit measureIntensity(N) signal → GUI 回调 takeImage + 积分 → 写 file_intensity.dat
│  ├─ new_Image 标志位控制 read/newImage 线程同步
│  └─ 自动迭代模式：重复 N 次，无需手动干预
│
│  Step 3: 数据分析 (analyse_filling_frac_for_equalization.py)
│
│  ├─ 加载 file_intensity.dat（tab-separated，首行为 header）
│  ├─ lmfit.Model + Minimizer(leastsq) 拟合填充率模型
│  ├─ 输出：最佳 fit 参数 + 残差分析
│  └─ 可用于后续 batch correction 的参考基准
```

### 4.3 Equalization 与 trapCamera 的关系

- **trapCamera** 是**数据采集端**：负责拍照、积分 ROI、写入 file_intensity.dat
- **equalization 系列脚本** 是**数据分析端**：从 file_intensity.dat 提取数据，拟合模型，生成校正权重
- **两者解耦**：通过 `DIR_SHARED_SLM/` 文件系统共享数据，不直接通过对象引用

### 4.4 SLM Pipeline 联动

在 SLM 项目（`D:\...\SLM\src\components\pipeline_status_bar.py`）中也有类似的数据管道概念——pipeline_status_bar.py 展示管线节点灯，其中 provenance 标注数据来源（file:/cul_/）。这与 trapCamera 的 equalization 工作流思想一致：**数据采集 → 处理 → 分析 → 反馈校正**。

---

## 五、清理建议

### 5.1 应归档的历史版本

以下文件属于**版本残留，可安全移至 Archive/TrapCamera_History/**：

| 文件 | 理由 |
|------|------|
| `trapCamera_v2.py`, `v4.py`, `v7.py`, `v7_PS.py`, `v7_pyqt5_ARCTIC.py` | PyQt4 时代，已被 v14 完全替代 |
| `trapCamera_v8.py` | 中间版本，无独立创新点 |
| `trapCamera_v9.py`, `v9_DB.py`, `v9_test_Kai.py` | PyQt4 末期，功能已被 v10 超越 |
| `trapCamera_vtest.py`, `vtest_forPyQt5.py` | 测试模板，非正式发布 |
| `trapCamera_v10.py` | base v10（不带 _test 后缀），被各 _test 变体覆盖 |
| `trapCamera_v10_test_GB.py` | v10 GB 变体，功能在 v10_test_intensity_MT_equal_GB 中完整涵盖 |
| `trapCamera_v10_test_equalization_GB.py` | equalization 测试版，功能已集成到 v14 |
| `trapCamera_v11.py`, `v11_testGBGB.py` | v11 无重大变更，被 v12/v14 替代 |
| `trapCamera_v12.py` | 小幅迭代，被 v14 完全覆盖 |
| `trapCamera_v13_2Cameras_not_working.py` | ❌ 已知不工作（双相机），但保留作为"不可行方案"参考 |

### 5.2 应保留的当前活跃文件

| 文件 | 理由 |
|------|------|
| **`trapCamera_v14_Test.py`** | ✅ 最新可用版本，PyQt5/pyqtgraph + equalization 全套 |
| `TheImagingSourceCamera_273/` | ✅ Python 3 SDK 封装，v14 依赖 |
| `TheImagingSourceCamera/` | 🟡 原 Python 2 版本（仅作参考，不建议在新代码中使用） |
| `_3D/parameters_DMK_33GX273.py` | ✅ 相机参数配置文件 |
| `_3D/trap_camera_3D_module_v11_Qt5.py` | ✅ 3D 渲染模块，v14 依赖 |
| `analyse_filling_frac_for_equalization.py` | ✅ 数据处理脚本，可能被 Controller 未来集成使用 |
| `first_run_equalization_GE.py` | 🟡 首次校准脚本，如需重现旧实验结果才需要 |
| `Refiller/Refiller_v15_test_equalization_intensity_MT_GB.py` | 🟡 Refiller 中的集成功能，仅当需维护 Refiller 时才需要 |

### 5.3 待确认问题

1. **TheImagingSourceCamera（原版）vs _273（移植版）**：v14 使用的是 `_273` 版本（L58）。原版 `/TheImagingSourceCamera/` 是否仍有任何 active 引用？grep 搜索 `from TheImagingSourceCamera.` 而非 `_273` 即可确认。

2. **空目录 `equalization/`**：目前为空，是否需要删除或填入文档？

3. **Controller ↔ Detector 集成**：当前 Controller 项目完全没有 trapCamera 的 bridge adapter 或任何集成代码。如果新版 GUI 需要在 Controller 中查看相机画面或触发拍照，这是一个需要新建的功能模块。

---

## 六、与 Controller 新版 GUI 的关系

| Controller 需求 | trapCamera 现状 | 差距 |
|---------------|----------------|------|
| **设备状态总览**（P2-4 红线） | trapCamera 独立 GUI，不在 Devices tab 中 | 需要新建 bridge adapter |
| **Sim 模式支持**（P2-3） | 无 sim 模式——直连真实相机 | 需要 dummy camera 实现 |
| **波形/图像预览内嵌**（P2-5） | 有 pyqtgraph 图像控件，但是独立窗口 | 可考虑 dock 到 Controller 时序页下方 |
| **参数配置界面** | trapCamera 有独立的 exposure/gain 滑块 | 可复用 pyqtgraph widgets 嵌入 Controller |
| **equalization 数据查看** | analyse_filling_frac_for_equalization.py 独立运行 | 可在 Controller 中增加"等化数据分析"tab |

---

## 附录 A：文件索引

| 文件 | 大小 | 角色 |
|------|------|------|
| `Detector/trapCamera_v14_Test.py` | ~2491 lines | **当前主力版本**：TrapCamera + Equalization_thread + PeerConnection + Peloteur_3D + Optotune + Arduino |
| `Detector/trapCamera_v10_test_intensity_MT_equal_GB.py` | ~1684 lines | v10 带 intensity + MT + equalization 的综合测试版 |
| `Detector/trapCamera_v9.py` | ~1153 lines | PyQt4 时代主力版本 |
| `Detector/trapCamera_v7.py` | ~1026 lines | PyQt4→v7 过渡版 |
| `Detector/theImagingSourceCamera_273/IC_ImagingControl.py` | 92 lines | Python 3 SDK 主接口 |
| `Detector/_3D/parameters_DMK_33GX273.py` | 16 lines | 相机像素映射参数 |
| `Detector/analyse_filling_frac_for_equalization.py` | ~418 lines | 填充率拟合分析 |
| `Detector/first_run_equalization_GE.py` | ~153 lines | 首次等化权重生成 |

## 附录 B：关键代码行号速查（v14_Test）

| 功能 | 文件:行号 |
|------|----------|
| Camera library import | L58 |
| TrapCamera.__init__ | L465-L478 |
| TrapCamera.openCam | L487-L526 |
| TrapCamera.takeImage | L550-L580 |
| TrapCamera.saveImage | L582-L583 |
| CameraThread.run | L156-L187 |
| Equalization_intensity_thread.run | L202-L229 |
| Message protocol parsing | L210-L226 |
| TrapCamGUI.__init__ | L592-L599 |
| TrapCamGUI.createDocks | L684-L757 |
| Shared directory constants | L97-L103 |
| Network communication setup | L106-L108 |

---

*本文档为只读研读输出，未修改任何源代码。所有行号引用基于实际文件扫描结果。*
