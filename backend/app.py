"""Runnable example of a job receipt API with an injectable store."""

import hashlib
import json
import re
import secrets
from uuid import UUID, uuid4

from flask import Flask, Response, g, jsonify, request
from werkzeug.exceptions import HTTPException

from .audit import AuditService
from .errors import APIError, error_response, register_errors
from .json_io import loads_strict
from .paging import Page
from .ports import AuditWriter, IdempotencyConflict, JobStore, Receipt
from .store import SQLiteJobStore


def _receipt(item: Receipt) -> dict[str, str]:
    return {"jobId": item.job_id, "name": item.name, "state": "accepted"}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_app(
    store: JobStore | None = None, *, audit_writer: AuditWriter | None = None, cursor_key: bytes | None = None
) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1_048_576
    secret = cursor_key if cursor_key is not None else secrets.token_bytes(32)
    if len(secret) < 32:
        raise ValueError("cursor_key requires at least 32 bytes")
    jobs = store if store is not None else SQLiteJobStore()
    audit = AuditService(audit_writer)
    app.extensions.update(jobs=jobs, audit=audit)
    register_errors(app)

    @app.before_request
    def start() -> None:
        g.trace_id = str(uuid4())

    @app.after_request
    def finish(response: Response) -> Response:
        response.headers["X-Trace-Id"] = g.trace_id
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def http_error(exc: HTTPException) -> Response:
        return error_response(APIError(exc.code or 500, "HTTP_ERROR", exc.name))

    @app.post("/api/v1/jobs")
    def accept() -> Response:
        if request.mimetype != "application/json":
            raise APIError(415, "JSON_REQUIRED", "请使用 application/json")
        key = request.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", key):
            raise APIError(400, "INVALID_KEY", "请提供有效的幂等键")
        try:
            body = loads_strict(request.get_data(cache=False))
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        except (ValueError, RecursionError):
            raise APIError(400, "INVALID_JSON", "请求体不是有效的 JSON") from None
        if (
            not isinstance(body, dict)
            or set(body) - {"name", "parameters"}
            or not isinstance(body.get("name"), str)
            or not re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", body["name"])
            or not isinstance(body.get("parameters", {}), dict)
        ):
            raise APIError(422, "INVALID_JOB", "请检查任务名称和参数")
        try:
            receipt, replayed = jobs.accept(_digest(key.encode()), _digest(canonical), body["name"])
        except IdempotencyConflict:
            raise APIError(409, "KEY_CONFLICT", "幂等键已用于其他请求") from None
        audit.record(
            event="job_replayed" if replayed else "job_accepted",
            actor="client",
            trace_id=g.trace_id,
            details={"jobId": receipt.job_id},
        )
        response = jsonify(_receipt(receipt))
        response.status_code = 200 if replayed else 201
        response.headers["Idempotency-Replayed"] = "true" if replayed else "false"
        return response

    @app.get("/api/v1/jobs/<uuid:job_id>")
    def get_job(job_id: UUID) -> Response:
        item = jobs.get(str(job_id))
        if item is None:
            raise APIError(404, "NOT_FOUND", "未找到任务")
        return jsonify(_receipt(item))

    @app.get("/api/v1/jobs")
    def list_jobs() -> Response:
        page = Page(secret)
        rows = jobs.page(page.after, page.limit + 1)
        more = len(rows) > page.limit
        items = rows[: page.limit]
        cursor = page.token(items[-1].sequence) if more else None
        return jsonify(items=[_receipt(item) for item in items], hasMore=more, nextCursor=cursor)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=8000)
