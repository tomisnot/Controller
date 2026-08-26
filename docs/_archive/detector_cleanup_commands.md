# Detector 清理可执行命令清单

> 路径：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector`
> Detector 已 git 存档（commit 69a78da），所有操作可 `git revert` 回滚
> **执行者：队长（需危险权限或直接操作）**
> minimax27 执行权限仅覆盖 Controller 工作区，Detector 为工作区外，执行失败

---

## 准备：创建 legacy 归档目录

```powershell
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\PyCam3_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\trapCamera_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\ROIfinder_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\PixelPerfect_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\Refiller_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\Optotune_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\_3D_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\pattern_creator_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\Adiabatic_old"
New-Item -ItemType Directory -Path "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector\legacy\other_old"
```

---

## 一、删除清单（git rm）

执行前已用 grep 确认：以下文件均无其他 .py 文件 import 它们，无功能依赖，可安全删除。

### 1.1 Conflicted Copy（9个）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "PyCam3_84 (Lab Account's conflicted copy 2020-06-05).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "PyCam3_86 (Lab Account's conflicted copy 2020-07-27).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "pattern_creator_3D (Lab Account's conflicted copy 2021-03-03).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "pattern_creator_3D (Lab Account's conflicted copy 2021-04-19).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "Pixel_perfect_addressing_v2 (CHADOQ-Analysis's conflicted copy 2023-10-16).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "Pixel_perfect_addressing_v3_GB (CHADOQ-Analysis's conflicted copy 2023-10-16).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "Pixel_perfect_trap_v2 (CHADOQ-Analysis's conflicted copy 2023-10-16).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "Pixel_perfect_v7 (CHADOQ-Analysis's conflicted copy 2023-10-16).py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "patterns/2trap (Lab Account's conflicted copy 2019-06-13).dat"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "patterns/qrcode_4p5um (Lab Account's conflicted copy 2023-06-29).dat"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "roi_diag (Lab Account's conflicted copy 2021-04-19).dat"
```

### 1.2 明确标注 Not Working（2个）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "trapCamera_v13_2Cameras_not_working.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "Pixel_perfect_v11_not_working.py"
```

### 1.3 根目录编号 .npy 运行时产物（20个，每个~1.5MB，共约28MB）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "0.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "1.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "2.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "3.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "4.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "5.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "6.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "7.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "8.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "9.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "10.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "11.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "12.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "13.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "14.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "15.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "16.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "17.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "18.npy"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "19.npy"
```

> 注：grep 确认无 .py 文件 import 这些编号 .npy（它们是 ROIfinder 运行时生成的 trap pattern 数据）

### 1.4 all_roi_meanFl.dat（~116KB，git tracked）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "all_roi_meanFl.dat"
```

> 注：被 ROIfinder_v16_Le/v17_Le/v18_wt.py 在运行时动态生成路径引用（`all_roi_meanFl.dat`），但这是数据文件非代码依赖，生成于 experiment 数据目录。建议**保留**（见待确认清单），如决定删除执行此命令。

### 1.5 addressing_Camera_v0.py（废弃，v0）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "addressing_Camera_v0.py"
```

> 注：grep 确认无其他 .py import；版本 v0 明确废弃；当前系统使用 Andor Camera

### 1.6 Copy 标记文件

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" rm --quiet "PyCam3_84 - Copy.py"
```

---

## 二、归档清单（git mv）

> 归档原则：历史版本（比当前使用版低2个大版本以上）、无其他文件 active import 的版本
> 目标目录均在 `legacy/` 下，先执行"准备"步骤创建目录

### 2.1 legacy/PyCam3_old/（20个，PyCam3_78 ~ PyCam3_97）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_78.py"              "legacy/PyCam3_old/PyCam3_78.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_78_PS.py"            "legacy/PyCam3_old/PyCam3_78_PS.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_84.py"              "legacy/PyCam3_old/PyCam3_84.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_84_PS.py"            "legacy/PyCam3_old/PyCam3_84_PS.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_85_2ndImage.py"      "legacy/PyCam3_old/PyCam3_85_2ndImage.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_86.py"              "legacy/PyCam3_old/PyCam3_86.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_86_lifetime.py"     "legacy/PyCam3_old/PyCam3_86_lifetime.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_86_test.py"         "legacy/PyCam3_old/PyCam3_86_test.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_87.py"              "legacy/PyCam3_old/PyCam3_87.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_87_test.py"         "legacy/PyCam3_old/PyCam3_87_test.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_87_test2.py"        "legacy/PyCam3_old/PyCam3_87_test2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_88.py"              "legacy/PyCam3_old/PyCam3_88.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_89.py"              "legacy/PyCam3_old/PyCam3_89.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_89_test_GB.py"     "legacy/PyCam3_old/PyCam3_89_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_90.py"              "legacy/PyCam3_old/PyCam3_90.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_91.py"              "legacy/PyCam3_old/PyCam3_91.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_91_test.py"         "legacy/PyCam3_old/PyCam3_91_test.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_92.py"              "legacy/PyCam3_old/PyCam3_92.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_93.py"              "legacy/PyCam3_old/PyCam3_93.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_93_test_save_parameters_GB.py" "legacy/PyCam3_old/PyCam3_93_test_save_parameters_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_94.py"              "legacy/PyCam3_old/PyCam3_94.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_94_test_GB.py"     "legacy/PyCam3_old/PyCam3_94_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_95.py"              "legacy/PyCam3_old/PyCam3_95.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_95_test_threshold_GB.py" "legacy/PyCam3_old/PyCam3_95_test_threshold_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_96_test_GB.py"     "legacy/PyCam3_old/PyCam3_96_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_96_test_GB_save_waveform.py" "legacy/PyCam3_old/PyCam3_96_test_GB_save_waveform.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "PyCam3_97.py"              "legacy/PyCam3_old/PyCam3_97.py"
```

### 2.2 legacy/trapCamera_old/（10个，v4 ~ v13）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v4.py"                    "legacy/trapCamera_old/trapCamera_v4.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v7.py"                    "legacy/trapCamera_old/trapCamera_v7.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v7_PS.py"                 "legacy/trapCamera_old/trapCamera_v7_PS.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v7_pyqt5_ARCTIC.py"       "legacy/trapCamera_old/trapCamera_v7_pyqt5_ARCTIC.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v8.py"                    "legacy/trapCamera_old/trapCamera_v8.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v9.py"                    "legacy/trapCamera_old/trapCamera_v9.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v9_DB.py"                 "legacy/trapCamera_old/trapCamera_v9_DB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v9_test_Kai.py"           "legacy/trapCamera_old/trapCamera_v9_test_Kai.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v10.py"                   "legacy/trapCamera_old/trapCamera_v10.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "trapCamera_v11.py"                   "legacy/trapCamera_old/trapCamera_v11.py"
```

> 注：trapCamera_v12.py、v12 定制版、v14_Test 保留；v13 仅 v13_2Cameras_not_working（已列入删除清单）

### 2.3 legacy/ROIfinder_old/（历史版本，v9_3D ~ v14）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D.py"                          "legacy/ROIfinder_old/ROIfinder_v9_3D.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle.py"               "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS.py"            "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo.py"     "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo_GB.py"   "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3.py" "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo_GB_4.py" "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo_GB_4.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo_GB_5_test_GB.py" "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo_GB_5_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3.py" "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo_GB_3.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_2ndcycle_PS_histo_GB_test_GB.py" "legacy/ROIfinder_old/ROIfinder_v9_3D_2ndcycle_PS_histo_GB_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v9_3D_PS.py"                    "legacy/ROIfinder_old/ROIfinder_v9_3D_PS.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v10.py"                          "legacy/ROIfinder_old/ROIfinder_v10.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v11.py"                          "legacy/ROIfinder_old/ROIfinder_v11.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v12.py"                          "legacy/ROIfinder_old/ROIfinder_v12.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v12_GB_test.py"                 "legacy/ROIfinder_old/ROIfinder_v12_GB_test.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v13.py"                          "legacy/ROIfinder_old/ROIfinder_v13.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v13_test_BG.py"                 "legacy/ROIfinder_old/ROIfinder_v13_test_BG.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v13_test_GB.py"                 "legacy/ROIfinder_old/ROIfinder_v13_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v14_BG.py"                      "legacy/ROIfinder_old/ROIfinder_v14_BG.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v15.py"                          "legacy/ROIfinder_old/ROIfinder_v15.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v15_Cheng.py"                    "legacy/ROIfinder_old/ROIfinder_v15_Cheng.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "ROIfinder_v16_Le.py"                        "legacy/ROIfinder_old/ROIfinder_v16_Le.py"
```

> 保留：ROIfinder_v17_Le.py（当前在用）、ROIfinder_v18_wt.py（通信文档引用但未 active import，留观察）

### 2.4 legacy/PixelPerfect_old/（v1 ~ v11，不含 v12+）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v2.py"             "legacy/PixelPerfect_old/Pixel_perfect_v2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v3.py"             "legacy/PixelPerfect_old/Pixel_perfect_v3.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v4.py"             "legacy/PixelPerfect_old/Pixel_perfect_v4.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v5.py"             "legacy/PixelPerfect_old/Pixel_perfect_v5.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v5_GE.py"          "legacy/PixelPerfect_old/Pixel_perfect_v5_GE.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v6.py"             "legacy/PixelPerfect_old/Pixel_perfect_v6.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v6_BG.py"          "legacy/PixelPerfect_old/Pixel_perfect_v6_BG.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v7.py"             "legacy/PixelPerfect_old/Pixel_perfect_v7.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v7_BG.py"          "legacy/PixelPerfect_old/Pixel_perfect_v7_BG.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v8.py"             "legacy/PixelPerfect_old/Pixel_perfect_v8.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v8_GB.py"          "legacy/PixelPerfect_old/Pixel_perfect_v8_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v9.py"             "legacy/PixelPerfect_old/Pixel_perfect_v9.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v9_GBBG.py"        "legacy/PixelPerfect_old/Pixel_perfect_v9_GBBG.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v10.py"            "legacy/PixelPerfect_old/Pixel_perfect_v10.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v11_GB.py"         "legacy/PixelPerfect_old/Pixel_perfect_v11_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v12.py"             "legacy/PixelPerfect_old/Pixel_perfect_v12.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v12_RM.py"         "legacy/PixelPerfect_old/Pixel_perfect_v12_RM.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_v12_ROM.py"        "legacy/PixelPerfect_old/Pixel_perfect_v12_ROM.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_addressing_v1.py"  "legacy/PixelPerfect_old/Pixel_perfect_addressing_v1.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_addressing_v2.py"  "legacy/PixelPerfect_old/Pixel_perfect_addressing_v2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_addressing_v3_GB.py" "legacy/PixelPerfect_old/Pixel_perfect_addressing_v3_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_trap_v1.py"        "legacy/PixelPerfect_old/Pixel_perfect_trap_v1.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_trap_v2.py"        "legacy/PixelPerfect_old/Pixel_perfect_trap_v2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_trap_v3.py"        "legacy/PixelPerfect_old/Pixel_perfect_trap_v3.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_plot_v1.py"        "legacy/PixelPerfect_old/Pixel_perfect_plot_v1.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Pixel_perfect_plot_v2.py"        "legacy/PixelPerfect_old/Pixel_perfect_plot_v2.py"
```

### 2.5 legacy/Refiller_old/（v8 ~ v14；v15/v16/v17 保留）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v8.py"                              "legacy/Refiller_old/Refiller_v8.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v9.py"                              "legacy/Refiller_old/Refiller_v9.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v10_2ndImage.py"                    "legacy/Refiller_old/Refiller_v10_2ndImage.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v11.py"                             "legacy/Refiller_old/Refiller_v11.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v12.py"                             "legacy/Refiller_old/Refiller_v12.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v13.py"                             "legacy/Refiller_old/Refiller_v13.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v13_testLauchli.py"                "legacy/Refiller_old/Refiller_v13_testLauchli.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v13_testSlalom.py"                  "legacy/Refiller_old/Refiller_v13_testSlalom.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v14.py"                             "legacy/Refiller_old/Refiller_v14.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v14_test_GB.py"                     "legacy/Refiller_old/Refiller_v14_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v15_test_equalization_intensity_MT_GB.py" "legacy/Refiller_old/Refiller_v15_test_equalization_intensity_MT_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Refiller_v16_qm_add_reset.py"                 "legacy/Refiller_old/Refiller_v16_qm_add_reset.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Arduino_forRefiller_v7.py"                   "legacy/Refiller_old/Arduino_forRefiller_v7.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Arduino_forRefiller_v8.py"                   "legacy/Refiller_old/Arduino_forRefiller_v8.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Arduino_forRefiller_v8_Replay.py"            "legacy/Refiller_old/Arduino_forRefiller_v8_Replay.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Arduino_forRefiller_v9.py"                   "legacy/Refiller_old/Arduino_forRefiller_v9.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Refiller/Arduino_forRefiller_v9_Replay_test_GB.py"    "legacy/Refiller_old/Arduino_forRefiller_v9_Replay_test_GB.py"
```

> 保留：Refiller_v15.py、v16_Cheng、v16_Cheng_KJ、v17_KJ_Le、v17_Cheng（当前在用 v17）、Arduino_forRefiller_v9_Qt5.py

### 2.6 legacy/Optotune_old/（opto.py + v3；v4 保留）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Optotune/opto.py"                             "legacy/Optotune_old/opto.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Optotune/optotune_v3_Qt5.py"                 "legacy/Optotune_old/optotune_v3_Qt5.py"
```

### 2.7 legacy/_3D_old/（trap_camera_3D_module v7/v8；v9/v10/v11 保留）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7.py"                    "legacy/_3D_old/trap_camera_3D_module_v7.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_Daniel.py"           "legacy/_3D_old/trap_camera_3D_module_v7_Daniel.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_Daniel_2.py"         "legacy/_3D_old/trap_camera_3D_module_v7_Daniel_2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_Daniel_fluo.py"      "legacy/_3D_old/trap_camera_3D_module_v7_Daniel_fluo.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_Daniel_light.py"    "legacy/_3D_old/trap_camera_3D_module_v7_Daniel_light.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_Daniel_light2.py"   "legacy/_3D_old/trap_camera_3D_module_v7_Daniel_light2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_PS.py"              "legacy/_3D_old/trap_camera_3D_module_v7_PS.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_test.py"            "legacy/_3D_old/trap_camera_3D_module_v7_test.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v8.py"                "legacy/_3D_old/trap_camera_3D_module_v8.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v8_fitGauss.py"       "legacy/_3D_old/trap_camera_3D_module_v8_fitGauss.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v8_weight.py"        "legacy/_3D_old/trap_camera_3D_module_v8_weight.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v9_debug.py"          "legacy/_3D_old/trap_camera_3D_module_v9_debug.py"
```

### 2.8 legacy/pattern_creator_old/（历史定制版 pattern_creator）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_GB.py"               "legacy/pattern_creator_old/pattern_creator_3D_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_GB_2.py"            "legacy/pattern_creator_old/pattern_creator_3D_GB_2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_GB_3.py"            "legacy/pattern_creator_old/pattern_creator_3D_GB_3.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_Arte.py"             "legacy/pattern_creator_old/pattern_creator_3D_Arte.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_Arte_2.py"          "legacy/pattern_creator_old/pattern_creator_3D_Arte_2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_Arte_3.py"          "legacy/pattern_creator_old/pattern_creator_3D_Arte_3.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_Cheng.py"           "legacy/pattern_creator_old/pattern_creator_3D_Cheng.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_TJ.py"              "legacy/pattern_creator_old/pattern_creator_3D_TJ.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_kagome.py"          "legacy/pattern_creator_old/pattern_creator_3D_kagome.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_kagome_v2.py"       "legacy/pattern_creator_old/pattern_3D_kagome_v2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_qrcode_lab.py"      "legacy/pattern_creator_old/pattern_creator_3D_qrcode_lab.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_qrcode_lab_v2.py"   "legacy/pattern_creator_old/pattern_creator_3D_qrcode_lab_v2.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_test.py"            "legacy/pattern_creator_old/pattern_creator_3D_test.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_big_creator_3D_good_one_GB.py" "legacy/pattern_creator_old/pattern_big_creator_3D_good_one_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_circle.py"          "legacy/pattern_creator_old/pattern_creator_3D_circle.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "pattern_creator_3D_circle_v2.py"       "legacy/pattern_creator_old/pattern_creator_3D_circle_v2.py"
```

### 2.9 legacy/Adiabatic_old/（v1；v2 保留）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "Adiabatic/Adiabatic_v1.py"     "legacy/Adiabatic_old/Adiabatic_v1.py"
```

### 2.10 legacy/other_old/（辅助测试/调试文件）

```bash
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "debug_arduino.py"                         "legacy/other_old/debug_arduino.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "generalFunc_v2_test_GB.py"               "legacy/other_old/generalFunc_v2_test_GB.py"
git -C "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector" mv "_3D/trap_camera_3D_module_v7_test.py"    "legacy/other_old/trap_camera_3D_module_v7_test.py"
```

---

## 三、保留清单（不动）

以下文件/目录**明确保留**，不在任何删除或归档命令中：

| 类别 | 文件/目录 | 理由 |
|------|-----------|------|
| **主程序** | `PyCam3_112_KJ_Le.py` | 当前在用主程序（版本号最大，被 latest 引用） |
| **主程序** | `trapCamera_v14_Test.py` | 当前在用 trapCamera（PyQt5 适配，版本号最大） |
| **主程序** | `trapCamera_v12.py`（待确认） | 可能有活跃分支用户，暂保留 |
| **ROI Finder** | `ROIfinder_v17_Le.py` | 当前在用（被 PyCam3_110/111/112 引用） |
| **Refiller** | `Refiller_v15.py`、`v16_Cheng`、`v16_Cheng_KJ`、`v17_KJ_Le`、`v17_Cheng` | 当前在用 v17 系列 |
| **Arduino** | `Refiller/Arduino_forRefiller_v9_Qt5.py` | 当前在用 Qt5 版 |
| **Optotune** | `Optotune/optotune_v4_Cheng_KJ.py`（+ v4_Cheng.py） | 当前在用 v4 系列 |
| **_3D 模块** | `_3D/trap_camera_3D_module_v9.py`、`v10.py`、`v11_Qt5.py` | 当前在用 |
| **Andor 驱动** | `AndorCamera/Andor_iXon_Ultra_Cheng.py` | 当前主相机驱动 |
| **Andor 驱动** | `AndorCameraZyla/AndorZyla.py`、`SDK3.py` | Zyla 相机驱动 |
| **TIS 驱动** | `TheImagingSourceCamera/`（全部 DLL + wrapper） | TIS 相机 SDK |
| **Hikvision** | `hik_camera-master/` | 海康相机 SDK，保留 |
| **图案库** | `patterns/`（300+ .dat） | 配置数据，不动 |
| **实验参数** | `expParams/` | 实验配置，不动 |
| **Equalization** | `equalization_files/`、`equalize_data_iter/`、`first_equalization/` | 实验数据，暂保留 |
| **陷阱参考** | `traps/`、`traps_reference/`、`traps_slalom/` | 陷阱配置数据 |
| **文档** | `Documentation/` | 文档目录 |
| **距离数据** | `distances/` | 距离数据参考 |
| **通用函数** | `generalFunc.py` | 被广泛 import，保留 |
| **设备驱动** | `Refiller/orderingFunc.py`、`Refiller/GraphGeometry*.py` | Refiller 核心算法，保留 |
| **引用文件** | `Current_reference_file_for_traps.txt` | 当前陷阱参考文件 |
| **引用文件** | `Current_reference_file_for_addressing.txt` | 当前寻址参考文件 |
| **参数文件** | `parameters.txt`、`parameters_6x6_squeezing_20012023.txt` | 参数配置 |
| **工具目录** | `tools/selected_rois_tools.py` | 工具脚本 |

---

## 四、待确认清单（拿不准，暂不动）

以下项目**暂不执行**，需用户/队长确认后再处理：

| 文件 | 大小 | 建议 | 原因 |
|------|------|------|------|
| `all_roi_meanFl.dat` | ~116KB | **建议保留** | 运行时生成数据文件，git tracked；被 ROIfinder_v16/v17/v18 在实验目录动态写入，非代码依赖 |
| `ROIfinder_v18_wt.py` | ~77KB | **建议保留观察** | 通信协议文档（detector_comm_protocol.md）引用，PyCam3_112 实际 import v17；v18 可能是另一分支（wt=？？）的试验版 |
| `Refiller_v15.py` | ~43KB | **保留** | 虽比 v17 旧但可能是某分支基础，暂保留 |
| `Refiller_v15_test_equalization_intensity_MT_GB.py` | — | **归档** | 测试文件，无 active import，可归档 |
| `trapCamera_v12.py` | — | **保留** | v13 的基础，可能有用户沿用，暂保留 |
| `patterns/` 下含 `_test`、`_corrected` 的 .dat | 各几KB | **保留** | 含 correction 校正数据的文件，可能是重要参考，暂不动 |
| `_3D/temp.df3`（1.37MB） | 1.37MB | **建议归档** | _3D/_saved.pov 和 df3.py 代码引用，但那是测试代码，可归档到 legacy/_3D_old/ |
| `_3D/colosseum_fist_equal.df3`（14.65MB） | 14.65MB | **建议归档** | Volumetric 数据，实验参考，可归档 |
| `_3D/scan_ovula_r1p9_190319.df3`（4.1MB） | 4.1MB | **建议归档** | 同上 |
| `MOT_value_log.txt`（0字节） | 0 | **建议删除** | 空文件，无意义 |

---

## 五、提交命令（git commit）

所有删除和归档完成后，执行：

```bash
cd "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector"
git add -A
git commit -m "cleanup: delete conflicted copies, not_working files, runtime artifacts; archive legacy versions to legacy/"
```

如需回滚：
```bash
git revert HEAD
```

---

## 六、执行后验证

```bash
cd "D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector"
git status --short
```

预期：只剩当前版本 + 配置数据 + 驱动目录 + legacy/ 归档目录

---

*清单由 minimax27（t23 det1 盘点作者）制定，所有删除/归档均经 grep 引用确认。*
*执行者：队长（danger-full-access 或直接操作）。*
