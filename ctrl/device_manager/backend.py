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
        self._versions = {}
        self._enumerators = {}
        self._status_sources = {}

    def register(self, name, factory, *, version=None):
        if name in self._factories:
            raise ValueError(f"Driver already registered: {name}")
        if version is not None and (not isinstance(version, str) or not version.strip()):
            raise ValueError("Driver version must be a nonempty string")
        self._factories[name] = factory
        self._versions[name] = version

    def create(self, spec: DeviceSpec):
        from .model import DeviceError
        if spec.driver not in self._factories:
            raise DeviceError("driver_unavailable", f"驱动尚未安装：{spec.driver}")
        return self._factories[spec.driver](spec)

    def names(self):
        return sorted(self._factories)

    def versions(self):
        """Installed adapter versions for run preparation."""
        return dict(self._versions)

    def register_enumerator(self, transport, enumerate_endpoints):
        """Register a passive enumerator returning endpoint/identity records.

        Active identification uses a managed device session.
        """
        from .addressing import TRANSPORTS
        if transport not in TRANSPORTS or transport in {"none", "legacy", "unconfigured"}:
            raise ValueError(f"Invalid discovery transport: {transport}")
        if transport in self._enumerators:
            raise ValueError(f"Enumerator already registered: {transport}")
        self._enumerators[transport] = enumerate_endpoints

    def enumerators(self):
        return sorted(self._enumerators)

    def enumerate(self, transport):
        from .model import require
        require(transport in self._enumerators, "unsupported_discovery", "这个传输形态未装配枚举器")
        return self._enumerators[transport]()

    def register_status_source(self, name, read):
        """Read-only observer for an external participant, independent of command transport."""
        if name in self._status_sources:
            raise ValueError(f"Status source already registered: {name}")
        self._status_sources[name] = read

    def status_source(self, name):
        return self._status_sources.get(name)
