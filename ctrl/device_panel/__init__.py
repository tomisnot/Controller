"""Reusable device page. Importing the package creates no app, window or backend."""

__all__ = ["DevicePanel", "RegistryPort", "StatePort"]


def __getattr__(name):
    if name == "DevicePanel":
        from .panel import DevicePanel
        return DevicePanel
    if name in ("RegistryPort", "StatePort"):
        from .contracts import RegistryPort, StatePort
        return {"RegistryPort": RegistryPort, "StatePort": StatePort}[name]
    raise AttributeError(name)
