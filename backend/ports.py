"""Replaceable persistence and audit boundaries."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Receipt:
    job_id: str
    name: str
    sequence: int


class IdempotencyConflict(ValueError):
    """An existing key identifies a different request."""


class JobStore(Protocol):
    def accept(self, key_hash: str, request_hash: str, name: str) -> tuple[Receipt, bool]:
        """Reserve atomically. Return the original receipt and a replay flag on retries."""
        ...

    def get(self, job_id: str) -> Receipt | None: ...

    def page(self, after: int, limit: int) -> list[Receipt]:
        """Return up to limit receipts in ascending sequence order, excluding after."""
        ...


class AuditWriter(Protocol):
    def write(self, event: dict[str, object]) -> None: ...
