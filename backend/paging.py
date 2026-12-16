"""Opaque, signed keyset pagination for a single ordered collection."""

import base64
import hmac
import re

from flask import request

from .errors import APIError


class Page:
    def __init__(self, secret: bytes):
        args = request.args
        if set(args) - {"limit", "cursor"} or any(len(args.getlist(k)) != 1 for k in args):
            raise APIError(400, "INVALID_QUERY", "查询参数重复或不受支持")
        limit = args.get("limit", "25")
        if not re.fullmatch("[1-9][0-9]{0,2}", limit) or int(limit) > 100:
            raise APIError(400, "INVALID_QUERY", "每页条数须在 1 至 100 之间")
        self.limit = int(limit)
        self._key = secret
        self._scope = request.path.encode() + b"\0"
        self.after = 0
        if "cursor" in args:
            token = args["cursor"]
            try:
                if len(token) != 56 or not token.isascii():
                    raise ValueError
                raw = base64.b64decode(token, altchars=b"-_", validate=True)
                self.after = int.from_bytes(raw[32:], "big")
                if not 0 < self.after < 2**63 or not hmac.compare_digest(self.token(self.after), token):
                    raise ValueError
            except ValueError:
                raise APIError(400, "INVALID_CURSOR", "游标无效或已过期") from None

    def token(self, sequence: int) -> str:
        payload = sequence.to_bytes(8, "big")
        signature = hmac.digest(self._key, self._scope + payload, "sha256")
        return base64.urlsafe_b64encode(signature + payload).decode("ascii")
