"""旧版时序两页的原样搬运（只拆后端）。

导入这个包不会创建 QApplication、窗口或任何设备对象；只有拿到页面类时才
导入 PyQt5 与 matplotlib。
"""

__all__ = ["LegacyTimingDemo", "ControlDAO", "DelayGenratorWindow", "PanelDO", "PanelAO"]


def __getattr__(name):
    if name == "LegacyTimingDemo":
        from .demo import LegacyTimingDemo
        return LegacyTimingDemo
    if name == "ControlDAO":
        from .dao_page import ControlDAO
        return ControlDAO
    if name == "DelayGenratorWindow":
        from .delay_generator import DelayGenratorWindow
        return DelayGenratorWindow
    if name == "PanelDO":
        from .digit_table import PanelDO
        return PanelDO
    if name == "PanelAO":
        from .analog_table import PanelAO
        return PanelAO
    raise AttributeError(name)
