"""One manager per database; short transactions commit state + domain event together."""
import json
from pathlib import Path
import sqlite3
import threading

from .model import DeviceError, now


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


class Store:
    def __init__(self, path):
        path = Path(path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # A separate SQLite file holds only the OS-backed lifetime lock. A process
        # crash releases it; no PID heuristics or stale lock-file deletion needed.
        self._owner = sqlite3.connect(str(path) + ".owner", timeout=0, check_same_thread=False)
        try:
            self._owner.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            self._owner.close()
            raise DeviceError("manager_already_running", "这个设备数据库已有管理服务持有") from exc
        self.db = None
        try:
            self.db = sqlite3.connect(str(path), check_same_thread=False)
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2):
                raise DeviceError("unsupported_store_version", f"设备数据库版本 {version} 暂不支持")
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, receipt TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS registry_metadata(key TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                PRAGMA user_version=2;
            """)
        except Exception:
            if self.db:
                self.db.close()
            self._owner.close()
            raise

    def load(self):
        with self._lock:
            return [(json.loads(s), json.loads(t)) for s, t in self.db.execute("SELECT spec,state FROM devices ORDER BY id")]

    def operation(self, request_id):
        with self._lock:
            row = self.db.execute("SELECT fingerprint,receipt FROM operations WHERE id=?", (request_id,)).fetchone()
            return (row[0], json.loads(row[1])) if row else None

    def pending(self):
        with self._lock:
            return [(r, f, json.loads(p)) for r, f, p in self.db.execute("SELECT id,fingerprint,receipt FROM operations")
                    if json.loads(p)["status"] == "pending"]

    def metadata(self, key):
        with self._lock:
            row = self.db.execute("SELECT payload FROM registry_metadata WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def candidates(self):
        with self._lock:
            return [json.loads(payload) for (payload,) in self.db.execute("SELECT payload FROM candidates ORDER BY rowid")]

    def commit(self, records, event, *, remove=(), operation=None, metadata=None, candidates=()):
        with self._lock, self.db:
            for spec, state in records:
                self.db.execute("INSERT OR REPLACE INTO devices VALUES(?,?,?)", (spec["id"], encode(spec), encode(state)))
            for device_id in remove:
                self.db.execute("DELETE FROM devices WHERE id=?", (device_id,))
            if operation:
                self.db.execute("INSERT OR REPLACE INTO operations VALUES(?,?,?)",
                                (operation[0], operation[1], encode(operation[2])))
            for key, value in (metadata or {}).items():
                self.db.execute("INSERT OR REPLACE INTO registry_metadata VALUES(?,?)", (key, encode(value)))
            for candidate in candidates:
                self.db.execute("INSERT OR REPLACE INTO candidates VALUES(?,?)",
                                (candidate["id"], encode(candidate)))
            event = {"at": now(), **event}
            cursor = self.db.execute("INSERT INTO events(payload) VALUES(?)", (encode(event),))
            return cursor.lastrowid

    def events(self, after=0, limit=100):
        with self._lock:
            rows = self.db.execute("SELECT seq,payload FROM events WHERE seq>? ORDER BY seq LIMIT ?", (after, limit)).fetchall()
            return [{"seq": seq, **json.loads(payload)} for seq, payload in rows]

    def cursor(self):
        with self._lock:
            return self.db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]

    def close(self):
        with self._lock:
            self.db.close()
            self._owner.rollback()
            self._owner.close()
