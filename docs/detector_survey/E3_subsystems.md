# Detector 子设备联动深挖（E3）

**任务**：t105 · 纯读码+文档  
**仓库**：`D:\学\BaiduSyncdisk\编程\code\python\实验室控制代码\Detector`  
**范围**：Arduino 触发盒 / Refiller / ROIfinder / Equalization / Feedback

---

## 0. 总拓扑图

```
Controller                           Detector
─────────                            ────────
synchroArduino.write('r')  ──TTL──► Detector Arduino (COM3)
(executor.py L138-142)               pin6 (INPUT, rising edge)
                                     Serial.print('r') ──► Det PC

Det PC (PyCam3)                     'e' → pin12 → NI PFI → DAQ burst
read b'r' (L4035-4040)              (hardware trigger, Det has final control)
(L4047)write bytearray('e')

                                     pin13 1ms → iXon external trigger
                                              ↓
                                     frameAcquired → ROI analysis
                                              ↓
                                     ROIFinder.analyseExperimentalFrames(L2452)
                                              ↓
                                     [if equalization active]
                                     EqualizationSocketThread.send_weights(weights)
                                              ↓
                                     SLM (port 12346)

ROIfinder_v18_wt.py
  ├─ EqualizationSocketThread (QThread, port 12346)
  ├─ analyseExperimentalFrames (L2452): 4-frame analysis per ROI
  ├─ getAtomsPresenceFromVideo (L2408): per-trap atom detection
  └─ pleaseRefill / pleaseRefillSLM → Refiller Arduino

Refiller_v17_Cheng.py
  ├─ refillingMode_combo: do nothing / fill arbitrary / benchmarking / SLM assemble
  ├─ pleaseRefillSLM (L934): SLM assemble mode → arduino.startRefilling()
  └─ Refiller Arduino (COM13/COM14): DAC 电压驱动 Refiller 台
```

---

## 1. Arduino 触发盒（Detector 侧）

### 1.1 固件位置
**文件**：`Detector/PyCam3_112_KJ_Le.py`  
**固件段**：L2119-2209（约 90 行内联注释，Arduino .ino 代码逻辑）

### 1.2 引脚功能

| 引脚 | 方向 | 功能 | 触发条件 |
|------|------|------|----------|
| pin6 | INPUT（外部触发） | 接收 Controller Arduino TTL 上升沿，同步握手 | 外部上升沿 → `Serial.print('r')` 给 Det PC（L2181-2185） |
| pin11 | OUTPUT（monitor） | 监控引脚（注释有，调试用） | — |
| pin12 | OUTPUT | 发 TTL 给 NI PFI，触发 DAQ 实验序列 | 收到 'e' 命令 → pin12 HIGH 1ms（L2194-2199） |
| pin13 | OUTPUT | 触发 iXon 相机曝光 | `tryTriggerCamera()`：双条件满足（cameraToFire && cameraArmed）→ pin13 HIGH 1ms（L2143-2154） |

### 1.3 时序（每 iteration）

```
1. Controller: synchro_arduino.write('r')     [executor L138]
2. → Detector Arduino pin6 rising edge
3. → Serial.print('r') → Det PC read b'r'   [PyCam3 L4035-4040]
4. Det PC: ser.write(bytearray('e', 'ascii'))  [L4047]
5. → Detector Arduino: 'e' case → pin12 HIGH 1ms → NI PFI
6. → DAQ burst 开始播放（硬件触发，Controller NI 任务）
7. 同时：相机触发线 → interrupt0 → 相机 ARM 响应
8. DAQ 播放期间：NI 相机触发线 → interrupt0 → Detector Arduino
9. Detector Arduino: interrupt0 → (iXon ARM interrupt1 ready?) → pin13 HIGH 1ms
10. iXon: 外部触发 → 曝光 → 帧到达
11. Det PC: frameAcquired → ROI analysis
```

### 1.4 关键代码位置
- `'r'` 读：`PyCam3_112_KJ_Le.py` L4035-4040
- `'e'` 发：`PyCam3_112_KJ_Le.py` L4047
- pin12 时序：`.ino` 内 `case 101` L2194-2199（注释）
- pin13 时序：`.ino` 内 `tryTriggerCamera()` L2143-2154
- pin6 上升沿处理：`.ino` 内 L2181-2185（注释）

---

## 2. Refiller（原子再填充台）

### 2.1 当前版本
**文件**：`Detector/Refiller/Refiller_v17_Cheng.py`（1183 行）

### 2.2 四种工作模式

| 模式 | 代码位置 | 行为 |
|------|----------|------|
| `do nothing` | `on_mode_changed` index 0 | 无操作 |
| `fill arbitrary` | index 1 | `pleaseRefill()` → `arduino_horizontal/vertical.startRefilling()` |
| `benchmarking` | index 2 | 基准测试模式 |
| `SLM assemble` | index 3 | `pleaseRefillSLM()` → SLM 组装模式 |

### 2.3 核心方法

**`pleaseRefill(isThereAtomList, filledTrapsList, plane_index, dump_moves_bool)`** — L815
- 输入：各陷阱原子存在状态列表
- 逻辑：计算需要移动的陷阱，产生移动序列
- 输出：发送指令给 Refiller Arduino（horizontal + vertical DAC）

**`pleaseRefillSLM(isThereAtomList)`** — L934
- SLM 组装专用版本
- `startRefilling()` 分别调用 horizontal + vertical Arduino
- 关键行：L1007-1008, L1034-1035

### 2.4 Arduino 连接
- **Refiller Arduino**：`Arduino_forRefiller_v10_Cheng.py`
- **当前固件版本**：v10（`Refiller_v17_Cheng` 注释中提到）
- **COM 端口**：`COM13`（vertical）+ `COM14`（horizontal）
- **波特率**：`250000`（注释："OUTDATED SINCE WE NOW USE THE NATIVE USB PORT"）
- **Refiller 台**：两块 Arduino 控制 Refiller 台 X/Y 移动（2 轴 DAC）

### 2.5 SLM assemble 流程
```
Refiller_v17_Cheng.py
  └─ refillingMode_combo → on_mode_changed(index=3)
       └─ SLM_assemble 模式激活
            └─ pleaseRefillSLM(isThereAtomList) [L934]
                 └─ arduino_horizontal.startRefilling() [L1007-1008]
                 └─ arduino_vertical.startRefilling() [L1034-1035]
                      └─ Refiller Arduino → DAC 电压 → Refiller 台移动
```

---

## 3. ROIfinder（原子位置检测）

### 3.1 当前版本
**文件**：`Detector/ROIfinder_v18_wt.py`（2650 行）

### 3.2 核心分析流程

**`analyseExperimentalFrames(initFrame, assembledFrame, recaptureFrame, referenceFrame, videoImage, videoFrame, z_plane=0)`** — L2452
```
输入：4 帧图像（初始 / 组装 / 重捕获 / 背景）
处理：
1. 计算各帧平均灰度（meanLevel_frames）
2. 对每个 ROI：
   a. 提取 ROI 区域像素
   b. 若 pixel_list 非空，用其指定像素；否则用全 ROI 区域
   c. 计算平均荧光强度 atomFluorescence = np.mean(useful_pixel)
   d. 与阈值比较：atomFluorescence > threshold → 有原子
3. 保存 failAndRecData（4 值列表）
4. 截断保持与 data_length 一致
```

**`getAtomsPresenceFromVideo(currentImage, imageVideoFrame, data_length=200, z_plane=0)`** — L2408
```
用途：视频帧中快速检测各 ROI 原子存在状态
算法：
1. 遍历当前 z_plane 的所有 ROI
2. 提取 ROI 区域，计算平均荧光
3. 与阈值（threshold_list[-1] + background_diff_videoVSexperiment）比较
4. 设置 roi.is_there_atom 布尔标志
5. 返回 isThereAtomList
```

### 3.3 ROI 保存契约

| 方法 | 行号 | 功能 |
|------|------|------|
| `saveROIs(filename, pixel_list=False)` | PyCam3 L2073 | 保存 ROI 坐标到 `ROI_positions.dat` |
| `saveSelectedROIs(filename)` | PyCam3 L2075 | 保存选中 ROI 索引到 `selectedROI.dat` |
| `loadROIs()` | PyCam3 L2864（注释） | 从文件加载 ROI |

**保存位置**：`experimentDirectory/ROI_positions.dat`（与 expParams 同目录）

### 3.4 阈值算法

```python
threshold = roi.threshold_list[-1] + self.background_diff_videoVSexperiment
is_there_an_atom = atomFluorescence > threshold
roi.is_there_atom = is_there_an_atom
```

- `threshold_list[-1]`：历史阈值序列的最后一个
- `background_diff_videoVSexperiment`：实验帧与视频帧的背景差（动态校正）

---

## 4. Equalization（等化线程）

### 4.1 架构

**类**：`EqualizationSocketThread(QtCore.QThread)` — L70-184

```
EqualizationSocketThread
  ├─ 作为 SERVER 监听 port 12346
  ├─ 接收 SLM 连接（#run_iter;weights;% 协议）
  ├─ measure_lifetime(iter) signal → ROIfinder
  └─ send_weights(weights) → SLM
```

### 4.2 协议

| 方向 | 消息格式 | 说明 |
|------|----------|------|
| SLM → Detector | `#run_iter;data;%` | SLM 发来权重数据 |
| Detector → SLM | `#run_iter;weights;%` | Detector 发归一化寿命（normalized lifetime） |

### 4.3 触发点（⚠️ 缺口）

**启动位置**：`ROIfinder_v18_wt.py` L930-946

```python
def _start_equalization(self):
    self._equal_active = True
    self.equalThread = EqualizationSocketThread(listen_port=12346)
    self.equalThread.set_interval(self._equal_interval)
    self.equalThread.measure_lifetime.connect(
        self.measure_lifetime, type=Qt.DirectConnection)
    self.equalThread.connection_changed.connect(self._on_slm_connection)
    self.equalThread._active = True
    self.equalThread.start()
```

**触发点**：人工按钮 `toggle_equalization`（L923），由用户在 ROIfinder GUI 手动触发，**非实验自动触发**。

**⚠️ 缺口**：Equalization 不是实验循环自动触发，而是独立 Socket 线程等待 SLM 连接后按间隔 `_equal_interval` 驱动。`_equal_interval` = `data_length * (1/(fps-2)) + 1`（L938），默认 ~2 秒。与实验循环无硬同步。

### 4.4 权重计算（measure_lifetime）

**位置**：L979-1156

```
measure_lifetime(iter)：
1. 对每个 ROI：
   a. 计算填充因子 filling_frac = mean(atoms_present[i:i+N])
   b. 找第一个满足 filling_frac > filling_fraction_value 的索引
   c. 记录 time_capture = 填充时间
2. 构建 data：[[lifetime, mean_step, x, y, normalized_lifetime], ...]
3. 保存到 equalize_data_iter/
4. send_weights([row[4] for row in data])  # normalized_lifetime
5. QTimer.singleShot(_equal_interval, _next_equal_iteration)
```

---

## 5. Feedback（反馈写回路径）

### 5.1 ROI → Controller 反馈路径

**结论：直接写回路径不存在**。

ROIfinder 分析结果通过以下间接路径传回 Controller：

| 路径 | 机制 | 位置 |
|------|------|------|
| TCP 消息 | `writeToCondetrolSignal.emit("X\tvalue")` | PyCam3 L3144/3162/3228/3265/3322 |
| 共享文件 | `anacondata/data.dat`（ROI 分析数据） | ROIfinder L2555-2584 |
| SLM weights | EqualizationSocketThread → SLM | ROIfinder L1147-1149 |

### 5.2 消息协议

```
writeToCondetrolSignal.emit("code\tvalue")

code 含义：
"1" = 校准完成（L3144）
"2" = 某种状态更新（L3265）
"3" = 某种状态更新（L3322）
"4" = 校准中（L3162/3228）
```

**⚠️ 缺口**：ROI 原子存在状态（`isThereAtomList`）没有直接通过 TCP 写回 Controller。Controller 不知道哪个陷阱有原子。

### 5.3 photoDiode

- ROIfinder 代码中**无 photoDiode 引用**（grep 无结果）
- photoDiode（光电二极管）用于监测总荧光强度，在当前 ROI 框架中已被 ROI 均值替代

### 5.4 缺失的闭环

```
期望闭环（缺失）：
ROI.is_there_atom → TCP "atom_present\tatom_list" → Controller
                              ↓
                        SLM 参数调整或 Refiller 指令

实际闭环：
ROI.is_there_atom → Refiller.pleaseRefill() → Refiller Arduino
                   ↓
             SLM weights → EqualizationSocketThread → SLM (port 12346)
```

**关键缺口**：ROI 原子状态到 Controller 的直接反馈路径**不存在**。当前只有 SLM 等化线程通过自定义 Socket 与 SLM 通信，Controller 完全不知情。

---

## 6. 缺口汇总

| 缺口 | 严重度 | 描述 |
|------|--------|------|
| **Equalization 非实验同步触发** | 🟡 中 | Equalization 按固定间隔 `_equal_interval` 驱动，与实验迭代无硬同步；按钮手动触发 |
| **ROI 状态无写回 Controller** | 🔴 高 | `roi.is_there_atom` 没有 TCP 消息路径回 Controller；Controller 不知道原子存在状态 |
| **Refiller 无自动触发** | 🟡 中 | Refiller 由人工触发（GUI 按钮），原子检测结果需要人工判断是否 refill |
| **photoDiode 未集成** | 🟡 低 | ROIfinder 无 photoDiode 引用；总荧光监测被 ROI 均值替代 |

---

## 7. 验收断言

- [x] **Arduino 触发盒**：固件段 L2119-2209，pin6/11/12/13 功能全部核实（行号证据）
- [x] **Refiller**：4 模式全部找到（`pleaseRefill` L815，`pleaseRefillSLM` L934，`startRefilling` L1007-1008）
- [x] **ROIfinder**：原子检测算法（`analyseExperimentalFrames` L2452 / `getAtomsPresenceFromVideo` L2408）核实，阈值算法核实
- [x] **Equalization**：触发点 = 按钮手动触发（**非实验自动触发**）已确认
- [x] **Feedback 写回**：ROI 状态到 Controller 的直接写回路径**不存在**（仅 SLM 等化有独立 Socket）
- [x] **photoDiode**：grep 无结果，未在 ROIfinder 中集成
