"""P5: carry `request_id` + `traceparent` from event creation to the publisher / consumer,
and give each worker run its own execution id.

Outbox rule (standard 10.5): the ids are kept in the row payload under `_ctx` and removed by
`pop_context` before publishing; `_ctx` never reaches Redis or another module.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.context import Context

from app_base.core.observability.context import (
    bind_request_id,
    get_request_id,
    reset_request_id,
    valid_request_id,
)
from app_base.core.observability.tracing import PROPAGATOR

CONTEXT_KEY = "_ctx"
_CARRIER_KEYS = frozenset({"traceparent", "tracestate", "request_id"})
_tracer = trace.get_tracer("svc.async")


def capture_context() -> dict[str, str]:
    """Call when the event is created (inside the request), never when it is published."""
    carrier: dict[str, str] = {}
    PROPAGATOR.inject(carrier)
    request_id = get_request_id()
    if request_id:
        carrier["request_id"] = request_id
    return carrier


def pop_context(payload: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Split a stored payload into (payload to publish, carrier). Explicit strip of `_ctx`."""
    clean = {key: value for key, value in payload.items() if key != CONTEXT_KEY}
    raw = payload.get(CONTEXT_KEY)
    return clean, _clean_carrier(raw)


def _clean_carrier(raw: object) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        return {}
    return {
        key: value
        for key, value in raw.items()
        if key in _CARRIER_KEYS and isinstance(value, str) and len(value) <= 512
    }


@contextmanager
def processing_context(carrier: object, *, attempt: int = 1) -> Iterator[str]:
    """Restore the ids around one message: CONSUMER span linked to the origin, request id
    bound (carrier id, else the current id, else a fresh one) and reset afterwards."""
    clean = _clean_carrier(carrier)
    origin = trace.get_current_span(PROPAGATOR.extract(clean)).get_span_context()
    request_id = valid_request_id(clean.get("request_id")) or get_request_id() or str(uuid.uuid4())
    token = bind_request_id(request_id)
    try:
        with _tracer.start_as_current_span(
            "message.process",
            context=Context(),
            kind=trace.SpanKind.CONSUMER,
            links=[trace.Link(origin)] if origin.is_valid else [],
            attributes={"messaging.attempt": attempt},
            record_exception=False,
        ):
            yield request_id
    finally:
        reset_request_id(token)


@contextmanager
def execution_context(job_type: str) -> Iterator[str]:
    """One execution id per worker run or scheduled job: new root span + bound id."""
    execution_id = f"{job_type}-{uuid.uuid4().hex[:16]}"
    token = bind_request_id(execution_id)
    try:
        with _tracer.start_as_current_span(
            f"job {job_type}",
            context=Context(),
            kind=trace.SpanKind.INTERNAL,
            attributes={"job.type": job_type},
            record_exception=False,
        ):
            yield execution_id
    finally:
        reset_request_id(token)
