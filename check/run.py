"""Run every check and print a grouped summary.

    D:\\python310\\python.exe check/run.py
    D:\\python310\\python.exe check/run.py device_config    # only one group
"""
from __future__ import annotations

import json
import os
import subprocess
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
    "app": ("check.test_app", "check.test_app_launch"),
    "timing_ui": ("check.test_timing_ui",),
    "run_snapshot": ("check.test_run_snapshot",),
    "isolation": ("check.test_isolation",),
}


def _run_group(modules):
    started = time.time()
    suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return {"count": result.testsRun, "failed": len(result.failures),
            "errors": len(result.errors), "skipped": len(result.skipped),
            "seconds": time.time() - started}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--group" in argv:
        index = argv.index("--group")
        name = argv[index + 1]
        target = Path(argv[argv.index("--result") + 1])
        data = _run_group(GROUPS[name])
        target.write_text(json.dumps(data), encoding="utf-8")
        return 1 if data["failed"] or data["errors"] else 0
    wanted = {name: modules for name, modules in GROUPS.items()
              if not argv or name in argv}
    if not wanted:
        print("可用分组：" + "、".join(GROUPS))
        return 2
    total = failed = errors = skipped = 0
    started = time.time()
    print(f"{'分组':<22}{'用例':>5}{'失败':>6}{'错误':>6}{'跳过':>6}{'耗时':>8}")
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        for name, modules in wanted.items():
            target = Path(directory) / f"{name}.json"
            code = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                   "--group", name, "--result", str(target)],
                                  env=os.environ).returncode
            if not target.exists():
                total += 1
                errors += 1
                print(f"{name:<22}{'—':>5}{0:>6}{1:>6}{0:>6}{code:>7}")
                continue
            data = json.loads(target.read_text(encoding="utf-8"))
            total += data["count"]
            failed += data["failed"]
            errors += data["errors"]
            skipped += data["skipped"]
            print(f"{name:<22}{data['count']:>5}{data['failed']:>6}{data['errors']:>6}"
                  f"{data['skipped']:>6}{data['seconds']:>7.1f}s")
    print(f"\n合计 {total} 项 · 失败 {failed} · 错误 {errors} · 跳过 {skipped} · {time.time() - started:.1f}s")
    return 1 if failed or errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
