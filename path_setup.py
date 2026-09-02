"""path_setup — 把项目各分类子目录注册进 sys.path（搬文件后裸名 import 仍可用）"""
import os, sys

_ROOT = os.path.dirname(os.path.abspath(__file__))

# P3（t13）：源码包已迁 ctrl/ → 注册目录改 ctrl/ 下路径。
# 裸名 import（DAOControl_1 / WindowDelayGenerator_v2_Cheng / generalFunc /
# sim_bootstrap / path_setup 等）由 ControlExp_v20.py 顶部 R8 引导先 import
# 本模块后继续解析。
# 例外：waveforms/params/lib 在项目根（未迁 ctrl），vendor/ 亦在根。
_CATEGORY_DIRS = [
    # ---- ctrl/ 下源码分类目录 ----
    "ctrl/main", "ctrl/experiment", "ctrl/experiment/archive",
    "ctrl/gui/windows", "ctrl/gui/dao", "ctrl/gui/common",
    # P2-2（t12）：devices/awg|vsg|pulse|analog 老直连窗口/驱动已整目录归档到
    # 各族 legacy/（裸名链随迁；legacy 目录不入 sys.path = 归档即离线，恢复时
    # 以 dotted 包路径或重新注册接入）；此处只保留活动分类目录。
    "ctrl/tools", "ctrl/legacy", "ctrl/sim",
    # ---- 项目根分类目录（未迁 ctrl）----
    "waveforms", "params", "lib",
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
