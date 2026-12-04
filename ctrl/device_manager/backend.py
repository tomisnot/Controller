"""Thin adapter boundary. A driver owns I/O, the manager owns identity and state.

Calls for one device are serialized. Drivers must implement bounded I/O timeouts.
The kernel does not kill Python threads or claim a timed-out device has stopped.
connect/disconnect MUST NOT implicitly restore old output settings.
"""
from typing import Protocol
from .model import DeviceSpec, Observation


class Backend(Protocol):
    def connect(self) -> None: ...
    def disconnect(self) -> None: ...
    def read(self, parameter: str) -> Observation: ...
    def write(self, parameter: str, value) -> Observation: ...
    def activity(self) -> str:
        """Return idle, active or unknown from backend evidence, not a UI cache."""
        ...
    def stop(self) -> dict:
        """Return stopped=True only when outputs/tasks are confirmed stopped."""
        ...
    def invoke(self, action: str, arguments: dict) -> dict: ...


class DriverRegistry:
    def __init__(self):
        self._factories = {}

    def register(self, name, factory):
        if name in self._factories:
            raise ValueError(f"Driver already registered: {name}")
        self._factories[name] = factory

    def create(self, spec: DeviceSpec):
        from .model import DeviceError
        if spec.driver not in self._factories:
            raise DeviceError("driver_unavailable", f"驱动尚未安装：{spec.driver}")
        return self._factories[spec.driver](spec)

    def names(self):
        return sorted(self._factories)
