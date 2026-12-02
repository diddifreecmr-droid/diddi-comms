from __future__ import annotations

import re
from contextvars import ContextVar, Token
from typing import Any

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_SAFE_ID = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")


def valid_request_id(value: Any) -> str | None:
    """Return the value when it matches the standard format (section 10, D8), else None."""
    return value if isinstance(value, str) and _SAFE_ID.fullmatch(value) else None


def bind_request_id(request_id: str | None) -> Token[str | None]:
    return _request_id.set(valid_request_id(request_id))


def reset_request_id(token: Token[str | None]) -> None:
    _request_id.reset(token)


def current_request_id() -> str | None:
    return _request_id.get()
