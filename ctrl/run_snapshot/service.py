"""Record a submitted snapshot as a run. Nothing is validated or compiled."""
from __future__ import annotations

from copy import deepcopy

from .canonical import check, digest, encode, identifier, json_value, mapping, string
from .store import RunSnapshotStore


def _metadata(actor, author_id, reason):
    check(actor in ("human", "ai", "program"), "invalid_actor", "author.kind", "未知提交者类型")
    return {"kind": actor, "id": string(actor if author_id is None else author_id, "author.id")}, string(reason, "reason")


class RunSnapshots:
    """Trusted backend. Attaching a DeviceManager binds write authority."""

    def __init__(self, directory, manager=None):
        self.store = RunSnapshotStore(directory)
        self.manager = manager

    def close(self):
        self.store.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _guard(self, actor, epoch):
        if self.manager is None:
            from contextlib import nullcontext
            return nullcontext()
        return self.manager.run_submission(None, actor=actor, control_epoch=epoch)

    def submit(self, reason, *, request_id, spec, actor="human", author_id=None, control_epoch=None):
        identifier(request_id, "request_id")
        spec = mapping(spec, "spec")
        author, reason = _metadata(actor, author_id, reason)
        fingerprint = digest(encode(json_value([spec, author, reason], "request")))
        previous = self.store.previous(request_id, fingerprint)
        if previous is not None:
            return previous
        with self._guard(actor, control_epoch):
            return self.store.publish(deepcopy(spec), author, reason,
                                      request_id=request_id, fingerprint=fingerprint)

    def rpc(self, op, args, actor):
        check(op == "experiment.submit", "unknown_operation", "op", "未知的运行快照操作")
        check("author_id" not in args, "invalid_actor", "author_id", "作者身份由服务端确定")
        return self.submit(actor=actor, **args)
