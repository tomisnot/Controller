# -*- coding: utf-8 -*-
"""
gui.registry — GUI 窗口清单与工厂（R31 G2 引入）

用途：
- 统一登记项目实际使用的所有窗口类（gui/windows/ + gui/dao/ + gui/common/）
- 提供 `get_window(name)` 工厂，未来可从配置驱动 UI 初始化
- 不做版本切换语义（只剩一个版本）
- 不强行接线 ControlExp_v20（它的 initTab 逻辑保持不动）

窗口分类：
- GUI 主窗口：gui/windows/ — QtWidgets.QWidget，BaseWindow 子类
- DAO 面板：gui/dao/ — QtWidgets.QWidget（构造签名复杂，暂不 BaseWindow 化）
- AWG 窗口：devices/awg/WindowAWG_with_Siglent_Cheng.py — 独立窗口
- VSG 窗口：devices/vsg/ — 独立窗口（sim 模式暂不启用）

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
# 活跃（ControlExp_v20 实际实例化）：
#   DAOControl   → gui.dao.DAOControl_1.ControlDAO
#   WindowDelayGenerator → gui.windows.WindowDelayGenerator_v2_Cheng.DelayGenratorWindow
#   AddInstruments → gui.windows.WindowAddInstruments8_kj1_withelectrode.AddInstrumentsWindow
#   AddLoops      → gui.windows.WindowAddLoops11_Le_withelectrode.AddLoopsWindow
#   Calibration   → gui.windows.WindowCalibrations_v2_Cheng.CalibrationWindow
#   Schlag        → gui.windows.WindowSchlag_Cheng.Schlag_window
#   CountIterations → gui.common.CountIterations_Cheng.IterationsControl
#   CountIterationsSL → gui.common.CountIterations_Cheng.IterationsSL
#   DialogExpName → gui.common.DialogExpName_Cheng.TestDialog
#
# 归档（BaseWindow 已对齐，暂不使用；保留作历史记录）：
#   DAOControl_Cheng    → 已废弃（被 DAOControl_1 取代）
#   AOPanel_Cheng      → 已废弃（被 AOPanel_1 取代）
#   DOPanel_Cheng      → 已废弃（被 DOPanel_1 取代）
#   WindowAddLoops9_kj  → 已废弃（被 WindowAddLoops11 取代）
#   WindowAddInstruments8_Qianjiao_Le → 已废弃（被 AddInstruments8_kj1 取代）
#
# AWG 窗口（devices/awg/）：
#   AWG_with_Siglent → devices.awg.WindowAWG_with_Siglent_Cheng.AWG_window
#   AWG_AOM_Addressing → devices.awg.AWG_AOM_Addressing_Cheng.AWG_window
#   AWG_singleAddressing → devices.awg.AWG_singleAddressing_Cheng.AWG_window
#   AWG_singleAddressing_250MHz → devices.awg.AWG_singleAddressing_250MHz_Cheng.AWG_window
#   AWG_SP_MW → devices.awg.AWG_SP_MW_Cheng.AWG_window
#   AWG_SP_MW_DC → devices.awg.AWG_SP_MW_DC_Cheng.AWG_window
#   AWG_PD_MW → devices.awg.AWG_PD_MW_Cheng.AWG_window
#
# VSG 窗口（devices/vsg/）：
#   VSG_SinolinkSLVS44A → devices.vsg.VSG_SinolinkSLVS44A_Tab_Le_v1.VSG_Tab（active）
#   VSG_KSWVSG02 → devices.vsg.legacy.VSG_KSWVSG02_Tab_guo_kj.VSG_Tab（legacy）
#   VSG_SMM100A → devices.vsg.legacy.VSG_SMM100A_Tab_Cheng.AWG_window（legacy）

WINDOWS = {
    # ---- GUI 主窗口（gui/windows/，BaseWindow 子类）----
    "AddInstruments":    "gui.windows.WindowAddInstruments8_kj1_withelectrode.AddInstrumentsWindow",
    "AddLoops":         "gui.windows.WindowAddLoops11_Le_withelectrode.AddLoopsWindow",
    "Calibration":      "gui.windows.WindowCalibrations_v2_Cheng.CalibrationWindow",
    "WindowDelayGenerator": "gui.windows.WindowDelayGenerator_v2_Cheng.DelayGenratorWindow",
    "Schlag":           "gui.windows.WindowSchlag_Cheng.Schlag_window",

    # ---- DAO 面板（gui/dao/）----
    "DAOControl":       "gui.dao.DAOControl_1.ControlDAO",
    "AOPanel":          "gui.dao.AOPanel_1.PanelAO",
    "DOPanel":          "gui.dao.DOPanel_1.PanelDO",

    # ---- Common（gui/common/）----
    "CountIterations":   "gui.common.CountIterations_Cheng.IterationsControl",
    "CountIterationsSL": "gui.common.CountIterations_Cheng.IterationsSL",
    "DialogExpName":     "gui.common.DialogExpName_Cheng.TestDialog",

    # ---- AWG 窗口（devices/awg/，sim 模式暂不实例化）----
    "AWG_with_Siglent":             "devices.awg.WindowAWG_with_Siglent_Cheng.AWG_window",
    "AWG_AOM_Addressing":           "devices.awg.AWG_AOM_Addressing_Cheng.AWG_window",
    "AWG_AOM_Addressing_Cheng_1":  "devices.awg.AWG_AOM_Addressing_Cheng_1.AWG_window",
    "AWG_singleAddressing":          "devices.awg.AWG_singleAddressing_Cheng.AWG_window",
    "AWG_singleAddressing_250MHz":   "devices.awg.AWG_singleAddressing_250MHz_Cheng.AWG_window",
    "AWG_SP_MW":                    "devices.awg.AWG_SP_MW_Cheng.AWG_window",
    "AWG_SP_MW_DC":                 "devices.awg.AWG_SP_MW_DC_Cheng.AWG_window",
    "AWG_PD_MW":                    "devices.awg.AWG_PD_MW_Cheng.AWG_window",

    # ---- VSG 窗口（devices/vsg/，sim 模式暂不实例化）----
    "VSG_SinolinkSLVS44A":  "devices.vsg.VSG_SinolinkSLVS44A_Tab_Le_v1.VSG_Tab",
    "VSG_KSWVSG02":         "devices.vsg.legacy.VSG_KSWVSG02_Tab_guo_kj.VSG_Tab",
    "VSG_SMM100A":          "devices.vsg.legacy.VSG_SMM100A_Tab_Cheng.AWG_window",

    # ---- C6：设备管理窗口（纯新增，独立于主实验流程）----
    "DeviceWindow":     "gui.device_window.DeviceOverviewWindow",
    "DevicePanel":      "gui.device_panel.DevicePanel",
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
