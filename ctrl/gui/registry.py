# -*- coding: utf-8 -*-
"""
gui.registry — GUI 窗口清单与工厂（R31 G2 引入）

用途：
- 统一登记项目实际使用的所有窗口类（gui/windows/ + gui/dao/ + gui/common/）
- 提供 `get_window(name)` 工厂，未来可从配置驱动 UI 初始化
- 不做版本切换语义（只剩一个版本）
- 不强行接线 ControlExp_v20（它的 initTab 逻辑保持不动）

窗口分类（P2 后现状）：
- GUI 主窗口：gui/windows/ — QtWidgets.QWidget，BaseWindow 子类
  （停用窗口 AddInstruments8/AddLoops11/Calibrations/Schlag 已下沉
  gui/windows/legacy/，不登记）
- DAO 面板：gui/dao/ — QtWidgets.QWidget（构造签名复杂，暂不 BaseWindow 化）
- AWG/VSG 老直连窗口：devices/awg/legacy/、devices/vsg/legacy/（P2-2 整目录
  归档，不登记；活动 AWG/VSG 走 gui/widgets 新页体系）

约定：
- WINDOWS 字典 key：逻辑名称（字符串）
- value：模块路径字符串 "module.ClassName"
- get_window(name) 返回已 import 的类（未 import 则先 import）
"""

from __future__ import annotations

# -----------------------------------------------------------------------------
# WINDOWS 清单
# -----------------------------------------------------------------------------
# 格式：逻辑名 -> "module.path:ClassName"
# module.path 不含 .py，以 . 分隔（如 gui.dao.DAOControl_1）
#
# 活动（ControlExp_v20 实际实例化 / C6 设备管理页）：
#   DAOControl   → gui.dao.DAOControl_1.ControlDAO
#   WindowDelayGenerator → gui.windows.WindowDelayGenerator_v2_Cheng.DelayGenratorWindow
#   CountIterations → gui.common.CountIterations_Cheng.IterationsControl
#   CountIterationsSL → gui.common.CountIterations_Cheng.IterationsSL
#   DialogExpName → gui.common.DialogExpName_Cheng.TestDialog
#   DeviceWindow/DevicePanel → C6 设备管理窗口（gui.device_window/device_panel）
#
# 已归档（不登记；恢复走 legacy 目录 dotted 包路径，不复活登记条目）：
#   P2-1：AddInstruments8/AddLoops11/Calibrations/Schlag → gui/windows/legacy/
#   P2-2：devices/awg 老 AWG 直连窗口 + devices/vsg 老 VSG 直连窗口
#         → devices/awg/legacy/、devices/vsg/legacy/

WINDOWS = {
    # ---- GUI 主窗口（gui/windows/，BaseWindow 子类；P3: 包路径 ctrl.gui.*）----
    # P2-1（t11）已把停用的 AddInstruments8 / AddLoops11 / Calibrations / Schlag
    # 下沉 gui/windows/legacy/ —— 从登记表移除（无运行时消费方；恢复走 legacy
    # dotted 路径或直接 import，不复活登记条目）。
    "WindowDelayGenerator": "ctrl.gui.windows.WindowDelayGenerator_v2_Cheng.DelayGenratorWindow",

    # ---- DAO 面板（gui/dao/）----
    "DAOControl":       "ctrl.gui.dao.DAOControl_1.ControlDAO",
    "AOPanel":          "ctrl.gui.dao.AOPanel_1.PanelAO",
    "DOPanel":          "ctrl.gui.dao.DOPanel_1.PanelDO",

    # ---- Common（gui/common/）----
    "CountIterations":   "ctrl.gui.common.CountIterations_Cheng.IterationsControl",
    "CountIterationsSL": "ctrl.gui.common.CountIterations_Cheng.IterationsSL",
    "DialogExpName":     "ctrl.gui.common.DialogExpName_Cheng.TestDialog",

    # P2-2（t12）：devices/awg 与 devices/vsg 老直连窗口整目录归档至各族 legacy/，
    # 登记条目一并移除（原 get_window 无任何 AWG/VSG 调用点——inert 条目）。

    # ---- C6：设备管理窗口（纯新增，独立于主实验流程）----
    "DeviceWindow":     "ctrl.gui.device_window.DeviceOverviewWindow",
    "DevicePanel":      "ctrl.gui.device_panel.DevicePanel",
}


# -----------------------------------------------------------------------------
# 缓存（已 import 的类，惰性填充）
# -----------------------------------------------------------------------------
_cache: dict = {}


def get_window(name: str):
    """
    根据 name 返回窗口类（已 import）。

    参数：
        name: WINDOWS 中的逻辑名称（如 "DAOControl", "AddInstruments"）

    返回：
        类对象（继承 QtWidgets.QWidget）

    抛出：
        KeyError:  name 不在 WINDOWS 中
        ImportError:  module 或 class 不存在

    用法（示例）：
        WindowClass = get_window("AddInstruments")
        window = WindowClass(parent=self, tab=tab)
    """
    if name in _cache:
        return _cache[name]

    if name not in WINDOWS:
        raise KeyError(f"窗口 {name!r} 不在 gui.registry.WINDOWS 中（可用: {list(WINDOWS.keys())})")

    path = WINDOWS[name]
    # 格式："module.path.ClassName"（以最后一个点分隔 module 与 class）
    module_path, class_name = path.rsplit(".", 1)
    import importlib
    mod = importlib.import_module(module_path)
    cls = getattr(mod, class_name)
    _cache[name] = cls
    return cls


def list_windows():
    """返回所有已登记窗口的逻辑名称列表。"""
    return list(WINDOWS.keys())


def window_module(name: str) -> str:
    """返回窗口类所在的模块路径。"""
    if name not in WINDOWS:
        raise KeyError(name)
    return WINDOWS[name].rsplit(":", 1)[0]
