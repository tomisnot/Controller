# -*- coding: utf-8 -*-
"""
experiment/feedback.py — photoDiode 反馈闭环

在 executor 每次迭代结束后检查 bool_feedback 标志，
若为 True 则通过 PyQt signals 触发 GUI → AWG 幅度更新。

[HW-ONLY] photoDiode/PixelPerfect 数据源在 sim 模式不存在，
sim 模式提供 stub（coeff=1.0，bool=False，不触发）。

D3 设计文档：docs/engine_feedback_d1.md
"""

from __future__ import annotations


class FeedbackLoop:
    """
    photoDiode 反馈闭环。

    数据流（HW 模式）：
    PixelPerfect → messageFromPixelPerfectReceived(ExpControl)
        → coeff_feedback_amplitude_addressing_PhotoDiode
        → bool_feedback_amplitude_addressing_PhotoDiode = True
        → check_and_apply() 读取 coeff、emit 信号、复位 bool

    sim 模式：coeff=1.0, bool=False → check_and_apply() 是 no-op。
    """

    def __init__(
        self,
        parent,                     # ExpControl（读写 coeff/bool flags）
        emit_amp=None,           # callable(): updateAmplitudeAddressingAWG_signal.emit
        emit_single=None,         # callable(): updateAmplitudesingleAddressingAWG_signal.emit
        sim_mode=True,           # sim 模式 stub（无 photoDiode 数据源）
    ):
        self.parent = parent
        self._emit_amp = emit_amp or (lambda: None)
        self._emit_single = emit_single or (lambda: None)
        self.sim_mode = sim_mode

    def check_and_apply(self) -> None:
        """
        在每次迭代结束后调用（TimingExecutor.execute_once() 中，
        StopTask 之后、校准请求检查之前）。

        [HW-ONLY] sim 模式：coeff=1.0，bool=False，不触发。
        """
        if self.sim_mode:
            # [SIM-VERIFIED] sim 模式：stub，不触发反馈
            return

        # --- Addressing 反馈路 ---
        # [HW-ONLY] bool_feedback_amplitude_addressing_PhotoDiode 由
        # ExpControl.messageFromPixelPerfectReceived 设置
        if getattr(self.parent, 'bool_feedback_amplitude_addressing_PhotoDiode', False):
            coeff = getattr(self.parent, 'coeff_feedback_amplitude_addressing_PhotoDiode', 1.0)
            print(f"[Feedback] Addressing coeff={coeff}")
            self._emit_amp()
            self.parent.bool_feedback_amplitude_addressing_PhotoDiode = False

        # --- SingleAddressing 反馈路 ---
        if getattr(self.parent, 'bool_feedback_amplitude_singleaddressing_PhotoDiode', False):
            coeff = getattr(self.parent, 'coeff_feedback_amplitude_singleaddressing_PhotoDiode', 1.0)
            print(f"[Feedback] SingleAddressing coeff={coeff}")
            self._emit_single()
            self.parent.bool_feedback_amplitude_singleaddressing_PhotoDiode = False
