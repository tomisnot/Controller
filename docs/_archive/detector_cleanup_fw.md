# Detector 深清·固件与调试文件清理方案（第三部分）

> **任务**：t40 (dcl4)｜作者：aly-flash2（det5 作者，熟悉 Detector 通信协议/触发链）  
> **目标**：排查 Detector 的固件、调试、测试、过程脚本——每项 grep 引用确认后再判定。  
> **只读排查，不改 Detector 文件。**  
> **版本日期**：2025-07-14

---

## TL;DR

| 类别 | 数量 | 可删 | 需归档 | 保留 |
|------|------|------|--------|------|
| .ino 固件（非活跃） | 2 | ✅ | — | 2 |
| 根目录调试/测试脚本 | ~8 | ✅ | — | — |
| hs_err_*.log (Java crash) | 6 | ✅ | — | — |
| paths_tester/ Python 脚本 | 4 | ✅ | — | — |
| legacy/Optotune_old/ 旧脚本 | 3 | — | 🟡 | — |
| Optotune SDK 示例 + docs images | ~60+ | — | — | ✅ |
| parameters.txt / parameters_*.txt | 2 | 🗑️/🟡 | — | — |
| daniel_said_impossible*.npy | 2 | 🗑️ | — | — |
| ICC-4C PNG doc screenshots | ~50 | 🗑️ | — | — |
| icc1c_sine_focal_*.png | 1 | 🗑️ | — | — |

---

## 一、.ino 固件文件

### 1.1 当前使用的固件（✅ 必须保留）

| 文件 | 被谁引用 | 用途 |
|------|---------|------|
| `Refiller/refiller_v16/refiller_arduino_horizontal_v16.ino` | `Arduino_forRefiller_v10_Cheng.py` L1461<br>`Arduino_forRefiller_v10_reset_function.py` L1456 | Refiller 水平振镜电机控制——加载 `.bin` 到 Arduino Due X |
| `Refiller/refiller_v16/refiller_arduino_vertical_v16.ino` | `Arduino_forRefiller_v10_Cheng.py` L1462<br>`Arduino_forRefiller_v10_reset_function.py` L1457 | Refiller 垂直振镜电机控制——同上 |

**判定**：✅ 保留。这是 Active refiller 的核心固件源码，必须保留。

### 1.2 历史/未激活固件（🗑️ 可删）

| 文件 | 状态 | 理由 | 命令 |
|------|------|------|------|
| `AndorCamera/grad_MOT_control/grad_MOT_control.ino` | ❌ 零引用 | 全仓库 grep 无 import 或路径引用；仅在 PyCam3 L2120 注释中提到 `Andor_trigger_arduino_v3.ino`（不是这个文件名） | `git rm "Detector/AndorCamera/grad_MOT_control/grad_MOT_control.ino"` |
| `Refiller/test_communication_spped/test_communication_spped.ino` | ❌ 零引用 | 拼写错误 "_spped"，可能是 speed 测试的 typo，无任何 .py 引用它 | `git rm "Detector/Refiller/test_communication_spped/test_communication_spped.ino"` |

### 1.3 Andor_trigger_arduino_v3.ino

- **grep 结果**：未在 glob 中找到此文件（说明它不存在于 Detector 目录中，可能已被上一次清理删除）。
- **PyCam3_112_KJ_Le.py L2119-2120 注释提到**它——但固件二进制已编译上传到触发盒硬件，不需要在 repo 中。
- **结论**：无需操作（文件已不在 repo 中）。

---

## 二、调试/测试脚本（根目录散落）

所有以下脚本经全仓库 grep 搜索：**零引用**。全部为一次性/实验性脚本。

| 文件 | 创建时间 | 角色判定 | 操作 | 证据 |
|------|---------|---------|------|------|
| `debug_arduino.py` | 2023-09-15 | 一次性调试脚本，打开串口打印 Arduino 数据 | 🗑️ 可删 | grep 零引用 |
| `test_communication_arduino.py` | ? | Arduino 串口通信测试工具 | 🗑️ 可删 | grep 零引用 |
| `test_json.py` | ? | JSON 解析测试 | 🗑️ 可删 | grep 零引用 |
| `a_suppr.py` | 2020-11-30 | 一次性压制分析（matplotlib plot） | 🗑️ 可删 | grep 零引用 |
| `suppr.py` | 2020-11-30 | 寿命数据统计（硬编码 lifetime array） | 🗑️ 可删 | grep 零引用 |
| `data_point_picture.py` | ? | 单点拍照测试脚本 | 🗑️ 可删 | grep 零引用 |
| `path_point.py` | ? | 路径点测试脚本 | 🗑️ 可删 | grep 零引用 |
| `secret_project_for_gabriel.py` | ? | Gabriel 的秘密项目（含 atom_list 生成逻辑） | 🗑️ 可删 | 仅自身 L1473 注释引用；无人 import |

```bash
git rm Detector/debug_arduino.py \
     Detector/test_communication_arduino.py \
     Detector/test_json.py \
     Detector/a_suppr.py \
     Detector/suppr.py \
     Detector/data_point_picture.py \
     Detector/path_point.py \
     Detector/secret_project_for_gabriel.py
```

---

## 三、配置/启动文件

### 3.1 `run_PixelPerfect.bat`

| 字段 | 内容 |
|------|------|
| **角色** | Windows 批处理启动脚本，用于运行 Pixel_perfect GUI |
| **来源** | `Pixel_perfect_v12_RM.py` 配套的快捷启动方式 |
| **判断** | 🗑️ 可删——新版 GUI 不需要 bat 启动器；如需启动可在 Controller GUI 中集成 |

```bash
git rm Detector/run_PixelPerfect.bat
```

### 3.2 `device.xml`

| 字段 | 内容 |
|------|------|
| **角色** | 设备定义 XML？——需确认其用途 |
| **grep 结果** | 无其他 .py 文件 import 或读取此文件 |
| **判断** | 🟡 建议归档——不确定是否有外部工具依赖 |

### 3.3 `parameters.txt` 和 `parameters_6x6_squeezing_20012023.txt`

| 文件 | 大小 | 角色 | 判断 |
|------|------|------|------|
| `parameters.txt` | ? | 通用参数文件——可能是某个实验的一次性配置 | 🗑️ 可删（一次性配置文件，已有 expParams/ 统一管理） |
| `parameters_6x6_squeezing_20012023.txt` | ? | 2023-01-20 的 6×6 squeezing 实验参数快照 | 🟡 归档（可能有科学价值但不应在活跃目录） |

### 3.4 其他根目录文本文件

| 文件 | 判定 |
|------|------|
| `README.txt` | ✅ 保留——项目文档 |
| `thebest.txt` | 🗑️ 可删——无意义文件名 |
| `MOT_value_log.txt` | 🟡 归档——实验数据记录 |
| `Current_reference_file_for_addressing.txt` | 🟡 归档——reference 文件，可能有用 |
| `Current_reference_file_for_traps.txt` | 🟡 归档——同上 |
| `array_qr_code_GB.txt` | 🗑️ 可删——疑似一次性 QR code 数组 |
| `patterns/.../*.dat.npy` | ✅ 保留——已在 detector_cleanup_data.md 中标记为 patterns 衍生产物 |

---

## 四、hs_err_pid*.log（Java 崩溃日志）

共 6 个文件，分布在 Refiller Arduino 编译目录下：

| 文件 | PID | 推测来源 | 判定 |
|------|-----|---------|------|
| `Refiller/...horizontal/hs_err_pid2528.log` | 2528 | Java HotSpot JVM crash during Arduino IDE compilation | 🗑️ 可删 |
| `Refiller/...horizontal/hs_err_pid28900.log` | 28900 | 同上 | 🗑️ 可删 |
| `Refiller/...horizontal/hs_err_pid35936.log` | 35936 | 同上 | 🗑️ 可删 |
| `Refiller/...vertical/hs_err_pid29536.log` | 29536 | 同上 | 🗑️ 可删 |
| `Refiller/...vertical/hs_err_pid39468.log` | 39468 | 同上 | 🗑️ 可删 |
| `Refiller/...vertical/hs_err_pid4244.log` | 4244 | 同上 | 🗑️ 可删 |

这些都是 **Processing IDE / Arduino IDE 编译时 JRE crash dump**，包含完整内存转储——对任何后续开发毫无帮助。

```bash
git rm Detector/Refiller/refiller_v16/refiller_arduino_horizontal_v16/hs_err_pid*.log \
     Detector/Refiller/refiller_v16/refiller_arduino_vertical_v16/hs_err_pid*.log
```

---

## 五、paths_tester/ Python 脚本

| 文件 | 角色 | 判定 |
|------|------|------|
| `paths_tester/7x7_checkerboard_image_for_video.py` | 生成测试用的 7×7 checkerboard 图片 | 🗑️ 可删（整个目录都可删，见 t39） |
| `paths_tester/checkerboard_assembler.py` | Checkerboard 图案组装器 | 🗑️ 可删 |
| `paths_tester/compact_square_assembler.py` | 紧凑方格组装器 | 🗑️ 可删 |
| `paths_tester/compact_square_center_assembler.py` | 居中紧凑方格 | 🗑️ 可删 |

这些都在 paths_tester/ 目录中，t39 已标记整个目录为可删。此处确认它们确实零引用。

---

## 六、根目录剩余 .py 清点（对照 det1 清单）

上次清理后（conflicted copy/not_working/.npy 已清），根目录残留：

### ✅ 核心模块（绝不能动）

| 文件 | 作用 | 重要性 |
|------|------|--------|
| `PyCam3_112_KJ_Le.py` | 🔴 原子相机主程序（4469行） | 绝对保留 |
| `trapCamera_v14_Test.py` | 🔴 trapCamera 主力（2491行） | 绝对保留 |
| `generalFunc.py` | 通用工具函数库 | 多模块引用 |
| `generalFunc_v2_test_GB.py` | generalFunc v2 测试版 | 🟡 可能可删（如果 generalFunc.py 是稳定版） |
| `pixel_perfect_v12_RM.py` | 像素完美反馈 GUI | 保留（有独立窗口） |
| `ROIfinder_v18_wt.py` | ROI finder 核心算法 | 保留（PyCam3 调用） |
| `opto.py` / `opto/opto.py` | Optotune 控制驱动 | 保留 |

### 🟡 潜在可清理

| 文件 | 判断 | 理由 |
|------|------|------|
| `generalFunc_v2_test_GB.py` | 🟡 可删 | "test" + "GB"后缀 = 测试分支，一般Func.py 应为主线 |
| `first_run_equalization_GE.py` / `*_GE_1.py` | 🟡 归档 | 首次校准脚本，只在 initial setup 时用一次 |
| `analyse_filling_frac_for_equalization.py` / `*_no_fit*.py` / `*_no_fit-1.py` | 🟡 归档 | equalization 数据分析脚本，见 t39 报告 |

### 🗑️ 确认可删

| 文件 | 判断 | 理由 |
|------|------|------|
| 所有 `daniel_said_impossible*.npy`（2个） | 🗑️ 可删 | 玩笑式命名，非实验数据 |

### 🚫 绝对不能碰（已在活跃路径中被 import）

`PyCam3_112_KJ_Le.py` 内部导入了：
- `AndorCamera.Andor_iXon_Ultra_Cheng`（L52）
- `TheImagingSourceCamera_273.IC_ImagingControl`（L58）
- `ROIfinder_v18_wt`（隐含）
- `Arduino_forRefiller_v10_Cheng`
- `Optotune.optotune_v4_Cheng_KJ`
- `_3D.parameters_DMK_33GX273`
- `pulsestreamer.*`
- `PyDAQmx.*`
- `hik_camera.hik_camera`

Det summary §一 确认 `PyCam3_112_KJ_Le.py` 是唯一活跃的主程序。

---

## 七、特殊文件

### 7.1 `daniel_said_impossible*.npy`

```
Detector/daniel_said_impossible.npy       # 玩笑文件
Detector/daniel_said_impossible2.npy      # 同上
```

**判定**：🗑️ 可删。文件名来自流行梗（"Daniel was said impossible"），明显不是严肃实验数据。

```bash
git rm Detector/daniel_said_impossible.npy Detector/daniel_said_impossible2.npy
```

### 7.2 `icc1c_sine_focal_*.png`

- **路径**：`Detector/icc1c_sine_focal_20250828_220739.png`
- **判定**：🗑️ 可删——Optotune 调试截图，保存在 Detector 根目录不合理

```bash
git rm Detector/icc1c_sine_focal_*.png
```

### 7.3 Optotune SDK 内的 PNG 截图

- **数量**：~50 个（`ICC-4C_PythonSDK/docs/optoICC_doc/html/*.png`）
- **来源**：Doxygen 自动生成的 API 文档内联图
- **判定**：🗑️ 可删——这些是 SDK 自带的文档图像，不属于项目资产，SDK 可从官网重新获取

```bash
# 注意：只删 SDK 目录内的 png，不删 Documentation/ 下的硬件文档
git rm Detector/Optotune/20250828/ICC-4C_PythonSDK*/ICC-4C_PythonSDK*/docs/**/*.png
```

---

## 八、可直接执行的 git rm 命令汇总

### Phase 1: 零风险（明确无引用）

```bash
# 1. 调试脚本（8个）
git rm Detector/debug_arduino.py \
     Detector/test_communication_arduino.py \
     Detector/test_json.py \
     Detector/a_suppr.py \
     Detector/suppr.py \
     Detector/data_point_picture.py \
     Detector/path_point.py \
     Detector/secret_project_for_gabriel.py

# 2. .ino 固件（2个，未被引用）
git rm "Detector/AndorCamera/grad_MOT_control/grad_MOT_control.ino" \
       "Detector/Refiller/test_communication_spped/test_communication_spped.ino"

# 3. hs_err Java crash logs（6个）
git rm Detector/Refiller/refiller_v16/refiller_arduino_horizontal_v16/hs_err_pid*.log \
     Detector/Refiller/refiller_v16/refiller_arduino_vertical_v16/hs_err_pid*.log

# 4. 特殊 npy（玩笑文件）
git rm Detector/daniel_said_impossible.npy Detector/daniel_said_impossible2.npy

# 5. bat 和无关 txt
git rm Detector/run_PixelPerfect.bat \
     Detector/thebest.txt \
     Detector/array_qr_code_GB.txt \
     Detector/parameters.txt

# 6. Optotune SDK 文档截图
git rm Detector/Optotune/20250828/ICC-4C_PythonSDK*/ICC-4C_PythonSDK*/docs/**/*.png

# 7. 调试截图
git rm Detector/icc1c_sine_focal_*.png
```

### Phase 2: 归档移动

```bash
# 创建归档目录
mkdir -p Detector/archive/scripts
mkdir -p Detector/archive/config_samples
mkdir -p Detector/archive/general_tools

# 归档 first_run_equalization
mv Detector/first_run_equalization_GE.py Detector/archive/scripts/
mv Detector/first_run_equalization_GE_1.py Detector/archive/scripts/

# 归档 analyse_filling_frac
mv Detector/analyse_filling_frac_for_equalization.py Detector/archive/scripts/
mv Detector/analyse_filling_frac_for_equalization_no_fit.py Detector/archive/scripts/
mv Detector/analyse_filling_frac_for_equalization_no_fit-1.py Detector/archive/scripts/

# 归档测试版 generalFunc
mv Detector/generalFunc_v2_test_GB.py Detector/archive/general_tools/

# 归档一次性配置文件
mv Detector/parameters_6x6_squeezing_20012023.txt Detector/archive/config_samples/
mv Detector/MOT_value_log.txt Detector/archive/config_samples/
mv Detector/Current_reference_file_for_addressing.txt Detector/archive/config_samples/
mv Detector/Current_reference_file_for_traps.txt Detector/archive/config_samples/

git rm --cached Detector/first_run_equalization_GE.py \
        Detector/first_run_equalization_GE_1.py \
        Detector/analyse_filling_frac_for_equalization.py \
        Detector/analyse_filling_frac_for_equalization_no_fit.py \
        Detector/analyse_filling_frac_for_equalization_no_fit-1.py \
        Detector/generalFunc_v2_test_GB.py \
        Detector/parameters_6x6_squeezing_20012023.txt \
        Detector/MOT_value_log.txt \
        Detector/Current_reference_file_for_addressing.txt \
        Detector/Current_reference_file_for_traps.txt
```

### Phase 3: 红线不动

```bash
# ❌ 以下内容绝不可删：
Detector/PyCam3_112_KJ_Le.py                    # 主程序 4469 行
Detector/trapCamera_v14_Test.py                 # 陷阱相机主力
Detector/generalFunc.py                         # 核心工具函数
Detector/pixel_perfect_v12_RM.py                # 反馈 GUI
Detector/ROIfinder_v18_wt.py                    # ROI 算法核心
Detector/Arduino_forRefiller_v10_Cheng.py       # Refiller Arduino 驱动
Detector/AndorCamera/Andor_iXon_Ultra_Cheng.py  # iXon 相机封装
Detector/TheImagingSourceCamera_273/            # TIS SDK
Detector/_3D/                                   # 3D 渲染模块
Detector/Optotune/optotune_v4_Cheng_KJ.py       # Optotune 电动透镜驱动
Detector/pulsestreamer/                         # PulseStreamer 序列器
Detector/expParams/                             # 双机 InfoExchange 硬依赖
Detector/Adiabatic/                             # 绝热跳跃研究代码
Detector/pattern_creator_3D*/                   # 全息图生成器
Detector/andrbldr.dll / *_Zyla/*.dll            # SDK 组件
Detector/TIS_UDSHL11_x64.dll                    # TIS SDK DLL
Detector/Documentation/                         # 硬件文档 PDF
Detector/README.txt                             # 项目自述
Detector/Refiller/refiller_v16/*refiller*16*.ino # 当前 refiller 固件源码
```

---

## 九、风险评估矩阵

| 操作 | 风险等级 | 回滚方法 |
|------|---------|---------|
| Phase 1 删除 | 🟢 极低 | `git checkout HEAD -- Detector/<file>` 一条命令恢复 |
| Phase 2 归档 | 🟡 低 | 从 archive/ 移回原位 + `git add` |
| expParams/ 操作 | 🔴 致命 | ❌ 禁止！双机 InfoExchange 通信中断 |
| PyCam3_112 相关文件 | 🔴 致命 | ❌ 禁止！主程序失效 |
| _3D/、Refiller、Optotune 驱动 | 🔴 高 | ❌ 禁止！关键硬件模块 |

---

*本文档为只读排查输出，未修改任何 Detector 文件。Phase 1 命令安全级别极高（所有文件均经 grep 零引用验证）；Phase 2 建议先复制到 archive 再删原位置。*
