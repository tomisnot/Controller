"""Thin adapter boundary. A driver owns I/O, the manager owns identity and state."""
from __future__ import annotations

import importlib
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol

from .model import DeviceError, DeviceSpec, Observation, require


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


class DriverLoader:
    """Load backend modules by their registered relative path."""

    def __init__(self, root=None):
        self.root = Path(root or Path(__file__).resolve().parents[2]).resolve()
        self._modules = {}
        self._enumerators = {}
        self._status_sources = {}

    def _path(self, value):
        require(isinstance(value, str) and bool(value), "invalid_driver", "驱动必须声明模块路径")
        windows = PureWindowsPath(value)
        posix = PurePosixPath(value.replace("\\", "/"))
        require(not windows.drive and not windows.root and not posix.is_absolute()
                and ".." not in windows.parts and posix.suffix == ".py",
                "invalid_driver", "驱动必须是项目内的 Python 模块路径")
        path = (self.root / Path(*posix.parts)).resolve()
        require(path.is_relative_to(self.root), "invalid_driver", "驱动路径越出项目目录")
        return path

    def module(self, value):
        path = self._path(value)
        if path not in self._modules:
            require(path.is_file(), "driver_unavailable", f"驱动模块不存在：{value}")
            name = ".".join(path.relative_to(self.root).with_suffix("").parts)
            self._modules[path] = importlib.import_module(name)
        return self._modules[path]

    def available(self, value):
        try:
            return callable(getattr(self.module(value), "create_backend", None))
        except (DeviceError, OSError, ImportError, AttributeError, ValueError):
            return False

    def version(self, value):
        version = getattr(self.module(value), "DRIVER_VERSION", None)
        require(isinstance(version, str) and bool(version.strip()), "missing_driver_version", "驱动模块缺少 DRIVER_VERSION")
        return version

    def create(self, spec: DeviceSpec):
        factory = getattr(self.module(spec.driver), "create_backend", None)
        require(callable(factory), "driver_unavailable", f"驱动模块没有 create_backend：{spec.driver}")
        return factory(spec)

    def register_enumerator(self, transport, enumerate_endpoints):
        """Register a passive enumerator returning endpoint/identity records."""
        from .addressing import TRANSPORTS
        if transport not in TRANSPORTS or transport in {"none", "unconfigured"}:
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
