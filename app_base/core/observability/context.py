"""P2: the one place that stores the request id (a ContextVar). Nothing else stores it."""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar, Token

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")
_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def valid_request_id(value: object) -> str | None:
    """The value if it matches `[A-Za-z0-9._-]{1,128}` (decision D8), else None."""
    return value if isinstance(value, str) and REQUEST_ID_PATTERN.fullmatch(value) else None


def new_request_id(candidate: str | None = None, fallback: str | None = None) -> str:
    """Keep a valid X-Request-ID; use the X-Correlation-ID alias only when it is absent.

    A present but invalid X-Request-ID is replaced, never swapped for the alias.
    """
    chosen = candidate if candidate is not None else fallback
    return valid_request_id((chosen or "").strip()) or str(uuid.uuid4())


def bind_request_id(request_id: str | None) -> Token[str | None]:
    return _request_id.set(valid_request_id(request_id))


def get_request_id() -> str | None:
    return _request_id.get()


def reset_request_id(token: Token[str | None]) -> None:
    _request_id.reset(token)
