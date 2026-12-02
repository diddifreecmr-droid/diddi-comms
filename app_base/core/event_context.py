from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.propagate import extract

from app_base.core.request_context import bind_request_id, reset_request_id


def current_traceparent() -> str | None:
    """W3C traceparent of the active span, or None when tracing is off (no valid span)."""
    from opentelemetry.propagate import inject

    if not trace.get_current_span().get_span_context().is_valid:
        return None
    carrier: dict[str, str] = {}
    inject(carrier)
    return carrier.get("traceparent")


@contextmanager
def consumed_event_context(
    *, request_id: str | None, traceparent: str | None, tracestate: str | None, span_name: str
) -> Iterator[None]:
    """Restore the ids carried by an inbound event while it is projected (standard section 10, P5).

    Binds `request_id` (ignored when it does not match the standard format) and, when a
    `traceparent` is present, runs the work inside a CONSUMER span that continues that trace.
    Everything is restored on exit, so ids never leak between events.
    """
    token = bind_request_id(request_id)
    context_token = None
    try:
        if traceparent:
            carrier = {"traceparent": traceparent}
            if tracestate:
                carrier["tracestate"] = tracestate
            context_token = otel_context.attach(extract(carrier))
            with trace.get_tracer("diddicomms.events").start_as_current_span(span_name, kind=trace.SpanKind.CONSUMER):
                yield
        else:
            yield
    finally:
        if context_token is not None:
            otel_context.detach(context_token)
        reset_request_id(token)


@contextmanager
def published_event_context(
    *, request_id: str | None, span_name: str, parent_traceparent: str | None = None
) -> Iterator[dict[str, str]]:
    """Bind the originating request id and open a PRODUCER span while an event is published.

    Yields a carrier (`traceparent`, maybe `tracestate`) to put in the stream envelope.
    The carrier is empty when tracing is off (no valid span), so nothing is invented.
    """
    from opentelemetry.propagate import inject

    token = bind_request_id(request_id)
    parent_token = otel_context.attach(extract({"traceparent": parent_traceparent})) if parent_traceparent else None
    try:
        with trace.get_tracer("diddicomms.events").start_as_current_span(span_name, kind=trace.SpanKind.PRODUCER):
            carrier: dict[str, str] = {}
            if trace.get_current_span().get_span_context().is_valid:
                inject(carrier)
            yield carrier
    finally:
        if parent_token is not None:
            otel_context.detach(parent_token)
        reset_request_id(token)
