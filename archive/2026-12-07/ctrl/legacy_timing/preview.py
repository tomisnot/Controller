"""旧版时序两页（原样搬运）演示宿主：独立入口。

    D:\python310\python.exe Controller\ctrl\legacy_timing\preview.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ctrl.legacy_timing.demo import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
