# E4: Detector 数据流与文件契约深挖

**任务**：t106 · E4 · 多路调查之一  
**性质**：纯读码+文档，未触碰任何 Detector 代码  
**基础读**：`Detector/docs/detector_operation_inventory.md`（t102 D5）+ `Detector/docs/detector_data_files.md`（t101 D4）  
**主依据**：`Detector/PyCam3_112_KJ_Le.py`（4469 行主程序，主程序注释行号 Lxx 即指此）+ `Detector/legacy/ROIfinder_old/ROIfinder_v17_Le.py`（ROI 数据写方法）

---

## 一、实验数据流全链路（采集 → 组图 → 分析 → 落盘）

### 1.1 端到端数据流图

```
┌────────────────────────────────────────────────────────────────────────┐
│                       Controller（外部）                                │
│  executor.py L138-142: 写 'r' (serial)                                 │
└────────────────┬───────────────────────────────────────────────────────┘
                 │ 'r' 上升沿 (Controller Arduino pin5 → 同步 Arduino pin6)
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│  Detector 同步 Arduino 固件 (L2134-2189)                                │
│  pin6 上升沿 → Serial.print('r') (L2183)                                │
│  pin12 ← 'e' 写 → NI PFI                                                │
│  interrupt0 (NI 相机触发线) + interrupt1 (iXon ARM) → pin13 1ms HIGH   │
└────────────────┬───────────────────────────────────────────────────────┘
                 │ 'r'
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│  PyCam3 main loop: doExperiment (L3979)                                 │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │ ①  VCO on (L3997, Refiller 高压使能)                            │   │
│  │ ②  等 'r' (L4035-4040, self.ser.read 超时=between_loop_addTime) │   │
│  │      ⚠️ 双机握手: 'r' 由 Controller 写 → Det Arduino → Serial   │   │
│  │ ③  收到 'r' → flushInput (L4039) 清缓冲                        │   │
│  │ ④  写 'e' (L4047) — ★ NI 触发权在 Detector                      │   │
│  │ ⑤  waitForExperimentalFrames (L4050) — 等相机帧数到齐           │   │
│  │      超时 → 重置相机 (L4065-4068)                                │   │
│  │ ⑥  grabAllExperimentalFrames (L4081) — 抓全部实验帧 + 组图     │   │
│  └─────────────────────────────────────────────────────────────────┘   │
└────────────────┬───────────────────────────────────────────────────────┘
                 │ 帧数据
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│  grabAllExperimentalFrames (L3615-3730) — 数据分桶                       │
│  for plane_index in range(nb_planes):                                   │
│    for i in range(number_frames):                                       │
│      index = indexOfNewestImageAtTrigger+1+(i*nb_planes+plane_index)    │
│      data = cam.GetImages(data, index, index) (Andor L643)              │
│      data = np.reshape(data, (height/hbin, width/vbin)) (L3647)         │
│      image_list.append(data)                                            │
│                                                                          │
│  分桶规则 (L3653-3667):                                                  │
│    np_image_initial_list[p]    = image_list[0]                          │
│    np_image_assembled_n_list[] = image_list[1:1+n_assembly]              │
│    np_image_recapture_list[p]  = image_list[n_assembly+1]                │
│    np_image_reference_list[p]  = image_list[n_assembly+2] (若勾选 ref)   │
│                                  或 np_background_list[p] (否则)         │
│  GUI 同步: image_initial_list/recapture/reference/assembled 各 Qt image │
│  显示: setImage(... - reference) (去背景 L3681)                          │
└────────────────┬───────────────────────────────────────────────────────┘
                 │ np_image_initial/assembled/recapture/reference 各 plane
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│  roiFinder.analyseExperimentalFrames (L4087) — 原子检测                  │
│  for plane_index in range(nb_planes):                                   │
│    analyser(                                                              │
│      np_image_initial_list[plane],     # 初始帧                         │
│      np_image_assembled_n_list[plane], # 组图帧列表                      │
│      np_image_recapture_list[plane],   # 再抓帧                         │
│      np_image_reference_list[plane],   # 参考/背景帧                    │
│      videoImage/videoFrame/z_plane=plane                                │
│    )                                                                      │
│  → ROI 荧光统计 + 原子存在判定                                           │
│  → 更新 self.rois[i].failAndRecData（按 ROI 累积）                       │
└────────────────┬───────────────────────────────────────────────────────┘
                 │ 原子检测结果
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│  if mode == 'SLM assemble':                                              │
│    refiller.pleaseRefillSLM('sequence end') (L4099-4102)                 │
│  else:                                                                    │
│    analyseNewImage → refiller.pleaseRefill(...) (L3898)                  │
│    → startRefilling 双 Arduino (L3925-3926)                              │
│    → 原子判断 + 移动决策                                                  │
└────────────────┬───────────────────────────────────────────────────────┘
                 │ 全部数据齐
                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│  ┌── ★ 数据落盘 (L4106) ───────────────────────────────────────────┐    │
│  │ roiFinder.appendResultToDataFile(                                │    │
│  │   folder = self.experimentDirectory,                             │    │
│  │   currentParameter = self.currentParameter                       │    │
│  │ )                                                                 │    │
│  │   → 写 {experimentDirectory}/data.dat (append 模式 'a+')         │    │
│  │   → 行格式: time + currentParameter + 每 ROI 的 failAndRecData   │    │
│  │     列: (time) (current param) (thresh_at1) (fail_at1) ...       │    │
│  │     制表符 '\t' 分隔, 末尾 '\n'                                   │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│  ┌── (可选) 保存原始帧 (L4112-4115) ──────────────────────────────┐    │
│  │ if saveFrames_check.isChecked():                                 │    │
│  │   saveFrames(name='SL_%d_iter_%d' % (currentSL, currentIter))    │    │
│  │     → np.save(experimentDirectory + '\\{video,diff,failure,     │    │
│  │       assembled_*, recapture, reference}_img_plane-N_NAME.npy')  │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│  updateSuperloop (L4121) — SL 计数 +1 (或 iteration +1)                  │
│  → updateSuperloopInfo (L1963) — UI 更新                                  │
└────────────────────────────────────────────────────────────────────────┘
```

### 1.2 关键时序（一次完整 iteration）

| 步骤 | 行号 | 时长 | 数据形态 | 输出 |
|------|------|------|----------|------|
| ① 等 'r' | L4035-4040 | < 1 iteration | - | - |
| ② flushInput | L4039 | 立即 | - | - |
| ③ 写 'e' | L4047 | 1 字节 | byte | NI PFI |
| ④ waitForExperimentalFrames | L4050 | 整 DAQ burst 周期 | - | - |
| ⑤ grabAllExperimentalFrames | L4081 | ~50-100ms (依 plane×frame) | np.ndarray (H/hbin, W/vbin) | 4 列表 |
| ⑥ analyseExperimentalFrames | L4087 | ~10-20ms (依 ROI 数) | 更新 rois[].failAndRecData | - |
| ⑦ Refiller/SLM 决策 | L3898-4102 | 0~20ms | - | Arduino 串口 / SLM |
| ⑧ appendResultToDataFile | L4106 | < 1ms | str (tab-separated) | data.dat |
| ⑨ saveFrames (可选) | L4112-4115 | 0.5-2s | np.ndarray | *.npy |
| ⑩ updateSuperloop | L4121 | < 1ms | 计数 | self.current* |

---

## 二、文件契约清单（谁写谁读 / 时机 / 格式）

> 全部基于 `PyCam3_112_KJ_Le.py` 读 + `legacy/ROIfinder_old/ROIfinder_v17_Le.py` 写方法核验

### 2.1 数据落盘类

| # | 文件 | 路径 | 写方 / 时机 | 读方 / 时机 | 格式 | 行号 |
|---|------|------|------------|------------|------|------|
| 1 | **`data.dat`** | `{experimentDirectory}/data.dat` | `roiFinder.appendResultToDataFile`（每次实验 L4106） | `roi_diag.dat` 分析外无显式读; `copytoTrash` 拷贝到 trash (L2042); `removeLine` 删前 N 行 (L2048-2059) | tab-separated: `time\tcurrentParameter\tthresh_at1\tfail_at1\tassembl_at1\trec_at1\tref_at1\t...` (每 ROI 5 列) | 写 ROIfinder L2494-2526 |
| 2 | **`video_img_plane-N_NAME.npy`** | `{experimentDirectory}/` | `saveFrames` 每次实验 (L3763-3766) — `np_image_video_frame_list[plane]` | （仅保存，无 read） | np.ndarray (H, W) uint8 | L3763-3766 |
| 3 | **`diff_img_plane-N_NAME.npy`** | 同上 | `saveFrames` (L3767-3770) — `roiFinder.np_image_diff_avg_list[plane]` | 同上 | np.ndarray (H, W) float | L3767-3770 |
| 4 | **`failure_img_plane-N_NAME.npy`** | 同上 | `saveFrames` (L3771-3774) — `np_image_initial_list[plane]` | 同上 | np.ndarray (H, W) uint8 | L3771-3774 |
| 5 | **`assembled_N_img_plane-N_NAME.npy`** | 同上 | `saveFrames` (L3775-3781) — `np_image_assembled_n_list[plane][n_assembly]` | 同上 | np.ndarray (H, W) uint8 | L3775-3781 |
| 6 | **`recapture_img_plane-N_NAME.npy`** | 同上 | `saveFrames` (L3782-3785) — `np_image_recapture_list[plane]` | 同上 | np.ndarray (H, W) uint8 | L3782-3785 |
| 7 | **`reference_img_plane-N_NAME.npy`** | 同上 | `saveFrames` (L3786-3790) — `np_image_reference_list[plane]` (仅勾选 take_exp_ref_frame_chkbx) | 同上 | np.ndarray (H, W) uint8 | L3786-3790 |
| 8 | **`ROI_positions.dat`** | `{experimentDirectory}/` | `roiFinder.saveROIs` 在 `applyExpName` 时 (L2073/2088) | `roiFinder.loadROIs` (RF v17 L1594) | header: `#Index\tX\tZ\tXwidth\tZwidth`; data: 每行 ROI index + 位置 + 尺寸 + plane + pixel_list (8+ 列) | ROIfinder L1557-1580 |
| 9 | **`selectedROI.dat`** | `{experimentDirectory}/` | `roiFinder.saveSelectedROIs` 在 `applyExpName` (L2075/2090) | （同 selected 状态机） | header: `#Index`; data: 每个被选 ROI 的 index | ROIfinder L1582-1592 |
| 10 | **`expParams`** | `{experimentDirectory}/` （目录） | `saveExpSeq` 在 `applyExpName` (L2077/2093) — **`shutil.copytree(r'\\CONTROLLER\\Control_exp\\expParams', filename)`** | （无显式读，作为快照） | 整个 Controller 端 `expParams/` 目录的复制副本 | L3077-3081 |

### 2.2 trash / data 后处理类

| # | 文件 | 路径 | 写方 / 时机 | 读方 / 时机 | 格式 | 行号 |
|---|------|------|------------|------------|------|------|
| 11 | **`{dateDirectory}/trash/{experimentName}/data.dat`** | local | `copytoTrash` (L2035-2042) — UI "sendToTrash" 按钮 (L1372) | `removeLine` L2054 读后写回 expDirectory | 同 data.dat | L2035-2042 |
| 12 | **`removeLine` 输出** | `{experimentDirectory}/data.dat` | L2048-2059 — UI "deleteLines" 按钮 (L1371) | - | 删前 N 行的 data.dat | L2048-2059 |

### 2.3 InfoExchange 共享盘（双机通信）

> 共享盘根: `HANDCHECK_FILE = '//CONTROLLER//Controller_Share//InfoExchange'` (L59)

| # | 文件 | 写方 / 时机 | 读方 / 时机 | 格式 | 行号 | 当前状态 |
|---|------|------------|------------|------|------|----------|
| 13 | **`DoExperiment.dat`** | `controlDetektor` (L1681-1683): 写 `[[2]]`（让 Det 开始实验）; `Anacontek` 启动时初始化 (L75) | `AnaconThread.run` (L82-97) 每 0.5s 读 — 找 `value=1` 则 emit signal | tab-separated 单值（int 状态码 1/2/0） | L75 + L1681 | 🔴 active |
| 14 | **`TalkToDetektor.dat`** | `Calibration_Thread.__init__` 初始化写 `[[0]]` (L278-279) | （线程内 Case A 整段被注释掉 L302-333） | tab-separated | L278 | 🟡 legacy-only（Case A 全部注释，v17+ 已不读） |
| 15 | **`Done.dat`** | `controlCondetrol` (L1677-1679): 写 `[[1]]`（通知 Controller 实验完成） | Controller 侧 `expParams`/Done 读 | tab-separated 单值 1 | L1677 | 🔴 active |
| 16 | **`InfoCounter1.dat`** | Controller 侧写 | `loadCounterInfoFile` (L1902-1955) 实验开始时读 | 多行: `totalIterations\t<N>\nnb_loops\t<N>\nslIterations\t<N>\n[params...]\n[Duration...]` | L1909 | 🔴 active |
| 17 | **`expParams/`** （Controller 端目录） | Controller 端持续更新 | `saveExpSeq` (L3080) `shutil.copytree(r'\\CONTROLLER\\Control_exp\\expParams', filename)` | 整目录复制 | L3077-3081 | 🔴 active（**双机硬依赖，t39 已确认绝不可删**） |

### 2.4 顶层（Detector 仓库根）状态/共享文件

| # | 文件 | 写方 / 时机 | 读方 / 时机 | 格式 | 行号 |
|---|------|------------|------------|------|------|
| 18 | **`MOT_value_log.txt`** | `logging.basicConfig` 启动时设 (L62) — `sendInfoArduino_MOT` 间接触发 | （无显式读） | 标准 logging INFO 格式 | L62 |
| 19 | **`isThereAtomList.dat`** | **Refiller 端**: `Refiller_v16_Cheng_KJ.py:686/707` + `Refiller_v17_Cheng.py:939/961` | （同 Refiller 端） | 文本 | 跨文件（Det→Refiller） |
| 20 | **`trap_list.dat`** | 同上 Refiller 端 | 同上 | 文本 | 同上 |
| 21 | **`SLM_external_control.dat`** | `EXT_CONTROL_FILE = DIR_SHARED_SLM + '\\SLM_external_control.dat'` (L58) | （SLM 端读，跨进程） | 文本 | L58 (`DIR_SHARED_SLM = 'D:\\Detector_Share\\Exchange_SLM'`) |

### 2.5 其他旁路（运行时缓存）

| # | 文件 | 路径 | 写方 | 读方 | 行号 |
|---|------|------|------|------|------|
| 22 | **np_image_*_list**（内存） | `self.np_image_initial_list/assembled_n/recapture/reference/video_frame` | grabAllExperimentalFrames | analyseExperimentalFrames / saveFrames | L3630-3633 |
| 23 | **rois[].failAndRecData**（内存） | roiFinder | analyseExperimentalFrames | appendResultToDataFile | RF v17 L2494-2526 |
| 24 | **self.rois / self.selectedTrap_list** | roiFinder | Refiller / applyExpName | 各处 | RF v17 |

---

## 三、共享盘/目录约定

### 3.1 目录根常量

| 常量 | 值 | 定义行 | 用途 |
|------|------|--------|------|
| `HANDCHECK_FILE` | `//CONTROLLER//Controller_Share//InfoExchange` | L59 | 双机通信共享盘根 |
| `DIR_SHARED_SLM` | `D:\\Detector_Share\\Exchange_SLM` | L57 | SLM 外部控制共享盘 |
| `EXT_CONTROL_FILE` | `DIR_SHARED_SLM + '\\SLM_external_control.dat'` | L58 | SLM 外部控制文件 |
| `IMAGE_DIR` | `_3D//3d_images//` | L55 | 3D 图像目录（相对路径） |
| `self.dateDirectory` | `os.path.expanduser(os.path.join("D:/", time.strftime("%Y").lstrip("0"), time.strftime("%m"), time.strftime("%d")))` | L2080 | 实验日期目录 |
| `self.experimentDirectory` | `{dateDirectory}/{experimentName}` 或 `HANDCHECK_FILE/{experimentName}` (Anacon 模式) | L2067/2082 | 实验输出目录 |
| `self.trashDirectory` | `{dateDirectory}/trash` | L2036 | 数据垃圾箱 |
| `self.newtrashDirectory` | `{trashDirectory}/{experimentName}` | L2040 | 移到 trash 的子目录 |

### 3.2 三种实验目录结构

| 模式 | 触发 | experimentDirectory | 内容 |
|------|------|--------------------|------|
| **普通实验** (AnaconCheck 未勾) | `applyExpName` 路径 B (L2078-2093) | `D:/{YYYY}/{MM}/{DD}/{experimentName}/` | ROI_positions.dat, selectedROI.dat, expParams/, data.dat, *.npy |
| **Anacon 模式** (AnaconCheck 勾) | `applyExpName` 路径 A (L2062-2077) | `//CONTROLLER//Controller_Share//InfoExchange/{experimentName}/` （注：固定名 'anacondata'，L2065） | 同上（**写到共享盘**） |
| **trash** | `copytoTrash` 触发 (L1372 "sendToTrash" 按钮) | `D:/{YYYY}/{MM}/{DD}/trash/{experimentName}/` | 旧 data.dat 副本 |

### 3.3 共享盘 `//CONTROLLER//Controller_Share//InfoExchange/` 内容（双机通信）

> 根据 grep 引用梳理，**实际活跃文件** + 状态

| 文件 | Det 写 | Det 读 | Controller 写 | Controller 读 | 状态 |
|------|--------|--------|---------------|---------------|------|
| `DoExperiment.dat` | `controlDetektor` L1682 写 `[[2]]` | `AnaconThread.run` L82 | (启动时 Controller 写 `[[1]]` 让 Det 跑) | - | 🔴 active（Anacon 流） |
| `Done.dat` | `controlCondetrol` L1678 写 `[[1]]` | - | - | `Done.dat` 读判断 Det 完成 | 🔴 active |
| `InfoCounter1.dat` | - | `loadCounterInfoFile` L1909 | Controller 写实验参数表 | - | 🔴 active |
| `TalkToDetektor.dat` | L278 初始化写 `[[0]]` | 线程内 Case A 全注释 (L302-333) | - | - | 🟡 legacy-only |
| `TalkToCondeTrol.dat` | （路径在 L3147/3165/3230/3267/3324 全部注释） | 注释 | - | - | ⚫ 死代码 |
| `expParams/` | 读 (L3080) | - | 持续更新 | 写/读 | 🔴 active |
| `ROI_positions.dat` 等 | L2073 写 | - | - | - | （按 experiment） |
| `anacondata/` | L2067 写 | - | - | - | （Anacon 模式固定名） |

---

## 四、Optotune 切换注释态追查

### 4.1 当前状态（PyCam3_112_KJ_Le.py frameAcquired L4127-4157）

```python
# frameAcquired (L4127)
#Change to experimental sequence mode
self.cam.SetExposureTime(self.exposure_sequence)    # L4135
self.cameraThread.video_running = False              # L4136
self.cameraThread.experiment_running = False        # L4137

#Prepare the optotune for next plane
#阮乐何千蛟20251007：不断调用该段，会持续更新plane of interest，无法手动调节，暂时先注释
if self.optotune_fluo :                              # L4141
    next_plane_index = (self.plane_index + 1)%self.nb_planes
    cam_current = float(self.optotune_fluo.opto_planes[next_plane_index])
    # try:                                              # L4144
    #     self.optotune_fluo.set_focal_power(cam_current)  # L4145 — 注释
    # except:                                            # L4146
    #     print("Errors with optotune, debug")             # L4147 — 注释
    #     pass                                            # L4148 — 注释

#            #wait for the optotune to stabilize          # L4150
#            t_move_opto = time.time()                    # L4151
#            t = t_move_opto
#            while (t-t_move_opto) < self.t_stab_opto :   # L4153
#                t = time.time()
#                QtWidgets.QApplication.processEvents()
```

### 4.2 注释原因

> "**阮乐何千蛟20251007：不断调用该段，会持续更新plane of interest，无法手动调节，暂时先注释**"
> （PyCam3 L4140 注释）

**解读**：
- 原始逻辑：每次相机帧到达 → 算 `next_plane_index` → 通过 `set_focal_power(cam_current)` 把 Optotune 切到下一 plane → 等 `t_stab_opto` ms 稳定
- **问题**：自动 plane 切换覆盖了用户手动调节的 plane 值
- **当前绕过**：跳过 plane 切换，依赖用户在 GUI 手动控制 Optotune 平面

### 4.3 相关其他注释

| 位置 | 状态 | 说明 |
|------|------|------|
| `frameAcquired` L4141-4148 | 🟡 try/except 注释 | Optotune Fluo 切换主路径（已停用） |
| `frameAcquired` L4150-4155 | 🟡 整段注释 | wait for opto to stabilize（连带停用） |
| `analyseNewImage` L3893 | 🟡 单行注释 `self.optotune_MT.set_focal_power(focal_power)  # to do VIP` | Optotune MT 切换（明确标 VIP / 未做） |
| `analyseNewImage` L3860-3887 | 🟡 整段注释 | Arduino 等待 / startRefilling / Assembler TIMED OUT 处理（SLM assemble 路径下的旧等待逻辑） |
| `Calibration_Thread.run` L302-333 | 🟡 Case A 整段注释 | Calibration 与 Controller 文件通信路径（已死） |
| `doOneshotCalibration` L3147-3148 | 🟡 单行注释 | "filename = HANDCHECK_FILE + '/TalkToCondeTrol.dat'" 路径引用 — 改用 signal |
| L3165/3230/3267/3324 | 🟡 TalkToCondeTrol.dat 引用注释 | 同上 |

### 4.4 缺口（已知但未追完）

- `optotune_fluo.opto_planes` 数组如何被填充？（用户手动 / 配置文件 / 扫描）—— **未在本任务核实**
- 当前实际 plane 切换机制：完全靠用户手动（`Optotune` 子目录内的 GUI 控件，未读）
- `self.t_stab_opto` 设置值及物理意义：未核

---

## 五、expParams 契约追查

### 5.1 expParams 是什么

**两个含义**（容易混淆）：

| 含义 | 路径 | 角色 | 写方 | 读方 |
|------|------|------|------|------|
| **A. Controller 端 expParams 目录** | `\\CONTROLLER\\Control_exp\\expParams` | Controller 实验参数持久化的真实源 | Controller 侧更新 | **Detector 拷贝** |
| **B. Detector 端 expParams 目录** | `{experimentDirectory}/expParams` | 每次 experiment 启动时从 A 拷贝的快照 | `saveExpSeq` (L3080-3081) `shutil.copytree` | （无显式读，仅作快照） |

### 5.2 拷贝时序

| 时机 | 行号 | 动作 |
|------|------|------|
| 普通模式 `applyExpName` | L2092-2093 | `if not exists expParams: saveExpSeq(...)` — 首次创建快照 |
| Anacon 模式 `applyExpName` | L2077 | 无条件 `saveExpSeq(...)` |
| `roiIteration` 模式 (WIP) | L3084-3088 | 额外 `np.save('selected_rois_list.npy', np.array(self.list_params_SL))` |

### 5.3 内容（Controller 端 expParams/）

> 实际文件未在 Detector 仓库内——Controller 侧 `D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Controller\expParams\` 目录（**双机硬依赖，t39 已确认绝不可删**）

### 5.4 InfoCounter1.dat 关联

`InfoCounter1.dat` 字段（被 Detector `loadCounterInfoFile` L1902-1955 读）：

```
行1: totalIterations \t <N>
行2: nb_loops \t <N>
行3: slIterations \t <N>
行4: param1 \t param2 \t ... \t paramN       (slIterations 个)
行5 (可选): "Duration of one cycle" \t dur1 \t ... \t durN
```

- `currentSuperloop` / `currentIteration` 初始为 1
- `list_params_SL` 装扫描参数
- `lock1005_check` / `lockSLM_check` 可触发 1005 / SLM 锁定

### 5.5 缺口

- expParams/ 内部具体子文件清单 — 未在 Detector 仓库可见，需到 Controller 端查
- "first_equalization/" 在此流程中的角色 — 仅在首次加载时？未追
- Anacon 模式时 `experimentName='anacondata'` 是固定名 — 多次实验是否覆盖？未追

---

## 六、自检断言

- [x] **数据流全链**：① 采集（'r'→L4035）→ ② 组图（grabAllExperimentalFrames L3615-3730）→ ③ 分析（analyseExperimentalFrames L4087）→ ④ Refiller/SLM 决策（L3898-4102）→ ⑤ 落盘（appendResultToDataFile L4106）→ ⑥ updateSuperloop（L4121）
- [x] **文件契约表**：24 项（11 数据落盘 + 2 trash + 5 InfoExchange + 4 顶层状态/共享 + 2 运行时缓存），每项含写方/读方/时机/格式/行号
- [x] **共享盘/目录约定**：HANDCHECK_FILE / DIR_SHARED_SLM / 三种 experimentDirectory / InfoExchange 全表
- [x] **Optotune 注释态追查**：L4141-4148 + L4150-4155 + L3893 + L3860-3887 + L302-333 + L3147-3148 + 注释原因"20251007 阮乐何千蛟"
- [x] **expParams 契约**：含义 A (Controller 端真实源) vs B (Detector 端快照) + 拷贝时序 + InfoCounter1.dat 字段格式
- [x] **零代码删除**：本任务纯读+文档，未触碰任何 Detector 代码

---

## 七、引用关系总图（数据流相关）

```
Controller                          Detector
─────────                          ────────
executor.py L138-142               
   ↓ 'r' 串口                      
Detector Arduino ←TTL pin5→ Arduino pin6 (L2134-2189)
                                  
   ←─── Arduino pin12 ←'e' 写 L4047
                                  
   ←─── NI PFI → DAQ burst  
                                  
   ←─── 相机触发线 → pin13 → iXon 曝光
                                  
                                   waitForExperimentalFrames L4050
                                   grabAllExperimentalFrames L4081 / L3615
                                   roiFinder.analyseExperimentalFrames L4087
                                   Refiller.pleaseRefill L3898
                                   roiFinder.appendResultToDataFile L4106 ─┐
                                   self.roiFinder.saveROIs L2073/2088         │
                                   self.roiFinder.saveSelectedROIs L2075/2090  │
                                   saveExpSeq L3077 (copytree)                  │
                                   self.updateSuperloop L4121                   │
                                                                                │
   ┌── expParams/ ←────────────────────────────────────┐                      │
   │                                                    │                      │
Controller 侧: 持续更新                                  │ saveExpSeq 拷贝     │
   ↓                                                   │                      │
\\CONTROLLER\\Control_exp\\expParams → shutil.copytree ─┘                      │
                                                                                │
Controller 侧:                                                                    │
   DoExperiment.dat ←────── Det.controlDetektor L1682                           │
   Done.dat ←───────────── Det.controlCondetrol L1678                            │
   InfoCounter1.dat ──────→ loadCounterInfoFile L1909                           │
                                                                                │
   expParams 双向:                                                                │
      Controller write → \\...\InfoExchange\expParams\                          │
      Detector read (saveExpSeq) → copytree → {experimentDirectory}/expParams   │
                                                                                │
   Data 结果回传:                                                                │
      data.dat → Controller 通过共享盘/网络读（t25 协议）                         │
                                                                            ◄──┘
```

---

## 八、后续待追（移交下一棒）

1. **`optotune_fluo.opto_planes` 数据源**（GUI 手动？配置文件？扫描结果？）
2. **Controller 端 `expParams/` 子文件清单**（需访问 Controller 仓库根）
3. **`first_equalization/` 在 Controller 写入流程中的角色**（首次标定 vs 持续标定）
4. **MOT_value_log.txt 真实内容格式**（0 字节说明从未跑过；启动后预计是 `INFO - ` 前缀）
5. **TalkToCondeTrol.dat 整段被注释** — 是否已被新协议（TCP 10025/10013）取代？需对照 t25 detector_comm_protocol.md

---

**本任务边界**：纯读 Detector 仓库 + 引用 Controller 已读文档（t25/t28/t30/t39），**未读** Controller 主程序代码（ControlExp_v20.py）的 expParams 写入逻辑；Controller 侧契约需后续任务独立完成。
