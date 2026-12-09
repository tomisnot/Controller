"""SQLite run log and request idempotency.

The snapshot itself is a file; this keeps only the fact that a run was accepted.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .canonical import check, digest, encode, json_value


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class RunSnapshotStore:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.root / "runs.sqlite3", check_same_thread=False, timeout=15)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS run_records (
                    id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL, request_id TEXT NOT NULL UNIQUE,
                    at TEXT NOT NULL, author BLOB NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS requests (
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, receipt BLOB NOT NULL
                );
            """)
        except Exception:
            self._db.close()
            raise

    @contextmanager
    def _transaction(self):
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            yield

    def close(self):
        with self._lock:
            self._db.close()

    def previous(self, request_id, fingerprint):
        if request_id is None:
            return None
        with self._lock:
            row = self._db.execute("SELECT fingerprint, receipt FROM requests WHERE id=?",
                                   (request_id,)).fetchone()
        if row:
            check(row["fingerprint"] == fingerprint, "request_conflict", "request_id",
                  "请求 ID 已用于不同提交")
            return json.loads(row["receipt"])
        return None

    def publish(self, spec, author, reason, *, request_id, fingerprint):
        snapshot_id = digest(encode(json_value(spec, "spec")))
        at = now()
        with self._transaction():
            previous = self.previous(request_id, fingerprint)
            if previous is not None:
                return previous
            run_id = uuid.uuid4().hex
            self._db.execute(
                "INSERT INTO run_records VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, snapshot_id, request_id, at, encode(author), reason, "queued"))
            result = {"snapshot_id": snapshot_id, "hash": snapshot_id, "run_id": run_id,
                      "state": "queued", "request_id": request_id}
            self._db.execute("INSERT INTO requests VALUES (?, ?, ?)",
                             (request_id, fingerprint, encode(result)))
            return result
