"""Queue audit events and retry unconfirmed writes on the next call."""

from __future__ import annotations

import logging
import threading

from .ports import AuditWriter

logger = logging.getLogger(__name__)


class AuditService:
    def __init__(self, writer: AuditWriter | None = None) -> None:
        self.writer = writer
        self.degraded = False
        self.failure_count = 0
        self.dropped_count = 0
        self._pending: list[dict[str, object]] = []
        self._lock = threading.Lock()
        self._max_pending = 1000

    def record(self, *, event: str, actor: str, trace_id: str, details: dict[str, object]) -> None:
        if self.writer is None:
            return
        with self._lock:
            self._pending.append({"event": event, "actor": actor, "traceId": trace_id, "details": details})
            if len(self._pending) > self._max_pending:
                self._pending.pop(0)
                self.dropped_count += 1
            try:
                for item in tuple(self._pending):
                    self.writer.write(item)
                    # Remove only confirmed writes; a partial batch must not replay
                    # entries that the sink already accepted.
                    self._pending.pop(0)
                self.degraded = False
            except Exception:
                self.degraded = True
                self.failure_count += 1
                logger.exception("audit write failed; decision path remains active")
