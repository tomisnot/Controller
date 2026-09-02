"""path_setup — 把项目各分类子目录注册进 sys.path（搬文件后裸名 import 仍可用）"""
import os, sys

_ROOT = os.path.dirname(os.path.abspath(__file__))

_CATEGORY_DIRS = [
    "main", "experiment", "experiment/archive",
    "gui/windows", "gui/dao", "gui/common",
    "devices/awg", "devices/vsg", "devices/pulse", "devices/analog", "devices/legacy",
    "waveforms", "params", "lib", "tools", "legacy", "sim",
    # vendored 第三方搜索根：PyDAQmx / serial / pulsestreamer / barbutils / TheImagingSourceCamera
    "vendor",
]


def setup() -> list:
    added = []
    for rel in _CATEGORY_DIRS:
        p = os.path.join(_ROOT, rel)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.append(p)      # append 保持已有优先级
            added.append(p)
    return added


setup()