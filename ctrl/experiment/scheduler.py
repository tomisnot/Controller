# -*- coding: utf-8 -*-
"""
experiment/scheduler.py — ExperimentScheduler

SuperLoop 调度器：管理外层参数扫描状态机（嵌套进位逻辑），
在每步调用 configInstru + configDelayGenerator + executor.execute_once()。

[BEHAVIORAL EQUALITY] 所有逻辑从 ThreadRunExperiment16_Le_withelectrode.py
run() 原样搬移（L592–709），标注 [MOVED from Lxxx]。
"""

from __future__ import annotations

import time
from typing import Callable, Optional, List, Dict, Any


# 从线程原样引入 oneSLIteration（L27）
# oneSLIteration 是模块级函数，直接 import（不修改内容）
# [MOVED signature from L27]
def oneSLIteration(x, list_params_SL, compteurSL,
                   timeInstructionDO, timeInstructionAO,
                   paramInstru, paramDG, nbSteps):
    """
    处理SuperLoop迭代中的参数更新。

    [MOVED from L27–534] — 完整函数体保持不变，不在此重复。
    """
    # 直接引用线程模块中的实现
    import sys, os
    _th = sys.modules.get('ctrl.experiment.ThreadRunExperiment16_Le_withelectrode')
    if _th is not None:
        return _th.oneSLIteration(
            x, list_params_SL, compteurSL,
            timeInstructionDO, timeInstructionAO,
            paramInstru, paramDG, nbSteps)
    # 兜底：若线程未加载，从本文件目录重新导入（延迟加载）
    from ctrl.experiment.ThreadRunExperiment16_Le_withelectrode import oneSLIteration as _f
    return _f(x, list_params_SL, compteurSL,
               timeInstructionDO, timeInstructionAO,
               paramInstru, paramDG, nbSteps)


class ExperimentScheduler:
    """
    SuperLoop 调度器。

    职责：
    - 管理外层参数扫描状态（嵌套进位 for 循环）
    - 调用 oneSLIteration（参数更新）
    - 调用 rewrite_tasks（NI 数组重写，写入 parent）
    - 调用 configInstru / configDelayGenerator（注入的可调用对象）
    - 调用 executor.execute_once()（执行测量）

    注意：rewrite_tasks 依赖 parent 引用（L704–709），作为可选注入方法。
    Signals are injected as callables to preserve timing without changing semantics.

    [MOVED from L592–709]
    """

    def __init__(
        self,
        parent,                      # ExpControl（提供 performMeasurement、SLPanel 等）
        list_params_SL,              # list[list]: SuperLoop 参数定义
        SLPanel_compteurSL,        # list[int]: 当前步计数器（共享引用）
        timeInstructionDO,           # numpy 数组
        timeInstructionAO,
        paramInstru,                 # list[list]: 仪器参数
        paramDG,                    # list[list]: 延迟发生器参数
        nbSteps,                    # int: 总步数
        # 可调用对象（inject，不依赖线程）
        config_instru_fn: Optional[Callable[[], None]] = None,
        config_dg_fn: Optional[Callable[[], None]] = None,
        # rewrite_tasks: parent 上的方法（依赖 parent）
        # Signals（注入的回调，保留时机与线程一致）
        emit_update_SL=None,        # callable(int): updateCompteurSLSignal.emit
        emit_reset_SL=None,        # callable(int): resetCompteurSLSignal.emit
        emit_update_GUI=None,      # callable(int): updateGUISignal.emit
        emit_complete_SL=None,    # callable(): completeCompteurSLSignal.emit
        emit_update_instru=None,  # callable(str, float): updateInstruTab_signal.emit
        executor=None,             # TimingExecutor 实例
    ):
        self.parent = parent
        self.list_params_SL = list_params_SL
        self.compteurSL = SLPanel_compteurSL  # 共享引用
        self.timeInstructionDO = timeInstructionDO
        self.timeInstructionAO = timeInstructionAO
        self.paramInstru = paramInstru
        self.paramDG = paramDG
        self.nbSteps = nbSteps

        # 注入的可调用对象
        self._config_instru = config_instru_fn or (lambda: None)
        self._config_dg = config_dg_fn or (lambda: None)
        self._executor = executor

        # rewrite_tasks 方法（依赖 parent）
        self._rewrite_tasks_fn = getattr(parent, 'rewrite_tasks', None)

        # Signals（保留时机，不改变语义）
        self._emit_update_SL = emit_update_SL or (lambda _: None)
        self._emit_reset_SL = emit_reset_SL or (lambda _: None)
        self._emit_update_GUI = emit_update_GUI or (lambda _: None)
        self._emit_complete_SL = emit_complete_SL or (lambda: None)
        self._emit_update_instru = emit_update_instru or (lambda _, __: None)

        # 内部状态
        self.endLoop = False
        self.between_loop_flag = False

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    def run(self) -> None:
        """
        运行完整的 SuperLoop 调度。

        [MOVED from L592–709]
        """
        if self.parent.SLPanelCreatedFlag == 1:
            self._run_superloop()
        else:
            self._run_no_superloop()

    def next_step(self) -> bool:
        """
        执行一步 SuperLoop（用于 D2 接线后的细粒度控制）。

        Returns:
            True  表示测量已执行（调用了 executor.execute_once()）
            False 表示 SuperLoop 结束
        """
        if not self.parent.performMeasurement:
            return False
        self._do_step()
        return self.parent.performMeasurement

    def current_state(self) -> Dict[str, Any]:
        """返回当前调度状态快照。"""
        return {
            "compteurSL": list(self.compteurSL),
            "endLoop": self.endLoop,
            "between_loop_flag": self.between_loop_flag,
        }

    def iterations_left(self) -> int:
        """估算剩余步数。"""
        total = 1
        for x, sl in enumerate(self.list_params_SL):
            steps = sl[3]  # number_steps
            current = self.compteurSL[x]
            remaining_in_level = max(0, steps - current - 1)
            # 叠加外层未完成级别
            if all(self.compteurSL[i] == self.list_params_SL[i][3] - 1
                   for i in range(x)):
                total *= remaining_in_level
            else:
                total *= steps
        return total

    # -------------------------------------------------------------------------
    # Internal：SuperLoop 路径
    # -------------------------------------------------------------------------

    def _run_superloop(self) -> None:
        """
        SuperLoop 调度主循环。

        [MOVED from L592–681]
        """
        # [MOVED from L596] between_loop_flag 初始化
        self._sync_between_loop(False)   # t63: 同步到 parent（executor 读 parent）
        # [MOVED from L598] list_params_SL 引用
        length = len(self.list_params_SL)
        indexLoopMax = length - 1
        self.endLoop = False
        # [MOVED from L601] 初始化最内层计数器
        self.compteurSL[indexLoopMax] = -1

        while True:
            # [MOVED from L604–605] performMeasurement 检查
            if not self.parent.performMeasurement:
                break

            # [MOVED from L607–636] 嵌套进位 for 循环
            for x in range(indexLoopMax, -1, -1):
                if not self.parent.performMeasurement:
                    break

                # [MOVED from L611] 计数器递增
                self.compteurSL[x] += 1
                self._emit_update_SL(x)

                # [MOVED from L614–615] 获取当前步
                current_step = self.compteurSL[x]
                number_steps = self.list_params_SL[x][3]

                # [MOVED from L617–636] 计数器越界处理
                if current_step >= number_steps:
                    if x == 0:
                        # [MOVED from L618–619] 最内层越界 → 结束
                        self.endLoop = True
                        break
                    else:
                        # [MOVED from L622] 复位当前层
                        self.compteurSL[x] = 0
                        self._emit_reset_SL(x)
                        # [MOVED from L624–634] 触发参数更新 + GUI + rewrite
                        self._call_oneSLIteration(x)
                        self._emit_update_instru(
                            self.list_params_SL[x][0],
                            self.list_params_SL[x][4][self.compteurSL[x]]
                        )
                        self._emit_update_GUI(x)
                        self._call_rewrite_tasks(x)
                else:
                    break  # [MOVED from L636]

            # [MOVED from L638–640] SuperLoop 结束
            if self.endLoop:
                print("SuperLoop正常结束")
                break

            # [MOVED from L642–643] performMeasurement 再次检查
            if not self.parent.performMeasurement:
                break

            # [MOVED from L645–656] 参数更新（计数器未越界的普通步进）
            self._call_oneSLIteration(x)
            self._emit_update_GUI(x)
            self._emit_update_instru(
                self.list_params_SL[x][0],
                self.list_params_SL[x][4][self.compteurSL[x]]
            )
            self._call_rewrite_tasks(x)

            # [MOVED from L659–665] 配置仪器
            try:
                self._config_instru()
            except Exception as e:
                print(f"仪器配置失败: {str(e)}")
                import traceback
                traceback.print_exc()

            # [MOVED from L668–673] 配置延迟发生器
            try:
                self._config_dg()
            except Exception as e:
                print("延迟发生器配置失败")
                print(f"Configure DelayGenerator failed: {e}")

            # [MOVED from L676] 执行测量
            if self._executor is not None:
                self._executor.execute_once()

            # [MOVED from L677–678] 记录循环间隔
            # t63: 先写 start 再置 flag（与原线程 L609–610 顺序一致），
            # 并镜像到 parent——executor 从 parent 读该标志（原线程读写
            # 同一对象；D2 拆分后由此桥接，恢复循环间隔计时行为）。
            self.between_loop_start = time.time()
            self.parent.between_loop_start = self.between_loop_start
            self._sync_between_loop(True)

        # [MOVED from L680–681] SuperLoop 结束后发送完成信号
        if self.parent.performMeasurement:
            self._emit_complete_SL()

    def _run_no_superloop(self) -> None:
        """
        无 SuperLoop 时直接运行。

        [MOVED from L683–695]
        """
        self._sync_between_loop(False)   # t63: 同步到 parent
        try:
            self._config_instru()
        except Exception as e:
            print(f"[SIM] configInstru (no-SL path) failed: {e}")
        try:
            self._config_dg()
        except Exception as e:
            print(f"[SIM] configDelayGenerator (no-SL path) failed: {e}")
        if self._executor is not None:
            self._executor.execute_once()

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    def _sync_between_loop(self, flag: bool) -> None:
        """t63: between_loop_flag 双写——scheduler 实例（本对象状态）+
        parent（ExpControl，executor 读取处）。

        原线程实现里 run() 写、runOneMeasurement() 读的是**同一对象**；
        D2 拆分后写方在 scheduler、读方在 executor(parent)，若不桥接，
        循环间隔计时永远不触发。此处保持两份状态同步。
        """
        self.between_loop_flag = flag
        self.parent.between_loop_flag = flag

    def _do_step(self) -> None:
        """
        执行一步：参数更新 + rewrite + config + executor。
        [Equivalent to L645–678]
        """
        if not self.parent.performMeasurement:
            return
        self._call_oneSLIteration(0)  # x 未知，从调用方传入
        self._call_rewrite_tasks(0)
        self._config_instru()
        self._config_dg()
        if self._executor is not None:
            self._executor.execute_once()

    def _call_oneSLIteration(self, x: int) -> None:
        """
        调用 oneSLIteration 更新参数。

        [MOVED from L624–628]
        """
        oneSLIteration(
            x, self.list_params_SL, self.compteurSL,
            self.timeInstructionDO, self.timeInstructionAO,
            self.paramInstru, self.paramDG, self.nbSteps
        )

    def _call_rewrite_tasks(self, x: int) -> None:
        """
        调用 rewrite_tasks 重写 NI 数组。

        [MOVED from L634/L656]
        """
        if self._rewrite_tasks_fn is not None:
            self._rewrite_tasks_fn(x)
