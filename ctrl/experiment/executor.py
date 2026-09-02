# -*- coding: utf-8 -*-
"""
experiment/executor.py — TimingExecutor

NI 3 任务执行器：管理 taskDO1/DO2/StartTask/StopTask/IsTaskDone 生命周期
+ Arduino 'r' 同步 + 内层迭代计数 + 校准请求检查。

[BEHAVIORAL EQUALITY] 所有逻辑从 ThreadRunExperiment16_Le_withelectrode.py
runOneMeasurement() 原样搬移（L2698–2789），标注 [MOVED from Lxxx]。
"""

from __future__ import annotations

import time
import os
import numpy as np
import PyDAQmx

from ctrl.experiment.feedback import FeedbackLoop  # D3: photoDiode feedback

# 校准请求文件路径（与线程一致）
DIR_INFO_EXCHANGE = 'D:/Controller_Share/InfoExchange'


class TimingExecutor:
    """
    NI 3 任务执行器。

    职责：
    - 管理 taskDO1/taskDO2/taskAO 的 Start/Stop/IsTaskDone 生命周期
    - Arduino 'r' 触发同步
    - 内层迭代计数管理（nbIterations 次）
    - 校准请求检查（InfoExchange/TalkToCondeTrol.dat）

    注意：信号（is_ready_signal 等）通过构造函数注入，以保持与线程一致的触发时机。
    Signals are injected as callables: emit_is_ready(bool), emit_iter_done(), emit_calibration(str)

    [MOVED from L2698–2789]
    """

    def __init__(
        self,
        parent,                      # ExpControl 实例（提供 performMeasurement、SLPanel、are_alldevices_ready 等）
        taskDO1,                     # PyDAQmx Task
        taskDO2,                     # PyDAQmx Task
        taskAO,                      # PyDAQmx Task
        controlIterations,            # 迭代控制对象（compteurIterations, nbIterations）
        # Signals（注入的回调，保留时机与线程一致）
        emit_is_ready=None,           # callable(bool): is_ready_signal.emit
        emit_iter_done=None,         # callable(): updateCompteurIterationsSignal.emit
        emit_calibration=None,       # callable(str): calibration_start_signal_running.emit
        emit_amp=None,             # D3: callable(): updateAmplitudeAddressingAWG_signal.emit
        emit_single=None,           # D3: callable(): updateAmplitudesingleAddressingAWG_signal.emit
        # Optional: sim 模式下 arduino 为 None
        synchro_arduino=None,        # 串口对象（可为 None，sim 模式）
    ):
        self.parent = parent
        self.taskDO1 = taskDO1
        self.taskDO2 = taskDO2
        self.taskAO = taskAO
        self.controlIterations = controlIterations
        self.synchro_arduino = synchro_arduino

        # Signal callbacks（保留时机，不改变信号语义）
        self._emit_is_ready = emit_is_ready or (lambda _: None)
        self._emit_iter_done = emit_iter_done or (lambda _: None)
        self._emit_calibration = emit_calibration or (lambda _: None)
        # D3: 反馈信号回调（将在 check_and_apply() 中调用）
        self._emit_amp = emit_amp or (lambda: None)
        self._emit_single = emit_single or (lambda: None)

        # D3 + t63: 反馈闭环 mode-aware —— 与线程同源取法：
        # _sim_mode = getattr(self.parent, '_SIM_MODE', True)
        # （ThreadRunExperiment16._init_bridge 同款）。sim 模式下 FeedbackLoop
        # 为 stub no-op（coeff=1.0, bool=False）；HW 模式真正接线 photoDiode
        # 反馈路（此前硬编码 sim_mode=True 导致 HW 永不触发的缺口已修复）。
        self._sim_mode = bool(getattr(parent, '_SIM_MODE', True))
        self._feedback_loop = FeedbackLoop(
            parent=parent,
            emit_amp=self._emit_amp,
            emit_single=self._emit_single,
            sim_mode=self._sim_mode,
        )

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def execute_once(self) -> bool:
        """
        执行一次测量（nbIterations 次内层迭代）。

        Returns:
            True  表示测量正常完成（SuperLoop 可继续下一步）
            False 表示被 performMeasurement=False 中断
        """
        # [MOVED from L2698] 执行单次测量循环
        print(f"步骤 # {self.parent.SLPanel.compteurSL[0]}")

        # [MOVED from L2702–2704] 重置迭代计数器
        self.controlIterations.compteurIterations = 0
        self._emit_iter_done()  # resetCompteurIterationsSignal

        # [MOVED from L2707] 执行测量循环
        while (self.controlIterations.compteurIterations
               < self.controlIterations.nbIterations):

            # [MOVED from L2709–2711] 启动任务（顺序：DO1→DO2→AO）
            self.taskDO1.StartTask()
            self.taskDO2.StartTask()
            self.taskAO.StartTask()

            # [MOVED from L2713–2717] 测量启动时间
            if getattr(self.parent, 'start_time_flag', False):
                end = time.time()
                start = getattr(self.parent, 'start_time', end)
                print(f"启动时间: {np.round((end - start)*1000, 1)} ms")
                self.parent.start_time_flag = False

            # [MOVED from L2719–2722] 循环间隔时间
            if getattr(self.parent, 'between_loop_flag', False):
                bend = time.time()
                bstart = getattr(self.parent, 'between_loop_start', bend)
                print(f"循环间隔时间: {np.round((bend - bstart)*1000, 1)} ms")
                self.parent.between_loop_flag = False

            # [MOVED from L2725–2726] 等待所有设备就绪
            while not self.parent.are_alldevices_ready():
                self.parent.parent.processEvents()

            # [MOVED from L2728–2729] 打印迭代信息
            print(f"\t迭代 # {self.controlIterations.compteurIterations}"
                  f" / {self.controlIterations.nbIterations}")
            print(f"\t步骤 # {self.parent.SLPanel.compteurSL[0]}")

            # [MOVED from L2732–2739] 发送触发信号给 Detector
            # [MOVED from L2734] sim 模式下 synchro_arduino 可能为 None
            if self.synchro_arduino is not None:
                try:
                    self.synchro_arduino.write(bytearray('r', 'ascii'))
                except Exception as e:
                    print(f"[SIM] synchroArduino.write failed: {e}")
            print("\t\t准备就绪")
            self._emit_is_ready(True)

            # [MOVED from L2742–2757] 等待任务完成（轮询 IsTaskDone）
            time_begin = time.time()
            while self.parent.performMeasurement:
                done1 = PyDAQmx.bool32()
                done2 = PyDAQmx.bool32()
                done3 = PyDAQmx.bool32()

                self.taskDO1.IsTaskDone(PyDAQmx.byref(done1))
                self.taskDO2.IsTaskDone(PyDAQmx.byref(done2))
                self.taskAO.IsTaskDone(PyDAQmx.byref(done3))

                if done1 and done2 and done3:
                    break

            elapsed = time.time() - time_begin
            print(f"\t\t迭代持续时间: {np.round(elapsed*1000, 1)} ms\n")

            # [MOVED from L2760–2762] 停止任务（顺序：DO1→DO2→AO）
            self.taskDO1.StopTask()
            self.taskDO2.StopTask()
            self.taskAO.StopTask()

            if not self.parent.performMeasurement:
                break

            # [MOVED from L2768–2770] 更新迭代计数器（仅在成功完成时）
            if done1 and done2 and done3:
                self.controlIterations.compteurIterations += 1
                self._emit_iter_done()

            # [D3] photoDiode 反馈闭环（StopTask 后、校准检查前）
            # [SIM-VERIFIED] sim 模式：coeff=1.0, bool=False → no-op
            self._feedback_loop.check_and_apply()

        # [MOVED from L2772–2774] 更新 GUI 状态
        self._emit_is_ready(False)
        print(f"步骤 # {self.parent.SLPanel.compteurSL[0]} 完成\n")

        # [MOVED from L2776–2789] 检查校准请求
        calib_file = os.path.join(DIR_INFO_EXCHANGE, 'TalkToCondeTrol.dat')
        try:
            with open(calib_file, 'r') as f:
                for line in f:
                    parts = line.strip().split('\t')
                    if len(parts) > 0 and int(parts[0]) == 1:
                        print("收到校准请求，终止当前线程")
                        step = parts[1] if len(parts) > 1 else ""
                        self._emit_calibration(step)
                        # 重置校准文件（写回 0）
                        try:
                            import generalFunc
                            generalFunc.save(calib_file, [[0]], header=None)
                        except Exception:
                            pass
                        self.parent.performMeasurement = False
        except Exception as e:
            print(f"读取校准请求失败: {e}")

        return self.parent.performMeasurement

    def stop(self) -> None:
        """紧急停止：立即 StopTask 所有任务。"""
        for task in (self.taskDO1, self.taskDO2, self.taskAO):
            try:
                task.StopTask()
            except Exception:
                pass

    def wait_done(self) -> None:
        """阻塞等待所有任务完成。"""
        while self.parent.performMeasurement:
            done1 = PyDAQmx.bool32()
            done2 = PyDAQmx.bool32()
            done3 = PyDAQmx.bool32()
            self.taskDO1.IsTaskDone(PyDAQmx.byref(done1))
            self.taskDO2.IsTaskDone(PyDAQmx.byref(done2))
            self.taskAO.IsTaskDone(PyDAQmx.byref(done3))
            if done1 and done2 and done3:
                break
            time.sleep(0.005)
