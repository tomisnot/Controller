"""
verifier.run_verification
=========================

顶层 orchestrator：golden runner 雏形。

    load_params → build_expected → driver.run → assert_timeline.check_all → plot

入口：
    python -m verifier.run_verification <params_dir> [--time-resolution 1] [--tag xxx]

退出码：
    0 = PASS
    1 = FAIL（assertion 失败）
    2 = 环境错误（参数加载失败、fake 注入失败等）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from typing import Optional

from .load_params import load
from .build_expected import build
from .driver import run
from .assert_timeline import check_all
from .plot import plot_step_diagram, dump_csv


def _print_summary(report, capture):
    # 强制 stdout 用 utf-8（Windows 默认 gbk 会炸 emoji）
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    print("\n" + "=" * 70)
    print(f"  RESULT: {'[PASS]' if report.passed else '[FAIL]'}")
    print("=" * 70)
    for a in report.assertions:
        sym = "[OK]" if a.passed else "[NG]"
        meta = "" if a.passed else f"  <- {a.msg}"
        print(f"  {sym:5s} {a.id:4s} {a.name:24s}{meta}")
    print()
    if not report.passed:
        for a in report.failed():
            print(f"  FAILED: {a.id} {a.name} -- {a.msg}")
            if a.detail:
                d_str = json.dumps(a.detail, ensure_ascii=False, default=str)
                if len(d_str) > 600:
                    d_str = d_str[:600] + "...(truncated)"
                print(f"    detail: {d_str}")


def run_verification(params_dir: str, time_resolution_us: int = 1,
                     tag: str = "t3", plot: bool = True,
                     out_dir: Optional[str] = None) -> int:
    """跑完整端到端验证流程；返回退出码。"""
    if out_dir is None:
        out_dir = os.path.join(os.path.dirname(__file__), "sim_output")
    os.makedirs(out_dir, exist_ok=True)

    print(">>> [1/5] load_params")
    try:
        params = load(params_dir, time_resolution_us=time_resolution_us)
    except Exception as e:
        print(f"[FATAL] load_params 失败: {e}", file=sys.stderr)
        traceback.print_exc()
        return 2

    print(f"  nb_steps={params.nb_steps}, nb_iter={params.nb_iterations}, "
          f"DO={params.time_instruction_do.shape}, "
          f"AO={params.time_instruction_ao.shape}")

    print(">>> [2/5] build_expected")
    expected = build(params)
    print(f"  samp_per_seq_do={expected.samp_per_seq_do}, "
          f"samp_per_seq_ao={expected.samp_per_seq_ao}, "
          f"duration_us={expected.duration_sequence_us}")

    print(">>> [3/5] driver.run (Fake PyDAQmx 端到端)")
    try:
        capture = run(params, expected)
    except Exception as e:
        print(f"[FATAL] driver.run 失败: {e}", file=sys.stderr)
        traceback.print_exc()
        return 2
    print(f"  data_do1.shape={capture.data_do1.shape}, "
          f"data_do2.shape={capture.data_do2.shape}, "
          f"data_ao.shape={capture.data_ao.shape}")
    print(f"  tids: DO1={capture.tid_do1} DO2={capture.tid_do2} AO={capture.tid_ao}")

    print(">>> [4/5] assert_timeline.check_all")
    report = check_all(params, expected, capture)
    _print_summary(report, capture)

    # 写 JSON 报告
    report_path = os.path.join(out_dir, f"report_{tag}.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, ensure_ascii=False, indent=2, default=str)
    print(f"  报告写入 {report_path}")

    print(">>> [5/5] plot + dump_csv")
    if plot:
        try:
            plot_step_diagram(params, expected, capture, out_dir, tag)
        except Exception as e:
            print(f"[WARN] plot 失败: {e}", file=sys.stderr)
        try:
            dump_csv(params, expected, capture, out_dir, tag)
        except Exception as e:
            print(f"[WARN] dump_csv 失败: {e}", file=sys.stderr)

    return 0 if report.passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="t3 验证装置：端到端跑通中心线程 + 时间线断言 + 可视化",
    )
    parser.add_argument("params_dir",
                        help="参数目录（如 1expParams_test/）")
    parser.add_argument("--time-resolution", type=int, default=1,
                        help="time_resolution (µs)，默认 1（GUI 默认值）")
    parser.add_argument("--tag", default="t3",
                        help="输出文件 tag，默认 't3'")
    parser.add_argument("--no-plot", action="store_true",
                        help="跳过 matplotlib 画图（dump CSV 仍会执行）")
    parser.add_argument("--out-dir", default=None,
                        help="输出目录，默认 verifier/sim_output/")
    args = parser.parse_args()
    return run_verification(
        params_dir=args.params_dir,
        time_resolution_us=args.time_resolution,
        tag=args.tag,
        plot=(not args.no_plot),
        out_dir=args.out_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
