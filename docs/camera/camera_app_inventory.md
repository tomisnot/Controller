# 相机应用梳理（块 2 · trapCamera_v2）

> 目标文件：`TheImagingSourceCamera/trapCamera_v2.py`（1041 行）
> 依赖目录：`TheImagingSourceCamera/`（vendored 三方库：IC_ImagingControl / IC_Camera / IC_GrabberDLL / IC_Property / IC_Structures / IC_Exception）
> 文档目的：trapCamera_v2 应用结构图 + 与 Controller 交互点 + 可复用函数清单 + 潜在问题清单
> 状态：v0.1 纯只读梳理（**C2 块 2 产出**；不修复代码，仅记录事实）
> 关联：`docs/independent_devices.md`（t89 S3 三级形态 · independent 入口块）

---

## 1. 文件身份与定位

- **路径**：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\TheImagingSourceCamera\trapCamera_v2.py`
- **作者/日期**：`Created on Tue Apr 12 14:34:22 2016 @author: Sylvain`（文件头 1-6 行）
- **历史声明（21-28 行）**：v2 相对 v1 改进点是用 `interp2d` 插值函数（取代线性拟合）将"arduino bit → pixel"做反查，修正 1-2% 偏差，避免移动 tweezer 偶尔瞄不准陷阱
- **遗留 TODO（30-33 行）**：`CRASH WHEN CAMERA WAS UNPLUGGED`（2016 至今未修）

> 注：仓库存在版本链 `v2 → ... → v14_Test`（位于外部 `Detector/trapCamera_v*.py`），当前 Controller vendored 的仅此一版 v2；`devices/independent.py` 配置的 launch 指向 `trapCamera_v14_Test`（不在 Controller 内），由外部独立程序提供。

---

## 2. 类结构图

```
trapCamera_v2.py (1041 lines)
├── 常量 PIXEL_TO_UM = 89.4/1000            # 58 行（pixel → μm 换算系数，相机相关）
│
├── class CameraThread(QtCore.QThread)      # 60-99 行（采集线程）
│   ├── __init__(cam)                        # 61-67：保存 TrapCamera.cam；videoRunning=False
│   ├── run()                                # 72-74：启动 → keepAcquiringImages
│   ├── keepAcquiringImages()                # 76-99：register callback → reset → send_trigger
│   │                                            → wait_til_frame_ready(3000ms) →
│   │                                            get_image_data → flipud/rot90 → emit('updateFrame(...)')
│   │                                       # 99 行：QtCore.QTimer.singleShot(0, ...) 递归调度
│   └── __del__()                            # 69-70：self.wait()
│
├── class TrapCamera()                       # 101-192 行（纯相机操作封装）
│   ├── __init__()                           # 103-114：IC_ImagingControl + init_library + gmin/gmax/emin/emax 默认值
│   ├── startLive()                          # 116-117：start_live(show_display=True)
│   ├── stopLive()                           # 119-120：stop_live
│   ├── openCam()                            # 122-145：get_unique_device_names → get_device → open
│   │                                       #       → setExposure(-12) + setGain(gmin)
│   │                                       #       → list_video_formats → set_video_format(formats[0])
│   │                                       #       → enable_continuous_mode(True) → start_live(False)
│   │                                       #       → enable_trigger(True) → register_frame_ready_callback
│   ├── closeCam()                           # 147-149：cam.close()
│   ├── setExposure(exposure=0)              # 151-157：min/max 重读 → clamp → cam.exposure.value = exposure
│   ├── setGain(gain=0)                      # 159-165：min/max 重读 → clamp → cam.gain.value = gain
│   ├── takeImage()                          # 167-188：reset → send_trigger → wait 3000ms → get_image_data
│   │                                       #       → flipud → [:,:,0] → rot90(-1) → return
│   └── __del__()                            # 190-192：close_library + del self（注意：del self 在 __del__ 中无意义）
│
└── class TrapCamGUI(QtGui.QMainWindow)      # 194-1018 行（PyQt4 全功能 GUI 应用）
    ├── __init__() / initUI()                # 196-257：建 Camera + CameraThread + 2 路 Arduino +
    │                                            默认参数（n_line/n_column/N_main/N_reservoir）+ createDocks + show
    ├── createDocks()                        # 259-554：建 6 个 dock + 2 个 Arduino 子 dock
    │   ├── d1 Camera Image      (259-328)   #   pyqtgraph ViewBox + ImageItem + crosshair + 横向/纵向 cut plot
    │   ├── d2 Camera Control    (330-352)   #   Open / Take Image / Close Camera 按钮
    │   ├── d3 Finding traps     (354-434)   #   阈值滑条 + Find single spot / Find Traps / Save Traps
    │   │                                       + Bravais/Circles 单选 + n_line/n_column/N_main/N_reservoir 输入
    │   │                                       + AB 距离显示
    │   ├── d4 Video Control     (436-485)   #   Start/Stop Video + Exposure/Gain 滑条与文本框
    │   │                                       # 480 行：作者自注 #DOES NOT WORK... DONT KNOW WHY
    │   ├── d5 Fitted traps      (487-502)   #   matplotlib scatter canvas
    │   └── d6 Moveable tweezer  (504-554)   #   Scan Tweezer (n step) + Vert/Horiz 频段
    │                                            + Go to trap / Go to pixel + Create/Load 插值函数
    │
    ├── 相机控制回调
    │   ├── openCam()                         # 556-562：cam.openCam + 启 Arduino 串口 + startVideo
    │   ├── closeCam()                        # 564-570：stopVideo + cam.closeCam + 关 Arduino 串口
    │   ├── takeImage()                       # 572-576：cam.takeImage + showImage，返回 dataArray
    │   ├── showImage(image)                  # 578-579：imageVideoFrame.setImage(image)
    │   ├── startVideo() / stopVideo()        # 581-609：建 CameraThread → connect SIGNAL updateFrame → frameAcquired
    │   ├── fixRange()                        # 611-614：水平/纵向 cut plot X/Y range 重置为 [0,256]
    │   ├── updateExposure()                  # 617-620：文本框 → 滑条 + setExposure
    │   ├── updateExposureSlider()            # 622-625：滑条 → 文本框 + setExposure
    │   ├── updateGain()                      # 627-630：文本框 → 滑条 + setGain
    │   └── updateGainSlider()                # 632-635：滑条 → 文本框 + setExposure（注意：调用的是 setExposure，**bug**）
    │
    ├── 鼠标交互
    │   ├── mouseClicked()                    # 650-654：翻转 mouseBlock_bool（点窗口切"是否跟随鼠标"）
    │   ├── mouseMoved(evt)                   # 656-683：vLine/hLine/crosshair_label 跟手 + 更新 Y_index/X_index + cut plot
    │   └── frameAcquired(image)              # 685-693：dataArray = image + showImage + 刷新 cut
    │
    ├── 陷阱定位 / 二值化
    │   ├── binarySliderMoved()               # 695-697：调阈值刷新二值图
    │   ├── getBinaryImage(dataArray,thr)     # 699-701：return (dataArray > threshold).astype(int)
    │   ├── findSpotCoordinates()             # 703-707：orderingFunc.getMaximumPosition + 打印时间戳
    │   ├── trapDistance()                    # 709-718：A/B 索引 → trapsPositions → 距离（μm）显示
    │   ├── autosetTrapsClicked()             # 720-750：二值化 → autosetTraps → 按 radio 选 orderTraps/orderTrapsCircles
    │   │                                       → scatterPlotTraps
    │   ├── saveTrapsPositions()              # 752-768：写 traps.dat（tab 分隔；带 header）
    │   ├── loadTrapsPositions()              # 770-780：读 traps.dat（**未被任何 UI 按钮调用，见 §6**）
    │   └── scatterPlotTraps()                # 782-822：clear → scatter → annotate → set_xlim/ylim → draw
    │
    ├── 可移动 tweezer
    │   ├── scanMoveTweezer()                 # 824-864：双重 for 扫垂直/水平频率 → Arduino 写值 → 拍图
    │   │                                       → getMaximumPosition → 写 scan.dat
    │   ├── goToTrap()                        # 866-874：trap 索引 → pixel → goToPixel
    │   ├── goToPixel_clicked()               # 876-879：取 X/Z 文本 → goToPixel
    │   ├── goToPixel(pix_x, pix_z)           # 881-890：用 pixel_to_bit_horizontal/vertical 插值
    │   │                                       → 写 Arduino sld0
    │   ├── createInterpolatingFunction_clicked()  # 892-893
    │   ├── createInterpolatingFunction(n=10) # 895-1007：读 scan.dat → reshape(n,n,5)
    │   │                                       → interp2d(linear) × 2
    │   │                                       → 4 子图 pcolor 显示 + np.save interpolating_coeff_HORIZ/VERT
    │   └── loadInterpolatingFunction()       # 1009-1010：调 generalFunc.loadInterpolatingFunctions
    │
    └── __del__()                            # 1012-1018：plt.close + del cam/thread/arduinos/self
│
└── def trapCamera_main()                    # 1020-1036：起 QApplication + 任务栏 AppUserModelID（Win7/10）
                                                + TrapCamGUI() + exec_() + try/except/finally del
└── if __name__ == '__main__'                # 1039-1041：trapCamera_main()  # 旧版"Wrong file dude"已注掉
```

---

## 3. 与 Controller 的交互点（grep 证据）

> 关键事实：**Controller 没有任何 .py 文件 `import trapCamera_v2` 或 `from TheImagingSourceCamera.trapCamera_v2 import ...`**（grep 全仓库 0 直接 import）。trapCamera_v2 是**自包含独立程序**，通过 `python TheImagingSourceCamera/trapCamera_v2.py` 单独启动。

### 3.1 与 Controller 主程序的耦合点（grep 21 条命中，分类如下）

| 类别 | 命中位置 | 引用文本 | 性质 |
|------|----------|----------|------|
| 入口块装配 | `devices/independent.py` L29-35 | `"trapCamera": dict(kind="independent", program="trapCamera", launch=["trapCamera_v14_Test"], status_source=None, ...)` | **间接引用** —— 设备名"trapCamera" + launch 指向外部 v14 |
| 入口块装配 | `gui/widgets/independent_ui.py` L5, L45 | 注释提及"Detector/trapCamera/SLM"；tooltips 也含"Detector/trapCamera/SLM" | UI 文本，**不引用 v2** |
| 设备页装配 | `gui/device_page.py` L126, L47 | 注释 + `from gui.widgets.independent_ui import IndependentUI` | 走 IndependentUI 通用体，**不引用 v2** |
| 烟测断言 | `sim/independent_devices_smoke.py` L6, L76-77 | I1 断言"独立块 = Detector/trapCamera/SLM" | 字符串断言 |
| 门禁 | `tools/gates.py` L65 | `sim/independent_devices_smoke.py` 列入 G1b | 烟测挂载点 |
| 烟测 | `tools/gui_block_grid_smoke.py` L519, L523-524 | 15 节 I1 断言 | 字符串断言 |
| 模块自身 | `TheImagingSourceCamera/trapCamera_v2.py` L48, L1020, L1026, L1041 | 自身 import + 入口函数 + taskbar id + main | 自闭合 |
| vendored 库 | `TheImagingSourceCamera/IC_ImagingControl.py` L8 | `class IC_ImagingControl` 被 v2 用 | 子模块 |

### 3.2 结论

- **trapCamera_v2 与 Controller 主程序的耦合 = 0**（无 import、无 socket、无共享文件）。
- 它经 `devices/independent.py` 间接被"声明"为设备，但 Controller **只生成一个独立入口块**（状态灯 + 打开程序按钮），**不会执行 v2 任何一行代码**。
- launch 指向的 `trapCamera_v14_Test`（外部 Detector 目录下）才是实际启动的版本（v2 仅是 vendored 的旧版副本，已基本停用，详见 §6 风险）。

### 3.3 与"Refiller"子系统的耦合（v2 内部 import）

- L51 `from Refiller.Arduino_forRefiller_v6 import Arduino`
- L52 `from Refiller import orderingFunc`

⚠️ **这两条 import 在 Controller 项目内解析失败**——`Controller/` 树下没有 `Refiller/` 子目录（glob 验证），也没有 `Arduino_forRefiller_v6.py` 文件。这意味着 **`python TheImagingSourceCamera/trapCamera_v2.py` 在当前 Controller 工作目录下会因 ImportError 立即崩**（除非用 `path_setup.py` 把外部 `Detector/` 注入 sys.path）。

---

## 4. 可复用函数清单（从 v2 提取的资产）

> 这些是**对外**有意义的纯函数/方法，可被未来 trapCamera 重构或独立复用的资产。

| 类别 | 函数 | 位置 | 复用价值 |
|------|------|------|----------|
| **相机线程** | `CameraThread.__init__/__del__/run/keepAcquiringImages` | 60-99 | ✅ 线程化采集（trigger→wait 3000ms→flipud/rot90）模式可移植到 PyQt5/PySide 版本 |
| **相机控制** | `TrapCamera.__init__/openCam/closeCam/startLive/stopLive/setExposure/setGain/takeImage/__del__` | 101-192 | ✅ 极简 IC 相机封装（不含 GUI）——可作独立模块重用 |
| **图像取色** | `takeImage()` 内的 `flipud + [:,:,0] + rot90(-1)` | 183-186 | ✅ 图像朝向标准化（NOTE 27-28 行的"UP DOWN"约定实现） |
| **二值化** | `getBinaryImage(dataArray, threshold)` | 699-701 | ✅ 阈值二值化（输入 → int 0/1 数组） |
| **相机集成** | `TrapCamGUI.openCam/closeCam/takeImage/startVideo/stopVideo/frameAcquired` | 556-609, 685-693 | 🟡 整套 Qt4 交互，重写为 Qt5 时可参考事件流 |
| **陷阱排序桥** | `autosetTrapsClicked/saveTrapsPositions/scatterPlotTraps` | 720-822 | 🟡 依赖 `orderingFunc`（Refiller）；移植需要重写 Refiller 端 |
| **移动 tweezer** | `scanMoveTweezer/createInterpolatingFunction/goToPixel` | 824-1007 | 🟡 完整 2D 频段→像素反查流水线（arduino 写值 + 拍图 + 拟合） |
| **入口** | `trapCamera_main()` | 1020-1036 | ✅ 起 QApplication + Windows AppUserModelID 标准做法 |

---

## 5. 主流程（TrapCamGUI 端到端）

```
__main__
  └─→ trapCamera_main()                            [1020]
        ├─→ QApplication([])
        ├─→ SetCurrentProcessExplicitAppUserModelID('trapCamera_main')   # Win 任务栏
        └─→ TrapCamGUI()                            [194]
              └─→ initUI()                          [205]
                    ├─→ TrapCamera()                [103]   # 相机实例（ic_ic.init_library）
                    ├─→ CameraThread(cam)           [60]    # 占位线程，startVideo 时才用
                    ├─→ Arduino(orient=vertical)    [L51 import Refiller.Arduino_forRefiller_v6]
                    ├─→ Arduino(orient=horizontal)
                    └─→ createDocks()               [259]   # 6 个 dock + 2 Arduino 子 dock

用户操作路径 1：开相机
  openCam() [556]
    └─→ cam.openCam() [122]  # 选第一台 cam → 最小 exposure/gain → 选第一格式 → start_live → enable_trigger
    └─→ arduino_*.openSerialConnection()
    └─→ startVideo() [581]
          └─→ CameraThread(cam) 新建
          └─→ connect SIGNAL('updateFrame(PyQt_PyObject)') → frameAcquired
          └─→ cameraThread.start()  → keepAcquiringImages [76]
                └─→ send_trigger → wait_til_frame_ready(3000) → get_image_data
                └─→ flipud + [:,:,0] + rot90(-1) → emit updateFrame
                └─→ QtCore.QTimer.singleShot(0, keepAcquiringImages)  # 递归

用户操作路径 2：拍单张
  takeImage() [572]
    └─→ cam.takeImage() [167]  # send_trigger → wait 3000 → get_image_data → flipud/rot90
    └─→ showImage(dataArray) [578]

用户操作路径 3：扫移动 tweezer
  scanMoveTweezer() [824]
    └─→ for freq_v in scanFreq_vert:
           for freq_h in scanFreq_horiz:
             arduino_vertical.DAC0_edit.setText(freq_v) → lineEditValueChanged
             arduino_horizontal.DAC0_edit.setText(freq_h) → lineEditValueChanged
             time.sleep(0.01)
             dataArray = self.takeImage()
             x, z, max = orderingFunc.getMaximumPosition(dataArray)
             append [freq_h, freq_v, x, z, max] → scan.dat

用户操作路径 4：建插值函数
  createInterpolatingFunction(n=10) [895]
    └─→ generalFunc.load('scan.dat') → reshape(n,n,5)
    └─→ interp2d(pix_x, pix_z, horiz_bit, kind='linear')  → pixel_to_bit_horizontal
    └─→ interp2d(pix_x, pix_z, vert_bit, kind='linear')   → pixel_to_bit_vertical
    └─→ np.save('interpolating_coeff_HORIZ.npy', .tck)
    └─→ np.save('interpolating_coeff_VERT.npy',  .tck)
    └─→ plt.show()  # 4 子图 pcolor（横/纵 扫描 vs 插值）

用户操作路径 5：移到指定 pixel
  goToPixel(x, z) [881]
    └─→ horiz_bit = pixel_to_bit_horizontal(x, z)
    └─→ vert_bit  = pixel_to_bit_vertical(x, z)
    └─→ arduino_horizontal.sld0.setValue(horiz_bit)
    └─→ arduino_vertical.sld0.setValue(vert_bit)
```

---

## 6. 潜在问题清单（事实记录，不修）

| 编号 | 行号 | 类别 | 问题 | 风险/影响 |
|------|------|------|------|-----------|
| **P1** | 30-33 | TODO | 作者留的 "CRASH WHEN CAMERA WAS UNPLUGGED" 9 年未修 | 真机拔相机时整个程序崩，无 graceful shutdown |
| **P2** | 35-46 | import 不可解析 | `from PyQt4.Qt import Qt` / `from pyqtgraph.Qt import QtCore, QtGui` / `import pyqtgraph.dockarea` —— 当前 Controller 已是 **PyQt5**，主仓库无 PyQt4；裸跑 v2 会 `ImportError: No module named PyQt4.Qt` | v2 在当前环境**无法独立启动**；与 launch 指向的 `trapCamera_v14_Test`（PyQt5）已是不同技术栈 |
| **P3** | 51-52 | import 不可解析 | `from Refiller.Arduino_forRefiller_v6 import Arduino` + `from Refiller import orderingFunc` —— Controller 树**没有 `Refiller/` 子目录**（外部 `Detector/` 才有） | 当前 Controller 路径下跑 v2 必然 ImportError；必须先把外部 Detector 加入 sys.path（通过 `path_setup.py` 或 PYTHONPATH） |
| **P4** | 54 | import 不可解析 | `import generalFunc`（绝对导入，无 `from`）—— 当前仅 `lib/generalFunc.py` 存在 | 当前目录不在 sys.path 时 ImportError；可能需要 `from .lib import generalFunc` 之类 |
| **P5** | 60-99 | Qt4 旧 API | `QtCore.QThread` 旧式构造 + `self.emit(QtCore.SIGNAL(...))` —— 在 PyQt5 应是 `pyqtSignal` | 真机若 v2 仍想用 PyQt4，pyqtgraph.dockarea 0.x 兼容；想迁 PyQt5 要重写 |
| **P6** | 101-192 | `TrapCamera.__del__` L190-192 | `self.ic_ic.close_library()` 后 `del self` —— 在 `__del__` 中 `del self` 是不安全操作 | 关闭顺序异常时易导致回调中 `self` 已死引用 |
| **P7** | 226, 224, 225 | 初始化噪声 | `self.dataArray / self.trapImage_binary` 初值用 `np.random.normal(size=(512,512))` —— 启动瞬间显示的是**随机噪声** | 不致命但显得"未初始化" |
| **P8** | 480 | 作者自注 | `# DOES NOT WORK... DONT KNOW WHY` —— 增益滑条/文本框虽画在 dock4，**但 updateGainSlider (L632-635) 调用的是 `self.cam.setExposure(gain)`** | **这是真 bug**：滑动 gain 实际改的是 exposure（见 P9） |
| **P9** | 635 | **Bug** | `self.cam.setExposure(gain)` —— 应是 `self.cam.setGain(gain)` | Gain 滑条改的却是 exposure，纯笔误（10 年未发现？可能因为同时操作都偏小没暴露） |
| **P10** | 632-633 | Bug 配套 | `gain = int(self.sldGain.value())` —— `int()` 无兜底，文本输入 `1.5` 之类会 `ValueError` | 用户输入小数时崩 |
| **P11** | 226-227 | 状态机 | `self.mouseBlock_bool` 初始 False + 点击翻转 —— 但 d2 dock 关闭相机不会重置 | 关闭后鼠标还跟着画十字，无意义但不致命 |
| **P12** | 609 | 资源清理 | `self.cameraThread = []`（用空 list 占位），但下一行若 startVideo 不重建 Thread（只复用占位 list）会报 `TypeError: cannot start a list` | 关闭相机后再次 start 必然崩 |
| **P13** | 770-780 | 死代码 | `loadTrapsPositions()` 没有任何按钮 connect —— traps.dat 只写不读 | 删/留待定 |
| **P14** | 803-809 | 列表不清 | `self.trapsLabel.append(traplabel)` 但 `scatterPlotTraps` 入口处**没清空** trapsLabel | 多次 Find Traps 后标签累积（虽然 ax_scatter.clear() 救场） |
| **P15** | 224-238 | 硬编码 | n_line/n_column/N_main/N_reservoir 默认值硬编 4/4/12/12，'triangular' 注释但代码里 'triangular' 没被使用（只 `self.structure = 'triangular'`） | 'triangular' 字段**死** |
| **P16** | 213-214 | 死代码 | `self.conversion_vertical = 0.1206 #OBSOLETE` + `self.conversion_horizontal = -0.1218 #OBSOLETE` —— 从未被引用 | 删 |
| **P17** | 1013-1018 | 资源 | `__del__` 同时 `del self` —— 重复 del，等价 no-op | 风格问题 |
| **P18** | 1030-1036 | 入口 | `try: ret = app.exec_() / except / finally: del trapCamGUI` —— `exec_` 本身在 Windows 抛 `SystemExit`（Ctrl+C），不会进 except | 注释/意图与实际不一致 |
| **P19** | 480, 758, 776, 862, 1005, 1006 | I/O 路径 | 所有文件都是**相对路径**（'traps.dat' / 'scan.dat' / 'interpolating_coeff_*.npy'）—— 跑 v2 的 cwd 一变文件就读写错地方 | 鲁棒性问题；与 launch 进程 cwd 强耦合 |
| **P20** | 1014-1017 | 顺序 | `__del__` 里 `del self.cam` → `del self.cameraThread` —— 顺序里 cam 在 thread 之前关闭，但 thread 还在 emit 回调时调 cam 会 crash | 与 P6 联动：线程未 stopVideo 就被 del |
| **P21** | 99 | 调度 | `QtCore.QTimer.singleShot(0, self.keepAcquiringImages)` —— 0 ms 递归近似轮询，但若 keepAcquiringImages 本身耗时 > 1 frame 时间会堆积 | CPU 占用与相机帧率耦合，可能 100% 占用 |
| **P22** | 779 | 类型 | `data = np.asarray(data).astype(np.float).astype(np.int)` —— 先转 float 再转 int，**等同 astype(int)**，且小数会被截断而非四舍五入 | 死代码 + 精度提示 |
| **P23** | 32 | TODO 残留 | "NEED NOTE ON IMAGE CONVENTION PLOT UP DOWN...." | 文档缺位（flipud+rot90(-1) 是约定，但**没 README 说明**） |
| **P24** | 213-221 | Arduino 参数 | arduino_horiz_0/arduino_vert_0/ampl_horizontal/... 全部硬编默认值且无 UI 入口可改 | 死参数，需手动改代码才能换实验台 |
| **P25** | 1012-1018 | QObject 析构 | `del self` 在 QObject 子类的 `__del__` 中是反模式（Qt 析构应走 `deleteLater`） | 关闭时偶尔段错误 |

---

## 7. 关键事实小结

1. **trapCamera_v2.py = 独立 GUI 程序**（1041 行，3 个类 + 1 个 main），不是 Controller 主程序的模块。
2. **Controller 实际启动的版本是 `trapCamera_v14_Test`**（外部 Detector 目录下，PyQt5）—— v2 只是 vendored 旧版副本，与 v14 在技术栈（PyQt4 vs PyQt5）、功能（v2 多了 traps 排序 + 移动 tweezer 完整流水线）上有显著差距。
3. **trapCamera_v2 在当前 Controller 工作目录下不可直接 `python TheImagingSourceCamera/trapCamera_v2.py` 运行** —— 缺 `Refiller.Arduino_forRefiller_v6` + `Refiller.orderingFunc` + `generalFunc`（绝对导入）+ `PyQt4` 4 项 import 失败。
4. **没有"GUI tab 引用 trapCamera_v2"**——v2 自带完整 6-dock PyQt4 主窗口；与 Controller 的 GUI 无任何耦合。
5. **存在 1 个明显 bug**（P9：gain 滑条改的是 exposure）+ 1 个潜在死代码（`loadTrapsPositions`）+ 1 个写不读的 `traps.dat`（P13）。
6. **作者遗留 9 年 TODO**："CRASH WHEN CAMERA WAS UNPLUGGED"（P1）。

---

## 8. 自检断言

- [x] **trapCamera_v2 类/方法全覆盖**：3 个类（`CameraThread` / `TrapCamera` / `TrapCamGUI`） + 1 个 main（`trapCamera_main`） + 1 个 main 守卫全部记录在 §2 结构图
- [x] **交互点 grep 证据**：§3.1 表 8 类命中位置 21 条 grep 全部覆盖（入口块 / 设备页 / 烟测 / 门禁 / 模块自身 / vendored 子模块）
- [x] **问题清单**：§6 列出 25 条事实问题（P1-P25），含 1 个确认 bug（P9）、1 个潜在 bug（P8）、3 类死代码（P13/P15/P16）、3 类 import 不可解析（P2/P3/P4）

> 文档生成路径：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\docs\camera_app_inventory.md`
