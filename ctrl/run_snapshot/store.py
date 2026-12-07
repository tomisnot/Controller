"""SQLite history for frozen snapshot values and append-only run facts."""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import uuid

from .canonical import (SCHEMA_VERSION, SnapshotError, check, digest, encode, fields, identifier,
                        integer, json_value, object_bytes, reference, string)
from .compiler import SNAPSHOT_SLOTS, TERMINAL_STATES, definitions_from, materialize_point, point_snapshot

RUN_PHASES = {"compiling", "preparing", "armed", "running", "collecting", "finalizing"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _timestamp(value, path):
    try:
        stamp = datetime.fromisoformat(string(value, path).replace("Z", "+00:00"))
        if stamp.utcoffset() is not None:
            return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        pass
    raise SnapshotError("invalid_filter", path, "请输入带时区的 ISO 8601 时间")


class RunSnapshotStore:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.root / "runs.sqlite3", check_same_thread=False, timeout=15)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            check(version in (0, 1), "unsupported_store_version", "store", "运行快照数据库版本不受支持")
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS snapshots (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT REFERENCES snapshots(id),
                    body BLOB NOT NULL, created_at TEXT NOT NULL, author BLOB NOT NULL, reason TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS objects (
                    digest TEXT PRIMARY KEY, data BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS snapshot_objects (
                    snapshot_id TEXT NOT NULL REFERENCES snapshots(id), digest TEXT NOT NULL REFERENCES objects(digest),
                    encoding TEXT NOT NULL, PRIMARY KEY (snapshot_id, digest)
                );
                CREATE TABLE IF NOT EXISTS snapshot_devices (
                    snapshot_id TEXT NOT NULL REFERENCES snapshots(id), device_id TEXT NOT NULL,
                    PRIMARY KEY (snapshot_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS publications (
                    seq INTEGER PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES snapshots(id),
                    author_kind TEXT NOT NULL, author_id TEXT NOT NULL, at TEXT NOT NULL, reason TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES snapshots(id),
                    request_id TEXT NOT NULL UNIQUE, at TEXT NOT NULL, author BLOB NOT NULL, reason TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS requests (
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, receipt BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS run_events (
                    seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    kind TEXT NOT NULL, at TEXT NOT NULL, data BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS point_completions (
                    run_id TEXT NOT NULL REFERENCES runs(id), point_id TEXT NOT NULL, repetition INTEGER NOT NULL,
                    PRIMARY KEY (run_id, point_id, repetition)
                );
                CREATE TABLE IF NOT EXISTS artifacts (
                    run_id TEXT NOT NULL REFERENCES runs(id), name TEXT NOT NULL, digest TEXT NOT NULL,
                    size INTEGER NOT NULL, media_type TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (run_id, name)
                );
                CREATE INDEX IF NOT EXISTS snapshot_parent ON snapshots(parent);
                CREATE INDEX IF NOT EXISTS publication_lookup ON publications(snapshot_id, at);
                CREATE INDEX IF NOT EXISTS run_event_cursor ON run_events(run_id, seq);
                PRAGMA user_version=1;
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

    def _previous(self, request_id, fingerprint):
        if request_id is None:
            return None
        row = self._db.execute("SELECT fingerprint, receipt FROM requests WHERE id=?", (request_id,)).fetchone()
        if row:
            check(row["fingerprint"] == fingerprint, "request_conflict", "request_id", "请求 ID 已用于不同提交")
            return json.loads(row["receipt"])
        return None

    def previous(self, request_id, fingerprint):
        with self._lock:
            return self._previous(request_id, fingerprint)

    def _insert_snapshot(self, value, author, reason, at):
        uid = value.hash
        body = value.value()
        objects = body.pop("objects", {})
        cursor = self._db.execute(
            "INSERT INTO snapshots VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            (uid, body["kind"], body.get("parent"), encode(body), at, encode(author), reason))
        if cursor.rowcount:
            for ref, entry in objects.items():
                payload = object_bytes(entry, f"objects[{ref}]")
                self._db.execute("INSERT INTO objects VALUES (?, ?) ON CONFLICT(digest) DO NOTHING", (ref, payload))
                self._db.execute("INSERT INTO snapshot_objects VALUES (?, ?, ?)", (uid, ref, entry["encoding"]))
            self._db.executemany("INSERT INTO snapshot_devices VALUES (?, ?)",
                                 ((uid, row["id"]) for row in body.get("devices", [])))
        return uid

    def publish(self, prepared, author, reason, *, request_id=None, fingerprint=None, create_run=False,
                snapshot_id=None):
        """Freeze batch, every delta, publication and optional Run in one short transaction."""
        at = now()
        batch = prepared.snapshot.value() if prepared is not None else None
        if batch is not None:
            snapshot_id = prepared.snapshot.hash
            params = {row["path"]: row for row in batch["parameters"]}
            definitions = definitions_from(batch)
        with self._transaction():
            previous = self._previous(request_id, fingerprint)
            if previous is not None:
                return previous
            if batch is not None:
                self._insert_snapshot(prepared.snapshot, author, reason, at)
                point_ids = [
                    {"point_id": point["point_id"], "snapshot_id": self._insert_snapshot(
                        point_snapshot(snapshot_id, point, params, definitions), author, reason, at)}
                    for point in batch["plan"]["points"]
                ]
            else:
                row = self._row(snapshot_id)
                point_ids = self._point_ids(row)
            self._db.execute(
                "INSERT INTO publications(snapshot_id, author_kind, author_id, at, reason) VALUES (?, ?, ?, ?, ?)",
                (snapshot_id, author["kind"], author["id"], at, reason))
            result = {"snapshot_id": snapshot_id, "hash": snapshot_id, "points": point_ids}
            if prepared is not None and prepared.diagnostics:
                result["diagnostics"] = list(prepared.diagnostics)
            if create_run:
                run_id = uuid.uuid4().hex
                self._db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?)",
                                 (run_id, snapshot_id, request_id, at, encode(author), reason))
                self._event(run_id, "accepted", {"snapshot_id": snapshot_id}, at)
                result.update(run_id=run_id, state="queued", request_id=request_id)
            if request_id is not None:
                self._db.execute("INSERT INTO requests VALUES (?, ?, ?)", (request_id, fingerprint, encode(result)))
            return result

    def _row(self, uid):
        uid = reference(uid, "snapshot_id")
        row = self._db.execute("SELECT * FROM snapshots WHERE id=?", (uid,)).fetchone()
        check(row is not None, "not_found", "snapshot_id", f"快照不存在 {uid}")
        return row

    def _objects(self, uid):
        rows = self._db.execute(
            """SELECT o.digest, o.data, a.encoding FROM snapshot_objects a
               JOIN objects o ON a.digest=o.digest WHERE a.snapshot_id=?""", (uid,)).fetchall()
        result = {}
        for row in rows:
            data, encoding = row["data"], row["encoding"]
            check(digest(data) == row["digest"], "asset_digest_mismatch", f"objects[{row['digest']}]",
                  "已冻结资产未通过摘要核对")
            if encoding == "base64":
                value = base64.b64encode(data).decode("ascii")
            elif encoding == "utf-8":
                value = data.decode("utf-8")
            else:
                value = json.loads(data)
            result[row["digest"]] = {"encoding": encoding, "data": value}
        return result

    @staticmethod
    def _header(row):
        return {"schema_version": SCHEMA_VERSION, "snapshot_id": row["id"], "hash": row["id"],
                "kind": row["kind"], "parent": row["parent"], "author": json.loads(row["author"]),
                "created_at": row["created_at"], "reason": row["reason"]}

    def _body(self, row, *, objects):
        body = json.loads(row["body"])
        if objects and row["kind"] == "batch":
            body["objects"] = self._objects(row["id"])
        if objects or row["kind"] == "point":
            check(digest(encode(body)) == row["id"], "snapshot_digest_mismatch", "snapshot_id",
                  "已冻结快照未通过摘要核对")
        return body

    def _point_ids(self, row):
        body = json.loads(row["body"])
        if row["kind"] == "point":
            return [{"point_id": body["point_id"], "snapshot_id": row["id"]}]
        by_id = {json.loads(item["body"])["point_id"]: item["id"] for item in self._db.execute(
            "SELECT id, body FROM snapshots WHERE parent=?", (row["id"],))}
        return [{"point_id": point["point_id"], "snapshot_id": by_id[point["point_id"]]}
                for point in body["plan"]["points"]]

    def get(self, uid, *, slots=None, expand=True):
        if slots is not None:
            check(isinstance(slots, (list, tuple)) and all(isinstance(key, str) and key in SNAPSHOT_SLOTS for key in slots),
                  "invalid_snapshot", "slots", "未知快照槽")
        check(type(expand) is bool, "invalid_snapshot", "expand", "expand 需要布尔值")
        with self._lock:
            row = self._row(uid)
            meta = self._header(row)
            wants_objects = slots is None or "objects" in slots
            body = self._body(row, objects=wants_objects)
            if row["kind"] == "point":
                meta.update(point_id=body["point_id"], overrides=body["overrides"],
                            compiled_overrides=body["compiled_overrides"])
                if not expand or slots == []:
                    return meta
                parent = self._body(self._row(row["parent"]), objects=wants_objects)
                body = materialize_point(parent, body)
            return {**meta, **{key: body[key] for key in (SNAPSHOT_SLOTS if slots is None else slots) if key in body}}

    def list(self, filter=None, *, limit=100, offset=0):
        filters = fields(filter if filter is not None else {}, "filter",
                         optional=("device", "author", "since", "until", "kind"))
        limit, offset = integer(limit, "limit", minimum=1), integer(offset, "offset", minimum=0)
        check(limit <= 500, "invalid_filter", "limit", "每页最多 500 条")
        conditions, values = [], []
        if "kind" in filters:
            check(filters["kind"] in ("batch", "point"), "invalid_filter", "filter.kind", "未知快照粒度")
            conditions.append("s.kind=?")
            values.append(filters["kind"])
        if "device" in filters:
            conditions.append("EXISTS (SELECT 1 FROM snapshot_devices d WHERE d.snapshot_id=COALESCE(s.parent,s.id) AND d.device_id=?)")
            values.append(identifier(filters["device"], "filter.device"))
        publications = []
        if "author" in filters:
            author = filters["author"]
            if isinstance(author, dict):
                fields(author, "filter.author", ("kind", "id"))
                publications.append("p.author_kind=?")
                values.append(string(author["kind"], "filter.author.kind"))
                author = author["id"]
            publications.append("p.author_id=?")
            values.append(string(author, "filter.author"))
        for key, condition in (("since", "p.at>=?"), ("until", "p.at<?")):
            if key in filters:
                publications.append(condition)
                values.append(_timestamp(filters[key], f"filter.{key}"))
        if publications:
            query = " AND ".join(publications)
            conditions.append(f"EXISTS (SELECT 1 FROM publications p WHERE p.snapshot_id=COALESCE(s.parent,s.id) AND {query})")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        with self._lock:
            rows = self._db.execute(f"SELECT s.* FROM snapshots s{where} ORDER BY s.created_at DESC, s.id LIMIT ? OFFSET ?",
                                    (*values, limit + 1, offset)).fetchall()
            return {"items": [self._header(row) for row in rows[:limit]],
                    "next_offset": offset + limit if len(rows) > limit else None}

    def point(self, batch_id, point_id):
        with self._lock:
            for row in self._point_ids(self._row(batch_id)):
                if row["point_id"] == point_id:
                    return self.get(row["snapshot_id"], expand=False)
        raise SnapshotError("not_found", "point_id", "未找到冻结的扫描点")

    def _run(self, run_id):
        row = self._db.execute("SELECT * FROM runs WHERE id=?", (identifier(run_id, "run_id"),)).fetchone()
        check(row is not None, "not_found", "run_id", "运行记录不存在")
        return row

    def _terminal(self, run_id):
        row = self._db.execute("SELECT data FROM run_events WHERE run_id=? AND kind='terminal'", (run_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def _event(self, run_id, kind, data, at):
        cursor = self._db.execute("INSERT INTO run_events(run_id,kind,at,data) VALUES (?, ?, ?, ?)",
                                  (run_id, kind, at, encode(data)))
        return {"seq": cursor.lastrowid, "run_id": run_id, "kind": kind, "at": at, "data": data}

    def events(self, run_id, *, after=0, limit=100):
        after, limit = integer(after, "after", minimum=0), integer(limit, "limit", minimum=1)
        check(limit <= 500, "invalid_filter", "limit", "每页最多 500 条")
        with self._lock:
            self._run(run_id)
            rows = self._db.execute("SELECT * FROM run_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                                    (run_id, after, limit + 1)).fetchall()
            return {"events": [{**dict(row), "data": json.loads(row["data"])} for row in rows[:limit]],
                    "cursor": rows[min(len(rows), limit) - 1]["seq"] if rows else after,
                    "has_more": len(rows) > limit}

    def status(self, run_id):
        with self._lock:
            row = self._run(run_id)
            terminal = self._terminal(run_id)
            phase = self._db.execute("SELECT data FROM run_events WHERE run_id=? AND kind='phase' ORDER BY seq DESC LIMIT 1",
                                     (run_id,)).fetchone()
            state = terminal["state"] if terminal else json.loads(phase["data"])["state"] if phase else "queued"
            progress = self._db.execute("SELECT COUNT(*) FROM point_completions WHERE run_id=?", (run_id,)).fetchone()[0]
            return {"run_id": run_id, "snapshot_id": row["snapshot_id"], "request_id": row["request_id"],
                    "created_at": row["at"], "author": json.loads(row["author"]), "reason": row["reason"],
                    "state": state, "terminal": terminal,
                    "completed_repetitions": progress,
                    "artifacts": [dict(artifact) for artifact in self._db.execute(
                        "SELECT name,digest,size,media_type,at FROM artifacts WHERE run_id=? ORDER BY name", (run_id,))]}

    def append(self, run_id, kind, data):
        """Trusted executor writes facts. The transport only exposes the read side."""
        kind = identifier(kind, "event.kind")
        check(kind not in {"accepted", "terminal", "artifact_registered"}, "invalid_event", "event.kind", "保留事件类型")
        data = json_value(data, "event.data")
        with self._transaction():
            row = self._run(run_id)
            check(self._terminal(run_id) is None, "run_finished", "run_id", "运行已有终态")
            if kind == "phase":
                fields(data, "event.data", ("state",), ("evidence",))
                check(data["state"] in RUN_PHASES, "invalid_event", "event.data.state", "未知运行阶段")
            if kind == "point_completed":
                fields(data, "event.data", ("point_id", "repetition"), ("evidence",))
                snapshot = self.get(row["snapshot_id"], slots=["plan"])["plan"]
                point_id = identifier(data["point_id"], "event.data.point_id")
                check(any(point["point_id"] == point_id for point in snapshot["points"]),
                      "dangling_reference", "event.data.point_id", "运行没有该扫描点")
                repetition = integer(data["repetition"], "event.data.repetition", minimum=1)
                check(repetition <= snapshot["repeat_per_point"], "out_of_range", "event.data.repetition", "超出冻结重复数")
                cursor = self._db.execute("INSERT INTO point_completions VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                                          (run_id, point_id, repetition))
                check(cursor.rowcount, "event_conflict", "event.data", "本次重复已有完成记录")
            return self._event(run_id, kind, data, now())

    def finish(self, run_id, state, evidence):
        check(state in TERMINAL_STATES, "invalid_run_state", "state", "未知运行终态")
        data = {"state": state, "evidence": json_value(evidence, "evidence")}
        with self._transaction():
            status = self.status(run_id)
            check(status["terminal"] is None, "run_finished", "run_id", "运行已有终态")
            if state == "completed":
                expect = self.get(status["snapshot_id"], slots=["expect"])["expect"]
                check(status["completed_repetitions"] == expect["points"] * expect["repetitions"],
                      "incomplete_run", "expect.points", "仍有点或重复未报告完成")
                missing = set(expect["artifacts"]) - {item["name"] for item in status["artifacts"]}
                check(not missing, "incomplete_run", "expect.artifacts", f"缺少产物 {', '.join(sorted(missing))}")
            return self._event(run_id, "terminal", data, now())

    def put_artifact(self, run_id, name, data, *, media_type="application/octet-stream"):
        """Deposit immutable bytes before registering their name against the run."""
        check(isinstance(data, bytes), "invalid_asset", "data", "运行产物需要字节")
        name, media_type = string(name, "artifact.name"), string(media_type, "artifact.media_type")
        ref = digest(data)
        folder = self.root / "artifacts"
        folder.mkdir(exist_ok=True)
        destination = folder / ref.removeprefix("sha256:")
        with self._transaction():
            self._run(run_id)
            previous = self._db.execute("SELECT * FROM artifacts WHERE run_id=? AND name=?", (run_id, name)).fetchone()
            if previous:
                check((previous["digest"], previous["media_type"]) == (ref, media_type),
                      "artifact_conflict", "artifact.name", "该产物名称已登记")
                return dict(previous)
            check(self._terminal(run_id) is None, "run_finished", "run_id", "运行已有终态")
            if destination.exists():
                check(digest(destination.read_bytes()) == ref, "asset_digest_mismatch",
                      "artifact.digest", "已落盘产物摘要不符")
            else:
                temporary = None
                try:
                    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
                        temporary = Path(stream.name)
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    # The database's write transaction serializes all publishers of this store.
                    os.replace(temporary, destination)
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
            at = now()
            artifact = {"run_id": run_id, "name": name, "digest": ref, "size": len(data),
                        "media_type": media_type, "at": at}
            self._db.execute("INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?)", tuple(artifact.values()))
            self._event(run_id, "artifact_registered", artifact, at)
            return artifact

    def artifact(self, run_id, name):
        with self._lock:
            self._run(run_id)
            row = self._db.execute("SELECT digest FROM artifacts WHERE run_id=? AND name=?",
                                   (run_id, string(name, "artifact.name"))).fetchone()
            check(row is not None, "not_found", "artifact.name", "运行产物不存在")
        ref = row["digest"]
        payload = (self.root / "artifacts" / ref.removeprefix("sha256:")).read_bytes()
        check(digest(payload) == ref, "asset_digest_mismatch", "artifact.digest", "运行产物摘要不符")
        return payload
