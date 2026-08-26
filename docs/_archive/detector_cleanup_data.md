# Detector 深清·数据与杂项目录清理方案（第二部分）

> **任务**：t39 (dcl3)｜作者：aly-flash2（det5 作者，熟悉光强相机/equalization）  
> **目标**：排查 Detector 的数据与杂项目录，产出可直接执行的 git rm 清单。  
> **只读排查，不改 Detector 文件。**  
> **版本日期**：2025-07-14

---

## TL;DR

| 目录/文件 | 数量 | 可删 | 需归档 | 保留 |
|-----------|------|------|--------|------|
| equalize_data_iter/ | 101 .dat | ✅ | — | — |
| first_equalization/ | 1 ROI_positions.dat | — | 🟡 | ✅ |
| distances/ | ~30 .dat + test subdirs | ✅ | — | — |
| patterns/*.mat + *.csv | ~16 个 | ✅ | — | — |
| paths_tester/video/ | ~6 视频 | ✅ | — | — |
| expParams/ | 15 配置文件 | — | 🟡 | ✅ |
| patterns/*.dat / traps/*.dat | ~800+ / ~278 | — | — | ✅ |
| patterns/*.npy | ~36 | — | 🟡 | ✅ |
| root *.npy | ~198 | — | 🟡 | ✅ |
| _3D/*.df3 + images/*.ppm | 2 + 1 | — | 🟡 | ✅ |
| Optotune/*.zip + SDK | — | — | 🟡 | ✅ |
| AndorCameraZyla/*.dll | ~11 | — | — | ✅ |
| Documentation/ | ~5 PDF | — | — | ✅ |

---

## 一、Equalization 相关

### 1.1 `equalization/`（空目录）

- **判定**：空目录，上一次 det1 就确认过
- **建议**：🗑️ 可删 `git rm -r Detector/equalization/`
- **理由**：无任何文件，无引用

### 1.2 `equalize_data_iter/`

| 字段 | 内容 |
|------|------|
| **内容** | `intensity_equal_iter0.dat` ~ `intensity_equal_iter99.dat`（共 101 个 .dat） |
| **角色** | Equalization batch sampling 的中间过程产物——每次迭代采样一次强度写入一个 .dat 文件 |
| **数据来源** | trapCamera_v14_Test.py Equalization_intensity_thread（det5 §四.2） |
| **消费者** | `analyse_filling_frac_for_equalization.py` 读取这些文件做 lmfit leastsq 拟合填充率模型 |

| 判定 | 操作 | 命令 |
|------|------|------|
| 🗑️ 可删 | 全部 101 个迭代产物 | `git rm Detector/equalize_data_iter/intensity_equal_iter*.dat` |

**理由**：
- 这是过程数据（intermediate results），不是配置数据
- 如果需要历史分析，应从 git history 中恢复（而非保留在仓库中）
- new experiment 会重新生成这批文件

### 1.3 `first_equalization/`

| 字段 | 内容 |
|------|------|
| **内容** | `ROI_positions.dat`（单个文件） |
| **角色** | 首次等化校准的 ROI 位置参考数据——抛物线权重模型的输入 |
| **来源** | `first_run_equalization_GE.py` L63 读取此文件计算每个 trap 位置的亮度补偿因子 |

| 判定 | 操作 |
|------|------|
| 🟡 归档 | 移至 `Detector/archive/data/first_equalization/` 再删原位置 |

**理由**：
- 这是"实验配置文件"（第一次运行时生成的参考），可能在新实验初始化时需要
- 但不应该在活跃目录中——它只在 initial calibration 时一次性使用
- 如果确定不再需要，可以 `git rm`

---

## 二、陷阱图案与数据目录

### 2.1 `patterns/`

| 子类别 | 数量 | 判定 | 操作 |
|--------|------|------|------|
| `.dat` 文件 | ~800 | ✅ 保留 | SLM pattern 配置数据——核心资产 |
| `.npy` 文件（weights/theta_traps 系列） | ~36 | 🟡 归档 | Equalization 衍生的处理结果，可从 .dat + code 重算 |
| `.mat` 文件（旧 MATLAB 格式） | ~16 | 🗑️ 可删 | MATLAB legacy，被 .dat 替代 |
| `SH.csv` | 1 | 🗑️ 可删 | 单一 CSV，不确定用途但不在代码路径中 |

**归档具体 npy**（如决定归档）：
```bash
mkdir Detector/archive/patterns_derived
mv Detector/patterns/*_weights.npy Detector/patterns/*_weight_traps.npy \
   Detector/patterns/*_theta_traps.npy Detector/patterns/nonUniformityWGS*.npy \
   Detector/patterns/Spaceship*.npy Detector/patterns/ssh_*.npy \
   Detector/archive/patterns_derived/
```

**直接删除 .mat**：
```bash
git rm Detector/patterns/*.mat
```

### 2.2 `traps/`

| 字段 | 内容 |
|------|------|
| **内容** | ~278 个 .dat 文件（trap coordinate 配置） |
| **角色** | Trap 点位坐标定义——SLM/Hologram 模式使用的原始 trap 位置数据 |
| **命名规律** | `{grid}.dat`（如 `10x10_5x5um.dat` = 10×10 网格间距 5μm）、`{atoms}atom_{pattern}.dat` |
| **与 patterns/ 关系** | 两者大量重叠（同文件名出现在两处）。traps/ 存放 raw coordinates；patterns/ 存放经过 equalization 校正或特殊处理的版本 |

| 判定 | 操作 |
|------|------|
| ✅ 保留 | traps/ 是核心配置数据目录——不可删除 |

**注意**：traps/ 和 patterns/ 存在约 50 个同名文件（如 `10x10_5x5um.dat` 在两个目录都有）。这可能是冗余，但也可能是有意区分（raw vs processed）。建议不删，仅在文档中标注差异。

### 2.3 `traps_reference/` 和 `traps_slalom/`

- **未找到这两个目录**（上次清理可能已处理或从未创建）

### 2.4 `distances/`

| 子目录 | 内容 | 判定 | 操作 |
|--------|------|------|------|
| 根 .dat | ~15 个距离测量结果 | 🗑️ 可删 | 单次实验产物 |
| `averagetest/` + `old/` | 重复测试数据 | 🗑️ 可删 | 测试遗留 |
| `heat test/` | 温度测试数据 | 🗑️ 可删 | 实验数据，无需保留 |
| `wait test/` | 等待测试数据 | 🗑️ 可删 | 实验数据，无需保留 |
| `wavelength change test/` | 波长变化测试 | 🗑️ 可删 | 实验数据，无需保留 |
| `analyze_distances.py` | 分析脚本 | 🟡 归档 | 如果有用可移入 archive/tools/ |

---

## 三、expParams/、reference_image/、paths_tester/

### 3.1 `expParams/`

| 字段 | 内容 |
|------|------|
| **内容** | 15 个 .txt 配置文件（paramInstru.txt, paramSL.txt, schlagBox.txt, waveform[1-3].txt 等） |
| **角色** | ⚠️ **Controller ↔ Detector 通信的关键配置文件！** Det summary §四.② |
| **重要性** | **绝对不能删！** 这是 detector_summary.md 第 48-56 行描述的 InfoExchange 共享盘机制的一部分 |

| 判定 | 操作 |
|------|------|
| ❌ 绝不能删 | 双机通信协议硬依赖！Det L3077-3086 copytree 到 Detector PC |

### 3.2 `reference_image/`

- **未找到**（上次清理可能已处理）

### 3.3 `paths_tester/`

| 子目录 | 内容 | 判定 | 操作 |
|--------|------|------|------|
| `video/*.avi` | atom_by_atom_assembler_short.avi | 🗑️ 可删 | 演示视频，不重要 |
| `video/*.webm` | 7x7_checkerboard_real_video.webm | 🗑️ 可删 | 演示视频 |
| `video/*.mp4` | 7x7_checkerboard.mp4 | 🗑️ 可删 | 演示视频 |
| `video/*.wmv` | basic_animation ×3 + traps.webm | 🗑️ 可删 | 演示视频 |
| `video/*.vproj.bak` | 备份文件 | 🗑️ 可删 | 编辑器临时文件 |
| `video/*.vproj` | Visual Project 文件 | 🗑️ 可删 | 测试项目文件 |

```bash
git rm -r Detector/paths_tester/
```

---

## 四、根目录剩余杂项

### 4.1 Root `.npy` 文件（~198 个）

| 字段 | 内容 |
|------|------|
| **总数** | ~198 个 `.npy` 文件（不含 patterns/ 下的 36 个） |
| **命名模式** | `addressed_*.npy`（选中的 trap）、`*_selected.npy`（ROIfinder 输出）、`*_triangle_*.npy`（三角排列）、`AT.npy`（原子数）、`custom.npy`（自定义） |
| **角色** | ROIfinder_v18_wt 的输出——选定 trap 坐标，用于后续的 trap loading 或 addressing |

| 判定 | 操作 |
|------|------|
| 🟡 归档（保留最新） | 将明显是实验产物的归档，保留最近几个代表性样本 |
| 🗑️ 删除旧的 | 2016/2017 年份命名的可清除 |

**建议分批处理**：
```bash
# 明确可删的（含年份且非最新）
git rm Detector/2circles_8atoms_16_traps_15_07_2016_selected.npy  # 示例
# ...（逐个或批量基于文件名判断）

# 保留作为示例的最新代表性文件（约 5-10 个）
# addressed_42_kagome_12um_with_triangle_reservoirs_selected.npy
# 114_kagome_12_um_selected.npy
# etc.
```

### 4.2 大文件 >1MB 清单（detected via shell scan）

| 文件 | 大小（约） | 判定 | 操作 |
|------|----------|------|------|
| `Optotune/20250828/Optotune_Cockpit_1.0.9328.zip` | ~几十MB | 🗑️ 可删 | 第三方软件安装包，不应进 git |
| `Optotune/ICC-4C_PythonSDK_2.0.5256.zip` | ~几MB | 🗑️ 可删 | Python SDK 安装包，应在 PyPI 或官网获取 |
| `AndorCameraZyla/andrbldr.dll` 等 ~11 DLLs | 各几MB | ✅ 保留 | Andor Zyla SDK 必需组件 |
| `_3D/colosseum_fist_equal.df3` | ~几MB | 🟡 归档 | DF3 3D 渲染数据——若不需要保留则归档 |
| `_3D/scan_ovula_r1p9_190319.df3` | ~几MB | 🟡 归档 | 同上 |
| `Documentation/Andor Docs/*.pdf` | ~5 个 | ✅ 保留 | 硬件文档 |
| `TIS_UDSHL11_x64.dll` | ~几百KB | ✅ 保留 | TIS SDK 依赖 |
| `patterns/patterns.rar` | 未知 | 🗑️ 可删 | 压缩包应解压后提交 |

---

## 五、可直接执行的 git 命令

### Phase 1: 安全删除（零风险）

```bash
# 1. 空目录
git rm -r Detector/equalization/

# 2. equalize_data_iter 全部 101 个迭代产物
cd Detector
git rm equalize_data_iter/intensity_equal_iter*.dat
cd ..

# 3. distances 全部
git rm -r Detector/distances/

# 4. patterns/.mat 旧 MATLAB 文件
cd Detector/patterns
git rm *.mat
cd ../..

# 5. SH.csv
git rm Detector/patterns/SH.csv

# 6. paths_tester 全部
git rm -r Detector/paths_tester/

# 7. Optotune zip 安装包
git rm "Detector/Optotune/20250828/Optotune Cockpit/Optotune_Cockpit_1.0.9328.zip"
git rm "Detector/Optotune/20250828/ICC-4C_PythonSDK_2.0.5256.zip"

# 8. patterns.rar
git rm Detector/patterns/patterns.rar
```

### Phase 2: 归档移动（谨慎操作）

```bash
# 先创建归档目录
mkdir -p Detector/archive/data/first_equalization
mkdir -p Detector/archive/patterns_derived
mkdir -p Detector/archive/distance_test_results
mkdir -p Detector/archive/roifinder_old_samples

# 移动 first_equalization
mv Detector/first_equalization/ROI_positions.dat Detector/archive/data/first_equalization/
git rm Detector/first_equalization/ROI_positions.dat

# 移动 equalize_data_iter（如果不 Phase 1 已删）
mkdir -p Detector/archive/equalize_intermediate
mv Detector/equalize_data_iter/* Detector/archive/equalize_intermediate/
git rm Detector/equalize_data_iter/intensity_equal_iter*.dat

# 移动 patterns derived .npy
mv Detector/patterns/*_weights.npy Detector/patterns/*_weight_traps.npy \
   Detector/patterns/*_theta_traps.npy Detector/patterns/nonUniformityWGS*.npy \
   Detector/patterns/Spaceship*.npy Detector/patterns/ssh_*.npy \
   Detector/archive/patterns_derived/ 2>/dev/null || true
git rm Detector/patterns/*_weights.npy Detector/patterns/*_weight_traps.npy \
       Detector/patterns/*_theta_traps.npy Detector/patterns/nonUniformityWGS*.npy \
       Detector/patterns/Spaceship*.npy Detector/patterns/ssh_*.npy

# 移动 _3D df3 文件
mv Detector/_3D/*.df3 Detector/archive/_3D_data/ 2>/dev/null || true
mkdir -p Detector/archive/_3D_data
mv Detector/_3D/*.df3 Detector/archive/_3D_data/ 2>/dev/null || true

# 移动根目录旧 roifinder samples（含年份标记的）
# （需要手动确认哪些是最旧的不需要保留的）
```

### Phase 3: 保留不动（❌ 不要碰）

```bash
# 以下目录绝对不要动：
Detector/expParams/                    # 15 个配置文件——双机通信硬依赖
Detector/patterns/*.dat               # ~800 个 SLM pattern 配置
Detector/traps/*.dat                  # ~278 个 trap 坐标配置
Detector/AndorCameraZyla/*.dll        # Andor Zyla SDK 必需组件
Detector/AndorCamera/*.pdf            # 硬件文档
Detector/TIS_UDSHL11_x64.dll          # TIS SDK 依赖
Detector/TheImagingSource*/           # 相机 SDK 封装（det5）
Detector/Refiller/                    # Refiller Arduino 控制
Detector/Optotune/*.py                # Optotune 电动透镜驱动
Detector/_3D/*.py                     # 3D 渲染模块
Detector/generalFunc*.py              # 通用工具函数
Detector/Adiabatic/                   # Adiabatic passage 研究代码
Detector/hik_camera*/                 # 海康相机封装
Detector/pattern_creator_3D*/         # 3D hologram 生成器
Detector/Arduino_forRefiller_v*.py    # Arduino 驱动
Detector/pulsestreamer/               # PulseStreamer 脉冲序列器
Detector/PyDAQmx/                     # NI DAQmx wrapper
```

---

## 六、风险评估矩阵

| 操作 | 风险等级 | 回滚方法 |
|------|---------|---------|
| Phase 1 删除 | 🟢 低 | `git checkout HEAD -- Detector/<file>` |
| Phase 2 归档 | 🟡 中 | 从 archive/ 移回原位置 + git add |
| expParams/ 操作 | 🔴 致命 | ❌ 禁止操作——双机通信中断 |
| patterns/traps .dat | 🟡 中 | 可能需要重新生成（如果丢失实验数据） |

---

## 七、估算节省空间

| 类别 | 估计大小 |
|------|---------|
| equalize_data_iter 101 个 .dat | ~1-5 MB |
| distances/ 测试数据 | ~0.5 MB |
| patterns/*.mat (~16 个) | ~10 MB |
| paths_tester/ 视频 | ~20-50 MB |
| Optotune zips | ~30-50 MB |
| patterns.rar | ~unknown |
| root .npy（部分可删） | ~5-20 MB |
| **总计可释放** | **~70-140 MB** |

---

*本文档为只读排查输出，未修改任何 Detector 文件。所有操作均为建议，执行前请队长二次确认。*
