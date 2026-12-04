"""View-facing contracts, not a new hardware backend protocol.

The host provides these ports. Commands must return promptly and snapshots/signals
must be delivered on the Qt GUI thread. Remote I/O belongs in the host adapter.
Production execution/leases/evidence remain in ctrl.device_manager.
"""
from pathlib import Path
from typing import Any, Callable, Protocol


class SignalPort(Protocol):
    def connect(self, slot: Callable) -> Any: ...
    def disconnect(self, slot: Callable) -> Any: ...


class RegistryPort(Protocol):
    changed: SignalPort  # () after a complete, valid replacement
    path: Path
    data: dict  # version, categories, devices; see registry.validate

    def device(self, uid: str) -> dict: ...
    def reload(self) -> None: ...
    def commit(self, candidate: dict) -> None: ...
    def edit(self, uid: str, name: str, category: str,
             before: str | None = None, move: bool = False) -> None: ...


class StatePort(Protocol):
    changed: SignalPort  # (device_id), registry reconciliation precedes view rebuild
    is_simulation: bool
    values: dict[str, dict]  # latest snapshot, never values read back from widgets
    drafts: dict[str, dict[str, str]]
    pending: dict  # device IDs with parameter submissions in flight
    connection_jobs: dict  # device IDs with connection operations in flight
    connections: dict[str, str]  # connected/disconnected/failed/unknown/connecting
    connection_errors: dict[str, str]
    commands: dict[str, str]
    actions_locked: bool

    @property
    def offline(self) -> set[str]: ...

    def stage(self, uid: str, key: str, text: str) -> None: ...
    def is_independent(self, uid: str) -> bool: ...
    def submit(self, uid: str, key: str | None = None) -> None: ...
    def connection_action(self, uid: str, action: str) -> None: ...
    def status(self, uid: str) -> tuple[str, str]:
        """Return normal/draft/pending/confirmed/error/offline and explanatory text."""
        ...
