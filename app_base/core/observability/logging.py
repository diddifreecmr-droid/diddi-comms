"""P3: one JSON line per log event, on the root logger, for every library (norm §4.1).

`request_id` comes from the context only; `trace_id` / `span_id` from the active span;
absent values are omitted (never "-" or null).
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from app_base.core.observability.context import get_request_id
from app_base.core.observability.tracing import current_trace_fields

SCHEMA_VERSION = "1.0.0"
MAX_LINE_BYTES = 64 * 1024
_LEVELS = {"WARNING": "warn", "CRITICAL": "fatal"}
_ATTRIBUTE_FIELDS = {
    "method": "http.request.method",
    "route": "http.route",
    "status_code": "http.response.status_code",
    "duration_ms": "duration_ms",
    "error_code": "error.code",
    "job_type": "job.type",
}
_SECRET = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._~+/=-]+|"
    r"(password|secret|token|api[_-]?key|authorization)[\"']?\s*[:=]\s*[\"']?[^\s,\"'}]+)"
)


def redact(text: str) -> str:
    return _SECRET.sub("[REDACTED]", text)


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


class JsonFormatter(logging.Formatter):
    def __init__(self, resource: dict[str, str]) -> None:
        super().__init__()
        self.resource = resource

    def _payload(self, record: logging.LogRecord) -> dict[str, Any]:
        attributes: dict[str, Any] = {}
        for field, target in _ATTRIBUTE_FIELDS.items():
            value = getattr(record, field, None)
            if value is not None:
                attributes[target] = value
        if record.exc_info:
            exc_type, exc, _ = record.exc_info
            attributes["error.type"] = exc_type.__name__ if exc_type else "Exception"
            attributes["error.message"] = redact(str(exc))
            attributes["error.stack"] = _truncate(
                redact(self.formatException(record.exc_info)), 8 * 1024
            )
        timestamp = datetime.fromtimestamp(record.created, UTC)
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": _LEVELS.get(record.levelname, record.levelname.lower()),
            "event": getattr(record, "event", "log.unclassified"),
            "message": _truncate(redact(record.getMessage()), 4 * 1024),
            "resource": self.resource,
            "attributes": attributes,
        }
        request_id = get_request_id()
        if request_id:
            payload["request_id"] = request_id
        payload.update(current_trace_fields())
        return payload

    def format(self, record: logging.LogRecord) -> str:
        try:
            encoded = json.dumps(self._payload(record), ensure_ascii=False, default=str)
        except Exception:  # logging never breaks business code
            encoded = json.dumps({"level": "error", "event": "log.serialization_failed"})
        if len(encoded.encode("utf-8")) > MAX_LINE_BYTES:
            encoded = json.dumps({"level": "warn", "event": "log.truncated"})
        return encoded


def configure_logging(level: str, resource: dict[str, str]) -> None:
    """One root handler; uvicorn's access log off (the middleware writes the access line)."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(resource))
    handler.set_name("svc.json")
    root = logging.getLogger()
    # Replace our own handler (idempotent); leave other handlers (e.g. pytest's) alone.
    root.handlers = [h for h in root.handlers if h.get_name() != "svc.json"] + [handler]
    root.setLevel(level.upper())
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
    access.disabled = True
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
