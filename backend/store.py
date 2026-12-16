"""A small SQLite implementation of the acceptance ledger."""

import sqlite3
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .ports import IdempotencyConflict, Receipt


class SQLiteJobStore:
    def __init__(self, path: Path | str = ":memory:") -> None:
        self._lock = Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                sequence INTEGER PRIMARY KEY,
                job_id TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                request_hash TEXT NOT NULL
            )"""
        )

    def accept(self, key_hash: str, request_hash: str, name: str) -> tuple[Receipt, bool]:
        with self._lock, self._db:
            # Reserve and read in the same transaction, including across separate connections.
            inserted = self._db.execute(
                """INSERT INTO jobs(job_id, name, key_hash, request_hash) VALUES (?, ?, ?, ?)
                   ON CONFLICT(key_hash) DO NOTHING""",
                (str(uuid4()), name, key_hash, request_hash),
            ).rowcount
            job_id, stored_name, seq, digest = self._db.execute(
                "SELECT job_id, name, sequence, request_hash FROM jobs WHERE key_hash = ?", (key_hash,)
            ).fetchone()
            if digest != request_hash:
                raise IdempotencyConflict
            return Receipt(job_id, stored_name, seq), not inserted

    def get(self, job_id: str) -> Receipt | None:
        with self._lock:
            row = self._db.execute(
                "SELECT job_id, name, sequence FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return Receipt(*row) if row else None

    def page(self, after: int, limit: int) -> list[Receipt]:
        with self._lock:
            rows = self._db.execute(
                "SELECT job_id, name, sequence FROM jobs WHERE sequence > ? ORDER BY sequence LIMIT ?",
                (after, limit),
            )
            return [Receipt(*row) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._db.close()
