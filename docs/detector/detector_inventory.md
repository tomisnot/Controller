# Detector 目录盘点与版本鉴别报告

> 目录：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector`
> 数据：432 个 .py，761 MB（无 git，队长已 git init 存档原始状态）
> 文档目的：目录结构盘点 + 版本链鉴别 + 清理建议 + 主程序判定
> **只读盘点，改动需谨慎**

---

## 1. 目录树盘点

### 1.1 顶层目录

| 目录名 | 内容 | 性质 |
|--------|------|------|
| `AndorCamera/` | Andor iXon Ultra 相机 SDK wrapper + DLL（.dll/.lib） | ✅ 设备驱动，保留 |
| `AndorCameraZyla/` | Andor Zyla 相机 SDK（DLL 大量）+ `AndorZyla.py` | ✅ 设备驱动，保留 |
| `TheImagingSourceCamera/` | The Imaging Source 相机 SDK（TIS_DShowLib 等 DLL） | ✅ 设备驱动，保留 |
| `TheImagingSourceCamera_273/` | 同上，版本号 273？ | ⚠️ 需确认是否与上方重复 |
| `Adiabatic/` | 绝热蒸发参数扫描（adiabatic_sweeps_*.py、Adiabatic_v1/v2.py） | 🟡 历史，可能有价值 |
| `Refiller/` | 原子 replenishment 控制（Arduino + algo + geometry） | ✅ 实验核心，保留 |
| `Optotune/` | Optotune 镜头控制（opto.py、optotune_v3/v4） | ✅ 设备驱动，保留 |
| `_3D/` | 3D 可视化模块（trap_camera_3D_module_v*/3d_viewer*.py）+ **volumetric .df3 数据** | ✅ 模块保留，数据归档 |
| `hik_camera-master/` | 海康相机 SDK | 🟡 备选相机，可能未启用 |
| `opto/` | 与 Optotune 相关（opto.py 软链接？） | ⚠️ 与 Optotune/ 可能重复 |
| `pattern/` | 2D pattern 文件（.pt + .dat + .png），约 20 个 | 🟡 运行时配置数据，保留 |
| `patterns/` | **陷阱图案库**（300+ .dat 文件，实验原子阵列图案） | ✅ 配置数据，保留 |
| `equalization_files/` | equalization 参数文件 | 🟡 运行数据，可归档 |
| `equalize_data_iter/` | equalization 迭代数据 | 🟡 运行数据，可归档 |
| `first_equalization/` | 首次 equalization 配置 | 🟡 运行数据，可归档 |
| `traps/` | 陷阱相关数据 | 🟡 运行数据，保留参考 |
| `traps_reference/` | 陷阱参考数据 | 🟡 参考数据，保留 |
| `traps_slalom/` | slalom 陷阱数据 | 🟡 运行数据，保留参考 |
| `Documentation/` | 文档目录 | ✅ 保留 |
| `distances/` | 距离数据 | 🟡 运行数据，保留参考 |
| `paths_tester/` | 路径测试工具 | ⚠️ 测试工具，可归档 |
| `expParams/` | 实验参数存档 | ✅ 重要配置数据，保留 |
| `D/` | 字母目录（作用不明） | ⚠️ 需进一步检查 |

### 1.2 根目录 .py 文件分类

**主程序（独立可运行 GUI）：**
- `PyCam3_*.py`（35个，从 78 到 112）—— **主程序系列**
- `addressing_Camera_v0.py` —— addressing 相机独立程序
- `trapCamera_v*.py`（v4/v7/v8/v9/v10/v12/v13/v14 + test/vtest 变体）—— trapCamera 系列

**工具/分析脚本：**
- `ROIfinder_v*.py`（v9/v10/v11/v12/v13/v14/v15/v16/v17 + 测试变体）—— ROI 查找器系列
- `Pixel_perfect_v*.py`（v1-v12 + _GB/_RM/_ROM 变体）—— Pixel_perfect 分析系列
- `Pixel_perfect_trap_v*.py`（v1-v3）
- `Pixel_perfect_addressing_v*.py`（v1-v4）
- `Pixel_perfect_plot_v*.py`（v1-v2）
- `pattern_creator_3D*.py`（40+ 变体）—— 3D 图案编辑器
- `pattern_trap+addressing_creator_3D*.py`（10+ 变体）

**辅助/通用：**
- `generalFunc.py` —— 通用读写函数（被多处 import）
- `a_suppr.py`、`suppr.py` —— 临时删除脚本？
- `data_point_picture.py` —— 数据可视化
- `path_point.py` —— 路径点工具
- `optotune_scan_*.py` —— Optotune 扫描
- `first_run_equalization_*.py` —— equalization 首次运行
- `analyse_filling_frac_*.py` —— 填充率分析
- `roi_analysis.py` —— ROI 分析
- `Arduino_forRefiller_v9_Qt5.py` —— Refiller Arduino 固件（Qt5 版）
- `debug_arduino.py` —— 调试脚本
- `test_communication_arduino.py` —— Arduino 通信测试
- `test_json.py` —— JSON 测试
- `secret_project_for_gabriel.py` —— 私密项目代码

**根目录 DLL（相机驱动）：**
- `TIS_UDSHL11_x64.dll`（2.75MB）
- `tisgrabber_x64.dll`（268KB）
- `tisgrabber_x64.lib`（34KB）

### 1.3 根目录 .npy 陷阱图案数据

根目录有 **19 个编号 .npy 文件**（`0.npy` ~ `19.npy`），每个约 **1.48MB**，共约 **28MB**：

```
0.npy ~ 19.npy — 每个 1555328 字节（约 1.5MB × 19 = 28.4MB）
```

这些是运行时生成的陷阱图案数据（由 ROIfinder 产生），**属于运行时产物，可清理**。

其他 .npy 文件（小）：
- `nonUniformityWGS.npy`（248字节）
- `nonUniformityWGS_PL.npy`（248字节）
- `traps_r.npy`（1728字节）—— 陷阱半径参考

### 1.4 根目录 .dat 配置数据

**必须保留的配置数据：**
- `Current_reference_file_for_traps.txt` → 内容：`Trap_02-10-2023-15-13-48.dat`（陷阱参考文件）
- `Current_reference_file_for_addressing.txt` → 内容：`addressing_02-10-2023-15-16-32.dat`（寻址参考文件）
- `thebest.txt`（15.6KB）—— 可能是最优参数记录
- `parameters.txt`（344字节）—— 参数文件
- `parameters_6x6_squeezing_20012023.txt`（300字节）
- `MOT_value_log.txt`（0字节，空白）

### 1.5 _3D 目录 Volumetric 数据

| 文件 | 大小 | 说明 |
|------|------|------|
| `colosseum_fist_equal.df3` | **14.65 MB** | Volumetric 3D 数据（网格点云） |
| `scan_ovula_r1p9_190319.df3` | 4.10 MB | 同上，另一种形状 |
| `temp.df3` | 1.37 MB | 临时 volumetric 数据 |
| `*.npy`（分布在 patterns/ 等子目录） | 小 | ROI/校正数据 |

### 1.6 patterns/ 目录（陷阱图案库，300+ .dat）

patterns/ 目录含 300+ 个 .dat 文件（**配置数据，保留**），涵盖：
- 各种原子阵列几何：square/kagome/triangle/circle/honeycomb/borromean 等
- addressing 图案：tJ_12atoms_*/addressing_tJ_*
- 各种 date-stamped 版本（用于追踪实验历史）

### 1.7 .df3 文件（volumetric 3D 数据，总计约 20 MB）

| 目录 | 文件数 | 性质 |
|------|--------|------|
| _3D/ | 3 个大 df3 | 运行时 volumetric 数据，可归档 |
| 根目录 | 无 | — |

---

## 2. 版本链鉴别

### 2.1 PyCam3 系列（35个，主程序）

**版本演进（从文件头和 import 关系判定）：**

| 版本 | 文件 | ROIfinder 依赖 | 说明 |
|------|------|----------------|------|
| 78 | `PyCam3_78.py` | `ROIfinder_v9_3D` | 最早版本 |
| 78_PS | `PyCam3_78_PS.py` | `ROIfinder_v9_3D` | PS 变体 |
| 84 | `PyCam3_84.py` | `ROIfinder_v9_3D` | |
| 84_PS | `PyCam3_84_PS.py` | `ROIfinder_v9_3D_PS` | |
| 85 | `PyCam3_85_2ndImage.py` | `ROIfinder_v9_3D` | 2nd Image 变体 |
| 86 | `PyCam3_86.py` | `ROIfinder_v9_3D_2ndcycle_PS_histo_GB` | |
| 87 | `PyCam3_87.py` | `ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3` | |
| 88 | `PyCam3_88.py` | `ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3` | |
| 89 | `PyCam3_89.py` | `ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3` | |
| 90 | `PyCam3_90.py` | `ROIfinder_v9_3D_2ndcycle_PS_histo_GB_4` | |
| 91 | `PyCam3_91.py` | `ROIfinder_v10` | |
| 92 | `PyCam3_92.py` | `ROIfinder_v10` | |
| 93 | `PyCam3_93.py` | `ROIfinder_v11` | |
| 94 | `PyCam3_94.py` | `ROIfinder_v12` | |
| 95 | `PyCam3_95.py` | `ROIfinder_v13` | |
| 96 | `PyCam3_96_test_GB.py` | `ROIfinder_v13` | |
| 97 | `PyCam3_97.py` | `ROIfinder_v13` | |
| 98 | `PyCam3_98.py` | `ROIfinder_v13_test_BG` | |
| 99 | `PyCam3_99.py` | `ROIfinder_v13_test_BG` | |
| 100 | `PyCam3_100.py` | `ROIfinder_v13_test_BG` | |
| 101 | `PyCam3_101.py` | `ROIfinder_v13_test_BG` | |
| 102 | `PyCam3_102.py` | `ROIfinder_v13_test_BG` | |
| 103 | `PyCam3_103.py` | `ROIfinder_v15` | |
| 104 | `PyCam3_104_BG.py` | `ROIfinder_v14_BG` | BG 变体 |
| 105 | `PyCam3_105_BG.py` | `ROIfinder_v14_BG` | |
| 105_Cheng | `PyCam3_105_Cheng.py` | `ROIfinder_v15_Cheng` | Cheng 定制版 |
| 105_Cheng_Tab | `PyCam3_105_Cheng_Tab.py` | `ROIfinder_v15_Cheng` | Tab 界面版 |
| 106 | `PyCam3_106.py` | `ROIfinder_v15_Cheng` | |
| 107 | `PyCam3_107.py` | `ROIfinder_v16_Le` | |
| 108 | `PyCam3_108.py` | `ROIfinder_v16_Le` | |
| 109_Le | `PyCam3_109_Le.py` | `ROIfinder_v16_Le` | |
| 110_KJ_Le | `PyCam3_110_KJ_Le.py` | `ROIfinder_v17_Le` | |
| 111_KJ_Le | `PyCam3_111_KJ_Le.py` | `ROIfinder_v17_Le` | |
| **112_KJ_Le** | **`PyCam3_112_KJ_Le.py`** | **`ROIfinder_v17_Le`** | **✅ 当前在用版** |

**当前使用版判定：`PyCam3_112_KJ_Le.py`**
- 版本号最大（112）
- 被后续版本引用（无更高级别版本引用其他版本）
- ROIfinder 依赖：`ROIfinder_v17_Le`（同期最新 ROI finder）
- 依赖导入（PyCam3_112_KJ_Le.py L24-L42）：
  - `Andor_iXon_Ultra_Cheng`（AndorCamera）
  - `Refiller_v17_Cheng`（Refiller）
  - `ROIfinder_v17_Le`（ROI 查找）
  - `Optotune.optotune_v4_Cheng_KJ`（Optotune）

### 2.2 trapCamera 系列（独立程序）

**版本演进：**

| 版本 | 文件 | 说明 |
|------|------|------|
| v4 | `trapCamera_v4.py` | 最早版本 |
| v7 | `trapCamera_v7.py` | |
| v7_PS | `trapCamera_v7_PS.py` | PS 变体 |
| v7_pyqt5_ARCTIC | `trapCamera_v7_pyqt5_ARCTIC.py` | PyQt5 迁移版 |
| v8 | `trapCamera_v8.py` | |
| v9 | `trapCamera_v9.py` | |
| v9_DB | `trapCamera_v9_DB.py` | DB 变体 |
| v10 | `trapCamera_v10.py` | |
| v11 | `trapCamera_v11.py` | |
| v12 | `trapCamera_v12.py` | |
| v13_2Cameras | `trapCamera_v13_2Cameras_not_working.py` | 双相机实验（未成功） |
| v14_Test | `trapCamera_v14_Test.py` | **当前最新** |
| vtest | `trapCamera_vtest.py` | 测试版 |
| vtest_forPyQt5 | `trapCamera_vtest_forPyQt5.py` | PyQt5 测试版 |

**当前使用版判定：`trapCamera_v14_Test.py`**
- 版本号最大（v14）
- 从文件头注释（20250809）看，有最新的 PyQt5 适配和 equalize 功能更新
- 依赖：TheImagingSourceCamera（对应 README.txt 中说的 DTK41BU02 相机）

### 2.3 ROIfinder 系列

**版本演进（根目录独立 .py）：**

| 版本 | 文件 | 被 PyCam3 引用 |
|------|------|--------------|
| v9_3D | `ROIfinder_v9_3D.py` | PyCam3_78/84/85 |
| v9_3D_PS | `ROIfinder_v9_3D_PS.py` | — |
| v9_3D_2ndcycle | `ROIfinder_v9_3D_2ndcycle.py` | — |
| v9_3D_2ndcycle_PS | `ROIfinder_v9_3D_2ndcycle_PS.py` | — |
| v9_3D_2ndcycle_PS_histo | `ROIfinder_v9_3D_2ndcycle_PS_histo.py` | — |
| v9_3D_2ndcycle_PS_histo_GB | `ROIfinder_v9_3D_2ndcycle_PS_histo_GB.py` | PyCam3_86 |
| v10 | `ROIfinder_v10.py` | PyCam3_91/92 |
| v11 | `ROIfinder_v11.py` | PyCam3_93 |
| v12 | `ROIfinder_v12.py` | PyCam3_94 |
| v12_GB_test | `ROIfinder_v12_GB_test.py` | PyCam3_94_test_GB |
| v13 | `ROIfinder_v13.py` | PyCam3_95/97/96_test_GB |
| v13_test_BG | `ROIfinder_v13_test_BG.py` | PyCam3_98-102 |
| v13_test_GB | `ROIfinder_v13_test_GB.py` | PyCam3_95_test |
| v14_BG | `ROIfinder_v14_BG.py` | PyCam3_104_BG/105_BG |
| v15 | `ROIfinder_v15.py` | PyCam3_103/104_qm/105_qm_beta |
| v15_Cheng | `ROIfinder_v15_Cheng.py` | PyCam3_105_Cheng/105_Cheng_Tab/106 |
| v16_Le | `ROIfinder_v16_Le.py` | PyCam3_107/108/109_Le |
| v17_Le | `ROIfinder_v17_Le.py` | **PyCam3_110-112（当前）** |
| v18_wt | `ROIfinder_v18_wt.py` | 无引用（可能是最新但未被采用？） |

**当前使用版：`ROIfinder_v17_Le.py`**（被 PyCam3_110/111/112 引用）

### 2.4 Pixel_perfect 系列

**版本演进：**

| 版本 | 文件 | 子模块依赖 |
|------|------|-----------|
| v1 | `Pixel_perfect_v1.py` | addressing_v1, trap_v1 |
| v2 | `Pixel_perfect_v2.py` | addressing_v1, trap_v1 |
| v3 | `Pixel_perfect_v3.py` | addressing_v1, trap_v1 |
| v4 | `Pixel_perfect_v4.py` | addressing_v2, trap_v2 |
| v5 | `Pixel_perfect_v5.py` | addressing_v2, trap_v2 |
| v5_GE | `Pixel_perfect_v5_GE.py` | addressing_v2, trap_v2 |
| v6 | `Pixel_perfect_v6.py` | addressing_v2, trap_v2 |
| v6_BG | `Pixel_perfect_v6_BG.py` | addressing_v2, trap_v2 |
| v7 | `Pixel_perfect_v7.py` | addressing_v3, trap_v3 |
| v7_BG | `Pixel_perfect_v7_BG.py` | addressing_v3, trap_v3, plot_v1 |
| v8 | `Pixel_perfect_v8.py` | addressing_v3, trap_v3, plot_v1 |
| v8_GB | `Pixel_perfect_v8_GB.py` | addressing_v3, trap_v3, plot_v1 |
| v9 | `Pixel_perfect_v9.py` | addressing_v4, trap_v3, plot_v1 |
| v9_GBBG | `Pixel_perfect_v9_GBBG.py` | addressing_v4, trap_v3, plot_v1 |
| v10 | `Pixel_perfect_v10.py` | addressing_v4, trap_v3, plot_v2 |
| v11_GB | `Pixel_perfect_v11_GB.py` | addressing_v4, trap_v3, plot_v2 |
| v11_not_working | `Pixel_perfect_v11_not_working.py` | addressing_v4, trap_v3, plot_v2 |
| v12 | `Pixel_perfect_v12.py` | addressing_v4, trap_v3, plot_v2 |
| v12_RM | `Pixel_perfect_v12_RM.py` | addressing_v4, trap_v3, plot_v2 |
| v12_ROM | `Pixel_perfect_v12_ROM.py` | addressing_v4, trap_v3, plot_v2 |

**当前使用版判定：无明确主程序引用**  
Pixel_perfect 是分析工具（非主程序），被多个实验分析脚本引用（grep 有 51 个匹配），无独立"当前版本"概念。

### 2.5 pattern_creator_3D 系列（40+ 变体）

分为两类：
1. **基础编辑器**：`pattern_creator_3D.py`（无版本后缀）
2. **参数化变体**：
   - 按格子大小：`pattern_creator_3D_4x4.py`、`_6x6.py`、`_7x7.py`、`_8x8.py`、`_10x10.py`、`_12x12.py`
   - 按尺寸标注：`*_15_um`、`*_10um_2024*` 等
   - 按几何类型：`_kagome_*.py`、`_circle_*.py`、`_TJ_*.py`、`_qrcode_*.py`
   - 按用途：`_arte.py`（人工）、`_single_trap.py`、`_1trap.py`
3. **Conflicted copy**：`pattern_creator_3D (Lab Account's conflicted copy 2021-03-03/04-19).py`

**当前使用版判定：** `pattern_creator_3D_8x8_15um_20230807.py`（尺寸标注最完整）

---

## 3. 清理建议清单

### 3.1 可直接删除（明显废弃/测试临时/conflicted copy）

| 文件 | 理由 |
|------|------|
| `PyCam3_84 - Copy.py` | 明确 Copy 标记 |
| `PyCam3_84 (Lab Account's conflicted copy 2020-06-05).py` | Conflicted copy |
| `PyCam3_86 (Lab Account's conflicted copy 2020-07-27).py` | Conflicted copy |
| `pattern_creator_3D (Lab Account's conflicted copy 2021-03-03).py` | Conflicted copy |
| `pattern_creator_3D (Lab Account's conflicted copy 2021-04-19).py` | Conflicted copy |
| `Pixel_perfect_addressing_v2 (CHADOQ-Analysis's conflicted copy 2023-10-16).py` | Conflicted copy |
| `Pixel_perfect_addressing_v3_GB (CHADOQ-Analysis's conflicted copy 2023-10-16).py` | Conflicted copy |
| `Pixel_perfect_trap_v2 (CHADOQ-Analysis's conflicted copy 2023-10-16).py` | Conflicted copy |
| `Pixel_perfect_v7 (CHADOQ-Analysis's conflicted copy 2023-10-16).py` | Conflicted copy |
| `roi_diag (Lab Account's conflicted copy 2021-04-19).dat` | Conflicted copy |
| `2trap (Lab Account's conflicted copy 2019-06-13).dat` | Conflicted copy |
| `qrcode_4p5um (Lab Account's conflicted copy 2023-06-29).dat` | Conflicted copy |
| `trapCamera_v13_2Cameras_not_working.py` | 明确标注"not_working" |
| `Pixel_perfect_v11_not_working.py` | 明确标注"not_working" |
| `PyCam3_101_test_MOT_optimization_GB.py` | 明确测试文件 |
| `PyCam3_102_chew.py` | 测试/调试变体 |
| `PyCam3_102_debug.py` | 调试变体 |
| `PyCam3_102_debuging.py` | 调试变体 |
| `addressing_Camera_v0.py` | 版本 v0，明显废弃（当前用 Andor 相机） |
| 所有 `*_test*.py`、`*_debug*.py`（在主系列外） | 临时测试文件 |
| 根目录 `0.npy` ~ `19.npy`（~28MB） | 运行时 trap pattern 数据，可清理 |
| `colosseum_fist_equal.df3`（14.65MB）、`scan_ovula_r1p9_190319.df3`（4.1MB） | Volumetric 测试数据，可归档 |
| `temp.df3`（1.37MB） | 临时 volumetric 数据，可清理 |

### 3.2 可归档到 legacy/（历史版本有价值参考）

| 文件 | 理由 |
|------|------|
| `PyCam3_78.py` ~ `PyCam3_97.py`（20个） | 历史版本，可归档 |
| `trapCamera_v4.py` ~ `trapCamera_v12.py` | 历史版本，可归档 |
| `ROIfinder_v9_3D.py` ~ `ROIfinder_v14_BG.py` | 历史版本，可归档 |
| `Pixel_perfect_v1.py` ~ `Pixel_perfect_v6.py` | 历史版本，可归档 |
| `pattern_creator_3D_GB.py`、`_GB_2.py`、`_GB_3.py` | GB 用户定制版，可归档 |
| `Adiabatic/Adiabatic_v1.py`、`_v2.py` | 旧版 Adiabatic，可归档 |
| `Refiller/Refiller_v8.py` ~ `Refiller_v13*.py` | 旧版 Refiller，可归档 |
| `Optotune/opto.py`、`optotune_v3*.py` | 旧版 Optotune，可归档 |
| `_3D/trap_camera_3D_module_v7*.py`、`_v8*.py` | 旧版 3D 模块，可归档 |

### 3.3 必须保留（当前版本 + 被引用）

**主程序（当前使用）：**
- ✅ `PyCam3_112_KJ_Le.py` —— 当前主程序
- ✅ `ROIfinder_v17_Le.py` —— 当前 ROI finder
- ✅ `ROIfinder_v16_Le.py` —— 被 PyCam3_107/108/109 引用
- ✅ `ROIfinder_v15.py`、`ROIfinder_v15_Cheng.py` —— 被旧版引用
- ✅ `trapCamera_v14_Test.py` —— 当前 trapCamera（PyQt5 适配版）

**设备驱动（必须保留）：**
- ✅ `AndorCamera/Andor_iXon_Ultra_Cheng.py` —— 主相机驱动
- ✅ `AndorCameraZyla/AndorZyla.py`、`SDK3.py` —— Zyla 驱动
- ✅ `TheImagingSourceCamera/` 下所有 DLL + wrapper
- ✅ `hik_camera-master/` —— 海康相机 SDK
- ✅ `Refiller/Arduino_forRefiller_v9_Qt5.py` —— Refiller 固件
- ✅ `Optotune/optotune_v4_Cheng_KJ.py` —— 当前 Optotune 驱动

**核心工具（被多处 import）：**
- ✅ `generalFunc.py` —— 读写函数，被广泛 import
- ✅ `Refiller/` 下所有 geometry/ordering/algo 文件
- ✅ `_3D/` 下所有 `trap_camera_3D_module_v*.py`

**配置数据（必须保留）：**
- ✅ `Current_reference_file_for_traps.txt`
- ✅ `Current_reference_file_for_addressing.txt`
- ✅ `patterns/` 下所有 .dat 文件（陷阱图案库）
- ✅ `expParams/` 下所有内容
- ✅ `thebest.txt`（最优参数）
- ✅ `parameters.txt`、`parameters_6x6_squeezing_20012023.txt`
- ✅ 所有 `addressing_tJ_*.dat`（寻址图案）
- ✅ `trapCamera_v14_Test.py` 中引用的 trap pattern 文件

### 3.4 数据文件处理

| 类型 | 位置 | 大小 | 建议 |
|------|------|------|------|
| 陷阱图案数据 | `patterns/` | ~1-5KB/个 × 300+ | **保留**（配置数据） |
| 编号 .npy（0-19.npy） | 根目录 | ~28MB | **可清理**（运行时产物） |
| addressing 图案 | `patterns/addressing_*.dat` | ~1-2KB/个 | **保留**（配置数据） |
| tJ 图案 | `patterns/tJ_*.dat` | ~5-10KB/个 | **保留**（配置数据） |
| Volumetric df3 | `_3D/` | ~20MB | **归档到 legacy_volumetric/** |
| Equalization 数据 | `equalization_files/`、`equalize_data_iter/`、`first_equalization/` | — | **归档到 legacy_equalization/** |
| ROI 扫描 .npy | patterns/ | 小 | **归档**（历史运行数据） |
| MOT 日志 | `MOT_value_log.txt` | 0字节 | 空白文件，可删除 |

---

## 4. 主程序判定

### 4.1 主程序候选 1：PyCam3_112_KJ_Le.py（推荐）

**文件：** `Detector/PyCam3_112_KJ_Le.py`（4469行）

**入口特征：**
```python
# L1: shebang + imports（L24-L43）
from AndorCamera import Andor_iXon_Ultra_Cheng  # Andor 相机
from Refiller.Refiller_v17_Cheng import Refiller  # Refiller v17
from ROIfinder_v17_Le import ROIfinder           # ROI finder v17
from Optotune.optotune_v4_Cheng_KJ import Optotune  # Optotune v4
import generalFunc
```

**被引用关系：**
- 被 Controller 项目 grep 无 import（Detector 是独立程序，不被 Controller 引用）
- 被自身版本号判断为最新（112 是最大版本号）

**主程序职责：**
- Andor iXon Ultra 相机控制（原子荧光成像）
- ROIfinder 原子位置检测
- Refiller 原子 replenishment 控制
- Optotune 镜头控制
- 3D trap 图案创建（pattern_creator 集成）
- SLM 图案控制（通过 D:/Detector_Share/Exchange_SLM）

### 4.2 主程序候选 2：trapCamera_v14_Test.py

**文件：** `Detector/trapCamera_v14_Test.py`（2491行）

**入口特征：**
```python
# L46-L50: PyQt5 GUI 框架
from PyQt5.Qt import Qt, QColor
from PyQt5.QtCore import QThread, pyqtSignal, pyqtSlot, QObject
from PyQt5.QtWidgets import QWidget, QApplication, QMessageBox
import pyqtgraph as pg
```

**设备依赖：**
- The Imaging Source 相机（对应 README.txt L1-L2 说明）
- PyQt5（20250809 更新适配）

**与 PyCam3_112 的关系：**
- PyCam3 系列使用 **Andor iXon Ultra** 相机（AndorCamera）
- trapCamera 系列使用 **The Imaging Source DTK41BU02** 相机（TheImagingSourceCamera）
- **两个是不同相机系统的独立主程序**

### 4.3 addressing_Camera_v0.py（废弃）

**文件：** `Detector/addressing_Camera_v0.py`（1758行）

**状态：废弃**
- 版本 v0（明确标注）
- 使用 PyQt4（旧版）
- 文件头注释说明"The wrapper works on Python 2. It will not work on Python 3"（已被 Daniel 升级到 Python 3）

---

## 附录 A：关键文件引用关系

### A.1 PyCam3_112_KJ_Le.py 的完整依赖链

```
PyCam3_112_KJ_Le.py（主程序）
├── AndorCamera.Andor_iXon_Ultra_Cheng（相机）
├── Refiller.Refiller_v17_Cheng（原子 replenishment）
│   ├── Refiller.orderingFunc
│   └── Refiller.Arduino_forRefiller_v9_Qt5
├── ROIfinder_v17_Le（ROI 查找）
│   └── generalFunc
├── Optotune.optotune_v4_Cheng_KJ（镜头控制）
└── generalFunc（读写工具）
```

### A.2 trapCamera_v14_Test.py 的完整依赖链

```
trapCamera_v14_Test.py（主程序）
├── TheImagingSourceCamera.IC_ImagingControl（相机 SDK）
├── Refiller.Arduino_forRefiller_v8（Arduino）
├── Optotune.optotune_v3
└── _3D.trap_camera_3D_module_v9（3D 模块）
```

---

## 附录 B：当前引用文件清单（权威版）

| 当前文件 | 路径 | 版本号 |
|---------|------|--------|
| PyCam3_112_KJ_Le.py | Detector/ | 112（最新） |
| ROIfinder_v17_Le.py | Detector/ | 17Le |
| ROIfinder_v16_Le.py | Detector/ | 16Le |
| Refiller_v17_Cheng.py | Detector/Refiller/ | 17Cheng |
| Arduino_forRefiller_v9_Qt5.py | Detector/Refiller/ | 9Qt5 |
| Andor_iXon_Ultra_Cheng.py | Detector/AndorCamera/ | Cheng |
| AndorZyla.py | Detector/AndorCameraZyla/ | — |
| optotune_v4_Cheng_KJ.py | Detector/Optotune/ | 4ChengKJ |
| trap_camera_3D_module_v9.py | Detector/_3D/ | 9 |

---

*本报告为只读盘点，未修改任何文件。清理操作需谨慎，建议先 git commit 再执行删除。*
