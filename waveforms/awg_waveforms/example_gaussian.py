# -*- coding: utf-8 -*-
"""
waveforms/awg_waveforms/example_gaussian.py — AWG 波形 py 示例（t107）

旧约定（devices/awg/newAWG_control_*.py 波形模块契约）：
    parameter_list    参数名列表（卡片按此建 QLineEdit）
    parameter_initial 初值列表（与 parameter_list 等长）
    power_sweep(t,args) / freq_sweep(t,args) / compute(t,args)  → 标量
     args = {参数名: 用户输入值}（字符串，函数内自行转换）
"""
import math

parameter_list = ["t_max", "amplitude", "sigma", "t_center"]
parameter_initial = [2e-6, 0.5, 0.25e-6, 1.0e-6]


def power_sweep(t, args):
    """高斯包络功率（示例）。"""
    sigma = float(args["sigma"])
    t_center = float(args["t_center"])
    amp = float(args["amplitude"])
    return amp * amp * math.exp(-(t - t_center) ** 2 / 2 / sigma ** 2)


def freq_sweep(t, args):
    """常数频率（示例）。"""
    return 1e9
