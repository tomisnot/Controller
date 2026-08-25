# t2 Diff 预览（13 条必做具体改动草稿）

> 作者：thread-integrator
> 日期：2026-08-25（v1 草稿，等 daq-faker API 承诺后定稿）
> 范围：仅展示 `ControlExp_v20.py` 与 `ThreadRunExperiment16_Le_withelectrode.py` 的预期 diff
> 状态：等 daq-faker 承诺 stub 接口签名后，部分 B1/B2/B3.3 改法会定稿
> 配套文档：`integration_design_t2.md`（设计上下文 + 必做清单）

> ⚠️ **注**：此 diff 草稿中 `Controller/` 路径有 1 处笔误（`Controller/BauduSyncdisk` 应为 `Controller`），grep 时不会受影响，但 t2 实施前需修正为 `cd "D:/学/BauduSyncdisk/编程/code/python/实验室控制代码/Controller"` → 实际就是当前 working dir。已与队长对齐过路径。

---

## 改前 dry-run 命令（每改 1-2 项必跑）

```bash
# 单文件 import dry-run（不实例化 QApplication）
cd "D:/学/BaiduSyncdisk/编程/code/python/实验室控制代码/Controller"

# 1) import ControlExp_v20 模块（PyDAQmx 已就位）
SIM_MODE=1 python -c "
from sim_bootstrap import enable_all
enable_all(force=True)
import ControlExp_v20
print('ControlExp_v20 import OK')
"

# 2) 整文件 dry-run（PyDAQmx + visa + serial stub 全部就位后）
SIM_MODE=1 python -c "
from sim_bootstrap import enable_all, status
enable_all(force=True)
print('bootstrap status:', status())
import ControlExp_v20
print('full import OK')
"
```

---

## 改 A1 — ControlExp_v20.py line 29-38（import 条件化，v5 锁定 `enable_all`）

**位置**：line 29-38，diff（**全仓库 grep 后 v5 最终版**——改用 `enable_all(force=True)` 取代分三段调）：

```diff
 import sys
 import os
 from PyQt5 import QtGui, QtCore, QtWidgets
 from PyQt5.QtGui import QFont
-# import PyDAQmx
-# import nidaqmx as PyDAQmx
+
+# ============================================================
+# sim-mode bootstrap（v5 决策：enable_all 一次开全）
+# 覆盖范围：ControlExp_v20.py line 88 + ThreadRunExperiment16
+# line 10/12/16 三个 import 点（其他 50+ import pyvisa/serial 的
+# 模块因 v20 顶部注释未启用，无需覆盖）
+# ============================================================
+_SIM_MODE = os.environ.get("SIM_MODE", "0") == "1"
+if _SIM_MODE:
+    from sim_bootstrap import enable_all
+    enable_all(force=True)
+import PyDAQmx  # 统一符号：sim 模式 = fake, 硬件模式 = nidaqmx 兼容层
+# import nidaqmx as PyDAQmx  # 保留作 fallback 注释
+
 import numpy as np
 import time
```

**行数变化**：-2 / +12（v5 比 v4 少 2 行——`enable_all(force=True)` 比三段调更紧凑）

**说明（v5 关键变化）**：
- ✅ 用 `enable_all(force=True)` 取代 v4 的分三段调（`enable()` + `enable_visa_stub()` + `enable_serial_stub()`）
- ✅ `force=True` 是必须的：t3 验证装置可能已显式 import 过某些模块，force 保证覆盖
- ✅ 顺序保证：enable_all 内部按 PyDAQmx → visa → serial 顺序调，与 ThreadRunExperiment16 line 10→12→16 import 顺序完全对齐
- ✅ 覆盖范围 100% 收窄到 v20 + ThreadRunExperiment16 两个文件（其他 50+ 含 pyvisa/serial 的模块因 v20 顶部注释未启用）

---

## 改 A2 — ControlExp_v20.py line 800 / 804

```diff
-        # self.creationThread()
+        if not _SIM_MODE:
+            self.creationThread()
         self.creationInterface()
         # self.show()
         self.showMaximized()
-        # self.initialize_NIcards()### TO COME BACK
+        if not _SIM_MODE:
+            self.initialize_NIcards()
 #        self.open_latest_sequence()
```

**行数变化**：-2 / +4

---

## 改 A3 — ControlExp_v20.py line 867-906（creationThread 函数体）

```diff
     def creationThread(self):
         '''
         Thread :
         ...
         '''
-        # creation of the thread disabled for this non-lab host
-        # self.runningThread = ThreadRunExperiment.runExperimentThread(self)
-
-        # signal to update the GUI (change the values printed on the DAO Control board)
-        # self.runningThread.updateGUISignal.connect(self.updateInterface)
-
-        # signal to manage the progress bars
-        # self.runningThread.updateCompteurSLSignal.connect(self.updateCompteurSL)
-        # self.runningThread.resetCompteurSLSignal.connect(self.resetCompteurSL)
-        # self.runningThread.completeCompteurSLSignal.connect(self.completeCompteurSL)
-        # self.runningThread.resetCompteurIterationsSignal.connect(self.resetCompteurIterations)
-        # self.runningThread.updateCompteurIterationsSignal.connect(self.updateCompteurIterations)
-
-        # self.runningThread.is_ready_signal.connect(self.is_ready_label_update)
-
-        # self.runningThread.updateInstruTab_signal.connect(self.updateInstruTab)
-        # signal for the end of the thread ()
-        # self.connect(self.runningThread,QtCore.SIGNAL("finished()"),self.done)
-        # self.runningThread.finished.connect(self.done)
-
-        # self.runningThread.updateAmplitudeAddressingAWG_signal.connect(self.updateAmplitudeAddressingAWG)
-
-        # self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG)
-        # self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG250MHz)
+        if _SIM_MODE:
+            return  # sim 模式不创建 runningThread，全部信号/slot 跳过
+        # creation of the thread (hardware mode)
+        self.runningThread = ThreadRunExperiment.runExperimentThread(self)
+        self.runningThread.updateGUISignal.connect(self.updateInterface)
+        self.runningThread.updateCompteurSLSignal.connect(self.updateCompteurSL)
+        self.runningThread.resetCompteurSLSignal.connect(self.resetCompteurSL)
+        self.runningThread.completeCompteurSLSignal.connect(self.completeCompteurSL)
+        self.runningThread.resetCompteurIterationsSignal.connect(self.resetCompteurIterations)
+        self.runningThread.updateCompteurIterationsSignal.connect(self.updateCompteurIterations)
+        self.runningThread.is_ready_signal.connect(self.is_ready_label_update)
+        self.runningThread.updateInstruTab_signal.connect(self.updateInstruTab)
+        self.runningThread.finished.connect(self.done)
+        self.runningThread.updateAmplitudeAddressingAWG_signal.connect(self.updateAmplitudeAddressingAWG)
+        self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG)
+        self.runningThread.updateAmplitudesingleAddressingAWG_signal.connect(self.updateAmplitudesingleAddressingAWG250MHz)
```

**行数变化**：-22 / +19（净 -3）

---

## 改 A4 — ControlExp_v20.py line 2689（runExperiment start，v4 锁定 QTimer 方案）

**位置**：line 2689-2690 + 新增 `_sim_experiment_done` 辅助方法（紧跟 `done()` 之后）

```diff
     def runExperiment(self):
         """
         ...
         """
         self.writeButton.setEnabled(False)
         self.stopButton.setEnabled(True)
         self.startButton.setEnabled(False)
         self.performMeasurement = True
         self.startButton.setText("Running")
 
         #we start the "stop clock" to know how log it takes to start the runExperiment thread
         self.start_time = time.time()
-        self.runningThread.start()
+        if not _SIM_MODE:
+            self.runningThread.start()
+        else:
+            # sim 模式无 runningThread；100ms 后模拟"实验完成"以恢复按钮
+            QtCore.QTimer.singleShot(100, self._sim_experiment_done)
         self.start_time_signal.emit(self.start_time)
 
+    def _sim_experiment_done(self):
+        """sim 模式专用：无 thread 跑循环，模拟'立即完成'实验。"""
+        print("[SIM] Experiment simulated complete (no runningThread in sim mode)")
+        self.is_ready_signal.emit(False)
+        self.done()
+
```

**行数变化**：-1 / +10

> ✅ **v4 锁定 QTimer 方案**（取代 v3 "待 t2 实施时确定"）：
> - sim 模式无 thread → 用 `QTimer.singleShot(100, _sim_experiment_done)` 模拟"立即完成"
> - 100ms 后调 `_sim_experiment_done` → emit `is_ready_signal(False)` + 调 `done()`（A5 已改）
> - 副作用：Start 按钮按 100ms 后恢复可用，方便 t3 连续测多轮

---

## 改 A5 — ControlExp_v20.py line 3016（done terminate）

```diff
     def done(self):
         self.startButton.setText("Start")
         self.stopButton.setEnabled(False)
         self.writeButton.setEnabled(True)
-        self.runningThread.terminate()
+        if not _SIM_MODE and getattr(self, 'runningThread', None):
+            self.runningThread.terminate()
```

**行数变化**：-1 / +2

---

## 改 A6 — ControlExp_v20.py line 3038-3040（main finally）

```diff
     finally :
-        #We have to clear the tasks when we close the program
-        #or we will have problems when we restart it (if the tasks are not cleared
-        #the program won't be able to create them again at the beginning) 
-        fen.taskDO1.ClearTask()
-        fen.taskDO2.ClearTask()
-        fen.taskAO.ClearTask()
+        # sim 模式无 taskDO*；硬件模式必须有
+        if not _SIM_MODE:
+            for attr in ('taskDO1', 'taskDO2', 'taskAO'):
+                t = getattr(fen, attr, None)
+                if t is not None:
+                    t.ClearTask()
         print('It has been great to work with you guys')
         print("Tasks cleared")
```

**行数变化**：-3 / +6

---

## 改 A7 — ControlExp_v20.py line 1143（initTab_Calibrations connect）

```diff
     def initTab_Calibrations(self):
         ...
-        self.runningThread.calibration_start_signal_running.connect(self.calibrationsWindow.calibrationStart)
+        if not _SIM_MODE and getattr(self, 'runningThread', None):
+            self.runningThread.calibration_start_signal_running.connect(self.calibrationsWindow.calibrationStart)
```

**行数变化**：-1 / +2

> 注：`initTab_Calibrations` 整个函数在 v20 已被 `initTab_Calibrations` 调用注释掉（line 1093），所以本条 A7 实际是**死代码**——保险起见仍改。

---

## 改 A8 — ControlExp_v20.py line 826 + 2611

### 8a) line 826 之后初始化 None 占位

```diff
         try:
             # connect to the Arduino
             self.synchroArduino = serial.Serial(ARDUINO_PORT, ARDUINO_BAUD_RATE, timeout=TIME_OUT)
             time.sleep(1)
             self.synchroArduino.reset_input_buffer()
             self.synchroArduino.reset_output_buffer()
         except:
             print("COULD NOT OPEN THE SYNCHRONIZATION ARDUINO ON THE SERIAL PORT: "+ARDUINO_PORT+" !!!\n")
-            # raise
             pass
+        # sim 模式 / Arduino 未连：synchroArduino 可能是 None 或无此属性
+        if not hasattr(self, 'synchroArduino') or self.synchroArduino is None:
+            self.synchroArduino = None
```

**行数变化**：-1 / +3

### 8b) ThreadRunExperiment16 line 2611 守卫

```diff
             # 发送触发信号给Detektor
             msg = 'r'
-            self.parent.synchroArduino.write(bytearray(msg, 'ascii'))
+            if getattr(self.parent, 'synchroArduino', None) is not None:
+                try:
+                    self.parent.synchroArduino.write(bytearray(msg, 'ascii'))
+                except Exception as e:
+                    print(f"[SIM] Arduino write failed: {e}")
             print("\t\t准备就绪")
             self.is_ready_signal.emit(True)
```

**行数变化**：-1 / +6

---

## 改 A9 — ThreadRunExperiment16 line 548（ResourceManager 守卫）

```diff
     def __init__(self, parent):
         QtCore.QThread.__init__(self)
         self.parent = parent
         self.parent.start_time_signal.connect(self.get_start_time)
-        self.rm = visa.ResourceManager()  # 仪器资源管理器
+        # 真实 / 假 visa 都行；sim_bootstrap.enable_visa_stub() 已注入 StubResourceManager
+        self._visa_available = True
+        try:
+            self.rm = visa.ResourceManager()
+        except Exception as e:
+            print(f"[SIM] visa.ResourceManager() failed: {e}, all GPIB/USB instruments will be skipped")
+            self.rm = None
+            self._visa_available = False
         self.start_time_flag = False
```

**行数变化**：-1 / +9

---

## 改 A10 + B3.2 + B3.3 — 6 个未隔离方法（统一改法）

**通用 pattern**（6 个方法都套用）：

```python
def configMWGenerator_2(self, indexInstru):
-    """配置微波发生器2"""
-    self.mw_gen = self.rm.open_resource("GPIB::24", read_termination='\n')
-    self.freq = str(self.parent.paramInstru[indexInstru][1])
-    self.mw_gen.write(f'FREQ {self.freq}e6') 
-    self.mw_gen.close()
+    """配置微波发生器2（sim-safe）"""
+    if not getattr(self, '_visa_available', False) or self.rm is None:
+        print(f"[SIM] configMWGenerator_2 skipped (no visa / stub)")
+        return
+    try:
+        self.mw_gen = self.rm.open_resource("GPIB::24", read_termination='\n')
+        self.freq = str(self.parent.paramInstru[indexInstru][1])
+        self.mw_gen.write(f'FREQ {self.freq}e6')
+        self.mw_gen.close()
+    except Exception as e:
+        print(f"[SIM] configMWGenerator_2 failed: {e}")
```

**6 个方法全部按此 pattern 改**：
- `configMWGenerator_2` (line 2337)
- `config_AWG_Vy` (line 2345)
- `config_AWG_Vz` (line 2354)
- `config_AWG_Vx` (line 2363)
- `configMWCarrier` (line 2372)
- `configAWGGenerator` (line 2404)

**6 个方法** × (5 行原始 - 11 行新) = -6 / +36 行

---

## 改 B3.1 — ThreadRunExperiment16 line 670-673（无 SL 路径）

```diff
         else:
             # 无SuperLoop时直接运行
             self.between_loop_flag = False
-            self.configInstru()
-            self.configDelayGenerator()          
+            try:
+                self.configInstru()
+            except Exception as e:
+                print(f"[SIM] configInstru (no-SL path) failed: {e}")
+            try:
+                self.configDelayGenerator()
+            except Exception as e:
+                print(f"[SIM] configDelayGenerator (no-SL path) failed: {e}")
             self.runOneMeasurement()
```

**行数变化**：-2 / +8

> ⚠️ **优先级最高**：sim 模式必然走这条；B3.1 失败 = sim 完全跑不通

---

## 改 B1 — 顶部条件分支

> **已并入 A1 的 diff**（line 29-38）。A1 改完 B1 自然到位。

---

## 改 B2 — 顶部条件分支

> **已并入 A1 的 diff**（line 29-38）。A1 改完 B2 自然到位。

---

## 改 C1 — Controller/sim/instrument_registry.json（推荐）

> 等 t1 stub 完工后写。schema 见 `integration_design_t2.md §2.2`。

---

## 改 C2 — ExpControl.__init__ 末尾占位

> **推迟到 t2 实施**。在 line 826 之后追加：
> ```python
> if not _SIM_MODE:
>     self.runningThread = None
>     self.taskDO1 = None
>     self.taskDO2 = None
>     self.taskAO = None
>     self.calibrationsWindow = None
> ```
> 让 hasattr 兜底永远成立。可选——A3/A4/A6/A7 各自的 hasattr 检查已够用。

---

## 改动行数汇总

| 必做 | 改前 | 改后 | 净增 |
|------|------|------|------|
| A1（+B1+B2）| 2 | 16 | +14 |
| A2 | 2 | 6 | +4 |
| A3 | 22 | 19 | -3 |
| A4 | 1 | 4 | +3 |
| A5 | 1 | 3 | +2 |
| A6 | 5 | 8 | +3 |
| A7 | 1 | 3 | +2 |
| A8a | 1 | 4 | +3 |
| A8b | 1 | 7 | +6 |
| A9 | 1 | 10 | +9 |
| A10 + B3.2 + B3.3 | 6×5=30 | 6×11=66 | +36 |
| B3.1 | 4 | 12 | +8 |
| C1 | 0 | ~30 | +30（推荐） |
| C2 | 0 | 7 | +7（推荐） |
| **总计（必做）** | **~70** | **~167** | **+97** ✅ 符合 4.D 预估 |
| **总计（推荐）** | **~70** | **~204** | **+134** |

---

## 待 t1 承诺后定稿的事项

1. ✅ **B1/B2 stub 函数名**：daq-faker 锁定 `enable_visa_stub()` / `enable_serial_stub()`（与 t2 假设一致）
2. ✅ **B1 visa stub API 形状**：`StubInstrument` 暴露 `write_log: list[str]` / `query_log: list[str]` / `open_calls: list[str]`（t3 断言用）
3. ✅ **B2 serial stub**：`DummySerial(port, baud)` 构造**不抛异常**，no-op 构造；A8 try/except 不会进入 except 分支
4. ✅ **B3.3 `_visa_available` 字段名**：保留，与 A9 一致
5. ⏳ **C1 instrument_registry.json 路径**：未确认 — t2 自建 `Controller/sim/instrument_registry.json`（不依赖 t1）

## v5 锁定（2026-08-25 16:35 全仓库 grep 后 `enable_all` 决策）

- A1 顶部 import 块 ✅ **改用 `enable_all(force=True)` 取代分三段调**（行数 -2，语义更强）
- t2 真实 import 范围 100% 收窄到 2 个文件 3 个 import 点（v20 line 88 + ThreadRunExperiment16 line 10/12/16）
- A4 sim-mode "Running 卡死" 问题 ✅ QTimer.singleShot(100) 方案
- B1/B2 stub 函数签名 ✅ enable_visa_stub / enable_serial_stub（v4 锁定，v5 沿用但走 enable_all 包装）
- 已给 daq-faker 提 2 个建议（status() 加 `serial_source` + 确认 `stubs_pyserial.py` 落盘）

---

## 状态

- [x] A1-A8 + A9 + A10 + B1 + B2 + B3.1-B3.4 diff 草稿完成（v5 锁定）
- [x] daq-faker API 承诺到位
- [ ] 等 t1 完工（含 `stubs_pyserial.py` 落盘 + status() 扩展 + 全测通过）
- [ ] 队长把 t2 attempt 0 分配给我
- [ ] 领取 t2 后按 A4 → B3.1 → A1-A3 → A5-A8 → A9-A10 → B1-B2 → B3.2-B3.4 → C1-C2 顺序动手

---

（本文档保存于 `D:\学\BauduSyncdisk\编程\code\python\实验室控制代码\Controller\integration_design_t2_diff_preview.md`，t2 领取后可直接 copy-paste 实施。）
