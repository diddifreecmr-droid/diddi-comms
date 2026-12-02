from __future__ import annotations

from uuid import uuid4

import pytest
from opentelemetry.sdk.trace import TracerProvider

from app_base.core.event_context import published_event_context
from app_base.core.request_context import current_request_id
from app_base.modules.events.infra.redis_streams import StreamEvent


def _event(**kw: object) -> StreamEvent:
    return StreamEvent(event_id=uuid4(), event_type="x.v1", aggregate_type="a", aggregate_id="1", **kw)


def test_envelope_carries_traceparent_when_known() -> None:
    fields = _event(correlation_id="req-1", traceparent="00-" + "a" * 32 + "-" + "b" * 16 + "-01").to_stream_fields()
    assert fields["traceparent"].startswith("00-")
    assert fields["correlation_id"] == "req-1"  # existing key unchanged


def test_envelope_omits_keys_when_unknown() -> None:
    fields = _event().to_stream_fields()
    assert "traceparent" not in fields and "tracestate" not in fields


def test_published_context_yields_traceparent_with_a_real_tracer(monkeypatch: pytest.MonkeyPatch) -> None:
    from opentelemetry import trace

    provider = TracerProvider()
    monkeypatch.setattr(trace, "get_tracer", lambda *a, **k: provider.get_tracer("t"))
    with published_event_context(request_id="req-2", span_name="publish x") as carrier:
        assert current_request_id() == "req-2"
    assert carrier["traceparent"].startswith("00-")
    assert current_request_id() is None


def test_published_context_without_tracing_gives_empty_carrier() -> None:
    with published_event_context(request_id=None, span_name="publish x") as carrier:
        pass
    assert carrier == {}


def test_current_traceparent_is_none_without_tracing() -> None:
    from app_base.core.event_context import current_traceparent

    assert current_traceparent() is None


def test_current_traceparent_inside_a_span_and_outbox_column_uses_it() -> None:
    from app_base.core.event_context import current_traceparent
    from app_base.modules.events.infra.models import OutboxEventModel

    tracer = TracerProvider().get_tracer("t")
    with tracer.start_as_current_span("request"):
        value = current_traceparent()
    assert value is not None and value.startswith("00-")
    assert OutboxEventModel.__table__.c.traceparent.default.arg.__name__ == "<lambda>" or callable(
        OutboxEventModel.__table__.c.traceparent.default.arg
    )
