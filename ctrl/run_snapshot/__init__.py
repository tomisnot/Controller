"""Run records for submitted snapshots."""

from .canonical import SnapshotError
from .service import RunSnapshots

__all__ = ["RunSnapshots", "SnapshotError"]
