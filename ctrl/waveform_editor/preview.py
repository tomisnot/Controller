"""波形编辑器演示宿主：独立入口。

    D:\python310\python.exe Controller\ctrl\waveform_editor\preview.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ctrl.waveform_editor.demo import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
