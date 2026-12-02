from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime

from app_base.core.request_context import current_request_id

_BEARER_TOKEN = re.compile(r"(?i)bearer\s+[a-z0-9._~+/-]+=*")
_PHONE_NUMBER = re.compile(r"(?<!\w)\+[1-9][0-9]{7,14}(?!\w)")
_SENSITIVE_VALUE = re.compile(
    r'(?i)("?(?:password|client_secret|access_token|refresh_token|body)"?\s*[:=]\s*)' r'("[^"\s]*"|[^,\s}]+)'
)


def redact_text(value: str) -> str:
    value = _BEARER_TOKEN.sub("Bearer [REDACTED]", value)
    value = _PHONE_NUMBER.sub("[REDACTED_PHONE]", value)
    return _SENSITIVE_VALUE.sub(r"\1[REDACTED]", value)


class JsonRedactingFormatter(logging.Formatter):
    safe_extra_fields = (
        "event",
        "http_method",
        "http_route",
        "http_status_code",
        "duration_ms",
        "event_id",
        "event_type",
        "stream_id",
        "failure_type",
        "worker_phase",
        "retry_seconds",
        "processed_count",
        "consumed_count",
        "conversation_id",
        "source_message_id",
        "case_id",
        "remote_message_id",
        "trigger",
        "reason",
        "conversation_state",
        "case_status",
        "human_participant_roles",
        "remote_message_count",
        "decision_history_count",
        "route",
        "category",
        "confidence",
        "human_required",
        "model",
        "fallback",
        "used_fallback",
        "prompt_tokens",
        "completion_tokens",
        "error_type",
        "author_type",
        "message_created",
        "ai_enabled",
        "has_initial_message",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname.lower(),
            "schema_version": "1.0.0",
            "logger": record.name,
            "message": redact_text(record.getMessage()),
            "resource": {"service.name": "diddicomms"},
        }
        request_id = getattr(record, "request_id", None) or current_request_id()
        if request_id:
            payload["request_id"] = redact_text(str(request_id))
        for field in self.safe_extra_fields:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = redact_text(str(value))
        payload.setdefault("event", record.getMessage()[:128])
        try:
            from opentelemetry import trace

            context = trace.get_current_span().get_span_context()
            if context.is_valid:
                payload["trace_id"] = format(context.trace_id, "032x")
                payload["span_id"] = format(context.span_id, "016x")
        except ImportError:
            pass
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__
            if record.exc_info[1] is not None:
                payload["exception"] = redact_text(str(record.exc_info[1]))
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonRedactingFormatter())
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), handlers=[handler], force=True)
