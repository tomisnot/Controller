"""
verifier.plot
=============

matplotlib 阶梯图（24 DO + 8 AO）+ CSV dump。

输出：
    <sim_output>/timeline_<tag>.png
    <sim_output>/timeline_<tag>.csv
"""
from __future__ import annotations

import csv
import os
from typing import Optional

import numpy as np

try:
    import matplotlib
    matplotlib.use("Agg")   # 非 GUI 后端
    import matplotlib.pyplot as plt
    _HAS_MPL = True
except ImportError:                                  # pragma: no cover
    _HAS_MPL = False

from .load_params import Params
from .build_expected import ExpectedTimeline
from .driver import CaptureTimeline


# DO 通道名（与 params/1expParams_test/labelActionDOChart.txt 顺序一致）
_DO_LABELS = [
    "MOT", "Zee", "Rep_M.", "Rep_Z", "Raman Freq", "Trig_Cmpt",
    "CC_Mol_all", "CC_Rep_all", "CC_Z", "Abort Assembler", "pushout_AOM",
    "Trig_exp", "CC_pushout", "Champs_Bcomp_invertesd", "Champs_Bcomp",
    "MOT_Coils", "Pompage", "CC_OptPump", "CC_5",
    "AOM RB3_AXIAL", "AOM RB4", "AOM RB2", "AOM RB1", "CC_Raman",
]
_AO_LABELS = [
    "MOT_F", "MOT_P", "Vz", "Trap_P", "Vx",
    "Bx_STRONG", "Bz_helm", "Repump_amp",
]


def _step_xy(values: np.ndarray,
             dt_us: float) -> tuple:
    """把 1D sample-level array 转成 (x, y) 用于 plt.step 画阶梯。

    返回：
        x  = 累计时间点（µs），长度 = len(values) + 1
        y  = 在每个时间点开始时的值（对 step-post 画法）
    """
    n = len(values)
    x = np.arange(n + 1) * dt_us
    y = np.concatenate([values, values[-1:]])
    return x, y


def plot_step_diagram(params: Params, expected: ExpectedTimeline,
                      capture: CaptureTimeline,
                      out_dir: str, tag: str) -> Optional[str]:
    """画 32 通道阶梯图，DO 在上 / AO 在下；返回 PNG 路径（matplotlib 缺失时 None）。"""
    if not _HAS_MPL:
        print("[plot] matplotlib 不可用，跳过 PNG 输出")
        return None

    os.makedirs(out_dir, exist_ok=True)
    tr = params.time_resolution_us
    dt_do = tr                  # 1 sample = tr µs
    dt_ao = 2 * tr              # AO 每 sample = 2tr µs

    # ---------- DO 子图（24 通道 → 16 + 8 分两块） ----------
    fig, axes = plt.subplots(
        nrows=4, ncols=1, figsize=(16, 14),
        gridspec_kw={"height_ratios": [16, 8, 8, 8]},
        sharex=True,
    )
    fig.suptitle(
        f"t3 verifier — DO + AO 阶梯图（{params.nb_steps} steps, "
        f"sampPerSeqDO={expected.samp_per_seq_do}, "
        f"sampPerSeqAO={expected.samp_per_seq_ao}）",
        fontsize=14,
    )

    # 块 1：taskDO1 (16 channels)
    ax = axes[0]
    for ch in range(16):
        x, y = _step_xy(capture.data_do1[ch], dt_do)
        ax.step(x, y + ch * 1.4, where="post",
                label=_DO_LABELS[ch] if ch < len(_DO_LABELS) else f"DO1_{ch}",
                linewidth=1.2)
    ax.set_yticks([])
    ax.set_ylabel("taskDO1 (16 ch)")
    ax.set_ylim(-0.5, 16 * 1.4 + 0.5)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=6, ncol=2)

    # 块 2：taskDO2 (8 channels)
    ax = axes[1]
    for ch in range(8):
        x, y = _step_xy(capture.data_do2[ch], dt_do)
        ax.step(x, y + ch * 1.4, where="post",
                label=_DO_LABELS[ch + 16] if ch + 16 < len(_DO_LABELS) else f"DO2_{ch}",
                linewidth=1.2)
    ax.set_yticks([])
    ax.set_ylabel("taskDO2 (8 ch)")
    ax.set_ylim(-0.5, 8 * 1.4 + 0.5)
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=6, ncol=2)

    # 块 3：taskAO (8 channels) — 数值范围大，独立 subplot
    ax = axes[2]
    for ch in range(8):
        x, y = _step_xy(capture.data_ao[ch], dt_ao)
        # 把每条线垂直偏移 0；y 范围天然区别
        ax.plot(x, y, label=_AO_LABELS[ch] if ch < len(_AO_LABELS) else f"AO_{ch}",
                linewidth=1.4)
    ax.set_ylabel("taskAO (8 ch, Volts)")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=7, ncol=2)

    # 块 4：duration histogram（每个 step 的持续时间）
    ax = axes[3]
    durs = params.time_instruction_do[0].tolist()
    ax.bar(range(len(durs)), durs, color="steelblue", alpha=0.7)
    ax.set_yscale("symlog", linthresh=1)
    ax.set_xlabel("sample (µs)")
    ax.set_ylabel("duration / step (µs, symlog)")
    ax.grid(True, alpha=0.3, axis="y")

    plt.tight_layout()
    png_path = os.path.join(out_dir, f"timeline_{tag}.png")
    fig.savefig(png_path, dpi=120)
    plt.close(fig)
    print(f"[plot] PNG 写入 {png_path}")
    return png_path


def dump_csv(params: Params, expected: ExpectedTimeline,
             capture: CaptureTimeline,
             out_dir: str, tag: str) -> str:
    """把 captured timeline dump 成 CSV：tick, time_us, do1_0..15, do2_0..7, ao_0..7。

    时间轴按 DO sample（1 sample = time_resolution µs）展开；AO 在 DO 的
    偶数索引处对齐（fake Task 各自时钟独立，但 Step 边界由 build_expected
    一致推导；本 dump 仅作可视化，详细断言由 assert_timeline 完成）。
    """
    os.makedirs(out_dir, exist_ok=True)
    tr = params.time_resolution_us
    n_do = max(capture.data_do1.shape[1], capture.data_do2.shape[1])
    n_ao = capture.data_ao.shape[1]

    # 对齐策略：把 DO 和 AO 都按各自 sample rate 展开到 µs 网格，再用 union 长度
    rows = max(n_do, n_ao)
    csv_path = os.path.join(out_dir, f"timeline_{tag}.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        # header
        header = ["tick", "time_us"]
        header += [f"do1_{ch}" for ch in range(16)]
        header += [f"do2_{ch}" for ch in range(8)]
        header += [f"ao_{ch}" for ch in range(8)]
        w.writerow(header)

        for k in range(rows):
            time_us = k * tr   # DO 刻度
            row = [k, time_us]
            # DO1
            for ch in range(16):
                row.append(int(capture.data_do1[ch, k])
                           if k < capture.data_do1.shape[1] else "")
            # DO2
            for ch in range(8):
                row.append(int(capture.data_do2[ch, k])
                           if k < capture.data_do2.shape[1] else "")
            # AO（按其 sample rate 对齐：第 k 个 AO sample ≈ 第 2k 个 DO sample）
            ao_idx = k // 2
            for ch in range(8):
                row.append(f"{capture.data_ao[ch, ao_idx]:.6f}"
                           if ao_idx < n_ao else "")
            w.writerow(row)

    print(f"[plot] CSV 写入 {csv_path}（{rows} 行）")
    return csv_path
