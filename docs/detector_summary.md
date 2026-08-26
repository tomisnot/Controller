# Detector 相机代码研读汇总（双机系统全图）

> 队长汇总 · 2026-08-26 · 输入 = 6 份研读（det1-det6：t23-t28）
> 原始状态已存档（Detector git commit 69a78da，3186 文件）

---

## 一、主程序判定（det1/det2）

| 程序 | 文件 | 相机 | 角色 |
|---|---|---|---|
| **原子相机主程序** | `PyCam3_112_KJ_Le.py`（4469 行） | Andor iXon Ultra（`AndorCamera.Andor_iXon_Ultra_Cheng`） | 主实验程序：原子荧光成像 + ROIfinder + Refiller + Optotune |
| **陷阱相机** | `trapCamera_v14_Test.py`（2491 行） | TheImagingSourceCamera（TIS DMK，tisgrabber DLL） | 独立程序：阱对准/光强/equalization |
| 反馈 GUI | `Pixel_perfect_v12_RM.py` | 示波器（adressing 强度） | 实时反馈校正（独立 GUI） |

## 二、触发链（det2/det3/det4，硬件强耦合）

```
Controller executor 写 'r'（iteration 完成，executor L138-142）
→ 同步 Arduino（Synchronization_trigger_Arduino.ino case 114 → pin5 10ms TTL）
→ Detector "Camera Trigger" Arduino（COM3，固件内嵌 PyCam3 L2119-2209）
   pin6 synchro 上升沿 → 串口 'r' 给 Detector PC（PyCam3 L4035-4040）
→ Detector doExperiment 读 'r' → 发 'e'（L4047）→ pin12
→ NI PFI 触发 → DAQ 序列播放 + NI 相机触发线 → interrupt0 → pin13
→ iXon 外部触发拍照（SetTriggerMode(1) L2247）
```

**触发权归属的精确答复**：触发消息 **Controller 主动发 'r'**，Detector 是接收方；但 Detector 读到 'r' 后**立即发 'e' 触发相机拍照**（响应动作在相机电脑）。"相机电脑控制触发"= Detector 掌握**相机拍照的最终触发权**（还可在 Start 之外自主触发：原子数条件/DoExperiment.dat 文件）。

## 三、暂停机制（det2/det3 确认，Q3 最终答案）

**暂停完全在 Detector 端 GUI 实现**：
- `PyCam3_112_KJ_Le.py` L1119 `pauseExperimentChkbx`（暂停实验复选框）
- L4177-4179：`while self.pauseExperimentChkbx.isChecked(): processEvents()` 死等循环（每帧实验后）
- Controller 端 grep **全无 pause/resume/stop 代码，完全不知情**
- 暂停粒度 = 一次 image acquisition 后（doExperiment 返回），与 Controller stopExperiment 的 iteration 级粒度**不同**（更细）

**这就是"暂停在相机电脑控制"的实现**——我们之前只在 Controller 里找 pause 找不到，因为它根本在 Detector 侧。

## 四、通信三通道（det3 全核实）

### ① TCP 双 socket（网线，切片 4080+"sliced"）
- Controller：receiver 绑 10025 等 Det 连入 + sender 连 Det 10013
- Detector：listen 10013 + sender 连 Controller 10025（PyCam3 L129-138）
- 消息协议 1/2/3/4（校准：加载/完成/停止/重载）生产与消费位置全部核实

### ② 共享文件夹 InfoExchange（= //CONTROLLER/Controller_Share/InfoExchange）
| 文件 | 写入方 | 读取方 | 语义 |
|---|---|---|---|
| DoExperiment.dat | Controller（controlDetektor L3002）| Detector（AnaconThread 0.5s 轮询）| 1=开始实验，2=结束 |
| Done.dat | Detector | Controller | 实验完成 |
| TalkToCondeTrol.dat | Detector | Controller（executor L184-202）| 校准请求 1/2/3/4 |
| TalkToDetektor.dat | Controller | Detector | 校准状态 |
| anacondata/data.dat | Detector | Controller（AnaconData L3080）| 荧光数据 → FOM 反馈闭环 |
| InfoCounter1.dat | Controller（write_info_exchange L2807）| Detector（L1908）| iteration 计数 |
| UpdatePulse.dat | Controller（AnaconPulse L3136）| ？（待补）| 脉冲更新 |

### ③ Arduino 串口握手（'r'/'e'/'c'/'t'）
- Controller 同步 Arduino（Synchronization_trigger_Arduino.ino）
- Detector 触发 Arduino（Andor_trigger_arduino_v3.ino：NI PFI AND iXon ARM）
- Refiller Arduino（搬原子，pause 后 reset）

## 五、采集流程（det2）

CameraThread 帧循环 → frameAcquired（L4127-4233）→ doExperiment（L3979-4125）：
等 'r' → 发 'e' → waitForExperimentalFrames（轮询 GetNumberNewImages，超时=exp_length）→ grabAllExperimentalFrames（initial/assembled/recapture/reference 四类帧）→ ROI 分析 → Refiller 搬原子 → saveFrames npy + appendResultToDataFile

**时序位置**：相机采集在 DAQ 完成后、下一 iteration 前（串行，固定延迟），Detector 不感知 SuperLoop 结构。

## 六、equalization / 反馈 / ROI（det5/det6）

- **光强均衡化**：首次抛物线权重（first_run_equalization_GE.py）→ batch 采样（Equalization 线程轮询 message.txt）→ lmfit 拟合填充率
- **Pixel_perfect 反馈闭环**：Detector 示波器测强度 → 校验 → 校正系数 → TCP（10.117.48.32:10085）→ Controller coeff/bool（L1487-1502）→ executor 迭代末 FeedbackLoop → AWG 振幅更新（下一迭代生效）
- **ROIfinder**：差分图 → 最亮像素聚类 → rois.dat/selected_trap.npy

## 七、清理方案（det1 清单，git 可回滚）

| 级别 | 内容 |
|---|---|
| **直接删** | 9 个 conflicted copy、2 个 not_working、20+ 测试/调试文件、根目录 0-19.npy（~28MB 运行时产物）、temp.df3 |
| **归档 legacy/** | PyCam3_78-97（20 个历史版）、trapCamera_v4-13、ROIfinder_v9-14、Pixel_perfect v1-v11（留 v12×2）|
| **保留** | PyCam3_112_KJ_Le、trapCamera_v14_Test、patterns/ 300+ .dat（配置数据）、expParams/、Current_reference_file*.txt、Refiller/Optotune/_3D 驱动 |

## 八、对 GUI 方案的硬含义

1. **协同非主从**：Detector 可独立触发实验（原子数/文件）——新版运行控制必须理解双机协同
2. **暂停双机对齐**：新版暂停键需与 Detector 的 pauseExperimentChkbx 语义对齐（或通过 TCP 发暂停消息——目前协议无此消息，需扩展）
3. **expParams copytree 硬依赖**：新版改存档路径必须保持 InfoExchange 兼容
4. **新版 GUI 可接入**：Detector 连接状态灯/校准进度/触发计数/暂停状态（通过 TCP 扩展或文件信号）
5. **feedbackAmplitude 闭环**：新版需"反馈状态面板"（coeff/bool/时间戳）+ 手动触发 + 消息留痕
6. **trapCamera 无 bridge adapter**：新版 GUI 看相机画面需新建适配器（经 DIR_SHARED_SLM/message.txt）

## 九、遗留待补（det3 标注）

1. UpdatePulse.dat 的 Detector 侧消费者
2. InfoCounter1.dat 的 Controller 侧写入方完整语义
3. 'c'/'t' 串口消息的精确语义
