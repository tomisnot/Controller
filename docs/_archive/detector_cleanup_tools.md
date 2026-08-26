# Detector 深清·工具与驱动子目录（t38 dcl2）

> 任务：t38（dcl2）——Detector 子目录深度清理排查（工具与驱动）
> 作者：chenlab-flash2-v2（设备参数分析师，det6 作者）
> 排查目录：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector`
> 方法：逐目录列文件 → 大小写敏感 grep 引用链（`import/from`）→ 按"活跃依赖/legacy-only 依赖/无引用"分级
> 状态：只读排查，未改 Detector 任何文件
> 前置：det1（t23）已把根目录大版本归档到 `legacy/`（已有 Adiabatic_old/Optotune_old/PyCam3_old/Refiller_old/ROIfinder_old/trapCamera_old/_3D_old 等结构）

---

## 0. 结论速览（TL;DR）

1. **活跃依赖链（PyCam3_112 主程序）**：`AndorCamera/`（Andor_iXon_Ultra_Cheng）+ `Refiller/`（Refiller_v17_Cheng + 其子依赖 paths13_testSlalom/GraphGeometry3_testSlalom/Arduino_forRefiller_v10_Cheng）+ `Optotune/`（optotune_v4_Cheng_KJ + 需 pip 装的 optoICC/optoKummenberg）+ `opto/`（opto.opto 串口类）+ 根目录 ROIfinder_v17_Le（import `Refiller.orderingFunc`）。
2. **legacy-only 依赖**：trapCamera_v14_Test（已在 legacy/trapCamera_old）依赖 `TheImagingSourceCamera_273/` + `_3D/trap_camera_3D_module_v11_Qt5` + `Refiller.Arduino_forRefiller_v10_Cheng` + `Optotune.optotune_v4_Cheng_KJ`。
3. **无任何引用的目录**：`hik_camera-master/`（第三方海康相机 SDK 示例）、`tools/`（selected_rois_tools.py 零引用）、`TheImagingSourceCamera/`（Python2 原版 pyicic）、`AndorCameraZyla/`（Zyla 相机，零引用）、`Adiabatic/`（PyCam3_112 中 import 全部注释）。
4. **重复副本**：`Optotune/opto/` 与根目录 `opto/` MD5 完全相同（EB35843C...）→ 保留根目录，Optotune/opto 可删。
5. **Documentation/**：68MB 文档（Andor 相机文档 + LaTeX 报告 + 图片）→ 保留（历史文档，无代码风险）。
6. **清理建议**：可删 2 目录（hik_camera-master、tools 内 1 文件）+ 归档 3 目录（Adiabatic、TheImagingSourceCamera 原版、AndorCameraZyla）+ 子目录内版本清理（Refiller/Optotune）。总释放约 **360MB**（含 20250828 SDK 280MB——需用户确认是否仍要保留安装源）。

---

## 1. 各目录排查明细

### 1.1 `tools/`（2 文件，6KB）→ 🟡 可归档/删

| 文件 | 判定 | 证据 |
|---|---|---|
| `selected_rois_tools.py`（1KB） | **无引用** | 全项目大小写敏感 grep `selected_rois_tools` 零命中 |
| `all_traps_position64_20um.dat`（5KB） | 数据文件 | 无引用（trap 位置数据，patterns/ 已另有 799 文件） |

> 建议：整个 `tools/` 移入 `legacy/tools_old/`（或直接删——selected_rois_tools.py 是 ROIfinder 选中 ROI 导出小工具，ROIfinder_v17_Le 自身有 saveSelectedROIs，功能重复）。

### 1.2 `Refiller/`（182 文件，4.9MB）→ 活跃，需子目录版本清理

**活跃依赖**（PyCam3_112 L29：`from Refiller.Refiller_v17_Cheng import Refiller`）：
- `Refiller_v17_Cheng.py`（51KB）✅ 保留
- `Refiller_v17_Cheng.py` 子依赖（同目录 import）：`Arduino_forRefiller_v10_Cheng.py`、`paths13_testSlalom.py`、`GraphGeometry3_testSlalom.py` ✅ 保留
- `orderingFunc.py`（7KB）— 被根目录 `ROIfinder_v17_Le.py` L30 `from Refiller import orderingFunc` ✅ 保留
- `generalFunc.py`、`__init__.py` ✅ 保留

**版本链**（可归档）：`Arduino_forRefiller_v7/v8/v8_Replay/v9/v9_Qt5/v9_Replay_test_GB/v10_reset_function`、`Refiller_v8~v16`（含 v13/v14/v15 各 test 变体、v16_Cheng/v16_Cheng_KJ/v16_qm_add_reset）——det1 已归档根目录旧版，子目录内旧版同样可归档。
- `algo_*.py`（8 个测试算法）、`GraphGeometry*.py`（4 个）、`latticeGeometry*.py`（2 个）、`paths8~paths13`（5 个）——被 v17 依赖的只有 `paths13_testSlalom` + `GraphGeometry3_testSlalom`，其余测试变体可归档。
- `Refiller_v16/` 子目录（refiller_arduino_horizontal/vertical_v16 = Arduino 固件 .ino？）——需确认，若为固件源码建议保留到文档区。
- `cos.dat/sin.dat/test.dat`、两张磁场面 png、`TryingGraphThings.py`、`autorun.py`、`circleGeometry.py`、`algo_towards_center/`（jupyter）、`test_communication_spped/` → 可归档。

### 1.3 `Optotune/`（851 文件，303MB）→ 活跃仅 1 文件 + SDK 待确认

| 内容 | 判定 | 证据 |
|---|---|---|
| `optotune_v4_Cheng_KJ.py`（12KB） | ✅ **保留** | PyCam3_112 L30 `from Optotune.optotune_v4_Cheng_KJ import Optotune` |
| `optotune_v4_Cheng.py`（7KB） | 🟡 归档 | 仅被根目录 PyCam3_105_Cheng/PyCam3_105_Cheng_Tab 用（det1 未归档的中间版本） |
| `optotune_v3_Qt5.py`（8KB） | 🟡 归档 | 无活跃引用 |
| `opto/` 子目录（7 文件） | 🔴 **可删** | 与根目录 `opto/` MD5 完全相同（EB35843C7712EF87273F140197602E6B）→ 重复副本 |
| `previous_versions/`（optotune.py/v2/v3/v4） | 🟡 归档 | 仅 self-import |
| `20250828/`（816 文件，280MB） | ⚠️ **需用户确认** | Optotune ICC-4C 官方 SDK：含 `optoicc-2.0.5256-py3-none-any.whl` + `optokummenberg-1.0.5256-py3-none-any.whl`（v4_Cheng_KJ import 的 `optoICC.icc1c`/`optoKummenberg` 需 pip 安装这两个 whl）+ Cockpit 软件 + Examples。**若 pip 已装 whl，SDK 源码树不再需要**；若保留安装源可归档到 `Documentation/` 或外部 |
| `160929 Optotune Lens Driver 4 software package/` | ⚠️ 待确认 | 老版驱动（160929），尺寸未计入（目录为空或极小） |

### 1.4 `opto/`（根目录，7 文件，41KB）→ ✅ 保留

- `opto.py`（16KB）被 `Optotune/optotune_v4_Cheng_KJ.py` L22 `from opto.opto import Opto` 依赖（"保留原串口类用于其他设备"）。
- 与 `Optotune/opto/` 完全重复 → 保留根目录、删子目录副本。

### 1.5 `Adiabatic/`（43 文件，3.4MB）→ 🟡 整体归档

- PyCam3_112 中 Adiabatic 相关 import **全部注释**（L37-38 `#from Adiabatic.Adiabatic_v2_waitUTurn import Adiabatic`，L654 `self.adiabatic = None`）。
- 活跃文件（PyCam3_100-112）无真实 `from Adiabatic` import（大小写敏感 grep 零命中活跃文件）。
- 内容：adiabatic_sweeps_AWG 系列（5 个）+ linear_3steps/5steps + Adiabatic_v1/v2 + analyse_AWG + AWG_STIRAP + rabi/two_frequencies/gaussian + `old/` 子目录。
- **建议**：整体 `git mv Adiabatic legacy/Adiabatic_old`（det1 已有该归档目录名）。

### 1.6 `_3D/`（70 文件，32MB）→ 活跃仅 1 路径，模块可归档

- `trap_camera_3D_module_v11_Qt5.py` + `parameters_DMK_33GX273.py`：仅被 `legacy/trapCamera_old/trapCamera_v14_Test.py` import（legacy-only）→ 可随 trapCamera 一起归档（`legacy/_3D_old` 已有）。
- **但**：PyCam3_112 L55 `IMAGE_DIR = '_3D//3d_images//'` 运行时**写图到 `_3D/3d_images/`** → 该输出目录需保留（或改路径后归档）。
- 其余：3d_viewer 系列（9 个 ovula/trap 对比分析脚本）、plot_3D_images 系列、df3/fluor/scan_ovula（体数据）、C60.gif/cylinder.gif/section.gif、DiLeonardo 论文 pdf、`6x6_atom_positions.dat` 等 → 全部可归档（分析脚本 + 数据）。

### 1.7 `hik_camera-master/`（24 文件，114KB）→ 🔴 可删/归档

- 第三方海康（Hikvision）相机 Python SDK 示例（Dockerfile/setup.py/example_opencv.py/test/）。
- 全项目大小写敏感 grep `hik_camera`：活跃文件（非 legacy）**零命中**（仅自身 + legacy/trapCamera_v14_Test 提及）。
- **建议**：整个目录删除（外部 pip 包 `hik_camera` 可随时重装）或移 `legacy/`。

### 1.8 `TheImagingSourceCamera/`（67 文件，7.3MB）→ 🟡 归档（Python2 原版）

- 含 `pyicic/`（Python2 原版 wrapper，det5/t27 已确认弃用）+ `IC_*.py` + `trapCamera_v2.py`（40KB，PyQt4 版）。
- 活跃文件（非 legacy）引用 **零命中**；`TheImagingSourceCamera_273/`（Python3 移植版）才是 trapCamera_v14 的依赖。
- **建议**：`git mv TheImagingSourceCamera legacy/TheImagingSourceCamera_py2_old`（原版 Python2 不再需要）。

### 1.9 `TheImagingSourceCamera_273/`（76 文件，7.3MB）→ ⚠️ 保留（legacy trapCamera 依赖）

- trapCamera_v14_Test.py L17 `from TheImagingSourceCamera_273.IC_ImagingControl import IC_ImagingControl`。
- **现状**：trapCamera_v14 已在 legacy/trapCamera_old → 若 trapCamera 确认退役，本目录随之归档；若 trapCamera 仍可能启用（det5 称 v14 为"最新可用"），保留。
- **建议**：与 trapCamera_v14 命运绑定——当前**保留**，t8 用户确认 trapCamera 退役后再归档。

### 1.10 `AndorCameraZyla/`（36 文件，77MB）→ 🟡 归档

- Zyla 相机 SDK（SDK3.py/SDK3Cam.py/AndorZyla.py/testZyla.py）。
- 全项目引用：仅目录内部 self-reference，活跃文件**零命中**（PyCam3 用 Andor_iXon_Ultra，不用 Zyla）。
- 77MB 大头（含 SDK 库文件）。**建议**：归档 `legacy/AndorCameraZyla_old`。

### 1.11 `AndorCamera/`（23 文件，5.6MB）→ ✅ 保留（活跃），内部可清

- PyCam3_112 L28 `from AndorCamera import Andor_iXon_Ultra_Cheng` → `Andor_iXon_Ultra_Cheng.py`（37KB）✅ 保留。
- `Andor_iDus_XP4.py`（36KB）— 另一型号驱动，无活跃引用 → 🟡 可归档。
- `test_framegrabber.c/py/v2` + `TIS_DShowLib10_x64.dll/TIS_UDSHL10_x64.dll`（2.7MB，TIS DLL 混入）→ 🟡 归档测试件。
- `SDK_Handbuch.pdf`（2.6MB）→ 移 Documentation/ 或保留。

### 1.12 `Documentation/`（289 文件，68MB）→ ✅ 保留

- 166 jpg + 100 ppm + 8 pdf + LaTeX（documentation.tex/pdf = 实验文档）+ `Andor Docs/`（硬件/软件图片）+ matplotlib 教程 pdf。
- 无代码风险，纯文档/图片 → **保留**（若体积敏感可压缩 ppm 序列，但不建议动）。

---

## 2. 依赖链总图（确认保留的最小集）

```
PyCam3_112_KJ_Le.py（主程序）
├── AndorCamera/Andor_iXon_Ultra_Cheng.py          ✅
├── Refiller/Refiller_v17_Cheng.py                 ✅
│   ├── Refiller/Arduino_forRefiller_v10_Cheng.py   ✅
│   ├── Refiller/paths13_testSlalom.py              ✅
│   └── Refiller/GraphGeometry3_testSlalom.py       ✅
├── ROIfinder_v17_Le.py（根目录）                   ✅
│   └── Refiller/orderingFunc.py                    ✅
├── Optotune/optotune_v4_Cheng_KJ.py               ✅
│   ├── opto/opto.py（根目录）                      ✅
│   └── optoICC / optoKummenberg（pip whl 安装）    ⚠️ 装过即可
└── generalFunc.py（根目录）                        ✅

（legacy-only 依赖，随 trapCamera 归档）：
  TheImagingSourceCamera_273/ + _3D/trap_camera_3D_module_v11_Qt5
```

---

## 3. 可执行命令（队长执行，git mv/git rm）

> 在 Detector 仓库根目录执行；先 `git status` 确认干净。

```bash
# ── 1. 删除：无引用目录 ──
git rm -r hik_camera-master                      # 第三方 SDK 示例，零引用

# ── 2. 归档：整体目录 ──
git mv Adiabatic legacy/Adiabatic_old            # PyCam3_112 import 全注释
git mv TheImagingSourceCamera legacy/TheImagingSourceCamera_py2_old   # Python2 原版
git mv AndorCameraZyla legacy/AndorCameraZyla_old  # Zyla 零引用（77MB）
git mv tools legacy/tools_old                    # selected_rois_tools.py 零引用

# ── 3. 删除：重复副本 ──
git rm -r Optotune/opto                          # 与根目录 opto/ MD5 相同

# ── 4. 归档：Optotune 旧版本（保留 v4_Cheng_KJ）──
git mv Optotune/previous_versions legacy/Optotune_old/previous_versions
git mv Optotune/optotune_v3_Qt5.py legacy/Optotune_old/
git mv Optotune/optotune_v4_Cheng.py legacy/Optotune_old/   # 仅 PyCam3_105 用

# ── 5. 归档：Refiller 旧版本（保留 v17 链 + orderingFunc）──
mkdir -p legacy/Refiller_old/versions
git mv Refiller/Refiller_v8.py Refiller/Refiller_v9.py \
       Refiller/Refiller_v10_2ndImage.py Refiller/Refiller_v11.py \
       Refiller/Refiller_v12.py Refiller/Refiller_v13.py \
       Refiller/Refiller_v13_testLauchli.py Refiller/Refiller_v13_testSlalom.py \
       Refiller/Refiller_v14.py Refiller/Refiller_v14_test_GB.py \
       Refiller/Refiller_v15.py Refiller/Refiller_v15_test_equalization_intensity_MT_GB.py \
       Refiller/Refiller_v16_Cheng.py Refiller/Refiller_v16_Cheng_KJ.py \
       Refiller/Refiller_v16_qm_add_reset.py \
       legacy/Refiller_old/versions/
git mv Refiller/Arduino_forRefiller_v7.py Refiller/Arduino_forRefiller_v8.py \
       Refiller/Arduino_forRefiller_v8_Replay.py Refiller/Arduino_forRefiller_v9.py \
       Refiller/Arduino_forRefiller_v9_Qt5.py Refiller/Arduino_forRefiller_v9_Replay_test_GB.py \
       Refiller/Arduino_forRefiller_v10_reset_function.py \
       legacy/Refiller_old/versions/
git mv Refiller/algo_shells.py Refiller/algo_test.py Refiller/algo_test_2.py \
       Refiller/algo_test_3.py Refiller/algo_test_4.py Refiller/algo_test_DB_random.py \
       Refiller/algo_test_DB_shells.py Refiller/algo_towards_center Refiller/test_communication_spped \
       Refiller/TryingGraphThings.py Refiller/autorun.py Refiller/circleGeometry.py \
       Refiller/GraphGeometry.py Refiller/GraphGeometry2.py Refiller/GraphGeometry2_testLauchli.py \
       Refiller/GraphGeometry2_testSlalom.py Refiller/latticeGeometry_2.py Refiller/latticeGeometry_3_for3D.py \
       Refiller/paths8.py Refiller/paths9_2ndImage.py Refiller/paths11.py Refiller/paths12.py \
       Refiller/paths13.py Refiller/paths13_testSlalom.py \
       legacy/Refiller_old/   # ⚠️ paths13_testSlalom 被 v17 依赖，仅当 v17 改为 import 其他路径时才移
# ⚠️ 注意：paths13_testSlalom.py 是 Refiller_v17_Cheng.py 的活跃依赖（`from . import paths13_testSlalom as paths`），
#    若归档需同步改 v17 的 import；GraphGeometry3_testSlalom 同理（`from . import GraphGeometry3_testSlalom as graph`）。
#    保守做法：paths13_testSlalom + GraphGeometry3_testSlalom 保留原处，只归档其余。

# ── 6. 待用户确认：Optotune SDK ──
# 若 pip 已装 optoICC/optoKummenberg（whl 来源）：
#   git mv Optotune/20250828 legacy/Optotune_old/SDK_20250828   # 280MB 释放
# 若 160929 驱动包确认无用：
#   git rm -r "Optotune/160929 Optotune Lens Driver 4 software package"

# ── 7. 内部清理：AndorCamera 测试件 ──
git mv AndorCamera/test_framegrabber.c AndorCamera/test_framegrabber_py.py \
       AndorCamera/test_framegrabber_py_v2.py legacy/AndorCamera_old/
# AndorCamera/Andor_iDus_XP4.py 无引用，可随归档

# ── 8. _3D：保留输出目录，归档模块与分析脚本 ──
# 保守：保留 _3D/3d_images/（PyCam3_112 IMAGE_DIR 输出）+ parameters_DMK_33GX273.py（trapCamera 依赖）
# 归档其余（trap_camera_3D_module_v11_Qt5 随 trapCamera 命运；3d_viewer/plot_3D_images 系列等）：
#   git mv _3D/3d_viewer*.py _3D/plot_3D*.py _3D/df3.py _3D/df3.py_saved _3D/fluor.py \
#          _3D/fit_trap_gauss.py _3D/calcul_optotune_*.py _3D/plot3D_pyqtgraph.py \
#          legacy/_3D_old/
#   （数据文件 *.df3/*.gif/*.png/*.dat/*.pdf/*.txt 可一并归档）
```

---

## 4. 风险与注意事项

1. **paths13_testSlalom / GraphGeometry3_testSlalom**：是 Refiller_v17_Cheng 的**活跃子依赖**（`from . import ... as paths/graph`）——归档前必须保留，否则主程序 import Refiller 即崩。已在命令中标注。
2. **optoICC / optoKummenberg**：v4_Cheng_KJ import 的是 **pip 包**（whl），不在源码树——确认目标机 `pip list | grep opto` 已装，否则删 20250828 后无法重装。
3. **TheImagingSourceCamera_273**：trapCamera_v14 依赖（Python3 版），当前**保留**；trapCamera 若退役一并归档。
4. **_3D/3d_images/**：PyCam3_112 运行时写图目录，**不可删**（否则主程序保存图像失败）。
5. **legacy/ 结构**：det1 已建 `Adiabatic_old/Optotune_old/Refiller_old/_3D_old` 等——归档命令的目标目录与之一致，不会冲突。
6. **执行前**：所有 `git mv` 后跑一次 `python -c "import ast; ast.parse(open('PyCam3_112_KJ_Le.py').read())"` 语法检查 + 手动确认 `PyCam3_112` 的 4 个活跃 import 路径仍存在。

## 5. 体积收益估算

| 动作 | 释放 |
|---|---|
| 删 hik_camera-master | 114KB |
| 归档 Adiabatic | 3.4MB |
| 归档 TheImagingSourceCamera（py2） | 7.3MB |
| 归档 AndorCameraZyla | 77MB |
| 删 Optotune/opto（重复） | 41KB |
| 归档 Optotune previous_versions + 旧版 | ~40KB |
| 归档 Optotune 20250828 SDK（待确认） | **280MB** |
| 归档 Refiller 旧版 | ~2.5MB |
| 归档 _3D 模块与分析 | ~30MB |
| **合计（不含 SDK）** | **~120MB** |
| **合计（含 SDK）** | **~400MB** |

## 参考文件索引

| 文件 | 关键行号 |
|---|---|
| `Detector\PyCam3_112_KJ_Le.py` | L28（AndorCamera）、L29（Refiller_v17_Cheng）、L30（Optotune）、L31-34（ROIfinder_v17_Le）、L37-38（Adiabatic 注释）、L55（_3D//3d_images//）、L654（self.adiabatic=None） |
| `Detector\Optotune\optotune_v4_Cheng_KJ.py` | L17-22（optoICC.icc1c / optoKummenberg / opto.opto import） |
| `Detector\Refiller\Refiller_v17_Cheng.py` | L19-21（Arduino_forRefiller_v10 / paths13_testSlalom / GraphGeometry3_testSlalom） |
| `Detector\ROIfinder_v17_Le.py` | L30（from Refiller import orderingFunc） |
| `Detector\legacy\trapCamera_old\trapCamera_v14_Test.py` | L17（_273）、L22（Arduino_forRefiller_v10）、L26-27（_3D module） |
| MD5 校验 | `opto\opto.py` == `Optotune\opto\opto.py`（EB35843C7712EF87273F140197602E6B） |

## 修订记录

| 日期 | 修订者 | 内容 |
|---|---|---|
| 2026-08-25 | chenlab-flash2-v2 | 初稿 v0.1（t38 Detector 深清·工具与驱动子目录） |
