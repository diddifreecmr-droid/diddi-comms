from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.propagate import extract

from app_base.core.request_context import bind_request_id, reset_request_id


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
