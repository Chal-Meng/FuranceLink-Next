"""Strict JSON boundaries: reject duplicate keys, non-finite values and trailing data."""

from __future__ import annotations

import json
import math
from typing import Any


class StrictJSONError(ValueError):
    pass


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise StrictJSONError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _constant(value: str) -> Any:
    raise StrictJSONError(f"non-finite JSON token: {value}")


def _float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise StrictJSONError("NON_FINITE_VALUE")
    if number == 0 and any(ch in "123456789" for ch in value.lower().split("e", 1)[0]):
        raise StrictJSONError("NUMBER_UNDERFLOW")
    return number


def loads_strict(raw: str | bytes, *, max_bytes: int = 1_048_576) -> Any:
    if isinstance(raw, bytes):
        if len(raw) > max_bytes:
            raise StrictJSONError("JSON_BODY_TOO_LARGE")
        try:
            raw = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise StrictJSONError("JSON_MUST_BE_UTF8") from exc
    elif len(raw.encode("utf-8")) > max_bytes:
        raise StrictJSONError("JSON_BODY_TOO_LARGE")
    try:
        return json.loads(raw, object_pairs_hook=_object, parse_constant=_constant, parse_float=_float)
    except json.JSONDecodeError as exc:
        raise StrictJSONError("MALFORMED_JSON") from exc
