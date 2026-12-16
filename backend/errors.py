"""Stable error envelope with no exception details or local paths."""

from __future__ import annotations

from flask import Flask, Response, g, jsonify


class APIError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        details: dict[str, object] | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}
        self.retryable = retryable


def error_response(error: APIError) -> Response:
    trace_id = g.get("trace_id", "")
    response = jsonify(
        error={
            "code": error.code,
            "message": error.message,
            "retryable": error.retryable,
            "details": error.details,
            "traceId": trace_id,
        }
    )
    response.status_code = error.status
    response.headers["Cache-Control"] = "no-store"
    return response


def register_errors(app: Flask) -> None:
    app.register_error_handler(APIError, error_response)

    @app.errorhandler(413)
    def too_large(error: Exception) -> Response:
        return error_response(APIError(413, "PAYLOAD_TOO_LARGE", "请求体超出限制"))

    @app.errorhandler(500)
    def internal(error: Exception) -> Response:
        app.logger.exception("unhandled API error")
        return error_response(APIError(500, "INTERNAL_ERROR", "服务内部错误", retryable=True))
