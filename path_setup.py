"""path_setup — 把项目各分类子目录注册进 sys.path（搬文件后裸名 import 仍可用）"""
import os, sys

_ROOT = os.path.dirname(os.path.abspath(__file__))

_CATEGORY_DIRS = [
    "main", "experiment", "experiment/archive",
    "gui/windows", "gui/dao", "gui/common",
    # P2-2（t12）：devices/awg|vsg|pulse|analog 老直连窗口/驱动已整目录归档到
    # 各族 legacy/（裸名链随迁；legacy 目录不入 sys.path = 归档即离线，恢复时
    # 以 dotted 包路径或重新注册接入）；此处只保留活动分类目录。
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