"""Run every check and print a grouped summary.

    D:\\python310\\python.exe check/run.py
    D:\\python310\\python.exe check/run.py device_config    # only one group
"""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

GROUPS = {
    "device_panel": ("check.test_device_panel", "check.test_device_panel_embedding",
                     "check.test_device_panel_widgets"),
    "waveform_editor": ("check.test_waveform_model", "check.test_waveform_engine",
                        "check.test_waveform_tasks", "check.test_waveform_editor",
                        "check.test_waveform_workbench"),
    "device_manager": ("check.test_device_manager_kernel", "check.test_device_manager_service",
                       "check.test_device_manager_process",
                       "check.test_device_registry"),
    "device_config": ("check.test_device_config",),
    "registration_sidebar": ("check.test_registration_sidebar",),
    "device_blocks": ("check.test_device_blocks",),
    "app": ("check.test_app", "check.test_app_launch", "check.test_demo_registry"),
    "timing_ui": ("check.test_timing_ui",),
    "run_snapshot": ("check.test_run_snapshot",),
    "isolation": ("check.test_isolation",),
}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    wanted = {name: modules for name, modules in GROUPS.items()
              if not argv or name in argv}
    if not wanted:
        print("可用分组：" + "、".join(GROUPS))
        return 2
    total = failed = errors = skipped = 0
    started = time.time()
    print(f"{'分组':<22}{'用例':>5}{'失败':>6}{'错误':>6}{'跳过':>6}{'耗时':>8}")
    for name, modules in wanted.items():
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        count = result.testsRun
        total += count
        failed += len(result.failures)
        errors += len(result.errors)
        skipped += len(result.skipped)
        print(f"{name:<22}{count:>5}{len(result.failures):>6}{len(result.errors):>6}"
              f"{len(result.skipped):>6}{time.time() - started:>7.1f}s")
    print(f"\n合计 {total} 项 · 失败 {failed} · 错误 {errors} · 跳过 {skipped} · {time.time() - started:.1f}s")
    return 1 if failed or errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
