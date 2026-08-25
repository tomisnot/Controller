"""
verifier.t6_verify
==================

Phase 2 — t6 顶层 orchestrator：仪器链路端到端验证。

    1) t3 路径：load_params + build_expected + driver（fake PyDAQmx 时间线断言）
    2) t6 路径：enable_wiring_all → instr_driver（双轨） + instr_assert（B1-B8）
    3) t6 多 iteration：run_n_iterations + A10 断言

退出码：
    0 = t3 + t6 + A10 全 PASS
    1 = 至少一条阻断性断言 FAIL
    2 = 环境错误
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from typing import Optional


def _print_summary_t3(t3_report) -> None:
    print()
    print("=" * 70)
    print("  t3 (时间线 + DO/AO buffer)")
    print("=" * 70)
    for a in t3_report.assertions:
        sym = "[OK]" if a.passed else "[NG]"
        meta = "" if a.passed else f"  <- {a.msg}"
        print(f"  {sym:5s} {a.id:4s} {a.name:24s}{meta}")


def _print_summary_t6(t6_report, multi_report=None) -> None:
    print()
    print("=" * 70)
    print("  t6 (仪器链路 / SCPI / 多 iteration)")
    print("=" * 70)
    for r in t6_report.results:
        sym = "[OK]" if r.passed else "[NG]"
        info = "" if r.passed else f"  <- {r.msg}"
        print(f"  {sym:5s} {r.id:4s} {r.name:50s}{info}")
    if multi_report is not None:
        print()
        sym = "[OK]" if multi_report.passed else "[NG]"
        print(f"  {sym:5s} A10  multi_iteration (4 iters)  "
              f"log_grows={multi_report.log_grows} "
              f"state_accumulates={multi_report.state_accumulates} "
              f"ts_monotonic={multi_report.ts_monotonic}")


def run_verification(params_dir: str,
                     time_resolution_us: int = 1,
                     n_iterations: int = 4,
                     tag: str = "t6",
                     out_dir: Optional[str] = None,
                     skip_t3: bool = False) -> int:
    """跑 t3 + t6 完整端到端；返回退出码。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    if out_dir is None:
        out_dir = os.path.join(os.path.dirname(__file__), "sim_output")
    os.makedirs(out_dir, exist_ok=True)

    # ---------- t3 路径 ----------
    t3_report = None
    t3_status = "skipped"
    if not skip_t3:
        print(">>> [1/3] t3 路径：load_params + build_expected + fake 驱动")
        try:
            from .load_params import load
            from .build_expected import build
            from .driver import run as t3_run
            from .assert_timeline import check_all as t3_check
            from .plot import plot_step_diagram, dump_csv
            params = load(params_dir, time_resolution_us=time_resolution_us)
            expected = build(params)
            capture = t3_run(params, expected)
            t3_report = t3_check(params, expected, capture)
            t3_status = "pass" if t3_report.passed else "fail"
            _print_summary_t3(t3_report)
            # 出图（matplotlib 缺则 skip）
            try:
                plot_step_diagram(params, expected, capture, out_dir, tag)
            except Exception as e:
                print(f"[WARN] t3 plot 失败: {e}", file=sys.stderr)
            try:
                dump_csv(params, expected, capture, out_dir, tag)
            except Exception as e:
                print(f"[WARN] t3 dump_csv 失败: {e}", file=sys.stderr)
        except Exception as e:
            print(f"[FATAL] t3 失败: {e}", file=sys.stderr)
            traceback.print_exc()
            return 2

    # ---------- t6 路径 ----------
    print(">>> [2/3] t6 路径：enable_wiring_all + instr_driver + instr_assert")
    try:
        from .instr_driver import run as t6_run_driver
        from .instr_assert import check_all as t6_check
        from .multi_iter import run_n_iterations
    except Exception as e:
        print(f"[FATAL] t6 import 失败: {e}", file=sys.stderr)
        traceback.print_exc()
        return 2

    cap = t6_run_driver()
    t6_report = t6_check(cap)
    print(f"  路径 A log: {len(cap.a_log)}, 路径 B log: {len(cap.b_log)}, "
          f"equivalence: {cap.equivalence_ok}")

    # ---------- 多 iteration ----------
    print(f">>> [3/3] 多 iteration（A10 启用，n={n_iterations}）")
    multi_report = run_n_iterations(n=n_iterations)
    print(f"  log_grows={multi_report.log_grows}, "
          f"state_accumulates={multi_report.state_accumulates}, "
          f"ts_monotonic={multi_report.ts_monotonic}")

    _print_summary_t6(t6_report, multi_report)

    # ---------- 写合并报告 ----------
    combined = {
        "t3": {
            "status": t3_status,
            "passed": (t3_report.passed if t3_report else True),
            "n_assertions": len(t3_report.assertions) if t3_report else 0,
            "n_failed": len(t3_report.failed()) if t3_report else 0,
        },
        "t6": {
            "status": "pass" if (t6_report.passed and multi_report.passed) else "fail",
            "passed": t6_report.passed and multi_report.passed,
            "B_report": t6_report.to_dict(),
            "A10": {
                "n_iterations": multi_report.n_iterations,
                "log_grows": multi_report.log_grows,
                "state_accumulates": multi_report.state_accumulates,
                "ts_monotonic": multi_report.ts_monotonic,
                "passed": multi_report.passed,
            },
        },
        "summary": {
            "tag": tag,
            "overall_passed": (
                (t3_report.passed if t3_report else True)
                and t6_report.passed
                and multi_report.passed
            ),
        },
    }
    report_path = os.path.join(out_dir, f"report_{tag}.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(combined, f, ensure_ascii=False, indent=2, default=str)
    print(f"\n>>> 合并报告写入 {report_path}")

    overall = combined["summary"]["overall_passed"]
    print(f"\n=== OVERALL: {'[PASS]' if overall else '[FAIL]'} ===")
    return 0 if overall else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="t6 验证扩展：多 iteration + 仪器命令/波形断言",
    )
    parser.add_argument("params_dir",
                        help="参数目录（如 1expParams_test/）")
    parser.add_argument("--time-resolution", type=int, default=1)
    parser.add_argument("--n-iterations", type=int, default=4,
                        help="A10 多 iteration 数（默认 4）")
    parser.add_argument("--tag", default="t6")
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--skip-t3", action="store_true",
                        help="只跑 t6 仪器部分（不打时间线）")
    args = parser.parse_args()
    return run_verification(
        params_dir=args.params_dir,
        time_resolution_us=args.time_resolution,
        n_iterations=args.n_iterations,
        tag=args.tag,
        out_dir=args.out_dir,
        skip_t3=args.skip_t3,
    )


if __name__ == "__main__":
    raise SystemExit(main())
