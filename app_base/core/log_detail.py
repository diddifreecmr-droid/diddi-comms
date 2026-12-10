from __future__ import annotations

import logging
import re
from typing import Any

from app_base.core.observability.logging import JsonFormatter

_BEARER_TOKEN = re.compile(r"(?i)bearer\s+[a-z0-9._~+/-]+=*")
_PHONE_NUMBER = re.compile(r"(?<!\w)\+[1-9][0-9]{7,14}(?!\w)")
_SENSITIVE_VALUE = re.compile(
    r'(?i)("?(?:password|client_secret|access_token|refresh_token|body)"?\s*[:=]\s*)' r'("[^"\s]*"|[^,\s}]+)'
)


def redact_text(value: str) -> str:
    value = _BEARER_TOKEN.sub("Bearer [REDACTED]", value)
    value = _PHONE_NUMBER.sub("[REDACTED_PHONE]", value)
    return _SENSITIVE_VALUE.sub(r"\1[REDACTED]", value)


# Fields this repo logs through `extra=`; the skeleton formatter keeps only six, and this
# repo needs the rest (decision 2026-12-09: nobody drops log detail until skeleton ticket 345).
SAFE_EXTRA_FIELDS = (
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
    "ai_route",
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


class CommsLogFormatter(JsonFormatter):
    """Skeleton format (section 10 / norm 4.1) plus this repo's safe extras and redaction
    of phone numbers and message bodies. Reuses the copied formatter; no copied file is edited."""

    def _payload(self, record: logging.LogRecord) -> dict[str, Any]:
        payload = super()._payload(record)
        payload["message"] = redact_text(payload["message"])
        if payload.get("event") == "log.unclassified":
            payload["event"] = record.getMessage()[:128]
        attributes = payload["attributes"]
        for name in SAFE_EXTRA_FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                attributes[name] = redact_text(str(value))
        if "error.message" in attributes:
            attributes["error.message"] = redact_text(str(attributes["error.message"]))
        return payload


def install_log_detail(resource: dict[str, str]) -> None:
    """Swap the formatter of the skeleton's root handler for `CommsLogFormatter`."""
    for handler in logging.getLogger().handlers:
        if handler.get_name() == "svc.json":
            handler.setFormatter(CommsLogFormatter(resource))
